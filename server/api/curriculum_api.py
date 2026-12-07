"""Read-only learning references; legacy service concepts remain unchanged."""
from service_auth import CurrentUser
import json
from uuid import UUID

from fastapi import APIRouter, Depends

from curriculum_mapper import Mapper
from database import connect_db
from local_study import document_local_header
from source_storage import fail

router = APIRouter(tags=['로컬 개발용 학습자료'], dependencies=[Depends(document_local_header)])


@router.get('/dev/curriculum/units')
def units(user: CurrentUser, course: str | None=None):
    with connect_db() as c:
        rows=c.execute('SELECT payload FROM question_mapping.qm_units ORDER BY code').fetchall()
        version=c.execute("SELECT value FROM question_mapping.qm_metadata WHERE key='dataset_version'").fetchone()
    items=[json.loads(r['payload']) for r in rows]
    if course:
        items=[r for r in items if r['course_key']==course]
    return {'datasetVersion':version['value'] if version else None, 'items':items}


@router.get('/dev/curriculum/units/{unit_code}')
def unit_guide(unit_code: str, user: CurrentUser):
    with connect_db() as c:
        unit=c.execute('SELECT payload FROM question_mapping.qm_units WHERE code=%s',(unit_code,)).fetchone()
        if not unit: fail(404,'REFERENCE_UNIT_NOT_FOUND','학습자료의 단원 코드가 없습니다.')
        rows=c.execute('SELECT payload FROM question_mapping.qm_knowledge WHERE unit_code=%s ORDER BY standard_code',
                       (unit_code,)).fetchall()
        concepts=c.execute('SELECT code,name,namespace FROM question_mapping.qm_concepts WHERE unit_code=%s ORDER BY namespace,code',
                           (unit_code,)).fetchall()
        version=c.execute("SELECT value FROM question_mapping.qm_metadata WHERE key='dataset_version'").fetchone()
    references=[json.loads(r['payload']) for r in rows]
    return {'datasetVersion':version['value'],'unit':json.loads(unit['payload']),
            'studyGuide':references[0]['unitGuide'] if references else None,
            'standardsAndGoals':references,'concepts':concepts,
            'reviewStatus':'DRAFT','purpose':'CONTENT_REFERENCE',
            'levelPolicy':'공식 A~E, 자체 학습목표 L1~L3, 산출물 A/B/C는 별개입니다.'}


@router.get('/dev/questions/{question_id}/learning-references')
def question_references(question_id: UUID,user: CurrentUser):
    with connect_db() as c:
        row=c.execute("SELECT q.source_key,v.version_no FROM public.questions q "
                      "JOIN public.question_versions v ON v.question_id=q.id WHERE q.id=%s AND q.status='ACTIVE' AND v.delivery_ready "
                      "AND v.version_no=(SELECT max(v2.version_no) FROM public.question_versions v2 WHERE v2.question_id=q.id) "
                      "ORDER BY v.version_no DESC LIMIT 1",(question_id,)).fetchone()
        if not row: fail(404,'QUESTION_NOT_FOUND','제공 중인 문제가 없습니다.')
        # Current source status is checked above; immutable mapper source snapshots are not a publication authority.
        return Mapper(connection=c).references(row['source_key'],row['version_no'])
