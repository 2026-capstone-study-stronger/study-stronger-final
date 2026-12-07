"""Grounded templates, frozen per-question rubrics and leased semantic grading."""
from uuid import UUID, uuid4
from collections import Counter

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import Field,StrictInt
from psycopg.types.json import Jsonb

from feature_common import payload_hash
from learning_context import concept_key, concept_material, policy, session_scope
from local_study import StrictModel, request_lock
from prototype_contracts import ContractError
from source_storage import fail


class RecallCreate(StrictModel):
    clientRequestId: UUID
    sessionId: UUID
    countsByType: dict[str, StrictInt] | None = None


def _strategy_source(c, item, scope):
    indices = sorted({e['itemIndex'] for e in item['evidence']})
    blocks = c.execute(
        'SELECT block_key,content,item_index FROM public.transcription_blocks WHERE owner_id=%s AND version_id=%s '
        "AND block_kind='PRINTED' AND item_index=ANY(%s) ORDER BY item_index,page_no,block_key",
        (scope['owner'], item['transcriptionVersionId'], indices)).fetchall()
    if blocks:
        # A concept can occur in several submitted problems. Select one real
        # problem, preserving all of its printed blocks, rather than merging them.
        selected_index=blocks[0]['item_index']
        blocks=[b for b in blocks if b['item_index']==selected_index]
        return {'kind': 'SUBMISSION', 'submissionId': item['submissionId'],
                'transcriptionVersionId': item['transcriptionVersionId'], 'blockId': blocks[0]['block_key'],
                'itemIndex':selected_index,'blockIds':[b['block_key'] for b in blocks],
                'problem': '\n'.join(b['content'] for b in blocks)}
    if not c.execute("SELECT 1 FROM public.question_versions v JOIN public.questions q ON q.id=v.question_id WHERE q.status='ACTIVE' AND v.delivery_ready AND v.content_mode='TEXT' LIMIT 1").fetchone():
        return None
    from review_selection import candidates
    data = candidates(c, scope['owner'], scope['sessionId'], concept_keys=[concept_key(item)])
    for question in data['eligible']:
        # A template must have readable conditions, including an actual asset if needed.
        if question['content_mode'] == 'TEXT':
            return {'kind': 'QUESTION_BANK', 'questionVersionId': question['id'],
                    'questionId': question['question_id'], 'version': question['version_no'],
                    'problem': question['prompt_text']}
    return None


def create_recall(c, owner, body):
    from retention import recall_public
    request_lock(c, 'recall', body.clientRequestId, owner=owner)
    sha = payload_hash(body.model_dump(mode='json'))
    old = c.execute('SELECT * FROM public.recall_attempts WHERE owner_id=%s AND client_request_id=%s',
                    (owner, body.clientRequestId)).fetchone()
    if old:
        if not old['request_sha256'] or old['request_sha256'].strip() != sha:
            fail(409, 'RECALL_REQUEST_CONFLICT', '같은 요청 ID에는 같은 회상 조건을 사용하세요.')
        return {**recall_public(c, old), 'reused': True}
    scope = session_scope(c, owner, body.sessionId)
    if not scope['concepts']:
        raise HTTPException(409, detail={'errorCode': 'LEARNING_CONTEXT_NOT_READY',
            'message': '학생 학습 근거가 검증된 핵심 개념이 필요합니다.', 'classificationStatus': scope['status']})
    recall_policy = policy(c, 'RECALL')
    parameters = recall_policy['parameters']
    if parameters.get('generation') != 'TEMPLATE':
        fail(503, 'RECALL_GENERATION_NOT_CONFIGURED', '선택한 회상 생성 어댑터가 설정되지 않았습니다.')
    counts = body.countsByType if body.countsByType is not None else {k: v['count'] for k, v in parameters['types'].items()}
    if (not counts or any(k not in parameters['types'] or type(v) is not int or not 0 <= v <= parameters['maxQuestions'] for k, v in counts.items())
            or not 1 <= sum(counts.values()) <= parameters['maxQuestions']):
        fail(400, 'INVALID_RECALL_COUNTS', '정책에 등록된 회상 유형과 문항 수를 선택하세요.')
    unique_items = {}
    for item in scope['learningItems']:
        if (item['observation'], item['importance'], item['validationStatus']) == ('STUDENT_WORK', 'CORE', 'AUTO_ADOPTED'):
            unique_items.setdefault(concept_key(item), item)
    history=c.execute('SELECT x.question_type,COALESCE(pc.code,rc.code) AS code,count(*) AS n '
                      'FROM public.recall_question_contexts x JOIN public.learning_classification_items i ON i.id=x.learning_item_id '
                      'LEFT JOIN public.concepts pc ON pc.id=i.service_concept_id '
                      'LEFT JOIN question_mapping.qm_concepts rc ON rc.code=i.reference_concept_code '
                      'WHERE x.owner_id=%s AND x.session_id=%s GROUP BY x.question_type,COALESCE(pc.code,rc.code)',
                      (owner,body.sessionId)).fetchall()
    prior={(x['question_type'],x['code']):x['n'] for x in history}
    coverage=Counter()
    questions, missing = [], []
    for kind, count in counts.items():
        made = 0
        templates=parameters['types'][kind]
        source_kind=templates.get('sourceKind','PROBLEM' if kind=='SOLUTION_STRATEGY' else 'LEARNING_MATERIAL')
        if kind not in ('CONCEPT_EXPLANATION','SOLUTION_STRATEGY') and not templates.get('criteria'):
            fail(503,'RECALL_TYPE_NOT_CONFIGURED','새 회상 유형의 채점 기준을 설정하세요.')
        ordered=sorted(unique_items.values(),key=lambda i:(prior.get((kind,i['conceptCode']),0),coverage[concept_key(i)],concept_key(i)))
        for item in ordered:
            if made >= count:
                break
            material = concept_material(c, item)
            if not material['definitions']:
                continue
            source = {'kind': 'LEARNING_MATERIAL', 'submissionId': item['submissionId'],
                      'transcriptionVersionId': item['transcriptionVersionId']}
            if source_kind == 'PROBLEM':
                source = _strategy_source(c, item, {**scope, 'owner': owner})
                if not source:
                    continue
                criteria = [
                    {'id': 'CONDITIONS', 'description': '문제의 조건과 개념의 적용 조건을 연결해 설명한다.'},
                    {'id': 'CONCEPT_CHOICE', 'description': '사용할 개념과 선택 이유를 설명한다.'},
                    {'id': 'PLAN', 'description': '첫 단계와 타당한 풀이 순서, 확인 방법을 설명한다. 다른 올바른 순서를 인정한다.'}]
            else:
                criteria = [
                    {'id': 'MEANING', 'description': '개념의 의미나 정의를 수학적으로 동치인 자기 표현으로 설명한다.'},
                    {'id': 'PROPERTIES', 'description': '제공된 자료에서 해당 개념에 적용되는 주요 성질을 설명한다.'},
                    {'id': 'CONDITIONS', 'description': '성질을 사용하는 조건이나 한계를 설명한다.'}]
            criteria=templates.get('criteria',criteria)
            prompt = templates['template'].format(name=item['conceptName'], problem=source.get('problem', ''))
            rubric = {'criteria': criteria, 'material': material, 'semanticEquivalenceRequired': True,
                      'allowAlternativeValidOrders': True, 'partialCredit': parameters['partialCredit'],
                      'finalAnswerAloneSufficient': False, 'gradingPromptVersion': parameters['gradingPromptVersion']}
            questions.append({'item': item, 'type': kind, 'prompt': prompt, 'source': source, 'rubric': rubric})
            coverage[concept_key(item)]+=1
            made += 1
        if made < count:
            missing.append({'type': kind, 'requestedCount': count, 'availableCount': made,
                            'code': 'GROUNDED_MATERIAL_OR_PROBLEM_UNAVAILABLE'})
    if missing:
        raise HTTPException(409, detail={'errorCode': 'RECALL_SOURCE_UNAVAILABLE',
            'message': '요청한 회상 유형에 필요한 자료나 실제 문항이 부족합니다.', 'shortageReasons': missing})
    first = questions[0]['item']
    row = c.execute(
        'INSERT INTO public.recall_attempts(owner_id,submission_id,session_id,client_request_id,contract_version,'
        'learning_policy_id,request_sha256,grading_status) VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *',
        (owner, first['submissionId'], body.sessionId, body.clientRequestId, 'LEARNING_LINK_V1', recall_policy['id'], sha, 'NOT_REQUESTED')).fetchone()
    for no, q in enumerate(questions, 1):
        c.execute('INSERT INTO public.recall_answers(owner_id,recall_id,question_no,question_text,concept_id) VALUES(%s,%s,%s,%s,%s)',
                  (owner, row['id'], no, q['prompt'], q['item']['conceptId']))
        source = q['source']
        c.execute('INSERT INTO public.recall_question_contexts(owner_id,session_id,recall_id,question_no,learning_item_id,question_type,'
                  'policy_id,source_question_version_id,source_transcription_version_id,source_printed_block_key,source_snapshot,rubric) '
                  'VALUES(' + ','.join(['%s'] * 12) + ')',
                  (owner, body.sessionId, row['id'], no, q['item']['learningItemId'], q['type'], recall_policy['id'],
                   source.get('questionVersionId'), source.get('transcriptionVersionId') if source.get('blockId') else None,
                   source.get('blockId'), Jsonb(jsonable_encoder(source)), Jsonb(jsonable_encoder(q['rubric']))))
    return {**recall_public(c, row), 'reused': False}


def public_contexts(c, row):
    contexts = c.execute(
        'SELECT x.*,COALESCE(pc.code,rc.code) AS concept_code FROM public.recall_question_contexts x '
        'JOIN public.learning_classification_items i ON i.id=x.learning_item_id AND i.owner_id=x.owner_id '
        'LEFT JOIN public.concepts pc ON pc.id=i.service_concept_id '
        'LEFT JOIN question_mapping.qm_concepts rc ON rc.code=i.reference_concept_code '
        'WHERE x.owner_id=%s AND x.recall_id=%s ORDER BY x.question_no', (row['owner_id'], row['id'])).fetchall()
    return {x['question_no']: {'questionType': x['question_type'], 'conceptCode': x['concept_code'],
                               'source': {k: v for k, v in x['source_snapshot'].items() if k != 'problem'},
                               'result': x['result'] if row['status'] == 'EVALUATED' else None} for x in contexts}


def queue_grading(c, row):
    from learning_ai import enabled
    status = 'QUEUED' if enabled('RECALL') else 'NOT_CONFIGURED'
    return c.execute('UPDATE public.recall_attempts SET grading_status=%s,grading_error=NULL WHERE owner_id=%s AND id=%s RETURNING *',
                     (status, row['owner_id'], row['id'])).fetchone()


def claim_grading(c, lease_seconds):
    with c.transaction():
        row = c.execute(
            "SELECT * FROM public.recall_attempts WHERE learning_policy_id IS NOT NULL AND status='SUBMITTED' AND "
            "(grading_status='QUEUED' OR (grading_status='RUNNING' AND grading_lease_expires_at<=clock_timestamp())) "
            'ORDER BY submitted_at,id FOR UPDATE SKIP LOCKED LIMIT 1').fetchone()
        if not row:
            return None
        return c.execute("UPDATE public.recall_attempts SET grading_status='RUNNING',grading_lease_token=%s,"
                         "grading_lease_expires_at=clock_timestamp()+(%s*interval '1 second'),grading_attempts=grading_attempts+1 "
                         'WHERE owner_id=%s AND id=%s RETURNING *',
                         (uuid4(), lease_seconds, row['owner_id'], row['id'])).fetchone()


def grading_input(c, row):
    questions = c.execute('SELECT a.question_no,a.question_text,a.answer_text,x.question_type,x.rubric,x.source_snapshot '
                          'FROM public.recall_answers a JOIN public.recall_question_contexts x ON x.recall_id=a.recall_id '
                          'AND x.question_no=a.question_no AND x.owner_id=a.owner_id '
                          'WHERE a.owner_id=%s AND a.recall_id=%s ORDER BY a.question_no', (row['owner_id'], row['id'])).fetchall()
    return {'ownerId': str(row['owner_id']), 'recallId': str(row['id']), 'policyId': row['learning_policy_id'],
            'questions': questions}


def _lock_grade(c, row):
    current = c.execute('SELECT * FROM public.recall_attempts WHERE owner_id=%s AND id=%s FOR UPDATE',
                        (row['owner_id'], row['id'])).fetchone()
    now = c.execute('SELECT clock_timestamp() AS n').fetchone()['n']
    if (not current or current['grading_status'] != 'RUNNING' or current['grading_lease_token'] != row['grading_lease_token'] or
            current['grading_lease_expires_at'] <= now):
        raise ContractError('RECALL_GRADING_LEASE_LOST')
    return current


def save_grade(c, row, output, *, provenance=None):
    from learning_ai import GradeOutput
    output=GradeOutput.model_validate(output).model_dump()
    with c.transaction():
        _lock_grade(c, row)
        inputs = grading_input(c, row)
        expected = {q['question_no']: q for q in inputs['questions']}
        results = output.get('results', [])
        if (len(results) != len(expected) or len({r['questionNo'] for r in results}) != len(results) or
                {r['questionNo'] for r in results} != set(expected)):
            raise ContractError('RECALL_GRADING_QUESTION_MISMATCH')
        credit, correct_count = 0, 0
        for result in results:
            question = expected[result['questionNo']]
            keys = {p['id'] for p in question['rubric']['criteria']}
            covered, missing = set(result['coveredCriteria']), set(result['missingCriteria'])
            verdict = result['verdict']
            if (covered & missing or covered | missing != keys or
                    len(covered)!=len(result['coveredCriteria']) or len(missing)!=len(result['missingCriteria']) or
                    (verdict == 'CORRECT' and missing) or (verdict == 'PARTIAL' and (not covered or not missing)) or
                    (verdict in ('INCORRECT', 'BLANK') and covered)):
                raise ContractError('RECALL_GRADING_CRITERIA_INVALID')
            correct_count += verdict == 'CORRECT'
            credit += 1 if verdict == 'CORRECT' else question['rubric']['partialCredit'] if verdict == 'PARTIAL' else 0
            c.execute('UPDATE public.recall_answers SET verdict=%s,is_correct=%s,feedback=%s,covered_points=%s,missing_points=%s '
                      'WHERE owner_id=%s AND recall_id=%s AND question_no=%s',
                      (verdict, verdict == 'CORRECT', result['feedback'], Jsonb(result['coveredCriteria']), Jsonb(result['missingCriteria']),
                       row['owner_id'], row['id'], result['questionNo']))
            c.execute('UPDATE public.recall_question_contexts SET result=%s WHERE owner_id=%s AND recall_id=%s AND question_no=%s',
                      (Jsonb(result), row['owner_id'], row['id'], result['questionNo']))
        c.execute("UPDATE public.recall_attempts SET status='EVALUATED',grading_status='COMPLETED',accuracy=%s,"
                  'answered_count=%s,correct_count=%s,grading_raw_output=%s,grading_lease_token=NULL,grading_lease_expires_at=NULL '
                  'WHERE owner_id=%s AND id=%s',
                  (credit / len(expected), len(expected), correct_count,
                   Jsonb({'payload':output,'provenance':provenance or {}}), row['owner_id'], row['id']))
        from learner_model import observe_recall
        observe_recall(c, row['owner_id'], row['id'])


def fail_grade(c, row, code):
    with c.transaction():
        _lock_grade(c, row)
        c.execute("UPDATE public.recall_attempts SET grading_status='FAILED',grading_error=%s,"
                  'grading_lease_token=NULL,grading_lease_expires_at=NULL WHERE owner_id=%s AND id=%s',
                  (code, row['owner_id'], row['id']))


def recall_options(c, owner, session_id):
    scope=session_scope(c,owner,session_id)
    unique={}
    for item in scope['learningItems']:
        if (item['observation'],item['importance'],item['validationStatus'])==('STUDENT_WORK','CORE','AUTO_ADOPTED'):
            unique.setdefault(concept_key(item),item)
    counts={'CONCEPT_EXPLANATION':0,'SOLUTION_STRATEGY':0}
    for item in unique.values():
        if not concept_material(c,item)['definitions']:continue
        counts['CONCEPT_EXPLANATION']+=1
        if _strategy_source(c,item,{**scope,'owner':owner}):counts['SOLUTION_STRATEGY']+=1
    return {'sessionId':session_id,'classificationStatus':scope['status'],'types':[
        {'type':kind,'availableCount':count,'reason':None if count else '검증된 학습 개념과 회상 근거가 더 필요해요.'} for kind,count in counts.items()]}
