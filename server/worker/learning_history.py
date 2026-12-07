"""기존 원본 기록의 날짜별 집계. 시간은 세션 시작일 기준이며 자정 분할을 추정하지 않는다."""
from service_auth import CurrentUser
from datetime import date,datetime,time,timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter,Depends,Query

from database import connect_db
from local_study import document_local_header,seconds_at
from source_storage import fail

router=APIRouter(tags=['로컬 개발용 기록·캘린더'],dependencies=[Depends(document_local_header)])


def date_range(start,end,timezone):
    if end<start or (end-start).days>92:
        fail(422,'INVALID_DATE_RANGE','시작일~종료일은 순서대로 최대 93일이어야 합니다.')
    zone=ZoneInfo(timezone)
    return datetime.combine(start,time.min,zone),datetime.combine(end+timedelta(days=1),time.min,zone)


@router.get('/dev/calendar')
def calendar(user: CurrentUser,startDate: date,endDate: date):
    begin,end=date_range(startDate,endDate,user['timezone'])
    zone=ZoneInfo(user['timezone'])
    days={}
    for offset in range((endDate-startDate).days+1):
        d=startDate+timedelta(days=offset)
        days[d.isoformat()]={'date':d,'sessionCount':0,'activeSeconds':0,'submissionCount':0,
                             'questionCount':0,'correctCount':0,'evaluationCount':0,'recallCount':0,'reviewDueCount':0}
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        now=c.execute('SELECT clock_timestamp() AS now').fetchone()['now']
        rows=c.execute('SELECT * FROM public.learning_sessions WHERE owner_id=%s AND '
                        'COALESCE(started_at,created_at)>=%s AND COALESCE(started_at,created_at)<%s',
                        (user['id'],begin,end)).fetchall()
        for r in rows:
            d=days[(r['started_at'] or r['created_at']).astimezone(zone).date().isoformat()]
            d['sessionCount']+=1;d['activeSeconds']+=seconds_at(r,now)
        # 각 원천을 따로 집계하여 세션×제출×문항 JOIN으로 건수가 증폭되지 않게 한다.
        specs=[('artifact_submissions','submitted_at','submissionCount',''),
               ('evaluation_results','completed_at','evaluationCount',''),
               ('recall_attempts','submitted_at','recallCount',"AND status IN ('SUBMITTED','EVALUATED')"),
               ('review_tasks','due_at','reviewDueCount',"AND status='SCHEDULED'")]
        for table,column,key,condition in specs:
            rows=c.execute(f'SELECT ({column} AT TIME ZONE %s)::date AS day,count(*) AS n FROM public.{table} '
                           f'WHERE owner_id=%s AND {column}>=%s AND {column}<%s {condition} GROUP BY day',
                           (user['timezone'],user['id'],begin,end)).fetchall()
            for r in rows: days[r['day'].isoformat()][key]=r['n']
        rows=c.execute('SELECT (r.submitted_at AT TIME ZONE %s)::date AS day,count(i.id) AS n, '
                        'count(i.id) FILTER(WHERE i.is_correct) AS correct FROM public.assessment_runs r '
                        'JOIN public.assessment_items i ON i.run_id=r.id AND i.owner_id=r.owner_id '
                        "WHERE r.owner_id=%s AND r.status='COMPLETED' AND r.submitted_at>=%s AND r.submitted_at<%s GROUP BY day",
                        (user['timezone'],user['id'],begin,end)).fetchall()
        for r in rows:
            d=days[r['day'].isoformat()];d['questionCount']=r['n'];d['correctCount']=r['correct']
    return {'timezone':user['timezone'],'timeAttribution':'SESSION_START_DATE','serverNow':now,'items':list(days.values())}


@router.get('/dev/history')
def history(user: CurrentUser,startDate: date,endDate: date,
            limit: Annotated[int,Query(ge=1,le=100)]=50,offset: Annotated[int,Query(ge=0)]=0):
    begin,end=date_range(startDate,endDate,user['timezone'])
    # 식별자/상태/시각만 반환. 파일 경로나 AI 원본을 히스토리에 복제하지 않는다.
    sources=[('learning_sessions','COALESCE(started_at,created_at)','SESSION','timer_status'),
             ('artifact_submissions','submitted_at','SUBMISSION',"'SUBMITTED'"),
             ('assessment_runs','submitted_at','QUESTION_RUN','status'),
             ('evaluation_results','completed_at','EVALUATION','status'),
             ('recall_attempts','submitted_at','RECALL','status'),
             ('review_tasks','due_at','REVIEW','status')]
    sql=[];params=[]
    for table,column,kind,status in sources:
        sql.append(f'SELECT id AS "recordId",%s::text AS kind,{column} AS "occurredAt",{status}::text AS status '
                   f'FROM public.{table} WHERE owner_id=%s AND {column}>=%s AND {column}<%s')
        params.extend([kind,user['id'],begin,end])
    with connect_db() as c:
        rows=c.execute('SELECT * FROM ('+' UNION ALL '.join(sql)+') events ORDER BY "occurredAt" DESC,kind,"recordId" '
                        'LIMIT %s OFFSET %s',(*params,limit+1,offset)).fetchall()
    return {'timezone':user['timezone'],'items':rows[:limit],'hasMore':len(rows)>limit}
