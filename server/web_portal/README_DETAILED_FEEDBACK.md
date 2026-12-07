# 상세 첨삭 서버 연결 · 2026-11-03

평가 결과(02)를 저장한 다음 AI 어댑터의 `run_feedback`으로 첨삭(07)을 만들고, 같은 문항의 평가 ID에 연결해 저장한다. AI 고정 버전은 `bce000b48bef2ee3c6067ff082334b92b96176a0`이다.

`전사 → 학생 확인 → 문항별 평가 저장 → 상세 첨삭 저장 → 결과 조회` 순서다. 첨삭의 진단·단계별 힌트·모범 피드백·개념 카드·시각화 자료는 AI 모듈이 만든 07 JSON을 보존한다. 서버는 점수·등급을 재계산하지 않으며, 다른 문항의 블록을 인용하거나 원래 등급을 바꾼 첨삭은 저장하지 않는다.

## DB와 설정

기존 013까지 적용된 DB에 관리자/소유자 계정으로 `sql/015_detailed_feedback.sql`을 한 번 적용한다. API의 새 결과 조회에도 015가 필요하다. 기존 DB·업로드 저장소 백업과 복원본 검증 후 운영 DB에 적용한다. 기존 SQL을 재실행하지 않는다.

015는 `feedback_results`를 추가한다. `(owner_id, evaluation_id, item_index)` 외래키로 사용자·문항을 묶고, `(owner_id, evaluation_id, version)`으로 중복을 막는다. 앱 역할에는 조회·추가만 허용한다. 기존 전사·평가 데이터는 수정하지 않는다.

```dotenv
AI_FEEDBACK_ENABLED=true
AI_FEEDBACK_BANK_PATH=
AI_FEEDBACK_MAPPING_DB=
```

서버를 갱신한 뒤 `git submodule update --init --recursive`로 새 AI 버전도 받는다. `requirements-worker.txt`를 설치하고 API와 워커를 재시작한다. 나머지 DB·저장 경로·AI 키 설정은 기존과 같다. 실제 키는 비공개 `.env` 또는 서비스 환경변수에서 읽는다.

`AI_FEEDBACK_ENABLED` 기본값은 `false`다. 켜면 문항별 추가 AI 호출이 발생하며, 첨삭이 끝날 때까지 기존 `EVALUATING` 상태를 유지한다. 이미 저장한 점수와 첨삭의 상태는 별도로 조회한다.

기출 경로를 비워 두면 서버의 빈 문항 목록을 넘긴다. AI 저장소에 있는 예시 문항과 가짜 정답률을 사용자에게 추천하지 않는다. 실제 기출 JSON이 준비되면 `AI_FEEDBACK_BANK_PATH`를 지정한다. 자동연결 시스템의 승인 매핑도 적용하려면 `AI_FEEDBACK_MAPPING_DB`를 함께 지정한다. 경로는 절대 경로 또는 서버 프로젝트 기준 상대 경로다. 매핑 DB만 단독 지정하는 설정은 거부한다. 실제 기출 파일·매핑 DB는 Git에 올리지 않는다.

## 조회 계약

기존 `GET /api/v1/submissions/{id}/result`의 `items[]`에 `detailedFeedback`을 추가한다. 평가 결과 `result`는 유지한다. 첨삭을 생성하지 않았거나 아직 저장하지 않았으면 `null`이다.

```json
{
  "itemIndex": 0,
  "attemptNo": 1,
  "status": "COMPLETED",
  "result": {"evaluationId": "...", "evaluation": {"grade": "B"}},
  "detailedFeedback": {
    "contractVersion": "FEEDBACK_20261101",
    "version": 1,
    "status": "COMPLETED",
    "needsReview": false,
    "mode": "live",
    "payload": {"contractVersion": "FEEDBACK_20261101", "itemIndex": 0},
    "errorCode": null
  }
}
```

위 예시는 필드 구조만 보여 준다. `payload`의 전체 계약은 `contracts/feedback_20261101/07_feedback_result.schema.json`이다.

- `COMPLETED`: 07 JSON이 있다. `needsReview=true`면 확인 필요 안내를 표시한다.
- `FAILED`: 첨삭을 만들거나 검증하지 못했다. `payload=null`, `errorCode=FEEDBACK_UNAVAILABLE`이다. 기존 점수·등급·기본 피드백을 표시할 수 있다.
- `SKIPPED`: AI 어댑터가 첨삭 대상이 아니라고 응답했다. `payload=null`이다.

AI 모듈이 제공자 오류를 기본 첨삭으로 대체한 경우에는 `COMPLETED`지만 `needsReview=true`, `flags`에 `AI_FAILED_FALLBACK`이 있다. 현재 AI의 기본 mock 클라이언트는 첨삭용 모의 응답을 제공하지 않아 이 대체 경로를 사용한다. mock 결과는 실제 첨삭 품질 검증을 뜻하지 않는다.

앱에서는 `summary → marks/diagnoses → hints → modelFeedback → conceptCard → visuals → similarQuestions/nextSteps` 순서로 사용할 수 있다. `marks`의 블록 위치는 같은 문항의 전사 결과에서 찾는다. `mode=mock`은 예시 결과로 표시한다. `needsReview`는 검토가 필요하다는 표시이며 사람의 검토가 실제 진행 중임을 뜻하지 않는다. L1~L3 학습목표와 A/B/C 평가등급을 서로 치환하지 않는다.

## 실패·중단 처리와 남은 범위

평가를 먼저 독립 트랜잭션으로 저장한다. 첨삭 실패는 해당 평가를 삭제하거나 작업 전체를 실패로 바꾸지 않는다. 첨삭 오류 상세·제공자 응답·키는 공개 응답에 넣지 않는다. 만료된 lease의 워커는 첨삭도 저장할 수 없다.

워커가 중단됐다 재개되면 기존 평가·첨삭을 재사용하고, 평가만 저장된 문항에는 빠진 첨삭 단계를 진행한다. 저장된 FAILED 첨삭의 자동 재시도·사용자 재생성·문항별 실패 평가 저장은 이번 범위에 포함하지 않는다.

현재 개념 카드·오개념 사전·개념 그래프의 기준자료는 주로 미적분Ⅰ 초안이다. 전 과목 자료의 운영 DB 등록, 의미 검수, 실제 기출·승인 매핑 연결, 앱의 상세 첨삭 UI, 운영 PostgreSQL/AWS 적용, 실제 키 호출·시간·비용 측정은 별도 확인이 필요하다. 여러 파일에서 문항 번호만으로 전사를 합치는 AI 로직도 후속 검증 대상이다.
