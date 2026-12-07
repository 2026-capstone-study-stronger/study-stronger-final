"""Observed question difficulty and first-attempt, per-course student Rating."""
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP, localcontext

from psycopg.types.json import Jsonb

from source_storage import fail

POLICY = 'rating-v1'
INITIAL = 1000
MAX_STUDENT = 4500
STUDENT_DELTA_MULTIPLIER = 5
_GROUPS = {
    '공통': 'COMMON', 'COMMON': 'COMMON',
    '미적분': 'CAL2', '미적분Ⅱ': 'CAL2', 'CAL2': 'CAL2',
    '기하': 'GEO', 'GEO': 'GEO',
    '확률과 통계': 'PROB', 'PROB': 'PROB',
    '가형': 'GA', 'GA': 'GA', '나형': 'NA', 'NA': 'NA',
}
_COURSE_QUERY = '''
    WITH RECURSIVE ancestors AS (
        SELECT id, parent_unit_id, subject_id, code FROM public.learning_units WHERE id=%s AND is_active
        UNION
        SELECT u.id, u.parent_unit_id, u.subject_id, u.code
        FROM public.learning_units u
        JOIN ancestors a ON a.parent_unit_id=u.id AND a.subject_id=u.subject_id
        WHERE u.is_active
    )
    SELECT a.id FROM ancestors a JOIN public.subjects s ON s.id=a.subject_id
    WHERE a.parent_unit_id IS NULL AND s.code='MATH'
'''


def _text(value):
    return value.strip() if isinstance(value, str) else ''


def question_rating(row):
    payload = row.get('import_payload') or {}
    metadata = row.get('source_metadata') or payload.get('sourceMetadata') or {}
    exam = _text(metadata.get('examName') or metadata.get('exam'))
    year = str(metadata.get('schoolYear') or metadata.get('examYear') or metadata.get('year') or '')
    group = _GROUPS.get(_text(metadata.get('referenceCohort') or metadata.get('section')))
    source = _text(row.get('correct_rate_source'))
    url = _text(row.get('correct_rate_source_url'))
    rate = row.get('source_correct_rate')
    if (rate is None or not 0 <= rate <= 1 or not exam or len(year) != 4 or not year.isascii()
            or not year.isdecimal() or not group or not source or not url):
        return None

    g = Decimal('1.05') if group in ('CAL2', 'GEO') else Decimal('1.00')
    with localcontext() as ctx:
        ctx.prec = 40
        x = Decimal(str(rate))
        p = x * 100
        log_score = 2250 + 1250 * ((101 - p) / (p + 1)).ln() / Decimal(101).ln()
        s_score = 3500 - 2500 * (3 * x**2 - 2 * x**3)
        base = int((Decimal('0.7') * log_score + Decimal('0.3') * s_score)
                   .to_integral_value(rounding=ROUND_HALF_UP))
        score = int(min(Decimal(3500), 1000 + (base - 1000) * g)
                    .to_integral_value(rounding=ROUND_HALF_UP))
    return {'value': score, 'base': base, 'groupFactor': float(g), 'policyVersion': POLICY,
            'reference': {'exam': exam, 'year': int(year), 'cohort': group,
                          'correctRate': float(x), 'source': source, 'url': url}}


def rating_delta(before, difficulty, rate, correct):
    with localcontext() as ctx:
        ctx.prec = 40
        t = max(Decimal(0), min(Decimal(1), (Decimal(str(rate)) * 100 - 2) / 68))
        weight = Decimal('1.5') - Decimal('0.5') * t**Decimal('0.6')
        gain = (4 + Decimal('0.01') * (difficulty - before)) * weight
        loss = 4 + Decimal('0.004') * (before - difficulty)
        nominal = min(18, max(int(difficulty >= 3000), gain)) if correct else min(8, max(1, loss))
        points = int(Decimal(nominal).to_integral_value(rounding=ROUND_FLOOR))
        delta = (points if correct else -points) * STUDENT_DELTA_MULTIPLIER
        after = max(INITIAL, min(MAX_STUDENT, before + delta))
    return after, float(weight)


def installed(c):
    return c.execute("SELECT to_regclass('public.rating_attempts') IS NOT NULL AS ready").fetchone()['ready']


def require_installed(c):
    if not installed(c):
        fail(503, 'RATING_UNAVAILABLE', '레이팅 평가를 준비 중입니다.')


def lock_activity(c, owner):
    # A competing practice submission can reveal the solution to a rated question.
    c.execute("SELECT pg_advisory_xact_lock(hashtextextended('course-rating:' || %s,0))", (str(owner),))


def _previous_answer(c, owner, question, item):
    return c.execute('SELECT 1 FROM public.assessment_items WHERE owner_id=%s AND question_id=%s '
                     'AND id<>%s AND is_correct IS NOT NULL LIMIT 1', (owner, question, item)).fetchone()


def reserve(c, owner, item, question):
    course = c.execute(_COURSE_QUERY, (question['unit_id'],)).fetchone()
    snapshot = question_rating(question)
    reason = None
    if not snapshot:
        reason = 'RATING_NOT_ESTIMATED'
    elif question['format'] not in ('INTEGER', 'CHOICE'):
        reason = 'UNSUPPORTED_FORMAT'
    elif not course:
        reason = 'NO_COURSE'
    elif _previous_answer(c, owner, question['question_id'], item) or c.execute(
            'SELECT 1 FROM public.rating_attempts WHERE owner_id=%s AND course_id=%s AND question_id=%s '
            'AND exclusion_reason IS NULL', (owner, course['id'], question['question_id'])).fetchone():
        reason = 'ALREADY_ATTEMPTED'
    c.execute('INSERT INTO public.rating_attempts(owner_id,item_id,question_id,course_id,snapshot,exclusion_reason) '
              'VALUES(%s,%s,%s,%s,%s,%s)',
              (owner, item, question['question_id'], course['id'] if course else None,
               Jsonb(snapshot) if snapshot else None, reason))


def apply_answer(c, owner, item, correct):
    attempt = c.execute('SELECT * FROM public.rating_attempts WHERE owner_id=%s AND item_id=%s '
                        'AND exclusion_reason IS NULL AND rating_after IS NULL',
                        (owner, item)).fetchone()
    if not attempt:
        return
    if _previous_answer(c, owner, attempt['question_id'], item):
        c.execute("UPDATE public.rating_attempts SET exclusion_reason='ALREADY_ATTEMPTED' WHERE owner_id=%s AND item_id=%s",
                  (owner, item))
        return
    course = attempt['course_id']
    c.execute('INSERT INTO public.course_ratings(owner_id,course_id) VALUES(%s,%s) ON CONFLICT DO NOTHING',
              (owner, course))
    before = c.execute('SELECT rating FROM public.course_ratings WHERE owner_id=%s AND course_id=%s FOR UPDATE',
                       (owner, course)).fetchone()['rating']
    snapshot = attempt['snapshot']
    after, weight = rating_delta(before, snapshot['value'], snapshot['reference']['correctRate'], correct)
    c.execute('UPDATE public.course_ratings SET rating=%s, updated_at=clock_timestamp() WHERE owner_id=%s AND course_id=%s',
              (after, owner, course))
    c.execute('UPDATE public.rating_attempts SET rating_before=%s,rating_after=%s,correct_weight=%s '
              'WHERE owner_id=%s AND item_id=%s', (before, after, weight, owner, item))


def rating_results(c, run):
    if run.get('rating_mode') != 'RATED':
        return {}
    rows = c.execute(
        'SELECT a.*,u.code AS course_code FROM public.rating_attempts a '
        'JOIN public.assessment_items i ON i.id=a.item_id AND i.owner_id=a.owner_id '
        'LEFT JOIN public.learning_units u ON u.id=a.course_id WHERE a.owner_id=%s AND i.run_id=%s',
        (run['owner_id'], run['id'])).fetchall()
    return {row['item_id']: _result(row) for row in rows}


def _result(row):
    before, after = row['rating_before'], row['rating_after']
    reason = row['exclusion_reason']
    return {'status': 'EXCLUDED' if reason else 'APPLIED' if after is not None else 'PENDING',
            'reason': reason, 'courseCode': row['course_code'], 'before': before, 'after': after,
            'delta': after - before if after is not None else None,
            'questionRating': row['snapshot']}


def run_status(run, results):
    if run.get('rating_mode') != 'RATED':
        return 'PRACTICE'
    statuses = {item['status'] for item in results.values()}
    for status in ('APPLIED', 'PENDING'):
        if status in statuses:
            return status
    return 'EXCLUDED'


def course_ratings(c, owner):
    require_installed(c)
    return c.execute(
        'SELECT u.code AS "courseCode",u.name AS "courseName",COALESCE(r.rating,%s) AS rating '
        'FROM public.learning_units u JOIN public.subjects s ON s.id=u.subject_id '
        'LEFT JOIN public.course_ratings r ON u.id=r.course_id AND r.owner_id=%s '
        "WHERE s.code='MATH' AND u.parent_unit_id IS NULL AND u.is_active ORDER BY u.sort_order,u.code",
        (INITIAL, owner)).fetchall()


def course_leaderboard(c, owner, course_code, limit, offset):
    require_installed(c)
    # Rank by score alone. The internal owner key only orders tied rows for pagination.
    # Read the page and self rank in one snapshot, including when the page is empty.
    rows = c.execute("""
        WITH course AS (
            SELECT u.id FROM public.learning_units u JOIN public.subjects s ON s.id=u.subject_id
            WHERE s.code='MATH' AND u.parent_unit_id IS NULL AND u.is_active AND u.code=%(code)s
        ), ranked AS (
            SELECT r.owner_id, u.nickname, r.rating, rank() OVER (ORDER BY r.rating DESC) AS rank
            FROM course JOIN public.course_ratings r ON r.course_id=course.id
            JOIN public.users u ON u.id=r.owner_id
            WHERE u.status='ACTIVE' AND u.account_type='MEMBER' AND u.signup_completed_at IS NOT NULL
              AND EXISTS (SELECT 1 FROM public.rating_attempts a
                          WHERE a.owner_id=r.owner_id AND a.course_id=r.course_id
                            AND a.exclusion_reason IS NULL AND a.rating_after IS NOT NULL)
        ), page AS (
            SELECT * FROM ranked ORDER BY rating DESC, owner_id LIMIT %(lookahead)s OFFSET %(offset)s
        )
        SELECT page.rank, page.nickname, page.rating, page.owner_id=%(owner)s AS "isMe",
               (SELECT rank FROM ranked WHERE owner_id=%(owner)s) AS my_rank,
               COALESCE(mine.rating, %(initial)s) AS my_rating
        FROM course LEFT JOIN page ON true
        LEFT JOIN public.course_ratings mine ON mine.course_id=course.id AND mine.owner_id=%(owner)s
        ORDER BY page.rating DESC, page.owner_id
    """, {'code': course_code, 'owner': owner, 'initial': INITIAL,
          'lookahead': limit + 1, 'offset': offset}).fetchall()
    if not rows:
        fail(404, 'COURSE_NOT_FOUND', '랭킹을 제공하는 과목이 아닙니다.')
    return {'courseCode': course_code,
            'items': [{key: row[key] for key in ('rank', 'nickname', 'rating', 'isMe')}
                      for row in rows[:limit] if row['rank'] is not None],
            'hasMore': len(rows) > limit,
            'me': {'rank': rows[0]['my_rank'], 'rating': rows[0]['my_rating']}}
