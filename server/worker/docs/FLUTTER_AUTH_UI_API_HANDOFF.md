# Flutter 회원가입·로그인 화면 설계와 API 연동

> 2026-11-16 성적 입력 추가: [모의고사·내신 분리 저장 UI/API 인계](MATH_GRADES_UI_API_HANDOFF.md)와 [전달 ZIP](MATH_GRADES_UI_API_HANDOFF_20261116.zip)을 사용한다. 가입 성적은 선택이며 종류별 입력을 지원한다.

2026-11-12 · 서버 계약 0.10.0 · `codex/auth-account-isolation` 브랜치

Flutter UI 담당자가 이 문서로 화면과 상태를 설계하고, [HTTP 클라이언트 예시](../flutter_example/study_api.dart)를 연결하는 것을 목표로 한다. 서버 운영·DB 적용 절차는 [백엔드 인계](AUTH_ACCOUNT_ISOLATION_HANDOFF.md), 요청 스키마는 [OpenAPI JSON](api/STUDY_API_V1.openapi.json)을 함께 사용한다.

## 1. 연동을 시작하기 전

**GitHub에 코드가 있다는 사실과 해당 API가 서버에 배포됐다는 사실을 구분한다.** 이 작업은 운영 DB 변경·AWS 배포·main 병합을 포함하지 않는다. 기존 실행 서버의 0.9.0에는 새 가입·로그인·게스트 API가 없다.

| 확인 항목 | 준비된 상태 / 필요한 조치 |
| --- | --- |
| 서버 코드 | 이 브랜치에 0.10.0 구현 있음 |
| DB | 테스트 서버에 012 이후 `013_auth_account_isolation.sql`, 결과·상세 피드백용 `015_detailed_feedback.sql` 적용 필요 |
| 테스트 서버 주소 | 백엔드 담당자가 준비한 주소를 `API_BASE_URL`로 전달받음. 임의 운영 주소를 사용하지 않음 |
| 제공자 인증 | Google/Kakao 실제 앱 등록 및 해당 플랫폼의 audience 설정 필요 |
| 게스트 | 테스트 서버에서 `GUEST_LOGIN_ENABLED=true` 필요. 기본 false |
| 서비스 동의 | 승인된 실제 `AUTH_SIGNUP_CONSENTS_JSON` 필요. 미설정 시 가입 503 |
| AI 전체 흐름 | 별도 워커와 AI 설정 필요. 연결 여부는 `/connection`의 `aiEvaluationAvailable` 확인 |
| 검증 범위 | 서버는 격리 PostgreSQL에서 181개 통과. 실제 제공자·Flutter 실기기 빌드는 별도 확인 |

앱의 기준 주소는 `https://<테스트 서버>/api/v1` 형식이다. 이 문서의 상대 API 경로는 여기에 붙인다. OpenAPI 파일의 `servers.url`에는 `/api/v1`을 빼고 서버 원점만 지정한다. OpenAPI `paths`에 이미 `/api/v1`이 포함돼 있기 때문이다.

OpenAPI JSON은 Postman·Swagger 등에 가져와 요청을 구성할 수 있는 0.10.0 스냅샷이다. 요청 스키마는 서버에서 추출했고 인증 성공·오류 응답 계약을 보강했다. 학습 API 중 동적 JSON 응답은 명세의 스키마가 비어 있을 수 있으므로, 전체 응답 모델이 자동 생성된다고 가정하지 않고 아래 설명과 기존 fixture를 함께 따른다.

## 2. 필요한 화면과 버튼

새로운 시각 스타일을 강제하지 않는다. 기존 앱의 색·글꼴·버튼·여백 규칙을 재사용하고 아래 화면 요소와 상태를 구현한다. 모든 화면은 로딩·오류·재시도 상태를 가진다.

| 화면 ID / 목적 | 표시할 요소와 입력 | 주요 동작·이동 |
| --- | --- | --- |
| AUTH-00 앱 시작·복원 | 앱 로고, 짧은 로딩 표시 | 보안 저장소 복원 → `/me` → 회원/게스트 홈. 복원 불가 시 AUTH-01 |
| AUTH-01 시작·로그인 | Google로 계속하기, Kakao로 계속하기, 게스트로 체험하기 | 소셜 버튼 → AUTH-02. 체험 버튼 → 새 게스트 발급 후 홈 |
| AUTH-02 소셜 인증 중 | 진행 표시, 취소 또는 뒤로가기 | 서버 로그인 시도 발급 → 제공자 인증 → `/auth/social`. `needsSignup`에 따라 AUTH-03 또는 홈 |
| AUTH-03 회원정보·동의 | 닉네임, 서버가 지정한 동의 항목별 체크박스·고지 링크, 가입 완료 버튼 | 유효한 닉네임과 필수 동의 확인 후 `/auth/signup` |
| AUTH-04 게스트 홈·안내 | 게스트 표시, 체험 만료일, 기록을 유지하고 가입하기 | 학습 기능은 회원과 같은 API 사용. 가입 CTA → 현재 게스트 세션을 유지한 AUTH-02 |
| AUTH-05 계정 화면 | 닉네임, 회원/게스트 상태, 로그아웃 버튼 | `/me` 표시. 로그아웃 204 후 저장 토큰·개인 화면 캐시 제거 |
| AUTH-06 로그인 만료 | 로그인 상태 안내, 다시 로그인 버튼 | 갱신도 실패한 401에서 이동. 자동으로 새 게스트를 생성하지 않음 |
| AUTH-07 오류 안내 | 연결 실패·기능 미설정·한도 도달에 맞는 안내와 재시도 | 아래 오류 표를 따름. 모든 오류를 로그인 화면으로 보내지 않음 |

닉네임은 양끝 공백 제거 후 **1~40자**다. 서버는 닉네임 중복 확인 API를 제공하지 않는다. 이메일·비밀번호·인증번호 입력이나 비밀번호 찾기 흐름은 이번 API의 가입 방식에 포함하지 않는다. 회원정보 조회는 있으나 닉네임 변경·계정 탈퇴 API는 이번에 추가하지 않았으므로 해당 버튼을 새 기능으로 활성화하지 않는다.

동의 항목의 실제 제목·내용·필수 여부는 승인된 정책을 따른다. 정책 API는 `purposeCode`, `noticeVersion`, `required`, `noticeUrl`을 반환하며 제목·본문을 반환하지 않는다. 프론트의 코드→표시명 연결과 고지 문구는 담당자에게 승인받아 준비한다. 코드 문자열을 사용자용 항목명으로 그대로 보여주거나, 법적 문구를 임의로 작성하지 않는다. 필수 동의는 기본 체크하지 않는다.

## 3. 전체 이동 흐름

```mermaid
flowchart TD
  A["앱 시작"] --> B{"저장된 서비스 세션?"}
  B -->|없음| C["로그인·체험 선택"]
  B -->|있음| D["GET /me"]
  D -->|200| H["회원 또는 게스트 홈"]
  D -->|401| R["Refresh 한 번 시도"]
  R -->|성공| D
  R -->|401| C
  R -->|통신 실패| N["연결 오류·재시도"]
  C -->|게스트| G["POST /auth/guest"]
  G -->|201| H
  C -->|Google 또는 Kakao| E["서버 nonce 발급 후 제공자 인증"]
  H -->|게스트가 가입 선택| E
  E --> F["POST /auth/social"]
  F -->|needsSignup=false| H
  F -->|needsSignup=true| S["닉네임·동의 화면"]
  S -->|가입 완료 201| H
```

게스트가 가입을 시작한 경우 E→F→S 전 과정에서 현재 게스트 Bearer를 유지한다. 회원가입 중인 사람은 가입 티켓만으로 개인 학습 API를 사용할 수 없다.

## 4. API 목록과 화면 연결

개인 API 인증은 `Authorization: Bearer <우리 서버 accessToken>`이다. `X-Study-Token`, `X-Study-Local`, 제공자 원본 토큰으로 대신하지 않는다.

| 화면 / 기능 | 메서드·상대 경로 | 요청 | 성공 | Bearer |
| --- | --- | --- | --- | --- |
| 서버 확인 | `GET /connection` | 없음 | 200, `apiVersion`, `aiEvaluationAvailable` | 불필요 |
| 소셜 인증 시작 | `POST /auth/attempts` | `provider` | 201, 로그인 시도 토큰·nonce·만료 | 일반 가입 선택, 게스트 승격 필수 |
| 소셜 인증 제출 | `POST /auth/social` | `provider`, `idToken`, `loginAttemptToken` | 200, 가입 필요 분기 또는 서비스 토큰 | 게스트가 시작한 시도는 같은 게스트 세션 필수 |
| 가입 동의 조회 | `GET /auth/policy` | 없음 | 200, `consents[]` | 불필요 |
| 회원가입 완료 | `POST /auth/signup` | 가입 티켓·닉네임·시간대·동의 배열 | 201, 서비스 토큰·사용자 | 게스트 승격 시 같은 세션 필수 |
| 새 게스트 | `POST /auth/guest` | `{}` 또는 `timezone` | 201, 게스트 토큰·사용자 | 불필요 |
| 세션 갱신 | `POST /auth/refresh` | 서비스 `refreshToken` | 200, 새 토큰 쌍·사용자 | 불필요 |
| 현재 계정 | `GET /me` | 없음 | 200, 사용자 객체 | 필수 |
| 현재 세션 로그아웃 | `POST /auth/logout` | 없음 | **204, 본문 없음** | 필수 |

### 4.1 소셜 인증 → 가입 필요 분기

다음 JSON의 `<...>`는 설명용 자리다. 실제 호출에서는 앞 단계의 서버 응답과 제공자 토큰으로 교체한다.

```json
{"provider":"GOOGLE"}
```

`/auth/attempts` 응답:

```json
{
  "loginAttemptToken":"<로그인 시도 토큰>",
  "nonce":"<서버 nonce>",
  "expiresIn":300,
  "expiresAt":"2026-11-12T03:05:00Z"
}
```

이 nonce를 제공자 인증 요청에 넣어 새 **OIDC ID 토큰**을 받는다. `GOOGLE` 또는 `KAKAO` 외 문자열은 허용하지 않는다. Kakao의 `accessToken`과 `idToken`은 서로 다르다. 서버에는 `idToken`을 보낸다.

```json
{
  "provider":"GOOGLE",
  "idToken":"<제공자 ID 토큰>",
  "loginAttemptToken":"<앞 응답의 로그인 시도 토큰>"
}
```

신규 가입 대상 응답:

```json
{
  "needsSignup":true,
  "registrationToken":"<일회용 가입 티켓>",
  "registrationExpiresIn":600,
  "registrationExpiresAt":"2026-11-12T03:10:00Z"
}
```

기존 회원이면 아래 4.3의 서비스 세션 응답이다. 소셜 취소는 앱에서 로그인 선택 화면으로 복귀시키며 서버에 임의 성공 결과를 보내지 않는다. 로그인 시도가 만료되거나 이미 소비됐다면 새 `/auth/attempts`부터 진행한다. `expectedNonce`, `userId`, `email`, `providerSubject`를 요청에 추가하지 않는다.

**SDK 주의:** 현재 Flutter 본앱의 제공자 SDK 코드는 서버 저장소에 없다. nonce를 로그인 시도마다 전달할 수 있는 경로를 연결해야 한다. Google `google_sign_in`의 `initialize(nonce: ...)`는 한 번 호출하는 계약이므로 매번 재초기화하는 방식은 사용하지 않는다. 플랫폼에서 nonce 갱신이 불가능하면 PKCE/state/nonce를 지원하는 OIDC 경로를 백엔드 담당자와 맞춘다. 근거와 제공자 링크는 [기존 인계의 SDK 항목](AUTH_ACCOUNT_ISOLATION_HANDOFF.md#제공자-sdk-연결-시-확인할-점)에 있다.

### 4.2 가입 화면 → 회원가입 완료

`GET /auth/policy`의 원소 형식:

```json
{
  "consents":[
    {
      "purposeCode":"<승인된 목적 코드>",
      "noticeVersion":"<승인된 고지 버전>",
      "required":true,
      "noticeUrl":"https://<승인된 고지 주소>"
    }
  ]
}
```

가입 완료 요청:

```json
{
  "registrationToken":"<가입 티켓>",
  "nickname":"공부하는 사람",
  "timezone":"Asia/Seoul",
  "consents":[
    {
      "purposeCode":"<정책에서 받은 목적 코드>",
      "noticeVersion":"<정책에서 받은 고지 버전>",
      "accepted":true
    }
  ]
}
```

가입 완료 버튼은 제출 중 중복 탭을 막는다. 닉네임이 비거나 필수 동의가 빠지면 입력 옆에 안내한다. 정책 버전이 달라 400이 오면 정책을 다시 읽고 변경된 고지에 다시 동의받는다. 10분짜리 가입 티켓이 만료되면 소셜 인증부터 다시 시작한다. 이미 소비한 티켓을 자동 재전송하지 않는다. 응답 유실 후 재인증하면 이미 가입된 회원으로 로그인할 수 있다.

정책 API의 503은 서버 설정 미완료다. 테스트용 동의를 임의로 넣어 가입을 진행시키지 않는다. 기존 회원 로그인과 게스트 체험은 각각의 조건을 확인하고 별도로 사용할 수 있으므로, 정책 조회 오류만으로 앱의 모든 로그인 버튼을 일괄 막지 않는다.

### 4.3 로그인·가입·갱신 성공의 공통 응답

```json
{
  "needsSignup":false,
  "accessToken":"<서비스 access token>",
  "refreshToken":"<서비스 refresh token>",
  "tokenType":"Bearer",
  "expiresIn":900,
  "accessExpiresAt":"2026-11-12T03:15:00Z",
  "refreshExpiresIn":2592000,
  "refreshExpiresAt":"2026-12-12T03:00:00Z",
  "user":{
    "userId":"<서버 사용자 UUID>",
    "nickname":"공부하는 사람",
    "timezone":"Asia/Seoul",
    "status":"ACTIVE",
    "role":"LEARNER",
    "isGuest":false,
    "signupCompleted":true,
    "guestExpiresAt":null
  }
}
```

`GET /me`는 위 `user` 객체만 반환한다. 회원/게스트 표시는 서버의 `isGuest`로 판단한다. 프론트가 이 값을 로그인 요청에 넣어 계정을 선택하지 않는다. `role`, `status`, `userId` 역시 서버가 결정한다.

## 5. 게스트 UI와 기록 유지 가입

체험 버튼에서 `POST /auth/guest`에 `{"timezone":"Asia/Seoul"}`를 보낸다. 성공하면 공통 응답에서 `isGuest=true`, `signupCompleted=false`, `guestExpiresAt`이 들어온다. 기본 절대 수명은 7일이고 갱신해도 계정 만료일이 늘어나지 않는다. 날짜는 API의 타임존 정보를 보존해 파싱하고 화면에서는 사용자 현지 시각으로 표시한다.

앱 재실행 때 저장된 토큰이 있으면 AUTH-00에서 복원한다. 매 실행·401·네트워크 실패마다 새 게스트를 만들지 않는다. 새 게스트 호출은 매번 독립된 계정을 생성한다.

게스트 홈에는 ‘기록을 유지하고 가입하기’를 제공한다. 현재 `StudyApi` 인스턴스와 저장 토큰을 그대로 사용해 `/auth/attempts` → `/auth/social` → `/auth/signup`을 호출한다. 로그인 시도·가입 티켓은 해당 게스트 세션에 묶인다. 토큰을 버리고 새 인스턴스로 가입하면 기록 유지 가입이 되지 않는다.

| 상황 | 서버 동작 | 화면 처리 |
| --- | --- | --- |
| 새 소셜 계정으로 가입 완료 | 같은 `userId`로 회원 승격, 새 회원 토큰 발급, 게스트 세션 폐기 | 기존 학습 기록 유지, 게스트 표시 제거 |
| 이미 가입된 소셜 계정으로 로그인 | 기존 회원의 `userId`로 로그인. 게스트 데이터 자동 병합 없음 | 새 회원 기준으로 캐시 초기화. 체험 기록이 합쳐지지 않았음을 안내 |
| 게스트 만료 / 토큰 분실 | 기존 게스트 복구 보장 없음. 학습 파일 자동 삭제 없음 | 다시 로그인 또는 사용자가 선택한 새 체험. 복구 성공처럼 표시하지 않음 |
| 게스트 기능 꺼짐 | 403 `GUEST_LOGIN_DISABLED` | 체험 일시 불가 안내. 회원 로그인은 별도로 제공 |
| 게스트 한도 도달 | 429 `USAGE_LIMIT_EXCEEDED` | 반복 자동 생성·업로드를 멈추고 한도 안내 |

게스트 로그아웃 전에는 토큰을 잃으면 체험 기록에 다시 접근하지 못할 수 있음을 안내한다. 회원가입 전에 게스트 기록과 기존 회원 기록을 합쳐준다는 문구를 사용하지 않는다.

## 6. 토큰 보관·앱 상태와 Dart 연결

[study_api.dart](../flutter_example/study_api.dart)는 `http` 패키지를 사용하는 HTTP 예시이며, 화면과 보안 저장소 구현은 포함하지 않는다. 프로젝트에서 채택한 상태 관리 방식과 플랫폼 보안 저장소에 연결한다.

권장 프론트 상태는 `restoring`, `signedOut`, `authenticating`, `needsSignup`, `signingUp`, `guest`, `member`, `networkError`다. 이것들은 UI 내부 상태 이름이며 서버 요청에 보내는 필드가 아니다. `needsSignup` 상태에서는 가입 티켓과 만료 시각을 메모리에 보관한다.

```dart
// sessionStore, resetPrivateUiState는 Flutter 프로젝트에서 구현할 연결 지점이다.
final saved = await sessionStore.read();
String? currentUserId = saved?['user']?['userId'] as String?;
final api = StudyApi(
  accessToken: saved?['accessToken'] as String?,
  refreshToken: saved?['refreshToken'] as String?,
  onSessionChanged: (session) async {
    final nextUserId = session?['user']?['userId'] as String?;
    if (nextUserId != currentUserId) {
      resetPrivateUiState();
    }
    currentUserId = nextUserId;
    if (session == null) {
      await sessionStore.clear();
    } else {
      await sessionStore.write(session); // 새 토큰 쌍을 한 묶음으로 교체
    }
  },
);
```

토큰·사용자 정보는 `print`, 오류 수집 도구, URL 쿼리, dart-define에 넣지 않는다. 보안 저장소에는 새 access/refresh를 함께 교체한다. 여러 화면이 각자 다른 `StudyApi`를 만들고 같은 Refresh token으로 동시에 갱신하지 않도록 세션 단위 인스턴스를 공유한다.

| 동작 | 예시 메서드 | 연결할 UI |
| --- | --- | --- |
| 서버 연결 확인 | `checkConnection()` | 연결 진단 |
| 소셜 시도 시작 | `loginAttempt(provider)` | 제공자 SDK 호출 직전 |
| 제공자 검증·가입 분기 | `socialLogin(provider: ..., idToken: ..., loginAttemptToken: ...)` | `needsSignup` 분기 |
| 정책 조회 | `signupPolicy()` | 동의 화면 |
| 가입 완료 | `signup(registrationToken: ..., nickname: ..., consents: ...)` | 가입 버튼 |
| 새 게스트 | `guestLogin()` | 사용자가 누른 체험 버튼 |
| 현재 사용자 | `me()` | 앱 복원·계정 화면 |
| 토큰 갱신 | `refreshSession()` | 예시에서 개인 API 401 시 자동 조정 |
| 로그아웃 | `logout()` | 성공 후 보호 화면 뒤로가기 차단 |

갱신은 한 번으로 모으고 원래 요청도 한 번만 재전송한다. 이미 다른 요청이 갱신했다면 새 Access token으로 재전송한다. 소비한 Refresh token을 재사용하면 해당 세션 전체가 폐기되므로 refresh 자체를 무한 재시도하지 않는다. 통신 실패와 유효하지 않은 로그인 401을 구분한다. 네트워크 오류만으로 저장된 Refresh token을 버리거나 새 게스트를 생성하지 않는다.

로그아웃 204에는 JSON 본문이 없다. 예시가 빈 응답을 처리한다. 서버 로그아웃과 Google/Kakao SDK의 로그아웃은 별도다. 제공자 SDK 세션을 정리해도 우리 서비스 `/auth/logout`을 생략하지 않는다.

## 7. 로그인 이후 실제 학습 API 연결

회원과 게스트 모두 같은 API를 사용한다. 파일 선택부터 결과 화면까지 같은 서비스 세션을 유지한다.

| 화면 / 버튼 | API 또는 예시 메서드 | 응답에서 다음 단계로 보관할 값 |
| --- | --- | --- |
| 과목·단원 선택 | `GET /subjects`, `/subjects/{id}/units` | `subjectId`, 선택적 `unitId` |
| 학습 시작 / 산출물 바로 제출 | `POST /sessions`, `createSession()` | `sessionId` |
| 파일 선택·업로드 | `POST /files`, `upload()` | `fileId`, `mimeType`, `pageCount`, `contentUrl` |
| 원본 미리보기 | `fileBytes(fileId)` | bytes를 `Image.memory` 또는 PDF 뷰어에 전달 |
| 제출 버튼 | `POST /submissions`, `submit()` | `submissionId` |
| 평가 시작 | `POST /submissions/{id}/evaluate`, `evaluate()` | `jobId`, `requestId`, 상태 |
| 진행 상태 | `GET /submissions/{id}/status`, `status()` | 상태·stage·문항 처리 건수 |
| 읽은 내용 확인 | `GET /submissions/{id}/transcription`, `transcription()` | `version`, `checkItems`, `finalSelection`, 페이지 |
| 전사 페이지 이미지 | `pageImage(submissionId, page)` | 인증 헤더로 받은 이미지 bytes |
| 확인 완료 | `POST /submissions/{id}/transcription/confirm`, `confirmTranscription()` | 평가 작업 상태 |
| 결과 화면 | `GET /submissions/{id}/result`, `result()` | 전체 상태, `items[]`의 문항별 평가 |
| 기록·캘린더·통계 | `GET /history`, `/calendar`, `/statistics` | `startDate`, `endDate`로 조회 |

타이머 기록은 산출물 제출 조건이 아니다. 세션을 만든 뒤 시작 버튼을 누르지 않고도 제출할 수 있다. 초기 `timerStatus=CREATED`, `activeSeconds=0`은 정상이다.

파일 업로드는 multipart form이며 `file`, `clientUploadId`를 보낸다. Content-Type을 JSON으로 고정하지 않는다. PDF·PNG·JPEG를 지원하고 기본 파일당 크기는 20MiB, 제출 전체는 최대 20쪽이다. 이미지의 `pageCount`는 null일 수 있다. PDF가 포함되면 `inputMethod=PDF`, 카메라 사진은 `CAMERA`, 갤러리 이미지는 `GALLERY`를 사용한다. `type`은 `CONCEPT_NOTE`, `PROBLEM_SOLVING`, `MIXED` 중 선택한다.

```json
{
  "clientRequestId":"<이 제출의 UUID>",
  "sessionId":"<서버 학습 세션 UUID>",
  "type":"PROBLEM_SOLVING",
  "inputMethod":"GALLERY",
  "fileIds":["<업로드한 파일 UUID>"]
}
```

제출은 신규 201, 동일 내용의 같은 요청 재전송은 200이다. 새 동작마다 새 UUID를 만들되 응답 유실·401 갱신 후 재전송에는 같은 UUID와 내용을 유지한다. `sessionId`는 학습 세션이고, 앱의 로그인 세션과 다른 값이다.

### 진행 표시와 학생 확인

아래 값은 서버의 실제 `status`/`stage`다. 프론트에서 임의로 `WAITING_CONFIRMATION` 같은 값으로 바꾸지 않는다.

| status / stage | 사용자용 표시 예시 | 다음 동작 |
| --- | --- | --- |
| `QUEUED` / `TRANSCRIBING` | 제출한 내용을 읽을 준비 중이에요 | 상태 조회 유지 |
| `PROCESSING` / `TRANSCRIBING` | 제출한 내용을 읽고 있어요 | 상태 조회 유지 |
| `WAITING_CONFIRM` / `WAITING_CONFIRM` | 읽은 내용을 확인해 주세요 | 전사 조회 후 확인 화면 이동 |
| `QUEUED` 또는 `PROCESSING` / `EVALUATING` | 확인한 내용을 평가하고 있어요 | 상태 조회 유지 |
| `COMPLETED` / null | 평가가 완료됐어요 | 결과 조회 |
| `NEEDS_REVIEW` / null | 확인이 더 필요한 결과예요 | 해당 문항 안내 표시 |
| `REJECTED` 또는 `FAILED` | 제출 내용을 처리하지 못했어요 | 서버 오류 코드·안내와 재시도 선택 제공 |

전사에 확인할 항목이 없으면 `WAITING_CONFIRM`을 거치지 않고 평가로 진행할 수 있다. 진행률·남은 시간을 임의로 확정하지 않는다. 화면을 벗어나거나 최종 상태가 되면 polling을 중단하고, 복귀 시 서버 상태를 다시 읽는다. 2~5초 간격은 UI 구현의 시작값으로 사용할 수 있으며 네트워크 오류에는 간격을 늘린다.

확인 화면은 `pages[].imageUrl`의 실제 전사 이미지에 블록과 `checkItems[].bbox`를 표시한다. bbox는 0~1 비율이며 이미지가 실제 그려진 영역의 크기·여백·회전을 고려한다. 인증되지 않은 이미지 URL을 브라우저에 직접 넘기지 않는다. `checkItems`의 읽은 내용과 해당 줄을 보여주고, `finalSelection[].decision=ASK`인 문항은 최종 답 입력을 받는다.

```json
{
  "version":1,
  "edits":[
    {"blockId":"p1-b4","lineIndex":0,"content":"학생이 수정한 해당 줄"}
  ],
  "answers":[
    {"itemIndex":0,"finalAnswer":"학생이 확인한 최종 답"}
  ]
}
```

`lineIndex`와 `itemIndex`는 0부터 시작한다. 실제 전사에 존재하는 블록·문항만 보낸다. 수정이나 최종 답 확인이 필요 없다면 빈 배열을 보낼 수 있다. `VERSION_CONFLICT` 409이면 최신 전사를 다시 읽고 화면을 갱신한다. 샘플 내용은 [전사 fixture](../contracts/ai_20261027/examples/01_transcription.ocr_v1.example.json)를 참고한다. fixture의 UUID를 실제 제출에 그대로 보내지 않는다.

결과 API는 `{status, items:[{itemIndex, attemptNo, status, result:{evaluation,...}}], reward,...}` 형태로 여러 문항을 반환한다. 한 문항의 평가 JSON만 전체 결과라고 가정하지 않는다. `items[].result.evaluation`의 점수·등급·피드백을 표시하고, `reward.status=NOT_APPLIED`, `totalExp=null`에서는 EXP를 획득한 것처럼 표시하지 않는다. 문항 결과 형식은 [평가 fixture](../contracts/ai_20261027/examples/02_evaluation_result.completed.example.json)를 참고한다.

## 8. 오류와 화면 처리 규칙

오류 기본 형식은 `{"errorCode":"...","message":"..."}`다. 원본 토큰·요청 본문을 오류 로그에 남기지 않는다.

| 오류 | 화면과 재시도 |
| --- | --- |
| `INVALID_REQUEST` 400 | 입력 형식 확인. 사용자 입력 옆 안내 |
| `REQUIRED_CONSENT_MISSING` 400 | 필수 동의 항목 표시 |
| `CONSENT_VERSION_MISMATCH` 400 | 정책 재조회 후 다시 동의받기 |
| `INVALID_PROVIDER_TOKEN`, `LOGIN_ATTEMPT_INVALID`, `REGISTRATION_TOKEN_INVALID` 401 | 소셜 인증/가입 흐름을 새로 시작. 개인 API refresh로 해결하려 하지 않음 |
| `SESSION_EXPIRED_OR_REVOKED` 401 | 개인 API는 갱신 한 번. 갱신도 실패하면 AUTH-06 |
| `REFRESH_TOKEN_REUSED` 401 | 세션 폐기됨. 토큰 제거·다시 로그인 |
| `GUEST_BINDING_REQUIRED` 401 | 가입 중 게스트 세션이 바뀌었는지 확인. 다른 게스트로 자동 재시도 금지 |
| `GUEST_LOGIN_DISABLED` 403 | 체험 기능 일시 불가 안내 |
| `NETWORK_NOT_ALLOWED`, `ORIGIN_NOT_ALLOWED` 403 | 테스트 서버 Host/IP/CORS를 백엔드와 확인 |
| 다른 사람의 파일·세션·제출 등 404 | 존재하지 않거나 접근할 수 없는 항목으로 표시. 로그인한 사용자의 데이터와 섞지 않음 |
| `IDENTITY_ALREADY_REGISTERED`, `IDENTITY_ALREADY_LINKED` 409 | 새 소셜 로그인 진행. 자동 계정 병합 UI 없음 |
| `IDEMPOTENCY_CONFLICT` 409 | 같은 요청 UUID를 다른 내용에 재사용했는지 확인 |
| `CONFIRMATION_REQUIRED`, `VERSION_CONFLICT` 409 | 최신 전사·확인 화면으로 이동 |
| `UPLOAD_SIZE_LIMIT`, `SUBMISSION_PAGE_LIMIT` 413 | 용량·쪽 수를 줄이도록 안내 |
| `USAGE_LIMIT_EXCEEDED` 429 | 자동 반복 중단, 한도 안내 |
| `AUTH_CONFIG_REQUIRED`, `SIGNUP_POLICY_NOT_CONFIGURED` 503 | 서버 설정 미완료 안내·담당자 확인 |
| `AUTH_PROVIDER_UNAVAILABLE` 503 | 일시적인 인증 제공자 연결 실패, 재시도 제공 |
| `AI_NOT_CONFIGURED` 등 AI 설정 503 | 평가 연결 준비 중으로 안내. 성공 결과 생성 금지 |
| 네트워크 단절·시간 초과 | 연결 오류·수동 재시도. 새 가입·게스트 생성·refresh를 무한 반복하지 않음 |

개인 기록·파일·페이지 이미지 캐시는 `userId`별로 구분하거나 계정 전환·로그아웃 때 모두 비운다. 백그라운드에서 돌아온 이전 계정의 응답은 새 계정 화면에 표시하지 않는다.

## 9. 담당자별 연결 순서

| 순서 | Flutter 담당 | 백엔드 담당 |
| --- | --- | --- |
| 1 | AUTH-00~07과 로딩·오류 상태 설계 | 0.10.0 테스트 서버·013·주소·CORS 준비 |
| 2 | 단일 API 인스턴스·보안 저장소 연결 | 게스트 플래그·한도 확인 |
| 3 | 게스트 → 세션 → 제출 흐름 연결 | 게스트·파일·개인 데이터 API 확인 |
| 4 | 소셜 SDK nonce·ID 토큰 연결 | 제공자 audience·공개키 검증 확인 |
| 5 | 승인된 동의 표시명·고지 링크·가입 분기 | 실제 정책 설정·가입 처리 확인 |
| 6 | 전사 이미지·수정·최종 답·결과 화면 연결 | 워커·전사·확인·평가 설정 확인 |
| 7 | 계정 변경·만료·로그아웃 QA | 계정 간 접근 차단·운영 반영은 별도 승인 작업 |

## 10. 실제 화면·연동 완료 확인표

- [ ] 저장 토큰 없이 시작하면 로그인/체험 선택 화면이 보인다.
- [ ] 저장된 회원·게스트는 `/me`로 복원되고 매 실행마다 새 게스트를 만들지 않는다.
- [ ] Google/Kakao 신규 계정은 가입 화면, 기존 회원은 홈으로 분기한다.
- [ ] 닉네임 공백·40자 초과·필수 동의 누락·정책 버전 변경을 처리한다.
- [ ] 소셜 취소·nonce 만료·가입 티켓 만료를 실제로 확인한다.
- [ ] 게스트가 처음 가입하면 같은 userId와 기존 파일·제출이 유지된다.
- [ ] 기존 회원으로 로그인하면 게스트 기록이 자동 병합되지 않고 캐시가 전환된다.
- [ ] 만료 Access token의 동시 요청이 refresh 한 번으로 처리된다.
- [ ] 로그아웃 204와 refresh 실패 후 보호 화면으로 뒤로 갈 수 없다.
- [ ] 회원 A/B·게스트 G1/G2의 파일·제출·결과·기록이 서로 보이지 않는다.
- [ ] PDF·PNG·JPEG의 인증 다운로드와 전사 페이지 이미지가 표시된다.
- [ ] 타이머를 시작하지 않은 세션에서도 제출할 수 있다.
- [ ] `WAITING_CONFIRM`에서 수정·최종 답 확인 후 평가·결과로 이어진다.
- [ ] 서버 0.9.0/게스트 비활성/정책 미설정/AI 미설정/한도/통신 실패를 구분한다.
- [ ] 실제 기기의 Google/Kakao 인증과 앱 재실행·토큰 보관을 검증한다.

디자인 미리보기에는 기존 fixture를 사용할 수 있으나, 실제 제공자 로그인·API 연동 성공으로 기록하지 않는다. 서버 테스트 통과와 위 Flutter 실기기 체크 완료는 서로 다른 검증이다.
