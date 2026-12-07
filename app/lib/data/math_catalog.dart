import '../models/study.dart';

/// Team curriculum CSV snapshot (2026-10-06). Codes are not server UUIDs.
/// Source: https://drive.google.com/file/d/16e57uyAmBgCS_VDTvMIwnioHETxw-AzU/view
final demoMathCourses = <StudySubject>[
  StudySubject(
    id: 'common1',
    name: '공통수학1',
    courseCode: 'MATH-2022-CM1',
    units: [
      StudyUnit(
        id: 'demo-MATH-2022-CM1-POLY',
        code: 'MATH-2022-CM1-POLY',
        name: '다항식',
        concepts: [
          StudyConcept(code: 'MATH-2022-CM1-POLY-001', name: '다항식의 연산'),
          StudyConcept(code: 'MATH-2022-CM1-POLY-002', name: '항등식과 계수 결정'),
          StudyConcept(code: 'MATH-2022-CM1-POLY-003', name: '나머지정리'),
          StudyConcept(code: 'MATH-2022-CM1-POLY-004', name: '인수정리'),
          StudyConcept(code: 'MATH-2022-CM1-POLY-005', name: '인수분해'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-CM1-EQ',
        code: 'MATH-2022-CM1-EQ',
        name: '방정식과 부등식',
        concepts: [
          StudyConcept(code: 'MATH-2022-CM1-EQ-001', name: '복소수의 뜻과 연산'),
          StudyConcept(code: 'MATH-2022-CM1-EQ-002', name: '이차방정식의 풀이'),
          StudyConcept(code: 'MATH-2022-CM1-EQ-003', name: '판별식'),
          StudyConcept(code: 'MATH-2022-CM1-EQ-004', name: '근과 계수의 관계'),
          StudyConcept(code: 'MATH-2022-CM1-EQ-005', name: '이차방정식과 이차함수의 관계'),
          StudyConcept(code: 'MATH-2022-CM1-EQ-006', name: '이차함수의 최대와 최소'),
          StudyConcept(code: 'MATH-2022-CM1-EQ-007', name: '삼차방정식과 사차방정식'),
          StudyConcept(code: 'MATH-2022-CM1-EQ-008', name: '연립이차방정식'),
          StudyConcept(code: 'MATH-2022-CM1-EQ-009', name: '연립일차부등식'),
          StudyConcept(code: 'MATH-2022-CM1-EQ-010', name: '절댓값을 포함한 일차부등식'),
          StudyConcept(code: 'MATH-2022-CM1-EQ-011', name: '이차부등식'),
          StudyConcept(code: 'MATH-2022-CM1-EQ-012', name: '연립이차부등식'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-CM1-COUNT',
        code: 'MATH-2022-CM1-COUNT',
        name: '경우의 수',
        concepts: [
          StudyConcept(code: 'MATH-2022-CM1-COUNT-001', name: '합의 법칙과 곱의 법칙'),
          StudyConcept(code: 'MATH-2022-CM1-COUNT-002', name: '순열'),
          StudyConcept(code: 'MATH-2022-CM1-COUNT-003', name: '조합'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-CM1-MATRIX',
        code: 'MATH-2022-CM1-MATRIX',
        name: '행렬',
        concepts: [
          StudyConcept(code: 'MATH-2022-CM1-MATRIX-001', name: '행렬의 뜻과 표현'),
          StudyConcept(code: 'MATH-2022-CM1-MATRIX-002', name: '행렬의 덧셈과 뺄셈'),
          StudyConcept(code: 'MATH-2022-CM1-MATRIX-003', name: '행렬의 실수배'),
          StudyConcept(code: 'MATH-2022-CM1-MATRIX-004', name: '행렬의 곱셈'),
        ],
      ),
    ],
  ),
  StudySubject(
    id: 'common2',
    name: '공통수학2',
    courseCode: 'MATH-2022-CM2',
    units: [
      StudyUnit(
        id: 'demo-MATH-2022-CM2-COORD',
        code: 'MATH-2022-CM2-COORD',
        name: '도형의 방정식',
        concepts: [
          StudyConcept(code: 'MATH-2022-CM2-COORD-001', name: '평면의 두 점 사이 거리'),
          StudyConcept(code: 'MATH-2022-CM2-COORD-002', name: '선분의 내분'),
          StudyConcept(code: 'MATH-2022-CM2-COORD-003', name: '직선의 방정식과 위치 관계'),
          StudyConcept(code: 'MATH-2022-CM2-COORD-004', name: '점과 직선 사이 거리'),
          StudyConcept(code: 'MATH-2022-CM2-COORD-005', name: '원의 방정식과 직선'),
          StudyConcept(code: 'MATH-2022-CM2-COORD-006', name: '평행이동과 대칭이동'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-CM2-SET',
        code: 'MATH-2022-CM2-SET',
        name: '집합과 명제',
        concepts: [
          StudyConcept(code: 'MATH-2022-CM2-SET-001', name: '집합의 표현과 포함 관계'),
          StudyConcept(code: 'MATH-2022-CM2-SET-002', name: '집합의 연산'),
          StudyConcept(code: 'MATH-2022-CM2-SET-003', name: '명제와 조건'),
          StudyConcept(code: 'MATH-2022-CM2-SET-004', name: '역과 대우'),
          StudyConcept(code: 'MATH-2022-CM2-SET-005', name: '필요조건과 충분조건'),
          StudyConcept(code: 'MATH-2022-CM2-SET-006', name: '명제의 증명과 절대부등식'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-CM2-FUNC',
        code: 'MATH-2022-CM2-FUNC',
        name: '함수와 그래프',
        concepts: [
          StudyConcept(code: 'MATH-2022-CM2-FUNC-001', name: '함수의 뜻과 대응'),
          StudyConcept(code: 'MATH-2022-CM2-FUNC-002', name: '함수의 그래프'),
          StudyConcept(code: 'MATH-2022-CM2-FUNC-003', name: '합성함수'),
          StudyConcept(code: 'MATH-2022-CM2-FUNC-004', name: '역함수'),
          StudyConcept(code: 'MATH-2022-CM2-FUNC-005', name: '유리함수'),
          StudyConcept(code: 'MATH-2022-CM2-FUNC-006', name: '무리함수'),
        ],
      ),
    ],
  ),
  StudySubject(
    id: 'algebra',
    name: '대수',
    courseCode: 'MATH-2022-ALG',
    units: [
      StudyUnit(
        id: 'demo-MATH-2022-ALG-EXPLOG',
        code: 'MATH-2022-ALG-EXPLOG',
        name: '지수함수와 로그함수',
        concepts: [
          StudyConcept(code: 'MATH-2022-ALG-EXPLOG-001', name: '거듭제곱근'),
          StudyConcept(code: 'MATH-2022-ALG-EXPLOG-002', name: '지수의 확장과 지수법칙'),
          StudyConcept(code: 'MATH-2022-ALG-EXPLOG-003', name: '로그의 뜻과 성질'),
          StudyConcept(code: 'MATH-2022-ALG-EXPLOG-004', name: '상용로그'),
          StudyConcept(code: 'MATH-2022-ALG-EXPLOG-005', name: '지수함수의 그래프'),
          StudyConcept(code: 'MATH-2022-ALG-EXPLOG-006', name: '로그함수의 그래프'),
          StudyConcept(code: 'MATH-2022-ALG-EXPLOG-007', name: '지수방정식과 지수부등식'),
          StudyConcept(code: 'MATH-2022-ALG-EXPLOG-008', name: '로그방정식과 로그부등식'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-ALG-TRIG',
        code: 'MATH-2022-ALG-TRIG',
        name: '삼각함수',
        concepts: [
          StudyConcept(code: 'MATH-2022-ALG-TRIG-001', name: '일반각과 호도법'),
          StudyConcept(code: 'MATH-2022-ALG-TRIG-002', name: '삼각함수의 뜻과 관계'),
          StudyConcept(code: 'MATH-2022-ALG-TRIG-003', name: '삼각함수의 그래프'),
          StudyConcept(
            code: 'MATH-2022-ALG-TRIG-004',
            name: '삼각함수를 포함한 방정식과 부등식',
          ),
          StudyConcept(code: 'MATH-2022-ALG-TRIG-005', name: '사인법칙'),
          StudyConcept(code: 'MATH-2022-ALG-TRIG-006', name: '코사인법칙'),
          StudyConcept(code: 'MATH-2022-ALG-TRIG-007', name: '삼각형의 넓이'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-ALG-SEQ',
        code: 'MATH-2022-ALG-SEQ',
        name: '수열',
        concepts: [
          StudyConcept(code: 'MATH-2022-ALG-SEQ-001', name: '등차수열과 합'),
          StudyConcept(code: 'MATH-2022-ALG-SEQ-002', name: '등비수열과 합'),
          StudyConcept(code: 'MATH-2022-ALG-SEQ-003', name: '합의 기호 시그마'),
          StudyConcept(code: 'MATH-2022-ALG-SEQ-004', name: '수열의 귀납적 정의'),
          StudyConcept(code: 'MATH-2022-ALG-SEQ-005', name: '수학적 귀납법'),
        ],
      ),
    ],
  ),
  StudySubject(
    id: 'calculus1',
    name: '미적분Ⅰ',
    courseCode: 'MATH-2022-CAL1',
    units: [
      StudyUnit(
        id: 'demo-MATH-2022-CAL1-LIMIT',
        code: 'MATH-2022-CAL1-LIMIT',
        name: '함수의 극한과 연속',
        concepts: [
          StudyConcept(code: 'MATH-2022-CAL1-LIMIT-001', name: '함수의 극한'),
          StudyConcept(code: 'MATH-2022-CAL1-LIMIT-002', name: '극한의 성질과 계산'),
          StudyConcept(code: 'MATH-2022-CAL1-LIMIT-003', name: '함수의 연속'),
          StudyConcept(code: 'MATH-2022-CAL1-LIMIT-004', name: '연속함수의 성질'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-CAL1-DIFF',
        code: 'MATH-2022-CAL1-DIFF',
        name: '미분',
        concepts: [
          StudyConcept(code: 'MATH-2022-CAL1-DIFF-001', name: '미분계수'),
          StudyConcept(code: 'MATH-2022-CAL1-DIFF-002', name: '미분가능성과 연속성'),
          StudyConcept(code: 'MATH-2022-CAL1-DIFF-003', name: '다항함수의 도함수'),
          StudyConcept(code: 'MATH-2022-CAL1-DIFF-004', name: '접선의 방정식'),
          StudyConcept(code: 'MATH-2022-CAL1-DIFF-005', name: '평균값 정리'),
          StudyConcept(code: 'MATH-2022-CAL1-DIFF-006', name: '함수의 증감과 극값'),
          StudyConcept(code: 'MATH-2022-CAL1-DIFF-007', name: '함수의 그래프와 최대·최소'),
          StudyConcept(
            code: 'MATH-2022-CAL1-DIFF-008',
            name: '미분을 이용한 방정식과 부등식',
          ),
          StudyConcept(code: 'MATH-2022-CAL1-DIFF-009', name: '직선 운동의 속도와 가속도'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-CAL1-INT',
        code: 'MATH-2022-CAL1-INT',
        name: '적분',
        concepts: [
          StudyConcept(code: 'MATH-2022-CAL1-INT-001', name: '다항함수의 부정적분'),
          StudyConcept(code: 'MATH-2022-CAL1-INT-002', name: '다항함수의 정적분'),
          StudyConcept(code: 'MATH-2022-CAL1-INT-003', name: '정적분으로 구하는 넓이'),
          StudyConcept(code: 'MATH-2022-CAL1-INT-004', name: '정적분과 직선 운동'),
        ],
      ),
    ],
  ),
  StudySubject(
    id: 'probability',
    name: '확률과 통계',
    courseCode: 'MATH-2022-PROB',
    units: [
      StudyUnit(
        id: 'demo-MATH-2022-PROB-COUNT',
        code: 'MATH-2022-PROB-COUNT',
        name: '경우의 수',
        concepts: [
          StudyConcept(
            code: 'MATH-2022-PROB-COUNT-001',
            name: '중복순열과 같은 것이 있는 순열',
          ),
          StudyConcept(code: 'MATH-2022-PROB-COUNT-002', name: '중복조합'),
          StudyConcept(code: 'MATH-2022-PROB-COUNT-003', name: '이항정리'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-PROB-PROB',
        code: 'MATH-2022-PROB-PROB',
        name: '확률',
        concepts: [
          StudyConcept(code: 'MATH-2022-PROB-PROB-001', name: '확률의 뜻과 기본 성질'),
          StudyConcept(code: 'MATH-2022-PROB-PROB-002', name: '확률의 덧셈과 여사건'),
          StudyConcept(code: 'MATH-2022-PROB-PROB-003', name: '조건부확률'),
          StudyConcept(code: 'MATH-2022-PROB-PROB-004', name: '독립·종속과 확률의 곱셈'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-PROB-STAT',
        code: 'MATH-2022-PROB-STAT',
        name: '통계',
        concepts: [
          StudyConcept(code: 'MATH-2022-PROB-STAT-001', name: '확률변수와 확률분포'),
          StudyConcept(
            code: 'MATH-2022-PROB-STAT-002',
            name: '이산확률변수의 평균과 표준편차',
          ),
          StudyConcept(code: 'MATH-2022-PROB-STAT-003', name: '이항분포'),
          StudyConcept(code: 'MATH-2022-PROB-STAT-004', name: '정규분포와 표준정규분포'),
          StudyConcept(code: 'MATH-2022-PROB-STAT-005', name: '모집단과 표본추출'),
          StudyConcept(code: 'MATH-2022-PROB-STAT-006', name: '표본평균과 모평균'),
          StudyConcept(code: 'MATH-2022-PROB-STAT-007', name: '표본비율과 모비율'),
          StudyConcept(
            code: 'MATH-2022-PROB-STAT-008',
            name: '모평균·모비율의 추정과 해석',
          ),
        ],
      ),
    ],
  ),
  StudySubject(
    id: 'calculus2',
    name: '미적분Ⅱ',
    courseCode: 'MATH-2022-CAL2',
    units: [
      StudyUnit(
        id: 'demo-MATH-2022-CAL2-LIMIT',
        code: 'MATH-2022-CAL2-LIMIT',
        name: '수열의 극한',
        concepts: [
          StudyConcept(code: 'MATH-2022-CAL2-LIMIT-001', name: '수열의 수렴과 극한 계산'),
          StudyConcept(code: 'MATH-2022-CAL2-LIMIT-002', name: '등비수열의 극한'),
          StudyConcept(code: 'MATH-2022-CAL2-LIMIT-003', name: '급수의 수렴과 등비급수'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-CAL2-DIFF',
        code: 'MATH-2022-CAL2-DIFF',
        name: '미분법',
        concepts: [
          StudyConcept(
            code: 'MATH-2022-CAL2-DIFF-001',
            name: '지수·로그함수의 극한과 미분',
          ),
          StudyConcept(
            code: 'MATH-2022-CAL2-DIFF-002',
            name: '삼각함수의 덧셈과 극한·미분',
          ),
          StudyConcept(code: 'MATH-2022-CAL2-DIFF-003', name: '몫과 합성함수의 미분'),
          StudyConcept(
            code: 'MATH-2022-CAL2-DIFF-004',
            name: '매개변수·음함수·역함수의 미분',
          ),
          StudyConcept(code: 'MATH-2022-CAL2-DIFF-005', name: '이계도함수와 그래프'),
          StudyConcept(
            code: 'MATH-2022-CAL2-DIFF-006',
            name: '접선과 방정식·부등식의 활용',
          ),
          StudyConcept(code: 'MATH-2022-CAL2-DIFF-007', name: '미분과 운동'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-CAL2-INT',
        code: 'MATH-2022-CAL2-INT',
        name: '적분법',
        concepts: [
          StudyConcept(
            code: 'MATH-2022-CAL2-INT-001',
            name: '여러 함수의 부정적분과 정적분',
          ),
          StudyConcept(code: 'MATH-2022-CAL2-INT-002', name: '치환적분과 부분적분'),
          StudyConcept(code: 'MATH-2022-CAL2-INT-003', name: '정적분과 급수의 관계'),
          StudyConcept(code: 'MATH-2022-CAL2-INT-004', name: '적분으로 구하는 넓이와 부피'),
          StudyConcept(code: 'MATH-2022-CAL2-INT-005', name: '적분과 운동'),
        ],
      ),
    ],
  ),
  StudySubject(
    id: 'geometry',
    name: '기하',
    courseCode: 'MATH-2022-GEO',
    units: [
      StudyUnit(
        id: 'demo-MATH-2022-GEO-CONIC',
        code: 'MATH-2022-GEO-CONIC',
        name: '이차곡선',
        concepts: [
          StudyConcept(code: 'MATH-2022-GEO-CONIC-001', name: '포물선'),
          StudyConcept(code: 'MATH-2022-GEO-CONIC-002', name: '타원'),
          StudyConcept(code: 'MATH-2022-GEO-CONIC-003', name: '쌍곡선'),
          StudyConcept(code: 'MATH-2022-GEO-CONIC-004', name: '이차곡선의 접선'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-GEO-SPACE',
        code: 'MATH-2022-GEO-SPACE',
        name: '공간도형과 공간좌표',
        concepts: [
          StudyConcept(code: 'MATH-2022-GEO-SPACE-001', name: '공간에서의 위치 관계'),
          StudyConcept(code: 'MATH-2022-GEO-SPACE-002', name: '삼수선 정리와 정사영'),
          StudyConcept(code: 'MATH-2022-GEO-SPACE-003', name: '공간좌표와 구의 방정식'),
        ],
      ),
      StudyUnit(
        id: 'demo-MATH-2022-GEO-VECTOR',
        code: 'MATH-2022-GEO-VECTOR',
        name: '벡터',
        concepts: [
          StudyConcept(code: 'MATH-2022-GEO-VECTOR-001', name: '평면·공간벡터와 연산'),
          StudyConcept(code: 'MATH-2022-GEO-VECTOR-002', name: '위치벡터와 좌표 표현'),
          StudyConcept(code: 'MATH-2022-GEO-VECTOR-003', name: '벡터의 내적'),
          StudyConcept(
            code: 'MATH-2022-GEO-VECTOR-004',
            name: '벡터로 표현하는 직선·평면·구',
          ),
        ],
      ),
    ],
  ),
];
