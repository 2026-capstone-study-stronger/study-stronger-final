"""Authenticated unit browsing and representative sets; no Rating calculation."""
from collections import Counter
import hashlib
import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from database import connect_db
from learning_context import policy
from question_delivery import question_view
import recommendations
from review_difficulty import difficulty_snapshot
from service_auth import CurrentUser
from source_storage import fail

router = APIRouter()
COLLECTION_POLICY = 'unit-concept-coverage-v1'
LIBRARY_FROM = """
 FROM public.questions q JOIN LATERAL (
   SELECT * FROM public.question_versions
   WHERE question_id=q.id ORDER BY version_no DESC LIMIT 1
 ) v ON true
 JOIN public.learning_units u ON u.id=v.unit_id
 LEFT JOIN public.learning_units p ON p.id=u.parent_unit_id
"""
PUBLISHED = "WHERE q.status='ACTIVE' AND v.delivery_ready"
LIBRARY_SELECT = """SELECT v.id,v.question_id,v.unit_id,v.format,v.choices,
 v.import_payload->'conceptCodes' AS concept_codes,
 v.source_correct_rate,v.correct_rate_source,v.correct_rate_source_url,
 q.source_key,u.name AS unit_name,u.code AS unit_code,
 COALESCE(p.name,u.name) AS course_name,
 d.difficulty AS manual_difficulty,d.reviewed_by AS difficulty_reviewed_by,d.reason AS difficulty_reason
""" + LIBRARY_FROM + """
 LEFT JOIN question_mapping.review_difficulties d ON d.question_version_id=v.id
""" + PUBLISHED

CATALOG_SELECT = """SELECT u.id AS unit_id,u.code AS unit_code,u.name AS unit_name,
 COALESCE(p.id,u.id) AS course_id,COALESCE(p.name,u.name) AS course_name,count(*) AS question_count
""" + LIBRARY_FROM + PUBLISHED + """
 GROUP BY u.id,u.code,u.name,p.id,p.name
 ORDER BY min(q.source_key)
"""


def progress(c, owner):
    rows = c.execute("SELECT i.question_id,count(*) AS attempts,max(i.graded_at) AS last_at,"
                     "(array_agg(i.is_correct ORDER BY i.graded_at DESC,i.id DESC))[1] AS last_correct "
                     "FROM public.assessment_items i JOIN public.assessment_runs r ON r.id=i.run_id AND r.owner_id=i.owner_id "
                     "WHERE i.owner_id=%s AND r.status='COMPLETED' GROUP BY i.question_id", (owner,)).fetchall()
    return {r['question_id']: r for r in rows}


def library(c, owner, course=None, unit=None, collection_key=None):
    conditions, params = [], []
    if course: conditions.append('AND COALESCE(p.id,u.id)=%s');params.append(course)
    if unit: conditions.append('AND u.id=%s');params.append(unit)
    if collection_key:
        conditions.append('AND u.code=%s')
        params.append(collection_key)
    rows = c.execute(LIBRARY_SELECT + ' ' + ' '.join(conditions) + ' ORDER BY q.source_key', params).fetchall()
    dp = policy(c, 'DIFFICULTY')
    names = {r['code']: r['name'] for r in c.execute('SELECT code,name FROM public.concepts WHERE is_active').fetchall()}
    history = progress(c, owner)
    for r in rows:
        r['level'] = difficulty_snapshot(r, dp)
        r['progress'] = history.get(r['question_id'], {})
        codes = r['concept_codes'] or []
        r['primary'] = codes[0] if codes else ''
        r['concept_name'] = names.get(r['primary'], r['unit_name'])
    return rows, dp


def representative_set(rows, size=10):
    """Deterministic concept and level coverage, not an expert importance claim."""
    rest, selected, concepts, levels = list(rows), [], set(), Counter()
    while rest and len(selected) < size:
        def rank(r):
            rate = float(r['source_correct_rate']) if r['source_correct_rate'] is not None else .5
            return (r['primary'] in concepts, levels[r['level']['difficulty']], abs(rate-.6),r['source_key'])
        r=min(rest,key=rank);rest.remove(r);selected.append(r);concepts.add(r['primary']);levels[r['level']['difficulty']]+=1
    return selected


def public_question(r, *, collection=False):
    value=question_view(r);level=r['level'];history=r['progress']
    label={'EASY':'쉬움','MEDIUM':'보통','HARD':'어려움','UNKNOWN':'미정'}[level['difficulty']]
    ranking=r.get('ranking')
    reasons=[f"{r['unit_name']}의 {r['concept_name']} 개념을 연습할 수 있어요."]
    if ranking:
        reasons.extend(recommendations.reasons(ranking['signals']))
    else:
        reasons.append(f"실측 정답률과 현재 분류 기준에 따른 {label} 문제예요.")
        if history.get('last_correct') is False:reasons.append('최근 풀이에서 틀린 문제라 다시 확인하기 좋아요.')
        elif not history:reasons.append('아직 풀지 않은 문제예요.')
        else:reasons.append('이전에 푼 개념을 다시 확인할 수 있어요.')
    if collection:reasons.insert(0,'단원 핵심 개념과 난이도를 골고루 담기 위해 고른 대표 문항이에요.')
    value.update(unitName=r['unit_name'],courseName=r['course_name'],primaryConceptName=r['concept_name'],
                 difficulty=level['difficulty'],difficultyLabel=label,difficultyPolicyId=level['policyId'],
                 recommendationReasons=reasons,progress={'attempts':history.get('attempts',0),'lastIsCorrect':history.get('last_correct'),'lastAttemptAt':history.get('last_at')},
                 ratingStatus='NOT_CONFIGURED')
    if ranking:value['recommendation']={'policyId':recommendations.POLICY_ID,'score':ranking['score'],'signals':ranking['signals']}
    return value


def rank_for_student(c, owner, rows):
    """Order the 추천 list by evidence only: recent evaluation, per-concept BKT, then solving history."""
    targets = {row['code']: float(row['target']) for row in c.execute(
        'SELECT code,public.review_target_rate(mastery,artifact_level) AS target '
        'FROM public.review_rank_profile(%s)', (owner,)).fetchall()}
    evaluations=recommendations.recent_evaluation_signals(c,owner)
    mastery=recommendations.learner_mastery(c,owner,{r['primary'] for r in rows})
    ranked=[]
    for r in rows:
        signals,score=[],0.0
        evaluated=evaluations.get(r['primary'])
        if evaluated:
            score+=2;signals.append({'code':'RECENT_EVALUATION_CONCEPT','role':evaluated['role']})
        level=r['level']['difficulty'] if r['level']['difficulty'] in recommendations.LEVELS else None
        fit_score,fit_signals=recommendations.difficulty_terms(level,source_level=evaluated and evaluated['sourceLevel'],
                                                                bkt=mastery.get(r['primary']))
        score+=fit_score;signals+=fit_signals
        history=r['progress']
        state='WRONG' if history.get('last_correct') is False else 'UNSEEN' if not history else 'SOLVED'
        score+={'WRONG':2,'UNSEEN':1,'SOLVED':0}[state];signals.append({'code':'HISTORY','state':state})
        r['ranking']={'score':round(score,6),'signals':signals}
        rate = r['source_correct_rate']
        distance = abs(float(rate) - targets.get(r['primary'], .6)) if rate is not None else float('inf')
        priority = ({'WRONG': 0, 'UNSEEN': 1, 'SOLVED': 2}[state], evaluated is None,
                    distance, -score, r['source_key'])
        ranked.append((priority, r))
    return [row for _, row in sorted(ranked, key=lambda item: item[0])]


@router.get('/dev/questions/catalog')
def catalog(user:CurrentUser):
    with connect_db() as c,c.transaction():
        rows = c.execute(CATALOG_SELECT).fetchall()
        dp = policy(c, 'DIFFICULTY')
    courses = {}
    for row in rows:
        course = courses.setdefault(row['course_id'], {
            'courseId': row['course_id'], 'name': row['course_name'], 'questionCount': 0, 'units': [],
        })
        course['questionCount'] += row['question_count']
        course['units'].append({
            'unitId': row['unit_id'], 'code': row['unit_code'], 'name': row['unit_name'],
            'questionCount': row['question_count'],
        })
    return {'courses':list(courses.values()),'difficultyPolicyId':dp['id'],
            'difficultyNote':'실측 정답률에 기반한 연습용 난이도입니다. Rating 점수는 아직 반영하지 않습니다.'}


@router.get('/dev/questions/collections')
def collections(user:CurrentUser,courseId:UUID|None=None,unitId:UUID|None=None):
    with connect_db() as c,c.transaction():rows,dp=library(c,user['id'],courseId,unitId)
    groups={}
    for r in rows:groups.setdefault(r['unit_code'],[]).append(r)
    result=[]
    for code, group in groups.items():
        chosen=representative_set(group)
        result.append({'collectionKey':code,'title':group[0]['unit_name']+' 핵심 개념 문제집',
          'description':'승인된 기출에서 서로 다른 주개념과 난이도를 골고루 선택했어요.',
          'selectionBasis':'개념 다양성·난이도 균형에 따른 자동 대표 선정','policyId':COLLECTION_POLICY,
          'collectionVersion':hashlib.sha256(json.dumps([(str(r['question_id']),str(r['id'])) for r in chosen]).encode()).hexdigest()[:16],
          'unitId':group[0]['unit_id'],'courseName':group[0]['course_name'],'questionCount':len(chosen),
          'completedCount':sum(bool(r['progress']) for r in chosen),'conceptCount':len({r['primary'] for r in chosen}),
          'difficultyCounts':dict(Counter(r['level']['difficulty'] for r in chosen))})
    return {'items':result}


@router.get('/dev/questions/explore')
def explore(user:CurrentUser,courseId:UUID|None=None,unitId:UUID|None=None,
            difficulty:Literal['ALL','EASY','MEDIUM','HARD','UNKNOWN']='ALL',collectionKey:str|None=None,
            limit:Annotated[int,Query(ge=1,le=50)]=20,offset:Annotated[int,Query(ge=0)]=0):
    with connect_db() as c,c.transaction():
        # Ranking and page details must see the same versions if publication runs concurrently.
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        rows,dp=library(c,user['id'],courseId,unitId,collectionKey)
        if collectionKey:
            rows=representative_set(rows)
            if not rows:fail(404,'COLLECTION_NOT_FOUND','현재 조건에서 제공하는 문제집이 없습니다.')
        else:
            rows=rank_for_student(c,user['id'],rows)
        if difficulty!='ALL':rows=[r for r in rows if r['level']['difficulty']==difficulty]
        page = rows[offset:offset+limit]
        if page:
            details = c.execute(
                'SELECT v.id,v.version_no,v.subject_id,v.prompt_text,v.import_payload,v.content_mode,'
                'q.source_type,q.source_metadata FROM public.question_versions v '
                'JOIN public.questions q ON q.id=v.question_id WHERE v.id=ANY(%s)',
                ([row['id'] for row in page],),
            ).fetchall()
            by_id = {row['id']: row for row in details}
            for row in page:
                row.update(by_id[row['id']])
    return {'items':[public_question(r,collection=bool(collectionKey)) for r in page],
            'hasMore':len(rows)>offset+limit,'total':len(rows),'difficultyPolicyId':dp['id'],'collectionPolicyId':COLLECTION_POLICY if collectionKey else None,
            'recommendationPolicyId':None if collectionKey else recommendations.POLICY_ID}
