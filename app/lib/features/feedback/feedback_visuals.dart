import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../models/detailed_feedback.dart';
import '../../theme/app_theme.dart';
import '../../widgets/math_text.dart';

class FeedbackVisualView extends StatelessWidget {
  const FeedbackVisualView(this.visual, {super.key});
  final FeedbackVisual visual;
  @override
  Widget build(BuildContext context) {
    if (visual.computedBy != 'sympy') return const Text('확인된 그래프 자료가 아직 없어요.');
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Formula('f(x)=${visual.expr}'),
        if (visual.kind == 'sign_table') ...[
          if (visual.derivative != null) Formula("f'(x)=${visual.derivative}"),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: DataTable(
              dataRowMaxHeight: double.infinity,
              horizontalMargin: 0,
              columnSpacing: 20,
              columns: const [
                DataColumn(label: Text('구간')),
                DataColumn(label: Text("f' 부호")),
                DataColumn(label: Text('함수 변화')),
              ],
              rows: [
                for (final i in visual.intervals)
                  DataRow(
                    cells: [
                      DataCell(
                        Formula(
                          '${i['from'] ?? r'-\infty'} < x < ${i['to'] ?? r'\infty'}',
                        ),
                      ),
                      DataCell(Text('${i['sign']}')),
                      DataCell(
                        Text(
                          '${i['trend'] == '증가'
                              ? '↗'
                              : i['trend'] == '감소'
                              ? '↘'
                              : '→'} ${i['trend']}',
                        ),
                      ),
                    ],
                  ),
              ],
            ),
          ),
          for (final p in visual.criticalPoints)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: MathText(
                '\$x=${p['x']}\$ · ${p['type']} · 함수값 \$${p['fValue']}\$',
              ),
            ),
        ] else if (visual.kind == 'function_plot' &&
            visual.points.length > 1) ...[
          Semantics(
            label: '서버가 계산한 그래프 점 ${visual.points.length}개',
            image: true,
            child: SizedBox(
              height: 230,
              child: CustomPaint(painter: _PlotPainter(visual.points)),
            ),
          ),
          for (final mark in visual.plotMarks)
            Text('${mark['label']}: (${mark['x']}, ${mark['y']})'),
        ] else
          const Text('이 시각화는 아직 표시할 수 없어요.'),
        const SizedBox(height: 8),
        Text('계산으로 확인한 함수 변화', style: Theme.of(context).textTheme.bodySmall),
      ],
    );
  }
}

/// Draw only supplied points. Never evaluates model-generated code or formulas.
class _PlotPainter extends CustomPainter {
  _PlotPainter(this.points);
  final List<List<double>> points;
  @override
  void paint(Canvas canvas, Size size) {
    final xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
    final minX = xs.reduce(math.min),
        maxX = xs.reduce(math.max),
        minY = ys.reduce(math.min),
        maxY = ys.reduce(math.max);
    final dx = maxX - minX == 0 ? 1 : maxX - minX,
        dy = maxY - minY == 0 ? 1 : maxY - minY;
    final plot = Rect.fromLTWH(
      28,
      12,
      math.max(1, size.width - 40),
      math.max(1, size.height - 36),
    );
    Offset at(List<double> p) => Offset(
      plot.left + (p[0] - minX) / dx * plot.width,
      plot.bottom - (p[1] - minY) / dy * plot.height,
    );
    final grid = Paint()
      ..color = AppColors.border
      ..strokeWidth = 1;
    for (var i = 0; i <= 4; i++) {
      final x = plot.left + plot.width * i / 4,
          y = plot.top + plot.height * i / 4;
      canvas.drawLine(Offset(x, plot.top), Offset(x, plot.bottom), grid);
      canvas.drawLine(Offset(plot.left, y), Offset(plot.right, y), grid);
    }
    final axis = Paint()
      ..color = AppColors.muted
      ..strokeWidth = 1.2;
    if (minX <= 0 && maxX >= 0) {
      final x = at([0, minY]).dx;
      canvas.drawLine(Offset(x, plot.top), Offset(x, plot.bottom), axis);
    }
    if (minY <= 0 && maxY >= 0) {
      final y = at([minX, 0]).dy;
      canvas.drawLine(Offset(plot.left, y), Offset(plot.right, y), axis);
    }
    final pen = Paint()
      ..color = AppColors.accent
      ..strokeWidth = 2
      ..style = PaintingStyle.stroke;
    for (var i = 1; i < points.length; i++) {
      final a = at(points[i - 1]), b = at(points[i]);
      if ((points[i][0] - points[i - 1][0]).abs() <= dx / 80 &&
          (a.dy - b.dy).abs() < plot.height * .8) {
        canvas.drawLine(a, b, pen);
      }
    }
    final dot = Paint()..color = AppColors.accent;
    for (final p in points) {
      canvas.drawCircle(at(p), 1.6, dot);
    }
    void label(String value, Offset position) {
      final tp = TextPainter(
        text: TextSpan(
          text: value,
          style: const TextStyle(fontSize: 11, color: AppColors.muted),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      tp.paint(canvas, position);
    }

    label(minX.toStringAsFixed(1), Offset(plot.left, plot.bottom + 4));
    label(maxX.toStringAsFixed(1), Offset(plot.right - 24, plot.bottom + 4));
    label(maxY.toStringAsFixed(1), Offset(0, plot.top));
    label(minY.toStringAsFixed(1), Offset(0, plot.bottom - 12));
  }

  @override
  bool shouldRepaint(covariant _PlotPainter old) => old.points != points;
}
