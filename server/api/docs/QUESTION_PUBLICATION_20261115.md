# 문항 승인·문제은행·복습 연결 — 2026-11-15

정답률과 AI 분류가 완료된 문항을 사용자 요청에 따라 일괄 승인한다. 최신 정답률·출처 URL·정답·이미지·이전 버전을 보존하고, 단원·주개념·보조개념·AI 난이도를 새 버전에 통합한다. ACTIVE·delivery_ready·매퍼 CONFIRMED를 함께 설정한다.

승인 근거는 `USER_BULK_AI_APPROVAL`이다. `review.checkedBy`와 수집 근거에 승인자를 기록하며, 독립적인 수동 전사·풀이 검산을 했다는 뜻은 아니다. 전달 분류 중 정상 2,144건이 대상이고 이미지 입력 5건·교육과정 범위 18건은 분류 미완료로 유지한다. 이미지가 복구된 가형 23번도 재분류가 필요하다. 다른 단원의 보조개념을 사용하는 686문항도 전체 개념 연결을 유지한다.

## 앱 API

0.10 서버는 기존 개인 인증을 사용하며 `/dev` 라우터를 `/api/v1`에도 연결한다.

| 경로 | 동작 |
|---|---|
| GET `/api/v1/questions` | 최신 승인 문항·문제 이미지·실측 정답률·출처 |
| GET `/api/v1/questions/coverage` | 전체·정답률 보유·분류 승인·사용 가능 개수와 비율 |
| GET `/api/v1/questions/recommendations?conceptCode=…` | 같은 개념에서 목표 정답률에 가까운 승인 문항 |
| GET `/api/v1/submissions/{id}/review-questions` | 본인 제출의 최신 평가 개념에 연결된 복습 문제 |
| GET `/api/v1/reviews/{id}/questions` | 본인 복습 일정에 연결된 문제 |
| GET `/api/v1/questions/{id}/versions/{version}/prompt/{position}` | 승인된 버전 또는 본인 회차에 고정된 문제 이미지 |
| POST `/api/v1/question-runs` | questionIds와 선택적인 reviewId·sourceSubmissionId로 풀이 회차 생성 |
| POST `/api/v1/question-runs/{id}/answers` | 서버 채점과 연결된 본인 복습 완료 기록 |
| GET `/api/v1/question-runs/{id}/items/{item}/explanation/{position}` | 본인 회차의 답안 제출 후 해설 이미지 |

문제은행과 복습은 같은 questionId·questionVersionId를 사용한다. 실측 정답률을 AI 추정으로 대체하지 않는다. 답안 제출 전에 정답·해설을 반환하지 않는다. EXP·Rating 규칙은 추가하지 않는다.

## 적용

현재 환경에서 서버 SSH가 차단되어 아래 명령을 실제 서버에 실행하지 않았다. 서버의 기존 변경분과 코드 차이를 확인하고 0.10에서 먼저 검증한다. 사용자의 명시적인 업로드 승인에 따라 분류 입력 2,167건과 개념 연결 제안 2,144건을 `data/ai_classifications_20261114`에 포함했다. 이 디렉터리 또는 검증된 원본 ZIP을 입력으로 사용한다. 분류·개념 제안만 포함하며, 오래된 정답률과 API 사용량은 제외했다. 원본 ZIP·내부 전달 문서·앱 점검표는 포함하지 않는다. 데이터 업로드 완료와 실제 DB 승인·배포 완료는 별개다.

```sh
cd /home/ubuntu/study-stronger-server
# 저장소의 분류 입력을 사용한다.
SOURCE=data/ai_classifications_20261114
sudo -n -u postgres psql -v ON_ERROR_STOP=1 -d study_rpg -f sql/20261115_question_review_links.sql

# SOURCE는 분류 데이터 디렉터리다. 검증된 원본 ZIP 경로도 지원한다.
# 첫 실행은 DB 변경을 전부 롤백한다.
sudo -n env PYTHONPATH=. .venv/bin/python tools/approve_classified_questions.py \
  --source "$SOURCE" --out backups/question_publication_20261115 \
  --database study_rpg --local-admin --approved-by 'user-bulk-approval-20261115'

# 같은 입력의 검증 통과 후 적용한다. 전체 DB 백업이 먼저 생성된다.
sudo -n env PYTHONPATH=. .venv/bin/python tools/approve_classified_questions.py \
  --source "$SOURCE" --out backups/question_publication_20261115 \
  --database study_rpg --local-admin --approved-by 'user-bulk-approval-20261115' --commit
```

committed 폴더의 `questions_v03_all_2167_integrated.json`과 `approved_mapping.sqlite`는 기존 AI 첨삭의 bank_path·mapping_db에도 사용할 수 있다. 실제 워커의 run_feedback 지원 버전과 환경 설정을 확인하고 연결한다. 앱 복습 API는 저장된 평가 개념을 읽으므로 새 AI 호출이 필요하지 않다.

로컬 승인·비공개 출력 테스트 7개와 전달 분류 2,144건의 개념·주단원·제안 형식 검사는 통과했다. GitHub Actions의 별도 PostgreSQL·HTTP 검사도 통과했다. ID 일치·채점 재시도·복습 완료·본인 회차 버전 고정·해설 노출 시점을 검증한다. 평가가 갱신되면 최신 평가 작업의 개념만 복습에 사용한다. 실제 서버 승인·재시작·모바일 실연결은 별도 확인이 필요하다.
