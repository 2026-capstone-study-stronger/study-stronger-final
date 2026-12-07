# 단원별 문제은행·복습·능동회상 통합

검증 기준은 2026-11-16의 `question-library-20261116` 실행본이다. 이후의 별도 배포를 이 문서나 PR로 되돌리지 않는다. GitHub 코드 게시와 현재 서버의 실행 경로 변경은 별도 작업이다.

## 제공 기능

- `GET /api/v1/questions/catalog`: 승인·공급 가능한 과정과 단원별 실제 문항 수.
- `GET /api/v1/questions/explore`: 과정·단원·난이도·문제집 필터, 추천 이유와 로그인한 사용자의 풀이 이력. 최근 오답·미풀이·완료 여부를 사용하며 개인 숙달 점수를 만들지 않는다.
- `GET /api/v1/questions/collections`: 단원별 최대 10문항의 자동 대표 문제집. 주개념 다양성과 난이도 균형을 사용하고 구성 버전·개념 수·개인 풀이 진도를 제공한다. 전문가 중요도나 출제 빈도 순위가 아니다.
- `GET /api/v1/question-runs?status=COMPLETED|IN_PROGRESS|ALL`: 소유한 풀이 회차와 고정 문항 버전·답안·정답·해설 재조회. 답안·해설은 제출 전 공개하지 않는다.
- `GET /api/v1/sessions/{id}/recall-options`: 본인 학습에서 근거가 연결된 회상 유형과 질문 수.
- 기존 학습 범위·복습 후보·세션 기반 복습 생성·채점·복습 완료와 능동회상 생성·답변 저장·평가·피드백 재조회를 함께 제공한다. 기존 questionIds 기반 문제은행 회차와 sessionId 기반 복습 계약을 모두 유지한다.

모든 계정 API와 이미지는 기존 서비스 인증을 사용한다. 계정 간 회차·학습·회상 접근은 404, 익명 문항 접근은 401이다. AI 모듈은 검증한 기존 커밋 `f7958169ae6be73c6f2b1f4228a7f2c5eba710d4`로 고정한다. 별도 문항/매핑 파일을 설정할 때는 API DB와 동일한 최신 승인본을 사용한다.

## 문항·학습 자료

| 항목 | 검증 결과 |
|---|---|
| 전체 | 2,167 |
| 실측 정답률 있음 / 없음 | 2,167 (100%) / 0 (0%) |
| 분류 완료·사용자 승인·일반 공급 | 2,144 (98.94%) |
| 보류 | 재분류 5, 교육과정 범위 검토 18 |
| 엄격한 세션 선택 | 승인본 중 125건 추가 제외: 필수 개념 매핑 불일치 123, PARTIAL 2 |

sourceKey·원본 이미지 SHA·버전으로 연결하고 최신 DB의 정답률·출처, 정답·이미지·해설·과거 버전을 보존했다. 다른 단원의 보조개념을 쓰는 686문항 연결도 유지했다. 승인 근거는 사용자 일괄 승인 `USER_BULK_AI_APPROVAL`이다. 전문가의 독립 풀이 검산을 수행했다는 뜻은 아니다.

사용자의 “외부 전송 없이 5문항 보류” 결정을 유지한다. 복구한 이미지에 이전의 빈 이미지 분류를 적용하지 않는다. 기출 원본·문제은행 저장 파일·DB 백업은 이 PR에 포함하지 않는다. 이미 승인받아 main에 있는 분류 입력 데이터는 유지한다.

서비스 개념 120개의 빈 설명을 버전 있는 수학 참고 자료로 보완했다. namespace·코드·이름이 모두 맞는 경우에만 사용하고 기존 검증 설명/교육자료를 우선한다. 정의·작성 근거·버전은 회상 루브릭에 고정하며 전문가 검토 완료 또는 교육과정 브리지 승인으로 표시하지 않는다. 학습 근거나 자료가 부족한 경우는 질문을 만들지 않고 이유를 반환한다.

## DB 이관과 설정

기존 `.env`, DB, 저장소와 서비스 설정을 보존하고 먼저 코드·DB·파일을 백업한다. 이 PR을 받은 것만으로 운영 DB나 서비스를 자동 변경하지 않는다.

새 설치의 순서는 기존 013 이후 `014_learning_context_recall_review.sql` → `015_optional_math_grade.sql` → `016_detailed_feedback.sql` → `20261115_question_review_links.sql`이다. 기존 003·006–013 및 교육과정 초기화가 먼저 필요하다. 격리 검사 실행기가 이 순서와 이전 데이터 보존을 검증한다.

main의 기존 `015_detailed_feedback.sql`은 내용과 제약 이름을 보존해 `016_detailed_feedback.sql`로 파일명을 옮겼다. 이미 `feedback_results`가 있는 DB에는 016을 다시 적용하지 않는다. `users.math_grade`가 있으면 선택 성적 015도 재적용하지 않는다. 학습 연결 014 적용 여부와 데이터 준비는 `inspect_learning_readiness.py` 및 기존 이관 기록으로 확인한다. 문항 승인 도구의 실행은 별도 승인·백업·검증 절차를 따른다.

실제 분류와 회상 의미 평가를 사용할 경우 API/worker가 같은 DB·저장 경로와 비공개 AI 설정을 사용해야 한다. `LEARNING_CLASSIFICATION_ENABLED=true`, `RECALL_SEMANTIC_ENABLED=true` 및 worker 실행 여부를 확인한다. 기본 예제 설정은 외부 호출을 활성화하지 않는다. 키는 앱·GitHub·문서에 넣지 않는다.

## 검증

- 검증 당시 서버 284개, 앱 246개 자동 검사 통과. 앱 실서버 선택 검사 4개는 기본 실행에서 제외.
- 실제 인증 HTTPS 25개 검사: 단원/난이도·추천 근거·문제집 구성·개인 이력·원본 이미지·버전과 정답률 고정·서버 채점·복습 채점과 기록·계정 소유권 확인.
- 합성 학습 전사·평가 후 검증 개념 1개, 평가 추천 3개, 엄격한 복습 후보 25개를 확인했다. 능동회상은 QUEUED → RUNNING → EVALUATED/COMPLETED와 실제 PARTIAL 피드백 저장까지 확인했다. 보류한 기출 5문항은 전송하지 않았다.
- Chrome 클릭 검사 12개: 필터·문제집·문항 이미지·문제은행 답안 제출·풀이 기록 재열기·복습 문항 열기·실제 회상 피드백. 브라우저에서 복습 5문항 모두 입력/제출하는 동작은 별도 범위이며 복습 채점은 인증 API로 검증했다.
- 물리 Android와 Windows SDK 설치 검증을 위 결과와 혼동하지 않는다.

재현 명령:

```sh
python -m pip install -r requirements-dev.txt -r requirements-auth.txt -r requirements-worker.txt
git submodule update --init ai_model
python tests/run_learning_link.py
python export_learning_link_contracts.py --check
```

`pg_config`와 PostgreSQL 실행 도구가 필요하며 일반 사용자로 실행한다. 검사 DB·파일은 임시 디렉터리에 분리되고 실제 `.env` DB와 AI 키를 사용하지 않는다.

추천은 현재 방식으로 유지하며 [BKT 기반 사용자별 개인화](RECOMMENDATION_ROADMAP.md)는 후속 계획이다. Rating에 연결할 실측 정답률·출처·문항 버전과 풀이 이력은 보존하되 점수 정책을 임의 확정하지 않는다.
