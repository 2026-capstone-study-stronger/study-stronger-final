"""Server adapter around the pinned AI recall evaluator; no mastery updates."""
from functools import lru_cache
import importlib.util
import json
from pathlib import Path

from jsonschema import Draft202012Validator
from question_bank import canonical_answer
from recall_math import short_verdict

ROOT=Path(__file__).resolve().parent
VENDOR=ROOT/'vendor/recall_ai'
RUBRIC_VERSION='RECALL_ESSAY_AI_V0_1'


def feedback(question, result):
    points={p['key']:p for p in result.get('pointResults',[])}
    specs={p['key']:p['description'] for p in question.get('expectedPoints',[])}
    # Only exact, validated evidence may describe what the student wrote.
    return {
        'wellUnderstood':[{'criterion':key,'studentQuote':p['evidence'],'explanation':specs[key]}
                          for key,p in points.items() if p['status']=='MET'],
        'missing':[{'criterion':key,'description':specs[key]} for key,p in points.items() if p['status']!='MET'],
        'misunderstood':[{'studentQuote':p['studentClaim'],'reason':p['whyIncorrect']} for p in result.get('contradictions',[])],
        'correctConcept':{'modelAnswer':question['correctAnswer'],'explanation':question['explanation']},
        'nextLearningQuestion':'핵심 원리가 성립하는 조건과, 조건을 빠뜨렸을 때 생기는 오류를 다시 설명해 볼까요?',
        'notice':'교사 최종 검수 전 테스트 문항입니다.'
    }


def review_result(question, code, *, method='SEMANTIC_AI'):
    return {'verdict':'NEEDS_REVIEW','score':None,'maxScore':4 if question['type']=='ESSAY' else 1,
            'semanticSimilarity':None,'pointResults':[],'contradictions':[],'needsReview':True,
            'gradingMethod':method,'gradingModel':None,'gradingConfidence':None,
            'rubricVersion':RUBRIC_VERSION if question['type']=='ESSAY' else 'RECALL_RULES_V1',
            'errorCode':code,'feedback':feedback(question,{}),'bktEligible':False}


def grade_rule(question, answer):
    if question['type']=='ESSAY' and answer.strip():
        raise ValueError('essay requires queued evaluator')
    if not answer.strip():
        verdict='BLANK'
    elif question['type'] in ('TRUE_FALSE','MULTIPLE_CHOICE'):
        verdict='CORRECT' if canonical_answer('CHOICE',answer)==question['correctAnswer'] else 'INCORRECT'
    else:
        verdict=short_verdict(answer,list(dict.fromkeys([question['correctAnswer'],*question.get('acceptedAnswers',[])])))
    review=verdict=='NEEDS_REVIEW'
    return {'verdict':verdict,'score':None if review else (1 if verdict=='CORRECT' else 0),
            'maxScore':4 if question['type']=='ESSAY' else 1,'semanticSimilarity':None,'needsReview':review,
            'gradingMethod':'EXACT_CHOICE_ID' if question['type'] in ('TRUE_FALSE','MULTIPLE_CHOICE') else 'BOUNDED_MATH_RULES',
            'gradingModel':None,'rubricVersion':'RECALL_RULES_V1','gradingConfidence':None if review else 1,
            'feedback':feedback(question,{}),'bktEligible':False}


@lru_cache
def evaluator(repo):
    from worker_config import load_adapter
    load_adapter(repo)  # Existing AIClient import, retry and provider configuration.
    path=VENDOR/'12_코드/recall_essay/evaluator.py'
    spec=importlib.util.spec_from_file_location('study_recall_essay_vendor',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def grade_essay(question, answer, client, repo):
    module=evaluator(repo)
    schema=json.loads((VENDOR/'03_JSON_Schema/09_recall_essay_ai.schema.json').read_text())
    validator=Draft202012Validator(schema)
    class ValidatedClient:
        def ask_json(self, name, system, content, validate, **kwargs):
            def strict(output):
                errors=[e.message for e in validator.iter_errors(output)]
                if errors:return errors
                errors=validate(output)
                for point in output['rubric']:
                    if point['status'] in ('MET','PARTIAL') and not point['evidence'].strip():
                        errors.append('CREDIT_REQUIRES_STUDENT_EVIDENCE')
                for contradiction in output['contradictions']:
                    if not contradiction['studentClaim'].strip():
                        errors.append('CONTRADICTION_REQUIRES_STUDENT_EVIDENCE')
                return errors
            output,metadata=client.ask_json(name,system,content,strict,**kwargs)
            # Enforce validation even if a provider adapter ignores its callback.
            if strict(output):raise ValueError('INVALID_ESSAY_EVIDENCE')
            if metadata.get('mode')!='live':
                raise ValueError('NONLIVE_ESSAY_RESULT')
            return output,metadata
    try:
        result=module.evaluate_essay(question,answer,ValidatedClient())
        if result.get('contradictions') and result['verdict']=='CORRECT':
            result.update(verdict='PARTIAL',score=min(result['score'],3.2))
        result.update(gradingMethod='SEMANTIC_AI_RUBRIC',gradingModel=getattr(client,'model',None),
                      rubricVersion=RUBRIC_VERSION,gradingConfidence=None)
        result['feedback']=feedback(question,result)
        return result
    except Exception:
        # Raw student/provider text, tokens and errors are never copied into logs.
        return review_result(question,'AI_OR_RESPONSE_VALIDATION_FAILED')
