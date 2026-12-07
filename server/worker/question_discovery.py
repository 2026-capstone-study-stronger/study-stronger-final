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
from review_difficulty import difficulty_snapshot
from service_auth import CurrentUser
from source_storage import fail

router = APIRouter()
COLLECTION_POLICY = 'unit-concept-coverage-v1'
SELECT = """SELECT v.id,v.question_id,v.version_no,v.subject_id,v.unit_id,v.format,v.prompt_text,v.choices,
 v.import_payload,v.source_correct_rate,v.correct_rate_source,v.correct_rate_source_url,v.content_mode,
 q.source_type,q.source_key,q.source_metadata,u.name AS unit_name,u.code AS unit_code,
 COALESCE(p.id,u.id) AS course_id,COALESCE(p.name,u.name) AS course_name,
 d.difficulty AS manual_difficulty,d.reviewed_by AS difficulty_reviewed_by,d.reason AS difficulty_reason
 FROM public.questions q JOIN LATERAL(SELECT * FROM public.question_versions
 WHERE question_id=q.id ORDER BY version_no DESC LIMIT 1)v ON true
 JOIN public.learning_units u ON u.id=v.unit_id LEFT JOIN public.learning_units p ON p.id=u.parent_unit_id
 LEFT JOIN question_mapping.review_difficulties d ON d.question_version_id=v.id
 WHERE q.status='ACTIVE' AND v.delivery_ready"""


def progress(c, owner):
    rows = c.execute("SELECT i.question_id,count(*) AS attempts,max(i.graded_at) AS last_at,"
                     "(array_agg(i.is_correct ORDER BY i.graded_at DESC,i.id DESC))[1] AS last_correct "
                     "FROM public.assessment_items i JOIN public.assessment_runs r ON r.id=i.run_id AND r.owner_id=i.owner_id "
                     "WHERE i.owner_id=%s AND r.status='COMPLETED' GROUP BY i.question_id", (owner,)).fetchall()
    return {r['question_id']: r for r in rows}


def library(c, owner, course=None, unit=None):
    conditions, params = [], []
    if course: conditions.append('AND COALESCE(p.id,u.id)=%s');params.append(course)
    if unit: conditions.append('AND u.id=%s');params.append(unit)
    rows = c.execute(SELECT + ' ' + ' '.join(conditions) + ' ORDER BY q.source_key',params).fetchall()
    dp = policy(c, 'DIFFICULTY')
    names = {r['code']: r['name'] for r in c.execute('SELECT code,name FROM public.concepts WHERE is_active').fetchall()}
    history = progress(c, owner)
    for r in rows:
        r['level'] = difficulty_snapshot(r, dp)
        r['progress'] = history.get(r['question_id'], {})
        codes = (r.get('import_payload') or {}).get('conceptCodes') or []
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
    reasons=[f"{r['unit_name']}의 {r['concept_name']} 개념을 연습할 수 있어요.",f"실측 정답률과 현재 분류 기준에 따른 {label} 문제예요."]
    if history.get('last_correct') is False:reasons.append('최근 풀이에서 틀린 문제라 다시 확인하기 좋아요.')
    elif not history:reasons.append('아직 풀지 않은 문제예요.')
    else:reasons.append('이전에 푼 개념을 다시 확인할 수 있어요.')
    if collection:reasons.insert(0,'단원 핵심 개념과 난이도를 골고루 담기 위해 고른 대표 문항이에요.')
    value.update(unitName=r['unit_name'],courseName=r['course_name'],primaryConceptName=r['concept_name'],
                 difficulty=level['difficulty'],difficultyLabel=label,difficultyPolicyId=level['policyId'],
                 recommendationReasons=reasons,progress={'attempts':history.get('attempts',0),'lastIsCorrect':history.get('last_correct'),'lastAttemptAt':history.get('last_at')},
                 ratingStatus='NOT_CONFIGURED')
    return value


@router.get('/dev/questions/catalog')
def catalog(user:CurrentUser):
    with connect_db() as c,c.transaction():
        rows,dp=library(c,user['id']);units={};courses={}
        for r in rows:
            course=courses.setdefault(str(r['course_id']),{'courseId':r['course_id'],'name':r['course_name'],'questionCount':0,'units':[]});course['questionCount']+=1
            u=units.setdefault(str(r['unit_id']),{'unitId':r['unit_id'],'code':r['unit_code'],'name':r['unit_name'],'questionCount':0,'courseId':str(r['course_id'])});u['questionCount']+=1
        for u in units.values():courses[u.pop('courseId')]['units'].append(u)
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
    with connect_db() as c,c.transaction():rows,dp=library(c,user['id'],courseId,unitId)
    if collectionKey:
        rows=representative_set([r for r in rows if r['unit_code']==collectionKey])
        if not rows:fail(404,'COLLECTION_NOT_FOUND','현재 조건에서 제공하는 문제집이 없습니다.')
    else:
        rows.sort(key=lambda r:(0 if r['progress'].get('last_correct') is False else 1 if not r['progress'] else 2,
                                abs(float(r['source_correct_rate'] or 0)-.6),r['source_key']))
    if difficulty!='ALL':rows=[r for r in rows if r['level']['difficulty']==difficulty]
    return {'items':[public_question(r,collection=bool(collectionKey)) for r in rows[offset:offset+limit]],
            'hasMore':len(rows)>offset+limit,'total':len(rows),'difficultyPolicyId':dp['id'],'collectionPolicyId':COLLECTION_POLICY if collectionKey else None}
