# Flutter 통합 개발 접속 검증 0.8.1

2026-10-26 기준. 전체 발견 90개 중 74개 통과, 기존 별도 환경 검사 16개 미실행.

- 신규 네트워크/CORS/설정 검사 16개 통과.
- 기존 local 모드에서 loopback·같은 Origin·개발 헤더 검사가 유지됨을 확인.
- integration 모드에서 허용 Host, TCP 접속 IP, 정확한 Origin, 개발 키를 검사함을 확인.
- 토큰 없는 OPTIONS 사전 요청은 허용 조건을 검사하며, 실제 요청의 키 누락과 잘못된 키는 거부함을 확인.
- 허용한 Web Origin에서 성공 응답과 401 오류 응답을 모두 읽을 수 있도록 CORS 헤더가 붙는지 확인.
- X-Forwarded-For로 허용 접속 IP를 위조할 수 없음과 프록시 Host 및 HTTPS Origin 대응을 확인.
- 잘못된 설정이 DB 접근 전에 차단되고 키가 오류 응답에 반영되지 않음을 확인.
- 기존 .env의 DB 비밀번호와 Google 설정을 보존하고 백업하며, Dart 설정 파일에 같은 개발 키를 기록함을 확인. 테스트용 임시 .env만 사용함.
- 실제 SQL DB를 사용하는 신규 흐름 검사 1개 통과: 키를 붙인 v1 과목 조회 → 세션 생성과 시작 → 128KiB보다 큰 PNG 업로드 → 파일 목록·상세·내용 → 산출물 제출 → 타이머 종료 → 기록·캘린더·통계 조회.
- v1 contentUrl이 v1 경로를 반환하고, 업로드 body 한도와 JSON body 한도가 구분됨을 확인. 길이 없는 스트리밍 요청의 상한 검사도 포함.
- 기존 인증·교육과정·007/008 저장 계약과 SQL 회귀 검사를 함께 실행.

실제 Uvicorn 프로세스를 127.0.0.1:18080에 실행해 HTTP TCP 연결, CORS 사전 요청, 실제 응답, 잘못된 키·Host 차단, 프록시 형태 Host 전달을 추가 확인했다. 이 확인은 /api/v1/connection을 사용하며 DB나 AI를 호출하지 않는다.

SQL 검증은 격리 PGlite PostgreSQL 엔진과 psycopg를 사용했다. 역할을 전환하는 순차 연결 검사이므로 네이티브 PostgreSQL의 동시성·부하 검증을 대체하지 않는다. 기존 006의 별도 환경 검사 16개는 이번 실행에서도 비활성화했다.

실제 AWS 계정에 접속하거나 Lightsail을 생성하지 않았으며 사용자 PC의 DB와 설정도 변경하지 않았다. Caddy 및 systemd 파일은 배포 템플릿이고 실제 서버 적용 검증은 남아 있다. Dart/Flutter SDK가 없는 환경이므로 제공 Dart 예시는 컴파일·실기기 검증하지 않았다. 실제 AI 워커와 다중 사용자 인증도 후속 연결 대상이다.

직접 검사할 경우 실제 사용자 DB 대신 별도 테스트 DB를 사용한다. 네트워크·설정 검사만 실행하는 명령은 다음과 같다.

```bash
python -m unittest discover -s tests -p test_integration_access.py -v
```
