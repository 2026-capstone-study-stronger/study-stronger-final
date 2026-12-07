# 현재 팀 서버 접속 안내

확인: 2026-11-13 (한국 시간). 재부팅 후 공인 IPv4는 `15.134.69.148`이다.

| 환경 | API_BASE_URL | 인증 | DB / AI |
| --- | --- | --- | --- |
| 운영 0.9 | `https://15-134-69-148.sslip.io/api/v1` | 기존 팀 개발 키와 `X-Study-Local: 1` | `study_rpg`, 내부 5432 / AI 활성 |
| 테스트 0.10 | `https://v010.15-134-69-148.sslip.io/api/v1` | 게스트 발급 후 서비스 Bearer 토큰 | `study_rpg_v010`, 내부 5433 / AI 비활성 |

운영 확인: https://15-134-69-148.sslip.io/health · API 문서: https://15-134-69-148.sslip.io/docs

테스트 확인: https://v010.15-134-69-148.sslip.io/health · API 문서: https://v010.15-134-69-148.sslip.io/docs

두 DB의 접속 호스트는 계속 서버 내부 `127.0.0.1`이다. 외부 API 주소를 DB_HOST에 넣거나 DB 포트를 공개할 필요는 없다. 운영 계정·업로드와 테스트 계정·업로드는 분리돼 있다.

## Flutter 0.10 게스트 테스트

사용할 앱 소스는 `study-stronger-prototype`의 `codex/flutter-v010-guest-20261113` 브랜치, 실행 폴더는 `app/`이다. 일반 main 또는 B3 소스를 사용 중이라면 주소만 바꾸는 것으로 게스트 진입점이 추가되지는 않는다. 기존 0.9 앱 실행도 유지한다.

Windows PowerShell에서 Flutter SDK를 `%USERPROFILE%\develop\flutter`에 설치한 경우:

```powershell
$env:Path = "$env:USERPROFILE\develop\flutter\bin;$env:Path"
Set-Location "$env:USERPROFILE\StudyStongerV010\app"
flutter run -d chrome -t lib/main_v010.dart --web-port 5173 --dart-define=API_BASE_URL=https://v010.15-134-69-148.sslip.io/api/v1
```

기존 Flutter 실행은 `q`로 종료한 뒤 다시 시작한다. API_BASE_URL은 빌드 시 정해지므로 Chrome 새로고침이나 hot reload만으로 바뀌지 않는다. Chrome Origin `http://localhost:5173`, `http://127.0.0.1:5173`을 허용한다.

`POST /api/v1/auth/guest`에서 받은 `accessToken`을 개인 API의 `Authorization: Bearer <accessToken>`에 넣는다. `POST /auth/refresh`에는 JSON `refreshToken`을 보낸다. 위 API_BASE_URL을 쓰는 클라이언트는 경로에 `/api/v1`을 중복해서 붙이지 않는다. 토큰·서버 .env·SSH 개인키를 GitHub에 넣지 않는다.

## 확인된 범위와 제한

- 새 HTTPS 주소에서 연결 200, 게스트 생성 201, 본인 정보·토큰 갱신 200, 로그아웃 204, 종료된 토큰 401을 확인했다.
- 새 게스트의 세션·파일·제출 목록은 비어 있고, 다른 계정의 실제 존재하는 합성 제출·전사·결과·파일·원본 요청은 모두 404로 차단됐다.
- 운영 DB 72개 테이블/564개 열, 테스트 DB 95개 테이블/753개 열을 읽기 전용으로 검사했다. 이전 IP·호스트가 저장된 행과 PostgreSQL 설정은 0건이다. 이번 주소 변경에 DB 데이터 이관·스키마 변경은 없다.
- 테스트 서버는 업로드·기록·계정 분리 확인용이다. AI 채점·상세 첨삭 생성은 비활성, Google/Kakao 실제 앱 로그인은 후속이다. 이번 주소 확인의 실제 AI 호출은 0건이다.
- 운영 실행 서버는 `993d587` + AI `bce000b`, 테스트 소스는 `f1932aa`다. GitHub의 최신 소스와 각 환경의 실행 버전을 구분한다. 이번 작업은 접속 설정·안내 갱신이며 인증 기능을 운영 0.9에 추가 배포하지 않는다.

과거 배포·검증 보고서와 백업에는 당시 주소가 남아 있을 수 있다. 현재 연결에는 이 문서의 주소를 사용한다. sslip.io 주소는 공인 IP에 묶여 있어 공인 IP가 다시 바뀌면 함께 갱신해야 한다.
