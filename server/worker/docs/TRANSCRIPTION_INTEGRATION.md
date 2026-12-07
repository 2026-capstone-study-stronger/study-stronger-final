# 선택 교재 페이지 → 전사 → 기존 평가 워커

이 리비전의 워커는 `69d8cc6` 기준 전사 엔진과 기본 v0.2 프롬프트를 쓴다. 선택한 PDF만 한 쪽씩 요청하고 `AI_TRANSCRIPTION_CONCURRENCY`(기본 2, 범위 1–4)로 병렬 처리한 뒤 원본 순서를 복원한다. 이전 설정이 5–8이면 배포 전 1–4로 조정한다. PDF 매핑과 쪽 선택, 저장된 전사 확인, 혼합 과목 채점, 공용 호출 슬롯 및 SQL 021 데이터는 유지한다. `77d013f`의 선택적 재독은 사용하지 않는다. 아래는 현재 설정이 아닌 철회한 실험의 기록이다.

**검토 전용, 배포하지 않음.** 서버 기준은 `feature/pdf-book-page-mapping`의 `e819f58a38f31d6740b17758fc4f3e708f777def`다. 매핑 API/워커를 복제하거나 해당 브랜치에 커밋하지 않는다. 서버가 import하는 것은 별도 HTTP 서비스가 아니라 `AI_REPO_PATH/12_코드/pipeline/worker_adapter.py`다. [AI 전사 변경](https://github.com/2026-capstone-study-stronger/study-stronger-ai/pull/6)을 gitlink `77d013fe9285b4e64efe5f5d7c4a7b0f4a3f2190`로 고정한다. AI의 이전 서버 pin `69d8cc693aad77c92d0cf94d7d62a4e741c5fbb2` 기준 전사 diff만 포함한다. 채점표·평가 프롬프트·별도 AI main 변경을 끌어오지 않는다.

## 데이터 흐름과 계약

1. **기존 매핑:** 사용자 전용 교재 등록 → Page Labels/여백 OCR → 분석 및 수동 anchor → PDF 쪽 목록. Flutter의 `POST /api/v1/files/pdf-range`는 요청한 쪽만 원본 순서로 추출한다. 그 PDF를 일반 제출 파일로 등록한다. 원본 교재 ID가 아닌 **추출본 ID**가 제출에 들어간다. 새로 등록한 추출본의 `pageInFile`은 1부터 다시 시작한다. 제공되지 않은 교재 ID·원본 쪽수를 추측하지 않는다.
2. **기존 병목:** 워커는 이미 쪽별 병렬(기본 2), `MeteredClient`는 공급자 시간을 측정했다. 다만 모든 렌더/크롭이 끝나기 전에는 요청이 시작되지 않았고 프로세스별 풀은 서로의 호출 수를 몰랐다. 실패 후 성공한 쪽 복구, 품질 재독 예산도 없었다.
3. **새 경로:** owner를 포함한 제출 파일 조인·무결성 확인 → 로컬 어댑터에서 20쪽/중복 선검사 → 쪽별 컬러 렌더 → 순차 전처리와 제한된 API I/O 겹치기 → 제출 인덱스로 병합. 제공자 메시지는 매번 사진 **한 장**이며 문서 바이트가 아니다. 직접 `selected_pages`를 사용하는 경우에도 PDF는 로컬에서만 열고 고른 쪽만 렌더링한다.
4. **속독이 아니라 전사:** v0.3은 7개 수학 과목을 대상으로 인쇄/풀이/취소선/답을 구분하고 부호, 분수선, 지수, 적분 구간과 학생의 오답을 보존한다. 원본 프레임 미리보기와 모델용 크롭/PNG를 분리한다. 빈 읽기·손상된 수식·명시적 불확실 부분만 상세 이미지로 다시 읽는다. 불확실한 위치를 만들지 않는다. 비어 있는 내용 쪽이 복구되지 않으면 FAILED, 읽기가 충돌하면 원문과 확인 표시 유지. 이웃 문항만 근거를 비교해 연결한다.
5. **저장 경계:** SQL 021은 `(owner, submission, input hash, AI revision, profile, page)` 기준으로 완료된 **페이지 로컬 읽기**만 저장한다. profile에는 모델·mock/live·프롬프트·스키마·DPI·재독 설정이 들어간다. 이전 성공 쪽은 유효 lease와 같은 입력/설정에서 재사용한다. 전체 01/쪽 이미지/버전 저장 전에 부분 전사를 클라이언트에 완료로 노출하지 않는다. 최종 저장 트랜잭션에서 체크포인트를 지우며, 제출 삭제 시 cascade한다. 실패하고 다시 시도하지 않은 제출에는 비공개 중간 읽기가 남는다(원본 이미지/공급자 전체 응답은 캐시에 없음). 이미 공급자에 도달했으나 체크포인트 전 프로세스가 종료된 한 요청까지 exactly-once로 보장하지는 않는다.
6. **채점:** 완전한 01 저장 → 기존 학생 확인/버전 고정 → 기존 평가 큐. 채점 병렬도·A/B/C/평가 불가·피드백·과목/성취기준·회상·BKT·EXP/Rating 계산은 변경하지 않았다. Flutter `imageUrl`, PDF 미리보기 JPEG, API 접근권한·메서드/상태 계약도 그대로다.

## 설정과 자원 한도

| 설정 | 기본(범위) | 적용 위치 |
|---|---|---|
| `AI_TRANSCRIPTION_CONCURRENCY` | 2 (1–8) | 한 제출의 전사 I/O 풀 |
| `AI_GLOBAL_API_CONCURRENCY` | 4 (1–32) | 이 서버의 `MeteredClient.ask_json`을 사용하는 모든 워커의 공급자 슬롯 |
| `AI_TRANSCRIPTION_JOBS` | 2 (1–8) | DB 전체에서 소스 읽기·렌더 가능한 동시 전사 작업 |
| `AI_TRANSCRIPTION_DPI` | 150 (100–300) | 첫 PDF 렌더. 상세 후보만 300 DPI, 긴 변 ≤3400px/약 4.5MP |
| `AI_TRANSCRIPTION_REQUEST_SECONDS` | 90 (1–300) | 전사 HTTP 요청/슬롯 대기 상한 |
| `AI_TRANSCRIPTION_TOTAL_SECONDS` | 300 (1–1800) | 로딩부터 전사 전체 마감, 작업 취소/lease 상실 시 신규 요청 중단 |
| `AI_TRANSCRIPTION_RETRIES` | 1 (0–3) | 쪽별 1차 JSON/일시적 오류 추가 요청 |
| `AI_TRANSCRIPTION_REVIEW_PAGES` | 2 (0–20) | 선택 재독 제출당 최대 호출 수, 0=끔 |
| `AI_TRANSCRIPTION_REVIEW_MODEL` | 비어 있음 | 설정 시에만 선택 재독 모델 변경. 기본은 같은 모델 |

서비스 설정 시스템(`.env`/프로세스 환경)과 비밀 관리 경로는 기존 것을 쓴다. **유료 API를 사용하지 말 것.** 아래 검증은 `AI_MOCK=1`, 키 없이 했다. 실제 계정의 workspace 등급·RPM/입력 TPM/출력 TPM·토큰 단가는 조회하지 않았다. [공급자 제한 설명](https://platform.claude.com/docs/en/api/rate-limits)의 수치는 모델·계정별로 다르다. 슬롯은 RPM/TPM 보장치가 아니며 429, `Retry-After`와 지수 백오프/지터 및 마감시간을 별도로 처리한다.

슬롯은 요청 중 전용 autocommit PostgreSQL **세션** advisory lock을 보유하고 연결 종료 시 자동 해제한다. 모든 참여 워커에 같은 DB/한도 값을 설정해야 한다. 트랜잭션 풀링 프록시, 같은 키를 쓰는 별도 시스템/다른 DB는 이 한도에 포함되지 않는다. 연결 수에는 워커·하트비트·슬롯 대기 스레드까지 고려한다. 기존 `provider`·`queue_wait`에 `provider_slot_wait`, `transcription_{load,render,preprocess,parallel,merge,page}`를 추가했다. 로그에 이미지·원문·키를 넣지 않는다.

PDF 매핑 큐는 독립 유지: 분석 subprocess는 기존 1GiB 주소공간/180초 제한, Tesseract 스레드 1개다. 전사 워커는 기본 OpenCV 1스레드, PyMuPDF는 작업의 생산자에서만 렌더링한다. 소형 호스트에는 우선 `AI_TRANSCRIPTION_JOBS=1`, 페이지 동시성 2로 OCR과 함께 관찰할 것. RAM 상한은 두 워커의 RSS를 따로 보고 여유를 더해야 한다. 아래 RSS는 *단일 벤치 프로세스*이며 Lightsail 용량이나 두 워커의 합산 peak를 뜻하지 않는다. AWS/systemd 설정은 변경하지 않았다.

## 검증 결과

**속도/비용:** AI의 [측정 원본 요약 CSV](https://github.com/2026-capstone-study-stronger/study-stronger-ai/blob/77d013fe9285b4e64efe5f5d7c4a7b0f4a3f2190/docs/page-transcription-mock.csv)와 [재현법·품질 데이터](https://github.com/2026-capstone-study-stronger/study-stronger-ai/blob/77d013fe9285b4e64efe5f5d7c4a7b0f4a3f2190/docs/page-transcription.md). 1/3/5/10/20쪽, 기존 1/2/4·개선 1/2/4/8, 셀당 3회(총 105회, 실패 0). 240ms 모의 지연, 이전과 같은 모의 모델·합성 입력. 시간은 서버 DB/슬롯/사용자 확인을 제외한 워커 어댑터 기준이다.

| 같은 20쪽·동시성 2 | 변경 전 | 변경 후 |
|---|---:|---:|
| 전사 P50 / P95 | 7.473 / 7.478초 | 4.657 / 4.668초 |
| 모의 채점까지 P50 | 7.716초 | 4.901초 |
| 페이지당 벽시간 / 전사 호출 | 0.374초 / 20 | 0.233초 / 20 |
| 프로세스 CPU / peak RSS | 5.053초 / 225656 KiB | 2.880초 / 222540 KiB |
| 정상 쪽 재독 / 실제 청구액 | 0 / $0 | 0 / $0 |

동시성 2에서 20쪽은 **37.7% 단축**. 같은 설정의 1쪽은 0.506→0.389초. 개선 20쪽 기준 4는 3.232초, 8은 3.144초였다. 작은 표본·고정 모의 지연이므로 **기본 2 유지**, 단일 작업 속도 중심 실험 후보는 4. 실제 최적값·토큰 사용량·비용 증감·운영 전체 평가 시간은 미검증이다.

**품질:** 직접 만든 합성 13쪽/21줄에 오류를 주입한 재생 시험에서 CER 19.01→7.56%, 수식 완전 일치/구조 보존 17→19/21, 주요 기호 오류 12→4/79, 풀이 누락 2→0/21, 페이지 누락 1→0/13. 추가 줄 0, 의도적 오답 모두 3/3 보존. 전사 호출 13→16(선택 재독 3/13, 빈 쪽만 복구, 상충 두 쪽은 원문 유지). 확률 교정이나 실필기 인식률 결과가 아니다. 그래프는 수동 검토 대상이다.

**회귀:** 임시 PostgreSQL 18.7(전용 Unix socket), 비공개 임시 저장소, 진짜 Tesseract/합성 스캔, 모의 API. `python tests/run_account_isolation.py --transcription-only` **111 통과 / 0 건너뜀**. AI 평가 파이프라인 23, PDF 매핑 9, 매핑 DB 6, 추출 7, claim 9, 기존 배포 도구 단위시험 15(배포 미실행), 평가 저장 10, 워커 32. 새 경로 시험은 여섯 쪽 교재에서 **1·3·5쪽**만 역순으로 요청해 추출 → 재등록 → 실제 워커까지 전달한다. 어댑터에 들어간 파일 바이트가 추출본임을 비교하고, 공급자 직전 이미지의 색 표식과 최종 순서를 검사한다. 두 별도 프로세스의 슬롯 경합/반환, 파일 소유권, 수동 보정, 20쪽/미리보기, 확인 후 채점도 검사했다.

## 승인 이후 0.10 통합 / 롤백

- 이 PR의 대상은 `main`이 아니라 매핑 브랜치다. **기존 매핑 PR과 이 PR은 자동 병합하지 않는다.** AI 쪽 검토가 선행돼야 한다. AI PR을 squash하더라도 서버가 참조하는 SHA의 접근 가능성을 확인한 뒤 포인터를 변경한다.
- 독립 테스트 checkout에서 `git submodule update --init ai_model`, `git rev-parse HEAD:ai_model`과 `worker_config.AI_REVISION` 일치 확인 → `requirements-dev.txt`, `requirements-worker.txt` 설치. PostgreSQL 18 바이너리 및 Tesseract `eng` 준비. 비루트 사용자로 위 임시 DB 테스트 실행. 키 없이 실행하고 실제 학생 자료를 사용하지 않는다.
- 별도 승인 후에만 0.10 테스트 DB에서 019 Rating과 020 PDF 매핑 뒤 **021을 1회** 적용하고 고정 워커·AI를 함께 사용한다. `AI_REPO_PATH=ai_model`, `AI_MOCK=1`, 별도 저장소로 추출·수정·확인·실패 경로를 점검한다. 기존 운영용 systemd는 mock을 거부할 수 있으므로 임시 모의 검증에 운영 서비스를 재시작하거나 예전 부분 배포 스크립트를 쓰지 않는다.
- 롤백: 신규 전사 claim을 중단하고 진행 작업을 drain한다. 서버를 이 PR의 부모 `e819f58…`로, gitlink를 `69d8cc6…`로 같이 되돌린다. 021은 additive라 휴면 상태로 남겨도 된다. 중간 읽기 삭제/테이블 제거는 보존 정책과 별도 DB 승인 후에만 한다. Rating·매핑 데이터·기존 완료 평가를 건드릴 필요가 없다.

**파일 목록:** 변경 `.env.example`, `ai_model`, `requirements-worker.txt`, `worker{,_config,_runtime}.py`, `tests/{run_account_isolation,test_ai_pipeline,test_pdf_mapping_db,test_worker_claim_db,test_worker_latency}.py`. 신규 `worker_page_control.py`, `sql/021_transcription_page_cache.sql`, 이 문서. 서버 리뷰 SHA는 PR 본문에 기록하며 `git rev-parse HEAD`로 확인한다. 0.9 서버/DB 접근, 0.10 배포, AWS 변경은 하지 않았다.
