# 팀원 서버 접속

0.9 운영 개발 키용 안내다. 0.10 게스트 앱은 [현재 접속 안내](../../docs/CURRENT_SERVER_ACCESS.md)를 사용한다.

현재 공개 주소는 `15-134-69-148.sslip.io`다. 이 주소는 서버의 현재 공개 IPv4 `15.134.69.148`을 사용한다.

- 서버 확인: https://15-134-69-148.sslip.io/health
- API 문서: https://15-134-69-148.sslip.io/docs
- 앱의 API 기본 주소: `https://15-134-69-148.sslip.io/api/v1`

서버 확인 주소에서 `status: ok`가 나오면 연결된 것이다. 팀원은 SSH 터널 없이 HTTPS로 접속한다.

## Flutter에서 접속

서버 루트의 비공개 `flutter_dev.json`을 팀원에게 전달한다. 이 파일에는 새 API 주소와 기존 팀 개발용 접속 키가 있다. 서버 `.env`나 SSH 개인키를 전달할 필요는 없다. 접속 키가 들어 있는 이 파일은 Flutter 저장소에서도 Git에 넣지 않는다.

Flutter 프로젝트 루트에 파일을 놓고 실행한다.

```bash
flutter run --dart-define-from-file=flutter_dev.json
```

Flutter Web은 허용된 개발 포트로 실행한다.

```bash
flutter run -d chrome --web-port 5173 --dart-define-from-file=flutter_dev.json
```

`flutter_example/study_api.dart`의 클라이언트는 위 설정을 읽고 필요한 헤더를 자동으로 보낸다. 먼저 `checkConnection()`과 `subjects()`로 연결을 확인한다.

## API 문서와 Postman

API 문서에서 **Authorize**를 누르고 `IntegrationDevelopmentKey`에 `flutter_dev.json`의 `STUDY_DEV_TOKEN` 값을 입력한다. 요청의 `x-study-local` 값은 `1`로 둔다. 접속 키 앞에 `Bearer`를 붙이지 않는다.

직접 요청하는 클라이언트는 다음 두 헤더를 사용한다.

```text
X-Study-Local: 1
X-Study-Token: flutter_dev.json의 STUDY_DEV_TOKEN 값
```

`GET /api/v1/connection`이 `status: ok`를 반환하면 개발 접속 설정이 맞는 것이다. 헤더 없이 API 주소를 브라우저에서 열면 `401 DEV_TOKEN_REQUIRED`가 나오는 것이 정상이다.

## 현재 사용 범위

팀원 요청은 공통 개발 사용자의 학습 기록을 공유한다. 정식 사용자별 로그인을 연결한 상태는 아니다. 운영 AI 키와 워커는 설정돼 있다. 별도 0.10 테스트는 AI를 비활성으로 유지하며 [현재 접속 안내](../../docs/CURRENT_SERVER_ACCESS.md)를 따른다.

## 서버 설정

Lightsail IPv4 방화벽은 HTTP TCP 80과 HTTPS TCP 443을 `0.0.0.0/0`에 허용한다. Caddy가 공인 인증서를 발급·갱신하고 HTTP를 HTTPS로 전환한다. API와 PostgreSQL은 서버 내부의 `127.0.0.1:8000`, `127.0.0.1:5432`에서 실행한다. `/dev/*` 경로는 공개하지 않는다.

현재 적용 파일은 `/etc/caddy/Caddyfile`이며 운영·0.10 테스트를 함께 포함한다. 전체 구성은 `deploy/lightsail/v010/Caddyfile.team`, 운영 전용 구성은 `deploy/lightsail/Caddyfile.team`을 참고한다. 공개 IPv4가 변경되면 무료 주소와 Caddy 설정, 서버 허용 Host, Flutter 접속 파일을 함께 갱신해야 한다.
