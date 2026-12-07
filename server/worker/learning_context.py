"""Trusted learning-classification adapter. No HTTP write/approval endpoint.

SERVICE UUIDs and REFERENCE_STAGING codes have separate, real foreign keys.
Automatic adoption validates observations; it never certifies expertise/mastery.
"""
import json
import math
from string import Formatter
from typing import Literal
from uuid import UUID

from pydantic import Field, ValidationError
from psycopg.types.json import Jsonb

from feature_common import payload_hash
from local_study import StrictModel
from prototype_contracts import ContractError
from prototype_storage import lock_submission
from source_storage import fail


class LearningEvidence(StrictModel):
    fileId: UUID
    page: int = Field(ge=1, le=20, strict=True, description='Submission-wide page number')
    pageInFile: int = Field(ge=1, strict=True)
    blockId: str = Field(pattern=r'^p[0-9]+-b[0-9]+$')
    itemIndex: int = Field(ge=0, strict=True)


class LearningItem(StrictModel):
    subjectCode: str = Field(min_length=1, max_length=64)
    majorUnitCode: str = Field(min_length=1, max_length=64)
    unitCode: str = Field(min_length=1, max_length=64)
    conceptNamespace: Literal['SERVICE', 'REFERENCE_STAGING']
    conceptCode: str = Field(min_length=1, max_length=128)
    observation: Literal['STUDENT_WORK', 'PRINTED_PROBLEM']
    importance: Literal['CORE', 'SUPPORTING']
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False, strict=True)
    rationale: str = Field(min_length=1, max_length=6000)
    evidence: list[LearningEvidence] = Field(min_length=1, max_length=100)
    knowledgeIds: list[str] = Field(default_factory=list, max_length=50)
    referenceChapterId: str | None = Field(default=None,max_length=128)
    referenceSubunitId: str | None = Field(default=None,max_length=128)
    uncertainties: list[str] = Field(default_factory=list, max_length=30)


class LearningClassification(StrictModel):
    schemaVersion: Literal['learning-context-v1']
    datasetVersion: str = Field(min_length=1, max_length=128)
    items: list[LearningItem] = Field(max_length=200)


def installed(c):
    return c.execute("SELECT to_regclass('public.learning_classifications') IS NOT NULL AS ok").fetchone()['ok']


def policy(c, kind):
    row = c.execute('SELECT * FROM public.learning_link_policies WHERE kind=%s AND active', (kind,)).fetchone()
    if not row:
        fail(503, 'LEARNING_POLICY_NOT_CONFIGURED', '학습 연결 정책이 설정되지 않았습니다.')
    def require(condition):
        if not condition:raise ValueError('invalid policy')
    try:
        p=row['parameters']
        if kind=='DIFFICULTY':
            from review_difficulty import validate_parameters
            validate_parameters(p)
        elif kind=='CLASSIFICATION':
            require(type(p['minimumConfidence']) in (int,float) and math.isfinite(p['minimumConfidence']) and 0<=p['minimumConfidence']<=1)
            require(type(p['autoAdopt']) is bool)
        elif kind=='SELECTION':
            require(type(p['recentDays']) is int and 0<=p['recentDays']<=3650)
        elif kind=='RECALL':
            require(p['generation'] in ('TEMPLATE','AI') and type(p['maxQuestions']) is int and 1<=p['maxQuestions']<=100)
            require(type(p['partialCredit']) in (int,float) and math.isfinite(p['partialCredit']) and 0<=p['partialCredit']<=1)
            require(isinstance(p['gradingPromptVersion'],str) and p['gradingPromptVersion'].strip())
            require(isinstance(p['types'],dict) and 1<=len(p['types'])<=20)
            for key,t in p['types'].items():
                require(key and type(t['count']) is int and 0<=t['count']<=p['maxQuestions'])
                require(isinstance(t['template'],str) and t['template'].strip())
                require(all(field in (None,'name','problem') for _,field,_,_ in Formatter().parse(t['template'])))
                require(t.get('sourceKind','LEARNING_MATERIAL') in ('LEARNING_MATERIAL','PROBLEM'))
                if 'criteria' in t:
                    require(1<=len(t['criteria'])<=50)
                    require(len({x['id'] for x in t['criteria']})==len(t['criteria']))
                    require(all(isinstance(x['id'],str) and x['id'].strip() and isinstance(x['description'],str) and x['description'].strip() for x in t['criteria']))
    except (AssertionError,KeyError,TypeError,ValueError):
        fail(503,'LEARNING_POLICY_INVALID','학습 연결 정책의 유형·범위·템플릿 설정을 확인하세요.')
    return row


def latest_transcription(c, owner, submission_id):
    return c.execute(
        'SELECT v.*,t.version_no AS source_version FROM public.transcription_versions v '
        'JOIN public.transcriptions t ON t.id=v.transcription_id AND t.owner_id=v.owner_id '
        "WHERE v.owner_id=%s AND v.submission_id=%s AND v.status='COMPLETED' "
        'ORDER BY t.version_no DESC,v.version_no DESC LIMIT 1', (owner, submission_id)).fetchone()


def begin_classification(c, owner, submission_id, transcription_version_id, request_id, *,
                         model, prompt_version, job_id=None, evaluation_id=None, superseded=False):
    """Reserve ordering BEFORE the model call. Call inside a transaction.

    A retry reuses its reservation. A deliberate new request creates history.
    Highest requested version on the latest transcription is the only current one.
    """
    owner, submission_id, transcription_version_id, request_id = map(
        lambda x: UUID(str(x)), (owner, submission_id, transcription_version_id, request_id))
    job_id=UUID(str(job_id)) if job_id is not None else None
    evaluation_id=UUID(str(evaluation_id)) if evaluation_id is not None else None
    if not isinstance(model,str) or not model.strip() or not isinstance(prompt_version,str) or not prompt_version.strip():
        raise ContractError('CLASSIFICATION_PROVENANCE_REQUIRED')
    sub = lock_submission(c, owner, submission_id)
    c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (f'{owner}:classification:{request_id}',))
    old = c.execute('SELECT * FROM public.learning_classifications WHERE owner_id=%s AND request_id=%s',
                    (owner, request_id)).fetchone()
    binding = (submission_id, transcription_version_id, job_id, evaluation_id, model, prompt_version)
    if old:
        if (old['submission_id'], old['transcription_version_id'], old['job_id'], old['evaluation_result_id'],
                old['model_identifier'], old['prompt_version']) != binding:
            raise ContractError('CLASSIFICATION_REQUEST_CONFLICT')
        return old
    ver = c.execute('SELECT id FROM public.transcription_versions WHERE owner_id=%s AND submission_id=%s AND id=%s '
                    "AND status='COMPLETED'", (owner, submission_id, transcription_version_id)).fetchone()
    if not ver:
        raise ContractError('CLASSIFICATION_TRANSCRIPTION_MISMATCH')
    if job_id:
        job = c.execute('SELECT * FROM public.processing_jobs WHERE owner_id=%s AND submission_id=%s AND id=%s',
                        (owner, submission_id, job_id)).fetchone()
        parent = c.execute('SELECT t.job_id FROM public.transcription_versions v JOIN public.transcriptions t '
                           'ON t.id=v.transcription_id WHERE v.id=%s', (transcription_version_id,)).fetchone()
        if not job or (job['transcription_version_id'] != transcription_version_id and parent['job_id'] != job_id):
            raise ContractError('CLASSIFICATION_JOB_MISMATCH')
    if evaluation_id and not c.execute(
            'SELECT id FROM public.evaluation_results WHERE owner_id=%s AND submission_id=%s AND id=%s '
            'AND transcription_version_id=%s', (owner, submission_id, evaluation_id, transcription_version_id)).fetchone():
        raise ContractError('CLASSIFICATION_EVALUATION_MISMATCH')
    ds = c.execute("SELECT value FROM question_mapping.qm_metadata WHERE key='dataset_version'").fetchone()
    if not ds:
        raise ContractError('CURRICULUM_NOT_INITIALIZED')
    version = c.execute('SELECT COALESCE(max(version_no),0)+1 AS n FROM public.learning_classifications WHERE submission_id=%s',
                        (submission_id,)).fetchone()['n']
    submission_version = c.execute(
        'WITH RECURSIVE chain AS (SELECT id,previous_submission_id FROM public.artifact_submissions WHERE owner_id=%s AND id=%s '
        'UNION SELECT s.id,s.previous_submission_id FROM public.artifact_submissions s JOIN chain x ON x.previous_submission_id=s.id '
        'WHERE s.owner_id=%s) SELECT count(*) AS n FROM chain', (owner, submission_id, owner)).fetchone()['n']
    return c.execute(
        'INSERT INTO public.learning_classifications(owner_id,session_id,submission_id,submission_version,submission_sha256,'
        'version_no,request_id,transcription_version_id,evaluation_result_id,job_id,policy_id,dataset_version,model_identifier,prompt_version,can_be_current) '
        'VALUES(' + ','.join(['%s'] * 15) + ') RETURNING *',
        (owner, sub['session_id'], submission_id, submission_version, sub['content_sha256'], version, request_id,
         transcription_version_id, evaluation_id, job_id, policy(c, 'CLASSIFICATION')['id'], ds['value'], model, prompt_version,not superseded)).fetchone()


def classification_failure(c, owner, classification_id, code, *, unavailable=False):
    with c.transaction():
        row = c.execute('SELECT * FROM public.learning_classifications WHERE owner_id=%s AND id=%s FOR UPDATE',
                        (owner, classification_id)).fetchone()
        if not row:
            raise ContractError('CLASSIFICATION_NOT_FOUND')
        if row['status'] != 'PENDING':
            return row
        return c.execute("UPDATE public.learning_classifications SET status=%s,errors=%s,completed_at=clock_timestamp() "
                         'WHERE owner_id=%s AND id=%s RETURNING *',
                         ('UNAVAILABLE' if unavailable else 'FAILED', Jsonb([{'code': code}]), owner, classification_id)).fetchone()


def _resolved_item(c, row, item, session, parameters):
    errors = []
    subject = c.execute('SELECT id FROM public.subjects WHERE code=%s AND is_active', (item.subjectCode,)).fetchone()
    if not subject or subject['id'] != session['subject_id']:
        return None, ['SUBJECT_OUT_OF_SCOPE']
    major = c.execute('SELECT * FROM public.learning_units WHERE subject_id=%s AND code=%s AND is_active',
                      (subject['id'], item.majorUnitCode)).fetchone()
    unit = c.execute('SELECT * FROM public.learning_units WHERE subject_id=%s AND code=%s AND is_active',
                     (subject['id'], item.unitCode)).fetchone()
    if not major or not unit or unit['parent_unit_id'] != major['id'] or major['parent_unit_id'] is not None:
        return None, ['UNIT_HIERARCHY_INVALID']
    service_id, reference_code = None, None
    if item.conceptNamespace == 'SERVICE':
        concept = c.execute('SELECT id FROM public.concepts WHERE code=%s AND unit_id=%s AND is_active',
                            (item.conceptCode, unit['id'])).fetchone()
        if not concept:
            return None, ['SERVICE_CONCEPT_INVALID']
        service_id = concept['id']
    else:
        concept = c.execute("SELECT code FROM question_mapping.qm_concepts WHERE code=%s AND namespace='REFERENCE_STAGING' AND unit_code=%s",
                            (item.conceptCode, item.unitCode)).fetchone()
        if not concept:
            return None, ['REFERENCE_CONCEPT_INVALID']
        reference_code = concept['code']
    references = c.execute(
        'SELECT k.id FROM question_mapping.qm_reference_links r JOIN question_mapping.qm_concepts mc ON mc.code=r.concept_code '
        'JOIN question_mapping.qm_knowledge k ON k.id=r.knowledge_id '
        "WHERE r.concept_code=%s AND mc.namespace=%s AND k.unit_code=%s AND "
        "((mc.namespace='SERVICE' AND r.status='CONFIRMED') OR (mc.namespace='REFERENCE_STAGING' AND r.status IN ('CONFIRMED','CATALOG_EDGE')))",
        (item.conceptCode, item.conceptNamespace, item.unitCode)).fetchall()
    knowledge = {r['id'] for r in references}
    if set(item.knowledgeIds) - knowledge:
        return None, ['KNOWLEDGE_LINK_NOT_APPROVED']
    if item.referenceChapterId and not c.execute(
            'SELECT code FROM public.learning_catalog_chapters WHERE code=%s AND unit_code=%s',
            (item.referenceChapterId,item.unitCode)).fetchone():
        return None,['REFERENCE_HIERARCHY_INVALID']
    if item.referenceSubunitId:
        subunit=c.execute('SELECT s.code FROM public.learning_catalog_subunits s '
                          'JOIN public.learning_catalog_subunit_knowledge k ON k.subunit_code=s.code '
                          'WHERE s.code=%s AND s.chapter_code=%s AND s.unit_code=%s AND k.knowledge_id=ANY(%s) LIMIT 1',
                          (item.referenceSubunitId,item.referenceChapterId,item.unitCode,sorted(knowledge))).fetchone()
        if not subunit:return None,['REFERENCE_HIERARCHY_INVALID']
    evidence = []
    for e in item.evidence:
        b = c.execute(
            'SELECT b.*,p.file_asset_id,p.page_in_file FROM public.transcription_blocks b '
            'JOIN public.submission_pages p ON p.owner_id=b.owner_id AND p.submission_id=%s AND p.page_no=b.page_no '
            'WHERE b.owner_id=%s AND b.version_id=%s AND b.block_key=%s',
            (row['submission_id'], row['owner_id'], row['transcription_version_id'], e.blockId)).fetchone()
        expected_kind = 'STUDENT' if item.observation == 'STUDENT_WORK' else 'PRINTED'
        if (not b or (b['file_asset_id'], b['page_no'], b['page_in_file'], b['item_index'], b['block_kind']) !=
                (e.fileId, e.page, e.pageInFile, e.itemIndex, expected_kind) or not b['content'].strip()):
            errors.append('EVIDENCE_INVALID')
        else:
            evidence.append(b)
            if b['low_confidence']:
                errors.append('LOW_CONFIDENCE_EVIDENCE')
    if len({e.blockId for e in item.evidence}) != len(item.evidence):
        errors.append('DUPLICATE_EVIDENCE')
    if any(e in errors for e in ('EVIDENCE_INVALID', 'DUPLICATE_EVIDENCE')):
        return None, sorted(set(errors))
    if item.confidence < parameters['minimumConfidence']:
        errors.append('LOW_MODEL_CONFIDENCE')
    if item.uncertainties:
        errors.append('MODEL_UNCERTAINTY')
    if row['prompt_version']=='EXTERNAL_PROMPT_UNSPECIFIED':
        errors.append('PROMPT_PROVENANCE_MISSING')
    if not parameters['autoAdopt']:
        errors.append('AUTO_ADOPTION_DISABLED')
    return dict(subject=subject, major=major, unit=unit, service_id=service_id, reference_code=reference_code,
                evidence=evidence, knowledge=knowledge, adopted=not errors), sorted(set(errors))


def store_classification(c, owner, classification_id, payload, *, lease_token=None):
    """Preserve raw JSON even for invalid codes/schema; only valid items get FKs.

    Structural invalidity invalidates the envelope. Semantic errors hold only the
    affected item; valid siblings can be adopted. No confidence-only approval.
    """
    sha = payload_hash(payload)
    with c.transaction():
        row = c.execute('SELECT * FROM public.learning_classifications WHERE owner_id=%s AND id=%s FOR UPDATE',
                        (owner, classification_id)).fetchone()
        if not row:
            raise ContractError('CLASSIFICATION_NOT_FOUND')
        if row['lease_token'] is not None and row['status']=='PENDING':
            now=c.execute('SELECT clock_timestamp() AS n').fetchone()['n']
            if row['lease_token']!=lease_token or row['lease_expires_at']<=now:
                raise ContractError('CLASSIFICATION_LEASE_LOST')
        if row['status'] != 'PENDING':
            if row['payload_sha256'] and row['payload_sha256'].strip() == sha:
                return {**row, 'reused': True}
            raise ContractError('CLASSIFICATION_RESULT_CONFLICT')
        errors, accepted, held = [], 0, 0
        current = latest_transcription(c, owner, row['submission_id'])
        if not row['can_be_current']:
            status='SUPERSEDED'
            errors.append({'code':'CLASSIFICATION_REQUEST_SUPERSEDED'})
        elif not current or current['id'] != row['transcription_version_id']:
            status = 'SUPERSEDED'
            errors.append({'code': 'TRANSCRIPTION_SUPERSEDED'})
        else:
            try:
                parsed = LearningClassification.model_validate(payload)
            except ValidationError as error:
                parsed = None
                errors.extend({'code': 'CLASSIFICATION_SCHEMA_INVALID', 'path': '.'.join(map(str, e['loc']))}
                              for e in error.errors(include_input=False, include_url=False))
            if parsed and parsed.datasetVersion != row['dataset_version']:
                errors.append({'code': 'DATASET_VERSION_MISMATCH'})
                parsed = None
            if parsed:
                session = c.execute('SELECT * FROM public.learning_sessions WHERE owner_id=%s AND id=%s',
                                    (owner, row['session_id'])).fetchone()
                parameters = c.execute('SELECT parameters FROM public.learning_link_policies WHERE id=%s',
                                       (row['policy_id'],)).fetchone()['parameters']
                seen = set()
                for no, item in enumerate(parsed.items, 1):
                    key = (item.conceptNamespace, item.conceptCode, item.observation)
                    if key in seen:
                        errors.append({'itemNo': no, 'code': 'DUPLICATE_CONCEPT_OBSERVATION'})
                        held += 1
                        continue
                    seen.add(key)
                    resolved, item_errors = _resolved_item(c, row, item, session, parameters)
                    errors.extend({'itemNo': no, 'code': code} for code in item_errors)
                    if not resolved:
                        held += 1
                        continue
                    item_row = c.execute(
                        'INSERT INTO public.learning_classification_items(owner_id,session_id,classification_id,item_no,subject_id,'
                        'major_unit_id,unit_id,service_concept_id,reference_concept_code,reference_namespace,observation,importance,'
                        'confidence,rationale,validation_status,catalog_unit_code,reference_chapter_code,reference_subunit_code) VALUES(' + ','.join(['%s'] * 18) + ') RETURNING id',
                        (owner, row['session_id'], row['id'], no, resolved['subject']['id'], resolved['major']['id'], resolved['unit']['id'],
                         resolved['service_id'], resolved['reference_code'], 'REFERENCE_STAGING' if resolved['reference_code'] else None,
                         item.observation, item.importance, item.confidence, item.rationale,
                         'AUTO_ADOPTED' if resolved['adopted'] else 'NEEDS_REVIEW',item.unitCode,
                         item.referenceChapterId,item.referenceSubunitId)).fetchone()
                    for e in resolved['evidence']:
                        c.execute('INSERT INTO public.learning_item_evidence(owner_id,classification_id,learning_item_id,submission_id,'
                                  'transcription_version_id,page_no,file_asset_id,page_in_file,block_key,item_index) '
                                  'VALUES(' + ','.join(['%s'] * 10) + ')',
                                  (owner, row['id'], item_row['id'], row['submission_id'], row['transcription_version_id'],
                                   e['page_no'], e['file_asset_id'], e['page_in_file'], e['block_key'], e['item_index']))
                    for knowledge_id in sorted(resolved['knowledge']):
                        c.execute('INSERT INTO public.learning_item_objectives(owner_id,classification_id,learning_item_id,objective_id) '
                                  'SELECT %s,%s,%s,id FROM public.learning_catalog_objectives WHERE knowledge_id=%s',
                                  (owner, row['id'], item_row['id'], knowledge_id))
                    accepted += int(resolved['adopted'])
                    held += int(not resolved['adopted'])
            status = ('PARTIAL' if held else 'VALIDATED') if accepted else ('NEEDS_REVIEW' if parsed else 'INVALID')
        saved = c.execute('UPDATE public.learning_classifications SET status=%s,raw_output=%s,payload_sha256=%s,errors=%s,'
                          'completed_at=clock_timestamp() WHERE owner_id=%s AND id=%s RETURNING *',
                          (status, Jsonb(payload), sha, Jsonb(errors), owner, classification_id)).fetchone()
        return {**saved, 'reused': False}


def _item_public(c, row):
    evidence = c.execute('SELECT e.*,b.content,b.block_kind FROM public.learning_item_evidence e '
                         'JOIN public.transcription_blocks b ON b.owner_id=e.owner_id AND b.version_id=e.transcription_version_id '
                         'AND b.block_key=e.block_key WHERE e.owner_id=%s AND e.learning_item_id=%s ORDER BY e.page_no,e.block_key',
                         (row['owner_id'], row['id'])).fetchall()
    objectives = c.execute('SELECT DISTINCT o.* FROM public.learning_item_objectives x JOIN public.learning_catalog_objectives o '
                           'ON o.id=x.objective_id WHERE x.owner_id=%s AND x.learning_item_id=%s ORDER BY o.knowledge_id,o.goal_key',
                           (row['owner_id'], row['id'])).fetchall()
    return {'learningItemId': row['id'], 'classificationId': row['classification_id'], 'classificationVersion': row['version_no'],
            'submissionId': row['submission_id'], 'transcriptionVersionId': row['transcription_version_id'],
            'subjectId': row['subject_id'], 'subjectCode': row['subject_code'],
            'majorUnitId': row['major_unit_id'], 'majorUnitCode': row['major_code'], 'majorUnitName': row['major_name'],
            'unitId': row['unit_id'], 'unitCode': row['unit_code'], 'unitName': row['unit_name'],
            'referenceChapterId':row['reference_chapter_code'],'referenceSubunitId':row['reference_subunit_code'],
            'referenceSubunitName':row.get('reference_subunit_name'),
            'conceptId': row['service_concept_id'], 'conceptCode': row['concept_code'], 'conceptName': row['concept_name'],
            'conceptNamespace': 'SERVICE' if row['service_concept_id'] else 'REFERENCE_STAGING',
            'observation': row['observation'], 'importance': row['importance'], 'validationStatus': row['validation_status'],
            'expertReviewed': False, 'mastery': None, 'confidence': float(row['confidence']), 'rationale': row['rationale'],
            'description': row['description'], 'objectives': [dict(o) for o in objectives],
            'evidence': [{'fileId': e['file_asset_id'], 'page': e['page_no'], 'pageInFile': e['page_in_file'],
                          'blockId': e['block_key'], 'itemIndex': e['item_index'], 'text': e['content']} for e in evidence]}


def session_scope(c, owner, session_id):
    session = c.execute('SELECT * FROM public.learning_sessions WHERE owner_id=%s AND id=%s', (owner, session_id)).fetchone()
    if not session:
        fail(404, 'SESSION_NOT_FOUND', '학습 세션이 없습니다.')
    submissions = c.execute(
        'SELECT s.id FROM public.artifact_submissions s WHERE s.owner_id=%s AND s.session_id=%s '
        'AND NOT EXISTS(SELECT 1 FROM public.learning_submission_states z WHERE z.owner_id=s.owner_id AND z.submission_id=s.id) '
        'AND NOT EXISTS(SELECT 1 FROM public.artifact_submissions newer WHERE newer.owner_id=s.owner_id '
        'AND newer.session_id=s.session_id AND newer.previous_submission_id=s.id) ORDER BY s.submitted_at,s.id',
        (owner, session_id)).fetchall()
    states, items = [], []
    for sub in submissions:
        ver = latest_transcription(c, owner, sub['id'])
        cl = c.execute('SELECT * FROM public.learning_classifications WHERE owner_id=%s AND submission_id=%s '
                       'AND transcription_version_id=%s AND can_be_current ORDER BY version_no DESC LIMIT 1',
                       (owner, sub['id'], ver['id'])).fetchone() if ver else None
        states.append({'submissionId': sub['id'], 'classificationId': cl['id'] if cl else None,
                       'version': cl['version_no'] if cl else None, 'status': cl['status'] if cl else 'NOT_CLASSIFIED',
                       'errors': cl['errors'] if cl else [], 'expertReviewed': False})
        if not cl or cl['status'] not in ('VALIDATED', 'PARTIAL', 'NEEDS_REVIEW'):
            continue
        rows = c.execute(
            'SELECT i.*,lc.version_no,lc.submission_id,lc.transcription_version_id,s.code AS subject_code,'
            'm.code AS major_code,m.name AS major_name,u.code AS unit_code,u.name AS unit_name,'
            'COALESCE(pc.code,rc.code) AS concept_code,COALESCE(pc.name,rc.name) AS concept_name,pc.description,rs.name AS reference_subunit_name '
            'FROM public.learning_classification_items i JOIN public.learning_classifications lc ON lc.id=i.classification_id '
            'JOIN public.subjects s ON s.id=i.subject_id JOIN public.learning_units m ON m.id=i.major_unit_id '
            'JOIN public.learning_units u ON u.id=i.unit_id LEFT JOIN public.concepts pc ON pc.id=i.service_concept_id '
            'LEFT JOIN question_mapping.qm_concepts rc ON rc.code=i.reference_concept_code '
            'LEFT JOIN public.learning_catalog_subunits rs ON rs.code=i.reference_subunit_code '
            'WHERE i.owner_id=%s AND i.classification_id=%s ORDER BY i.item_no', (owner, cl['id'])).fetchall()
        items.extend(_item_public(c, r) for r in rows)
    grouped = {}
    for item in items:
        if (item['validationStatus'], item['observation'], item['importance']) != ('AUTO_ADOPTED', 'STUDENT_WORK', 'CORE'):
            continue
        key = concept_key(item)
        grouped.setdefault(key, {'conceptNamespace': item['conceptNamespace'], 'conceptCode': item['conceptCode'],
                                 'conceptId': item['conceptId'], 'conceptName': item['conceptName'], 'learningItemIds': [],
                                 'classificationIds': []})
        grouped[key]['learningItemIds'].append(item['learningItemId'])
        if item['classificationId'] not in grouped[key]['classificationIds']:
            grouped[key]['classificationIds'].append(item['classificationId'])
    incomplete = any(s['status'] != 'VALIDATED' for s in states)
    status = ('PARTIAL' if incomplete else 'READY') if grouped else (
        'PENDING' if any(s['status'] == 'PENDING' for s in states) else
        'UNAVAILABLE' if any(s['status'] == 'UNAVAILABLE' for s in states) else
        'NEEDS_REVIEW' if states and any(s['classificationId'] for s in states) else 'NOT_CLASSIFIED')
    return {'sessionId': session_id, 'status': status, 'submissions': states,
            'concepts': list(grouped.values()), 'learningItems': items, 'masteryInferred': False}


def concept_key(item):
    return f"{item['conceptNamespace']}:{item['conceptCode']}"


def service_recall_reference(item):
    # Exact service identity only: this is not an approval of staging bridges.
    from pathlib import Path
    data = json.loads((Path(__file__).parent/'data/service_recall_materials_v1.json').read_text())
    entry = data['concepts'].get(item['conceptCode']) if item['conceptNamespace']=='SERVICE' else None
    if not entry or entry['name']!=item['conceptName']:
        return None
    return {'version':data['version'],'provenance':data['provenance'],
            'conceptCode':item['conceptCode'],'definition':entry['description'],'expertReviewed':False}


def concept_material(c, item):
    knowledge_ids = sorted({o['knowledge_id'] for o in item['objectives']})
    references = [json.loads(r['payload']) for r in c.execute(
        'SELECT payload FROM question_mapping.qm_knowledge WHERE id=ANY(%s) ORDER BY id', (knowledge_ids,)).fetchall()]
    definitions = ([item['description']] if item['description'] else []) + [
        r['knowledge']['core_explanation'] for r in references if r['knowledge'].get('core_explanation')]
    service_material = service_recall_reference(item) if not definitions else None
    if service_material: definitions.append(service_material['definition'])
    return {'definitions': definitions, 'references': references, 'serviceMaterial':service_material, 'objectives': item['objectives'],
            'studentEvidence': item['evidence'], 'expertReviewed': False}
