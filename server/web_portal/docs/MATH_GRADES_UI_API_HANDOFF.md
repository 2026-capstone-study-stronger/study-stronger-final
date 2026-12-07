# 모의고사·내신 성적 입력 UI / API 전달

2026-11-16 · 브랜치 `codex/separate-math-grades-20261116`

이 자료는 기존 ‘수학 학습 수준 등급 체계 결정’ 채팅과 Flutter 인증 인계를 이어 작성했다. 내신과 모의고사를 동시에 저장하고 각 성적만 수정·삭제한다. 선택 입력이며 원래 등급을 환산하지 않는다. 종류별 최신 성적 한 건을 저장한다. 시험별 여러 회차 이력은 지원하지 않는다.

## 먼저 확인할 사항

GitHub 변경과 실제 서버 배포는 별개다. 이 전달본은 코드·임시 DB 검증용이다. 새 성적 분리 API의 서버 배포와 DB 이관은 아직 진행하지 않았다. 기존 0.10 테스트 주소라도 새 기능이 있다고 가정하지 않는다. 백엔드 담당자가 배포 완료한 `https://<서버>/api/v1`을 전달하면 연결한다. 이번 자료에 실제 토큰·계정·환경 파일은 없다.

## 화면과 상태

기존 가입 화면의 선택 항목 또는 내 정보의 ‘수학 성적’으로 연결한다. 내신·모의고사 카드를 동시에 표시한다. 어느 한쪽만 입력해도 되고 둘 다 건너뛸 수 있다.

| 항목 | 내신 | 모의고사 |
| --- | --- | --- |
| API 키 | SCHOOL | MOCK |
| 등급체계 | 사용자가 5 / 9등급제 선택 | 9등급제 고정 |
| 등급 | 1~선택한 체계, 기본 선택 없음 | 1~9, 기본 선택 없음 |
| 시험일 | 선택, 모르면 빈칸 | 선택, 모르면 빈칸 |
| 미입력 표시 | 미입력 | 미입력 |

초기 조회 중에는 입력을 잠그고, 조회 실패 시 재시도를 제공한다. 미입력을 최저 등급으로 표시하지 않는다. 저장 중에는 중복 제출과 건너뛰기를 막는다. 오류가 나면 입력을 유지하고, 200 응답의 `mathGrades`로 화면 상태를 갱신한다. 저장된 카드의 입력 스위치를 끄고 저장하면 그 종류만 삭제한다. 계정 변경 시 이전 입력·조회 결과를 비우고 폼을 새로 만든다.

제공한 Flutter 폼은 내신·모의고사 두 카드만 편집한다. 기존 CSAT(수능)는 요청에서 생략하므로 유지된다. 서비스 학습도·BKT·레벨을 화면에서 성적으로 계산하지 않는다.

## API 계약

| 동작 | 경로 | 인증 | 성공 |
| --- | --- | --- | --- |
| 가입 시 함께 입력 | POST /api/v1/auth/signup | 기존 가입 티켓, 게스트 승격은 같은 Bearer | 201, `user.mathGrades` |
| 내 성적 조회 | GET /api/v1/me | 서비스 accessToken | 200, `mathGrades` |
| 내 성적 수정·삭제 | PATCH /api/v1/me | 서비스 accessToken | 200, 수정된 사용자 객체 |

회원과 게스트 모두 자기 성적만 수정한다. `userId`를 요청에 넣지 않는다. 응답은 캐시하지 않는다. `StudyApi`는 401에서 기존 세션 갱신을 한 번 시도한다. 최종 401은 다시 로그인, 400은 입력 안내, 통신 실패·503은 입력 유지와 재시도로 처리한다.

두 종류 함께 저장:

```json
{"mathGrades":{"SCHOOL":{"grade":3,"gradeScale":5,"examDate":null},"MOCK":{"grade":6,"gradeScale":9,"examDate":"2026-09-02"}}}
```

모의고사만 수정:

```json
{"mathGrades":{"MOCK":{"grade":4,"gradeScale":9,"examDate":null}}}
```

내신만 삭제:

```json
{"mathGrades":{"SCHOOL":null}}
```

생략한 종류는 유지된다. `{}`와 `{"mathGrades":{}}`는 유지한다. `mathGrades:null`은 오류다. 카드 값은 `grade`와 `gradeScale`을 함께 보내고, 날짜 생략·null은 날짜를 비운다. 등급과 체계는 JSON 정수만 허용한다. 모의고사·수능에는 5등급제를 보내지 않는다. 여러 종류를 한 번에 보낼 때 한 종류라도 잘못되면 전체 요청을 저장하지 않는다.

조회는 항상 `SCHOOL`, `MOCK`, `CSAT` 키를 포함하며, 없는 종류의 값은 null이다. 로그인·가입·토큰 갱신 응답의 `user`에도 같은 객체가 포함된다.

```json
{"SCHOOL":{"grade":3,"gradeScale":5,"examDate":null},"MOCK":{"grade":6,"gradeScale":9,"examDate":"2026-09-02"},"CSAT":null}
```

기존 `mathGrade`, `mathGradeScale`, `mathExamType`, `mathExamDate`도 호환용으로 유지한다. 기존 요청은 지정한 종류만 갱신한다. 기존 `mathGrade:null`은 현재 호환 필드가 가리키는 한 종류만 삭제한다. 다른 종류가 남아 있으면 호환 필드가 그 성적으로 바뀐다. 신규 UI는 항상 `mathGrades`를 사용하고 두 형식을 섞지 않는다. 한 요청에서 여러 성적을 바꾸면 호환 표시는 SCHOOL→MOCK→CSAT 순서에서 마지막으로 입력한 종류를 따른다. 선택된 종류 삭제 시 남은 SCHOOL→MOCK→CSAT 순서로 표시한다.

## Flutter 연결

`flutter_example/study_api.dart`, `flutter_example/math_grades_form.dart`를 같은 폴더에 복사한다. 기존 http 의존성·안전한 토큰 저장 콜백을 사용한다.

```dart
final profile = await api.me();
// 계정별 새 화면에 배치한다.
MathGradesForm(
  initialGrades: Map<String, dynamic>.from(profile['mathGrades'] as Map),
  onSave: api.updateMathGrades,
);
```

가입 화면은 폼의 변경값을 `api.signup(..., mathGrades: changes)`에 넘기고 반환값의 `user`를 폼에 돌려준다. 닉네임·필수 동의 준비와 소셜 가입 티켓은 기존 인증 화면이 담당한다. 건너뛰기는 `mathGrades`를 생략한 가입 요청이다. 게스트 승격에서 생략은 기존 성적 유지이며, 삭제하려는 종류만 명시적으로 null로 보낸다. 가입·갱신 후 토큰 영구 저장은 기존 콜백으로 처리한다.

Flutter SDK가 없는 환경에서 작성했으므로 폼의 analyze·실기기 빌드는 UI팀에서 실행해야 한다. 폼은 최근 Flutter의 DropdownButtonFormField.initialValue를 사용한다. 프로젝트 SDK가 해당 속성을 지원하지 않으면 동일 용도의 value로 맞춘다.

## 인수 확인

- 성적 없이 가입, 내신만 가입, 모의고사만 가입, 두 종류 함께 가입.
- 내신 5·9등급 선택, 모의고사 9등급, 실제 등급 범위 검사.
- 내신 수정 후 모의고사 유지, 모의고사 삭제 후 내신 유지.
- 앱 재실행·로그인·갱신 후 동일한 두 성적 표시.
- 게스트의 성적을 유지한 회원 전환, 다른 계정 성적 노출 없음.
- 저장 실패 시 입력 유지, 저장 중 중복 탭 방지, 새 계정에서 이전 폼 제거.

## 백엔드 적용

013이 적용된 DB에 `sql/20261116_separate_math_grades.sql`을 관리자 권한으로 최초 한 번 적용한 뒤 서버 코드를 배포한다. 기존 선택 성적 015의 적용 여부와 무관하게 사용할 수 있으며 상세 첨삭 015/016, 학습 범위 014, BKT 017/018과 독립적이다. 기존 015 파일을 다시 실행하지 않는다.

기존 단일 성적은 원래 종류의 칸으로만 옮긴다. 다른 종류를 추정하지 않는다. 기존 성적 행의 updated_at은 백필 UPDATE 때문에 갱신될 수 있다. 성적이 없던 사용자는 세 종류 모두 null을 유지한다. 이관은 트랜잭션이며 재실행은 중단된다. 이전 단일 저장 서버로 되돌려 쓰면 분리 성적이 갱신되지 않으므로 코드만 롤백해서 기존 서버에 성적 쓰기를 허용하지 않는다.

관련 파일: `docs/api/STUDY_API_V1.openapi.json`, `docs/examples/math_grades/`, `docs/MATH_GRADES_TEST_RESULTS.txt`.
