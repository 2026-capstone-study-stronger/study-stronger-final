import 'package:flutter/material.dart';

import '../../models/detailed_feedback.dart';
import '../../theme/app_theme.dart';
import '../../widgets/math_text.dart';

Color markColor(String kind) => switch (kind) {
  'GOOD' => AppColors.success,
  'CHECK' => const Color(0xFF51728B),
  _ => AppColors.error,
};

class FeedbackSource extends StatelessWidget {
  const FeedbackSource({
    super.key,
    required this.bundle,
    required this.page,
    required this.onMark,
    this.selected,
  });
  final FeedbackBundle bundle;
  final int page;
  final String? selected;
  final ValueChanged<String> onMark;
  @override
  Widget build(BuildContext context) {
    final source = bundle.pages.where((p) => p.number == page).firstOrNull;
    final blocks = bundle.blocks.where((b) => b.page == page).toList();
    final marks = bundle.feedback.marks;
    if (source == null) {
      return const Text('풀이 이미지가 아직 제공되지 않았어요. 아래 인용문으로 확인해주세요.');
    }
    if (source.bytes == null && !source.isIllustration) {
      return const Text('쪽 이미지를 불러오지 못했어요. 아래 인용문으로 확인해주세요.');
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (source.isIllustration)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Text(
              '표시 연습용으로 재구성한 풀이 · 원본 사진이 아닙니다.',
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ),
        ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: DecoratedBox(
            decoration: BoxDecoration(
              color: Colors.white,
              border: Border.all(color: AppColors.border),
            ),
            child: AspectRatio(
              aspectRatio: source.width / source.height,
              child: Stack(
                children: [
                  if (source.bytes != null)
                    Positioned.fill(
                      child: Image.memory(
                        source.previewBytes!,
                        fit: BoxFit.fill,
                        errorBuilder: (_, _, _) => const Center(
                          child: Text('이미지를 표시하지 못했어요. 인용문을 확인해주세요.'),
                        ),
                      ),
                    ),
                  if (source.isIllustration)
                    const Positioned.fill(
                      child: CustomPaint(painter: _PaperPainter()),
                    ),
                  LayoutBuilder(
                    builder: (context, c) => Stack(
                      children: [
                        for (final block in blocks.where((b) => b.bbox != null))
                          Positioned(
                            left: block.bbox![0] * c.maxWidth,
                            top: block.bbox![1] * c.maxHeight,
                            width:
                                (block.bbox![2] - block.bbox![0]) * c.maxWidth,
                            height:
                                (block.bbox![3] - block.bbox![1]) * c.maxHeight,
                            child: _Region(
                              block: block,
                              mark: marks
                                  .where((m) => m.blockId == block.id)
                                  .firstOrNull,
                              selected: selected == block.id,
                              illustration: source.isIllustration,
                              onTap: () => onMark(block.id),
                            ),
                          ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
        const SizedBox(height: 12),
        for (final mark in marks.where(
          (m) => blocks.any((b) => b.id == m.blockId),
        ))
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              key: ValueKey('mark-${mark.blockId}'),
              onPressed: () => onMark(mark.blockId),
              icon: Icon(
                Icons.location_on_outlined,
                color: markColor(mark.kind),
                size: 18,
              ),
              label: Text(
                mark.label,
                style: TextStyle(color: markColor(mark.kind)),
              ),
            ),
          ),
        if (marks.any(
          (m) => !bundle.blocks.any((b) => b.id == m.blockId && b.bbox != null),
        ))
          const Text('일부 표시의 위치 정보가 없어요. 아래 진단의 인용문으로 확인해주세요.'),
        if (selected != null && blocks.any((b) => b.id == selected))
          DecoratedBox(
            decoration: BoxDecoration(
              color: AppColors.selected,
              borderRadius: BorderRadius.circular(8),
            ),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: MathText(blocks.firstWhere((b) => b.id == selected).text),
            ),
          ),
      ],
    );
  }
}

class _Region extends StatelessWidget {
  const _Region({
    required this.block,
    required this.mark,
    required this.selected,
    required this.illustration,
    required this.onTap,
  });
  final FeedbackBlock block;
  final FeedbackMark? mark;
  final bool selected, illustration;
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) {
    final color = mark == null ? AppColors.accent : markColor(mark!.kind);
    return Semantics(
      label: mark?.label ?? '풀이 줄',
      button: true,
      selected: selected,
      child: GestureDetector(
        onTap: onTap,
        behavior: HitTestBehavior.opaque,
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 4),
          alignment: Alignment.centerLeft,
          decoration: BoxDecoration(
            color: mark == null && !selected
                ? null
                : color.withValues(alpha: .09),
            border: mark == null && !selected
                ? null
                : Border.all(color: color, width: selected ? 2.5 : 1.2),
            borderRadius: BorderRadius.circular(6),
          ),
          child: illustration
              ? SingleChildScrollView(
                  child: MathText(
                    block.text,
                    style: const TextStyle(fontSize: 13),
                  ),
                )
              : null,
        ),
      ),
    );
  }
}

class _PaperPainter extends CustomPainter {
  const _PaperPainter();
  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawColor(const Color(0xFFFFFEFA), BlendMode.src);
    final paint = Paint()
      ..color = const Color(0xFFECEEF3)
      ..strokeWidth = 1;
    for (double y = 24; y < size.height; y += 24) {
      canvas.drawLine(Offset(0, y), Offset(size.width, y), paint);
    }
  }

  @override
  bool shouldRepaint(covariant _PaperPainter oldDelegate) => false;
}
