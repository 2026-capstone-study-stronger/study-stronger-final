import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';

/// Crops server-provided page bytes using normalized page coordinates.
/// No remote URL or OCR detection is inferred by this widget.
class TranscriptionImage extends StatefulWidget {
  const TranscriptionImage({super.key, required this.bytes, this.bbox});
  final Uint8List bytes;
  final List<double>? bbox;
  @override
  State<TranscriptionImage> createState() => _ImageState();
}

class _ImageState extends State<TranscriptionImage> {
  ui.Image? _image;
  bool _failed = false;
  int _generation = 0;
  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant TranscriptionImage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.bytes, widget.bytes)) _load();
  }

  Future<void> _load() async {
    final generation = ++_generation;
    _failed = false;
    _image?.dispose();
    _image = null;
    try {
      final codec = await ui.instantiateImageCodec(
        // The web decoder requires a browser-compatible typed array.
        Uint8List.fromList(widget.bytes),
        targetWidth: 2000,
        allowUpscaling: false,
      );
      late final ui.Image image;
      try {
        image = (await codec.getNextFrame()).image;
      } finally {
        codec.dispose();
      }
      if (!mounted || generation != _generation) {
        image.dispose();
        return;
      }
      _image?.dispose();
      setState(() => _image = image);
    } catch (_) {
      if (mounted && generation == _generation) setState(() => _failed = true);
    }
  }

  @override
  void dispose() {
    _generation++;
    _image?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    if (_failed) return const Text('쪽 이미지를 표시할 수 없어요. 읽은 내용을 확인해주세요.');
    final image = _image;
    if (image == null) {
      return const SizedBox(
        height: 100,
        child: Center(child: CircularProgressIndicator()),
      );
    }
    final b = widget.bbox ?? [0.0, 0.0, 1.0, 1.0];
    final source = Rect.fromLTRB(
      b[0] * image.width,
      b[1] * image.height,
      b[2] * image.width,
      b[3] * image.height,
    );
    return Semantics(
      label: '확인이 필요한 쪽 이미지 영역',
      image: true,
      child: SizedBox(
        height: 140,
        width: double.infinity,
        child: CustomPaint(painter: _CropPainter(image, source)),
      ),
    );
  }
}

class _CropPainter extends CustomPainter {
  _CropPainter(this.image, this.source);
  final ui.Image image;
  final Rect source;
  @override
  void paint(Canvas canvas, Size size) {
    final fit = applyBoxFit(BoxFit.contain, source.size, size);
    final target = Alignment.center.inscribe(
      fit.destination,
      Offset.zero & size,
    );
    canvas.drawImageRect(
      image,
      source,
      target,
      Paint()..filterQuality = FilterQuality.medium,
    );
  }

  @override
  bool shouldRepaint(covariant _CropPainter old) =>
      old.image != image || old.source != source;
}
