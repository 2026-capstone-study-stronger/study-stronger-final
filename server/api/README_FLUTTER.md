# Flutter 서버 연결과 계정별 로그인

서버 0.10.0은 공유 개발 키 대신 서비스 로그인 세션을 사용합니다. [회원가입·게스트·계정 분리 API 인계](docs/AUTH_ACCOUNT_ISOLATION_HANDOFF.md)에 최종 경로, 요청·응답, 오류와 마이그레이션 순서가 있습니다.

**UI 담당자는 [화면 설계·API 연동 인계](docs/FLUTTER_AUTH_UI_API_HANDOFF.md)부터 확인하세요.** 화면별 입력·버튼·상태, 가입/게스트/승격 분기, JSON 예시, 오류 처리와 실기기 확인표를 담았습니다. [최신 OpenAPI JSON](docs/api/STUDY_API_V1.openapi.json)은 Postman 등에 가져올 수 있습니다. 실제 테스트 서버에 0.10.0 코드·013·015가 반영돼야 새 인증 API를 호출할 수 있습니다.

## 먼저 준비할 것

기존 `.env`, DB, 업로드 원본을 보존합니다. 서버 DB는 012까지의 기존 변경 이후 013을 적용한 상태여야 합니다. 앱 실행은 `study_rpg_app`을 사용합니다. 소셜 로그인에는 실제 Google/Kakao audience 설정과 서버 nonce에 연결한 OIDC ID 토큰이 필요합니다. 게스트 테스트는 서버의 `GUEST_LOGIN_ENABLED=true`를 명시적으로 켭니다.

승인된 실제 서비스 동의 항목은 `AUTH_SIGNUP_CONSENTS_JSON`에 설정합니다. 미설정 시 가입은 503입니다. 격리 테스트에서만 빈 정책 배열을 명시할 수 있으며 실제 약관을 예제 값으로 대체하지 않습니다.

## API 주소와 CORS

```bash
# 에뮬레이터 예시. 스크립트 실행은 선택 사항이며 실제 .env를 백업합니다.
.venv/bin/python configure_flutter_dev.py --api-base-url http://10.0.2.2:8000/api/v1
# 같은 PC의 Web/Desktop:
.venv/bin/python configure_flutter_dev.py --api-base-url http://127.0.0.1:8000/api/v1
```

생성된 `flutter_dev.json`에는 `API_BASE_URL`만 들어갑니다. 로그인 토큰을 dart-define에 넣지 않습니다. 이전의 `STUDY_DEV_TOKEN`, `X-Study-Token`, `X-Study-Local`로는 개인 API에 접근할 수 없습니다.

`integration` 모드는 기존 Host/IP/Origin 허용 목록을 검사하고 `Authorization` CORS 헤더를 허용합니다. 다른 기기는 `--client <실제 기기 IP>`를, 다른 Web 주소는 `--origin <정확한 origin>`을 추가합니다. 네트워크 주소가 바뀌어도 각 사용자의 서비스 토큰은 필요합니다. `GET /api/v1/connection`은 공개 연결 진단이며 로그인 성공 여부를 뜻하지 않습니다.

## Flutter 코드 연결

1. `flutter_example/study_api.dart`를 앱에 반영하고 `http` 의존성을 준비합니다.
2. 앱 시작 시 보안 저장소의 access/refresh를 생성자에 전달합니다. `onSessionChanged`에서 두 토큰을 함께 교체·삭제합니다.
3. 회원은 `loginAttempt` → 제공자 nonce 인증 → `socialLogin`을 진행합니다. `needsSignup`이면 고지·닉네임·동의 화면을 보여주고 `signup`으로 완료합니다.
4. 체험 버튼은 `guestLogin`을 호출합니다. 이후 앱을 열 때마다 새 게스트를 만들지 말고 저장된 토큰을 복원합니다. 게스트 승격도 같은 API 인스턴스에서 진행합니다.
5. 예시는 만료 시 갱신을 한 번으로 모으고 원래 요청을 한 번 재전송합니다. refresh 재사용은 세션 전체를 폐기하므로 여러 곳에서 별도 갱신하지 않습니다.
6. 사용자 ID가 바뀌면 화면·파일·이미지·기록 캐시를 비웁니다. 파일·전사 이미지에도 Bearer를 보내고 Web은 bytes를 받아 `Image.memory`로 표시합니다.

```dart
final api = StudyApi(
  accessToken: restoredAccessToken,
  refreshToken: restoredRefreshToken,
  onSessionChanged: saveOrRemoveTokenPair,
);
final me = await api.me();
// 체험을 새로 선택한 경우에만 await api.guestLogin();
// 업로드 → 세션 → 제출 → evaluate → transcription → confirmTranscription → result
```

각 생성 요청에는 UUID를 만들고 재시도에서는 같은 UUID와 내용을 유지합니다. 타이머 시작 없이도 세션을 만든 후 제출할 수 있습니다. AI 평가 성공 여부는 서버의 AI 설정과 실제 응답에 따릅니다.

교재에 적힌 쪽수로 제출 범위를 고를 때는 [교재 쪽수 매핑 API와 Flutter 예시](docs/PDF_PAGE_MAPPING.md)를 사용합니다. PDF의 첫 페이지가 책 1쪽이라고 가정하지 않습니다.

Google/Kakao SDK 호출, nonce가 바뀌는 로그인 경로, 고지 화면과 플랫폼 보안 저장소는 Flutter 본앱에서 연결해야 합니다. 이 저장소에는 본앱과 Dart/Flutter 실행 환경이 없어 해당 플랫폼 빌드는 실행하지 않았습니다. 구체적인 SDK 제약은 인계 문서의 제공자 항목을 확인합니다.

## 로컬 진단 화면

`LOCAL_STUDY_ENABLED=true`일 때 localhost의 `/dev/study`를 사용할 수 있습니다. 서비스 access token을 입력하거나 허용된 게스트를 생성해 본인의 파일·타이머·PDF 제출을 확인합니다. 이 화면은 토큰을 탭 메모리에만 보관하므로 새로고침 후 토큰을 다시 입력하거나 새 게스트가 필요합니다. 전체 전사·확인·평가 체험은 `/api/v1` 계약을 사용합니다.

## 검증과 운영 반영

```bash
.venv/bin/python tests/run_account_isolation.py
```

새 임시 PostgreSQL에서 회원·게스트 격리와 전사·평가 흐름을 검증합니다. 실제 운영 DB·AWS 배포와 Flutter 본앱 반영은 별도 작업이며 이번 구현에서 자동 실행하지 않습니다. 기존 배포 예시는 `deploy/lightsail/`에 유지했습니다.
