# 기출 입력 형식 v0.3 (11/01, 대경)

기출 수집본(지환)을 서버(승준)에 넣기 전에 맞추는 형식. 서버 `import_questions.py`와 이름·규칙이 같은 필드 12개에 **추가 제안 필드**를 붙였다. 추가 필드는 서버 DB에 attribute가 생길 때까지 `to_server_import.py`가 떼고 내보낸다.

## 1. 필드

### 서버에 이미 있는 필드 (import_questions.py와 같음)
| 필드 | 값 | 비고 |
|---|---|---|
| sourceKey | `KICE-2025-06-COMMON-21` | 시행처-학년도-월-영역-번호. 팀 문항은 `TEAM-…` |
| version | 1 | 내용을 고치면 2, 3… (같은 버전에 다른 내용은 서버가 거부) |
| sourceType | OFFICIAL / AUTHORED | 기출은 OFFICIAL, 팀이 만든 문항은 AUTHORED |
| sourceMetadata | {org, exam, schoolYear, month, grade, section, number, points, curriculum} | 등록 뒤 바꾸면 서버가 거부하므로 바뀌는 값(검수 상태 등)은 넣지 않는다 |
| subjectCode | MATH | |
| unitCode | MATH-2022-CAL1-DIFF | 개념 사전 단원 코드 |
| conceptCodes | [MATH-2022-CAL1-DIFF-006] | 모두 unitCode 소속이어야 함 (서버도 검사) |
| format | CHOICE / INTEGER | 서술형은 넣지 않는다 |
| prompt | 문제 글 (수식은 $LaTeX$) | |
| choices | [{id:"1", text:"…"}, … 5개] | INTEGER면 [] |
| correctAnswer | CHOICE는 보기 id("3"), INTEGER는 정수 | |
| explanation | 해설 글 또는 null | |

### 추가 제안 필드 (DB attribute 추가 요청)
| 필드 | 값 | 이미 있는 DB 칸 |
|---|---|---|
| examSource | KICE / EDU_OFFICE / OTHER_PAST / null | `questions.exam_source` (입력만 연결) |
| correctRate | 0~1 (23.4% → 0.234). **실제 정답률만**, 모르면 null | `question_versions.source_correct_rate` (입력만 연결) |
| correctRateSource | 정답률 출처 (예: EBSi 통계) | 없음 |
| correctRateSourceUrl | 출처 주소 (선택) | 없음 |
| aiDifficultyEstimate | {level 1~5, scale, by, note} 또는 null. **AI가 추정한 난이도는 여기에만** | 없음 |
| typeCode | 유형 코드 (`type_codes_미적분1.json`) 또는 null | 없음 |
| typeNameRaw | 수집할 때 붙어 있던 유형명 **원문 그대로** | 없음 |
| misconceptionIds | 오개념 사전 ID 배열 (모르면 [], 대경이 채움) | 없음 |
| assets | [{role: PROMPT/EXPLANATION/CHOICES, file: images/<sourceKey>_p.png, sha256}] | `file_assets` (QUESTION_ASSET) |
| status | DRAFT / ACTIVE | `questions.status` |
| review | {extractedBy, checkedBy, checked{prompt, answer, explanation, classification}, notes} | 없음 |

## 2. 유형·난이도
- 단원·개념은 서버 DB 코드(개념 사전)에 연결한다.
- **세부 유형 목록은 합의 전**이다. `type_codes_미적분1.json`은 초안이라 typeCode는 null이어도 된다. 대신 수집한 유형명을 `typeNameRaw`에 원문 그대로 남긴다. 합의 뒤 typeCode를 채운다.
- 실제 정답률(`correctRate`)과 AI 추정 난이도(`aiDifficultyEstimate`)는 다른 필드에 둔다. 정답률 출처에 GPT·AI·추정 같은 말이 있으면 검사기가 오류를 낸다.
- **표시 난이도 구간도 합의 전**이다. 제안은 수능 누적 비율 기준이다. 정답률 4% 미만이면 약 1등급, 11% 미만 약 2등급, 23% 미만 약 3등급, 40% 미만 약 4등급, 그 이상은 약 5등급 이하. 항상 "약"을 붙인다.
- 정답률이 null인 문항은 등급 수준을 표시하지 않고 Rating 반영도 보류한다.

## 3. 검수 대기
- 들어오는 문항은 모두 **DRAFT**(검수 대기)로 둔다.
- 사람이 문제 글·정답·해설·분류(단원·개념·유형) 4가지를 확인하면 **ACTIVE**로 바꾼다. 이때 `review.checked` 4개가 모두 true이고 checkedBy가 있으며 추출자와 달라야 한다. 검사기가 이것을 확인한다.
- 반려한 문항도 DRAFT로 두고 notes에 사유를 적는다.
- 추천(유사 기출·발전 문제)에는 ACTIVE만 쓴다.
- 지금 서버 importer는 등록하면 바로 ACTIVE가 되므로, `to_server_import.py`는 ACTIVE 문항만 내보낸다. 서버에 status 입력이 생기면 `--with-new-fields`로 DRAFT까지 넣는다.

## 4. 이미지
- PNG, 가로 1200px 이상. 파일 이름은 `images/<sourceKey>_p.png`(문제), `_e.png`(해설).
- json과 images/ 폴더를 zip 하나로 묶어 Drive로 전달한다. **GitHub에는 올리지 않는다** (실제 기출 이미지·수집 데이터).
- sha256은 파일 내용 해시다. 검사기 `--images`가 파일이 있는지와 해시가 맞는지 확인한다.

## 5. 사용
```bash
pip install jsonschema
python validate_questions.py 기출.json --images .        # 검사 (오류 0이어야 함)
python to_server_import.py 기출.json 서버용.json          # 서버 import_questions.py 입력 (ACTIVE만, 필드 12개)
```

## 6. 파일
| 파일 | 내용 |
|---|---|
| question.schema.json | 형식 (JSON Schema) |
| validate_questions.py | 검사기 (형식 + 서버 규칙 + 개념·유형 코드 + 정답률 출처 + 검수 + 이미지) |
| to_server_import.py | 서버 입력 파일로 변환 (서버 QuestionImport 모델로 통과 확인함) |
| type_codes_미적분1.json | 유형 코드 초안 22개 (합의 필요) |
| example_questions.json | 팀 예시 문항 18개 (ACTIVE 16, DRAFT 2). 정답률은 **시험용 가짜 값**이며 실제 기출 아님 |
| example_questions_errors.json | 일부러 틀린 5문항 (검사기가 오류 8개를 잡는지 보는 용도) |
| images/ | 예시 이미지 1장 |
