"""원본 사실 기반 기록/캘린더/통계. 점수 계산·예측·EXP·Rating 제외."""
from datetime import date,datetime,time,timedelta
from zoneinfo import ZoneInfo
from learning_history import date_range

# 최신 평가 작업 안에서 각 문항의 마지막 시도만 선택한다. 실패한 최신 시도에
# 과거 성공 점수를 대신 붙이거나, 재평가 전 문항을 현재 통계에 섞지 않는다.
LATEST_EVALUATIONS='''WITH jobs AS (
 SELECT DISTINCT ON(submission_id) id,owner_id FROM public.processing_jobs
 WHERE owner_id=%s AND job_kind='EVALUATION' ORDER BY submission_id,created_at DESC,id DESC
), outcomes AS (
 SELECT DISTINCT ON(o.job_id,coalesce(o.item_index,-1)) o.result_id,o.owner_id
 FROM public.evaluation_job_outcomes o JOIN jobs j ON j.id=o.job_id AND j.owner_id=o.owner_id
 ORDER BY o.job_id,coalesce(o.item_index,-1),o.attempt_no DESC
), selected AS (
 SELECT e.* FROM public.evaluation_results e JOIN outcomes o ON o.result_id=e.id AND o.owner_id=e.owner_id
 UNION ALL
 SELECT e.* FROM public.evaluation_results e JOIN jobs j ON j.id=e.job_id AND j.owner_id=e.owner_id
 WHERE e.contract_version='LEGACY_007' AND NOT EXISTS(
   SELECT 1 FROM public.evaluation_job_outcomes o WHERE o.job_id=j.id AND o.owner_id=j.owner_id)
) '''


def calendar_data(c,user,start,end):
    begin,stop=date_range(start,end,user['timezone']);zone=ZoneInfo(user['timezone'])
    now=c.execute('SELECT clock_timestamp() AS now').fetchone()['now']
    days={}
    for i in range((end-start).days+1):
        d=start+timedelta(days=i)
        days[d.isoformat()]={'date':d.isoformat(),'sessionCount':0,'activeSeconds':0,'submissionCount':0,
                            'evaluationCount':0,'questionCount':0,'correctCount':0,'gradedQuestionCount':0,'recallCount':0,'reviewDueCount':0}
    def day_of(dt):return dt.astimezone(zone).date().isoformat()
    # 전체 세션 중 누적 시간이 있는 항목은 과거 구간 누락 여부도 계산해야 한다.
    sessions=c.execute('SELECT id,started_at,created_at,active_seconds FROM public.learning_sessions '
                       'WHERE owner_id=%s AND COALESCE(started_at,created_at)<%s',(user['id'],stop)).fetchall()
    segments=c.execute('SELECT session_id,started_at,ended_at FROM public.session_activity_segments WHERE owner_id=%s AND started_at<%s',
                       (user['id'],stop)).fetchall()
    closed={};fallback=0
    for seg in segments:
        if seg['ended_at'] is not None:
            closed[seg['session_id']]=closed.get(seg['session_id'],0)+int((seg['ended_at']-seg['started_at']).total_seconds())
        a=max(seg['started_at'],begin);b=min(seg['ended_at'] or now,stop)
        while a<b:
            local=a.astimezone(zone);next_day=datetime.combine(local.date()+timedelta(days=1),time.min,zone)
            boundary=min(b,next_day);key=day_of(a)
            if key in days:days[key]['activeSeconds']+=max(0,int((boundary-a).total_seconds()))
            a=boundary
    for s in sessions:
        key=day_of(s['started_at'] or s['created_at'])
        if key in days:
            days[key]['sessionCount']+=1
            missing=max(0,s['active_seconds']-closed.get(s['id'],0))
            days[key]['activeSeconds']+=missing;fallback+=missing
    specs=[('artifact_submissions','submitted_at','submissionCount',''),
           ('recall_attempts','submitted_at','recallCount',"AND status IN ('SUBMITTED','EVALUATED')"),
           ('review_tasks','due_at','reviewDueCount',"AND status='SCHEDULED'")]
    for table,col,key,cond in specs:
        rows=c.execute(f'SELECT ({col} AT TIME ZONE %s)::date AS d,count(*) AS n FROM public.{table} '
                       f'WHERE owner_id=%s AND {col}>=%s AND {col}<%s {cond} GROUP BY d',
                       (user['timezone'],user['id'],begin,stop)).fetchall()
        for r in rows:days[r['d'].isoformat()][key]=r['n']
    rows=c.execute('SELECT (r.submitted_at AT TIME ZONE %s)::date AS d,count(i.id) AS n,'
                   'count(i.id) FILTER(WHERE i.is_correct IS NOT NULL) AS graded,count(i.id) FILTER(WHERE i.is_correct) AS correct FROM public.assessment_runs r '
                   'JOIN public.assessment_items i ON i.run_id=r.id AND i.owner_id=r.owner_id '
                   "WHERE r.owner_id=%s AND r.status='COMPLETED' AND r.submitted_at>=%s AND r.submitted_at<%s GROUP BY d",
                   (user['timezone'],user['id'],begin,stop)).fetchall()
    for r in rows:days[r['d'].isoformat()].update(questionCount=r['n'],correctCount=r['correct'],gradedQuestionCount=r['graded'])
    rows=c.execute(LATEST_EVALUATIONS+'SELECT (completed_at AT TIME ZONE %s)::date AS d,count(*) AS n FROM selected '
                   'WHERE completed_at>=%s AND completed_at<%s GROUP BY d',(user['id'],user['timezone'],begin,stop)).fetchall()
    for r in rows:days[r['d'].isoformat()]['evaluationCount']=r['n']
    return {'timezone':user['timezone'],'timeAttribution':'SEGMENTS_WITH_LEGACY_START_DATE_FALLBACK',
            'legacyFallbackSeconds':fallback,'serverNow':now,'items':list(days.values())}


def statistics_data(c,user,start,end):
    daily=calendar_data(c,user,start,end);begin,stop=date_range(start,end,user['timezone'])
    keys=['sessionCount','activeSeconds','submissionCount','evaluationCount','questionCount','correctCount','gradedQuestionCount','recallCount']
    totals={k:sum(d[k] for d in daily['items']) for k in keys}
    totals['questionAccuracy']=totals['correctCount']/totals['gradedQuestionCount'] if totals['gradedQuestionCount'] else None
    # 서로 다른 척도/루브릭/판정 상태의 결과를 한 평균으로 합치지 않는다.
    rows=c.execute(LATEST_EVALUATIONS+ ' , latest AS (SELECT v.* FROM public.v_evaluation_statistics v JOIN selected e ON e.id=v.evaluation_id AND e.owner_id=v.owner_id) '
                   'SELECT subject_id AS "subjectId",unit_id AS "unitId",score_scale AS "scoreScale",rubric_version AS "rubricVersion",status AS "resultStatus",'
                   'contract_version AS "contractVersion",'
                   'is_provisional AS "isProvisional",count(*) AS "evaluationCount",'
                   "avg(score_value) FILTER(WHERE status<>'INVALID') AS \"averageScore\","
                   "count(*) FILTER(WHERE grade='A') AS \"gradeACount\",count(*) FILTER(WHERE grade='B') AS \"gradeBCount\",count(*) FILTER(WHERE grade='C') AS \"gradeCCount\" "
                   'FROM latest WHERE completed_at>=%s AND completed_at<%s GROUP BY subject_id,unit_id,score_scale,rubric_version,status,is_provisional,contract_version '
                   'ORDER BY subject_id,unit_id,score_scale,rubric_version,status,is_provisional',(user['id'],begin,stop)).fetchall()
    concepts=c.execute(LATEST_EVALUATIONS+'SELECT c.code AS "conceptId",c.name,count(*) AS "mentionCount" FROM selected e '
                       'JOIN public.evaluation_result_concepts w ON w.evaluation_id=e.id AND w.owner_id=e.owner_id JOIN public.concepts c ON c.id=w.concept_id '
                       "WHERE e.completed_at>=%s AND e.completed_at<%s AND e.status<>'INVALID' GROUP BY c.code,c.name ORDER BY count(*) DESC,c.code",
                       (user['id'],begin,stop)).fetchall()
    return {'startDate':start,'endDate':end,'timezone':user['timezone'],'totals':totals,'evaluationGroups':rows,
            'weakConcepts':concepts,'evaluationSelection':'LATEST_JOB_LATEST_ATTEMPT_PER_ITEM','legacyFallbackSeconds':daily['legacyFallbackSeconds']}
