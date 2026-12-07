"""사전 등록 문제은행과 독립 평가."""
from service_auth import CurrentUser
import re
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from pydantic import Field, model_validator

from database import connect_db
from feature_common import payload_hash
from local_study import StrictModel, document_local_header, request_lock
from source_storage import fail
from source_storage import verified_path
from local_study_config import local_study_settings
from question_delivery import question_view
import rating

router = APIRouter(tags=['로컬 개발용 문제은행'], dependencies=[Depends(document_local_header)])


def canonical_answer(format, value):
    """INTEGER는 부호/선행 0 정규화. CHOICE는 보기 ID 비교. 수식 동치는 미지원."""
    value = value.strip()
    if format == 'INTEGER':
        if not re.fullmatch(r'[+-]?[0-9]{1,128}',value):
            fail(422,'INTEGER_ANSWER_REQUIRED','정수 답안을 입력하세요. 분수·소수·수식은 지원하지 않습니다.')
        return str(int(value))
    if format == 'CHOICE':
        return value
    fail(422,'UNSUPPORTED_ANSWER_FORMAT','지원하지 않는 정답 형식입니다.')


def question_public(row):
    return question_view(row)


QUESTION_SELECT = ('SELECT v.*,q.source_type,q.source_key,q.source_metadata FROM public.question_versions v JOIN public.questions q ON q.id=v.question_id '
                   "WHERE q.status='ACTIVE' AND v.delivery_ready AND v.version_no=(SELECT max(v2.version_no) FROM public.question_versions v2 WHERE v2.question_id=q.id) ")


@router.get('/dev/questions')
def list_questions(user: CurrentUser, subjectId: UUID | None=None, unitId: UUID | None=None,
                   conceptCode: str | None=None,
                   limit: Annotated[int,Query(ge=1,le=100)]=20,offset: Annotated[int,Query(ge=0)]=0):
    conditions,params=[],[]
    if subjectId: conditions.append('AND v.subject_id=%s');params.append(subjectId)
    if unitId: conditions.append('AND v.unit_id=%s');params.append(unitId)
    if conceptCode:
        conditions.append('AND EXISTS(SELECT 1 FROM public.question_version_concepts vc JOIN public.concepts pc '
                          'ON pc.id=vc.concept_id WHERE vc.question_version_id=v.id AND pc.code=%s)')
        params.append(conceptCode)
    with connect_db() as c:
        rows=c.execute(QUESTION_SELECT+' '.join(conditions)+' ORDER BY q.created_at DESC,q.id LIMIT %s OFFSET %s',
                        (*params,limit+1,offset)).fetchall()
    return {'items':[question_public(r) for r in rows[:limit]],'hasMore':len(rows)>limit}


def recommended_questions(c, concept_code, target_rate, limit):
    return c.execute(QUESTION_SELECT +
        ' AND EXISTS(SELECT 1 FROM public.question_version_concepts vc JOIN public.concepts pc '
        'ON pc.id=vc.concept_id WHERE vc.question_version_id=v.id AND pc.code=%s) '
        'ORDER BY abs(v.source_correct_rate-%s) NULLS LAST,q.id LIMIT %s',
        (concept_code, target_rate, limit)).fetchall()


@router.get('/dev/questions/coverage')
def question_coverage(user: CurrentUser):
    with connect_db() as c:
        row = c.execute('WITH latest AS (SELECT DISTINCT ON (question_id) * FROM public.question_versions '
                        'ORDER BY question_id,version_no DESC) SELECT count(*) AS total, '
                        'count(v.source_correct_rate) AS with_rate, '
                        "count(*) FILTER(WHERE q.status='ACTIVE' AND v.delivery_ready) AS published, "
                        'count(*) FILTER(WHERE EXISTS(SELECT 1 FROM question_mapping.qm_jobs j '
                        'JOIN question_mapping.qm_question_concepts qc ON qc.job_id=j.id '
                        "WHERE j.source_key=q.source_key AND j.version=v.version_no AND qc.status='CONFIRMED')) AS classified "
                        'FROM latest v JOIN public.questions q ON q.id=v.question_id').fetchone()
    total = row['total']
    return {'total': total, 'withCorrectRate': row['with_rate'], 'published': row['published'],
            'classified': row['classified'], 'approved': row['classified'], 'classificationCompleted': row['classified'], 'withoutCorrectRate': total-row['with_rate'],
            'classifiedPercent': round(100*row['classified']/total, 2) if total else 0,
            'approvedPercent': round(100*row['classified']/total, 2) if total else 0,
            'withCorrectRatePercent': round(100*row['with_rate']/total, 2) if total else 0,
            'publishedPercent': round(100*row['published']/total, 2) if total else 0}


@router.get('/dev/questions/recommendations')
def recommend_questions(user: CurrentUser, conceptCode: str,
                        targetCorrectRate: Annotated[float, Query(ge=0, le=1)]=0.6,
                        limit: Annotated[int, Query(ge=1, le=20)]=3):
    with connect_db() as c:
        rows = recommended_questions(c, conceptCode, targetCorrectRate, limit)
    return {'items': [question_public(r) for r in rows], 'conceptCode': conceptCode}


@router.get('/dev/reviews/{review_id}/questions')
def review_questions(review_id: UUID, user: CurrentUser,
                     targetCorrectRate: Annotated[float, Query(ge=0, le=1)]=0.6,
                     limit: Annotated[int, Query(ge=1, le=20)]=3):
    with connect_db() as c:
        review = c.execute('SELECT r.id,pc.code,pc.name FROM public.review_tasks r '
                           'JOIN public.concepts pc ON pc.id=r.concept_id '
                           "WHERE r.owner_id=%s AND r.id=%s AND r.status<>'CANCELLED'",
                           (user['id'], review_id)).fetchone()
        if not review: fail(404, 'REVIEW_NOT_FOUND', '복습 기록이 없습니다.')
        rows = recommended_questions(c, review['code'], targetCorrectRate, limit)
    return {'reviewId': review_id, 'conceptId': review['code'], 'conceptName': review['name'],
            'items': [question_public(r) for r in rows]}


def submission_concepts(c, owner, submission_id, *, item_index=None):
    owned = c.execute('SELECT id FROM public.artifact_submissions WHERE owner_id=%s AND id=%s',
                      (owner, submission_id)).fetchone()
    if not owned: fail(404, 'SUBMISSION_NOT_FOUND', '제출 기록이 없습니다.')
    item_filter = 'AND item_index=%s ' if item_index is not None else ''
    params = (owner, submission_id, owner, submission_id)
    if item_index is not None:
        params += (item_index,)
    evaluations = c.execute('SELECT DISTINCT ON (item_index) api_payload FROM public.evaluation_results '
                           'WHERE owner_id=%s AND submission_id=%s AND api_payload IS NOT NULL '
                           "AND job_id=(SELECT id FROM public.processing_jobs WHERE owner_id=%s AND submission_id=%s "
                           "AND job_kind='EVALUATION' ORDER BY created_at DESC,id DESC LIMIT 1) "
                           + item_filter + 'ORDER BY item_index,created_at DESC,id DESC', params).fetchall()
    codes = set()
    for row in evaluations:
        ev = row['api_payload'].get('evaluation') or {}
        for item in ev.get('weakConcepts') or []:
            code = item.get('conceptId')
            if isinstance(code, str): codes.add(code)
        if not ev.get('weakConcepts') and ev.get('mainConceptId'):
            codes.add(ev['mainConceptId'])
    return sorted(codes)


@router.get('/dev/submissions/{submission_id}/review-questions')
def submission_review_questions(submission_id: UUID, user: CurrentUser,
                                targetCorrectRate: Annotated[float, Query(ge=0, le=1)]=0.6,
                                itemIndex: Annotated[int | None, Query(ge=0)]=None):
    with connect_db() as c:
        codes = submission_concepts(c, user['id'], submission_id, item_index=itemIndex)
        questions = {}
        for code in sorted(codes):
            for row in recommended_questions(c, code, targetCorrectRate, 3):
                questions.setdefault(str(row['question_id']), question_public(row))
    return {'submissionId': submission_id, 'items': list(questions.values())[:20]}


@router.get('/dev/questions/{question_id}/versions/{version_id}/prompt/{position}')
def prompt_image(question_id: UUID, version_id: UUID, position: int, user: CurrentUser):
    with connect_db() as c:
        # A historic version is readable only through that user's pinned run.
        allowed = c.execute(QUESTION_SELECT + ' AND q.id=%s AND v.id=%s', (question_id, version_id)).fetchone()
        if not allowed:
            allowed = c.execute('SELECT id FROM public.assessment_items WHERE owner_id=%s '
                                'AND question_id=%s AND question_version_id=%s',
                                (user['id'], question_id, version_id)).fetchone()
        if not allowed: fail(404, 'QUESTION_NOT_FOUND', '제공 중인 문제가 없습니다.')
        asset = c.execute('SELECT f.* FROM public.question_version_assets a JOIN public.file_assets f ON f.id=a.file_asset_id '
                          "WHERE a.question_version_id=%s AND a.role='PROMPT' AND a.position_no=%s AND f.status='READY'",
                          (version_id, position)).fetchone()
        if not asset: fail(404, 'QUESTION_IMAGE_NOT_FOUND', '문제 이미지가 없습니다.')
    return FileResponse(verified_path(local_study_settings(), asset), media_type=asset['mime_type'],
                        headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


from question_discovery import router as discovery_router
for discovery_route in discovery_router.routes:
    router.add_api_route(discovery_route.path, discovery_route.endpoint, methods=list(discovery_route.methods))


@router.get('/dev/questions/{question_id}')
def get_question(question_id: UUID,user: CurrentUser):
    with connect_db() as c:
        row=c.execute(QUESTION_SELECT+' AND q.id=%s',(question_id,)).fetchone()
        if not row: fail(404,'QUESTION_NOT_FOUND','제공 중인 문제가 없습니다.')
        return question_public(row)


class RunCreate(StrictModel):
    clientRequestId: UUID
    questionIds: list[UUID] | None=Field(default=None,min_length=1,max_length=50)
    reviewId: UUID | None=None
    sourceSubmissionId: UUID | None=None
    sessionId: UUID | None=None
    difficulty: Literal['EASY','MEDIUM','HARD','UNKNOWN','ALL']='ALL'
    count: int=Field(default=5,ge=1,le=50,strict=True)
    conceptKeys: list[str]=Field(default_factory=list,max_length=100)
    reviewTaskId: UUID | None=None
    ratingMode: Literal['PRACTICE','RATED']='PRACTICE'

    @model_validator(mode='after')
    def unique_questions(self):
        if (self.sessionId is None) == (self.questionIds is None):
            raise ValueError('sessionId 또는 questionIds 중 하나를 선택하세요.')
        if self.questionIds and len(self.questionIds)!=len(set(self.questionIds)):
            raise ValueError('같은 문제를 한 회차에 중복 출제할 수 없습니다.')
        if not self.sessionId and (self.conceptKeys or self.reviewTaskId or self.difficulty!='ALL'):
            raise ValueError('복습 조건은 sessionId와 함께 사용하세요.')
        if len(self.conceptKeys)!=len(set(self.conceptKeys)):
            raise ValueError('개념 필터는 중복될 수 없습니다.')
        if self.sessionId and (self.reviewId or self.sourceSubmissionId):
            raise ValueError('sessionId 회차는 reviewTaskId를 사용하세요.')
        if self.ratingMode == 'RATED' and (self.sessionId or self.reviewId or self.sourceSubmissionId):
            raise ValueError('레이팅 평가에는 독립 평가 문항을 지정하세요.')
        return self


def run_row(c,run_id,lock=False,*,owner):
    row=c.execute('SELECT * FROM public.assessment_runs WHERE owner_id=%s AND id=%s'+(' FOR UPDATE' if lock else ''),
                   (owner,run_id)).fetchone()
    if not row: fail(404,'RUN_NOT_FOUND','문제 풀이 기록이 없습니다.')
    return row


def run_items(c,run_id,*,owner):
    return c.execute('SELECT i.id AS item_id,i.position_no,i.is_correct,i.graded_at,v.*,q.source_type,q.source_key,q.source_metadata,a.answer_text '
                     'FROM public.assessment_items i JOIN public.question_versions v ON v.id=i.question_version_id '
                     'JOIN public.questions q ON q.id=i.question_id LEFT JOIN public.assessment_answer_revisions a '
                     'ON a.assessment_item_id=i.id AND a.owner_id=i.owner_id WHERE i.run_id=%s AND i.owner_id=%s ORDER BY i.position_no',
                     (run_id,owner)).fetchall()


def run_public(c,row):
    completed=row['status']=='COMPLETED'
    rating_items = rating.rating_results(c, row)
    items=[]
    for r in run_items(c,row['id'],owner=row['owner_id']):
        item={**question_public(r),'itemId':r['item_id'],'position':r['position_no'],
              'answer':r['answer_text'],'isCorrect':r['is_correct'],'gradedAt':r['graded_at']}
        if r['item_id'] in rating_items:
            item['ratingResult'] = rating_items[r['item_id']]
            item['questionRating'] = item['ratingResult']['questionRating']
        if completed:
            item.update(correctAnswer=r['answer_spec']['value'],explanation=r['explanation'])
            item['explanationImages'] = [
                {'position': pos, 'url': f"/api/v1/question-runs/{row['id']}/items/{r['item_id']}/explanation/{pos}"}
                for pos, asset in enumerate((r.get('import_payload') or {}).get('assets', []), 1)
                if asset['role'] == 'EXPLANATION']
        from learning_context import installed
        if installed(c):
            from review_selection import delivery_assets
            item['assets']=[{'fileId':a['file_asset_id'],'role':a['role'],
                            'contentUrl':f"/api/v1/question-runs/{row['id']}/items/{r['item_id']}/assets/{a['file_asset_id']}"}
                           for a in delivery_assets(c,r['id'],explanations=completed)]
        items.append(item)
    result={'runId':row['id'],'reviewId':row.get('review_task_id'),'sourceSubmissionId':row.get('source_submission_id'),'status':row['status'],'startedAt':row['started_at'],'submittedAt':row['submitted_at'],
            'items':items,'correctCount':sum(i['isCorrect'] is True for i in items) if completed else None,
            'questionCount':len(items),'ratingStatus':rating.run_status(row, rating_items),
            'ratingMode':row.get('rating_mode','PRACTICE')}
    from learning_context import installed
    if row.get('purpose')=='REVIEW' and installed(c):
        from review_selection import review_provenance
        result['review']=review_provenance(c,row['owner_id'],row['id'],completed=completed)
    return result


@router.post('/dev/question-runs')
def create_run(body: RunCreate,user: CurrentUser):
    with connect_db() as c,c.transaction():
        if body.sessionId:
            from review_selection import create_session_run
            return create_session_run(c,user['id'],body)
        request_lock(c,'question-run',body.clientRequestId,owner=user['id'])
        if body.ratingMode == 'RATED':
            rating.require_installed(c)
            rating.lock_activity(c, user['id'])
        old=c.execute('SELECT * FROM public.assessment_runs WHERE owner_id=%s AND client_request_id=%s',
                       (user['id'],body.clientRequestId)).fetchone()
        if old:
            if old.get('rating_mode','PRACTICE') != body.ratingMode:
                fail(409,'RUN_REQUEST_CONFLICT','같은 요청 ID의 레이팅 반영 여부를 변경할 수 없습니다.')
            if old.get('source_submission_id') != body.sourceSubmissionId:
                fail(409,'RUN_REQUEST_CONFLICT','같은 요청 ID에 다른 제출 기록을 사용할 수 없습니다.')
            if old.get('review_task_id') != body.reviewId:
                fail(409,'RUN_REQUEST_CONFLICT','같은 요청 ID에 다른 복습 기록을 사용할 수 없습니다.')
            if [r['question_id'] for r in run_items(c,old['id'],owner=user['id'])]!=body.questionIds:
                fail(409,'RUN_REQUEST_CONFLICT','같은 요청 ID에 다른 문제 목록을 사용할 수 없습니다.')
            return {**run_public(c,old),'reused':True}
        # 출제 시점에 보이는 버전을 고정한다. 새 버전 등록 후에도 이 회차의 정답 기준은 유지된다.
        versions={}
        for qid in sorted(body.questionIds,key=str):
            question=c.execute("SELECT id FROM public.questions WHERE id=%s AND status='ACTIVE'",(qid,)).fetchone()
            if not question: fail(404,'QUESTION_NOT_FOUND','제공 중인 문제가 없습니다.')
            row=c.execute(QUESTION_SELECT+' AND q.id=%s',(qid,)).fetchone()
            if not row: fail(404,'QUESTION_NOT_FOUND','등록된 문제 버전이 없습니다.')
            versions[qid]=row
        if body.reviewId:
            review=c.execute('SELECT concept_id FROM public.review_tasks WHERE owner_id=%s AND id=%s '
                             "AND status<>'CANCELLED' FOR UPDATE", (user['id'],body.reviewId)).fetchone()
            if not review: fail(404,'REVIEW_NOT_FOUND','복습 기록이 없습니다.')
            for version in versions.values():
                if not c.execute('SELECT 1 FROM public.question_version_concepts WHERE question_version_id=%s AND concept_id=%s',
                                 (version['id'],review['concept_id'])).fetchone():
                    fail(422,'REVIEW_CONCEPT_MISMATCH','복습 개념에 연결된 문항을 선택하세요.')
        if body.sourceSubmissionId:
            codes = submission_concepts(c, user['id'], body.sourceSubmissionId)
            for version in versions.values():
                if not c.execute('SELECT 1 FROM public.question_version_concepts vc JOIN public.concepts pc ON pc.id=vc.concept_id '
                                 'WHERE vc.question_version_id=%s AND pc.code=ANY(%s)', (version['id'],codes)).fetchone():
                    fail(422,'SUBMISSION_CONCEPT_MISMATCH','해당 평가의 복습 개념에 연결된 문항을 선택하세요.')
        row=c.execute('INSERT INTO public.assessment_runs(owner_id,client_request_id,review_task_id,source_submission_id) VALUES(%s,%s,%s,%s) RETURNING *',
                       (user['id'],body.clientRequestId,body.reviewId,body.sourceSubmissionId)).fetchone()
        if body.ratingMode == 'RATED':
            row = c.execute("UPDATE public.assessment_runs SET rating_mode='RATED' "
                            'WHERE owner_id=%s AND id=%s RETURNING *', (user['id'],row['id'])).fetchone()
        for order,qid in enumerate(body.questionIds,start=1):
            item = c.execute('INSERT INTO public.assessment_items(owner_id,run_id,question_id,question_version_id,position_no) '
                      'VALUES(%s,%s,%s,%s,%s) RETURNING id',(user['id'],row['id'],qid,versions[qid]['id'],order)).fetchone()
            if body.ratingMode == 'RATED':
                rating.reserve(c, user['id'], item['id'], versions[qid])
            from learner_model import capture_assessment_context
            capture_assessment_context(c, user['id'], item['id'])
        return {**run_public(c,row),'reused':False}


@router.get('/dev/ratings')
def get_ratings(user: CurrentUser):
    with connect_db() as c:
        return {'items': rating.course_ratings(c, user['id'])}


@router.get('/dev/question-runs')
def list_runs(user: CurrentUser,limit: Annotated[int,Query(ge=1,le=100)]=20,offset: Annotated[int,Query(ge=0)]=0,status:Literal['ALL','IN_PROGRESS','COMPLETED']='ALL'):
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        condition='' if status=='ALL' else ' AND status=%s'
        params=(user['id'],limit+1,offset) if status=='ALL' else (user['id'],status,limit+1,offset)
        rows=c.execute('SELECT * FROM public.assessment_runs WHERE owner_id=%s'+condition+' ORDER BY started_at DESC,id LIMIT %s OFFSET %s',params).fetchall()
        return {'items':[run_public(c,r) for r in rows[:limit]],'hasMore':len(rows)>limit}


@router.get('/dev/question-runs/{run_id}')
def get_run(run_id: UUID,user: CurrentUser):
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        return run_public(c,run_row(c,run_id,owner=user['id']))


@router.get('/dev/question-runs/{run_id}/items/{item_id}/explanation/{position}')
def explanation_image(run_id: UUID, item_id: UUID, position: int, user: CurrentUser):
    with connect_db() as c:
        run = run_row(c, run_id, owner=user['id'])
        if run['status'] != 'COMPLETED':
            fail(409, 'ANSWERS_NOT_SUBMITTED', '답안을 제출한 뒤 해설을 확인할 수 있습니다.')
        asset = c.execute('SELECT f.* FROM public.assessment_items i JOIN public.question_version_assets a '
                          'ON a.question_version_id=i.question_version_id JOIN public.file_assets f ON f.id=a.file_asset_id '
                          "WHERE i.owner_id=%s AND i.run_id=%s AND i.id=%s AND a.role='EXPLANATION' "
                          "AND a.position_no=%s AND f.status='READY'", (user['id'], run_id, item_id, position)).fetchone()
        if not asset: fail(404, 'EXPLANATION_IMAGE_NOT_FOUND', '해설 이미지가 없습니다.')
    return FileResponse(verified_path(local_study_settings(), asset), media_type=asset['mime_type'],
                        headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


class Answer(StrictModel):
    itemId: UUID
    answer: str=Field(min_length=1,max_length=256)


class RunAnswers(StrictModel):
    answers: list[Answer]=Field(min_length=1,max_length=50)

    @model_validator(mode='after')
    def unique_items(self):
        if len(self.answers)!=len({a.itemId for a in self.answers}):
            raise ValueError('문항별 답안은 하나씩 제출하세요.')
        return self


@router.post('/dev/question-runs/{run_id}/answers')
def submit_answers(run_id: UUID,body: RunAnswers,user: CurrentUser):
    digest=payload_hash(sorted([a.model_dump(mode='json') for a in body.answers],key=lambda a:a['itemId']))
    with connect_db() as c,c.transaction():
        rating.lock_activity(c, user['id'])
        row=run_row(c,run_id,lock=True,owner=user['id'])
        if row['status']=='COMPLETED':
            if row['answer_sha256']!=digest: fail(409,'ANSWERS_ALREADY_FINAL','이미 확정한 답안을 바꿀 수 없습니다.')
            from learner_model import observe_assessment_run
            observe_assessment_run(c, user['id'], run_id)
            return {**run_public(c,row),'reused':True}
        items=run_items(c,run_id,owner=user['id'])
        submitted={a.itemId:a.answer for a in body.answers}
        if set(submitted)!={r['item_id'] for r in items}:
            fail(422,'ANSWER_ITEMS_MISMATCH','이번 회차의 모든 문항에 답안을 제출하세요.')
        graded=[]
        for item in items:
            value=canonical_answer(item['format'],submitted[item['item_id']])
            if item['format']=='CHOICE' and value not in {str(ch['id']) for ch in item['choices']}:
                fail(422,'INVALID_CHOICE','등록된 보기 ID를 선택하세요.')
            correct=value==canonical_answer(item['format'],item['answer_spec']['value'])
            graded.append((item,value,correct))
        for item,value,correct in graded:
            c.execute('INSERT INTO public.assessment_answer_revisions(owner_id,assessment_item_id,answer_text,canonical_answer) '
                      'VALUES(%s,%s,%s,%s)',(user['id'],item['item_id'],submitted[item['item_id']],value))
            c.execute('UPDATE public.assessment_items SET is_correct=%s,graded_at=clock_timestamp() WHERE id=%s AND owner_id=%s',
                      (correct,item['item_id'],user['id']))
            if row.get('rating_mode') == 'RATED':
                rating.apply_answer(c, user['id'], item['item_id'], correct)
        row=c.execute("UPDATE public.assessment_runs SET status='COMPLETED',submitted_at=clock_timestamp(),answer_sha256=%s "
                       'WHERE id=%s AND owner_id=%s RETURNING *',(digest,run_id,user['id'])).fetchone()
        from learning_context import installed
        if installed(c):
            c.execute("UPDATE public.review_tasks r SET status='COMPLETED',completed_at=clock_timestamp() "
                      "FROM public.review_task_runs link WHERE link.owner_id=%s AND link.run_id=%s "
                      "AND r.owner_id=link.owner_id AND r.id=link.review_id AND r.status='SCHEDULED'",(user['id'],run_id))
        if row.get('review_task_id'):
            c.execute("UPDATE public.review_tasks SET status='COMPLETED',completed_at=clock_timestamp() "
                      "WHERE owner_id=%s AND id=%s AND status='SCHEDULED'", (user['id'],row['review_task_id']))
        from learner_model import observe_assessment_run
        observe_assessment_run(c, user['id'], run_id)
        return {**run_public(c,row),'reused':False}


def _deliver_asset(c, version_id, asset_id, explanations=False):
    from review_selection import delivery_assets
    from source_storage import verified_path
    from local_study_config import local_study_settings
    if asset_id not in {r['file_asset_id'] for r in delivery_assets(c,version_id,explanations=explanations)}:
        fail(404,'QUESTION_ASSET_NOT_FOUND','제공 가능한 문항 이미지가 없습니다.')
    asset=c.execute('SELECT * FROM public.file_assets WHERE id=%s',(asset_id,)).fetchone()
    return FileResponse(verified_path(local_study_settings(),asset),media_type=asset['mime_type'],
                        headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})


@router.get('/dev/questions/{question_id}/assets/{asset_id}')
def get_question_asset(question_id:UUID,asset_id:UUID,user:CurrentUser):
    with connect_db() as c,c.transaction():
        version=c.execute(QUESTION_SELECT+' AND q.id=%s',(question_id,)).fetchone()
        if not version:fail(404,'QUESTION_NOT_FOUND','제공 중인 문제가 없습니다.')
        return _deliver_asset(c,version['id'],asset_id)


@router.get('/dev/question-runs/{run_id}/items/{item_id}/assets/{asset_id}')
def get_run_asset(run_id:UUID,item_id:UUID,asset_id:UUID,user:CurrentUser):
    with connect_db() as c,c.transaction():
        run=run_row(c,run_id,owner=user['id'])
        item=c.execute('SELECT * FROM public.assessment_items WHERE owner_id=%s AND run_id=%s AND id=%s',
                       (user['id'],run_id,item_id)).fetchone()
        if not item:fail(404,'RUN_ITEM_NOT_FOUND','문제 풀이 문항이 없습니다.')
        return _deliver_asset(c,item['question_version_id'],asset_id,run['status']=='COMPLETED')
