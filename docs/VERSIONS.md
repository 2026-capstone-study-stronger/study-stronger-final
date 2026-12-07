# 최종 버전 출처

기준은 팀원이 전달한 `capstone-version-handoff.zip`의 `versions.json`입니다. 원본 전체 값과 패치 파일은 [provenance/handoff](../provenance/handoff/)에 보존했습니다.

| 구성 | 기준 커밋 | 패치 | 확인 기준 |
|---|---|---|---|
| 앱 테스트 웹 | `4b730af8df349580b66d3f371595c099d97d39c7` | 01 | source tree `8d8fb6e02cd4af15ed0dc5a8f7e452623e334812` |
| 앱 Android 대표 소스 | 동일 앱 기준 커밋 | 01 → 02 | source tree `6799169dc26da919186b763ef43c49881f9a6787` |
| 게스트 웹 별도 인계 조합 | 동일 앱 기준 커밋 | 01b 단독 | 별도 복원용 패치만 보관; 대표 앱에 중복 적용하지 않음 |
| API | `786ab320c493895f11e4edc2120e9b3b1a3ce47a` | 03 | 인계된 5개 파일 Git blob 해시 |
| 워커 | `a8714b3de4f015b08d2f724095de2bbbc45a915f` | 04 | 인계된 4개 파일 Git blob 해시 |
| AI | `95666bc4316929305cef07c729f687878981d5f4` | 05 | 인계된 10개 파일 Git blob 해시 |
| 초대형 포털 | `bfabb01ead63638aa81bd8a70027bc57dce5db2d` | 없음 | 원본 커밋 |

원본 저장소: [앱](https://github.com/2026-capstone-study-stronger/study-stronger-app), [서버](https://github.com/2026-capstone-study-stronger/study-stronger-server), [AI](https://github.com/2026-capstone-study-stronger/study-stronger-ai). 기존 개발 저장소와 이력은 유지합니다. 제출본의 새 Git 커밋은 위 원본 커밋들과 구분됩니다.

앱의 `source_tree`는 Git 트리 식별자이며 GitHub 체크아웃용 커밋 SHA가 아닙니다. 기준 커밋을 받은 뒤 패치를 적용해 얻은 파일 집합을 대조한 값입니다. [복원 결과](../provenance/reconstruction.json)에 22개 트리/파일 검사 결과를 보관했습니다.

## APK

- 인계 버전: **0.10.5+6**, applicationId `com.example.study_stronger.websync`.
- 팀 원본 파일명: `study-stronger-android-0.10.5.apk`.
- 인계 원본 SHA-256: `83eeb17919f586ec15fe3178cb38cea9120607eca00a534203664cf54932f735`.
- 원본 바이너리를 받지 못해 위 해시는 대조하지 못했습니다. 원본 APK를 이 저장소에 보관했다고 표현하지 않습니다.
- Releases에는 인계와 일치하는 소스에서 새로 만든 debug APK를 제공합니다. 재빌드 APK의 해시·빌드 도구·인수는 `provenance/APK_BUILD.json`과 Releases의 체크섬 파일을 따릅니다. 패키지 버전이 같더라도 서명·도구·시간에 따라 원본 바이너리와 해시는 달라질 수 있습니다.

웹 테스트 버전은 0.10.4+5였습니다. Android 패치 02는 앱 식별자·Gradle 자원 설정·플러그인 등록·버전 번호를 변경하며, 별도 학습 화면 변경은 포함하지 않습니다. 이번 대표 앱에 12/1 작업 브랜치의 미병합 전사 UI를 추가로 섞지 않았습니다.
