"""Evidence-based question ranking shared by evaluation, session review and the bank.

Only signals that exist are used. Missing BKT/difficulty is never read as low
mastery or easy material; it simply contributes nothing to the ranking.
"""
import hashlib

from fastapi import HTTPException

POLICY_ID = 'bkt-difficulty-v1'
LEVELS = {'EASY': 0, 'MEDIUM': 1, 'HARD': 2}
LABELS = {'EASY': '쉬움', 'MEDIUM': '보통', 'HARD': '어려움'}
PARAMETERS = {
    'minimumObservations': 2,   # a default prior with fewer observations is not evidence
    'lowMastery': .4,           # below: foundation / basic application
    'highMastery': .7,          # at or above: application / challenge
    'bktWeight': 2.0,
    'sourceDifficultyWeight': 1.0,
    'primaryConcept': 10.0,
    'supplementaryConcept': 2.0,
    'supplementaryCap': 2,
    'diversityTolerance': 1.0,  # "small fit gap" within which unseen/unassigned wins
}


def bkt_band(mastery, observations):
    """Return None when the learner state is not trustworthy enough to rank with."""
    if (mastery is None or isinstance(mastery, bool) or not 0 <= float(mastery) <= 1 or
            observations is None or int(observations) < PARAMETERS['minimumObservations']):
        return None
    mastery = float(mastery)
    if mastery < PARAMETERS['lowMastery']:
        band, target = 'LOW', 'EASY'
    elif mastery >= PARAMETERS['highMastery']:
        band, target = 'HIGH', 'HARD'
    else:
        band, target = 'MID', 'MEDIUM'
    return {'mastery': mastery, 'observations': int(observations), 'band': band, 'targetLevel': target}


def fit(level, target):
    """1.0 on target, 0.5 one level away, 0 two away; unknown level is neutral."""
    if level not in LEVELS:
        return .5
    return 1 - abs(LEVELS[level] - LEVELS[target]) / 2


def tiebreak(*parts):
    return hashlib.sha256(':'.join(map(str, parts)).encode()).hexdigest()


def parse_evaluation(payload):
    """Concepts/difficulty of one stored evaluation; None unless it is a valid result."""
    payload = payload or {}
    ev = payload.get('evaluation') or {}
    if payload.get('status') not in (None, 'COMPLETED') or ev.get('resultStatus') not in (None, 'VALID') or ev.get('needsReview'):
        return None
    weak = [x['conceptId'] for x in ev.get('weakConcepts') or [] if isinstance(x, dict) and isinstance(x.get('conceptId'), str)]
    main = ev.get('mainConceptId') if isinstance(ev.get('mainConceptId'), str) else None
    primary = main or (weak[0] if weak else None)
    if not primary:
        return None
    difficulty = ev.get('difficulty')
    level = difficulty.get('value') if isinstance(difficulty, dict) and difficulty.get('value') in LEVELS else None
    return {'primary': primary, 'supplementary': [x for x in dict.fromkeys(weak) if x != primary],
            'sourceLevel': level, 'sourceBasis': difficulty.get('basis') if level else None}


def latest_results_cte(submission, item):
    # Keep the latest job even if it has no results, and the latest attempt
    # even if it failed. Neither may revive an older item's recommendations.
    job_filter = 'AND submission_id=%(submission)s' if submission else ''
    item_filter = 'AND o.item_index=%(item)s' if item is not None else ''
    return f'''
        WITH jobs AS (
          SELECT DISTINCT ON (submission_id) id FROM public.processing_jobs
          WHERE owner_id=%(owner)s AND job_kind='EVALUATION' {job_filter}
          ORDER BY submission_id,created_at DESC,id DESC
        ), attempts AS (
          SELECT DISTINCT ON (o.job_id,o.item_index) CASE WHEN o.status='COMPLETED' THEN o.result_id END AS result_id
          FROM public.evaluation_job_outcomes o JOIN jobs ON jobs.id=o.job_id
          WHERE o.owner_id=%(owner)s {item_filter}
          ORDER BY o.job_id,o.item_index,o.attempt_no DESC,o.id DESC
        ), results AS (
          SELECT e.* FROM attempts JOIN public.evaluation_results e ON e.id=attempts.result_id
          WHERE e.owner_id=%(owner)s
        )'''


def evaluation_items(c, owner, submission_id, *, item_index=None):
    """Read the newest attempt of each item in the newest evaluation job."""
    rows = c.execute(latest_results_cte(submission_id, item_index)
                     + ' SELECT item_index,api_payload FROM results ORDER BY item_index',
                     dict(owner=owner, submission=submission_id, item=item_index)).fetchall()
    items = {}
    for row in rows:
        if row['item_index'] in items:
            continue
        parsed = parse_evaluation(row['api_payload'])
        if parsed:
            items[row['item_index']] = {'itemIndex': row['item_index'], 'submissionId': submission_id, **parsed}
    return [items[k] for k in sorted(items, key=lambda k: (k is None, k))]


def recent_evaluation_signals(c, owner, limit=60):
    """concept code -> latest valid evaluation (primary wins over supplementary) of this owner."""
    rows = c.execute(latest_results_cte(None, None)
                     + ' SELECT api_payload FROM results ORDER BY created_at DESC,id DESC LIMIT %(limit)s',
                     dict(owner=owner, limit=limit)).fetchall()
    signals = {}
    for row in rows:
        parsed = parse_evaluation(row['api_payload'])
        if not parsed:
            continue
        for code, role in [(parsed['primary'], 'PRIMARY'), *[(x, 'SUPPLEMENTARY') for x in parsed['supplementary']]]:
            signals.setdefault(code, {'role': role, 'sourceLevel': parsed['sourceLevel']})
    return signals


def learner_mastery(c, owner, codes, *, subject_id=None):
    """Existing BKT state: concept code -> band (or None when evidence is insufficient)."""
    codes = sorted({x for x in codes if x})
    if not codes or c.execute("SELECT to_regclass('public.learner_concept_state') AS t").fetchone()['t'] is None:
        return {}
    query = ('SELECT s.concept_code,s.mastery,s.observations FROM public.learner_concept_state s '
             'WHERE s.owner_id=%s AND s.concept_code=ANY(%s)')
    params = [owner, codes]
    if subject_id is not None:
        query = ('SELECT s.concept_code,s.mastery,s.observations FROM public.learner_concept_state s '
                 'JOIN public.concepts pc ON pc.code=s.concept_code JOIN public.learning_units u ON u.id=pc.unit_id '
                 'WHERE s.owner_id=%s AND s.concept_code=ANY(%s) AND u.subject_id=%s')
        params.append(subject_id)
    return {r['concept_code']: bkt_band(r['mastery'], r['observations']) for r in c.execute(query, params).fetchall()}


def question_levels(c, rows):
    """question_version id -> EASY/MEDIUM/HARD using the existing difficulty policy; absent when unknown."""
    from learning_context import installed, policy
    from review_difficulty import difficulty_snapshot
    if not rows or not installed(c):
        return {}
    try:
        dp = policy(c, 'DIFFICULTY')
    except HTTPException:
        return {}
    manual = {r['question_version_id']: r for r in c.execute(
        'SELECT question_version_id,difficulty,reviewed_by,reason FROM question_mapping.review_difficulties '
        'WHERE question_version_id=ANY(%s)', ([r['id'] for r in rows],)).fetchall()}
    levels = {}
    for row in rows:
        m = manual.get(row['id'], {})
        snap = difficulty_snapshot({**row, 'manual_difficulty': m.get('difficulty'),
                                    'difficulty_reviewed_by': m.get('reviewed_by'),
                                    'difficulty_reason': m.get('reason')}, dp)
        if snap['difficulty'] in LEVELS:
            levels[row['id']] = snap['difficulty']
    return levels


def difficulty_terms(level, *, source_level=None, bkt=None):
    """Score and the human-readable signals actually applied."""
    score, signals = 0.0, []
    if bkt:
        score += PARAMETERS['bktWeight'] * fit(level, bkt['targetLevel'])
        signals.append({'code': 'BKT_LEVEL_FIT', 'mastery': bkt['mastery'], 'observations': bkt['observations'],
                        'band': bkt['band'], 'targetLevel': bkt['targetLevel'], 'questionLevel': level})
    if source_level:
        score += PARAMETERS['sourceDifficultyWeight'] * fit(level, source_level)
        signals.append({'code': 'SOURCE_DIFFICULTY_FIT', 'sourceLevel': source_level, 'questionLevel': level})
    return score, signals


def concept_terms(codes, primary, supplementary):
    matched_supp = [x for x in supplementary if x in codes]
    score = (PARAMETERS['primaryConcept'] if primary in codes else 0) + \
        PARAMETERS['supplementaryConcept'] * min(len(matched_supp), PARAMETERS['supplementaryCap'])
    return score, {'primary': primary in codes, 'supplementary': matched_supp}


def reasons(signals, *, solved=None):
    texts = []
    for s in signals:
        if s['code'] == 'PRIMARY_CONCEPT':
            texts.append('평가에서 확인한 주개념을 다루는 문제예요.')
        elif s['code'] == 'SUPPLEMENTARY_CONCEPT':
            texts.append('평가에서 보완이 필요한 개념을 함께 다뤄요.')
        elif s['code'] == 'BKT_LEVEL_FIT':
            if s['band'] == 'LOW':
                texts.append(f"이 개념의 학습 기록이 아직 낮아 기초 적용 문제({LABELS.get(s['questionLevel'], '난이도 미정')})를 먼저 추천해요.")
            elif s['band'] == 'HIGH':
                texts.append(f"이 개념의 학습 기록이 높아 응용·도전 문제({LABELS.get(s['questionLevel'], '난이도 미정')})를 먼저 추천해요.")
            else:
                texts.append('이 개념의 학습 기록에 맞춰 보통 난이도를 우선 추천해요.')
        elif s['code'] == 'SOURCE_DIFFICULTY_FIT':
            texts.append(f"평가 문항의 원문 난이도({LABELS[s['sourceLevel']]})와 비슷한 수준이에요.")
        elif s['code'] == 'RECENT_EVALUATION_CONCEPT':
            texts.append('최근 평가에서 확인한 개념이에요.')
        elif s['code'] == 'HISTORY':
            texts.append({'WRONG': '최근 풀이에서 틀린 문제라 다시 확인하기 좋아요.',
                          'UNSEEN': '아직 풀지 않은 문제예요.',
                          'SOLVED': '이전에 푼 개념을 다시 확인할 수 있어요.'}[s['state']])
    return texts


def recommend_for_items(items, candidates, mastery, *, per_item=3, submission_id=''):
    """Rank candidates per evaluation item.

    candidates: [{'questionId','codes':set,'level':str|None,'solved':bool}].
    Among candidates within `diversityTolerance` of the best remaining score, an unassigned
    and then unsolved question wins; duplicates are only used when no such candidate exists.
    """
    assigned, results = {}, []
    for item in sorted(items, key=lambda i: (i['itemIndex'] is None, i['itemIndex'])):
        concepts = [item['primary'], *item['supplementary']]
        concept_set = set(concepts)
        scored = []
        for cand in candidates:
            eligible = cand.get('eligibleItems')
            if eligible is None:
                if not cand['codes'] & concept_set:
                    continue
            elif item['itemIndex'] not in eligible:
                continue
            concept_score, matched = concept_terms(cand['codes'], item['primary'], item['supplementary'])
            matched_codes = [x for x in concepts if x in cand['codes']]
            band = next((mastery.get(x) for x in matched_codes if mastery.get(x)), None)
            diff_score, signals = difficulty_terms(cand['level'], source_level=item['sourceLevel'], bkt=band)
            signals = ([{'code': 'PRIMARY_CONCEPT'}] if matched['primary'] else []) + \
                ([{'code': 'SUPPLEMENTARY_CONCEPT', 'conceptIds': matched['supplementary']}] if matched['supplementary'] else []) + signals
            signals.append({'code': 'HISTORY', 'state': 'SOLVED' if cand['solved'] else 'UNSEEN'})
            position = float('inf')
            if item.get('sourceBasis') == 'AI_ESTIMATE' and any(code in mastery for code in matched_codes):
                position = cand.get('positions', {}).get(item['itemIndex'], position)
            scored.append({'cand': cand, 'score': round(concept_score + diff_score, 6), 'signals': signals,
                           'position': position, 'tie': tiebreak(submission_id, item['itemIndex'], cand['questionId'])})
        scored.sort(key=lambda x: (-x['score'], x['tie']))
        selected, remaining = [], list(scored)
        while remaining and len(selected) < per_item:
            best = remaining[0]['score']
            pool = [x for x in remaining if x['score'] >= best - PARAMETERS['diversityTolerance']]
            pick = min(pool, key=lambda x: (
                x['cand']['questionId'] in assigned, x['cand']['solved'], x['position'], -x['score'], x['tie'],
            ))
            remaining.remove(pick)
            qid = pick['cand']['questionId']
            pick['duplicateOf'] = sorted(assigned.get(qid, []), key=lambda i: (i is None, i))
            selected.append(pick)
        for pick in selected:
            assigned.setdefault(pick['cand']['questionId'], []).append(item['itemIndex'])
        shortage = []
        if not scored:
            shortage.append({'code': 'NO_CONCEPT_MATCH', 'message': '평가 개념에 연결된 공개 문항이 없습니다.'})
        elif len(selected) < per_item:
            shortage.append({'code': 'INSUFFICIENT_CANDIDATES', 'message': f'가능한 문항이 {len(selected)}개뿐입니다.'})
        if any(p['duplicateOf'] for p in selected):
            shortage.append({'code': 'DUPLICATES_ALLOWED', 'message': '서로 다른 후보가 부족해 다른 평가 문항과 일부 겹칩니다.'})
        results.append({'item': item, 'picks': selected, 'requestedCount': per_item, 'providedCount': len(selected),
                        'shortageReasons': shortage})
    return results
