# 2022 개정 고등수학 능동회상 질문은행 — 2026-11-16 초안

## 범위 및 상태

이 폴더에는 **7과목, 120개 개념, 480개 자체 제작 능동회상 문항**이 과목별 JSON으로 보관됩니다.
개념마다 **단답형(SHORT_ANSWER), 4지선다형(MULTIPLE_CHOICE), O/X(TRUE_FALSE), 서술형(ESSAY) 각 1개**가 있습니다.

| 과목 | 개념 수 | 문항 수 | 2028학년도 수능 학습 분류 | 파일 |
|---|---:|---:|---|---|
| 공통수학1 | 24 | 96 | 간접 연계 선수 개념 | `20261116_common_math1_draft.json` |
| 공통수학2 | 18 | 72 | 간접 연계 선수 개념 | `20261116_common_math2_draft.json` |
| 대수 | 20 | 80 | 직접 출제과목 | `20261116_algebra_draft.json` |
| 미적분Ⅰ | 17 | 68 | 직접 출제과목 | `20261116_calculus1_draft.json` |
| 확률과 통계 | 15 | 60 | 직접 출제과목 | `20261116_probability_statistics_draft.json` |
| 미적분Ⅱ | 15 | 60 | 별도 심화 학습 | `20261116_calculus2_draft.json` |
| 기하 | 11 | 44 | 별도 심화 학습 | `20261116_geometry_draft.json` |

**주의: 모두 `status=DRAFT_NOT_APPROVED`, `published=false`. 서버 DB 등록, 사용자 앱 배포, 교사 검수는 별도입니다.**
현재 자동 검증은 개념 수·문항 수·유형·중복 ID·정답 ID·필드 존재·비공개 상태만 확인했습니다.
선택지의 난이도와 타당성, 단답형 동치 표현, 일부 내부 개념 설명의 개념코드 정합성, 수식 표기 및 서술형 채점 요소는 **전문 검수 필수**입니다. 특히 원래 `concept_reference` 파일 자체가 교과 전문가 검토 전 초안이므로 이를 무비판적으로 공식 지식으로 표시하면 안 됩니다.

## JSON 문항 구조

```json
{
  "id": "MATH-2022-ALG-EXPLOG-001-SA-01",
  "conceptCode": "MATH-2022-ALG-EXPLOG-001",
  "course": "대수",
  "csatScope": "CSAT_2028_DIRECT",
  "type": "SHORT_ANSWER",
  "prompt": "실수 범위에서 √((-3)²)의 값은?",
  "correctAnswer": "3",
  "acceptedAnswers": ["3"],
  "explanation": "정답은 '3'이다. ...",
  "grading": {"method": "INTEGER_EXACT", "fullScore": 1, "partialScore": 0},
  "status": "DRAFT_NOT_APPROVED",
  "published": false,
  "provenance": {"creditLine": "Study Stronger 자체 제작 · 교육부 2022 개정 ..."}
}
```

- `MULTIPLE_CHOICE`: `options`(1~4), `correctAnswer`(보기 ID), `grading.method=EXACT_CHOICE_ID`. 문항별 정답에 대한 오답 후보 3개를 생성했습니다. 일부 오답 후보는 검수 필요.
- `TRUE_FALSE`: `options`(O/X), `correctAnswer`(O 또는 X).
- `ESSAY`: `expectedPoints`(개념 30%, 조건·근거 50%, 오개념 교정 20%), `grading.method=SEMANTIC_AI_OR_TEACHER`. **자동 텍스트 일치로 서술형을 확정 채점해서는 안 됩니다.**
- `SHORT_ANSWER`: 정수는 기존 서버의 정수 정규화 방식으로 채점 가능. 수식·문자 답안은 문자열 일치만으로 채점하면 정답을 놓칠 수 있으므로 동치 검증/수동검수 로직 추가 필요.

## 출처 공개 및 권리 처리

이 파일의 문항은 **기존 내부 개념 참고자료를 이용해 자체 제작한 초안**입니다.
NCIC·EBSMath·KICE 사이트에 수록된 문항을 그대로 옮긴 것이 아닙니다.
각 문항의 `provenance`는 다음 구분을 명시합니다.

1. `primarySource`: **실제 문항 제작 입력으로 사용한** 팀 내부 `concept_reference_*.json` 파일 및 정확한 개념코드
2. `curriculum.achievementCodes` / `achievementStatements`: 내부 개념자료에 인용된 **교육부 2022 개정 성취기준**과 NCIC 참조
3. `otherResources`: EBSMath(수학 학습 콘텐츠), KICE(평가 참고), 교육부(2028 수능 범위) — **개별 문항의 직접 출처가 아닌 참고기관**
4. `creditLine`: 학생에게 표시할 제작 주체와 교육과정 근거

참조 경로:
- 국가교육과정정보센터 NCIC: https://ncic.re.kr/
- EBSMath: https://www.ebsmath.co.kr/
- 한국교육과정평가원 KICE: https://www.kice.re.kr/
- 교육부 2028학년도 대입 안내(출제과목 참고): https://www.moe.go.kr/boardCnts/viewRenew.do?boardID=72722&boardSeq=103144&lev=0&opType=N&page=5&s=moe
- 직접 제작 입력: 동일 GitHub 저장소 `05_피드백자료/concept_reference_*.json`

권장 앱 표기: `Study Stronger 자체 제작 · 근거 성취기준 [코드] (교육부 2022 개정) · 개념 출처 보기`.
NCIC·EBSMath·KICE에서 직접 가져온 문제인 것처럼 표시하지 않습니다. 외부 콘텐츠를 추후 채택할 경우 각 출처의 재사용·생성형 AI 입력 허락을 별도로 확인해야 합니다.

## 서버 통합 시 주의사항

- 현재 서버 `question_bank.py`의 `INTEGER`, `CHOICE` 채점 로직은 그대로 활용하되 이 JSON을 기존 기출 `question_versions`에 즉시 일괄 승인/배포하지 않습니다.
- **별도 능동회상 문항은행**과 질문 버전/승인 단계가 바람직합니다. 각 문항의 `conceptCode`로 `concepts.code`를 조회하고 `recall_attempts` 및 `recall_answers`에 출제 버전·응답·결과를 연결합니다.
- 학생에게 제공하는 출제 응답은 정답·모범답안·채점용 `expectedPoints`를 포함하지 않습니다.
- 부분점수·BKT 업데이트는 채점 신뢰도가 확보된 문항에만 적용합니다.
- 수능 직접 범위(`CSAT_2028_DIRECT`)와 심화 범위(`ADVANCED_NOT_CSAT_2028`)를 혼동해 추천하지 않습니다.

## 검증 현황

2026-11-16에 GitHub 최신 파일 7개를 다시 읽고 다음을 확인했습니다.

- 총 480문항, 120개 개념, 개념당 4유형
- 유형별 120개
- 유일 문항 ID, 4지선다 보기 4개·중복 없음, 정답 ID 유효
- O/X 정답 범위, 서술형 루브릭 3개 요소, 필수 출처·채점 필드
- 모두 비공개 초안 상태

**교수/교사 검수나 앱 연동 테스트가 통과했다는 뜻이 아닙니다.**
