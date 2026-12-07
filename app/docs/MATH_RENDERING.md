# AI 전사·평가 결과의 수식 표시

## 서버 없이 확인

Flutter **3.47.8** (`737ba8f`), Dart **3.13.7**. 앱 루트에서:

```sh
flutter pub get --enforce-lockfile
flutter run -d chrome -t tool/math_rendering_preview.dart
```

상단의 달/해 버튼으로 테마를 바꾼다. **모의 JSON으로 평가 결과 보기 → 문항별 결과 보기 → 문항 1**로 들어가면 갤러리 복제 화면이 아니라 기존 평가/피드백 화면이 열린다. 결과와 전사문은 개발 진입점에 한정된 합성 데이터이며 HTTP는 `MockClient`가 처리한다. 실제 제출·채점·로그인이 필요 없다. 태블릿이나 브라우저에서 너비를 줄여 보고 긴 수식은 좌우로 민다.

## 어디에서 문자열이 되었나

- 서버의 `AI_20261027` 문항별 `items[].result.evaluation` 및 과거 단건 `evaluation` 응답을 기존 `parseResult`가 읽는다. 전사 `items[].printedBlocks/studentBlocks[].content`, `checkItems[].aiReading`, 평가 `feedbackSummary`, `criteria[].rationale`, `errors[].description`, `weakConcepts[].reason`, 상세 첨삭 `modelFeedback.fixedLines`는 일반 문자열 필드다.
- 기존 `assets/examples`, `test/fixtures`를 **JSON 디코딩한 뒤** 확인했다. 전사 `content`/`aiReading`과 첨삭 `studentQuote`/`fixedLines`에는 `$...$`가 있지만, `visuals[].derivative`는 구분자가 없는 수식이다. 모든 결과나 회상 문항에 수식이 있는 것은 아니다. 운영 DB나 학생 데이터를 조회하지 않았다.
- `ApiClient`는 UTF-8 본문을 `jsonDecode` **한 번** 처리한다. JSON의 `"\\sqrt{x}"`는 Dart에서 `r'\sqrt{x}'`가 되는 것이 정상이다. 서버가 백슬래시를 잃었다는 근거는 없었다. 문제는 평가 요약·일부 전사/선택지 등이 `Text`를 사용했고, 기존 `MathText`도 정규식으로 `$...$`만 분리해 `Wrap`에 넣었다는 것이다. `$$`, 괄호 구분자, Markdown 문맥과 코드에는 맞지 않았다.

## 선택한 도구 (2026-11-26, pub.dev 배포판)

| 후보 | 검토 결과 |
| --- | --- |
| `flutter_math_fork` 0.7.4 (Apache-2.0, 2025-05) | **기존 핀 유지**. Dart TeX 파서와 번들 KaTeX 글꼴로 Android/Web에서 네이티브 위젯을 그린다. 자체 Markdown은 없다. 업데이트 간격이 길어 SDK 고정 회귀 테스트로 실제 지원식을 검증한다. |
| `markdown` 7.3.1 (BSD-3-Clause, 2026-03) | **유일한 신규 의존성**. 공식 Dart 파서의 제목·강조·목록·펜스·GFM 표를 사용한다. HTML 문자열로 내보내지 않고 노드를 직접 표시한다. |
| `flutter_markdown_plus` 1.0.12 (BSD-3-Clause, 2026-07) | SDK 호환. 완성된 Markdown UI지만 수식 엔진은 별도다. 이 앱은 이미지 로더·링크 액션이 필요 없고, 혼합 문단의 줄 높이와 수식 실패 시 원문을 직접 제어해야 한다. |
| `flutter_markdown_plus_latex` 1.0.5 (Apache-2.0, 2025-08) | 같은 수식 엔진과 Markdown UI를 함께 쓴다. 기본 구문은 공백이 있는 일반 괄호/대괄호까지 수식으로 인식하고, 닫힘 뒤 공백·문장부호 조건이 한국어 조사와 맞지 않는다. |
| `gpt_markdown` 1.4.1 (BSD 계열, 2026-11) | SDK 호환. 범용 AI 출력/강조 UI와 별도 `val_latex_flutter` 엔진을 들이는 대신 기존 엔진 하나를 유지했다. |

`lib/widgets/math_markdown.dart`에서 fenced/inline code와 이스케이프는 Markdown 파서에 맡기고, 닫힌 수식은 내용·원문·표시 방식을 분리한다. 표의 수식 내부 `|`도 셀 구분과 혼동하지 않는다. `lib/widgets/math_text.dart`는 문단의 `Text.rich`/`WidgetSpan`과 독립 `Formula`를 만든다. 구문 트리는 같은 위젯에서 입력이 바뀔 때만 다시 만든다. 수식이 없는 평문은 Markdown 파서를 건너뛴다. 실제 기기에서 프레임 시간이나 메모리를 계측했다는 뜻은 아니다.

```dart
MathText(r'함수 $f(x)=\sqrt{x}$의 정의역을 확인하세요.', selectable: true);
MathText.inline(r'1. 극한 \(\lim_{x\to0}f(x)\)'); // 번호가 붙은 제목
Formula(r'\frac{a}{b}'); // 수식 전용 필드에서만
```

수식은 주변의 색·크기를 따르고 글자 확대는 한 번만 적용한다. 분수·행렬 높이에 맞춰 행이 늘어나며 수식만 가로로 스크롤된다. 읽기 전용 텍스트는 `SelectionArea`에서 선택할 수 있다. 버튼·선택지에는 선택 제스처를 설치하지 않는다. 조판한 수식이 클립보드에서 LaTeX로 역변환되지는 않는다. 원문 확인·편집은 기존 필드를 사용한다.

## 전사/평가 모듈 출력 계약

| 데이터 | 권장 출력 및 호환 동작 |
| --- | --- |
| 문장·문제·선택지 | `$x^2$` 또는 `\(x^2\)`. 가격은 `\$5`, 문자 그대로의 명령은 백틱/코드 펜스에 넣는다. 일반 유니코드 수학과 `[판독 불가]`는 그대로 둔다. |
| 독립 수식 | `$$...$$` 또는 `\[...\]`. 여러 줄은 `aligned`, 행렬은 `matrix`/`pmatrix`, 연립식·구간별 함수는 `cases`. TeX 행 나눔 `\\`를 유지한다. |
| 순수 수식 | `visuals[].expr`, `derivative` 등 **수식으로 정의된 필드**만 `Formula`로 표시한다. 일반 `content`가 `\frac`처럼 보여도 수식으로 추측하지 않는다. 새 필드는 예를 들어 `format: latex`를 명시하는 별도 계약 합의 후 추가한다. |
| 과거 결과 | 모델·저장소·확인 요청은 원문을 보존한다. 표시용으로만, 한 줄 수식의 **모든** 백슬래시가 알려진 명령 앞의 중복 쌍일 때 한 겹 벗긴다. 예: JSON `"값 $\\\\frac{1}{2}$"`. 행렬·혼합 이스케이프·문장 전체를 일괄 치환하지 않는다. |
| 불확실한 판독·오답 | `lowConfidence`, `needsReview`, 판독 메모와 학생 풀이를 유지한다. 읽기 전용 전사 화면의 기존 경고/편집 전환을 유지하며, 기호 수정·재채점·DB 보정은 하지 않는다. |

AI 저장소 `6aa5a02`의 `prompt_transcription_v0.2`는 문장 속 `$...$`와 판독 불가를, `prompt_feedback_v0.2`는 `fixedLines`와 전용 `visual.expr`을 이미 구분한다. 이 PR을 위해 프롬프트·채점 기준을 바꿀 필요는 없다. 블록 수식 형식을 생산자 쪽에 통일하려면 전사 품질 작업과 분리해 합의한다.

## 적용 범위와 한계

- 문제 풀이·개념 정리 평가 요약/문항 카드, 전사 확인·인용, 오류 진단·근거·보완 개념·힌트·모범 풀이, 기록에서 다시 여는 결과에 적용했다. 회상 4유형의 문제·선택지·채점 해설/모범답안, 복습·문제은행 제목/문제/해설과 개념 설명도 같은 렌더러를 사용한다. 별도 개념 학습도 페이지가 없는 기준 브랜치에서 새 제품 화면을 만들지는 않는다.
- `test/math_text_test.dart`에서 복분수·첨자·n제곱근·절댓값·부등식·근의 공식, 연립식·여러 줄 전개, 합성/역함수·로그·지수·삼각함수, 수열·시그마·극한·도함수·부정/정적분, 순열·조합·조건부확률, 행렬·벡터·좌표·집합·그리스 문자·구간별 함수·논리 기호를 실제 엔진으로 검사한다.
- 전체 LaTeX 문서·TikZ·pgfplots를 실행하지 않는다. 0.7.4의 미지원 목록에는 `gather`, `Vmatrix`, `\mathnormal`, `\mathchoice`, `\smash`, `\pmb`, `\lap`, `\hspace*` 등이 있다(패키지 `doc/unsupported.md`). 해당 식이 실패하면 구분자까지 포함한 **원본**을 표시하고 다음 식을 계속 그린다. 없던 풀이·그래프를 생성하지 않는다.
- HTML/JavaScript를 해석하지 않고 링크를 열지 않는다. Markdown 이미지는 대체 텍스트만 표시한다. TeX 리소스/매크로 명령(`\href`, `\includegraphics`, `\input`, `\usepackage`, `\newcommand` 등)은 원문으로 표시한다. 인증된 문제·해설 이미지와 서버 좌표 기반 그래프, 교재 PDF 뷰어는 별도 기존 경로다.
- 표시 예산: 필드 32,768 UTF-16 코드 단위 초과는 평문, 개별 식 4,096 초과는 원문, TeX 매크로 확장 한도는 256이다. 닫히지 않은 구분자나 이미 손실된 백슬래시는 복원하지 않는다. 가격과 혼동되는 `$` 경계에는 `\(...\)`를 사용한다.

## 검증과 승인 후 연동

```sh
flutter analyze
flutter test --concurrency=2
flutter build web --release -t lib/main_v010.dart
flutter build apk --debug -t lib/main_v010.dart
```

수식 엔진과 폰트는 CDN/WebView 없이 동작한다. Web에서 **Flutter 엔진 리소스**까지 정적으로 제공할 때는 `--no-web-resources-cdn`으로 빌드한다. 패키지/빌드 도구의 최초 다운로드와 앱이 원래 사용하던 인증 API는 별개다.

통합 승인을 받은 뒤에만 `flutter run -d chrome -t lib/main_v010.dart --dart-define=API_BASE_URL=https://<승인된-0.10-호스트>/api/v1`로 읽기 경로부터 확인한다. 신규 API·마이그레이션·데이터 재생성·PDF 플래그 변경은 필요 없다. 실제 태블릿의 터치/클립보드와 운영 데이터 표본 확인은 별도다.
