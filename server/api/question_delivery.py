"""Public question views and explicit AI bulk approval (no database side effects)."""
import copy
import math
import re

from rating import question_rating


def question_view(row):
    payload = row.get('import_payload') or {}
    qid, vid = row['question_id'], row['id']
    images = [
        {'position': i, 'url': f'/api/v1/questions/{qid}/versions/{vid}/prompt/{i}'}
        for i, a in enumerate(payload.get('assets', []), 1) if a['role'] == 'PROMPT'
    ]
    key=row.get('source_key') or payload.get('sourceKey') or ''
    match=re.match(r'^([A-Z]+)-(\d{4})-(\d{2})-([A-Z0-9]+)-(\d+)$',key)
    title=(f"{match[2]}학년도 {int(match[3])}월 {'수능' if match[1]=='KICE' and match[3]=='11' else '모의평가' if match[1]=='KICE' else '학력평가'} {match[5]}번" if match else key or '기출 문제')
    return {'questionId': qid, 'questionVersionId': vid, 'version': row['version_no'],
            'subjectId': row['subject_id'], 'unitId': row['unit_id'], 'format': row['format'],
            'prompt': row['prompt_text'], 'choices': row['choices'], 'sourceType': row['source_type'],
            'title':title, 'sourceKey': row.get('source_key') or payload.get('sourceKey'),
            'sourceMetadata': {k:v for k,v in (row.get('source_metadata') or payload.get('sourceMetadata', {})).items() if k in {'exam','year','month','grade','subject','course','examName','organization','questionNumber','sourceUrl'}},
            'unitCode': payload.get('unitCode'), 'conceptCodes': payload.get('conceptCodes', []),
            'correctRate': payload.get('correctRate'), 'correctRateSource': payload.get('correctRateSource'),
            'correctRateSourceUrl': payload.get('correctRateSourceUrl'),
            'contentMode': row.get('content_mode', 'TEXT'), 'promptImages': images,
            'questionRating': question_rating(row)}


def approve_ai_payload(previous, classification, proposal, reviewer):
    """Approval is the user's bulk use decision, not an independent solution check."""
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError('An explicit approving user is required')
    if classification.get('finalStatus') != 'READY_FOR_REVIEW':
        raise ValueError('The classification is incomplete')
    if previous['sourceKey'] != classification['sourceKey']:
        raise ValueError('Question identity differs')
    rate = previous.get('correctRate')
    if (type(rate) not in (float, int) or not math.isfinite(rate) or not 0 <= rate <= 1
            or not previous.get('correctRateSource') or not previous.get('correctRateSourceUrl')):
        raise ValueError('Observed rate and provenance are required')
    concepts = [classification.get('primaryConcept'), *classification.get('supportingConcepts', [])]
    if not concepts[0] or not classification.get('unitCode') or len(concepts) != len(set(concepts)):
        raise ValueError('Primary concept and unit are required')
    if [x['conceptCode'] for x in proposal['concepts']] != concepts:
        raise ValueError('Classification and proposal differ')
    for item in proposal['concepts']:
        ev = item['evidence']
        if not any(a['role'] == 'PROMPT' and a['file'] == ev.get('assetFile')
                   and a['sha256'] == ev.get('assetSha256') for a in previous.get('assets', [])):
            raise ValueError('The classified image is stale or missing')
    result = copy.deepcopy(previous)
    result.update(version=previous['version'] + 1, status='ACTIVE', unitCode=classification['unitCode'],
                  conceptCodes=concepts, aiDifficultyEstimate=copy.deepcopy(classification['aiDifficultyEstimate']))
    review = result.get('review') or {}
    review.update(checkedBy=reviewer.strip(), checked={k: True for k in ('prompt', 'answer', 'explanation', 'classification')},
                  notes=((review.get('notes') or '') + '\nUSER_BULK_AI_APPROVAL_20261115: '
                         '사용자 요청으로 원본 이미지·공식 정답·실측 정답률·AI 분류를 일괄 사용 승인. '
                         '개별 수동 전사 또는 독립 풀이 검산을 수행했다는 뜻은 아님.').strip())
    result['review'] = review
    return result
