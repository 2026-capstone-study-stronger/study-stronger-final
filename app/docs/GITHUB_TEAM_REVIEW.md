# GitHub 팀 코드 대조 및 업로드 전 검토

확인: 2026-10-27 (Asia/Seoul). 로컬 검토 문서이며 GitHub/Drive 게시본이 아니다.

## 10/27 권한 추가 후 확인 (이전 접근 범위보다 우선)

- 조직의 3개 비공개 저장소 모두 접근 확인: `study-stronger-app`, `study-stronger-server`, `study-stronger-ai`.
- app 저장소는 GitHub API가 `Git Repository is empty`(409)를 반환한다. 현재 앱 전체 코드는 아직 없고 업로드 대상 후보가 확인됐다. 업로드는 수행하지 않았다.
- AI main 기준 `8a8cca8b94f3bf01d6b009531bd651272885b416`. README, docs/17_프로토타입_채점연동(10.27).md, 12_코드/pipeline/api_router.py를 읽었다. 전체 AI 코드/실제 모델 호출/성능 수치를 재검증한 것은 아니다.
- AI 저장소에는 전사·학생 수정·평가 모듈과 mock/live 경로가 있다. 앞서 확인한 서버의 v1 evaluate 미연결과 구분한다. AI 코드 자체가 없다는 의미가 아니다.
- 현재 AI HTTP 라우터는 작업 ID를 빠르게 접수한 뒤 조회하는 큐 API가 아니라 호출 완료까지 응답을 기다리는 구조다. run_in_threadpool도 HTTP 응답과 독립된 영속 작업/완료 알림을 만들지 않는다. 서버의 job/result 저장·상태 조회에 연결하는 어댑터가 필요하다. 프론트 기본 15초 요청 제한으로 AI 엔드포인트를 직접 호출하지 않는다.
- AI 입력은 JPEG/PNG 사진, PDF는 서버가 쪽 이미지로 변환해야 한다. 앱의 PDF 제출·서버의 합계 20쪽과 AI 모듈의 사진 1~5장 한도 사이 변환/분할 정책을 맞춰야 한다. PNG를 앱 신규 제출에 임의 추가하지 않았다.
- AI 문서의 학생 전사 확인/수정, 등급 표시·EXP 및 DB 필드 제안은 기존 미정 정책과 대조해야 한다. 소스의 제안만으로 팀 합의나 앱 구현 완료로 간주하지 않는다.

## 읽은 범위

- 연결 계정에서 확인된 조직 저장소: [study-stronger-server](https://github.com/2026-capstone-study-stronger/study-stronger-server) 1개, 비공개. 현재 보이는 브랜치는 main 1개다. 조직의 접근할 수 없는 다른 저장소가 없다고 단정하지 않는다.
- 검토 기준: main의 `80ad99f863595baf926edc7f24fe2542880e15c2`. README 표기는 서버 0.8.1 / 소스 10/26 / 문서 정리 10/27이다.
- README.md, README_FLUTTER.md, AI_GRADING_HANDOFF.md, prototype_api.py, integration_access.py, processing.py, processing_storage.py, flutter_example/study_api.dart 및 local_study.py의 세션 모델을 읽었다. 전체 서버 코드의 보안·운영 감사나 실제 DB 실행 검증은 아니다.
- 현재 Flutter 작업 폴더는 Git 저장소가 아니며 저장소 내용 덮어쓰기·커밋·push·PR 생성은 하지 않았다. 서버 저장소에는 Flutter HTTP 예제만 있고 현재 앱 전체와 합칠 프론트 저장소는 확인되지 않았다.

## 비교 결과

| 항목 | 팀 서버 코드 | 현재 Flutter / 이번 반영 |
| --- | --- | --- |
| 접속 | local 외 integration 모드, Host/IP/Origin 목록, X-Study-Local와 X-Study-Token, GET /connection | API_BASE_URL / STUDY_DEV_TOKEN 지원과 개발 키 헤더·checkConnection 준비. 예전 STUDY_API_BASE_URL도 기본값 대체로 보존. 실제 키나 서버 접속은 아직 없음. |
| Chrome | 0.8.1은 integration 모드 CORS 설정 제공. 기본 Flutter Origin은 localhost/127.0.0.1:5173 | CORS 미지원이라는 예전 확인사항은 갱신한다. 서버 설정/키 전달/실제 CORS 검증이 남는다. 현재 7359는 더미 앱 미리보기용이며 서버 기본 허용 포트가 아니다. |
| 세션 | SessionCreate는 선택적 단일 unitId | 앱 복수 단원과 차이가 그대로 남음. 한 단원을 임의로 선택해서 보내지 않음. |
| 제출 제목 | SubmissionCreateV1에는 title 없음 | 제목 UI는 유지. 서버에 무단 필드 추가 전송하지 않으며 보존 방법 합의 필요. |
| 상태 조회 | v1 /status는 status=QUEUED/PROCESSING/COMPLETED/FAILED/REJECTED 등을 응답. 별도의 처리 단계·오류 보존 | 준비 DTO에서 status를 우선 읽도록 수정. 과거 processingStatus 입력도 호환. 503 AI_NOT_CONFIGURED는 대기, 409 EVALUATION_NOT_REQUESTED/RESULT_NOT_READY는 실제 연동 시 구분 필요. |
| AI 실행 | v1 evaluate는 여전히 503 AI_NOT_CONFIGURED. W4 내부 import 및 구버전 작업/lease 저장 함수가 있음 | 워커·callback·이벤트 스트림·푸시 전달은 완료로 보지 않음. 35초 더미로 앱 안 채점/알림 흐름 구현. |
| 채점 시간 | 팀원 구두 공유 평균 30~40초. 저장소에서 실측 근거/운영 보장 시간은 확인하지 못함 | 35초 시연. 불확정 진행 표시와 경과 시간, 화면 이동 허용. 40초가 지나도 자동 실패/완료하지 않음. |
| 완료 알림 | 확인한 트리에 푸시/SSE/WebSocket 전송 경로 없음. v1 상태/결과 조회는 있음 | 메모리 상태 전이를 구독해 앱 안 배너+알림함+정확한 제출 결과 연결. 새로고침/앱 종료 후 복구·OS 알림은 미구현. |
| 원본/계약 | UUID 요청 중복 처리, 전체 문서 합계 20쪽, W4 결과, 공통 개발 사용자 | UUID·서버 ID/더미 ID 분리 유지, 중복 fileId DTO 거부 추가. 서버 UUID 매핑·페이지 분석·원격 저장소는 후속. |

근거 파일:
- [서버 실행/범위](https://github.com/2026-capstone-study-stronger/study-stronger-server/blob/80ad99f863595baf926edc7f24fe2542880e15c2/README.md)
- [Flutter 통합 접속](https://github.com/2026-capstone-study-stronger/study-stronger-server/blob/80ad99f863595baf926edc7f24fe2542880e15c2/README_FLUTTER.md)
- [v1 API 실제 구현](https://github.com/2026-capstone-study-stronger/study-stronger-server/blob/80ad99f863595baf926edc7f24fe2542880e15c2/prototype_api.py)
- [AI 인계와 미정 계약](https://github.com/2026-capstone-study-stronger/study-stronger-server/blob/80ad99f863595baf926edc7f24fe2542880e15c2/AI_GRADING_HANDOFF.md)

## 이번 앱 검수

1. 프로젝트 폴더에서 `flutter run -d chrome` 실행. 서버 설정 파일 없이 더미 모드로 검수한다.
2. 기록 탭의 미제출 ‘기하 학습’에서 ‘이 학습의 산출물 제출’을 연다. 제목과 JPG/JPEG/PDF를 넣고 정상 전송으로 제출한다.
3. 기록 상세에서 ‘평가받기’. ‘채점 중 · 예시’, 30~40초 안내, 경과 시간과 ‘기록 목록 보기’를 확인한다.
4. 기록 목록 보기 → 학습/기록 등 다른 탭에서 약 35초 기다린다. 상단 채점 중 건수, 완료 배너, 알림 미읽음 숫자를 확인한다.
5. ‘알림’ → 완료 항목을 누른다. 해당 제출의 평가 결과가 열리고 읽음 숫자가 줄어야 한다. 원래 넣어둔 완료 예시는 새 알림을 만들지 않는다.
6. 새 학습 제출에서 실패/근거 부족/평가 연결 대기 예시를 선택하고 같은 흐름을 확인한다. 완료로 잘못 안내하지 않아야 한다.
7. 타이머와 제출 작성 중에는 입력 보호를 위해 알림 결과 이동이 잠긴다. 알림 수신과 보관은 이어지고 작업을 마치면 열 수 있다.

## 실제 연동과 업로드 전에 남은 일

- 프론트 전용 저장소를 만들지, 기존 저장소 하위 폴더로 넣을지 업로드 위치를 확인한다. 기존 서버 루트에 Flutter 파일을 덮어쓰지 않는다.
- 다중 단원/제목 저장 정책 합의 후 원격 저장소를 연결한다.
- AI 담당자 실제 실행 계약: 작업 생성의 빠른 접수 응답, job/submission ID, 상태 조회 간격·중단·재개, 오류/재시도와 결과 저장 확정. 채점 전체를 한 HTTP 요청의 응답으로 기다리지 않는 구조가 필요하다.
- 앱 종료 후 알림은 서버 워커와 FCM/Web Push 등 별도 설계·권한·영속 상태가 필요하다. 현재 앱 안 알림과 혼동하지 않는다.
- 서버 개발 키 파일은 별도 전달받고 커밋하지 않는다. .gitignore에 flutter_dev.json/변형·환경 파일·개인키 제외 규칙을 추가했다. 키를 발급/변경하거나 팀 서버 설정을 바꾸지는 않았다.
- 사용자 비교·검수 후 업로드한다. Drive 공유 문서도 기존 요청대로 검수 후 작성한다.

## 실제 수행한 검증과 미확인 항목

- 최종 Flutter 전체 테스트 53개 통과, 정적 검사 이상 없음, 웹 빌드 성공.
- 자동 화면 테스트 390×844/320×568: 35초 채점 중 다른 탭 사용, 완료 배너·미읽음, 알림→정확한 결과 연결, 읽음 처리. 65초 대기 예시로 40초 초과가 실패로 바뀌지 않는 것도 확인했다. 초기 데이터 조용히 로드, 동시 작업·재조회·재시도 중복 알림 방지도 검증했다.
- HTTP 테스트는 모의 클라이언트이며 실제 팀 서버/DB/AI는 호출하지 않았다.
- Chrome: 공통 상단 알림 버튼, 알림함 빈 상태/닫기, 기록/제출 화면 전환 확인. 실제 파일 선택부터 완료 알림까지의 연속 동작은 자동 첨부 권한 제한과 최소화된 Chrome 네이티브 창 때문에 검증하지 못했다. 브라우저 권한 설정은 바꾸지 않았다. 기본 파일 선택은 사용자가 위 검수 순서로 확인할 항목이다.

## 상단 팝업 후속 검수 (10/27)

채점 완료 후 앱 상단 네모 팝업을 확인한다. ‘채점이 완료됐어요. / 기록에서 확인할 수 있어요.’ 본문을 누르면 해당 결과가 열린다. 닫기나 6초 자동 닫기 후에도 기록/미읽음이 유지되는지 확인한다. 알림함은 이제 앱 너비 안에서 열린다. 최신 앱 검증은 전체 59개 테스트·정적 검사·웹 빌드이며, 이전 53개 기록은 당시 결과다. 실제 서버/AI/푸시 연결 범위는 바뀌지 않았다.

10/27 버튼 정리 후 검수: 제출 상세/기록 카드의 ‘평가받기’→채점 중 ‘기록 목록 보기’→완료 결과 확인을 사용한다. 결과 없는 회상·복습 버튼은 제출 상세에 없다. 해당 학습 결과를 확인한 다음 학습 탭을 누르면 새 과목 선택으로 돌아가며 기록은 보존한다.
