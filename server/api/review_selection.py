"""Session-scoped DB question selection. Never generates/fills missing questions."""
from collections import Counter
from uuid import UUID
from fastapi import HTTPException

from psycopg.types.json import Jsonb

from feature_common import payload_hash
from learning_context import concept_key, policy, session_scope
from local_study import request_lock
import recommendations
from question_assets import COLLECTION_OWNER_ID
from review_difficulty import difficulty_snapshot
from source_storage import fail

DIFFICULTIES = ('EASY', 'MEDIUM', 'HARD', 'UNKNOWN')


def delivery_assets(c, version_id, *, explanations=False):
    rows=c.execute(
        'SELECT DISTINCT a.file_asset_id,a.role,a.position_no,f.* FROM public.question_version_assets a '
        'JOIN public.file_assets f ON f.id=a.file_asset_id '
        'JOIN question_mapping.asset_delivery_reviews r ON r.question_version_id=a.question_version_id '
        'AND r.file_asset_id=a.file_asset_id AND r.role=a.role '
        "WHERE a.question_version_id=%s AND a.role=ANY(%s) AND f.owner_id=%s AND f.asset_kind='QUESTION_ASSET' "
        "AND f.visibility='PRIVATE' AND f.status='READY' AND f.mime_type LIKE 'image/%%' "
        "AND (a.role<>'PROMPT' OR NOT EXISTS(SELECT 1 FROM public.question_version_assets hidden "
        "WHERE hidden.file_asset_id=a.file_asset_id AND hidden.role IN ('EXPLANATION','EXPLANATION_SOURCE'))) "
        'ORDER BY a.position_no,a.file_asset_id',
        (version_id, ['PROMPT', 'EXPLANATION'] if explanations else ['PROMPT'], COLLECTION_OWNER_ID)).fetchall()
    from source_storage import verified_path
    from local_study_config import local_study_settings
    ready=[]
    for row in rows:
        try:
            verified_path(local_study_settings(),row)
            ready.append(row)
        except HTTPException:
            continue
    return ready


def assets_ready(c, row):
    all_assets = c.execute('SELECT a.*,f.status,f.owner_id,f.asset_kind FROM public.question_version_assets a '
                          'JOIN public.file_assets f ON f.id=a.file_asset_id WHERE a.question_version_id=%s AND a.role=%s',
                          (row['id'], 'PROMPT')).fetchall()
    safe = {r['file_asset_id'] for r in delivery_assets(c, row['id'])}
    if row['content_mode'] != 'TEXT' and not all_assets:
        return False
    return all(a['file_asset_id'] in safe for a in all_assets)


def effective_scope(c, owner, session_id):
    """Learning scope plus concepts confirmed by the session's latest valid evaluations.

    Review lookup and run creation both call this, so they always judge the same range.
    """
    scope = session_scope(c, owner, session_id)
    subject_id = c.execute('SELECT subject_id FROM public.learning_sessions WHERE owner_id=%s AND id=%s',
                           (owner, session_id)).fetchone()['subject_id']
    links = []
    for sub in scope['submissions']:
        for item in recommendations.evaluation_items(c, owner, sub['submissionId']):
            links.append(item)
    codes = sorted({x for i in links for x in (i['primary'], *i['supplementary'])})
    valid = {r['code']: r for r in c.execute(
        'SELECT pc.id,pc.code,pc.name FROM public.concepts pc JOIN public.learning_units u ON u.id=pc.unit_id '
        'WHERE pc.code=ANY(%s) AND pc.is_active AND u.subject_id=%s', (codes, subject_id)).fetchall()} if codes else {}
    known = {concept_key(x) for x in scope['concepts']}
    evaluation_links, concepts = [], list(scope['concepts'])
    for item in links:
        for role, code in [('PRIMARY', item['primary']), *[('SUPPLEMENTARY', x) for x in item['supplementary']]]:
            if code not in valid:
                continue
            key = f'SERVICE:{code}'
            if key not in known:
                known.add(key)
                concepts.append({'conceptNamespace': 'SERVICE', 'conceptCode': code, 'conceptId': valid[code]['id'],
                                 'conceptName': valid[code]['name'], 'learningItemIds': [], 'classificationIds': [],
                                 'source': 'EVALUATION'})
            evaluation_links.append({'conceptKey': key, 'role': role, 'submissionId': item['submissionId'],
                                     'itemIndex': item['itemIndex'], 'sourceDifficulty': item['sourceLevel']})
    return {**scope, 'concepts': concepts, 'evaluationLinks': evaluation_links, 'subjectId': subject_id}


def candidates(c, owner, session_id, *, difficulty='ALL', concept_keys=None):
    scope = effective_scope(c, owner, session_id)
    full_keys = {concept_key(x) for x in scope['concepts']}
    focus = set(concept_keys or full_keys)
    if not focus <= full_keys:
        fail(400, 'CONCEPT_OUTSIDE_SESSION', '요청한 개념은 이 세션의 유효한 학습 범위에 속해야 합니다.')
    if difficulty not in (*DIFFICULTIES, 'ALL'):
        fail(400, 'INVALID_DIFFICULTY', '지원하는 난이도를 선택하세요.')
    dp, sp = policy(c, 'DIFFICULTY'), policy(c, 'SELECTION')
    excluded, eligible = Counter(), []
    versions = c.execute(
        'SELECT v.*,q.source_key,q.source_type,q.source_metadata,q.status AS question_status,rs.id AS scope_id,'
        'd.difficulty AS manual_difficulty,d.reviewed_by AS difficulty_reviewed_by,d.reason AS difficulty_reason '
        'FROM public.questions q JOIN public.question_versions v ON v.question_id=q.id '
        'LEFT JOIN question_mapping.review_scopes rs ON rs.question_version_id=v.id '
        'LEFT JOIN question_mapping.review_difficulties d ON d.question_version_id=v.id '
        'WHERE v.version_no=(SELECT max(v2.version_no) FROM public.question_versions v2 WHERE v2.question_id=q.id) '
        'AND v.subject_id=(SELECT subject_id FROM public.learning_sessions WHERE owner_id=%s AND id=%s)',
        (owner, session_id)).fetchall()
    # Bulk-approved image versions can be rejected by their reviewed scope
    # before reading image bytes. Selected questions still pass every asset,
    # mapping and required-concept check below.
    scopes = {}
    scope_ids = [row['scope_id'] for row in versions if row['scope_id']]
    if scope_ids:
        for requirement in c.execute(
                'SELECT x.scope_id,x.concept_code,x.role,mc.namespace FROM question_mapping.review_scope_concepts x '
                'JOIN question_mapping.qm_concepts mc ON mc.code=x.concept_code WHERE x.scope_id=ANY(%s)',
                (scope_ids,)).fetchall():
            scopes.setdefault(requirement['scope_id'], []).append(requirement)
    for row in versions:
        if row['question_status'] != 'ACTIVE':
            excluded['QUESTION_NOT_ACTIVE'] += 1
            continue
        review=row.get('review') or {}
        if not review.get('checkedBy') or not all(review.get('checked',{}).get(k) is True for k in ('prompt','answer','explanation','classification')):
            excluded['QUESTION_CONTENT_NOT_REVIEWED']+=1
            continue
        bulk_image_approval = (row.get('collection_provenance') or {}).get('aiClassification', {}).get('approvalBasis') == 'USER_BULK_AI_APPROVAL' and row['content_mode'] == 'IMAGE_PRIMARY'
        if bulk_image_approval and row['scope_id']:
            early_requirements = scopes.get(row['scope_id'], [])
            primary_keys = {f"{x['namespace']}:{x['concept_code']}" for x in early_requirements if x['role'] == 'PRIMARY'}
            required_keys = {f"{x['namespace']}:{x['concept_code']}" for x in early_requirements if x['role'] in ('PRIMARY', 'REQUIRED')}
            if not primary_keys & focus:
                excluded['NO_PRIMARY_CONCEPT_OVERLAP'] += 1
                continue
            if not required_keys or not required_keys <= full_keys:
                excluded['UNSTUDIED_REQUIRED_CONCEPT'] += 1
                continue
        if not row['delivery_ready'] or (row['text_transcription_pending'] and not bulk_image_approval) or not assets_ready(c, row):
            excluded['ASSET_OR_TRANSCRIPTION_NOT_READY'] += 1
            continue
        if not row['scope_id']:
            excluded['REQUIRED_SCOPE_NOT_REVIEWED'] += 1
            continue
        mappings = c.execute(
            'SELECT cc.concept_code,cc.role,cc.status,cc.reviewed_by FROM question_mapping.qm_jobs j '
            'JOIN question_mapping.qm_question_concepts cc ON cc.job_id=j.id '
            'WHERE j.source_key=%s AND j.version=%s', (row['source_key'], row['version_no'])).fetchall()
        requirements = c.execute(
            'SELECT x.concept_code,x.role,mc.namespace FROM question_mapping.review_scope_concepts x '
            'JOIN question_mapping.qm_concepts mc ON mc.code=x.concept_code WHERE x.scope_id=%s ORDER BY x.concept_code',
            (row['scope_id'],)).fetchall()
        confirmed = {m['concept_code']: m for m in mappings if m['status'] == 'CONFIRMED' and m['reviewed_by']}
        if (any(m['status'] == 'CANDIDATE' for m in mappings) or set(confirmed) != {m['concept_code'] for m in requirements} or
                any((m['role'] == 'PRIMARY') != (confirmed[m['concept_code']]['role'] == 'PRIMARY') for m in requirements)):
            excluded['MAPPING_NOT_CONFIRMED_OR_CHANGED'] += 1
            continue
        primary = {f"{r['namespace']}:{r['concept_code']}" for r in requirements if r['role'] == 'PRIMARY'}
        required = {f"{r['namespace']}:{r['concept_code']}" for r in requirements if r['role'] in ('PRIMARY', 'REQUIRED')}
        if not primary & focus:
            excluded['NO_PRIMARY_CONCEPT_OVERLAP'] += 1
            continue
        if not required or not required <= full_keys:
            excluded['UNSTUDIED_REQUIRED_CONCEPT'] += 1
            continue
        ds = difficulty_snapshot(row, dp)
        recent = c.execute(
            'SELECT max(r.started_at) AS last_seen,count(*) FILTER(WHERE r.started_at>=clock_timestamp()-(%s*interval \'1 day\')) AS recent '
            'FROM public.assessment_items i JOIN public.assessment_runs r ON r.id=i.run_id AND r.owner_id=i.owner_id '
            'WHERE i.owner_id=%s AND i.question_id=%s',
            (sp['parameters']['recentDays'], owner, row['question_id'])).fetchone()
        eligible.append({**row, 'difficultySnapshot': ds, 'primaryKeys': primary, 'requiredKeys': required,
                         'matchedKeys': sorted(primary & full_keys), 'requirements': requirements,
                         'recent': recent['recent'] > 0, 'lastSeen': recent['last_seen']})
    rank_by_policy(c, owner, scope, eligible)
    counts = {d: sum(r['difficultySnapshot']['difficulty'] == d for r in eligible) for d in DIFFICULTIES}
    filtered = [r for r in eligible if difficulty == 'ALL' or r['difficultySnapshot']['difficulty'] == difficulty]
    return {'scope': scope, 'eligible': filtered, 'counts': counts, 'excluded': dict(excluded),
            'difficultyPolicy': dp, 'selectionPolicy': sp,
            'availableCount': len(filtered), 'recentlySeenCount': sum(r['recent'] for r in filtered)}


def rank_by_policy(c, owner, scope, rows):
    """Attach a BKT/source-difficulty fit to each candidate; no signal means no adjustment."""
    codes = {k.split(':', 1)[1] for r in rows for k in r['matchedKeys'] if k.startswith('SERVICE:')}
    mastery = recommendations.learner_mastery(c, owner, codes, subject_id=scope['subjectId'])
    source = {}
    for link in scope['evaluationLinks']:
        if link['sourceDifficulty']:
            source.setdefault(link['conceptKey'], link['sourceDifficulty'])
    for r in rows:
        level = r['difficultySnapshot']['difficulty'] if r['difficultySnapshot']['difficulty'] in recommendations.LEVELS else None
        bkt = next((mastery[k.split(':', 1)[1]] for k in r['matchedKeys']
                    if k.startswith('SERVICE:') and mastery.get(k.split(':', 1)[1])), None)
        src = next((source[k] for k in r['matchedKeys'] if k in source), None)
        score, signals = recommendations.difficulty_terms(level, source_level=src, bkt=bkt)
        r['policyScore'], r['policySignals'] = score, signals


def availability(c, owner, session_id, *, difficulty='ALL', concept_keys=None, limit=20):
    from question_bank import question_public
    data = candidates(c, owner, session_id, difficulty=difficulty, concept_keys=concept_keys)
    return {'sessionId': session_id, 'classificationStatus': data['scope']['status'], 'difficulty': difficulty,
            'counts': data['counts'], 'availableCount': data['availableCount'], 'recentlySeenCount': data['recentlySeenCount'],
            'excludedReasons': data['excluded'], 'difficultyPolicyId': data['difficultyPolicy']['id'],
            'selectionPolicyId': data['selectionPolicy']['id'], 'recommendationPolicyId': recommendations.POLICY_ID,
            'evaluationLinks': data['scope']['evaluationLinks'],
            'items': [{**question_public(r), 'difficulty': r['difficultySnapshot']['difficulty'],
                       'matchedConcepts': r['matchedKeys'],
                       'recommendation': {'policyId': recommendations.POLICY_ID, 'score': r['policyScore'],
                                          'signals': r['policySignals'], 'reasons': recommendations.reasons(r['policySignals'])},
                       'assets':[{'fileId':a['file_asset_id'],'role':a['role'],
                                  'contentUrl':f"/api/v1/questions/{r['question_id']}/assets/{a['file_asset_id']}"}
                                 for a in delivery_assets(c,r['id'])]}
                      for r in sorted(data['eligible'], key=lambda r: (r['recent'], -r['policyScore'], str(r['question_id'])))[:limit]]}


def select_balanced(rows, count):
    remaining, selected, coverage = list(rows), [], Counter()
    while remaining and len(selected) < count:
        def rank(row):
            # Prefer unseen questions, then the least represented studied concepts.
            return (row['recent'], sum(coverage[k] for k in row['matchedKeys']), -row['policyScore'],
                    row['lastSeen'].timestamp() if row['lastSeen'] else 0, str(row['question_id']))
        row = min(remaining, key=rank)
        remaining.remove(row)
        selected.append(row)
        coverage.update(row['matchedKeys'])
    return selected


def create_session_run(c, owner, body):
    from question_bank import run_public
    request_lock(c, 'question-run', body.clientRequestId, owner=owner)
    request_sha = payload_hash(body.model_dump(mode='json', exclude={'ratingMode'}))
    old = c.execute('SELECT * FROM public.assessment_runs WHERE owner_id=%s AND client_request_id=%s',
                    (owner, body.clientRequestId)).fetchone()
    if old:
        provenance = c.execute('SELECT * FROM public.session_review_runs WHERE owner_id=%s AND run_id=%s',
                               (owner, old['id'])).fetchone()
        if not provenance or provenance['request_sha256'].strip() != request_sha:
            fail(409, 'RUN_REQUEST_CONFLICT', '같은 요청 ID에는 같은 복습 조건을 사용하세요.')
        return {**run_public(c, old), 'reused': True}
    data = candidates(c, owner, body.sessionId, difficulty=body.difficulty, concept_keys=body.conceptKeys)
    selected = select_balanced(data['eligible'], body.count)
    shortage = []
    if len(selected) < body.count:
        shortage.append({'code': 'INSUFFICIENT_ELIGIBLE_QUESTIONS', 'requestedCount': body.count, 'providedCount': len(selected),
                         'difficulty': body.difficulty, 'excludedReasons': data['excluded'], 'availableByDifficulty': data['counts']})
    if not selected:
        raise HTTPException(409, detail={'errorCode':'REVIEW_QUESTIONS_UNAVAILABLE',
            'message':'현재 학습 범위와 난이도에 제공할 문제가 없습니다.',
            'classificationStatus':data['scope']['status'],'requestedCount':body.count,'providedCount':0,
            'shortageReasons':shortage})
    task = None
    if body.reviewTaskId:
        task = c.execute("SELECT r.*,pc.code FROM public.review_tasks r JOIN public.concepts pc ON pc.id=r.concept_id "
                         "WHERE r.owner_id=%s AND r.id=%s AND r.status='SCHEDULED' FOR UPDATE OF r",
                         (owner, body.reviewTaskId)).fetchone()
        if not task:
            fail(404, 'REVIEW_TASK_NOT_FOUND', '진행할 복습 일정이 없습니다.')
        if f"SERVICE:{task['code']}" not in {concept_key(x) for x in data['scope']['concepts']}:
            fail(400, 'REVIEW_TASK_OUTSIDE_SESSION', '복습 일정의 개념이 이 세션의 학습 범위에 없습니다.')
    run = c.execute("INSERT INTO public.assessment_runs(owner_id,client_request_id,purpose) VALUES(%s,%s,'REVIEW') RETURNING *",
                    (owner, body.clientRequestId)).fetchone()
    c.execute('INSERT INTO public.session_review_runs(owner_id,session_id,run_id,difficulty_policy_id,selection_policy_id,'
              'request_sha256,requested_count,provided_count,requested_difficulty,scope_snapshot,shortage_reasons) '
              'VALUES(' + ','.join(['%s'] * 11) + ')',
              (owner, body.sessionId, run['id'], data['difficultyPolicy']['id'], data['selectionPolicy']['id'], request_sha,
               body.count, len(selected), body.difficulty, Jsonb(_json_scope(data['scope'])), Jsonb(shortage)))
    if task:
        c.execute('INSERT INTO public.review_task_runs(owner_id,review_id,run_id) VALUES(%s,%s,%s)',
                  (owner, task['id'], run['id']))
    for position, selected_row in enumerate(selected, 1):
        item_id = c.execute('INSERT INTO public.assessment_items(owner_id,run_id,question_id,question_version_id,position_no) '
                            'VALUES(%s,%s,%s,%s,%s) RETURNING id',
                            (owner, run['id'], selected_row['question_id'], selected_row['id'], position)).fetchone()['id']
        c.execute('INSERT INTO public.review_item_contexts(owner_id,run_id,item_id,scope_id,matched_concepts,requirements_snapshot,'
                  'difficulty_snapshot,selection_reason) VALUES(' + ','.join(['%s'] * 8) + ')',
                  (owner, run['id'], item_id, selected_row['scope_id'], Jsonb(selected_row['matchedKeys']),
                   Jsonb(selected_row['requirements']), Jsonb(selected_row['difficultySnapshot']),
                   Jsonb({'rules': ['PRIMARY_OVERLAP', 'ALL_REQUIRED_STUDIED', 'ADMIN_COMPLETENESS_REVIEW', 'CONCEPT_BALANCE', 'RECENT_HISTORY'],
                          'recentlySeen': selected_row['recent'], 'recommendationPolicyId': recommendations.POLICY_ID,
                          'policySignals': selected_row['policySignals']})))
        from learner_model import capture_assessment_context
        capture_assessment_context(c, owner, item_id)
        for learned in data['scope']['learningItems']:
            if (concept_key(learned) in selected_row['requiredKeys'] and learned['validationStatus'] == 'AUTO_ADOPTED' and
                    learned['observation'] == 'STUDENT_WORK' and learned['importance'] == 'CORE'):
                c.execute('INSERT INTO public.review_item_learning_sources(owner_id,session_id,run_id,item_id,learning_item_id) '
                          'VALUES(%s,%s,%s,%s,%s)', (owner, body.sessionId, run['id'], item_id, learned['learningItemId']))
    return {**run_public(c, run), 'reused': False}


def _json_scope(scope):
    from fastapi.encoders import jsonable_encoder
    return jsonable_encoder({'sessionId': scope['sessionId'], 'submissions': scope['submissions'], 'concepts': scope['concepts']})


def review_provenance(c, owner, run_id, *, completed=False):
    row = c.execute('SELECT * FROM public.session_review_runs WHERE owner_id=%s AND run_id=%s', (owner, run_id)).fetchone()
    if not row:
        return None
    items = c.execute('SELECT item_id,matched_concepts,difficulty_snapshot,selection_reason FROM public.review_item_contexts '
                      'WHERE owner_id=%s AND run_id=%s', (owner, run_id)).fetchall()
    return {'sessionId': row['session_id'], 'requestedDifficulty': row['requested_difficulty'],
            'requestedCount': row['requested_count'], 'providedCount': row['provided_count'],
            'shortageReasons': row['shortage_reasons'], 'difficultyPolicyId': row['difficulty_policy_id'],
            'selectionPolicyId': row['selection_policy_id'], 'scope': row['scope_snapshot'],
            'items': [{'itemId': i['item_id'], 'matchedConcepts': i['matched_concepts'],
                       'difficulty': i['difficulty_snapshot'] if completed else {
                           key:value for key,value in i['difficulty_snapshot'].items()
                           if key not in ('source','sourceUrl','exam')},
                       'selectionReason': i['selection_reason']} for i in items]}
