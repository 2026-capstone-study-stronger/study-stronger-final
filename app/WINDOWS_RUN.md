# Windows PowerShell 실행

앱 소스와 Flutter SDK는 별도다. 먼저 아래 명령으로 SDK가 연결되어 있는지 확인한다.

```powershell
Get-Command flutter
flutter --version
```

명령을 찾지 못하면 [Flutter SDK 설치](https://docs.flutter.dev/install/manual)와 [bin 폴더 PATH 등록](https://docs.flutter.dev/install/add-to-path)을 확인한다. 이 앱은 Dart 3.13.7 이상이 필요하며 검증한 SDK는 Flutter 3.47.8이다. PATH 설정 후 PowerShell을 새로 연다.

pubspec.yaml이 있는 앱 폴더에서 실행한다. 서버는 이미 실행 중이므로 로컬 DB·서버를 새로 켜지 않는다.

```powershell
flutter pub get
flutter run -d chrome -t lib/main_v010.dart --web-port 5173 --dart-define=API_BASE_URL=https://v010.15-134-69-148.sslip.io/api/v1
```

실행 중에는 터미널을 열어 둔다. 같은 포트의 이전 Flutter 실행이 있다면 먼저 정리한다. 기존 게스트 기록을 이어 보려면 현재 Chrome 탭을 닫기 전에 주의한다. Web 로그인은 탭 sessionStorage에 저장되므로 새 Chrome 세션은 기존 게스트 계정을 자동 복원하지 않을 수 있다. 기존 프로젝트를 백업한 뒤 새 lib 코드를 반영하고 실행 중 터미널에서 대문자 R로 다시 시작하면 같은 탭을 유지할 수 있다.

- 문제 탭: 과정·단원·난이도, 추천 이유, 핵심 문제집.
- 문제 상단 기록 버튼 또는 기록 화면: 완료/진행 중 풀이와 당시 버전의 답안·정답·해설.
- 홈 → 복습할 내용: 학습별 복습과 능동회상. 제출 자료에서 검증된 학습 개념과 필요한 근거가 있어야 한다.
- Rating은 후속 연결 대상이며 현재 점수를 생성하지 않는다. BKT 개인화도 후속 계획이다.
