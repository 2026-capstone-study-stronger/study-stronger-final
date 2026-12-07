# 수능·평가원 수학 10개년 수집 자료

문항의 풀이·정답 타당성이나 최종 교육과정 분류를 검수한 결과가 아니다.
ChatGPT API 검수에 전달하기 위한 원본 수집·중복 연결·저장 자료다.
신규 문항은 모두 `DRAFT`, `checkedBy=null`, 네 가지 `checked=false`이며 전사 대기다.
기존 902문항의 내용·버전·검수 기록은 보존한다.

## 수집 범위

- 완결된 2017~2026학년도: 수능 본시험과 평가원 6·9월 모의평가, 30회.
- 추가: 공개된 2027학년도 6·9월 모의평가, 2회.
- 과거 가·나형 및 현재 확률과 통계·미적분·기하 선택지를 포함한 원본 시험지 81종.
- 수능은 홀수형을 기준으로 수집한다. 짝수형과 선택과목 PDF마다 반복된 공통 문항은 별도 문항으로 추가하지 않는다.
- 원본: [EBSi 공개 기출 목록](https://www.ebsi.co.kr/ebs/xip/xipc/previousPaperList.ebs?targetCd=D300)의 문제·정답/해설 PDF.

시험지별 30개 문항·30개 정답표 항목을 대조했다. 2,430개 수록 사례에서 기존 문항 재사용과
동일 본문·그림의 재수록을 연결하고 **신규 1,265문항**을 준비했다. 기존 문항과 합계는 2,167문항이다.
시험·원문 번호·별도 보기 순서·정답 표현이 다른 재수록 정보는 `occurrenceCoverage`에 보존한다.
조건이나 요구 답이 다른 변형 문제는 별도로 남긴다.

## 교육과정 후보 수량

아래 신규 분류는 수집 단계의 **후보**다. ChatGPT API의 내용 검수와 최종 분류를 대신하지 않는다.
원문 `sourceMetadata.curriculum`은 2009/2015로 유지하고 연결 대상은 기존 2022 카탈로그를 사용한다.

| 과목 | 기존 | 신규 DRAFT | 합계 |
| --- | ---: | ---: | ---: |
| 공통수학1 | 0 | 29 | 29 |
| 공통수학2 | 0 | 76 | 76 |
| 대수 | 452 | 162 | 614 |
| 미적분Ⅰ | 450 | 168 | 618 |
| 확률과 통계 | 0 | 311 | 311 |
| 미적분Ⅱ | 0 | 297 | 297 |
| 기하 | 0 | 218 | 218 |
| 교육과정 대응 보류 | 0 | 4 | 4 |
| 합계 | 902 | 1,265 | 2,167 |

보류 4개는 과거 자연수 분할 문항이다. `unitCode=null`로 두고 API 검수에서 과정 대응을 판단한다.
기출에 없는 단원을 채우기 위해 문제를 만들지 않았다. 예를 들어 공통수학1 행렬 문항은 이 수집 범위에 없다.
세부 수량은 `KICE_MATH_10Y_COURSE_COUNTS.csv`를 참고한다.

## API 검수에 전달할 자료

신규 자료의 서버 내 비공개 경로:

```text
/home/ubuntu/study-stronger-server/backups/kice_math_10y_20261112/
  questions_v03_new.json           # 신규 1,265문항, 기존 23필드 계약
  questions_inventory_new.json     # 원본·문항 위치·정답 추출·분류 후보 근거
  assets_manifest.json             # 이미지 1,957경로, 원본 PDF 162경로 및 SHA-256
  images/                         # PROMPT / EXPLANATION 역할 구분
  originals/                      # 변경하지 않은 공개 원본 PDF
  batches/questions_01.json        # 500문항
  batches/questions_02.json        # 500문항
  batches/questions_03.json        # 265문항
  batches/inventory_01.json        # 각 분할과 일치하는 inventory
  coverage.csv                    # 2,430개 수록 사례 → 저장 문항의 대응
  duplicate_report.json
  duplicate_overrides.json         # 스캔·그림 배치 차이의 원본 대조 근거, 사람 승인 아님
  answer_overrides.json            # 스캔 정답표의 AI 시각 판독 근거, 사람 승인 아님
  boundary_overrides.json          # 스캔 시험지의 문항 위치 근거
```

기존 902문항의 원본 묶음은 `/tmp/capstone-private-collection/`에 있다.
신규 전체 배열은 기존 관리자 CLI의 1,000문항 제한보다 크므로 CLI 검사에는 `batches/`를 사용한다.
분할과 전체 파일을 함께 적재하거나 별도 문항으로 세지 않는다.

본문·보기·해설은 이미지가 원본이다. `prompt`와 `choices`의 이미지 참조 안내를 전사문으로 사용하지 않는다.
정답은 원본 정답표에서 옮긴 값이며 독립 풀이 검증 전이다. 관측 정답률이 없는 신규 자료는 `null`이다.
단원·개념 후보와 매핑 작업은 미승인 상태이며 학생 제공을 활성화하지 않는다.

## 저장 도구와 재실행

`collect_kice_math.py`는 발견·다운로드·문항 분리와 관리자 적재를 분리한다.
실제 자료·백업·로그는 Git에서 제외되는 `backups/`에 보관한다.
추가 의존성은 `requirements-collection.txt`에 있다.

```bash
# 이미 준비된 비공개 수집 폴더를 재사용한다.
.venv/bin/python collect_kice_math.py discover --root backups/kice_math_10y_20261112
.venv/bin/python collect_kice_math.py download --root backups/kice_math_10y_20261112
.venv/bin/python collect_kice_math.py analyze --root backups/kice_math_10y_20261112
.venv/bin/python collect_kice_math.py prepare --root backups/kice_math_10y_20261112 --storage-root storage

# 별도 DB 쓰기 없이 저장 상태를 대조한다.
sudo -n .venv/bin/python collect_kice_math.py verify \
  --root /home/ubuntu/study-stronger-server/backups/kice_math_10y_20261112 \
  --database study_rpg --local-admin \
  --storage-root /home/ubuntu/study-stronger-server/storage \
  --backup /home/ubuntu/study-stronger-server/backups/kice_before_20261112
```

신규 수집 폴더를 처음 만들 때에는 현재 DB의 문항·원본 연결 스냅샷과 스캔 예외의 근거가 필요하다.
다른 입력으로 같은 `sourceKey/version`을 덮어쓰지 않는다. `ingest`는 전체를 한 트랜잭션으로 적재하고
기존 `import_question`, `QuestionAssets`, `Mapper`를 사용한다.

## 저장 검증의 범위

검사는 입력 계약·경로·SHA-256·원본 페이지 수·자산 순서·비공개 소유자·DB 행 보존·동일 입력 재실행을 대상으로 한다.
문항 전사, 독립 풀이, 정답 타당성, 최종 단원/개념, 필수 학습범위 검수는 별도 ChatGPT API 작업이다.
공개 PDF 중 2개는 빈 사용자 비밀번호로 열리므로 원본 바이트를 유지한 채 페이지 수를 확인한다.
실제 비밀번호가 필요한 문서는 계속 거부한다.

DB 반영 결과는 같은 폴더의 `study_rpg-ingest-report.json`과 `study_rpg-verify-report.json`으로 확인한다.
사전 백업은 `/home/ubuntu/study-stronger-server/backups/kice_before_20261112/`이며,
복원 시험 DB는 `collection_rehearsal_kice_20261112`다.

## 실제 DB 반영 결과

2026-11-12에 `study_rpg`로 적재하고 별도 조회로 대조했다. 최종 확인 시각은 `live_state_check.json`에 기록한다.

- 기존 902문항 + 신규 1,265문항 = 총 2,167문항. 출처 키 2,167개. 문항 버전 2,168개(신규 초안 1건의 수집 근거 보정 이력 포함).
- 신규 1,265개 전부 DRAFT·전사 대기, 제공 준비 0개, 승인된 개념 매핑 0개.
- 자산 2,119경로와 문항 자산 연결 6,078개를 입력·파일·DB와 대조했다.
- 사전 백업의 72개 테이블 19,742행 및 기존 저장 파일 1,301개가 보존됐다.
- 별도 복원본의 첫 적재 1,262개와 동일 입력 재실행 추가 등록 0개를 확인했다. 그림 차이 보정의 추가 3개도 복원본에서 대조했다.
- 수집 도구 회귀 검사 13개와 기존 입력 검증 5개 통과. 별도 합성 DB 검사 8개는 실행하지 않았다.

문항 내용 검수나 유료 API 호출은 수행하지 않았다. 최종 단원·개념 분류와 풀이·정답 검수는
별도 ChatGPT API 검수 작업에서 처리한다.

본문이 같아도 삽입 그래프·대응 그림이 다른 3문항은 서로 다른 문항으로 보존했다.
수집 근거에서 잘못 연결된 재수록 1건은 이번 신규 초안의 버전 2로 보정했고, 본문·정답은 바꾸지 않았다.
기존 902문항의 내용·버전·검수 기록은 변경하지 않았다.
