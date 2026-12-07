import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:markdown/markdown.dart' as md;
import 'package:study_stronger/widgets/math_markdown.dart';

Iterable<md.Element> elements(List<md.Node> nodes) sync* {
  for (final e in nodes.whereType<md.Element>()) {
    yield e;
    yield* elements(e.children ?? []);
  }
}

List<md.Element> formulas(String text) =>
    elements(parseMathMarkdown(text))
        .where((e) => e.tag == inlineMathTag || e.tag == displayMathTag)
        .toList();

void main() {
  test('prose, Unicode, uncertainty and bare commands stay literal', () {
    for (final text in [
      '일반 설명 2 ≤ √9',
      '[판독 불가]',
      r'\frac{3}{4}',
      r'C:\temp',
    ]) {
      expect(parseMathMarkdown(text).single.textContent, text);
      expect(formulas(text), isEmpty);
    }
  });

  test('mixed delimiters survive Markdown emphasis, lists and table cells', () {
    const text = r'''# 제목 $x^2$
1. **평균 기울기** \(\frac{a}{b}\)와 *확률*을 비교한다.
2. 이어서 $$\sqrt[3]{8}$$ 확인

| 조건 | 값 |
| --- | --- |
| \(A\cap B\) | \[P(A\mid B)\] |''';
    expect(
      elements(parseMathMarkdown(text)).map((e) => e.tag),
      containsAll(['h1', 'ol', 'strong', 'em', 'table', 'td']),
    );
    expect(formulas(text).map((e) => (e.tag, e.textContent)), [
      (inlineMathTag, 'x^2'),
      (inlineMathTag, r'\frac{a}{b}'),
      (displayMathTag, r'\sqrt[3]{8}'),
      (inlineMathTag, r'A\cap B'),
      (displayMathTag, r'P(A\mid B)'),
    ]);
  });

  test('multi-line blocks preserve alignment, row breaks and empty lines', () {
    const block = r'''$$
\begin{aligned}
a &= b\\

  &= c
\end{aligned}
$$''';
    final node = formulas('풀이\n$block\n다음 단계').single;
    expect(node.attributes['source'], block);
    expect(node.textContent, contains(r'b\\'));
    expect(node.textContent, contains('\n\n  &= c'));
  });

  test('table columns never split literal pipes inside actual math', () {
    const table = r'''| 조건 | 식 |
| --- | --- |
| $P(A|B)$ | $\|v\|+|x|$ |''';
    expect(formulas(table).map((e) => e.textContent), ['P(A|B)', r'\|v\|+|x|']);
    expect(formulas(table).last.attributes['source'], r'$\|v\|+|x|$');
    expect(
      elements(parseMathMarkdown(table)).where((e) => e.tag == 'td'),
      hasLength(2),
    );
  });

  test(
    'code and prices are not delimiters; unmatched openers do not eat siblings',
    () {
      const text = r'''비용 \$3, $5 또는 $10. `$skip$`와 ``\(\alpha\)``.
```
$$\sqrt{4}$$
```
~~~tex
\[x^2\]
~~~
\(닫히지 않았음, \(\pi\). $미완성 다음 $x$.
$$
닫히지 않은 블록

다음 식 \[y\]''';
      final nodes = parseMathMarkdown(text);
      expect(formulas(text).map((e) => e.textContent), [r'\pi', 'x', 'y']);
      final prose = nodes.map((n) => n.textContent).join('\n');
      for (final raw in [
        r'$3, $5 또는 $10',
        r'$skip$',
        r'\(닫히지',
        r'$$',
        r'$미완성',
      ]) {
        expect(prose, contains(raw));
      }
      expect(formulas(r'값은 $\text{\$5}$이다.').single.textContent, r'\text{\$5}');
    },
  );

  test('wire JSON decodes once and conservative repair never changes source', () {
    const wire =
        r'{"old":"$\\\\frac{1}{\\\\sqrt{2}}$","new":"$\\frac{1}{\\sqrt{2}}$"}';
    final decoded = jsonDecode(wire) as Map;
    for (final raw in decoded.values.cast<String>()) {
      final e = formulas(raw).single;
      expect(displayTex(e.textContent), r'\frac{1}{\sqrt{2}}');
      expect(e.attributes['source'], raw);
    }
    for (final unchanged in [
      r'\begin{matrix}a&b\\c&d\end{matrix}',
      r'\frac{1}{2}\\sqrt{x}',
      r'\\temp',
      r'\\unknown{a}',
    ]) {
      expect(displayTex(unchanged), unchanged);
    }
    expect(decoded['old'], r'$\\frac{1}{\\sqrt{2}}$');
  });
}
