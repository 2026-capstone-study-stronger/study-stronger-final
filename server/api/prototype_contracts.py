"""계약별 JSON 검증. 점수/등급/EXP/Rating을 새로 산출하지 않는다."""
import copy
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker

FILES={'transcription':'01_transcription.schema.json','evaluation':'02_evaluation_result.schema.json',
       'recall':'04_recall.schema.json','review':'05_review.schema.json','llm':'03_llm_eval_output.schema.json'}
W4='W4_20261026'
AI='AI_20261027'
AI_KINDS={'transcription','evaluation','llm'}

class ContractError(ValueError):
    pass

@lru_cache
def validator(kind,contract_version=W4):
    if kind not in FILES or contract_version not in (W4,AI) or (contract_version==AI and kind not in AI_KINDS):
        raise ContractError('unknown contract or payload kind')
    directory='w4' if contract_version==W4 else 'ai_20261027'
    schema=json.loads((Path(__file__).parent/'contracts'/directory/FILES[kind]).read_text(encoding='utf-8'))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema,format_checker=FormatChecker())

def digest(payload):
    return hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def validate(kind,payload,contract_version=W4):
    # 전사·LLM 출력·실패 결과에는 scoreScale이 없으므로 호출자가 계약 버전을 명시한다.
    selected=validator(kind) if contract_version==W4 else validator(kind,contract_version)
    errors=sorted(selected.iter_errors(payload),key=lambda e:str(list(e.path)))
    if errors:
        # 입력 원문/모델 출력/인증정보는 오류 메시지로 반환하지 않는다.
        e=errors[0]
        raise ContractError(f'{kind}: invalid {".".join(map(str,e.path)) or "$"} ({e.validator})')
    digest(payload)  # NaN/Infinity도 거부한다.
    if kind=='transcription':
        pages=payload['pages']; nums=[x['page'] for x in pages]
        if nums!=list(range(1,len(pages)+1)):raise ContractError('pages must be consecutive from 1')
        if len({(x['fileId'],x['pageInFile']) for x in pages})!=len(pages):raise ContractError('duplicate source page')
        ids=[];low=0
        for item in payload['items']:
            for group in ['printedBlocks','studentBlocks']:
                for b in item[group]:
                    ids.append(b['blockId'])
                    if b['page'] not in nums or int(b['blockId'].split('-')[0][1:])!=b['page']:
                        raise ContractError('block/page mismatch')
                    low+=int(b.get('lowConfidence',False))
        if len(ids)!=len(set(ids)):raise ContractError('duplicate blockId')
        if 'lowConfidenceCount' in payload and payload['lowConfidenceCount']!=low:raise ContractError('lowConfidenceCount mismatch')
    if kind=='evaluation':
        ev=payload.get('evaluation')
        if payload['status']=='COMPLETED' and (not ev or 'completedAt' not in payload):raise ContractError('completed result requires evaluation and time')
        if contract_version==AI and payload['status'] in ('FAILED','REJECTED') and (ev is not None or not payload.get('error')):
            raise ContractError('failed result requires error and null evaluation')
        if ev:
            ids=[x['criterionId'] for x in ev['criteria']]
            if len(ids)!=len(set(ids)):raise ContractError('duplicate criterionId')
            concepts=ev['weakConcepts']
            if len({x['conceptId'] for x in concepts})!=len(concepts):raise ContractError('duplicate weak concept')
            if len({x['priority'] for x in concepts})!=len(concepts):raise ContractError('duplicate concept priority')
            for x in concepts:
                if x.get('masteryScore') is not None and not 0<=x['masteryScore']<=1:raise ContractError('masteryScore out of range')
            if contract_version==AI:
                validate_level3(ev)
        reward=payload.get('reward')
        if reward and (reward.get('totalExp') is not None or reward.get('status') not in (None,'NOT_APPLIED')):
            raise ContractError('EXP is outside this prototype storage contract')
    if kind=='recall':
        qs=payload['questions'];ids=[x['questionNo'] for x in qs]
        if len(ids)!=len(set(ids)):raise ContractError('duplicate questionNo')
        for q in qs:
            if q.get('inputSec') is not None and q['inputSec']<0:raise ContractError('negative inputSec')
        r=payload.get('result')
        if (payload['status']=='COMPLETED') != (r is not None):raise ContractError('result requires COMPLETED')
        if r:
            if r.get('exp') is not None:raise ContractError('EXP excluded')
            if not 0<=r['correctCount']<=r['answeredCount']<=len(qs):raise ContractError('invalid recall counts')
            if sorted(x['questionNo'] for x in r['perQuestion'])!=sorted(ids):raise ContractError('recall result/question mismatch')
    if kind=='review':
        ids=[x['itemId'] for x in payload['items']]
        if len(ids)!=len(set(ids)):raise ContractError('duplicate itemId')
        sub=payload.get('submission');r=payload.get('result')
        if sub:
            if sorted(x['itemId'] for x in sub['answers'])!=sorted(ids):raise ContractError('answer/item mismatch')
            if any(x.get('answerSec') is not None and x['answerSec']<0 for x in sub['answers']):raise ContractError('negative answerSec')
        if r:
            if not sub:raise ContractError('review result requires submission')
            if sorted(x['itemId'] for x in r['results'])!=sorted(ids):raise ContractError('review result/item mismatch')
            if r.get('exp') is not None:raise ContractError('EXP excluded')
    return payload

def validate_level3(ev):
    """AI가 보낸 값을 검증만 한다. 정답이나 점수를 새로 계산하지 않는다."""
    if ev.get('scoreScale')!='LEVEL_3' or ev.get('resultStatus') not in ('VALID','NEEDS_REVIEW'):
        raise ContractError('invalid AI result scale or status')
    score=ev['score']
    if isinstance(score,bool) or score not in (0,1,2,3,4) or ev.get('itemIndex') is None:
        raise ContractError('invalid LEVEL_3 score or itemIndex')
    levels={'충족':2,'부분충족':1,'미충족':0}
    criteria=ev['criteria']
    if any(c['score'] != levels[c['level']] for c in criteria):
        raise ContractError('criterion level/score mismatch')
    overall=[c for c in criteria if c.get('inOverall') is True]
    if len(overall)!=2 or sum(c['score'] for c in overall)!=score:
        raise ContractError('overall criteria/score mismatch')
    if ev['normalizedScore']!=score/4:
        raise ContractError('normalizedScore must equal score/4')
    capped=ev.get('gradeCapped')
    if not isinstance(capped,bool):raise ContractError('gradeCapped is required')
    expected='A' if score==4 else 'B' if score>=2 else 'C'
    if capped:
        if not (score==4 and ev['grade']=='B' and 'FINAL_ANSWER_CAP' in ev.get('appliedRules',[])):
            raise ContractError('invalid grade cap')
    elif ev['grade']!=expected:raise ContractError('grade/score mismatch')
    summary=ev.get('feedbackSummary') or {}
    if not summary.get('strength') or not summary.get('nextAction'):
        raise ContractError('feedback summary required')

def public_evaluation(payload):
    result=copy.deepcopy(payload)
    if result.get('evaluation'):result['evaluation'].pop('modelIdentifier',None)
    return result

def public_recall(payload):
    result=copy.deepcopy(payload)
    for q in result['questions']:q.pop('expectedPoints',None)
    return result
