"""첨삭 07 계약 검증. 원래 평가의 점수·등급을 바꾸지 않는다."""
import json
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator
from prototype_contracts import ContractError, digest

FEEDBACK = 'FEEDBACK_20261101'


@lru_cache
def feedback_validator():
    schema = json.loads((Path(__file__).parent / 'contracts/feedback_20261101/07_feedback_result.schema.json').read_text(encoding='utf-8'))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate_feedback(payload, evaluation, transcription_item):
    errors = list(feedback_validator().iter_errors(payload))
    if errors:
        raise ContractError('invalid detailed feedback contract')
    digest(payload)  # NaN/Infinity도 저장하지 않는다.
    if isinstance(payload['itemIndex'], bool) or payload['itemIndex'] != evaluation['itemIndex']:
        raise ContractError('feedback itemIndex mismatch')
    if payload['grade'] != evaluation['grade']:
        raise ContractError('feedback cannot change the evaluation grade')
    known = {b['blockId'] for b in transcription_item['studentBlocks']}
    referenced = {x['blockId'] for x in payload['marks'] + payload['diagnoses']}
    model = payload['modelFeedback']
    if model:
        referenced.add(model['quoteBlockId'])
        referenced.update(x['blockId'] for x in model['fixedLines'])
    if referenced - known:
        raise ContractError('feedback evidence is outside the evaluated item')
    if any(x['verified'] is False for x in (model or {}).get('fixedLines', [])):
        raise ContractError('unverified correction must not be published')
    if (any(not x['passed'] for x in payload['checks']) or 'AI_FAILED_FALLBACK' in payload['flags']) and not payload['needsReview']:
        raise ContractError('uncertain feedback must require review')
    return payload
