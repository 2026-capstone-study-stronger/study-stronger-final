import 'dart:convert';

import 'package:flutter/material.dart';

import '../features/submissions/b3_evaluation_page.dart';
import '../main_result_feedback_preview.dart' show resultPreviewRepository;
import '../theme/app_theme.dart';
import '../theme/b3_layout.dart';
import '../widgets/math_text.dart';

// Synthetic wire JSON, not a saved student's work.
const mathPreviewResult = r'''{
  "submissionId":"00000000-0000-4000-8000-000000000001",
  "status":"COMPLETED",
  "evaluation":{
    "itemIndex":0,"grade":"B","transcriptionId":"preview","transcriptionVersion":1,
    "feedback":"적분 구간과 원시함수를 각각 확인해 보세요.",
    "feedbackSummary":{
      "strength":"함수 \\(f(x)=\\sqrt{x}\\)의 원시함수를 구하는 과정을 설명했어요.",
      "improvement":"정적분은 위끝과 아래끝의 함숫값 차이예요.\n\\[\\int_0^4\\sqrt{x}\\,dx=\\left[\\frac{2}{3}x^{3/2}\\right]_0^4\\]",
      "nextAction":"두 끝점을 $F(x)$에 각각 대입해 보세요."
    },
    "criteria":[{"criterionId":"REASONING","label":"계산 근거","level":"B","rationale":"$F(4)-F(0)$의 두 항을 모두 기록해 보세요.","evidenceBlockIds":["p1-b1"]}],
    "errors":[{"type":"CALCULATION","description":"아래끝 $x=0$을 대입한 값을 확인하세요.","evidenceBlockIds":["p1-b1"]}],
    "weakConcepts":[{"conceptId":"preview-integral","name":"정적분","reason":"\\(F(b)-F(a)\\)에서 뺄셈 순서를 확인해 보세요."}]
  }
}''';

const mathPreviewTranscription = r'''{
  "submissionId":"00000000-0000-4000-8000-000000000001",
  "transcriptionId":"preview","version":1,"pages":[],
  "items":[{"printedBlocks":[],"studentBlocks":[
    {"blockId":"p1-b1","page":1,"content":"\\(\\int_0^4\\sqrt{x}\\,dx=F(4)+F(0)\\) [판독 불가]"}
  ]}]
}''';

const _examples = [
  (
    '인라인과 블록',
    r'''함수 $f(x)=\sqrt[3]{x^2+1}$의 값을 비교해 보세요.

$$\frac{1+\frac{a}{b}}{1-\frac{a}{b}}$$''',
  ),
  (
    '극한 · 미분 · 적분',
    r'''\[
\begin{aligned}
f'(x)&=\lim_{h\to0}\frac{f(x+h)-f(x)}{h}\\
\int_a^b f'(x)\,dx&=f(b)-f(a)
\end{aligned}
\]''',
  ),
  (
    '행렬과 벡터',
    r'두 벡터를 열로 놓으면 \(A=\begin{pmatrix}1&0\\2&3\end{pmatrix}\)이고, $\vec{v}=(1,2)$입니다.',
  ),
  (
    '확률과 조합',
    r'''| 개념 | 수식 |
| --- | --- |
| 조건부확률 | $P(A\mid B)=\frac{P(A\cap B)}{P(B)}$ |
| 조합 | $\binom{n}{r}=\frac{n!}{r!(n-r)!}$ |''',
  ),
  (
    '평가 피드백',
    r'''### 보완할 점
1. **분모**가 $0$이 아닌지 먼저 확인하세요.
2. *극한값*과 함숫값은 서로 다를 수 있어요.

- 이 줄은 학생이 적은 그대로예요: $1+1=3$''',
  ),
  (
    '대체 표시',
    r'잘못된 식 $\frac{1}{$ 다음에 있는 \(\sqrt{9}\)는 그대로 읽을 수 있어요. `$\sqrt{9}$`는 코드입니다.',
  ),
];

void main() => runApp(const MathRenderingPreview());

class MathRenderingPreview extends StatefulWidget {
  const MathRenderingPreview({super.key});
  @override
  State<MathRenderingPreview> createState() => _MathRenderingPreviewState();
}

class _MathRenderingPreviewState extends State<MathRenderingPreview> {
  bool dark = false;
  late final result = jsonDecode(mathPreviewResult) as Map<String, dynamic>;
  late final repository = resultPreviewRepository(
    result,
    mathPreviewTranscription,
  );

  @override
  void dispose() {
    repository.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    debugShowCheckedModeBanner: false,
    theme: AppTheme.light,
    darkTheme: ThemeData(
      brightness: Brightness.dark,
      fontFamily: 'Noto Sans KR',
    ),
    themeMode: dark ? ThemeMode.dark : ThemeMode.light,
    builder: (_, child) =>
        B3Scope(enabled: true, repository: repository, child: child!),
    routes: {
      '/result': (_) => B3EvaluationPage(
        repository: repository,
        id: result['submissionId'] as String,
      ),
      '/': (context) => Scaffold(
        appBar: AppBar(
          title: const Text('수식 미리보기'),
          actions: [
            IconButton(
              tooltip: dark ? '라이트 모드' : '다크 모드',
              onPressed: () => setState(() => dark = !dark),
              icon: Icon(dark ? Icons.light_mode : Icons.dark_mode),
            ),
          ],
        ),
        body: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: ListView(
              padding: const EdgeInsets.all(16),
              children: [
                const Text('개발용 합성 예시 · 서버 요청이나 실제 학생 데이터가 없습니다.'),
                TextButton(
                  onPressed: () => Navigator.pushNamed(context, '/result'),
                  child: const Text('모의 JSON으로 평가 결과 보기'),
                ),
                for (final (label, content) in _examples)
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        spacing: 8,
                        children: [
                          Text(
                            label,
                            style: Theme.of(context).textTheme.titleMedium,
                          ),
                          MathText(content, selectable: true),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    },
  );
}
