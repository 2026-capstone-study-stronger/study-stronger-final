# 공부해야 강해짐 · 최종 제출본

중앙대학교 캡스톤디자인 06분반 08팀. 손글씨 학습 산출물을 제출하면 AI가 풀이를 전사하고, 필요한 부분을 학생에게 확인한 뒤 평가·첨삭·복습으로 연결하는 학습 앱입니다.

**이 저장소는 팀원이 인계한 사용자 테스트 버전을 복원한 제출용 스냅샷입니다.** 각 개발 저장소의 최신 main을 섞은 버전이 아닙니다. 기준 커밋과 패치를 고정했으며, 앱 Android 소스 트리와 서버/AI 파일 해시를 대조했습니다. 이후 미병합 앱 작업을 임의로 추가하지 않았습니다.

## 바로 확인하기

- Android: [최종 제출 Releases](https://github.com/2026-capstone-study-stronger/study-stronger-final/releases)에서 APK를 받습니다. 제공되는 APK는 인계 소스로 새로 빌드한 `0.10.5+6` debug 테스트 빌드입니다. 팀이 배포했던 원본 APK와 동일한 바이너리라는 뜻은 아닙니다. 서명 키도 원본과 다를 수 있습니다.
- PC: 아래 Flutter 명령으로 실제 0.10 팀 서버에 연결합니다. 팀 서버의 가동·게스트 허용·AI 설정 상태에 따라 체험 가능 여부가 달라집니다. 서버용 AI 키를 앱에 넣지 않습니다.

```powershell
git clone https://github.com/2026-capstone-study-stronger/study-stronger-final.git
cd study-stronger-final/app
flutter pub get --enforce-lockfile
flutter run -d chrome --web-port 5173 -t lib/main_v010.dart --dart-define=API_BASE_URL=https://v010.15-134-69-148.sslip.io/api/v1
```

Flutter SDK는 **3.47.8**, Dart는 **3.13.7** 기준입니다. Chrome과 Flutter 설치가 필요합니다. Windows에서 플러그인 심볼릭 링크 안내가 나오면 Flutter가 안내한 개발자 모드 설정이 필요합니다. 서비스 진입점은 `lib/main_v010.dart`, 초대형 HTTPS 웹 진입점은 `lib/main_web_beta.dart`입니다. 교재 매핑을 켜려면 서버 제공 여부를 확인하고 `--dart-define=TEXTBOOK_MAPPING_ENABLED=true`를 추가합니다. 인계 APK의 빌드 인수에는 이 추가 플래그가 없으며 새 APK도 인계 인수를 따릅니다.

## 주요 흐름

게스트/계정 연결 → 과목·단원 선택 → 공부하기 또는 바로 풀이 올리기 → 사진·PDF 제출 → AI 전사 → 필요한 부분 확인 → 평가·문항별 첨삭 → 기록·복습.

PDF 페이지 선택, 사진 첨부, 오류 줄/사진 위치 확인, 개념별 피드백, 능동회상, 문제은행 및 과목별 Rating/랭킹을 포함합니다. 게스트/회원 권한과 서버 기능 설정에 따라 제공 범위가 다릅니다. 서버가 반환하는 잠정 평가·검토 필요 상태를 확정 점수로 바꾸지 않습니다.

## 폴더

| 경로 | 내용 |
|---|---|
| `app/` | 인계 패치 01 → 02를 적용한 Android 대응 Flutter 앱. 웹 진입점도 포함 |
| `server/api/` | `786ab32` + 03 패치의 API 소스 및 SQL |
| `server/worker/` | `a8714b3` + 04 패치의 실제 워커 소스 |
| `server/web_portal/` | `bfabb01`의 초대형 웹 인증 포털 및 해당 버전 의존 모듈 |
| `ai/` | `95666bc` + 05 패치의 전사·채점·첨삭·회상 모듈/스키마/개념 자료 |
| `config/` | 실제 비밀 값이 없는 실행 설정 예제 |
| `scripts/` | 소스 대조·검사·로컬 실행·APK 빌드 보조 스크립트 |
| `provenance/` | 원본 버전 인계서·패치·파일 해시·제외 내역 |

API·워커·포털은 실제 인계 기준 커밋이 서로 달라 별도 스냅샷으로 보존했습니다. 중복 모듈을 임의로 합치지 않았습니다. 서브모듈 포인터 대신 AI 실제 소스를 포함하므로 `git clone` 한 번으로 소스를 받습니다. 컴포넌트 내부 README·워크플로는 원본의 과거 기록이며, 최종 배치와 실행 안내는 이 루트 README와 아래 문서를 우선합니다.

- [정확한 버전·APK 출처](docs/VERSIONS.md)
- [검증 결과와 미확인 범위](docs/VERIFICATION.md)
- [로컬 서버·DB 준비와 실행](docs/LOCAL_SERVER.md)
- [소스 포함/제외 기준](docs/CONTENTS.md)

## 검사와 재빌드

```powershell
python scripts/verify_snapshot.py
cd app
flutter analyze
flutter test --concurrency=2
```

APK 재빌드: 프로젝트 루트에서 `powershell -ExecutionPolicy Bypass -File scripts/build_apk.ps1`. 이 옵션은 해당 스크립트 프로세스에만 적용하며 PC의 영구 실행 정책을 바꾸지 않습니다. Android SDK·JDK 등 Flutter Android 빌드 환경이 필요합니다.

서버 오프라인 검사는 컴포넌트 의존성을 설치한 환경에서 `server/api` 또는 `server/worker`로 이동해 `python ../../scripts/test_backend.py`로 실행합니다. DB가 필요한 검사는 원본의 명시적 테스트 DB 설정이 없으면 건너뜁니다. 실제 운영 DB에 테스트 DSN을 지정하지 마세요.

이 저장소는 실제 사용자 DB·API 키·로그인 토큰·서명 개인키·기출 원본 PDF/이미지를 포함하지 않습니다. API·워커를 로컬에서 실행하려면 기존 명세에 맞는 PostgreSQL 스키마와 설정이 별도로 필요합니다. `AI_MOCK=1`은 고정 예시 응답이며 실제 AI 성능으로 해석하지 않습니다.
