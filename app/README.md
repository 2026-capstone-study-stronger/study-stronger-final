## 11/26 공유 버전: PDF 페이지 선택·부분 결과·첨삭 보완

공유 브랜치 `codex/pdf-feedback-20261126`는 채점 중 완료 문항 우선 확인, 제외 문항 안내, 보완 권장 색 구분, 서버의 검산된 다른 풀이 펼치기를 추가합니다. 새 필드가 없으면 기존 흐름을 유지합니다. 새로운 AI 응답의 실서버 종단 확인과 APK 갱신은 별도입니다. main 병합 전에는 아래 브랜치로 실행하세요.

```powershell
git clone --branch codex/pdf-feedback-20261126 https://github.com/2026-capstone-study-stronger/study-stronger-app.git
cd study-stronger-app
flutter pub get --enforce-lockfile
flutter run -d chrome --web-port 5173 -t lib/main_v010.dart --dart-define-from-file=config/v010.example.json
```

기존 체크아웃은 로컬 변경을 보존한 뒤 `git fetch origin`, `git switch codex/pdf-feedback-20261126`, `git pull --ff-only` 순서로 갱신합니다. 공개 0.10 테스트 서버의 게스트 인증을 사용하며 개인 토큰·Claude 키를 앱에 넣지 않습니다.

PDF 선택은 **확인한 Figma 시안을 실제 제출·첨부 교체에 적용**했습니다. PDF 번호 입력, 가로 썸네일 선택, 선택 모아보기, PDF 페이지 바로 이동과 실제 서버 추출을 연결했습니다. 원본은 최대 400페이지·10MB, 첨부 결과는 사진 포함 20페이지입니다. 시작·끝은 책에 인쇄된 번호 입력 UI이며 **팀원의 책 번호 → PDF 대응 계약 연결이 남아 있습니다**. 숫자를 PDF 순서로 임의 해석하지 않습니다.

검증: 전체 검사 **311개 통과 / 기존 실서버 opt-in 5개 제외**, 정적 분석 이슈 0, 일반 Chrome release 웹 빌드 성공. 별도 합성 PDF 실서버 검사에서 2·7·11페이지 및 384~400페이지를 추출해 3·17페이지를 확인했습니다. 이 검사는 학습 제출·AI 채점을 호출하지 않습니다. main 병합·새 APK·서버 배포는 이번 소스 공유와 별도입니다.

PDF 확인: 0.10으로 실행 → 게스트 → 풀이 올리기 → 과목·단원 선택 → 사진·PDF 추가 → 여러 페이지 PDF 선택. 번호 입력/개별 선택 후 첨부하면 추출한 PDF만 기존 제출 목록에 추가됩니다. 취소·실패하면 기존 제목/첨부를 유지합니다. 외부 삼성노트 공유 수신은 이번에 추가하지 않았습니다.

개발 서버 대신 검증한 release 빌드를 Chrome에서 열려면 프로젝트 루트에서 다음을 실행합니다. 5173 포트의 기존 서버가 있으면 먼저 해당 서버에서 새 빌드를 사용하도록 정리하세요.

```powershell
flutter build web --release --no-wasm-dry-run -t lib/main_v010.dart --dart-define-from-file=config/v010.example.json --output=build/web-pdf-selection-20261126
python -m http.server 5173 --bind 127.0.0.1 --directory build/web-pdf-selection-20261126
```

Chrome에서 `http://localhost:5173/`를 엽니다. `pub get`이 Windows 개발자 모드/심볼릭 링크 안내로 종료되더라도 이번 환경에서는 웹 빌드·검사가 통과했습니다. Windows 앱 네이티브 빌드를 검증한 것은 아닙니다. 상세 범위는 docs/IMPLEMENTATION_STATUS.md의 최신 11/26 기록을 따릅니다.

# 공부해야 강해짐 · Flutter 앱

## 2026-11-18 · 최신 UI 통합과 실제 0.10 검증

팀원 `5f14e73f99ba7ce4b4a283a7bcfd8a98be31d4e5` 및 prototype PR #4의 동일한 앱 소스를 main `e4bef2da`와 비교해 PR #3에 선별 통합했다. 내신·모의고사 화면과 4유형 회상을 추가하면서 기존 기기 보안 저장소·로그인 복원·문제집·풀이 기록·전사 확인·상세 첨삭을 유지했다. 팀원 원본 브랜치와 prototype의 다른 미완료 작업은 변경하지 않았다.

성적은 실제 HTTPS `GET/PATCH /api/v1/me`의 `mathGrades`에 저장한다. Chrome과 Android에서 내신 3/5 입력 → 모의고사 6/9 추가 → 모의고사 4/9 수정 → 내신만 삭제 → 내신 7/9 재입력을 확인했다. 기존 수능 2/9와 실제 문제은행 BKT 관측은 유지됐다. Android 앱을 강제 종료한 뒤 재실행해 기존 FlutterSecureStorage에서 갱신된 로그인 정보를 복원했으며 동일 계정·성적·관측 기록을 확인했다. 브라우저는 기존 sessionStorage를 유지하며 localStorage에 갱신 토큰을 영구 보관하지 않는다.

Chrome에서는 타이머 시작/정지/재개/종료, 실제 PNG 업로드·전사 확인·AI 평가와 상세 첨삭, 문제은행/연결 복습·문제와 해설 이미지·풀이 기록 복원, 4유형 회상 제출·서술형 피드백·지난 회상을 확인했다. 파일 선택만 합성 PNG를 자동 제공했고 이후 화면과 전송·워커는 실제 구현이다. OS 파일 선택 대화상자 검증으로 해석하지 않는다. 단답형 임의 답안 `0`은 규칙상 검토 대기/점수 미확정으로 유지했고, 서술형은 실제 AI의 부분 이해 1.6/4점과 피드백을 확인했다. 검토 대기를 강제로 오답이나 0점으로 바꾸지 않았다.

Flutter 3.47.8/Dart 3.13.7 잠금 의존성·분석·자동 회귀 293개 통과(기존 선택 검사 5개 제외), release 웹 빌드와 정상 `lib/main_v010.dart` Android debug APK를 검증했다. 아래 과거 작업 수치는 당시 기록이다. 서버 333개 격리 회귀, 실제 HTTPS 36+15개 검사, 신규 회상 API의 4유형 및 서술형 정답/부분 정답/오답 검사도 완료한 기존 증거를 사용했다.

검증 링크: [Chrome 실제 UI](https://github.com/2026-capstone-study-stronger/study-stronger-app/actions/runs/44141415484/job/134244900398), [Android 종료·재실행 및 일반 APK](https://github.com/2026-capstone-study-stronger/study-stronger-app/actions/runs/44211441967), [통합 PR #3](https://github.com/2026-capstone-study-stronger/study-stronger-app/pull/3).

테스트 서버는 server `a781286f2d5012afee03884956fba42b15c10ea5`, AI `3afb98a898622dc9ee4eb43898c89cc976118a44`를 실행한다. API·일반 워커·회상 API/워커는 실제 재배포했고 기존 DB/업로드/HTTPS를 유지했다. 운영 0.9는 변경하지 않았다. Flutter 웹 호스팅은 없으며 웹 빌드 제공과 서버 API 배포를 구분한다.

남은 범위: Google/Kakao SDK 및 실제 회원가입 화면/실회원 OAuth 재로그인은 미완료·미검증이다. `POST /auth/signup` 성적 payload는 계약 자동 검증 범위이며 가입 화면 예시를 실제 가입 완료로 표현하지 않는다. 신규 480문항은 교사 최종 검수·난이도 미정·운영 공개 꺼짐을 유지한다. 신규 회상의 BKT는 NOT_APPLIED이며 EXP/Rating 정책도 변경하지 않았다.

## 0.10 실제 API로 실행

최신 main에서 Flutter 3.47.8을 사용한다. 기존 체크아웃의 로컬 변경은 먼저 보존한다.

```powershell
git clone --branch main https://github.com/2026-capstone-study-stronger/study-stronger-app.git
cd study-stronger-app
flutter pub get --enforce-lockfile
flutter run -d chrome --web-port 5173 -t lib/main_v010.dart --dart-define=API_BASE_URL=https://v010.15-134-69-148.sslip.io/api/v1
```

게스트로 체험하기 → 홈 닉네임 → 내 계정 → 수학 성적에서 확인한다. 아래의 과거 API 미배포·화면 예시 설명은 당시 기록이며 현재 상태는 위 검증 결과를 따른다. 운영 0.9 설정을 최신 0.10 실행 설정으로 덮어쓰지 않는다.

## 이전 작업 기록

## 2026-11-16 실행 버전 · 0.10.2+3

## 11/17 UI 브랜치 작업 기록: 복습·4유형 기억 꺼내기·수학 성적

작업 브랜치 `codex/feedback-ui-20261103`에 문제은행 main 통합, 복습 홈의 두 경로, 새 4유형 능동회상, 승인된 내신·모의고사 선택 입력 UI를 반영했습니다.

- **문제**: 실제 문제 조회 → 풀이 제출 → 서버 정답·원본 해설을 Chrome에서 확인했습니다.
- **복습하기**: 문제로 복습하기 / 기억 꺼내기를 고릅니다. 새 기억 꺼내기는 O/X·객관식·단답형·서술형과 문항별 피드백·검토 대기·지난 회상을 연결합니다. 서버가 확정한 학습 개념과 문항이 필요하며 새 회상 전체 실서버 성공 검증은 남아 있습니다.
- **수학 성적**: 홈 닉네임 → 내 계정에서 내신(5/9등급제)·모의고사(9등급제)를 선택 입력·수정·개별 삭제합니다. 서버 PR #13 계약에 맞췄으며, 11/17 확인 당시 새 `mathGrades` API가 미배포여서 실제 실행에서는 연결 준비를 표시합니다. 성적 실저장은 배포 후 확인해야 합니다.

처음 받는 팀원은 다음과 같이 실행합니다. 기존 체크아웃은 작업을 먼저 보존한 뒤 같은 브랜치에서 `git pull --ff-only` 하세요.

```powershell
git clone --branch codex/feedback-ui-20261103 https://github.com/2026-capstone-study-stronger/study-stronger-app.git
cd study-stronger-app
flutter pub get
if (!(Test-Path flutter_dev.v010.json)) { Copy-Item config/v010.example.json flutter_dev.v010.json }
flutter run -d chrome --web-port 5173 -t lib/main_v010.dart --dart-define-from-file=flutter_dev.v010.json
```

이 실행은 공개 HTTPS 팀 서버에 연결하므로 로컬 Docker·DB·워커 설치가 필요 없습니다. **게스트로 체험하기**로 시작합니다. 로그인은 메모리 전용이며 새로고침 후 같은 게스트로 복구되지 않을 수 있습니다. 서버의 AI 설정과 공급 문항 상태에 따라 채점·회상 시작이 제한될 수 있습니다. 최근 실제 산출물 평가에서 `PROVIDER_ERROR`를 확인했으며, 이를 앱의 전체 AI 성공으로 표현하지 않습니다.

성적 UI만 서버 없이 확인하려면 별도 터미널에서 다음을 실행합니다.

```powershell
flutter run -d chrome --web-port 5174 -t lib/main_demo.dart
```

예시 게스트 → 홈 닉네임 → 수학 성적 입력하기 순서입니다. **화면 예시·메모리 보관**이며 서버 저장·실제 AI가 아니고 새로고침하면 사라집니다. 4유형 서버 회상은 이 예시에서 자동 생성하지 않습니다.

검증: 전체 오프라인 테스트 **280개 통과**, 실서버 opt-in **3개 기본 건너뜀**, `dart analyze lib test` 이슈 0, 0.10 release 웹 빌드 성공. 분리 성적의 실서버 조회 opt-in 1개는 별도 통과했으며 **성적 쓰기 0건·미배포 안내 확인**입니다. 실제 새 회상 완료·성적 저장/계정 격리·물리 Android 검사는 남아 있습니다. 변경의 상세 근거와 과거 검증은 [구현 현황](docs/IMPLEMENTATION_STATUS.md)을 확인하세요.

---

## 11/16 문제은행 통합

팀원의 main 문제은행·복습 코드를 현재 B3 앱과 통합했습니다. **문제 탭 → 단원 선택 → 원본 문제·답안 → 결과·해설**, **평가 결과 → 연결된 복습 문제 풀기**를 사용합니다. 기존 첨삭·능동회상·이전 풀이 조회는 유지합니다. 공개 가능한 실제 문항과 서버의 실측 정답률만 사용하며 XP·Rating·랭킹은 이번 통합 범위에 포함하지 않습니다.

개인 게스트/실제 문제은행 확인은 0.10으로 실행하세요(기존 Flutter 실행을 먼저 종료). 접속 파일은 Git에서 제외합니다.

```powershell
flutter run -d chrome --web-port 5173 -t lib/main_v010.dart --dart-define-from-file=flutter_dev.v010.json
```

Chrome에서 게스트 진입 → 하단 **문제**를 누릅니다. 통계가 준비되지 않아도 제공 가능한 문항은 표시합니다. 문항/해설 이미지는 인증을 붙여 읽고, 완료한 회차만 해설을 표시합니다. 원본 main 병합·서버 배포와 로컬 코드 통합은 별개입니다.

11/16 Chrome에서 실제 기출 1문항의 조회 → 답안 제출 → 서버 정답 판정 → 원본 해설 확대를 확인했습니다. 전체 자동 검사 244개 통과(실서버 opt-in 2개 제외), 정적 분석 이슈 0입니다. 산출물 기반 복습 추천과 모바일의 실제 종단 검증은 남아 있습니다.


## 11/15 능동회상 화면 확인

B3 아이보리·초록색과 공강이를 적용한 회상 작성/저장/결과 화면을 추가했습니다. 서비스 0.10의 복습 목록 또는 완료된 평가 결과에서 **자료 없이 떠올려보기**로 들어갑니다. 운영 0.9에는 이 API가 없어 진입을 표시하지 않습니다.

서버 없이 화면만 확인하려면 프로젝트 루트에서:

```powershell
flutter run -d chrome --web-port 5176 -t lib/main_recall_preview.dart
```

이 실행은 예시 질문 2개·메모리 답변 저장·평가 대기만 보여 줍니다. 실제 AI 평가나 서버 저장이 아닙니다. 질문 이동 시 답변을 유지하며, 미제출 화면을 나갈 때는 경고합니다. 실제 회상은 서버의 학습 범위·질문 공급·AI 연결을 사용하며 이번 검사는 실제 서버 호출을 포함하지 않습니다.

[Figma 능동회상 4화면](https://www.figma.com/design/rV7VHGpHwgO9kKcDActMhB/Wireframe?node-id=537-827)


## 11/14 전사 확인·첨삭 화면 보완

- 숫자/부호 대조 안내, 판독 메모 표시 분리, 메모만 있는 항목의 완료 차단을 적용했습니다. 원본과 서버에 전달하는 수정 내용은 보존합니다.
- 상세 첨삭에 진단 카드·학생 생각을 표시하고 1단계 힌트를 기본으로 엽니다. 추천이 없을 때도 안내합니다. 이미지 로딩 실패 시 화면 넘침을 막습니다.
- [Figma 보완 상태 4개](https://www.figma.com/design/rV7VHGpHwgO9kKcDActMhB/Wireframe?node-id=529-1030)는 같은 첨삭의 펼침/스크롤 상태와 판독 불가 예시입니다.
- 전체 테스트 226개 통과, 실서버 opt-in 2개 건너뜀, 정적 검사 이슈 0. 0.10 AI·학생 모델·추천 문제의 실제 통합 검증은 별도입니다.


## 11/14 임시 실제 채점 시연: 운영 0.9

11/14 확인 당시 0.10의 평가 요청은 `503 AI_NOT_CONFIGURED`였으며 운영 0.9로 임시 시연했습니다. **11/16 공개 연결 상태는 0.10도 `aiEvaluationAvailable=true`입니다.** 이는 새 AI 채점의 전체 검증 완료를 뜻하지 않습니다. 이 PC의 Git 제외 임시 설정 `flutter_dev.v09.current.json`은 보존합니다. 0.9 팀 공용 개발 계정과 0.10 개인 게스트 기록은 분리됩니다.

```powershell
flutter run -d chrome --web-port 5173 -t lib/main.dart --dart-define-from-file=flutter_dev.v09.current.json
```

**기존 개발 서버로 계속하기**를 누릅니다. 이 0.9 실행에서는 게스트 버튼을 표시하지 않습니다. 게스트 버튼이 보이는 오래된 탭이면 서버 재실행 후 `Ctrl+Shift+R`로 갱신하세요. 다른 PC에서는 팀의 비공개 개발 설정을 별도로 받아 API_BASE_URL을 `https://15-134-69-148.sslip.io/api/v1`로 설정합니다. 키가 포함된 설정은 Git에 올리지 않습니다. 0.10으로 돌아가려면 아래 전용 진입점/설정을 사용합니다. 실행 모드를 바꿀 때 기존 서버부터 종료하며 동시에 같은 5173 포트로 띄우지 않습니다.

캐릭터가 갑자기 사라지면 실행 터미널/로컬 웹 서버 종료 여부를 먼저 확인합니다. 이미지 파일은 로컬 서버가 계속 제공해야 합니다. 서버 복구 후에는 탭을 다시 열어 확인하며, 편집 중인 내용이 있으면 새로고침 전에 보존합니다.

> **현재 팀 서버 접속 (2026-11-13):** 운영 0.9 `https://15-134-69-148.sslip.io/api/v1` · 테스트 0.10 `https://v010.15-134-69-148.sslip.io/api/v1`. [접속 방법·계정 분리 검증·DB 기준](docs/CURRENT_SERVER_ACCESS.md)을 확인한다.

팀원이 Chrome에서 실제 API 모드와 별도 화면 예시를 실행하기 위한 안내입니다.

## 11/13 최신: 별도 0.10 테스트 서버 실행

기존 `flutter_dev.json`과 `main.dart`는 **0.9 공용 개발 서버**용으로 보존합니다. 새 인증은 **`main_v010.dart` + `flutter_dev.v010.json`**으로 실행합니다. 새 설정에는 공개 서버 주소만 있고 토큰은 없습니다.

```powershell
flutter pub get
if (!(Test-Path flutter_dev.v010.json)) { Copy-Item config/v010.example.json flutter_dev.v010.json }
flutter run -d chrome --web-port 5173 -t lib/main_v010.dart --dart-define-from-file=flutter_dev.v010.json
```

이미 5173으로 실행 중인 Flutter가 있으면 해당 터미널에서 `q` 또는 `Ctrl+C`로 끝낸 뒤 실행합니다. **주소는 실행 시 정해지므로 새로고침/hot reload만으로 바뀌지 않습니다.** Chrome에서 **게스트로 체험하기**를 누릅니다. 이 진입에는 공용 개발 접속 버튼이 없습니다. 서버 주소는 `https://v010.15-134-69-148.sslip.io/api/v1`이며 로그인 토큰은 실행 중 메모리에만 보관합니다. 새로고침하면 같은 게스트로 복구되지 않을 수 있습니다.

11/13 서버 재부팅 후 주소 변경을 [현재 서버 접속 안내](https://github.com/2026-capstone-study-stronger/study-stronger-server/blob/main/docs/CURRENT_SERVER_ACCESS.md)와 대조했습니다. 이전 IP의 접속 실패 기록은 과거 상태입니다. 기존 0.9 서버도 새 주소 `https://15-134-69-148.sslip.io/api/v1`로 바뀌었지만 이번 작업에서는 0.10 설정만 갱신하고 기존 비공개 0.9 설정은 보존했습니다.

- 게스트 로그인·교육과정·타이머 없는 세션 저장·학습 범위/복습 후보·문제/복습/회상 목록 조회·로그아웃을 실제 새 HTTPS 서버의 **단일 게스트**로 확인했습니다. 계정 A/B 간 격리 검증 완료를 의미하지 않으며 해당 확인은 서버 담당자가 진행합니다.
- **복습 → 학습별 복습 범위 확인**에서 저장된 학습·난이도를 선택합니다. 범위 분류 대기와 제공 가능한 문항 수를 표시하고, 후보가 있어야 서버 복습 회차를 생성합니다. 현재 새 DB는 제공 문항이 없어 시작 버튼이 비활성인 것이 정상입니다.
- 새 테스트 서버는 **AI 채점 비활성**입니다. 홈과 요청 오류에서 이를 알립니다. 회상 생성/평가/결과 API 코드는 준비했지만 실제 생성·평가와 회상 전용 화면은 후속입니다. 기존 0.9의 실제 AI 채점과 새 0.10 테스트 검증을 구분합니다.
- 소셜 제공자 SDK·승인된 동의 정책·로그인 영구 보관·실제 문항 공급·XP/Rating/랭킹은 남아 있습니다. 아래 ‘배포 대기’ 안내는 이전 확인 시점의 기록이며 **새 0.10 별도 주소는 현재 공개돼 있습니다.** 이 버전은 작업 브랜치로 공유하며 main 병합·서버 배포는 별도입니다.

## 11/13 새 API 0.10 연결 준비 (로컬 변경)

서버 소스의 0.10.0에 맞춰 **게스트 → 개인 학습·첨삭 저장소**, **문제 목록/단원 필터 → 답 제출 → 서버 정답·해설 → 이전 풀이**, **복습 일정 조회**를 연결했습니다. 토큰 갱신/만료/로그아웃을 처리하고, 기존 공용 개발 접속과 예시 실행은 유지합니다. 소셜 로그인은 요청 어댑터까지이며 Google/Kakao 제공자 설정·SDK는 아직 연결하지 않았습니다.

1. 팀 접속 설정 `flutter_dev.json`을 프로젝트 루트에 둡니다. Git에 올리지 않습니다.
2. PowerShell에서 실행합니다.

   ```powershell
   flutter pub get
   flutter run -d chrome --web-port 5173 --dart-define-from-file=flutter_dev.json
   ```

3. 현재 서버는 11/13 확인 기준 **0.9.0**입니다. **기존 개발 서버로 계속하기**로 기존 학습·제출·실제 채점·첨삭을 이용합니다. **게스트로 체험하기**는 새 인증 배포 대기 안내가 정상입니다.
4. 서버 담당자가 **0.10 배포 + 게스트 활성화**를 완료하면 같은 실행에서 **게스트로 체험하기 → 문제 탭 → 단원/문항 → 정답 확인하기 → 이전 풀이**로 새 경로를 확인합니다. 홈/기록의 복습에서는 서버에 실제 생성된 복습 일정을 조회합니다. 문항·일정이 없으면 빈 목록으로 표시합니다.

이 절은 새 주소 연결 전 준비 기록입니다. 최신 실제 검증과 실행은 맨 위 0.10 전용 안내를 따릅니다. **로그인은 메모리 전용**이어서 새로고침 시 같은 게스트로 돌아오지 못할 수 있습니다. 개인 로그인 영구 보관/복구·회상 전용 UI·실제 문항 공급·XP/Rating/랭킹은 후속입니다. 최신 변경은 위 작업 브랜치로 공유하며 main 병합과 서버 배포는 별도입니다.

최신 공유 브랜치는 **`codex/feedback-ui-20261103`**입니다. 새로 받을 때는 다음을 실행하세요.

```powershell
git clone --branch codex/feedback-ui-20261103 https://github.com/2026-capstone-study-stronger/study-stronger-app.git
cd study-stronger-app
```

## 11/12 실제 서버·AI·상세 첨삭 확인

서비스 로그인·단원별 문제은행·핵심 문제집·풀이 기록·학습별 복습·능동회상을 통합했다. [Windows PowerShell 실행 안내](WINDOWS_RUN.md)를 참고한다.

```powershell
flutter pub get
flutter run -d chrome -t lib/main_v010.dart --web-port 5173 --dart-define=API_BASE_URL=https://v010.15-134-69-148.sslip.io/api/v1
```

앱 소스에는 Flutter SDK가 포함되지 않는다. Flutter SDK의 bin 폴더를 PATH에 연결해야 하며 Dart 3.13.7 이상이 필요하다. 기본 main.dart/main_v010.dart는 개인 서비스 연결, 기존 공유 개발 연결은 main_legacy.dart로 구분한다. BKT 개인화 추천은 [후속 계획](docs/RECOMMENDATION_ROADMAP.md)이다.

# 공부해야 강해짐 · Flutter 앱

> **현재 팀 서버 접속 (2026-11-13):** 운영 0.9 `https://15-134-69-148.sslip.io/api/v1` · 테스트 0.10 `https://v010.15-134-69-148.sslip.io/api/v1`. [접속 방법·계정 분리 검증·DB 기준](docs/CURRENT_SERVER_ACCESS.md)을 확인한다.

팀원이 현재 앱을 내려받아 **Chrome에서 학습 → 제출 → 예시 평가 → 기록** 흐름을 확인하기 위한 안내입니다.

**기준: 2026-10-28 · 기본 실행을 실제 서버 API 모드로 전환했습니다.**

현재 연결 코드는 서버 0.9의 공통 개발 사용자 API 기준입니다. SSH 터널·서버 접속 키·워커 준비가 필요합니다. 자동 테스트 118개·정적 검사·웹 빌드는 통과했으며 실제 배포 서버 통합 검수는 대기 중입니다. 현재 열린 터널의 API는 개발 키를 요구(401 DEV_TOKEN_REQUIRED)하며, 공개 OpenAPI는 0.8.1이고 새 전사 확인·페이지 이미지 경로가 없습니다. 서버 0.9 배포와 로컬 접속 키 설정이 먼저 필요합니다. 기존 예시 구현은 자동 테스트에서만 명시적으로 주입하며 기본 앱은 더미 자료로 대체하지 않습니다.

1. 기존 SSH 명령으로 127.0.0.1:18000 터널을 엽니다.
2. 서버 담당자와 서버 0.9·DB 이관·워커 및 개발 접속 키를 확인합니다.
3. Git에 올리지 않는 `flutter_dev.json`을 아래 형태로 만듭니다. 필요한 경우 빈 토큰 자리에 팀 개발 키를 로컬에서만 설정하세요.

```json
{"API_BASE_URL":"http://127.0.0.1:18000/api/v1","STUDY_DEV_TOKEN":""}
```

```powershell
flutter pub get
flutter run -d chrome --web-port 5173 --dart-define-from-file=flutter_dev.json
```

현재 실제 모드는 단원 하나 선택을 지원하고 제목은 실행 중에만 표시합니다. 서버 재제출·취소·실패 재시도와 진행 중 학습의 새로고침 후 복구는 후속입니다. 채점은 35초 타이머 대신 실제 서버 상태로 완료됩니다. 아래 초기 안내의 예시 검수 절은 이전 메모리 시연 동작이며, 최신 상태는 [구현 현황](docs/IMPLEMENTATION_STATUS.md)의 최상단 절을 우선하세요.

---

이하 기존 더미 시연의 실행·검수 기록:


- 서버·DB·AI API 키 없이 실행할 수 있습니다.
- 직접 선택한 파일은 서버에 전송하지 않습니다. 평가는 내용을 분석하지 않고 선택한 예시 결과를 표시합니다.
- 직접 만든 기록·첨부·채점 작업·알림은 메모리에만 보관합니다. **새로고침하거나 앱을 다시 실행하면 초기 예시 상태로 돌아갑니다.**

## 1. 준비할 것

| 항목 | 확인 방법 |
| --- | --- |
| 저장소 접근 권한 | 비공개 저장소이므로 조직/저장소 초대를 수락하고 GitHub에 로그인 |
| Git | `git --version` |
| Flutter SDK와 PATH 설정 | `flutter --version` |
| Google Chrome | Chrome 설치 후 `flutter devices`에서 Chrome 확인 |

앱을 확인한 개발 환경은 **Flutter 3.47.8 stable / Dart 3.13.7**입니다. `pubspec.yaml`의 Dart 조건은 `^3.13.7`입니다. SDK 버전 오류가 나면 해당 Dart 버전을 포함하는 Flutter SDK를 사용하세요. Chrome 시연에 Android 에뮬레이터는 필요하지 않습니다.

```bash
flutter --version
flutter doctor
flutter devices
```

`flutter doctor`에서 Chrome 관련 항목을 먼저 확인하세요. Android 개발 환경 관련 경고가 있더라도 Chrome 실행 준비 여부를 따로 확인하면 됩니다.

## 2. 처음 내려받고 실행하기

터미널 또는 PowerShell에서 작업할 부모 폴더로 이동한 뒤 실행합니다. 아래는 로컬 폴더 이름을 `StudyStonger`로 받는 예시입니다. 이미 같은 폴더가 있으면 기존 프로젝트 폴더를 사용하세요.

```bash
git clone https://github.com/2026-capstone-study-stronger/study-stronger-app.git StudyStonger
cd StudyStonger
flutter pub get
flutter run -d chrome --web-port 5173
```

Chrome이 열리면 **학습 탭의 과목 선택 화면**이 시작됩니다. 실행 중에는 터미널을 켜 두고, 종료할 때는 터미널에서 `q`를 누릅니다. 주소와 포트는 실행한 컴퓨터의 로컬 주소입니다. 팀원이 각자 위 명령으로 실행해야 합니다.

5173 포트를 사용 중이면 다른 포트를 지정할 수 있습니다.

```bash
flutter run -d chrome --web-port 5174
```

이미 내려받은 코드에 새 변경을 적용할 때는 수정 중인 내용을 먼저 커밋하거나 따로 보관한 뒤 실행합니다. `--ff-only` 오류가 나면 강제 덮어쓰지 말고 변경 이력을 확인하세요.

```bash
git pull --ff-only
flutter pub get
flutter run -d chrome --web-port 5173
```

## 3. 빠르게 확인하는 순서

### 기존 예시 보기

1. 하단 **기록** 탭을 엽니다.
2. 미리 들어 있는 제출 예시 3개와 미제출 학습 예시 1개를 확인합니다.
3. 기록 카드를 누르고 **평가 결과 확인**으로 결과·피드백을 봅니다.
4. 기록 화면의 **캘린더 / 통계**와 보완 개념의 근거 피드백 연결도 확인할 수 있습니다.

초기 예시의 등급·EXP·회상·복습 결과는 고정된 시연 데이터입니다. 새로 제출한 자료에 임의 등급이나 보상을 계산해 지급하지 않습니다.

### 새 학습부터 제출·채점까지

1. **학습** 탭에서 과목 → 단원 1개 이상 → 학습 준비 → 타이머를 시작합니다.
2. 필요하면 일시정지·재개한 뒤 **학습 종료 → 종료하기**를 누릅니다. 시연은 몇 초만 공부하고 종료해도 됩니다.
3. **산출물 제출하기**에서 유형·제목을 입력하고 **JPG/JPEG/PNG/PDF를 1개 이상** 첨부합니다. 제출 합계 20쪽, 파일당 10MB까지입니다. 사진은 1쪽, PDF는 실제 전체 쪽 수로 계산합니다. 읽을 수 없는 PDF는 재선택 안내가 나옵니다.
4. 제출한 뒤 상세 화면의 **평가받기**를 누릅니다. 제출 저장과 평가 시작은 별도 단계입니다.
5. 예시 채점은 **약 35초** 걸립니다. **기록 목록 보기** 또는 하단 탭으로 다른 화면을 이용해도 채점이 이어집니다.
6. 처리가 끝나면 앱 상단 네모 팝업과 알림함에서 알려줍니다. 완료 팝업을 누르면 해당 결과로 이동합니다. 팝업은 6초 뒤 사라지며, 놓쳐도 기록·알림함에서 확인할 수 있습니다.
7. 해당 학습의 결과를 확인하고 **학습 탭**에 돌아오면 새 과목 선택 화면이 나옵니다. 이전 기록은 앱을 실행한 동안 유지됩니다.

평가 전 기록도 하단 기록 탭에서 카드를 선택하면 **평가받기**가 표시됩니다. 채점 중에는 **채점 상태 보기**, 처리 종료 후에는 **평가 결과 확인**으로 바뀝니다. 회상·복습 결과는 제공된 데이터가 있을 때만 제출 상세에 표시합니다.

타이머·제출 작성 중에는 입력 보호를 위해 일부 이동과 알림 결과 열기가 제한됩니다. 팝업을 닫거나 작업을 마친 뒤 기록에서 확인할 수 있습니다. 현재 알림은 **앱 안 알림**이며, 앱 종료 후 받는 푸시/바탕화면 알림은 구현하지 않았습니다.

## 4. 현재 화면과 예외 흐름

| 구분 | 확인할 수 있는 내용 |
| --- | --- |
| 학습 | 과목·단원 복수 선택, 준비, 타이머 정지·재개·종료 |
| 제출 | 제목·파일 필수, 첨부 확인·삭제, 작성 취소 확인 |
| 평가 | 정상/근거 부족/인식 실패/평가 실패/서비스 연결 대기 예시 |
| 기록 | 상태별 다음 행동, 결과·접히는 상세 피드백, 캘린더·통계·보완 개념 |
| 알림 | 채점 중 건수, 상단 완료 팝업, 알림함·미읽음·결과 연결 |
| 홈·랭킹·문제 | 본문이 빈 화면인 미구현 탭 |

제출의 **여러 곳 확인** 시나리오는 읽기 항목 3개와 최종 풀이 질문 2개를 확인하고 평가를 재개합니다. 내용은 고정 예시이며 실제 OCR 결과가 아닙니다.

과목 선택/기록 화면의 **조회 상태 미리보기**, 제출 화면의 **예시 평가 시나리오 / 전송 상태 미리보기**를 펼치면 실패·빈 목록·파일 일부 전송 실패·제출 응답 유실 등을 검수할 수 있습니다. 모두 실제 네트워크 요청 없이 동작하는 시연입니다.

## 5. 실제 서버·AI 연결 상태

기본 앱은 `lib/app_dependencies.dart`에서 선택한 `InMemoryStudyRepository`를 사용합니다. 화면·알림은 `SubmissionRepository`, 제출 컨트롤러는 `SubmissionTransfer` 계약에 의존하며, 앱 생성 시 다른 저장소 구현을 주입할 수 있습니다. `lib/api/`에는 HTTP·요청 데이터·오류 처리 준비 코드가 있으나 실제 서버 저장소 구현과 연결은 남아 있습니다. **서버 주소나 키를 설정하는 것만으로 실제 연동이 완료되지 않습니다.**

- `API_BASE_URL`, `STUDY_DEV_TOKEN`은 후속 서버 연동용 준비 설정입니다. 위 더미 실행에는 필요하지 않습니다.
- `flutter_dev.json`, `.env`, 개인키는 `.gitignore`로 제외하며 저장소에 올리지 않습니다.
- 복수 단원/제출 제목 저장 방식, 실제 AI 작업 접수·상태 조회, PDF 쪽 변환·한도, 결과 저장과 앱 재시작 복구 등을 팀 코드와 맞춰야 합니다.
- [서버 저장소](https://github.com/2026-capstone-study-stronger/study-stronger-server) · [AI 저장소](https://github.com/2026-capstone-study-stronger/study-stronger-ai)

## 6. 코드를 읽을 때

| 경로 | 역할 |
| --- | --- |
| `lib/main.dart`, `lib/app.dart`, `lib/app_dependencies.dart` | 앱 시작·테마·저장소 선택/주입 |
| `lib/navigation/` | 하단 탭·결과 확인 후 학습 복귀·팝업 경계 |
| `lib/features/study/` | 학습 화면과 타이머 상태/시간 처리 |
| `lib/features/submissions/` | 제출 폼·전송 상태·평가 결과·피드백 |
| `lib/features/history/` | 기록·캘린더·통계 |
| `lib/features/notifications/` | 앱 안 알림함·상단 팝업 |
| `lib/models/`, `lib/data/` | 데이터 구조·메모리 저장소·카탈로그·평가 예시 |
| `lib/data/submission_repository.dart`, `submission_transfer.dart` | 화면·알림이 사용하는 저장소 계약과 업로드·제출 전송 계약 |
| `lib/api/` | 실제 API 연결을 위한 준비 코드 |
| `test/` | 학습·제출·기록·알림·화면 크기 자동 테스트 |

처음에는 `study_flow.dart` → `study_controller.dart` → `submission_form.dart` → `submission_controller.dart` 순서로 읽으면 화면과 상태 처리의 연결을 따라가기 쉽습니다. 전송 계약의 현재 구현은 `in_memory_submission_transfer.dart`, 평가/기록의 메모리 구현은 `submission_store.dart`입니다.

## 7. 검증과 문제 확인

```bash
flutter analyze
flutter test
flutter build web
```

최근 첨부·다중 확인 및 구조 개선 검증(2026-10-28)은 **정적 검사 이상 없음 · 테스트 115개 통과 · 웹 빌드 성공**입니다. 상세 검증 범위는 [구현 현황](docs/IMPLEMENTATION_STATUS.md)의 최신 절에서 확인할 수 있습니다. 이번 검증은 자동 테스트이며 Chrome 수동 파일 선택이나 Android/iOS/Windows 실기기 검증 완료를 뜻하지 않습니다. 실제 서버·DB·AI 통합 검증도 남아 있습니다.

| 증상 | 확인할 내용 |
| --- | --- |
| `flutter` 명령을 찾지 못함 | Flutter SDK의 `bin`을 PATH에 추가한 뒤 새 터미널에서 실행 |
| SDK 버전 오류 | `flutter --version`과 Dart `^3.13.7` 조건 확인 |
| Chrome 실행 대상이 없음 | Chrome 설치 상태와 `flutter devices` 확인 |
| `git clone` 권한 오류 | 저장소 초대 수락 여부와 GitHub 로그인 계정 확인 |
| 포트 사용 중 오류 | 다른 `--web-port`로 실행 |
| 코드 수정 후 이전 화면이 보임 | 터미널에서 `r`로 반영, 재시작이 필요하면 `R` 또는 종료 후 재실행. 새로고침·재시작 시 직접 만든 예시 데이터는 초기화 |

## 추가 문서

- [기획 배경·확정/미정 사항](docs/PROJECT_CONTEXT.md)
- [실제 구현 현황·검증·제약](docs/IMPLEMENTATION_STATUS.md)
- [API 연동 준비 검수](docs/API_INTEGRATION_REVIEW.md)
- [GitHub 팀 코드 비교·연동 확인사항](docs/GITHUB_TEAM_REVIEW.md)

위 문서의 이전 작업 기록과 날짜를 함께 읽어 주세요. 현재 실행 방법과 기능 상태는 이 README 및 각 문서의 최신 절을 우선합니다.
