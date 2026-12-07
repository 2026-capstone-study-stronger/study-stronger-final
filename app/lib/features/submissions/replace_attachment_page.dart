import 'package:flutter/material.dart';

import '../../data/attachment_service.dart';
import '../../data/study_repository.dart';
import '../../models/submission.dart';
import 'learning_widgets.dart';
import 'cancel_evaluation_button.dart';
import 'pdf_attachment_flow.dart';

/// File selection and replacement are local examples, not actual OCR detection.
class ReplaceAttachmentPage extends StatefulWidget {
  const ReplaceAttachmentPage({
    super.key,
    required this.repository,
    required this.record,
    this.attachmentService,
  });
  final StudyRepository repository;
  final StudySubmission record;
  final AttachmentService? attachmentService;

  @override
  State<ReplaceAttachmentPage> createState() => _ReplaceAttachmentPageState();
}

class _ReplaceAttachmentPageState extends State<ReplaceAttachmentPage> {
  late final AttachmentService _service =
      widget.attachmentService ?? AttachmentService(allowSourcePdf: true);
  StudyAttachment? _replacement;
  late String _targetId = widget.record.attachments.first.id;
  bool _busy = false;
  String? _error;

  Future<void> _pick() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final selected = await _service.pick();
      if (!mounted) return;
      if (selected.isEmpty) return;
      if (selected.length != 1) {
        setState(() => _error = '바꿀 파일을 하나만 선택해주세요.');
        return;
      }
      final prepared = await preparePdfAttachments(
        context: context,
        repository: widget.repository,
        picked: selected,
        existing: widget.record.attachments
            .where((f) => f.id != _targetId)
            .toList(),
      );
      if (!mounted || prepared == null) return;
      AttachmentService.validateFiles(prepared);
      setState(() => _replacement = prepared.single);
    } catch (error) {
      if (mounted) {
        setState(
          () => _error = error is FormatException
              ? error.message
              : '파일을 읽지 못했어요. 다시 선택해주세요.',
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _save() async {
    final replacement = _replacement;
    if (_busy || replacement == null) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final result = await widget.repository.submissions.replaceAttachment(
        submissionId: widget.record.id,
        attachmentId: _targetId,
        replacement: replacement,
      );
      if (!mounted) return;
      widget.repository.submissions.evaluate(result.id);
      Navigator.pop(context, result);
    } catch (error) {
      if (mounted) {
        setState(
          () => _error = error is FormatException
              ? error.message
              : '파일을 교체하지 못했어요. 기록 상태를 확인한 뒤 다시 시도해주세요.',
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => LearningPage(
    title: '사진 확인 및 교체',
    child: learningStack([
      demoNotice,
      const Text(
        '확인할 파일을 살펴보세요',
        style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold),
      ),
      const Text('첫 번째 파일은 확인 대상 예시로 표시됩니다. 실제 흐림이나 인식 실패를 판별한 결과는 아니에요.'),
      for (var i = 0; i < widget.record.attachments.length; i++)
        learningPanel(widget.record.attachments[i].name, [
          Text(i == 0 ? '확인 대상 · 예시' : '판독 상태 미확인'),
          if (!widget.record.attachments[i].isPdf)
            Image.memory(
              widget.record.attachments[i].previewBytes,
              height: 140,
              fit: BoxFit.contain,
              errorBuilder: (_, _, _) => const Text('이미지를 표시할 수 없어요.'),
            )
          else
            const Text('PDF의 문제 쪽은 아직 확인할 수 없어요. 파일 단위로만 교체합니다.'),
          ChoiceChip(
            label: Text(
              _targetId == widget.record.attachments[i].id
                  ? '교체할 파일로 선택됨'
                  : '이 파일 교체',
            ),
            selected: _targetId == widget.record.attachments[i].id,
            onSelected: _busy
                ? null
                : (_) => setState(() {
                    _targetId = widget.record.attachments[i].id;
                    _replacement = null;
                  }),
          ),
        ]),
      OutlinedButton(
        onPressed: _busy ? null : _pick,
        child: const Text('새 사진 또는 PDF 선택'),
      ),
      if (_replacement != null)
        learningPanel('새로 선택한 파일', [
          Text(_replacement!.name),
          if (!_replacement!.isPdf)
            Image.memory(
              _replacement!.previewBytes,
              height: 120,
              fit: BoxFit.contain,
              errorBuilder: (_, _, _) => const Text('이미지를 표시할 수 없어요.'),
            ),
        ]),
      if (_error != null)
        Text(
          _error!,
          style: TextStyle(color: Theme.of(context).colorScheme.error),
        ),
      FilledButton(
        onPressed: _busy || _replacement == null ? null : _save,
        child: Text(_busy ? '처리 중…' : '교체하고 다시 평가하기'),
      ),
      if (widget.record.status == SubmissionStatus.recognitionFailed)
        CancelUnrecognizedEvaluationButton(
          repository: widget.repository,
          id: widget.record.id,
          disabled: _busy,
        ),
      const Text(
        '교체하면 새 예시 제출로 다시 평가합니다. 이전 제출은 보관돼요.',
        style: TextStyle(fontSize: 12),
      ),
    ]),
  );
}
