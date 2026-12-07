import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../navigation/app_overlays.dart';
import '../../theme/b3_layout.dart';

/// Original question and explanation assets use the same authenticated transport.
class QuestionAssetView extends StatefulWidget {
  const QuestionAssetView({super.key, required this.load, required this.path});
  final Future<Uint8List> Function(String path) load;
  final String path;
  @override
  State<QuestionAssetView> createState() => _QuestionAssetState();
}

class _QuestionAssetState extends State<QuestionAssetView> {
  late Future<Uint8List> bytes = widget.load(widget.path);
  @override
  void didUpdateWidget(covariant QuestionAssetView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.path != widget.path || oldWidget.load != widget.load) {
      bytes = widget.load(widget.path);
    }
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<Uint8List>(
    future: bytes,
    builder: (context, snap) {
      if (snap.hasError) {
        return B3Card(
          child: TextButton(
            onPressed: () => setState(() => bytes = widget.load(widget.path)),
            child: const Text('이미지 다시 불러오기'),
          ),
        );
      }
      if (!snap.hasData) {
        return const SizedBox(
          height: 100,
          child: Center(child: CircularProgressIndicator()),
        );
      }
      final display = Uint8List.fromList(snap.data!);
      return B3Card(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Image.memory(
              display,
              fit: BoxFit.contain,
              errorBuilder: (_, _, _) =>
                  const Text('이미지를 표시하지 못했어요. 파일을 다시 확인해주세요.'),
            ),
            TextButton(
              onPressed: () => showDialog<void>(
                context: context,
                builder: (ctx) => AppAlertDialog(
                  title: const Text('원본 이미지'),
                  content: SizedBox(
                    width: 320,
                    height: 360,
                    child: InteractiveViewer(
                      minScale: .5,
                      maxScale: 6,
                      child: Image.memory(
                        display,
                        fit: BoxFit.contain,
                        errorBuilder: (_, _, _) =>
                            const Text('이미지를 표시하지 못했어요.'),
                      ),
                    ),
                  ),
                  actions: [
                    TextButton(
                      onPressed: () => Navigator.pop(ctx),
                      child: const Text('닫기'),
                    ),
                  ],
                ),
              ),
              child: const Text('이미지 확대하기'),
            ),
          ],
        ),
      );
    },
  );
}
