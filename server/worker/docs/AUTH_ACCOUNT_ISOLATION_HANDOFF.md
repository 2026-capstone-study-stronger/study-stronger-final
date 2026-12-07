# 회원가입·서비스 세션·계정별 학습 데이터 인계

Flutter UI 담당자는 [화면 설계·API 연동 인계](FLUTTER_AUTH_UI_API_HANDOFF.md)와 [최신 OpenAPI JSON](api/STUDY_API_V1.openapi.json)을 먼저 확인한다. 이 문서는 서버 구현·DB 이관·운영 준비의 상세 기준이다.

2026-11-11 · 서버 0.10.0 · 작업 브랜치 `codex/auth-account-isolation`.

대상은 원본 `2026-capstone-study-stronger/study-stronger-server`다. 작업 시작 HEAD는 `1c2be4a`이며 기존 교육과정·기출 작업을 포함한다. 상위 폴더와 저장소에 적용할 AGENTS.md는 없었다. 시작할 때 있던 미추적 배포·인계 파일 7개는 보존했다. 운영 DB에는 구조 조회만 수행했고, 마이그레이션·테스트 데이터 변경은 새 임시 PostgreSQL에서만 수행했다. AWS 배포와 main 병합은 수행하지 않았다.

실행 중인 API와 워커의 작업 폴더는 `/home/ubuntu/study-stronger-server`이며 자동 reload는 꺼져 있다. 두 프로세스를 재시작하지 않았다. 구현은 `/home/ubuntu/.codex/worktrees/auth-account-isolation/study-stronger-server`의 작업 브랜치에 보관하고 원본 실행 폴더는 시작 상태인 `codex/curriculum-question-import` / `1c2be4a`로 복원했다. 원본 미추적 파일 7개의 SHA-256도 복원 전후 동일하다. 기존 실행 프로세스가 읽는 `static/local_study.html`을 보존하고, 새 인증용 화면은 `static/account_study.html`로 분리했다. 현재 운영 중 API와 작업 사본을 혼동하지 않는다. 운영 `.env`와 업로드 원본은 작업 사본에 복사하지 않았다.

## 구현 범위

- 기존 Google/Kakao RS256 ID 토큰 검증을 재사용해 `(provider, provider_subject)`로 가입·재로그인을 연결한다. 이메일로 계정을 연결하지 않는다.
- 소셜 인증은 서버가 발급한 nonce와 1회용 로그인 시도에 묶는다. 가입 전에는 10분짜리 1회용 가입 티켓을 발급한다.
- 서비스 access token은 15분, 회원 refresh 세션은 발급일부터 30일이다. 갱신해도 세션의 최종 만료일은 늘어나지 않는다.
- 게스트 생성마다 새 사용자·서비스 세션을 발급한다. 계정 수명은 생성일부터 7일이며 같은 토큰을 보존하면 같은 계정에 다시 접근한다.
- 파일·학습 세션·제출·전사·학생 확인·평가·페이지 이미지·작업·기록·캘린더·통계·회상·복습·문제 풀이에서 실제 사용자의 ID를 사용한다.
- 개인 응답은 `Cache-Control: private, no-store`로 보관을 막는다. 기존에 명시된 토큰·파일 응답의 no-store도 유지한다.
- 백그라운드 워커는 기존 `processing_jobs.owner_id`와 유효한 lease를 따라 원본·전사·평가를 처리한다. 로그인 사용자나 고정 개발 사용자에 묶지 않는다.
- AI 채점 기준, EXP·Rating 공식, 회상·복습 문제 선택 및 교육과정 연결 알고리즘은 변경하지 않았다.

토큰은 JWT가 아닌 256비트 난수 불투명 토큰이다. DB에는 access/refresh/가입 티켓/로그인 시도 토큰의 SHA-256 해시만 저장한다. 서비스 토큰 서명 키를 별도로 요구하지 않는다. 제공자 토큰은 기존과 같이 RS256 서명·issuer·audience·exp·iat·nbf·azp·nonce를 검증한다. ID 토큰 원문과 이메일은 서비스 DB에 저장하지 않는다.

## API 경계

기준 경로는 `/api/v1`이다. 별도 비밀번호 로그인은 추가하지 않았다.

| 경로 | 인증 | 성공 |
| --- | --- | --- |
| `POST /auth/attempts` | 가입 전 공개. 게스트 승격 시 현재 게스트 Bearer 필수 | 201 로그인 시도·nonce |
| `POST /auth/social` | ID 토큰 + 로그인 시도. 게스트가 시작한 시도는 같은 게스트 세션 Bearer 필수 | 200 가입 티켓 또는 서비스 토큰 |
| `GET /auth/policy` | 공개 | 200 승인된 동의 메타데이터 |
| `POST /auth/signup` | 가입 티켓. 게스트 승격은 티켓에 묶인 같은 게스트 세션 Bearer 필수 | 201 회원·서비스 토큰 |
| `POST /auth/guest` | 공개. 기능 플래그·DB 사용 한도 적용 | 201 새 게스트·서비스 토큰 |
| `POST /auth/refresh` | body의 서비스 refresh token. Bearer 불필요 | 200 회전된 토큰 쌍 |
| `POST /auth/logout` | 서비스 access Bearer | 204, 현재 세션 폐기 |
| `GET /me` | 서비스 access Bearer | 200 현재 사용자 |
| `GET /connection` | 공개 | 200 연결·AI 설정 여부, 개인 데이터 없음 |
| `/subjects`, `/subjects/{id}/units`, `/units/{id}/concepts` 조회 | 공개 교육과정 | 기존 계약 |
| 그 외 개인 학습 API | 서비스 access Bearer | 기존 학습 계약 |

개인 API에는 `Authorization: Bearer <우리 서버 accessToken>`을 보낸다. Google/Kakao 원본 토큰, 사용자 UUID, `X-Study-Local`, `X-Study-Token`은 서비스 인증으로 사용할 수 없다. 잘못된 토큰에서 개발 사용자나 새 게스트로 자동 전환하지 않는다.

`integration` 모드에서는 기존 Host/IP/Origin 허용 목록도 유지한다. 공유 개발 키와 `X-Study-Local`은 `/api/v1` 접근 조건에서 제거했다. CORS는 `Authorization`을 허용한다. `LOCAL_STUDY_ENABLED`는 이제 로컬 `/dev/*` 진단만 제어하며 정상 회원·게스트 API를 끄지 않는다. `/dev` 개인 데이터 별칭에도 같은 서비스 인증이 필요하다. `/dev/auth`는 `AUTH_DEV_ROUTES_ENABLED=true`인 localhost에서만 유지한다. 진단 API의 `expectedNonce`는 정식 로그인에 사용하지 않는다.

## 소셜 가입과 로그인

1. `POST /auth/attempts`에 `{"provider":"GOOGLE"}` 또는 `KAKAO`를 보낸다. 게스트의 기록을 유지할 경우 이 단계부터 게스트 Bearer를 보낸다.

```json
{
  "loginAttemptToken": "ssl_<서버가 발급한 난수>",
  "nonce": "<서버가 발급한 nonce>",
  "expiresIn": 300,
  "expiresAt": "2026-11-11T03:05:00Z"
}
```

2. **이 nonce를 제공자의 인증 요청에 넣어 새 ID 토큰을 받는다.** 이전에 보관한 ID 토큰이나 Kakao access token을 보내지 않는다. `GOOGLE_CLIENT_IDS`, `KAKAO_CLIENT_IDS`에는 해당 경로의 실제 `aud` 값을 등록한다.
3. `POST /auth/social`에 아래 요청을 보낸다. `providerSubject`, `email`, `userId`, `expectedNonce`를 추가하면 400이다.

```json
{
  "provider": "GOOGLE",
  "idToken": "<새 제공자 ID 토큰>",
  "loginAttemptToken": "<1번 응답의 loginAttemptToken>"
}
```

4. 처음 인증한 계정은 다음 응답을 받는다. 로그인 시도는 소비되고 가입 티켓만 사용할 수 있다.

```json
{
  "needsSignup": true,
  "registrationToken": "ssu_<일회용 가입 티켓>",
  "registrationExpiresIn": 600,
  "registrationExpiresAt": "2026-11-11T03:10:00Z"
}
```

5. `GET /auth/policy`의 승인된 고지 URL을 가입 화면에 보여주고 사용자의 선택을 수집한다. `POST /auth/signup` 요청 예시는 다음과 같다. 아래 빈 배열은 서버가 실제로 빈 정책 배열을 명시한 격리 테스트에서만 유효하다. 실제 서비스에서는 정책 응답의 목적 코드·버전·필수 동의를 넣는다.

```json
{
  "registrationToken": "<가입 티켓>",
  "nickname": "공부하는 사람",
  "timezone": "Asia/Seoul",
  "consents": []
}
```

동의 원소 형식은 `{"purposeCode":"<승인된 코드>","noticeVersion":"<승인된 버전>","accepted":true}`다. 필수 동의 미확인, 다른 버전, 중복·미등록 항목은 거부한다. `user_consents`에는 SELF/VERIFIED 또는 REJECTED, 고지 버전, 서버 시각과 `SELF_ATTESTATION`을 저장한다. 이는 별도 연령·보호자 검증을 했다는 뜻이 아니며 `age_group`, `age_checked_at`을 임의로 채우지 않는다. 보호자 인증이 필요한 실제 정책은 이 자체 동의 방식만으로 대체할 수 없다.

가입 티켓은 1회만 사용할 수 있다. 같은 티켓의 동시 가입은 하나만 성공한다. 다른 티켓으로 같은 제공자 계정을 동시에 가입해도 제공자 단위 잠금과 기존 UNIQUE 제약으로 한 사용자만 생성한다. 기존 PENDING 제공자 계정은 해당 사용자 ID로 가입을 완료한다. 고정 개발 사용자와 기출 보관 사용자는 새 계정에 연결하지 않는다.

이미 가입을 완료한 계정은 4~5번 없이 `/auth/social`에서 다음 서비스 토큰 응답을 받는다. 가입 완료·게스트 생성·갱신에도 같은 형식을 사용한다.

```json
{
  "needsSignup": false,
  "accessToken": "ssa_<서비스 access token>",
  "refreshToken": "ssr_<서비스 refresh token>",
  "tokenType": "Bearer",
  "expiresIn": 900,
  "accessExpiresAt": "2026-11-11T03:15:00Z",
  "refreshExpiresIn": 2592000,
  "refreshExpiresAt": "2026-12-11T03:00:00Z",
  "user": {
    "userId": "<사용자 UUID>",
    "nickname": "공부하는 사람",
    "timezone": "Asia/Seoul",
    "status": "ACTIVE",
    "role": "LEARNER",
    "isGuest": false,
    "signupCompleted": true,
    "guestExpiresAt": null
  }
}
```

비활성·탈퇴 요청 계정에는 토큰을 발급하지 않는다. 사용자 상태·계정 만료·세션 폐기는 각 인증 요청에서 DB로 확인한다. `GET /me`는 위 `user` 객체를 반환한다.

### 제공자 SDK 연결 시 확인할 점

이 서버 저장소에는 Flutter 본앱의 소셜 SDK 호출 소스가 없으며, 기존 서버 입력은 두 제공자의 **OIDC ID 토큰**이었다. 이번 서버도 같은 토큰 종류를 유지한다. Kakao는 OIDC 설정을 켜고 `OAuthToken.idToken`을 사용해야 한다.

서버 nonce를 로그인 시도마다 전달할 수 있는 클라이언트 경로를 선택한다. Google `google_sign_in`의 `initialize(nonce: ...)`는 문서상 한 번만 호출해야 하므로, 매 로그인 때 초기화를 반복하는 코드를 만들면 안 된다. 현재 앱의 SDK·플랫폼에서 nonce를 매 시도 갱신할 수 없다면 PKCE/state/nonce를 처리하는 OIDC 로그인 경로로 연결해야 한다. 서버는 nonce가 없는 기존 캐시 ID 토큰을 허용하지 않는다. 리다이렉트나 authorization code 교환을 이 API가 자동 수행하지는 않는다.

참고: [Google OIDC](https://developers.google.com/identity/openid-connect/openid-connect), [google_sign_in 초기화 계약](https://pub.dev/documentation/google_sign_in/latest/google_sign_in/GoogleSignIn/initialize.html), [Kakao Flutter](https://developers.kakao.com/docs/ko/kakaologin/flutter), [Kakao ID 토큰·nonce](https://developers.kakao.com/docs/ko/kakaologin/utilize).

## 갱신과 로그아웃

`POST /auth/refresh` body: `{"refreshToken":"<서비스 refresh token>"}`.

- DB의 세션 행을 잠그고 이전 refresh token을 소비한 뒤 새 토큰 쌍을 발급한다. 갱신 전 access token도 사용할 수 없게 된다.
- 이미 소비한 refresh token을 다시 보내면 `401 REFRESH_TOKEN_REUSED`로 **그 세션 전체를 폐기**한다. 이 폐기는 오류 응답 전에 커밋된다.
- 동시에 여러 갱신을 보내면 하나가 성공하더라도 다른 재사용 요청이 세션을 폐기한다. 앱에서 갱신을 한 번으로 모아야 한다.
- refresh 응답을 받았는지 불확실한 네트워크 오류에서 같은 토큰을 무한 재전송하지 않는다. 필요하면 다시 로그인한다.
- 로그아웃은 현재 세션을 폐기하므로 access 만료 전에도 개인 API가 401이 된다. 다른 기기의 별도 세션은 유지한다.

## 게스트 체험과 승격

테스트 환경에서 `GUEST_LOGIN_ENABLED=true`를 켠 뒤 `POST /auth/guest`에 `{}` 또는 `{"timezone":"Asia/Seoul"}`를 보낸다. 매번 새 계정이 생성된다. `deviceId`, `isGuest`, `role`, `ownerId`로 계정을 정하지 않는다.

발급받은 토큰을 보존하면 앱을 다시 열어 같은 게스트로 접근·갱신할 수 있다. 앱 삭제, 토큰 분실, 새 게스트 생성 또는 7일 만료 뒤의 계정 복구는 보장하지 않는다. 로그인 실패 때 이 API를 자동 호출하지 않는다.

게스트도 파일 업로드 → 세션 생성 → 제출 → `/evaluate` → 전사/페이지 이미지 조회 → 학생 확인 → 평가 → 결과·기록 조회를 동일한 API로 사용한다. 타이머 기록은 제출 조건이 아니다. AI가 꺼져 있으면 503이며 결과를 성공으로 꾸미지 않는다.

게스트가 처음 소셜 가입을 완료할 때는 `/auth/attempts`, `/auth/social`, `/auth/signup` 모두 현재 게스트 Bearer를 보내야 한다. 티켓은 그 게스트와 **그 세션**에 묶인다. 승격은 같은 `users.id`로 이루어져 파일·세션·학습 기록을 그대로 유지한다. 기존 게스트 세션은 모두 폐기하고 회원 세션을 새로 발급한다.

이미 존재하는 회원으로 소셜 로그인하면 그 회원의 ID로 로그인하며 게스트 기록은 병합하지 않는다. 기존 게스트 계정·기록은 남고, 기존 게스트 토큰은 원래 만료 시점까지 접근할 수 있다. 앱은 회원 토큰을 저장하면서 화면·캐시를 회원 ID 기준으로 전환한다. 만료된 계정의 학습 데이터와 원본 파일은 자동 삭제하지 않는다.

사용 한도는 PostgreSQL 카운터를 원자적으로 갱신하므로 여러 API 프로세스가 같은 한도를 사용한다. 파일은 신규 업로드 수·바이트, AI는 신규 평가 요청 수를 UTC 날짜별로 계산한다. 같은 요청 ID의 정상 재시도는 중복 차감하지 않는다. 내부 전사→확인→평가 단계 전환도 같은 평가 요청에 포함된다. 워커의 기존 재시도·lease 한도는 유지한다.

## 계정별 학습 API

기존 `/api/v1/files`, `/sessions`, `/submissions`, `/history`, `/calendar`, `/statistics`의 본문 계약은 유지한다. 새 인증을 모든 호출에 적용한다. 원본 파일과 `/submissions/{id}/pages/{page}/image` 다운로드도 Bearer가 필요하다.

기존 localhost 별칭과 함께 다음 앱 경로도 제공한다.

- `POST /submissions/{id}/jobs`, `GET /jobs/{id}`, `POST /jobs/{id}/cancel`
- `GET /questions`, `GET /questions/{id}`
- `POST/GET /question-runs`, `GET /question-runs/{id}`, `POST /question-runs/{id}/answers`
- `GET /recalls`, `GET /recalls/{id}`, `POST /recalls/{id}/answers`, `GET /reviews`
- 기존 `/curriculum/*` 조회

회상·복습 생성/결과 저장 함수는 신뢰된 서버 모듈에 실제 owner를 명시해 호출한다. 공개 HTTP로 채점 결과를 임의 입력하는 API는 만들지 않았다. 공개 교육과정·문제은행은 공용이고, 풀이 회차·답안·회상·복습 기록은 개인 데이터다.

다른 계정의 file/session/submission/job을 사용한 조회·확인·평가·취소·답안 제출은 404로 응답한다. 생성 시에도 연결 대상의 소유자를 검사한다. JSON 본문에 owner/user/role 같은 미등록 필드를 추가하면 400이며, 조회 쿼리나 업로드 form의 owner 지정은 현재 사용자를 결정하는 데 사용하지 않는다. 요청 UUID·업로드 UUID·advisory lock과 결정적 ID 생성에 실제 owner가 포함된다.

`DEV_USER_ID`는 과거 SQL, 보존 상태를 읽는 `verify_local_study.py`, 역사적 fixture의 식별에만 남는다. HTTP·워커의 기본 owner는 제거했다. `import_prototype_json.py`도 `--owner-id`를 필수로 받는다.

## 상세 피드백 브랜치 통합 후

서버 통합본은 기존 011(문제 수집)·012(교육과정)·013(인증)을 유지하고, 상세 피드백을 `sql/015_detailed_feedback.sql`로 추가한다. 014는 별도 진행 중인 학습 연결 작업에 예약되어 있으며 015의 선행 조건은 013이다. 결과 API에도 015가 필요하다. 상세 피드백은 기본 비활성이고 점수·등급을 다시 계산하지 않는다. AI 하위 모듈은 상세 피드백 브랜치가 지정한 `5e75f501e8fb1cede974b7b6b9cd0c0086bd6d77`로 맞춘다.

## Flutter 담당자 변경 사항

`flutter_example/study_api.dart`는 새 서비스 인증 예시다. 화면 전체를 교체하는 코드는 포함하지 않는다.

1. `STUDY_DEV_TOKEN`, 공유 `X-Study-*` 헤더 의존성을 제거한다. `configure_flutter_dev.py`가 만드는 JSON에는 API 주소만 들어간다. 기존 `.env`의 개발 키를 지우거나 다른 비밀값을 덮어쓰지는 않는다.
2. 토큰 쌍을 플랫폼 보안 저장소에 함께 보관한다. 앱 시작 시 저장된 access/refresh를 `StudyApi` 생성자에 전달하고 `/me`로 현재 계정을 확인한다. 토큰을 dart-define, 앱 상수, 콘솔 로그에 넣지 않는다.
3. `onSessionChanged` 콜백에서 새 토큰 쌍을 저장하고 null이면 삭제한다. 사용자 ID가 바뀌면 파일·제출·페이지 이미지·기록 캐시와 화면 상태를 비운다.
4. 401이면 한 번의 refresh를 공유하고 원래 요청을 한 번만 재전송한다. 예시는 이를 구현했고 업로드 재시도도 같은 UUID/bytes를 유지한다. refresh도 401이면 로그인 화면으로 전환한다. 403·404·429는 자동 게스트 생성이나 무한 갱신으로 처리하지 않는다.
5. `needsSignup=true`이면 가입 티켓과 남은 유효기간을 메모리에 보관하고 정책·닉네임·동의 화면으로 분기한다. 가입 전에는 학습 API를 호출하지 않는다. 제공자 인증 nonce 연결은 Flutter 본앱에서 구현해야 한다.
6. 게스트 체험은 사용자가 선택했을 때 한 번 생성한다. 이미 게스트 토큰이 있으면 복원하며, 승격 시 새 토큰 쌍으로 교체한다.
7. 파일과 전사 페이지 이미지도 Bearer로 bytes를 받은 뒤 표시한다. Flutter Web에서는 예시의 `fileBytes`/`pageImage`와 `Image.memory`를 사용한다. URL만 익명 이미지 위젯에 넘기지 않는다.

```dart
final api = StudyApi(
  accessToken: restoredAccessToken,
  refreshToken: restoredRefreshToken,
  onSessionChanged: saveOrRemoveTokenPair,
);
// 사용자가 체험을 선택했을 때만:
final guest = await api.guestLogin();
final me = await api.me();
// 같은 api 인스턴스로 업로드·제출·전사·확인·평가·다운로드를 호출한다.
```

이 저장소에는 Flutter 앱 전체와 Dart/Flutter SDK가 없어 예시의 실제 플랫폼 빌드·보안 저장소·제공자 SDK UI는 이번 서버 테스트에 포함하지 않았다.

## 설정

기존 `.env`는 유지하고 `.env.example`의 새 항목만 추가한다.

| 항목 | 기본값 | 의미 |
| --- | --- | --- |
| `AUTH_ACCESS_SECONDS` | 900 | access 수명 |
| `AUTH_REFRESH_SECONDS` | 2592000 | 회원 세션 절대 수명 |
| `AUTH_GUEST_SECONDS` | 604800 | 게스트 계정·세션 절대 수명 |
| `AUTH_REGISTRATION_SECONDS` | 600 | 가입 티켓 수명 |
| `AUTH_ATTEMPT_SECONDS` | 300 | 소셜 로그인 시도 수명 |
| `AUTH_SIGNUP_CONSENTS_JSON` | 미설정 | 승인된 실제 동의 항목. 미설정 시 가입 503 |
| `GUEST_LOGIN_ENABLED` | false | 새 게스트 생성 허용 |
| `GUEST_CREATIONS_PER_HOUR_IP` / `_GLOBAL` | 10 / 1000 | UTC 시간별 생성 한도 |
| `GUEST_UPLOADS_PER_DAY` | 20 | 게스트별 신규 업로드 수 |
| `GUEST_UPLOAD_BYTES_PER_DAY` | 104857600 | 게스트별 신규 업로드 바이트 |
| `GUEST_AI_REQUESTS_PER_DAY` | 10 | 게스트별 신규 평가 접수 수 |
| `AUTH_ATTEMPTS_PER_HOUR_IP` / `_GLOBAL` | 60 / 1000 | UTC 시간별 로그인 시도 생성 한도 |

정책 JSON은 `purposeCode`, `noticeVersion`, `required`(boolean), `noticeUrl`(HTTPS)의 배열이다. 약관 문구나 버전은 이 구현에서 임의로 정하지 않았다. 테스트는 명시적 fixture 정책을 사용한다. 필수 동의가 없다고 실제로 확정된 격리 환경에서만 `[]`를 명시한다.

IP 한도는 실제 TCP peer 기준이다. 프록시 뒤에서는 여러 클라이언트가 같은 peer로 집계될 수 있으므로 한도를 환경에 맞춰 설정한다. 클라이언트가 보낸 `X-Forwarded-For`나 deviceId는 신뢰하지 않는다. HTTPS·제공자 앱 등록·AI 키·저장 경로는 기존 실행 설정을 따른다.

## 오류

응답 형식은 `{"errorCode":"...","message":"..."}`이며 인증 입력값을 오류에 반사하지 않는다.

| 상태 | 대표 코드 | 처리 |
| --- | --- | --- |
| 400 | `INVALID_REQUEST`, `INVALID_CONSENTS`, `CONSENT_VERSION_MISMATCH`, `REQUIRED_CONSENT_MISSING` | 요청·최신 가입 정책 확인 |
| 401 | `UNAUTHORIZED`, `SESSION_EXPIRED_OR_REVOKED`, `INVALID_REFRESH_TOKEN` | 갱신 또는 재로그인 |
| 401 | `REFRESH_TOKEN_REUSED` | 세션 폐기됨. 재로그인 |
| 401 | `INVALID_PROVIDER_TOKEN`, `LOGIN_ATTEMPT_INVALID`, `REGISTRATION_TOKEN_INVALID` | 새 제공자 인증부터 진행 |
| 401 | `GUEST_BINDING_REQUIRED`, `ACCOUNT_UNAVAILABLE` | 올바른 게스트 세션 또는 계정 상태 확인 |
| 403 | `GUEST_LOGIN_DISABLED` | 게스트 기능 비활성 |
| 403 | `NETWORK_NOT_ALLOWED`, `ORIGIN_NOT_ALLOWED` | 네트워크/CORS 허용 목록 확인 |
| 404 | `FILE_NOT_FOUND`, `SESSION_NOT_FOUND`, `SUBMISSION_NOT_FOUND`, `JOB_NOT_FOUND`, `RECALL_NOT_FOUND`, `RUN_NOT_FOUND` | 없는 자원과 타인 자원을 구별하지 않음 |
| 409 | `IDENTITY_ALREADY_REGISTERED`, `IDENTITY_ALREADY_LINKED` | 소셜 로그인 재진행. 계정 자동 병합 없음 |
| 429 | `USAGE_LIMIT_EXCEEDED` | 다음 UTC 한도 기간까지 대기 |
| 503 | `AUTH_CONFIG_REQUIRED`, `AUTH_PROVIDER_UNAVAILABLE`, `SIGNUP_POLICY_NOT_CONFIGURED` | 서버 설정·제공자 연결 확인 |

AI의 기존 작업 상태와 오류 계약은 유지한다. `/evaluate`는 AI 미설정 시 기존 503 오류를 반환한다.

## DB 적용과 운영 반영 순서

새 SQL은 **013_auth_account_isolation.sql**이다. 기존 011 기출 수집과 012 `question_mapping.qm_server_outbox`가 있는 스키마를 선행 조건으로 확인한다. 과거 SQL은 수정하지 않았다. 상세 첨삭용 미적용 변경이 다른 저장소에 있다면 번호와 내용을 별도로 대조하고 이 파일을 덮어쓰지 않는다.

1. 운영 반영은 별도 작업으로 수행한다. 먼저 현재 DB와 업로드 원본을 백업하고 실제 적용 번호를 확인한다.
2. 012까지 적용된 원본 서버 DB의 복원본에서 013을 한 번 검증한다. 013은 `users`를 확장하고 세션·refresh 이력·로그인 시도·가입 티켓·공유 한도 테이블 5개를 추가한다.
3. 관리자 또는 적절한 이관 역할로 013을 최초 한 번 적용한다. API 실행 시 자동 이관하지 않는다. 기존 UUID·개인 데이터·파일 경로와 고정 개발/보관 계정은 보존한다. 이미 ACTIVE이고 제공자 연결이 있는 사용자만 기존 가입 완료 회원으로 표시한다.
4. `study_rpg_app`으로 서버·워커를 실행한다. 신규 인증 DML의 필요한 컬럼만 허용한다. 사용자 role·연령 검증 필드 변경, 삭제·TRUNCATE·DDL 권한은 부여하지 않는다. 런타임 postgres 권한은 필요 없다.
5. 제공자 audience와 실제 동의 정책을 설정한다. 게스트는 테스트 환경에서만 명시적으로 켠다. Flutter 인증 호출·Bearer·갱신·캐시 전환을 연결한 뒤 재시작·배포를 별도 승인된 작업으로 진행한다.

001 최초 생성 SQL은 이 저장소에 없다. 테스트는 개인정보 없는 기반 구조 fixture와 **원본 003, 006~013 전체 SQL**을 새 PostgreSQL에 실행한다. 이것은 운영 DB 신규 설치기를 추가한 것이 아니다. 기존 서비스 신규 설치는 종전처럼 승인된 DB 백업·기반 스키마에서 시작해야 한다.

통합 프로토타입 저장소의 `server/`는 원본과 별도 사본이다. 이번 커밋의 변경 파일을 `server/`에 검토하여 반영하고, 같은 013 및 Flutter 인증 계약을 적용한다. 다른 저장소의 과거 `server/`를 원본에 덮어쓰거나 원본 DB를 다시 초기화하지 않는다. 이번 작업에서는 통합 저장소를 수정·배포하지 않았다.

## 만료 계정·세션 정리

```bash
# 기본은 조회만. 현재 .env가 가리키는 DB를 사용하므로 대상 환경을 먼저 확인한다.
.venv/bin/python manage_auth_sessions.py
# 명시적 실행: 만료 세션을 폐기. 사용자·학습 기록·파일 삭제 없음.
.venv/bin/python manage_auth_sessions.py --apply
# 30일 이상 지난 인증 메타데이터 정리 대상 조회. 날짜는 실제 보존 정책에 맞춰 선택.
.venv/bin/python manage_auth_sessions.py --purge-auth-before YYYY-MM-DD
# 위 대상의 실제 인증 이력 삭제는 --apply와 별도 DELETE 가능 유지관리 역할 필요.
```

기본 dry-run은 사용자별 상세 정보나 토큰 대신 대상 건수만 반환한다. 인증 이력 정리는 만료된 로그인 시도·가입 티켓·refresh 이력·폐기 세션만 대상으로 하고 최소 30일 보존을 강제한다. 일반 앱 역할은 삭제할 수 없다. 게스트 계정과 학습 데이터·원본 파일은 이 도구로도 삭제하지 않는다. 해당 데이터의 보존기간·삭제 정책을 정한 후 별도 대상 검토가 필요하다.

## 재현 검증

```bash
.venv/bin/python -m pip install -r requirements-dev.txt -r requirements-worker.txt
.venv/bin/python tests/run_account_isolation.py
# 신규 계정 테스트만:
.venv/bin/python tests/run_account_isolation.py --accounts-only
```

Linux/WSL의 로컬 PostgreSQL 바이너리가 필요하다. `PG_BINDIR`로 위치를 지정할 수 있다. 최종 작업 사본 검증은 이미 설치된 원본 가상환경의 Python을 읽어 실행했으며, 작업 사본에는 운영 .env나 업로드 파일을 복사하지 않았다. 별도 개발 환경을 만들 때는 README의 가상환경 생성·의존성 설치 절차를 따른다. runner는 `/tmp/study-auth-tests-*` 아래에서 새 PostgreSQL 클러스터와 UNIX 소켓·별도 저장소를 만들고 종료 후 정리한다. 기존 `.env`의 DB 접속값을 테스트에 사용하지 않으며, 운영 DB나 AWS 서비스에 연결하지 않는다. 실제 API는 관리자 대신 `study_rpg_app`으로 실행한다.

깨끗한 기반 설치, 기존 데이터 업그레이드·재적용 차단, 실제 RSA 서명 fixture, 회원 A/B·게스트 G1/G2, 동시 가입·갱신·업로드 한도, 전사·학생 확인·문항별 평가·이미지·통계·회상·복습·문제 풀이와 기존 회귀 테스트를 실행한다. AI 응답만 기존 mock을 사용하고 원본 바이트·PDF 렌더링·DB·HTTP·워커는 실제 구현을 통과한다. 실서비스 계정이나 유료 AI 호출은 하지 않는다.

최신 실제 실행 결과는 [AUTH_ACCOUNT_ISOLATION_TEST_RESULTS.txt](AUTH_ACCOUNT_ISOLATION_TEST_RESULTS.txt)에 남긴다. 실제 Google/Kakao 앱 등록·발급 토큰, Flutter 본앱 빌드, 유료 AI 품질·성능, 운영 DB 적용·AWS 배포는 별도 검증 대상이다.

최종 전체 실행은 **181개 통과, 실패·skip 0개**다. 그중 신규 계정·보안 검사는 33개다. 새 기반 구조의 전체 이관, 기존 행·UUID·원본 바이트 보존, 013 재적용 차단도 별도로 통과했다. 실행 중인 API 설명은 여전히 0.9.0이며 새 게스트 경로가 없어, 작업 브랜치 구현과 실제 운영 반영이 분리돼 있음을 확인했다.
