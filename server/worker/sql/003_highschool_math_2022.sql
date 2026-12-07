-- study-rpg: 2022 개정 / 기존 합의 고등수학 7개 과정
-- prerequisite: 002_foundation_v5_1.sql 적용 완료
-- 전체 파일을 한 번에 실행한다. 오류가 나면 ROLLBACK; 후 첫 오류를 확인한다.
-- 기존 UUID와 기존 행은 수정하지 않는다. 동일 코드의 내용이 다르면 등록을 중단한다.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';

DO $preflight$
BEGIN
  IF current_database() <> 'study_rpg' THEN
    RAISE EXCEPTION 'study_rpg 데이터베이스에 연결해서 실행하세요.';
  END IF;
  IF EXISTS (SELECT 1 FROM information_schema.columns
             WHERE table_schema = 'public' AND table_name = 'learning_units'
               AND column_name = 'subject_code') THEN
    RAISE EXCEPTION '002_foundation_v5_1.sql을 먼저 적용하세요.';
  END IF;
END;
$preflight$;

-- 운영 사전 등록끼리의 동시 실행을 직렬화한다. 일반 조회는 허용한다.
LOCK TABLE public.subjects, public.learning_units, public.concepts
  IN SHARE ROW EXCLUSIVE MODE;

DO $subject_guard$
BEGIN
  IF (SELECT count(*) FROM public.subjects
      WHERE code = 'MATH' AND is_active) <> 1 THEN
    RAISE EXCEPTION '활성 MATH 과목이 정확히 1개 있어야 합니다.';
  END IF;
END;
$subject_guard$;

CREATE TEMP TABLE seed_math_2022_units (
  code varchar(64) PRIMARY KEY,
  name varchar(120) NOT NULL,
  parent_code varchar(64),
  sort_order integer NOT NULL
) ON COMMIT DROP;
CREATE TEMP TABLE seed_math_2022_concepts (
  code varchar(64) PRIMARY KEY,
  unit_code varchar(64) NOT NULL,
  name varchar(120) NOT NULL,
  description text
) ON COMMIT DROP;

INSERT INTO pg_temp.seed_math_2022_units (code, name, parent_code, sort_order) VALUES
  ('MATH-2022-CM1', '공통수학1', NULL, 100),
  ('MATH-2022-CM1-POLY', '다항식', 'MATH-2022-CM1', 101),
  ('MATH-2022-CM1-EQ', '방정식과 부등식', 'MATH-2022-CM1', 102),
  ('MATH-2022-CM1-COUNT', '경우의 수', 'MATH-2022-CM1', 103),
  ('MATH-2022-CM1-MATRIX', '행렬', 'MATH-2022-CM1', 104),
  ('MATH-2022-CM2', '공통수학2', NULL, 200),
  ('MATH-2022-CM2-COORD', '도형의 방정식', 'MATH-2022-CM2', 201),
  ('MATH-2022-CM2-SET', '집합과 명제', 'MATH-2022-CM2', 202),
  ('MATH-2022-CM2-FUNC', '함수와 그래프', 'MATH-2022-CM2', 203),
  ('MATH-2022-ALG', '대수', NULL, 300),
  ('MATH-2022-ALG-EXPLOG', '지수함수와 로그함수', 'MATH-2022-ALG', 301),
  ('MATH-2022-ALG-TRIG', '삼각함수', 'MATH-2022-ALG', 302),
  ('MATH-2022-ALG-SEQ', '수열', 'MATH-2022-ALG', 303),
  ('MATH-2022-CAL1', '미적분Ⅰ', NULL, 400),
  ('MATH-2022-CAL1-LIMIT', '함수의 극한과 연속', 'MATH-2022-CAL1', 401),
  ('MATH-2022-CAL1-DIFF', '미분', 'MATH-2022-CAL1', 402),
  ('MATH-2022-CAL1-INT', '적분', 'MATH-2022-CAL1', 403),
  ('MATH-2022-PROB', '확률과 통계', NULL, 500),
  ('MATH-2022-PROB-COUNT', '경우의 수', 'MATH-2022-PROB', 501),
  ('MATH-2022-PROB-PROB', '확률', 'MATH-2022-PROB', 502),
  ('MATH-2022-PROB-STAT', '통계', 'MATH-2022-PROB', 503),
  ('MATH-2022-CAL2', '미적분Ⅱ', NULL, 600),
  ('MATH-2022-CAL2-LIMIT', '수열의 극한', 'MATH-2022-CAL2', 601),
  ('MATH-2022-CAL2-DIFF', '미분법', 'MATH-2022-CAL2', 602),
  ('MATH-2022-CAL2-INT', '적분법', 'MATH-2022-CAL2', 603),
  ('MATH-2022-GEO', '기하', NULL, 700),
  ('MATH-2022-GEO-CONIC', '이차곡선', 'MATH-2022-GEO', 701),
  ('MATH-2022-GEO-SPACE', '공간도형과 공간좌표', 'MATH-2022-GEO', 702),
  ('MATH-2022-GEO-VECTOR', '벡터', 'MATH-2022-GEO', 703);

INSERT INTO pg_temp.seed_math_2022_concepts (code, unit_code, name, description) VALUES
  ('MATH-2022-CM1-POLY-001', 'MATH-2022-CM1-POLY', '다항식의 연산', NULL),
  ('MATH-2022-CM1-POLY-002', 'MATH-2022-CM1-POLY', '항등식과 계수 결정', NULL),
  ('MATH-2022-CM1-POLY-003', 'MATH-2022-CM1-POLY', '나머지정리', NULL),
  ('MATH-2022-CM1-POLY-004', 'MATH-2022-CM1-POLY', '인수정리', NULL),
  ('MATH-2022-CM1-POLY-005', 'MATH-2022-CM1-POLY', '인수분해', NULL),
  ('MATH-2022-CM1-EQ-001', 'MATH-2022-CM1-EQ', '복소수의 뜻과 연산', NULL),
  ('MATH-2022-CM1-EQ-002', 'MATH-2022-CM1-EQ', '이차방정식의 풀이', NULL),
  ('MATH-2022-CM1-EQ-003', 'MATH-2022-CM1-EQ', '판별식', NULL),
  ('MATH-2022-CM1-EQ-004', 'MATH-2022-CM1-EQ', '근과 계수의 관계', NULL),
  ('MATH-2022-CM1-EQ-005', 'MATH-2022-CM1-EQ', '이차방정식과 이차함수의 관계', NULL),
  ('MATH-2022-CM1-EQ-006', 'MATH-2022-CM1-EQ', '이차함수의 최대와 최소', NULL),
  ('MATH-2022-CM1-EQ-007', 'MATH-2022-CM1-EQ', '삼차방정식과 사차방정식', NULL),
  ('MATH-2022-CM1-EQ-008', 'MATH-2022-CM1-EQ', '연립이차방정식', NULL),
  ('MATH-2022-CM1-EQ-009', 'MATH-2022-CM1-EQ', '연립일차부등식', NULL),
  ('MATH-2022-CM1-EQ-010', 'MATH-2022-CM1-EQ', '절댓값을 포함한 일차부등식', NULL),
  ('MATH-2022-CM1-EQ-011', 'MATH-2022-CM1-EQ', '이차부등식', NULL),
  ('MATH-2022-CM1-EQ-012', 'MATH-2022-CM1-EQ', '연립이차부등식', NULL),
  ('MATH-2022-CM1-COUNT-001', 'MATH-2022-CM1-COUNT', '합의 법칙과 곱의 법칙', NULL),
  ('MATH-2022-CM1-COUNT-002', 'MATH-2022-CM1-COUNT', '순열', NULL),
  ('MATH-2022-CM1-COUNT-003', 'MATH-2022-CM1-COUNT', '조합', NULL),
  ('MATH-2022-CM1-MATRIX-001', 'MATH-2022-CM1-MATRIX', '행렬의 뜻과 표현', NULL),
  ('MATH-2022-CM1-MATRIX-002', 'MATH-2022-CM1-MATRIX', '행렬의 덧셈과 뺄셈', NULL),
  ('MATH-2022-CM1-MATRIX-003', 'MATH-2022-CM1-MATRIX', '행렬의 실수배', NULL),
  ('MATH-2022-CM1-MATRIX-004', 'MATH-2022-CM1-MATRIX', '행렬의 곱셈', NULL),
  ('MATH-2022-CM2-COORD-001', 'MATH-2022-CM2-COORD', '평면의 두 점 사이 거리', NULL),
  ('MATH-2022-CM2-COORD-002', 'MATH-2022-CM2-COORD', '선분의 내분', NULL),
  ('MATH-2022-CM2-COORD-003', 'MATH-2022-CM2-COORD', '직선의 방정식과 위치 관계', NULL),
  ('MATH-2022-CM2-COORD-004', 'MATH-2022-CM2-COORD', '점과 직선 사이 거리', NULL),
  ('MATH-2022-CM2-COORD-005', 'MATH-2022-CM2-COORD', '원의 방정식과 직선', NULL),
  ('MATH-2022-CM2-COORD-006', 'MATH-2022-CM2-COORD', '평행이동과 대칭이동', NULL),
  ('MATH-2022-CM2-SET-001', 'MATH-2022-CM2-SET', '집합의 표현과 포함 관계', NULL),
  ('MATH-2022-CM2-SET-002', 'MATH-2022-CM2-SET', '집합의 연산', NULL),
  ('MATH-2022-CM2-SET-003', 'MATH-2022-CM2-SET', '명제와 조건', NULL),
  ('MATH-2022-CM2-SET-004', 'MATH-2022-CM2-SET', '역과 대우', NULL),
  ('MATH-2022-CM2-SET-005', 'MATH-2022-CM2-SET', '필요조건과 충분조건', NULL),
  ('MATH-2022-CM2-SET-006', 'MATH-2022-CM2-SET', '명제의 증명과 절대부등식', NULL),
  ('MATH-2022-CM2-FUNC-001', 'MATH-2022-CM2-FUNC', '함수의 뜻과 대응', NULL),
  ('MATH-2022-CM2-FUNC-002', 'MATH-2022-CM2-FUNC', '함수의 그래프', NULL),
  ('MATH-2022-CM2-FUNC-003', 'MATH-2022-CM2-FUNC', '합성함수', NULL),
  ('MATH-2022-CM2-FUNC-004', 'MATH-2022-CM2-FUNC', '역함수', NULL),
  ('MATH-2022-CM2-FUNC-005', 'MATH-2022-CM2-FUNC', '유리함수', NULL),
  ('MATH-2022-CM2-FUNC-006', 'MATH-2022-CM2-FUNC', '무리함수', NULL),
  ('MATH-2022-ALG-EXPLOG-001', 'MATH-2022-ALG-EXPLOG', '거듭제곱근', NULL),
  ('MATH-2022-ALG-EXPLOG-002', 'MATH-2022-ALG-EXPLOG', '지수의 확장과 지수법칙', NULL),
  ('MATH-2022-ALG-EXPLOG-003', 'MATH-2022-ALG-EXPLOG', '로그의 뜻과 성질', NULL),
  ('MATH-2022-ALG-EXPLOG-004', 'MATH-2022-ALG-EXPLOG', '상용로그', NULL),
  ('MATH-2022-ALG-EXPLOG-005', 'MATH-2022-ALG-EXPLOG', '지수함수의 그래프', NULL),
  ('MATH-2022-ALG-EXPLOG-006', 'MATH-2022-ALG-EXPLOG', '로그함수의 그래프', NULL),
  ('MATH-2022-ALG-EXPLOG-007', 'MATH-2022-ALG-EXPLOG', '지수방정식과 지수부등식', NULL),
  ('MATH-2022-ALG-EXPLOG-008', 'MATH-2022-ALG-EXPLOG', '로그방정식과 로그부등식', NULL),
  ('MATH-2022-ALG-TRIG-001', 'MATH-2022-ALG-TRIG', '일반각과 호도법', NULL),
  ('MATH-2022-ALG-TRIG-002', 'MATH-2022-ALG-TRIG', '삼각함수의 뜻과 관계', NULL),
  ('MATH-2022-ALG-TRIG-003', 'MATH-2022-ALG-TRIG', '삼각함수의 그래프', NULL),
  ('MATH-2022-ALG-TRIG-004', 'MATH-2022-ALG-TRIG', '삼각함수를 포함한 방정식과 부등식', NULL),
  ('MATH-2022-ALG-TRIG-005', 'MATH-2022-ALG-TRIG', '사인법칙', NULL),
  ('MATH-2022-ALG-TRIG-006', 'MATH-2022-ALG-TRIG', '코사인법칙', NULL),
  ('MATH-2022-ALG-TRIG-007', 'MATH-2022-ALG-TRIG', '삼각형의 넓이', NULL),
  ('MATH-2022-ALG-SEQ-001', 'MATH-2022-ALG-SEQ', '등차수열과 합', NULL),
  ('MATH-2022-ALG-SEQ-002', 'MATH-2022-ALG-SEQ', '등비수열과 합', NULL),
  ('MATH-2022-ALG-SEQ-003', 'MATH-2022-ALG-SEQ', '합의 기호 시그마', NULL),
  ('MATH-2022-ALG-SEQ-004', 'MATH-2022-ALG-SEQ', '수열의 귀납적 정의', NULL),
  ('MATH-2022-ALG-SEQ-005', 'MATH-2022-ALG-SEQ', '수학적 귀납법', NULL),
  ('MATH-2022-CAL1-LIMIT-001', 'MATH-2022-CAL1-LIMIT', '함수의 극한', NULL),
  ('MATH-2022-CAL1-LIMIT-002', 'MATH-2022-CAL1-LIMIT', '극한의 성질과 계산', NULL),
  ('MATH-2022-CAL1-LIMIT-003', 'MATH-2022-CAL1-LIMIT', '함수의 연속', NULL),
  ('MATH-2022-CAL1-LIMIT-004', 'MATH-2022-CAL1-LIMIT', '연속함수의 성질', NULL),
  ('MATH-2022-CAL1-DIFF-001', 'MATH-2022-CAL1-DIFF', '미분계수', NULL),
  ('MATH-2022-CAL1-DIFF-002', 'MATH-2022-CAL1-DIFF', '미분가능성과 연속성', NULL),
  ('MATH-2022-CAL1-DIFF-003', 'MATH-2022-CAL1-DIFF', '다항함수의 도함수', NULL),
  ('MATH-2022-CAL1-DIFF-004', 'MATH-2022-CAL1-DIFF', '접선의 방정식', NULL),
  ('MATH-2022-CAL1-DIFF-005', 'MATH-2022-CAL1-DIFF', '평균값 정리', NULL),
  ('MATH-2022-CAL1-DIFF-006', 'MATH-2022-CAL1-DIFF', '함수의 증감과 극값', NULL),
  ('MATH-2022-CAL1-DIFF-007', 'MATH-2022-CAL1-DIFF', '함수의 그래프와 최대·최소', NULL),
  ('MATH-2022-CAL1-DIFF-008', 'MATH-2022-CAL1-DIFF', '미분을 이용한 방정식과 부등식', NULL),
  ('MATH-2022-CAL1-DIFF-009', 'MATH-2022-CAL1-DIFF', '직선 운동의 속도와 가속도', NULL),
  ('MATH-2022-CAL1-INT-001', 'MATH-2022-CAL1-INT', '다항함수의 부정적분', NULL),
  ('MATH-2022-CAL1-INT-002', 'MATH-2022-CAL1-INT', '다항함수의 정적분', NULL),
  ('MATH-2022-CAL1-INT-003', 'MATH-2022-CAL1-INT', '정적분으로 구하는 넓이', NULL),
  ('MATH-2022-CAL1-INT-004', 'MATH-2022-CAL1-INT', '정적분과 직선 운동', NULL),
  ('MATH-2022-PROB-COUNT-001', 'MATH-2022-PROB-COUNT', '중복순열과 같은 것이 있는 순열', NULL),
  ('MATH-2022-PROB-COUNT-002', 'MATH-2022-PROB-COUNT', '중복조합', NULL),
  ('MATH-2022-PROB-COUNT-003', 'MATH-2022-PROB-COUNT', '이항정리', NULL),
  ('MATH-2022-PROB-PROB-001', 'MATH-2022-PROB-PROB', '확률의 뜻과 기본 성질', NULL),
  ('MATH-2022-PROB-PROB-002', 'MATH-2022-PROB-PROB', '확률의 덧셈과 여사건', NULL),
  ('MATH-2022-PROB-PROB-003', 'MATH-2022-PROB-PROB', '조건부확률', NULL),
  ('MATH-2022-PROB-PROB-004', 'MATH-2022-PROB-PROB', '독립·종속과 확률의 곱셈', NULL),
  ('MATH-2022-PROB-STAT-001', 'MATH-2022-PROB-STAT', '확률변수와 확률분포', NULL),
  ('MATH-2022-PROB-STAT-002', 'MATH-2022-PROB-STAT', '이산확률변수의 평균과 표준편차', NULL),
  ('MATH-2022-PROB-STAT-003', 'MATH-2022-PROB-STAT', '이항분포', NULL),
  ('MATH-2022-PROB-STAT-004', 'MATH-2022-PROB-STAT', '정규분포와 표준정규분포', NULL),
  ('MATH-2022-PROB-STAT-005', 'MATH-2022-PROB-STAT', '모집단과 표본추출', NULL),
  ('MATH-2022-PROB-STAT-006', 'MATH-2022-PROB-STAT', '표본평균과 모평균', NULL),
  ('MATH-2022-PROB-STAT-007', 'MATH-2022-PROB-STAT', '표본비율과 모비율', NULL),
  ('MATH-2022-PROB-STAT-008', 'MATH-2022-PROB-STAT', '모평균·모비율의 추정과 해석', NULL),
  ('MATH-2022-CAL2-LIMIT-001', 'MATH-2022-CAL2-LIMIT', '수열의 수렴과 극한 계산', NULL),
  ('MATH-2022-CAL2-LIMIT-002', 'MATH-2022-CAL2-LIMIT', '등비수열의 극한', NULL),
  ('MATH-2022-CAL2-LIMIT-003', 'MATH-2022-CAL2-LIMIT', '급수의 수렴과 등비급수', NULL),
  ('MATH-2022-CAL2-DIFF-001', 'MATH-2022-CAL2-DIFF', '지수·로그함수의 극한과 미분', NULL),
  ('MATH-2022-CAL2-DIFF-002', 'MATH-2022-CAL2-DIFF', '삼각함수의 덧셈과 극한·미분', NULL),
  ('MATH-2022-CAL2-DIFF-003', 'MATH-2022-CAL2-DIFF', '몫과 합성함수의 미분', NULL),
  ('MATH-2022-CAL2-DIFF-004', 'MATH-2022-CAL2-DIFF', '매개변수·음함수·역함수의 미분', NULL),
  ('MATH-2022-CAL2-DIFF-005', 'MATH-2022-CAL2-DIFF', '이계도함수와 그래프', NULL),
  ('MATH-2022-CAL2-DIFF-006', 'MATH-2022-CAL2-DIFF', '접선과 방정식·부등식의 활용', NULL),
  ('MATH-2022-CAL2-DIFF-007', 'MATH-2022-CAL2-DIFF', '미분과 운동', NULL),
  ('MATH-2022-CAL2-INT-001', 'MATH-2022-CAL2-INT', '여러 함수의 부정적분과 정적분', NULL),
  ('MATH-2022-CAL2-INT-002', 'MATH-2022-CAL2-INT', '치환적분과 부분적분', NULL),
  ('MATH-2022-CAL2-INT-003', 'MATH-2022-CAL2-INT', '정적분과 급수의 관계', NULL),
  ('MATH-2022-CAL2-INT-004', 'MATH-2022-CAL2-INT', '적분으로 구하는 넓이와 부피', NULL),
  ('MATH-2022-CAL2-INT-005', 'MATH-2022-CAL2-INT', '적분과 운동', NULL),
  ('MATH-2022-GEO-CONIC-001', 'MATH-2022-GEO-CONIC', '포물선', NULL),
  ('MATH-2022-GEO-CONIC-002', 'MATH-2022-GEO-CONIC', '타원', NULL),
  ('MATH-2022-GEO-CONIC-003', 'MATH-2022-GEO-CONIC', '쌍곡선', NULL),
  ('MATH-2022-GEO-CONIC-004', 'MATH-2022-GEO-CONIC', '이차곡선의 접선', NULL),
  ('MATH-2022-GEO-SPACE-001', 'MATH-2022-GEO-SPACE', '공간에서의 위치 관계', NULL),
  ('MATH-2022-GEO-SPACE-002', 'MATH-2022-GEO-SPACE', '삼수선 정리와 정사영', NULL),
  ('MATH-2022-GEO-SPACE-003', 'MATH-2022-GEO-SPACE', '공간좌표와 구의 방정식', NULL),
  ('MATH-2022-GEO-VECTOR-001', 'MATH-2022-GEO-VECTOR', '평면·공간벡터와 연산', NULL),
  ('MATH-2022-GEO-VECTOR-002', 'MATH-2022-GEO-VECTOR', '위치벡터와 좌표 표현', NULL),
  ('MATH-2022-GEO-VECTOR-003', 'MATH-2022-GEO-VECTOR', '벡터의 내적', NULL),
  ('MATH-2022-GEO-VECTOR-004', 'MATH-2022-GEO-VECTOR', '벡터로 표현하는 직선·평면·구', NULL);

DO $unit_guard$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM pg_temp.seed_math_2022_units s
    JOIN public.subjects subject ON subject.code = 'MATH'
    JOIN public.learning_units u ON u.subject_id = subject.id AND u.code = s.code
    LEFT JOIN public.learning_units parent ON parent.id = u.parent_unit_id
    WHERE u.name IS DISTINCT FROM s.name
       OR u.sort_order IS DISTINCT FROM s.sort_order
       OR NOT u.is_active
       OR parent.code IS DISTINCT FROM s.parent_code
       OR (u.parent_unit_id IS NOT NULL AND parent.subject_id IS DISTINCT FROM subject.id)
  ) THEN
    RAISE EXCEPTION '기존 단원의 이름/부모/순서/활성 상태가 seed와 다릅니다. 기존 행을 수정하지 않고 중단합니다.';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_temp.seed_math_2022_units child
    LEFT JOIN pg_temp.seed_math_2022_units parent ON parent.code = child.parent_code
    WHERE child.parent_code IS NOT NULL
      AND (parent.code IS NULL OR parent.parent_code IS NOT NULL)
  ) THEN
    RAISE EXCEPTION 'seed 부모 관계가 올바른 2단계 트리가 아닙니다.';
  END IF;
END;
$unit_guard$;

-- 과정부터 등록한다. UUID는 DB 기본값으로 발급되며 재실행 시 보존된다.
INSERT INTO public.learning_units (subject_id, code, name, parent_unit_id, sort_order, is_active)
SELECT subject.id, s.code, s.name, NULL, s.sort_order, true
FROM pg_temp.seed_math_2022_units s
CROSS JOIN public.subjects subject
WHERE subject.code = 'MATH' AND s.parent_code IS NULL
ON CONFLICT (subject_id, code) DO NOTHING;

-- 실제 대단원을 해당 과정의 자식으로 등록한다.
INSERT INTO public.learning_units (subject_id, code, name, parent_unit_id, sort_order, is_active)
SELECT subject.id, s.code, s.name, parent.id, s.sort_order, true
FROM pg_temp.seed_math_2022_units s
JOIN public.subjects subject ON subject.code = 'MATH'
JOIN public.learning_units parent ON parent.subject_id = subject.id AND parent.code = s.parent_code
WHERE s.parent_code IS NOT NULL
ON CONFLICT (subject_id, code) DO NOTHING;

DO $concept_guard$
BEGIN
  IF EXISTS (
    SELECT 1
    FROM pg_temp.seed_math_2022_concepts s
    JOIN public.subjects subject ON subject.code = 'MATH'
    JOIN public.learning_units u ON u.subject_id = subject.id AND u.code = s.unit_code
    JOIN public.concepts c ON c.code = s.code
    WHERE c.unit_id IS DISTINCT FROM u.id
       OR c.name IS DISTINCT FROM s.name
       OR c.description IS DISTINCT FROM s.description
       OR NOT c.is_active
  ) THEN
    RAISE EXCEPTION '전역 개념 코드가 기존 데이터와 충돌합니다. 기존 행을 수정하지 않고 중단합니다.';
  END IF;
END;
$concept_guard$;

INSERT INTO public.concepts (unit_id, code, name, description, is_active)
SELECT u.id, s.code, s.name, s.description, true
FROM pg_temp.seed_math_2022_concepts s
JOIN public.subjects subject ON subject.code = 'MATH'
JOIN public.learning_units u ON u.subject_id = subject.id AND u.code = s.unit_code
ON CONFLICT (code) DO NOTHING;

DO $verify$
DECLARE
  unit_count integer;
  concept_count integer;
BEGIN
  SELECT count(*) INTO unit_count
  FROM public.learning_units u
  JOIN public.subjects subject ON subject.id = u.subject_id AND subject.code = 'MATH'
  JOIN pg_temp.seed_math_2022_units s ON s.code = u.code
  LEFT JOIN public.learning_units parent ON parent.id = u.parent_unit_id
  WHERE u.name = s.name AND u.sort_order = s.sort_order AND u.is_active
    AND parent.code IS NOT DISTINCT FROM s.parent_code
    AND (u.parent_unit_id IS NULL OR parent.subject_id = subject.id);

  SELECT count(*) INTO concept_count
  FROM public.concepts c
  JOIN public.learning_units u ON u.id = c.unit_id
  JOIN public.subjects subject ON subject.id = u.subject_id AND subject.code = 'MATH'
  JOIN pg_temp.seed_math_2022_concepts s ON s.code = c.code AND s.unit_code = u.code
  WHERE c.name = s.name AND c.description IS NOT DISTINCT FROM s.description AND c.is_active;

  IF unit_count <> 29 OR concept_count <> 120 THEN
    RAISE EXCEPTION '등록 검증 실패: 단원 %, 개념 %. 트랜잭션을 취소합니다.', unit_count, concept_count;
  END IF;
  RAISE NOTICE '검증 완료: 과정 7 + 대단원 22 = learning_units %, concepts %', unit_count, concept_count;
END;
$verify$;

COMMIT;

-- 실행 결과: 7개 과정별 대단원 수/개념 수
SELECT course.code AS course_code, course.name AS course_name,
       count(DISTINCT major.id) AS major_unit_count,
       count(concept.id) AS concept_count
FROM public.learning_units course
JOIN public.subjects subject ON subject.id = course.subject_id AND subject.code = 'MATH'
LEFT JOIN public.learning_units major ON major.parent_unit_id = course.id AND major.is_active
LEFT JOIN public.concepts concept ON concept.unit_id = major.id AND concept.is_active
WHERE course.code IN ('MATH-2022-CM1', 'MATH-2022-CM2', 'MATH-2022-ALG',
                      'MATH-2022-CAL1', 'MATH-2022-PROB', 'MATH-2022-CAL2', 'MATH-2022-GEO')
  AND course.parent_unit_id IS NULL AND course.is_active
GROUP BY course.id, course.code, course.name, course.sort_order
ORDER BY course.sort_order;
