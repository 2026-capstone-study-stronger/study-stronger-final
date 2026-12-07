# 제출본 검증

2026-12-08에 인계 ZIP의 소스를 별도 폴더에 복원해 검사했습니다. 기존 개발 폴더나 운영 서버 코드를 최종본으로 덮어쓰지 않았습니다.

| 항목 | 실제 확인 결과 |
|---|---|
| 버전 복원 | 웹/Android 앱 트리 및 서버·AI 파일 해시 22개 대조 일치 |
| 포함 원본 파일 | 1,688개 SHA-256 및 Git blob 식별자 일치. `python scripts/verify_snapshot.py`로 재검사 가능 |
| Flutter | 3.47.8 / Dart 3.13.7, 잠금 의존성 복원, 정적 분석 이슈 0 |
| 앱 자동 검사 | 351개 통과, 기존 실서버 opt-in 5개 제외 |
| 웹 | 서비스 진입점과 `/app/` 초대형 진입점 release 빌드 성공 |
| API 오프라인 검사 | 215개 통과 / 219개 제외 (전체 434개) |
| 워커 오프라인 검사 | 204개 통과 / 211개 제외 (전체 415개) |
| AI | 스키마·등급·최종 답 선택·mock 파이프라인·어댑터·전사 동시성·480개 회상 문항·서술형 평가 등 8개 검사 명령 성공 |
| 포털 | 소스 문법 검사, DB 의존 원본 테스트 9개는 미실행 |
| 팀 서버 | 공개 connection GET이 HTTP 200 / API 0.10.0 / AI 가능 상태를 반환. 이 확인만으로 새 최종본의 전체 서버 연동을 검증했다고 주장하지 않음 |
| APK | 0.10.5+6 debug 빌드 성공. 패키지 ID·버전·ZIP CRC·서명 검증 완료. 체크섬은 `provenance/APK_BUILD.json` 및 Releases 참조 |

기계 판독용 결과는 [verification.json](../provenance/verification.json), 검증 환경 Python 패키지는 [python-verified-packages.txt](../provenance/python-verified-packages.txt)를 확인합니다. 실제 배포 서버의 패키지 버전이라고 표현하지 않습니다.

## 제외/미확인 범위

- Windows 로컬에는 사용 가능한 격리 PostgreSQL이 없어 DB가 필요한 원본 검사들은 건너뛰었습니다. Docker daemon도 실행되지 않은 상태였습니다. 실제 사용자 DB를 검사 대상으로 대체하지 않았습니다.
- Windows에 `os.killpg`가 없어 Linux/POSIX 프로세스 종료 검사 1건을 실행 보조 스크립트에서 명시적으로 제외했습니다. Tesseract가 없어 로컬 OCR 검사 1건도 원본 조건에 따라 제외했습니다. Linux CI는 POSIX 검사를 제외하지 않습니다.
- 초기 패키징 검사에서 원본 테스트가 읽는 중첩 `.github` 참조 파일의 누락을 발견해 원본 바이트를 복원한 뒤 API/워커 검사를 다시 통과시켰습니다. 실행 소스는 바꾸지 않았습니다.
- Windows Flutter pub get은 플러그인 심볼릭 링크 안내로 종료 코드 1을 냈으나 의존성 복원 뒤 정적 분석·전체 검사·두 웹 빌드가 통과했습니다. 일반 사용자 설치에서는 안내된 Flutter/Windows 설정을 준비해야 합니다.
- 이번 포장 작업에서는 유료 AI 재호출, 실제 휴대전화 설치, 운영 DB 변경, 새 서버 배포를 수행하지 않았습니다. 이전 사용자 테스트 결과는 인계 버전의 출처이며 이번 검사 실적으로 합산하지 않습니다.
- 실제 팀 배포 APK를 받지 못했습니다. 새 APK가 완성되면 동일 소스에서 재빌드한 테스트 배포물로 표시하며 원본 바이너리와 동일하다고 주장하지 않습니다.

## Linux CI

[최종 저장소 자동 검사](https://github.com/2026-capstone-study-stronger/study-stronger-final/actions/runs/47870848933)에서 **app·backend 두 job 모두 성공**했습니다. 소스 대조, Linux API·워커 오프라인 검사, AI 검사, Flutter 분석·전체 회귀·웹 빌드가 포함됩니다. Linux의 원본 POSIX 검사도 실행됐습니다.
