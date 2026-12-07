# 교재 쪽수로 PDF 구간 선택하기

**책 쪽수와 PDF 물리 페이지는 다르며, API에서 둘 다 1부터 시작한다.** 이 기능은 원본을 변경하지 않는다. 분석은 학습 세션 없이 요청할 수 있고 EXP, Rating, BKT나 AI 평가 작업을 만들지 않는다.

## 등록 및 변환 API

앱은 `GET /api/v1/connection`에서 `pdfPageMappingAvailable`과 `pdfPageSelectionAvailable`을 모두 확인한다.

기존 서비스 Bearer 토큰을 보낸다. 사용자는 본인의 `PRIVATE / READY / SOURCE_PDF`만 분석하거나 보정할 수 있다. 계정별 `file_assets` 및 디스크 원본, SHA-256, 게스트 할당량, `clientUploadId` 재시도 규칙은 기존 업로드와 같다.

| 경로 (`/api/v1` 기준) | 요청·응답 |
|---|---|
| `POST /files/textbook` | multipart `file`, `clientUploadId`(UUID). 일반 업로드와 같은 파일 객체(`fileId`, `pageCount`, `sha256`, `contentUrl` 등). 원본은 최대 400페이지, `min(10 MiB, UPLOAD_MAX_BYTES)`; 기존 `/files` 및 제출 쪽수 제한은 변경하지 않음. |
| `POST {M}/analyze` | 본문 없음. 신규/진행 중 202, 이미 끝난 요청 200. 같은 파일 ID·해시·버전의 분석은 한 번만 큐에 넣는다. 실패 후 명시적인 재시도는 `?retryFailed=true`. |
| `GET {M}/status` | `{fileId,algorithmVersion,pageCount,status,errorCode,createdAt,updatedAt}`. `NOT_REQUESTED → QUEUED → RUNNING → READY/FAILED`. 페이지별 진행률이 아닌 작업 단계다. |
| `GET {M}` | 상태 필드 + `pages`(물리 순서, 표지 포함 전체), `warnings`. `FAILED`여도 알 수 없는 페이지와 수동 보정값을 명시적으로 제공한다. 대기 중에는 409. |
| `GET {M}/book/32` | 책 한 쪽의 범위 응답. 중복일 때 모든 후보를 주며 선택하지 않는다. 후보가 없으면 404 `BOOK_PAGE_NOT_FOUND`. |
| `GET {M}/pdf/38` | 한 물리 페이지의 `{pdfPage,bookPages,label,method,confidence,needsConfirmation,reason,manual}`. 한 장에 책 두 쪽이 있으면 두 번호, 미인식이면 빈 배열. 범위 밖은 404. |
| `POST {M}/range` | JSON `{"firstBookPage":32,"lastBookPage":45}`. 양 끝 포함. 아래 예시 참고. |
| `PATCH {M}/anchors` | JSON `{"anchors":[{"pdfPage":38,"bookPages":[32]},{"pdfPage":51,"bookPages":[45]}]}` → `{fileId,updatedPdfPages:[38,51]}`. 지정한 페이지만 원자적으로 수정. `[]`는 확인한 무쪽수 면, `[32,33]`은 두 쪽 면, `null`은 해당 보정 삭제. |

`M = /files/{fileId}/page-mapping`. 0·음수, 뒤집힌 범위, 잘못된 보정은 400. 책 쪽수는 1~9999. 인증 없음 401, 다른 사람의 파일은 존재하지 않는 파일과 같은 404 `FILE_NOT_FOUND`. 오류는 기존 `{errorCode,message}` 형식이다.

표지 등 여섯 면 이후 본문 1쪽이 시작하는 경우의 **실제 범위 응답 형태**:

```json
{
  "firstBookPage":32, "lastBookPage":45, "firstPdfPage":38, "lastPdfPage":51,
  "pdfPages":[38,39,40,41,42,43,44,45,46,47,48,49,50,51],
  "segments":[{"firstBookPage":32,"lastBookPage":45,"firstPdfPage":38,"lastPdfPage":51}],
  "missingBookPages":[], "ambiguousBookPages":{}, "needsConfirmation":false
}
```

`pdfPages`는 물리 순서의 **후보** 목록이다. PDF 3·4페이지에 책 2쪽이 중복되면 `ambiguousBookPages`는 `{"2":[3,4]}`가 된다. 누락 쪽은 `missingBookPages`에, 고유한 대응만 `segments`에 들어간다. 끝점이 누락·중복이면 해당 `firstPdfPage`/`lastPdfPage`는 `null`. 부분 결과도 200이므로 **`needsConfirmation`이면 그대로 제출하지 않는다.** 간지로 나뉜 두 구간을 단순 시작~끝으로 합치면 간지까지 제출된다.

## 분석과 저장

* 명시적인 PDF Page Labels를 읽고 로마 숫자·표지·접두어는 레이블로 보존한다. 아라비아 숫자 레이블은 인쇄 숫자가 뒷받침하면 사용한다. 레이블만 있거나 충돌하면 확인이 필요하다. 레이블이 없을 때 물리 번호를 책 쪽수로 대체하지 않는다.
* 상·하단 각각 12%에서 줄과 좌표를 읽는다. 단원명, `12.`, 연도처럼 보이는 1900~2099는 인쇄 쪽수 근거에서 제외한다. 좌·중·우를 모두 검색하고 앞뒤 페이지에서 번호와 같은 위치 또는 좌우 대칭 위치가 일치하는지 확인한다.
* 후보가 없고 이미지 레이어가 있을 때만 여백을 회색조로 잘라 로컬 Tesseract로 읽는다. 상·하단의 좌·중·우 영역만 잘라 한 번에 OCR한다. 위치가 일치하는 앞뒤 쪽수로 결과를 확인하며, 문서당 90초와 호출당 4초를 제한한다. 90초의 문서 예산이 끝나면 남은 OCR을 건너뛴다. 엔진 부재·실패·예산 초과를 `warnings`로 전달한다. 본문 전체 OCR이나 유료 모델 호출은 없다.
* 근거가 있는 두 끝 사이에서 물리/책 쪽수 차이가 같을 때에만 최대 두 누락 숫자를 추론한다. 전체 오프셋이나 한쪽 끝에서의 외삽은 없다. 속지, 쪽수 초기화, 중복은 그대로 남기고, 좌우에서 연속 숫자가 감지된 펼침면은 확인 대상으로 둔다.
* 수동 기준점이 자동값에 우선한다. 호환되는 두 기준점 사이에는 구간별 추론을 적용하되 확인된 불연속/펼침면을 가로지르지 않는다. 중간값은 직접 확인한 값과 구별한다. `CONFIRMED`(사용자), `CORROBORATED`(근거 일치), `INFERRED`, `LOW`는 확률이나 실측 정확도가 아니다.
* `sql/020_pdf_page_mapping.sql`은 기존 행을 바꾸지 않고 두 테이블만 추가한다. `pdf_mapping_jobs`에는 소유자·파일·SHA-256·알고리즘 버전별 상태/lease, 자동 페이지 스냅샷(JSONB), 경고, 시각을 둔다. `pdf_mapping_anchors`에는 파일별 1-based 물리 번호·책 번호 배열·생성/수정 시각을 둔다. 둘 다 `(owner_id,file_id)` 복합 FK를 사용한다. 수동 기준점은 알고리즘 버전 변경 후에도 유지된다. 같은 내용이라도 다른 파일 ID나 계정과 결과를 공유하지 않는다.

## Flutter에서 제출까지

`flutter_example/study_api.dart`는 기존 토큰 갱신 방식을 재사용한다. 예시는 화면 흐름의 각 단계다.

```dart
final source = await api.upload(bytes: bytes, filename: 'book.pdf',
    clientUploadId: uploadUuid, textbook: true);
final m = '/files/${source['fileId']}/page-mapping';
await api.post('$m/analyze');
// 화면이 열려 있는 동안만 1~2초 간격으로 GET $m/status.
// READY면 범위를 조회. FAILED면 오류 표시 후 수동 보정 또는 명시적 재시도.
final r = await api.post('$m/range', body: {'firstBookPage': 32, 'lastBookPage': 45});
if (r['needsConfirmation'] == true) {
  // 원본 미리보기 + 누락/중복/segments 표시. 사용자가 확인한 값만 저장하고 다시 변환.
  // await api.patch('$m/anchors', body: {'anchors': [{'pdfPage': 38, 'bookPages': [32]}]});
  return;
}
final pages = List<int>.from(r['pdfPages']);
// /connection.pdfRangeLimits.maxRangePages 확인. 초과하면 사용자가 범위를 줄인다.
final crop = await api.extractPdfPages(bytes, pages);
final selected = await api.upload(bytes: crop, filename: 'selected.pdf', clientUploadId: cropUuid);
await api.submit(clientRequestId: submitUuid, sessionId: sessionId, fileIds: [selected['fileId']]);
```

원본 bytes를 보관하지 않았다면 `api.fileBytes(fileId)`로 본인의 원본을 다시 받을 수 있다. 1-based 변환은 클라이언트에서 더하거나 빼지 않는다. 확정된 선택만 기존 `/files/pdf-range`의 반복 `pages` 필드로 보내며 제출은 기존 최대 20쪽 계약을 따른다.

## 실행 및 승인 후 0.10 반영 순서

1. 승인된 **테스트 DB**와 저장 경로인지 확인하고 백업한다. 기존 스키마/역할 준비 후 관리자 계정으로 `psql -v ON_ERROR_STOP=1 -f sql/020_pdf_page_mapping.sql`을 대상 DB에 **한 번만** 적용한다. 애플리케이션이 자동 이관하지 않는다.
2. API는 기존 storage 의존성만 필요하다. 별도 Linux 워커는 기존 `requirements-collection.txt`(또는 `requirements-worker.txt`)로 PyMuPDF를 설치한다. 로컬 Tesseract CLI와 `eng` 데이터는 선택 사항이다. PyMuPDF는 기존 AGPL-3.0/상용 이중 라이선스이므로 배포에 적합한 라이선스를 확인한다. Tesseract는 Apache-2.0이며 새 OCR Python 패키지는 없다.
3. 승인 후 API를 재시작하고 **동일한 테스트 DB·원본 디렉터리**를 지정해 `python pdf_mapping_worker.py`를 별도 저우선순위 서비스 하나로 실행한다. `--once`는 최대 한 건만 처리한다. 기존 `worker.py`에 추가하거나 AI 키를 전달할 필요가 없다. 프로세스 관리자에서 재시작 정책과 CPU/메모리 한도를 지정한다. 워커가 없으면 신규 요청은 `QUEUED`로 남는다.
4. 워커는 `FOR UPDATE SKIP LOCKED`로 선점한 뒤 트랜잭션 밖에서 검증된 바이트를 파싱한다. 파서 주소 공간 최대 1 GiB, 벽시계 180초 제한. 만료된 lease는 재선점하고 이전 token의 결과는 버린다. 장애 시 매핑 워커 중지·이전 API로 복귀할 수 있다. 새 테이블을 삭제하면 사용자 보정값도 사라지므로 자동 삭제하지 않는다.

## 검증 범위와 성능

`python tests/run_pr_integration.py --pdf-mapping-only` (비-root, PostgreSQL 17+ 도구, `requirements-dev.txt`, Tesseract `eng`). 새 로컬 소켓·임시 DB·비공개 저장소를 생성했다가 종료한다. 원본 PR은 분석 9건·DB/API 4건·기존 구간 추출 7건을 사용한다. 통합 버전은 빈 Page Label 회귀도 실행한다. 별도 TCP 로그인/세션 smoke 및 기존 행 보존 검사도 통과했다. 실제 OCR, 엔진 부재, 시간 제한, 재선점, 같은 계정의 재요청, 타 계정의 7개 매핑 API 차단을 포함한다.

합성 원본을 메모리에 준비한 후 매회 새 분석 프로세스를 시작해 결과를 반환할 때까지의 벽시계(초). 로컬 x86-64, Python 3.12.3, PyMuPDF 1.28.2, Tesseract 5.3.4. 업로드·DB·큐 대기·네트워크는 제외했다.

| 합성 원본 | 크기 | 3회 측정 (초) | 중앙값 |
|---|---:|---|---:|
| 텍스트 51페이지 | 36,354 B | 0.161 / 0.183 / 0.212 | 0.183 s |
| 텍스트 400페이지 | 285,900 B | 0.221 / 0.281 / 0.215 | 0.221 s |
| 이미지 10페이지, 실제 여백 OCR | 28,254 B | 1.128 / 1.145 / 1.189 | 1.145 s |

실제 교재 정확도나 운영 지연으로 일반화할 수 없다. 회전된 페이지, 손글씨·훼손·저대비, 여백 밖 숫자, 숫자 없는 벡터 윤곽선, 복잡한 다단/펼침면은 자동 확정을 보장하지 않는다. 암호화 PDF는 기존 업로드에서 거절하며 펼침면을 절반으로 자르지는 않는다. 실제 교재, Flutter 본앱/실기기, 실제 0.10 서버·AI 처리량은 미검증이다. 운영 0.9와 Lightsail에는 접속하거나 배포하지 않았다.
