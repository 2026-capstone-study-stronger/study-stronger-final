# 008 W4 저장 계약 안내

최신 계약은 contracts/w4 및 prototype_storage.py, README_008.md를 따릅니다. 아래 007의 RUBRIC_3_LEVEL_V1 전용 함수는 기존 결과 호환용이며 W4 JSON을 직접 받지 않습니다. 실제 AI 실행과 W4 저장 연결은 별도 어댑터가 필요합니다.

# PDF 제출 → 실제 AI 채점 연결

이번 구현은 저장·세션·PDF 접수까지다. AI 서버 주소/인증/요청·응답 계약은 아직 받지 않았다.
기존 API 통합본의 예시 점수/루브릭/EXP 값을 실제 데이터로 사용하지 않는다.
태블릿 캔버스, 노트 페이지, 필기 스트로크 입력은 새 흐름에 필요하지 않다.

## 현재 백엔드가 보존하는 입력

| 입력 | 제공 근거 |
| --- | --- |
| submissionId / sessionId | 고정 제출·실제 학습 세션 |
| subjectId / 선택적 unitId | 세션의 실제 수학 과목 및 확인된 단원. 미확인은 NULL |
| artifactType | 풀이/개념 정리/혼합 구분 |
| 제출 PDF 원본 | 본인 READY file_assets, 불변 SHA-256 및 byte_size |
| PDF 순서와 페이지 | submission_files.file_order / 접수 때 고정된 selected_pages |
| contentSha256 | 실제 파일 hash·페이지·순서를 정규화한 PDF_FULL_DOCUMENT_V1 해시 |
| submittedAt | 서버가 승인한 제출 시각 |

`GET /dev/submissions/{id}`와 `GET /dev/sessions/{id}`에서 실제 입력 메타데이터를 볼 수 있다.
`/dev/files/{fileId}/content`는 같은 로컬 개발 클라이언트만 접근 가능한 원본 다운로드 경로다.
**외부 AI 서버가 이 localhost URL을 가져갈 수 있다고 가정하지 않는다.**
정식 서버 간 연동에서는 백엔드가 직접 검증된 파일 바이트를 multipart로 전달하거나, 권한/만료가 정해진 저장소 URL을 발급해야 한다.
현재 `/dev`를 외부에 노출하거나 localhost guard를 제거하는 방식으로 연결하지 않는다.

## AI 담당자와 정할 계약

1. AI 서버 주소·인증 방법, PDF multipart 전달 형식, PDF/페이지/용량 한도와 타임아웃.
2. PDF에 인쇄된 문제와 학생 풀이를 구분하는 방법. 문제/정답이 PDF에 없는 경우 필요한 별도 자료.
3. 실제 문제·학습 목표·참고 정답·출처와 검증 상태. AI 초안을 검증된 정답으로 다루지 않는다.
4. OCR 전사를 먼저 보여 주고 확인 후 채점할지, 첫 버전에서 자동 진행할지. 현재 API 통합본의 자동/수정안은 합의가 필요한 제안이다.
5. 평가가 쓰는 고정 입력/전사 버전, 실제 모델/프롬프트/루브릭 버전, 항목별 점수 척도와 근거/피드백 형식.
6. 평가 불가·실패·재시도 상태, 요청 중복 처리, 비동기 결과 조회 또는 callback 계약.

실제 계약을 받은 다음 v5.1의 transcription/job/result 테이블·서버 작업자·입력/결과 검증을 함께 연결한다.
PDF 원본·범위·전사 버전·채점 기준을 결과에서 추적할 수 있어야 한다. 평가 결과와 보상 지급은 별도 상태로 남긴다.
실제 서버 작업이 만들어지기 전에는 QUEUED/PROCESSING, 실제 유효 결과가 채택되기 전에는 COMPLETED/점수를 반환하지 않는다.
현재 `evaluation: null`, `gradingStatus: NOT_CONFIGURED`, 결과 조회 503은 이 상태를 명확히 표현한다.
