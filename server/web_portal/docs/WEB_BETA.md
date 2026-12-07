# 초대 전용 웹 테스트

신규 참가자는 운영자가 발급한 초대 코드로 아이디, 닉네임, 비밀번호를 등록한다. 다음 접속부터는 아이디와 비밀번호로 로그인한다. 학습 화면은 `study-stronger-app`의 `lib/main_web_beta.dart`에서 빌드한다.

## 배포 구성

- Caddy의 웹 테스트 전용 호스트가 로그인 화면을 제공한다. `/app/`과 학습 API는 활성 웹 세션이 있을 때 열린다. 회상 문제은행은 테스트의 기존 `8012` API를, 다른 학습 기능은 기존 `8010` API를 이용한다.
- `study-web-beta.service`는 loopback `8013`에서 동작한다. `/opt/study-web-beta/current`에 서버 코드를, `/var/www/study-web-beta/current`에 검사를 통과한 Flutter `invite-web-beta` 빌드를 둔다. `deploy/lightsail/web-beta/Caddyfile`을 기존 설정에 import하고 `caddy validate` 후 reload한다.
- SQL `020_web_beta.sql`은 PostgreSQL 관리자 권한으로 `study_rpg_v010`에 적용한다. 배포 전 현재 DB 이름과 접속 포트를 확인한다. 기존 테스트 계정, 학습 데이터와 테이블은 그대로 유지된다.
- 서비스의 `/etc/study-web-beta/runtime.env`에 `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `WEB_BETA_ORIGIN`을 둔다. Origin에는 `https://`와 호스트만 넣는다. `/etc/study-web-beta/session-key`에 무작위 32바이트를 64자리 16진수로 저장한다. 두 파일은 root만 읽을 수 있게 하고, 세션 키는 systemd `LoadCredential`에서 전달한다.

## 참가자 관리

테스트 DB 관리자 연결로 아래 명령을 실행한다. 초대 코드는 발급 시 표준 출력에서 한 번 제공된다. 참가자 한 명당 코드 하나를 별도 채널로 전달한다. 기본 유효기간은 168시간이며 `--hours`로 조정할 수 있다.

```bash
python manage_web_beta.py issue-invite
python manage_web_beta.py list-invites
python manage_web_beta.py revoke-invite INVITE_UUID
python manage_web_beta.py disable-account USERNAME
```

가입과 코드 사용 처리는 한 트랜잭션에서 커밋한다. 비밀번호는 Argon2id로, 초대 코드와 서비스 세션 토큰은 해시로 보관한다. 로그인·가입 시도 한도는 DB에서 공유한다. 브라우저에는 8시간 유효한 `Secure`, `HttpOnly`, `SameSite=Strict` 쿠키를 발급하고, 쓰기 요청은 동일 Origin을 검사한다. 계정 비활성화는 해당 계정의 세션도 폐기한다.

## 검증과 복구

`python tests/run_account_isolation.py --web-beta-only --report /tmp/web-beta-checks.txt`로 임시 PostgreSQL의 가입·로그인·초대 코드 경쟁·Origin·개인 기록 분리를 검사한다. GitHub의 서버 **Invite-only web checks**와 앱 **Flutter regression**이 통과한 커밋을 테스트 환경에 배포한다.

공개 접속을 중단하려면 해당 Caddy import를 제거하고 설정 검사 후 reload한 뒤 `study-web-beta.service`를 중지한다. 테스트 계정과 기록을 보존하려면 DB 이관은 유지한다.
