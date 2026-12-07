# 회원가입·서비스 로그인·계정 분리

서버 0.10.0부터 Google/Kakao ID 토큰 검증을 서비스 회원가입과 자체 로그인 세션에 연결합니다. 회원·게스트는 각자 독립적인 사용자 ID를 사용하고 모든 개인 학습 API에 서비스 Bearer 토큰을 보냅니다.

구현 API, JSON 예시, 가입 동의 정책, 게스트 승격, 토큰 갱신·폐기, Flutter 수정과 DB 적용 순서는 [계정 분리 인계 문서](docs/AUTH_ACCOUNT_ISOLATION_HANDOFF.md)를 기준으로 합니다.

기존 012까지 적용된 DB에는 `sql/013_auth_account_isolation.sql`을 별도 이관 역할로 최초 한 번 적용해야 합니다. 실행 중 자동으로 스키마를 바꾸지 않습니다. `.env`는 유지하고 `.env.example`의 새 설정만 추가합니다. 실제 승인된 동의 메타데이터를 설정하지 않으면 가입은 503으로 차단됩니다. 게스트 생성은 기본적으로 꺼져 있습니다.

`/dev/auth/verify`는 여전히 토큰 진단일 뿐 회원이나 서비스 세션을 생성하지 않습니다. `AUTH_DEV_ROUTES_ENABLED=true`인 localhost에서만 사용합니다. 이 진단에 제출하는 `expectedNonce`를 정식 로그인에 재사용하지 않습니다.

전체 검증은 기존 DB에 연결하지 않고 새 임시 PostgreSQL과 별도 저장소에서 실행합니다.

```bash
.venv/bin/python -m pip install -r requirements-dev.txt -r requirements-worker.txt
.venv/bin/python tests/run_account_isolation.py
```

실제 결과는 [검증 로그](docs/AUTH_ACCOUNT_ISOLATION_TEST_RESULTS.txt)를 확인합니다. 실제 제공자 앱·Flutter SDK 연동과 운영 반영은 별도입니다.
