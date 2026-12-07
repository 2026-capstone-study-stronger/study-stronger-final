# 프로토타입 DB·API 상세 참조 — 008

기준: 10/23 백엔드 + 10/2 API 통합본 + 10/26 첨부 W4 JSON Schema. 이번 소스와 격리 SQL 검증 결과에서 작성했다. 사용자 PC의 실제 DB를 조회한 문서는 아니다.

## 연결 주소

| 용도 | 주소/값 |
|---|---|
| 기본 API | http://127.0.0.1:8000/api/v1 |
| Swagger | http://127.0.0.1:8000/docs |
| DB 연결 확인 | http://127.0.0.1:8000/health/db |
| PostgreSQL 기본값 | localhost:5432 / study_rpg / public |
| 앱 계정 | study_rpg_app |

0.8.1 기본 local 모드는 X-Study-Local: 1과 localhost 접속을 요구한다. integration 모드는 허용 Host·접속 IP·Origin과 X-Study-Token을 추가 검사한다. 단일 개발 사용자 기록을 공유하며 실제 비밀번호는 기존 .env를 사용한다. Flutter/Lightsail 설정은 README_FLUTTER.md, DB 적용은 README_008.md를 참조한다. 외부 배포 주소는 아직 없다.

## v1 API 목록

| 메서드 | 경로 | 요청 모델/Query |
|---|---|---|
| GET | `/api/v1/connection` | — |
| GET | `/api/v1/subjects` | — |
| GET | `/api/v1/subjects/{subject_id}/units` | — |
| GET | `/api/v1/units/{unit_id}/concepts` | — |
| POST | `/api/v1/files` | multipart/form-data Body_upload_file_v1_api_v1_files_post |
| GET | `/api/v1/files` | limit, offset |
| GET | `/api/v1/files/{file_id}` | — |
| GET | `/api/v1/files/{file_id}/content` | — |
| POST | `/api/v1/sessions` | application/json SessionCreate |
| GET | `/api/v1/sessions` | limit, offset |
| GET | `/api/v1/sessions/{session_id}` | — |
| POST | `/api/v1/sessions/{session_id}/start` | — |
| POST | `/api/v1/sessions/{session_id}/pause` | — |
| POST | `/api/v1/sessions/{session_id}/resume` | — |
| POST | `/api/v1/sessions/{session_id}/finish` | — |
| POST | `/api/v1/submissions` | application/json SubmissionCreateV1 |
| GET | `/api/v1/submissions` | limit, offset |
| GET | `/api/v1/submissions/{submission_id}` | — |
| GET | `/api/v1/submissions/{submission_id}/transcription` | — |
| GET | `/api/v1/submissions/{submission_id}/result` | — |
| POST | `/api/v1/submissions/{submission_id}/evaluate` | — |
| GET | `/api/v1/submissions/{submission_id}/status` | — |
| GET | `/api/v1/calendar` | startDate (필수), endDate (필수) |
| GET | `/api/v1/statistics` | startDate (필수), endDate (필수) |
| GET | `/api/v1/history` | startDate (필수), endDate (필수), limit, offset |
| GET | `/api/v1/sessions/{session_id}/detail` | — |

/evaluate는 실행 제외 범위이므로 503 AI_NOT_CONFIGURED를 반환한다. /evaluation은 /result의 숨김 별칭이다. 실제 저장된 결과만 조회되며 샘플 점수를 자동 생성하지 않는다.

## 테이블 개요

41개 테이블(기존 26 + 신규 15), 조회 뷰 2개. 005 노트 3개는 적용 이력이 있는 DB에만 남아 있을 수 있다.

| 테이블 | 역할 | 구분 | 컬럼 수 |
|---|---|---|---|
| `users` | 사용자 | 기존/확장 | 11 |
| `auth_identities` | 외부 인증 계정 연결 | 기존/확장 | 7 |
| `user_consents` | 동의 이력 | 기존/확장 | 12 |
| `subjects` | 과목 | 기존/확장 | 5 |
| `learning_units` | 단원 | 기존/확장 | 8 |
| `concepts` | 개념 | 기존/확장 | 7 |
| `file_assets` | 파일 원본 메타데이터 | 기존/확장 | 14 |
| `learning_sessions` | 학습 세션·타이머 | 기존/확장 | 17 |
| `artifact_submissions` | 산출물 제출 | 기존/확장 | 12 |
| `submission_files` | 제출과 파일 연결 | 기존/확장 | 7 |
| `rubric_versions` | 평가 기준 버전(기존) | 기존/확장 | 7 |
| `processing_jobs` | 처리 작업 상태 | 기존/확장 | 19 |
| `transcriptions` | 전사 원본·안정된 ID | 기존/확장 | 9 |
| `evaluation_results` | 평가 요약·상세 피드백·원본 JSON | 기존/확장 | 29 |
| `policy_versions` | 정책 저장 구조(계산 제외) | 기존/확장 | 6 |
| `exp_ledger` | 기존 EXP 원장(지급 제외) | 기존/확장 | 10 |
| `user_growth` | 기존 성장 저장 구조(계산 제외) | 기존/확장 | 5 |
| `recall_attempts` | 회상 세트·수행·결과 | 기존/확장 | 17 |
| `recall_answers` | 회상 문항·답변·받은 판정 | 기존/확장 | 15 |
| `review_tasks` | 복습 일정·원본 JSON | 기존/확장 | 16 |
| `questions` | 문제 원본·출처 | 기존/확장 | 7 |
| `question_versions` | 문제 버전·정답·해설 | 기존/확장 | 13 |
| `question_version_concepts` | 문제 버전과 개념 연결 | 기존/확장 | 2 |
| `assessment_runs` | 문제 풀이 회차 | 기존/확장 | 10 |
| `assessment_items` | 출제 문항·정오답 | 기존/확장 | 9 |
| `assessment_answer_revisions` | 최종 답안 | 기존/확장 | 10 |
| `session_activity_segments` | 활동 시간 구간 | 008 신규 | 6 |
| `submission_pages` | 제출 페이지 매니페스트 | 008 신규 | 6 |
| `transcription_versions` | 전사 버전·W4 전체 JSON | 008 신규 | 12 |
| `transcription_pages` | 버전과 제출 페이지 연결 | 008 신규 | 4 |
| `transcription_blocks` | 인쇄/학생 영역 블록 | 008 신규 | 10 |
| `transcription_confirmations` | 전사 확인 이력 | 008 신규 | 3 |
| `evaluation_job_outcomes` | 완료·거절·실패 결과 봉투 | 008 신규 | 10 |
| `evaluation_criteria` | 항목별 평가 결과 | 008 신규 | 10 |
| `evaluation_errors` | 오류 분석 | 008 신규 | 9 |
| `evaluation_result_concepts` | 보완 개념·우선순위·숙련도 수신값 | 008 신규 | 7 |
| `evaluation_evidence` | 평가와 실제 전사 블록 연결 | 008 신규 | 4 |
| `evaluation_recommendations` | 추천 문제 연결 | 008 신규 | 4 |
| `recall_missing_concepts` | 회상 누락 개념 | 008 신규 | 3 |
| `review_task_runs` | 복습과 풀이 회차 연결 | 008 신규 | 3 |
| `assessment_answer_batches` | 답안 묶음·중복 방지 | 008 신규 | 7 |
| `v_learning_history` | 활동 이력 조회 뷰 | 뷰 | 6 |
| `v_evaluation_statistics` | 평가 통계 원천 조회 뷰 | 뷰 | 16 |

## 전체 Attribute와 제약

PK=기본키, FK=외래키, UNIQUE=중복 금지. api_payload는 받은 JSON의 보존본이며 조회/통계에 필요한 값은 별도 컬럼·관계로 함께 저장한다. 기본 7개 테이블은 원본 schema_after.json에 varchar/char 길이가 없어 이 문서에서 길이를 추정하지 않았다. 새 테이블·새 컬럼은 실제 적용된 SQL의 길이를 표시한다.

기존 learning_sessions가 005에서 만들어졌다면 notebook_id UUID FK와 노트 관련 제약이 추가로 있다. 006에서 생성한 기본 경로에는 해당 컬럼이 없다.

### users — 사용자

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `nickname` | varchar (원본 길이 미확인) | 아니오 | — |
| `status` | varchar (원본 길이 미확인) | 아니오 | 'PENDING'::character varying |
| `timezone` | varchar (원본 길이 미확인) | 아니오 | 'Asia/Seoul'::character varying |
| `character_config` | jsonb | 아니오 | '{}'::jsonb |
| `updated_at` | timestamp with time zone | 아니오 | now() |
| `deletion_requested_at` | timestamp with time zone | 예 | — |
| `role` | varchar (원본 길이 미확인) | 아니오 | 'LEARNER'::character varying |
| `age_group` | varchar (원본 길이 미확인) | 아니오 | 'UNKNOWN'::character varying |
| `age_checked_at` | timestamp with time zone | 예 | — |

키·무결성 제약:

- `CHECK (((age_group)::text = ANY (ARRAY[('UNDER_14'::character varying)::text, ('AGE_14_PLUS'::character varying)::text, ('UNKNOWN'::character varying)::text])))`
- `CHECK ((jsonb_typeof(character_config) = 'object'::text))`
- `CHECK ((length(btrim((nickname)::text)) > 0))`
- `CHECK (((role)::text = ANY (ARRAY[('LEARNER'::character varying)::text, ('OPERATOR'::character varying)::text])))`
- `CHECK (((status)::text = ANY (ARRAY[('PENDING'::character varying)::text, ('ACTIVE'::character varying)::text, ('DISABLED'::character varying)::text, ('DELETION_REQUESTED'::character varying)::text])))`
- `CHECK ((length(btrim((timezone)::text)) > 0))`
- `PRIMARY KEY (id)`

### auth_identities — 외부 인증 계정 연결

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `user_id` | uuid | 아니오 | — |
| `provider` | varchar (원본 길이 미확인) | 아니오 | — |
| `provider_subject` | varchar (원본 길이 미확인) | 아니오 | — |
| `verified_at` | timestamp with time zone | 예 | — |
| `last_login_at` | timestamp with time zone | 예 | — |

키·무결성 제약:

- `PRIMARY KEY (id)`
- `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT`
- `CHECK ((length(btrim((provider)::text)) > 0))`
- `CHECK ((length(btrim((provider_subject)::text)) > 0))`
- `UNIQUE (provider, provider_subject)`

### user_consents — 동의 이력

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `user_id` | uuid | 아니오 | — |
| `purpose_code` | varchar (원본 길이 미확인) | 아니오 | — |
| `notice_version` | varchar (원본 길이 미확인) | 아니오 | — |
| `actor_type` | varchar (원본 길이 미확인) | 아니오 | — |
| `status` | varchar (원본 길이 미확인) | 아니오 | — |
| `verification_method` | varchar (원본 길이 미확인) | 예 | — |
| `verification_reference` | varchar (원본 길이 미확인) | 예 | — |
| `consented_at` | timestamp with time zone | 예 | — |
| `verified_at` | timestamp with time zone | 예 | — |
| `withdrawn_at` | timestamp with time zone | 예 | — |

키·무결성 제약:

- `CHECK (((actor_type)::text = ANY (ARRAY[('SELF'::character varying)::text, ('GUARDIAN'::character varying)::text])))`
- `CHECK ((length(btrim((notice_version)::text)) > 0))`
- `CHECK ((length(btrim((purpose_code)::text)) > 0))`
- `CHECK (((status)::text = ANY (ARRAY[('PENDING'::character varying)::text, ('VERIFIED'::character varying)::text, ('WITHDRAWN'::character varying)::text, ('REJECTED'::character varying)::text])))`
- `PRIMARY KEY (id)`
- `FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT`

### subjects — 과목

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `code` | varchar (원본 길이 미확인) | 아니오 | — |
| `name` | varchar (원본 길이 미확인) | 아니오 | — |
| `is_active` | boolean | 아니오 | true |

키·무결성 제약:

- `CHECK ((length(btrim((code)::text)) > 0))`
- `CHECK ((length(btrim((name)::text)) > 0))`
- `PRIMARY KEY (id)`
- `UNIQUE (code)`

### learning_units — 단원

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `code` | varchar (원본 길이 미확인) | 아니오 | — |
| `name` | varchar (원본 길이 미확인) | 아니오 | — |
| `parent_unit_id` | uuid | 예 | — |
| `sort_order` | integer | 아니오 | 0 |
| `is_active` | boolean | 아니오 | true |
| `subject_id` | uuid | 아니오 | — |

키·무결성 제약:

- `CHECK ((length(btrim((code)::text)) > 0))`
- `CHECK ((length(btrim((name)::text)) > 0))`
- `CHECK (((parent_unit_id IS NULL) OR (parent_unit_id <> id)))`
- `FOREIGN KEY (parent_unit_id) REFERENCES learning_units(id) ON DELETE RESTRICT`
- `PRIMARY KEY (id)`
- `FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE RESTRICT`
- `UNIQUE (subject_id, code)`
- `UNIQUE (subject_id, id)`

### concepts — 개념

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `unit_id` | uuid | 아니오 | — |
| `code` | varchar (원본 길이 미확인) | 아니오 | — |
| `name` | varchar (원본 길이 미확인) | 아니오 | — |
| `description` | text | 예 | — |
| `is_active` | boolean | 아니오 | true |

키·무결성 제약:

- `CHECK ((length(btrim((code)::text)) > 0))`
- `CHECK ((length(btrim((name)::text)) > 0))`
- `PRIMARY KEY (id)`
- `FOREIGN KEY (unit_id) REFERENCES learning_units(id) ON DELETE RESTRICT`
- `UNIQUE (code)`

### file_assets — 파일 원본 메타데이터

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 예 | — |
| `visibility` | varchar (원본 길이 미확인) | 아니오 | — |
| `asset_kind` | varchar (원본 길이 미확인) | 아니오 | — |
| `storage_key` | text | 아니오 | — |
| `mime_type` | varchar (원본 길이 미확인) | 아니오 | — |
| `byte_size` | bigint | 아니오 | — |
| `sha256` | char (원본 길이 미확인) | 아니오 | — |
| `page_count` | integer | 예 | — |
| `status` | varchar (원본 길이 미확인) | 아니오 | 'UPLOADING'::character varying |
| `client_upload_id` | uuid | 예 | — |
| `upload_expires_at` | timestamp with time zone | 예 | — |
| `verified_at` | timestamp with time zone | 예 | — |

키·무결성 제약:

- `CHECK (((asset_kind)::text = ANY (ARRAY[('SOURCE_PDF'::character varying)::text, ('SOURCE_IMAGE'::character varying)::text, ('NOTE_STROKES'::character varying)::text, ('RENDER_IMAGE'::character varying)::text, ('QUESTION_ASSET'::character varying)::text])))`
- `CHECK ((length(btrim((mime_type)::text)) > 0))`
- `CHECK (((page_count IS NULL) OR (page_count > 0)))`
- `CHECK ((((status)::text <> 'READY'::text) OR (verified_at IS NOT NULL)))`
- `CHECK ((sha256 ~ '^[0-9A-Fa-f]{64}$'::text))`
- `CHECK ((byte_size > 0))`
- `CHECK (((status)::text = ANY (ARRAY[('UPLOADING'::character varying)::text, ('READY'::character varying)::text, ('FAILED'::character varying)::text, ('DELETING'::character varying)::text, ('DELETED'::character varying)::text])))`
- `CHECK ((length(btrim(storage_key)) > 0))`
- `CHECK (((((visibility)::text = 'PRIVATE'::text) AND (owner_id IS NOT NULL)) OR (((visibility)::text = 'SHARED'::text) AND (owner_id IS NULL))))`
- `FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE RESTRICT`
- `PRIMARY KEY (id)`
- `UNIQUE (owner_id, id)`
- `UNIQUE (storage_key)`

### learning_sessions — 학습 세션·타이머

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `unit_id` | uuid | 예 | — |
| `timer_status` | varchar(24) | 아니오 | 'CREATED'::character varying |
| `started_at` | timestamp with time zone | 예 | — |
| `ended_at` | timestamp with time zone | 예 | — |
| `active_seconds` | integer | 아니오 | 0 |
| `client_start_id` | uuid | 예 | — |
| `updated_at` | timestamp with time zone | 아니오 | now() |
| `timezone_snapshot` | varchar(64) | 아니오 | — |
| `session_kind` | varchar(24) | 아니오 | — |
| `subject_id` | uuid | 아니오 | — |
| `workflow_status` | varchar(24) | 아니오 | 'IN_PROGRESS'::character varying |
| `active_segment_started_at` | timestamp with time zone | 예 | — |
| `title` | varchar(150) | 예 | — |
| `memo` | text | 예 | — |

키·무결성 제약:

- `CHECK (((((timer_status)::text = 'CREATED'::text) AND (started_at IS NULL) AND (ended_at IS NULL) AND (active_segment_started_at IS NULL) AND (active_seconds = 0)) OR (((timer_status)::text = 'IN_PROGRESS'::text) AND (started_at IS NOT NULL) AND (ended_at IS NULL) AND (active_segment_started_at IS NOT NULL)) OR (((timer_status)::text = 'PAUSED'::text) AND (started_at IS NOT NULL) AND (ended_at IS NULL) AND (active_segment_started_at IS NULL)) OR (((timer_status)::text = 'FINISHED'::text) AND (started_at IS NOT NULL) AND (ended_at IS NOT NULL) AND (active_segment_started_at IS NULL))))`
- `FOREIGN KEY (subject_id, unit_id) REFERENCES learning_units(subject_id, id) ON DELETE RESTRICT`
- `CHECK ((active_seconds >= 0))`
- `FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE RESTRICT`
- `PRIMARY KEY (id)`
- `CHECK (((session_kind)::text = 'FILE_STUDY'::text))`
- `FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE RESTRICT`
- `CHECK (((timer_status)::text = ANY ((ARRAY['CREATED'::character varying, 'IN_PROGRESS'::character varying, 'PAUSED'::character varying, 'FINISHED'::character varying])::text[])))`
- `FOREIGN KEY (unit_id) REFERENCES learning_units(id) ON DELETE RESTRICT`
- `CHECK (((workflow_status)::text = ANY ((ARRAY['IN_PROGRESS'::character varying, 'COMPLETED'::character varying])::text[])))`
- `UNIQUE (owner_id, client_start_id)`
- `UNIQUE (owner_id, id)`

### artifact_submissions — 산출물 제출

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `session_id` | uuid | 아니오 | — |
| `submission_kind` | varchar(24) | 아니오 | — |
| `artifact_type` | varchar(24) | 아니오 | — |
| `client_request_id` | uuid | 아니오 | — |
| `content_sha256` | char(64) | 아니오 | — |
| `previous_submission_id` | uuid | 예 | — |
| `submitted_at` | timestamp with time zone | 아니오 | — |
| `input_method` | varchar(24) | 아니오 | — |
| `evaluation_context` | jsonb | 아니오 | '{}'::jsonb |

키·무결성 제약:

- `CHECK (((artifact_type)::text = ANY ((ARRAY['CONCEPT_NOTE'::character varying, 'PROBLEM_SOLVING'::character varying, 'MIXED'::character varying])::text[])))`
- `CHECK ((content_sha256 ~ '^[0-9a-f]{64}$'::text))`
- `CHECK ((jsonb_typeof(evaluation_context) = 'object'::text))`
- `FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE RESTRICT`
- `PRIMARY KEY (id)`
- `CHECK (((submission_kind)::text = 'LEARNING'::text))`
- `CHECK ((previous_submission_id IS DISTINCT FROM id))`
- `CHECK (((input_method)::text = ANY ((ARRAY['PDF'::character varying, 'CAMERA'::character varying, 'GALLERY'::character varying])::text[])))`
- `FOREIGN KEY (owner_id, session_id) REFERENCES learning_sessions(owner_id, id) ON DELETE RESTRICT`
- `FOREIGN KEY (owner_id, session_id, previous_submission_id) REFERENCES artifact_submissions(owner_id, session_id, id) ON DELETE RESTRICT`
- `UNIQUE (owner_id, id)`
- `UNIQUE (owner_id, client_request_id)`
- `UNIQUE (owner_id, session_id, id)`

### submission_files — 제출과 파일 연결

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `submission_id` | uuid | 아니오 | — |
| `file_asset_id` | uuid | 아니오 | — |
| `file_order` | integer | 아니오 | — |
| `selected_pages` | jsonb | 아니오 | — |

키·무결성 제약:

- `FOREIGN KEY (owner_id, file_asset_id) REFERENCES file_assets(owner_id, id) ON DELETE RESTRICT`
- `FOREIGN KEY (owner_id, submission_id) REFERENCES artifact_submissions(owner_id, id) ON DELETE RESTRICT`
- `CHECK ((file_order >= 1))`
- `FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE RESTRICT`
- `PRIMARY KEY (id)`
- `CHECK (((jsonb_typeof(selected_pages) = 'array'::text) AND (jsonb_array_length(selected_pages) > 0)))`
- `UNIQUE (submission_id, file_asset_id)`
- `UNIQUE (submission_id, file_order)`

### rubric_versions — 평가 기준 버전(기존)

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `code` | varchar(64) | 아니오 | — |
| `version_no` | integer | 아니오 | — |
| `status` | varchar(24) | 아니오 | 'DRAFT'::character varying |
| `score_scale` | varchar(32) | 아니오 | 'RUBRIC_3_LEVEL_V1'::character varying |
| `criteria` | jsonb | 아니오 | — |

키·무결성 제약:

- `UNIQUE (code, version_no)`
- `CHECK ((jsonb_typeof(criteria) = 'array'::text))`
- `PRIMARY KEY (id)`
- `CHECK (((score_scale)::text = 'RUBRIC_3_LEVEL_V1'::text))`
- `CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'ACTIVE'::character varying, 'RETIRED'::character varying])::text[])))`
- `CHECK ((version_no > 0))`

### processing_jobs — 처리 작업 상태

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `submission_id` | uuid | 아니오 | — |
| `job_kind` | varchar(24) | 아니오 | — |
| `client_request_id` | uuid | 아니오 | — |
| `input_sha256` | char(64) | 아니오 | — |
| `rubric_version_id` | uuid | 예 | — |
| `transcription_id` | uuid | 예 | — |
| `status` | varchar(32) | 아니오 | 'WAITING_INTEGRATION'::character varying |
| `attempt_count` | integer | 아니오 | 0 |
| `lease_token` | uuid | 예 | — |
| `lease_expires_at` | timestamp with time zone | 예 | — |
| `started_at` | timestamp with time zone | 예 | — |
| `finished_at` | timestamp with time zone | 예 | — |
| `error_code` | varchar(64) | 예 | — |
| `updated_at` | timestamp with time zone | 아니오 | now() |
| `stage` | varchar(32) | 예 | — |
| `error_message` | text | 예 | — |

키·무결성 제약:

- `FOREIGN KEY (owner_id, submission_id, transcription_id) REFERENCES transcriptions(owner_id, submission_id, id)`
- `CHECK ((attempt_count >= 0))`
- `CHECK ((((status)::text = 'RUNNING'::text) = ((lease_token IS NOT NULL) AND (lease_expires_at IS NOT NULL))))`
- `CHECK ((((status)::text = ANY ((ARRAY['SUCCEEDED'::character varying, 'FAILED'::character varying, 'CANCELLED'::character varying])::text[])) = (finished_at IS NOT NULL)))`
- `CHECK ((((job_kind)::text = 'EVALUATION'::text) OR (rubric_version_id IS NULL)))`
- `CHECK ((input_sha256 ~ '^[0-9a-f]{64}$'::text))`
- `CHECK (((job_kind)::text = ANY ((ARRAY['TRANSCRIPTION'::character varying, 'EVALUATION'::character varying])::text[])))`
- `UNIQUE (owner_id, client_request_id)`
- `FOREIGN KEY (owner_id) REFERENCES users(id)`
- `UNIQUE (owner_id, id)`
- `FOREIGN KEY (owner_id, submission_id) REFERENCES artifact_submissions(owner_id, id)`
- `UNIQUE (owner_id, submission_id, id)`
- `PRIMARY KEY (id)`
- `FOREIGN KEY (rubric_version_id) REFERENCES rubric_versions(id)`
- `CHECK (((status)::text = ANY ((ARRAY['WAITING_INTEGRATION'::character varying, 'QUEUED'::character varying, 'RUNNING'::character varying, 'SUCCEEDED'::character varying, 'FAILED'::character varying, 'CANCELLED'::character varying])::text[])))`

### transcriptions — 전사 원본·안정된 ID

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `submission_id` | uuid | 아니오 | — |
| `job_id` | uuid | 아니오 | — |
| `version_no` | integer | 아니오 | — |
| `schema_version` | varchar(64) | 아니오 | — |
| `raw_output` | jsonb | 아니오 | — |
| `payload_sha256` | char(64) | 아니오 | — |

키·무결성 제약:

- `UNIQUE (job_id)`
- `FOREIGN KEY (owner_id) REFERENCES users(id)`
- `UNIQUE (owner_id, submission_id, id)`
- `FOREIGN KEY (owner_id, submission_id, job_id) REFERENCES processing_jobs(owner_id, submission_id, id)`
- `CHECK ((payload_sha256 ~ '^[0-9a-f]{64}$'::text))`
- `PRIMARY KEY (id)`
- `CHECK ((jsonb_typeof(raw_output) = 'object'::text))`
- `UNIQUE (submission_id, version_no)`
- `CHECK ((version_no > 0))`

### evaluation_results — 평가 요약·상세 피드백·원본 JSON

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `submission_id` | uuid | 아니오 | — |
| `job_id` | uuid | 아니오 | — |
| `rubric_version_id` | uuid | 예 | — |
| `transcription_id` | uuid | 예 | — |
| `status` | varchar(24) | 아니오 | — |
| `score_scale` | varchar(32) | 아니오 | — |
| `score_breakdown` | jsonb | 아니오 | — |
| `feedback` | jsonb | 아니오 | — |
| `raw_output` | jsonb | 아니오 | — |
| `payload_sha256` | char(64) | 아니오 | — |
| `normalized_score` | numeric(6,5) | 예 | — |
| `completed_at` | timestamp with time zone | 아니오 | now() |
| `contract_version` | varchar(32) | 아니오 | 'LEGACY_007'::character varying |
| `api_payload` | jsonb | 예 | — |
| `transcription_version_id` | uuid | 예 | — |
| `score_value` | numeric(6,4) | 예 | — |
| `grade` | char(1) | 예 | — |
| `grade_capped` | boolean | 예 | — |
| `feedback_text` | text | 예 | — |
| `next_direction` | text | 예 | — |
| `evaluator_version` | varchar(128) | 예 | — |
| `rubric_version` | varchar(128) | 예 | — |
| `method` | varchar(16) | 예 | — |
| `is_provisional` | boolean | 예 | — |
| `model_identifier` | text | 예 | — |
| `uncertainty` | jsonb | 예 | — |

키·무결성 제약:

- `CHECK (((((contract_version)::text = 'LEGACY_007'::text) AND (api_payload IS NULL) AND (rubric_version_id IS NOT NULL) AND ((status)::text = ANY ((ARRAY['ASSESSED'::character varying, 'NEEDS_REVIEW'::character varying, 'UNASSESSABLE'::character varying])::text[])) AND ((score_scale)::text = 'RUBRIC_3_LEVEL_V1'::text) AND (normalized_score IS NULL) AND valid_rubric_breakdown(score_breakdown) AND (((status)::text <> 'ASSESSED'::text) OR (jsonb_array_length(score_breakdown) > 0)) AND (((status)::text <> 'UNASSESSABLE'::text) OR (jsonb_array_length(score_breakdown) = 0))) OR (((contract_version)::text = 'W4_20261026'::text) AND (api_payload IS NOT NULL) AND (jsonb_typeof(api_payload) = 'object'::text) AND (transcription_version_id IS NOT NULL) AND (transcription_id IS NOT NULL) AND ((status)::text = ANY ((ARRAY['VALID'::character varying, 'NEEDS_REVIEW'::character varying, 'INVALID'::character varying])::text[])) AND ((score_scale)::text = 'SCORE_1_5'::text) AND (score_value IS NOT NULL) AND ((score_value >= (1)::numeric) AND (score_value <= (5)::numeric)) AND (grade IS NOT NULL) AND (grade = ANY (ARRAY['A'::bpchar, 'B'::bpchar, 'C'::bpchar])) AND (normalized_score IS NOT NULL) AND ((normalized_score >= (0)::numeric) AND (normalized_score <= (1)::numeric)) AND (feedback_text IS NOT NULL) AND (next_direction IS NOT NULL) AND (method IS NOT NULL) AND ((method)::text = ANY ((ARRAY['llm'::character varying, 'rule'::character varying])::text[])) AND (evaluator_version IS NOT NULL) AND (rubric_version IS NOT NULL))))`
- `CHECK (((jsonb_typeof(raw_output) = 'object'::text) AND (jsonb_typeof(feedback) = 'object'::text) AND (payload_sha256 ~ '^[0-9a-f]{64}$'::text) AND (jsonb_typeof(score_breakdown) = 'array'::text)))`
- `UNIQUE (job_id)`
- `FOREIGN KEY (owner_id) REFERENCES users(id)`
- `UNIQUE (owner_id, id)`
- `FOREIGN KEY (owner_id, submission_id, job_id) REFERENCES processing_jobs(owner_id, submission_id, id)`
- `FOREIGN KEY (owner_id, submission_id, transcription_id) REFERENCES transcriptions(owner_id, submission_id, id)`
- `PRIMARY KEY (id)`
- `FOREIGN KEY (rubric_version_id) REFERENCES rubric_versions(id)`
- `FOREIGN KEY (owner_id, submission_id, transcription_version_id) REFERENCES transcription_versions(owner_id, submission_id, id)`
- `UNIQUE (owner_id, id, transcription_version_id)`

### policy_versions — 정책 저장 구조(계산 제외)

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `policy_type` | varchar(16) | 아니오 | — |
| `version_no` | integer | 아니오 | — |
| `status` | varchar(16) | 아니오 | 'DRAFT'::character varying |
| `parameters` | jsonb | 아니오 | — |

키·무결성 제약:

- `CHECK ((jsonb_typeof(parameters) = 'object'::text))`
- `PRIMARY KEY (id)`
- `CHECK (((policy_type)::text = ANY ((ARRAY['EXP'::character varying, 'LEVEL'::character varying, 'REVIEW'::character varying])::text[])))`
- `UNIQUE (policy_type, version_no)`
- `CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'ACTIVE'::character varying, 'RETIRED'::character varying])::text[])))`
- `CHECK ((version_no > 0))`

### exp_ledger — 기존 EXP 원장(지급 제외)

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `event_key` | varchar(200) | 아니오 | — |
| `evaluation_result_id` | uuid | 예 | — |
| `policy_version_id` | uuid | 아니오 | — |
| `calculated_exp` | integer | 아니오 | — |
| `granted_exp` | integer | 아니오 | — |
| `calculation_inputs` | jsonb | 아니오 | — |
| `reward_date` | date | 아니오 | — |

키·무결성 제약:

- `CHECK ((calculated_exp >= 0))`
- `CHECK ((jsonb_typeof(calculation_inputs) = 'object'::text))`
- `CHECK ((granted_exp <= calculated_exp))`
- `CHECK ((granted_exp >= 0))`
- `FOREIGN KEY (owner_id, evaluation_result_id) REFERENCES evaluation_results(owner_id, id)`
- `UNIQUE (owner_id, event_key)`
- `FOREIGN KEY (owner_id) REFERENCES users(id)`
- `PRIMARY KEY (id)`
- `FOREIGN KEY (policy_version_id) REFERENCES policy_versions(id)`

### user_growth — 기존 성장 저장 구조(계산 제외)

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 아니오 | — |
| `total_exp` | bigint | 아니오 | 0 |
| `level_no` | integer | 예 | — |
| `level_policy_id` | uuid | 예 | — |
| `updated_at` | timestamp with time zone | 아니오 | now() |

키·무결성 제약:

- `CHECK (((level_no IS NULL) = (level_policy_id IS NULL)))`
- `CHECK ((level_no > 0))`
- `FOREIGN KEY (level_policy_id) REFERENCES policy_versions(id)`
- `FOREIGN KEY (owner_id) REFERENCES users(id)`
- `PRIMARY KEY (owner_id)`
- `CHECK ((total_exp >= 0))`

### recall_attempts — 회상 세트·수행·결과

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `submission_id` | uuid | 아니오 | — |
| `transcription_id` | uuid | 예 | — |
| `client_request_id` | uuid | 아니오 | — |
| `status` | varchar(32) | 아니오 | 'READY'::character varying |
| `submitted_at` | timestamp with time zone | 예 | — |
| `accuracy` | numeric(6,5) | 예 | — |
| `session_id` | uuid | 예 | — |
| `set_no` | integer | 예 | — |
| `activity_date` | date | 예 | — |
| `contract_version` | varchar(32) | 아니오 | 'LEGACY_007'::character varying |
| `api_payload` | jsonb | 예 | — |
| `result_payload` | jsonb | 예 | — |
| `answered_count` | integer | 예 | — |
| `correct_count` | integer | 예 | — |

키·무결성 제약:

- `CHECK ((correct_count <= answered_count))`
- `FOREIGN KEY (owner_id, session_id, submission_id) REFERENCES artifact_submissions(owner_id, session_id, id)`
- `CHECK (((accuracy >= (0)::numeric) AND (accuracy <= (1)::numeric)))`
- `CHECK ((answered_count >= 0))`
- `CHECK ((((status)::text = 'READY'::text) = (submitted_at IS NULL)))`
- `CHECK ((((status)::text = 'EVALUATED'::text) OR (accuracy IS NULL)))`
- `CHECK ((correct_count >= 0))`
- `UNIQUE (owner_id, client_request_id)`
- `FOREIGN KEY (owner_id) REFERENCES users(id)`
- `UNIQUE (owner_id, id)`
- `FOREIGN KEY (owner_id, submission_id) REFERENCES artifact_submissions(owner_id, id)`
- `FOREIGN KEY (owner_id, submission_id, transcription_id) REFERENCES transcriptions(owner_id, submission_id, id)`
- `PRIMARY KEY (id)`
- `CHECK (((set_no >= 1) AND (set_no <= 2)))`
- `CHECK (((status)::text = ANY ((ARRAY['READY'::character varying, 'SUBMITTED'::character varying, 'EVALUATED'::character varying])::text[])))`

### recall_answers — 회상 문항·답변·받은 판정

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `recall_id` | uuid | 아니오 | — |
| `question_no` | integer | 아니오 | — |
| `question_text` | text | 아니오 | — |
| `concept_id` | uuid | 예 | — |
| `answer_text` | text | 예 | — |
| `is_correct` | boolean | 예 | — |
| `feedback` | text | 예 | — |
| `expected_points` | jsonb | 예 | — |
| `input_seconds` | integer | 예 | — |
| `verdict` | varchar(16) | 예 | — |
| `covered_points` | jsonb | 예 | — |
| `missing_points` | jsonb | 예 | — |

키·무결성 제약:

- `FOREIGN KEY (concept_id) REFERENCES concepts(id)`
- `CHECK ((input_seconds >= 0))`
- `FOREIGN KEY (owner_id, recall_id) REFERENCES recall_attempts(owner_id, id)`
- `PRIMARY KEY (id)`
- `CHECK ((question_no > 0))`
- `UNIQUE (recall_id, question_no)`
- `CHECK (((verdict)::text = ANY ((ARRAY['CORRECT'::character varying, 'PARTIAL'::character varying, 'INCORRECT'::character varying, 'BLANK'::character varying])::text[])))`

### review_tasks — 복습 일정·원본 JSON

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `concept_id` | uuid | 아니오 | — |
| `source_result_id` | uuid | 예 | — |
| `previous_task_id` | uuid | 예 | — |
| `policy_version` | varchar(64) | 아니오 | — |
| `stage_index` | integer | 아니오 | — |
| `due_at` | timestamp with time zone | 아니오 | — |
| `status` | varchar(24) | 아니오 | 'SCHEDULED'::character varying |
| `completed_at` | timestamp with time zone | 예 | — |
| `origin` | varchar(24) | 예 | — |
| `cycle_no` | integer | 예 | — |
| `source_recall_id` | uuid | 예 | — |
| `next_due_date` | date | 예 | — |
| `api_payload` | jsonb | 예 | — |

키·무결성 제약:

- `FOREIGN KEY (owner_id, source_recall_id) REFERENCES recall_attempts(owner_id, id)`
- `CHECK ((((status)::text = 'COMPLETED'::text) = (completed_at IS NOT NULL)))`
- `FOREIGN KEY (concept_id) REFERENCES concepts(id)`
- `CHECK ((cycle_no >= 1))`
- `CHECK (((origin)::text = ANY ((ARRAY['EVAL_WEAK'::character varying, 'RECALL_MISSING'::character varying, 'STUDIED_TODAY'::character varying])::text[])))`
- `FOREIGN KEY (owner_id) REFERENCES users(id)`
- `UNIQUE (owner_id, id)`
- `FOREIGN KEY (owner_id, previous_task_id) REFERENCES review_tasks(owner_id, id)`
- `FOREIGN KEY (owner_id, source_result_id) REFERENCES evaluation_results(owner_id, id)`
- `PRIMARY KEY (id)`
- `CHECK ((stage_index >= 0))`
- `CHECK (((status)::text = ANY ((ARRAY['SCHEDULED'::character varying, 'COMPLETED'::character varying, 'CANCELLED'::character varying])::text[])))`

### questions — 문제 원본·출처

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `source_key` | varchar(160) | 아니오 | — |
| `source_type` | varchar(24) | 아니오 | — |
| `source_metadata` | jsonb | 아니오 | '{}'::jsonb |
| `status` | varchar(24) | 아니오 | 'DRAFT'::character varying |
| `exam_source` | varchar(24) | 예 | — |

키·무결성 제약:

- `CHECK (((exam_source)::text = ANY ((ARRAY['KICE'::character varying, 'EDU_OFFICE'::character varying, 'OTHER_PAST'::character varying, 'AI_GENERATED'::character varying])::text[])))`
- `PRIMARY KEY (id)`
- `UNIQUE (source_key)`
- `CHECK ((jsonb_typeof(source_metadata) = 'object'::text))`
- `CHECK (((source_type)::text = ANY ((ARRAY['OFFICIAL'::character varying, 'AI_PREGENERATED'::character varying, 'AUTHORED'::character varying, 'TEST_FIXTURE'::character varying])::text[])))`
- `CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'ACTIVE'::character varying, 'RETIRED'::character varying])::text[])))`

### question_versions — 문제 버전·정답·해설

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `question_id` | uuid | 아니오 | — |
| `version_no` | integer | 아니오 | — |
| `subject_id` | uuid | 아니오 | — |
| `unit_id` | uuid | 예 | — |
| `format` | varchar(24) | 아니오 | — |
| `prompt_text` | text | 아니오 | — |
| `choices` | jsonb | 아니오 | '[]'::jsonb |
| `answer_spec` | jsonb | 아니오 | — |
| `explanation` | text | 예 | — |
| `payload_sha256` | char(64) | 아니오 | — |
| `source_correct_rate` | numeric(6,5) | 예 | — |

키·무결성 제약:

- `CHECK ((jsonb_typeof(answer_spec) = 'object'::text))`
- `CHECK ((jsonb_typeof(choices) = 'array'::text))`
- `CHECK (((format)::text = ANY ((ARRAY['INTEGER'::character varying, 'CHOICE'::character varying])::text[])))`
- `CHECK ((payload_sha256 ~ '^[0-9a-f]{64}$'::text))`
- `PRIMARY KEY (id)`
- `CHECK ((length(TRIM(BOTH FROM prompt_text)) > 0))`
- `FOREIGN KEY (question_id) REFERENCES questions(id)`
- `UNIQUE (question_id, id)`
- `UNIQUE (question_id, version_no)`
- `CHECK (((source_correct_rate >= (0)::numeric) AND (source_correct_rate <= (1)::numeric)))`
- `FOREIGN KEY (subject_id) REFERENCES subjects(id)`
- `FOREIGN KEY (subject_id, unit_id) REFERENCES learning_units(subject_id, id)`
- `CHECK ((version_no > 0))`

### question_version_concepts — 문제 버전과 개념 연결

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `question_version_id` | uuid | 아니오 | — |
| `concept_id` | uuid | 아니오 | — |

키·무결성 제약:

- `FOREIGN KEY (concept_id) REFERENCES concepts(id)`
- `PRIMARY KEY (question_version_id, concept_id)`
- `FOREIGN KEY (question_version_id) REFERENCES question_versions(id)`

### assessment_runs — 문제 풀이 회차

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `client_request_id` | uuid | 아니오 | — |
| `status` | varchar(24) | 아니오 | 'IN_PROGRESS'::character varying |
| `started_at` | timestamp with time zone | 아니오 | now() |
| `submitted_at` | timestamp with time zone | 예 | — |
| `answer_sha256` | char(64) | 예 | — |
| `purpose` | varchar(16) | 아니오 | 'PRACTICE'::character varying |
| `total_seconds` | integer | 예 | — |

키·무결성 제약:

- `CHECK ((((status)::text = 'COMPLETED'::text) = ((submitted_at IS NOT NULL) AND (answer_sha256 IS NOT NULL))))`
- `UNIQUE (owner_id, client_request_id)`
- `FOREIGN KEY (owner_id) REFERENCES users(id)`
- `UNIQUE (owner_id, id)`
- `PRIMARY KEY (id)`
- `CHECK (((purpose)::text = ANY ((ARRAY['PRACTICE'::character varying, 'REVIEW'::character varying, 'TEST'::character varying])::text[])))`
- `CHECK (((status)::text = ANY ((ARRAY['IN_PROGRESS'::character varying, 'COMPLETED'::character varying])::text[])))`
- `CHECK ((total_seconds >= 0))`

### assessment_items — 출제 문항·정오답

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `run_id` | uuid | 아니오 | — |
| `question_id` | uuid | 아니오 | — |
| `question_version_id` | uuid | 아니오 | — |
| `position_no` | integer | 아니오 | — |
| `is_correct` | boolean | 예 | — |
| `graded_at` | timestamp with time zone | 예 | — |

키·무결성 제약:

- `CHECK (((is_correct IS NULL) = (graded_at IS NULL)))`
- `UNIQUE (owner_id, id)`
- `FOREIGN KEY (owner_id, run_id) REFERENCES assessment_runs(owner_id, id)`
- `PRIMARY KEY (id)`
- `CHECK ((position_no > 0))`
- `FOREIGN KEY (question_id, question_version_id) REFERENCES question_versions(question_id, id)`
- `UNIQUE (run_id, position_no)`
- `UNIQUE (run_id, question_id)`

### assessment_answer_revisions — 최종 답안

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `assessment_item_id` | uuid | 아니오 | — |
| `answer_text` | varchar(256) | 아니오 | — |
| `canonical_answer` | varchar(256) | 아니오 | — |
| `received_at` | timestamp with time zone | 아니오 | clock_timestamp() |
| `batch_id` | uuid | 예 | — |
| `choice_no` | integer | 예 | — |
| `answer_seconds` | integer | 예 | — |

키·무결성 제약:

- `CHECK ((answer_seconds >= 0))`
- `UNIQUE (assessment_item_id)`
- `CHECK (((choice_no >= 1) AND (choice_no <= 5)))`
- `FOREIGN KEY (owner_id, assessment_item_id) REFERENCES assessment_items(owner_id, id)`
- `PRIMARY KEY (id)`
- `FOREIGN KEY (owner_id, batch_id) REFERENCES assessment_answer_batches(owner_id, id)`

### session_activity_segments — 활동 시간 구간

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `owner_id` | uuid | 아니오 | — |
| `session_id` | uuid | 아니오 | — |
| `started_at` | timestamp with time zone | 아니오 | — |
| `ended_at` | timestamp with time zone | 예 | — |
| `created_at` | timestamp with time zone | 아니오 | now() |

키·무결성 제약:

- `CHECK (((ended_at IS NULL) OR (ended_at >= started_at)))`
- `FOREIGN KEY (owner_id, session_id) REFERENCES learning_sessions(owner_id, id)`
- `PRIMARY KEY (id)`
- `UNIQUE (session_id, started_at)`

### submission_pages — 제출 페이지 매니페스트

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 아니오 | — |
| `submission_id` | uuid | 아니오 | — |
| `page_no` | integer | 아니오 | — |
| `file_asset_id` | uuid | 아니오 | — |
| `page_in_file` | integer | 아니오 | — |
| `mime_type` | varchar(100) | 아니오 | — |

키·무결성 제약:

- `CHECK (((mime_type)::text = ANY ((ARRAY['application/pdf'::character varying, 'image/jpeg'::character varying, 'image/png'::character varying])::text[])))`
- `FOREIGN KEY (owner_id, file_asset_id) REFERENCES file_assets(owner_id, id)`
- `FOREIGN KEY (owner_id, submission_id) REFERENCES artifact_submissions(owner_id, id)`
- `UNIQUE (owner_id, submission_id, page_no)`
- `CHECK ((page_in_file > 0))`
- `CHECK (((page_no >= 1) AND (page_no <= 20)))`
- `PRIMARY KEY (submission_id, page_no)`
- `FOREIGN KEY (submission_id, file_asset_id) REFERENCES submission_files(submission_id, file_asset_id)`
- `UNIQUE (submission_id, file_asset_id, page_in_file)`

### transcription_versions — 전사 버전·W4 전체 JSON

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `created_at` | timestamp with time zone | 아니오 | now() |
| `owner_id` | uuid | 아니오 | — |
| `submission_id` | uuid | 아니오 | — |
| `transcription_id` | uuid | 아니오 | — |
| `version_no` | integer | 아니오 | — |
| `source_kind` | varchar(32) | 아니오 | — |
| `status` | varchar(24) | 아니오 | — |
| `quality_flags` | jsonb | 아니오 | '[]'::jsonb |
| `low_confidence_count` | integer | 아니오 | — |
| `api_payload` | jsonb | 아니오 | — |
| `payload_sha256` | char(64) | 아니오 | — |

키·무결성 제약:

- `CHECK ((jsonb_typeof(api_payload) = 'object'::text))`
- `CHECK ((low_confidence_count >= 0))`
- `UNIQUE (owner_id, id)`
- `UNIQUE (owner_id, submission_id, id)`
- `FOREIGN KEY (owner_id, submission_id, transcription_id) REFERENCES transcriptions(owner_id, submission_id, id)`
- `CHECK ((payload_sha256 ~ '^[0-9a-f]{64}$'::text))`
- `PRIMARY KEY (id)`
- `CHECK ((jsonb_typeof(quality_flags) = 'array'::text))`
- `CHECK (((source_kind)::text = ANY ((ARRAY['OCR'::character varying, 'USER_EDIT'::character varying, 'VERIFIED_CORRECTION'::character varying])::text[])))`
- `CHECK (((status)::text = ANY ((ARRAY['QUEUED'::character varying, 'PROCESSING'::character varying, 'COMPLETED'::character varying, 'FAILED'::character varying])::text[])))`
- `UNIQUE (transcription_id, version_no)`
- `CHECK ((version_no > 0))`

### transcription_pages — 버전과 제출 페이지 연결

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 아니오 | — |
| `submission_id` | uuid | 아니오 | — |
| `version_id` | uuid | 아니오 | — |
| `page_no` | integer | 아니오 | — |

키·무결성 제약:

- `FOREIGN KEY (owner_id, submission_id, page_no) REFERENCES submission_pages(owner_id, submission_id, page_no)`
- `FOREIGN KEY (owner_id, submission_id, version_id) REFERENCES transcription_versions(owner_id, submission_id, id)`
- `PRIMARY KEY (version_id, page_no)`

### transcription_blocks — 인쇄/학생 영역 블록

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 아니오 | — |
| `version_id` | uuid | 아니오 | — |
| `block_key` | varchar(64) | 아니오 | — |
| `page_no` | integer | 아니오 | — |
| `item_index` | integer | 아니오 | — |
| `item_label` | text | 예 | — |
| `block_kind` | varchar(16) | 아니오 | — |
| `content` | text | 아니오 | — |
| `low_confidence` | boolean | 아니오 | false |
| `edited` | boolean | 아니오 | false |

키·무결성 제약:

- `CHECK (((block_key)::text ~ '^p[0-9]+-b[0-9]+$'::text))`
- `CHECK (((block_kind)::text = ANY ((ARRAY['PRINTED'::character varying, 'STUDENT'::character varying])::text[])))`
- `CHECK (((split_part(SUBSTRING(block_key FROM 2), '-'::text, 1))::integer = page_no))`
- `CHECK ((item_index >= 0))`
- `FOREIGN KEY (owner_id, version_id) REFERENCES transcription_versions(owner_id, id)`
- `PRIMARY KEY (version_id, block_key)`
- `FOREIGN KEY (version_id, page_no) REFERENCES transcription_pages(version_id, page_no)`

### transcription_confirmations — 전사 확인 이력

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 아니오 | — |
| `version_id` | uuid | 아니오 | — |
| `confirmed_at` | timestamp with time zone | 아니오 | now() |

키·무결성 제약:

- `FOREIGN KEY (owner_id, version_id) REFERENCES transcription_versions(owner_id, id)`
- `PRIMARY KEY (version_id)`

### evaluation_job_outcomes — 완료·거절·실패 결과 봉투

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `owner_id` | uuid | 아니오 | — |
| `submission_id` | uuid | 아니오 | — |
| `job_id` | uuid | 아니오 | — |
| `evaluation_id` | uuid | 아니오 | — |
| `result_id` | uuid | 예 | — |
| `status` | varchar(24) | 아니오 | — |
| `received_at` | timestamp with time zone | 아니오 | now() |
| `api_payload` | jsonb | 아니오 | — |
| `payload_sha256` | char(64) | 아니오 | — |

키·무결성 제약:

- `CHECK ((jsonb_typeof(api_payload) = 'object'::text))`
- `CHECK ((((status)::text = 'COMPLETED'::text) = (result_id IS NOT NULL)))`
- `CHECK (((result_id IS NULL) OR (result_id = evaluation_id)))`
- `UNIQUE (evaluation_id)`
- `UNIQUE (job_id)`
- `FOREIGN KEY (owner_id, result_id) REFERENCES evaluation_results(owner_id, id)`
- `FOREIGN KEY (owner_id, submission_id, job_id) REFERENCES processing_jobs(owner_id, submission_id, id)`
- `CHECK ((payload_sha256 ~ '^[0-9a-f]{64}$'::text))`
- `PRIMARY KEY (id)`
- `CHECK (((status)::text = ANY ((ARRAY['COMPLETED'::character varying, 'REJECTED'::character varying, 'FAILED'::character varying])::text[])))`

### evaluation_criteria — 항목별 평가 결과

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 아니오 | — |
| `evaluation_id` | uuid | 아니오 | — |
| `criterion_id` | varchar(64) | 아니오 | — |
| `label` | text | 아니오 | — |
| `score` | integer | 아니오 | — |
| `level` | varchar(16) | 아니오 | — |
| `grade` | char(1) | 아니오 | — |
| `in_overall` | boolean | 예 | — |
| `rationale` | text | 아니오 | — |
| `evidence_block_ids` | jsonb | 아니오 | — |

키·무결성 제약:

- `CHECK (((criterion_id)::text = ANY ((ARRAY['CONCEPT_UNDERSTANDING'::character varying, 'SOLUTION_PROCESS'::character varying, 'FINAL_ANSWER'::character varying, 'EXPLANATION_ACCURACY'::character varying])::text[])))`
- `CHECK ((jsonb_typeof(evidence_block_ids) = 'array'::text))`
- `CHECK ((grade = ANY (ARRAY['A'::bpchar, 'B'::bpchar, 'C'::bpchar])))`
- `CHECK (((level)::text = ANY ((ARRAY['충족'::character varying, '부분충족'::character varying, '미충족'::character varying])::text[])))`
- `FOREIGN KEY (owner_id, evaluation_id) REFERENCES evaluation_results(owner_id, id)`
- `PRIMARY KEY (evaluation_id, criterion_id)`
- `CHECK (((score >= 1) AND (score <= 5)))`

### evaluation_errors — 오류 분석

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `owner_id` | uuid | 아니오 | — |
| `evaluation_id` | uuid | 아니오 | — |
| `error_no` | integer | 아니오 | — |
| `error_type` | varchar(32) | 아니오 | — |
| `description` | text | 아니오 | — |
| `item_label` | text | 예 | — |
| `concept_id` | uuid | 예 | — |
| `evidence_block_ids` | jsonb | 아니오 | — |

키·무결성 제약:

- `FOREIGN KEY (concept_id) REFERENCES concepts(id)`
- `CHECK ((error_no > 0))`
- `CHECK (((error_type)::text = ANY ((ARRAY['CALCULATION_ERROR'::character varying, 'CONCEPT_ERROR'::character varying, 'REASONING_ERROR'::character varying, 'OTHER'::character varying])::text[])))`
- `UNIQUE (evaluation_id, error_no)`
- `CHECK ((jsonb_typeof(evidence_block_ids) = 'array'::text))`
- `FOREIGN KEY (owner_id, evaluation_id) REFERENCES evaluation_results(owner_id, id)`
- `PRIMARY KEY (id)`

### evaluation_result_concepts — 보완 개념·우선순위·숙련도 수신값

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 아니오 | — |
| `evaluation_id` | uuid | 아니오 | — |
| `concept_id` | uuid | 아니오 | — |
| `name_snapshot` | text | 아니오 | — |
| `reason` | text | 아니오 | — |
| `priority` | integer | 아니오 | — |
| `mastery_score` | numeric(6,5) | 예 | — |

키·무결성 제약:

- `FOREIGN KEY (concept_id) REFERENCES concepts(id)`
- `UNIQUE (evaluation_id, priority)`
- `CHECK (((mastery_score >= (0)::numeric) AND (mastery_score <= (1)::numeric)))`
- `FOREIGN KEY (owner_id, evaluation_id) REFERENCES evaluation_results(owner_id, id)`
- `PRIMARY KEY (evaluation_id, concept_id)`
- `CHECK ((priority > 0))`

### evaluation_evidence — 평가와 실제 전사 블록 연결

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 아니오 | — |
| `evaluation_id` | uuid | 아니오 | — |
| `version_id` | uuid | 아니오 | — |
| `block_key` | varchar(64) | 아니오 | — |

키·무결성 제약:

- `FOREIGN KEY (owner_id, evaluation_id, version_id) REFERENCES evaluation_results(owner_id, id, transcription_version_id)`
- `PRIMARY KEY (evaluation_id, block_key)`
- `FOREIGN KEY (version_id, block_key) REFERENCES transcription_blocks(version_id, block_key)`

### evaluation_recommendations — 추천 문제 연결

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 아니오 | — |
| `evaluation_id` | uuid | 아니오 | — |
| `question_id` | uuid | 아니오 | — |
| `position_no` | integer | 아니오 | — |

키·무결성 제약:

- `UNIQUE (evaluation_id, position_no)`
- `FOREIGN KEY (owner_id, evaluation_id) REFERENCES evaluation_results(owner_id, id)`
- `PRIMARY KEY (evaluation_id, question_id)`
- `CHECK ((position_no > 0))`
- `FOREIGN KEY (question_id) REFERENCES questions(id)`

### recall_missing_concepts — 회상 누락 개념

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 아니오 | — |
| `recall_id` | uuid | 아니오 | — |
| `concept_id` | uuid | 아니오 | — |

키·무결성 제약:

- `FOREIGN KEY (concept_id) REFERENCES concepts(id)`
- `FOREIGN KEY (owner_id, recall_id) REFERENCES recall_attempts(owner_id, id)`
- `PRIMARY KEY (recall_id, concept_id)`

### review_task_runs — 복습과 풀이 회차 연결

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 아니오 | — |
| `review_id` | uuid | 아니오 | — |
| `run_id` | uuid | 아니오 | — |

키·무결성 제약:

- `FOREIGN KEY (owner_id, review_id) REFERENCES review_tasks(owner_id, id)`
- `FOREIGN KEY (owner_id, run_id) REFERENCES assessment_runs(owner_id, id)`
- `PRIMARY KEY (review_id, run_id)`
- `UNIQUE (run_id)`

### assessment_answer_batches — 답안 묶음·중복 방지

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `id` | uuid | 아니오 | gen_random_uuid() |
| `owner_id` | uuid | 아니오 | — |
| `run_id` | uuid | 아니오 | — |
| `client_request_id` | uuid | 아니오 | — |
| `received_at` | timestamp with time zone | 아니오 | now() |
| `payload` | jsonb | 아니오 | — |
| `payload_sha256` | char(64) | 아니오 | — |

키·무결성 제약:

- `UNIQUE (owner_id, client_request_id)`
- `UNIQUE (owner_id, id)`
- `FOREIGN KEY (owner_id, run_id) REFERENCES assessment_runs(owner_id, id)`
- `CHECK ((jsonb_typeof(payload) = 'object'::text))`
- `PRIMARY KEY (id)`
- `UNIQUE (run_id)`

### v_learning_history — 활동 이력 조회 뷰

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 예 | — |
| `record_id` | uuid | 예 | — |
| `kind` | text | 예 | — |
| `occurred_at` | timestamp with time zone | 예 | — |
| `status` | text | 예 | — |
| `session_id` | uuid | 예 | — |

### v_evaluation_statistics — 평가 통계 원천 조회 뷰

| Attribute | 타입 | NULL 허용 | 기본값 |
|---|---|---|---|
| `owner_id` | uuid | 예 | — |
| `session_id` | uuid | 예 | — |
| `subject_id` | uuid | 예 | — |
| `unit_id` | uuid | 예 | — |
| `evaluation_id` | uuid | 예 | — |
| `submission_id` | uuid | 예 | — |
| `completed_at` | timestamp with time zone | 예 | — |
| `recorded_at` | timestamp with time zone | 예 | — |
| `status` | varchar(24) | 예 | — |
| `score_scale` | varchar(32) | 예 | — |
| `score_value` | numeric(6,4) | 예 | — |
| `grade` | char(1) | 예 | — |
| `normalized_score` | numeric(6,5) | 예 | — |
| `is_provisional` | boolean | 예 | — |
| `rubric_version` | varchar(128) | 예 | — |
| `contract_version` | varchar(32) | 예 | — |

## 주요 JSON → DB 대응

| JSON | 저장 위치 |
|---|---|
| pages[].page / pageInFile / fileId / mimeType | submission_pages + transcription_pages |
| transcriptionId / version / sourceKind | transcriptions.id + transcription_versions |
| items[].printedBlocks/studentBlocks | transcription_blocks + 원본 api_payload |
| confirmed | transcription_confirmations (버전별) |
| evaluation.score / grade / normalizedScore | evaluation_results.score_value / grade / normalized_score |
| resultStatus / gradeCapped | evaluation_results.status / grade_capped |
| criteria[] | evaluation_criteria |
| errors[] | evaluation_errors |
| weakConcepts[] | evaluation_result_concepts |
| feedback / feedbackDetail / nextDirection | evaluation_results.feedback_text / feedback / next_direction |
| uncertainty | evaluation_results.uncertainty + 원본 JSON |
| recommendedQuestionIds[] | evaluation_recommendations |
| recall.questions[] / result.perQuestion[] | recall_answers + recall_attempts 전체 JSON |
| review.items[] / submission / result | review_tasks.api_payload + assessment_* 정규화 저장 |
| EXP / Rating | 산출·지급하지 않음 |

## 실제 DB에서 전체 구조 확인

```sql
SELECT table_name, ordinal_position, column_name, data_type,
       character_maximum_length, numeric_precision, numeric_scale,
       is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = 'public'
ORDER BY table_name, ordinal_position;
```

pgAdmin: study_rpg → Schemas → public → Tables → 테이블 → Columns. 관리자 연결이면 과거 노트 테이블까지 확인할 수 있다.
