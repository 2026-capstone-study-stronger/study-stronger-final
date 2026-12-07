import 'package:flutter/material.dart';
import 'package:flutter_math_fork/flutter_math.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/widgets/math_text.dart';

Widget page(Widget child, {ThemeData? theme, double scale = 1}) => MaterialApp(
  theme: theme,
  home: Scaffold(
    body: Builder(
      builder: (context) => MediaQuery(
        data: MediaQuery.of(context)
            .copyWith(textScaler: TextScaler.linear(scale)),
        child: SingleChildScrollView(child: child),
      ),
    ),
  ),
);

void main() {
  testWidgets('seven-course notation builds real TeX, not fallback strings', (
    t,
  ) async {
    const examples = [
      r'\frac{1+\frac ab}{1-\frac ab}',
      r'x_{n+1}^{2}+\sqrt[3]{8}',
      r'|x-1|\leq\sqrt{2}',
      r'x=\frac{-b\pm\sqrt{b^2-4ac}}{2a}',
      r'\begin{cases}x+y=2\\x-y=0\end{cases}',
      r'\begin{aligned}a&=b+c\\&=d\end{aligned}',
      r'(f\circ g)(x)=f(g(x)),\quad f^{-1}(y)=x',
      r'\log_a x,\ e^x,\ \sin\theta+\cos\theta',
      r'a_n=a_1r^{n-1},\quad \sum_{k=1}^{n} k',
      r"\lim_{h\to0}\frac{f(x+h)-f(x)}{h}=f'(x)",
      r'\int x\,dx=\frac{x^2}{2}+C,\quad \int_0^1 x\,dx',
      r'{}_nP_r=\frac{n!}{(n-r)!},\quad \binom{n}{r}',
      r'P(A\mid B)=\frac{P(A\cap B)}{P(B)}',
      r'A=\begin{pmatrix}1&0\\2&3\end{pmatrix},\quad \vec{v}=(a,b)',
      r'\alpha\in A\cup B,\quad \forall x\in A\Rightarrow x\in B',
      r'f(x)=\begin{cases}-x&x<0\\x&x\ge0\end{cases}',
    ];
    await t.pumpWidget(
      page(Column(children: [for (final tex in examples) Formula(tex)])),
    );
    expect(
      t.widgetList<Math>(find.byType(Math)).map((m) => m.parseError),
      everyElement(isNull),
    );
    expect(find.byType(Math), findsNWidgets(examples.length));
    for (final tex in examples) {
      expect(find.text(tex), findsNothing, reason: tex);
    }
    expect(t.takeException(), isNull);
  });

  testWidgets(
    'errors keep exact source and siblings; images and links are inert',
    (t) async {
      await t.pumpWidget(
        page(
          const MathText(
            r'''잘못된 $\frac{1}{$ 및 \[\notACommand{a}\] 다음은 $\sqrt{9}$.

![도형](https://invalid.test/image.png) [링크](javascript:void)
<script>plain</script>
''',
            selectable: true,
          ),
        ),
      );
      expect(find.text(r'$\frac{1}{$'), findsOneWidget);
      expect(find.text(r'\[\notACommand{a}\]'), findsOneWidget);
      expect(
        t
            .widgetList<Math>(find.byType(Math))
            .where((m) => m.parseError == null),
        hasLength(1),
      );
      expect(find.byType(Image), findsNothing);
      expect(find.textContaining('도형'), findsOneWidget);
      expect(find.byType(SelectionArea), findsOneWidget);
      expect(t.takeException(), isNull);
      await t.pumpWidget(
        page(const MathText('![독립 이미지](https://invalid.test/x.png)')),
      );
      expect(find.text('독립 이미지'), findsOneWidget);
      expect(find.byType(Image), findsNothing);
    },
  );

  testWidgets(
    'long block scrolls at narrow width, enlarged type and dark colors',
    (t) async {
      final long = List.filled(32, r'\frac{1}{n^2}').join('+');
      await t.pumpWidget(
        page(
          SizedBox(width: 240, child: MathText('한글 설명\n\\[$long\\]\n다음 문단')),
          theme: ThemeData.dark(),
          scale: 2,
        ),
      );
      final scroll = find
          .descendant(
            of: find.byType(Formula),
            matching: find.byType(Scrollable),
          )
          .first;
      final position = t.state<ScrollableState>(scroll).position;
      expect(position.axis, Axis.horizontal);
      expect(position.maxScrollExtent, greaterThan(240));
      await t.drag(scroll, const Offset(-150, 0));
      await t.pumpAndSettle();
      expect(position.pixels, greaterThan(0));
      final math = t.widget<Math>(find.byType(Math));
      expect(math.textStyle!.color!.computeLuminance(), greaterThan(.5));
      expect(math.textScaleFactor, 2);
      expect(t.takeException(), isNull);
    },
  );

  testWidgets(
    'inline TeX participates in a paragraph and in a table without fixed height',
    (t) async {
      await t.pumpWidget(
        page(
          const SizedBox(
            width: 250,
            child: MathText(r'''앞 $x^2$ 뒤

| 식 | 값 |
| --- | --- |
| **분수** | $\frac{1}{\sqrt{2}}$ |'''),
          ),
          scale: 1.8,
        ),
      );
      expect(find.byType(Table), findsOneWidget);
      expect(
        find.descendant(of: find.byType(Table), matching: find.byType(Math)),
        findsOneWidget,
      );
      expect(
        t.widgetList<Math>(find.byType(Math)).map((m) => m.textScaleFactor),
        everyElement(1),
      );
      expect(
        find.byWidgetPredicate(
          (w) => w is Text && w.textSpan?.toPlainText() == '앞 \uFFFC 뒤',
        ),
        findsOneWidget,
      );
      expect(t.takeException(), isNull);
    },
  );
}
