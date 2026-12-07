import 'dart:typed_data';

import 'package:flutter/material.dart';

import 'evaluation_progress.dart';

import '../../data/study_repository.dart';
import '../../models/submission.dart';
import '../../navigation/app_overlays.dart';
import '../../theme/app_theme.dart';
import '../../theme/b3_components.dart';
import '../../theme/b3_layout.dart';
import '../../widgets/math_text.dart';
import 'transcription_image.dart';
import 'transcription_presentation.dart';

class _ConfirmItem {
  const _ConfirmItem({required this.label, this.check, this.question});
  final String label;
  final ReadingCheck? check;
  final FinalAnswerCheck? question;
  bool get done =>
      check?.confirmed ?? (question?.answer?.trim().isNotEmpty ?? false);
}

List<_ConfirmItem> _items(TranscriptionDraft draft) => [
  for (var i = 0; i < draft.checks.length; i++)
    _ConfirmItem(label: '확인할 부분 ${i + 1}', check: draft.checks[i]),
  for (final question in draft.questions)
    _ConfirmItem(label: '문항 ${question.label}', question: question),
];

class B3TranscriptionPage extends StatefulWidget {
  const B3TranscriptionPage({
    super.key,
    required this.repository,
    required this.id,
  });
  final StudyRepository repository;
  final String id;
  @override
  State<B3TranscriptionPage> createState() => _B3TranscriptionState();
}

class _B3TranscriptionState extends State<B3TranscriptionPage> {
  bool sending = false, all = false;
  String? error;
  void _open(int index) => Navigator.push(
    context,
    MaterialPageRoute<void>(
      builder: (_) => _ConfirmDetail(
        repository: widget.repository,
        id: widget.id,
        index: index,
      ),
    ),
  );
  Future<void> _send() async {
    if (sending) return;
    setState(() {
      sending = true;
      error = null;
    });
    try {
      await widget.repository.submissions.confirmTranscription(widget.id);
      if (mounted) Navigator.pop(context);
    } catch (_) {
      if (mounted) {
        setState(() => error = '확인 내용을 저장하지 못했어요. 입력은 유지했으니 다시 시도해주세요.');
      }
    } finally {
      if (mounted) setState(() => sending = false);
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.repository.submissions,
    builder: (context, _) {
      final draft = widget.repository.submissions.transcription(widget.id);
      if (draft == null ||
          widget.repository.submissions.get(widget.id).status !=
              SubmissionStatus.needsConfirm) {
        return B3Page(
          title: '읽은 내용 확인',
          child: b3Stack([
            b3Heading('확인할 내용이 없어요'),
            b3Caption('현재 평가 상태를 이전 화면에서 확인해주세요.'),
          ]),
        );
      }
      final items = _items(draft),
          completed = _items(draft).where((item) => item.done).length;
      final pending = items.indexWhere((item) => !item.done);
      final visible = all || draft.isComplete
          ? items
          : items.where((item) => !item.done).toList();
      return B3Page(
        title: '읽은 내용 확인',
        footer: [
          B3Button(
            radius: 18,
            label: sending
                ? '확인 내용 저장 중…'
                : draft.isComplete
                ? '확인하고 채점 시작하기'
                : '첫 확인 항목부터 살펴보기',
            onPressed: sending
                ? null
                : draft.isComplete
                ? _send
                : pending < 0
                ? null
                : () => _open(pending),
          ),
          b3Caption(
            draft.isComplete
                ? '채점 시작 전에도 다시 확인할 수 있어요.'
                : '확인이 필요한 항목부터 보여드려요.',
          ),
        ],
        child: b3Stack([
          b3Heading(
            draft.isComplete
                ? '확인이 모두 끝났어요'
                : '확인할 항목이 ${items.length - completed}개 있어요',
          ),
          b3Caption('확인 완료 $completed / ${items.length}'),
          ExcludedItemsNotice(
            record: widget.repository.submissions.get(widget.id),
          ),
          const B3Card(
            color: AppColors.warm,
            child: Text('숫자와 부호가 사진과 같은지 확인해주세요. 확인한 내용으로 채점해요.'),
          ),
          ClipRRect(
            borderRadius: BorderRadius.circular(10),
            child: LinearProgressIndicator(
              value: items.isEmpty ? 1 : completed / items.length,
              minHeight: 10,
              color: AppColors.action,
              backgroundColor: AppColors.border,
            ),
          ),
          for (final item in visible)
            B3Card(
              color: item.done ? AppColors.selected : Colors.white,
              onTap: sending ? null : () => _open(items.indexOf(item)),
              child: b3Stack([
                Row(
                  children: [
                    Expanded(child: b3Section(item.label)),
                    Text(
                      item.done ? '✓ 확인 완료' : '확인하기 ›',
                      style: const TextStyle(
                        fontSize: 12,
                        color: AppColors.accent,
                      ),
                    ),
                  ],
                ),
                b3Caption(
                  item.check == null
                      ? '최종 답 확인'
                      : '사진 ${item.check!.page} · 인식한 내용',
                ),
                MathText(
                  item.done
                      ? '인식한 내용을 확인했어요.'
                      : item.check == null
                      ? item.question!.question
                      : '사진과 인식한 내용을 비교해주세요.',
                  style: TextStyle(
                    color: item.done ? AppColors.accent : AppColors.muted,
                  ),
                ),
              ], spacing: 6),
            ),
          b3Link(
            all ? '확인할 항목만 보기 ›' : '전체 확인 항목 보기 (${items.length}개) ›',
            () => setState(() => all = !all),
          ),
          if (error != null)
            Text(error!, style: const TextStyle(color: AppColors.error)),
          if (draft.isExample) b3Caption('예시 인식 결과 · 실제 사진을 분석한 결과가 아니에요.'),
        ]),
      );
    },
  );
}

class _ConfirmDetail extends StatefulWidget {
  const _ConfirmDetail({
    required this.repository,
    required this.id,
    required this.index,
  });
  final StudyRepository repository;
  final String id;
  final int index;
  @override
  State<_ConfirmDetail> createState() => _ConfirmDetailState();
}

class _ConfirmDetailState extends State<_ConfirmDetail> {
  bool editing = false;
  Uint8List? _sourceBytes, _displayBytes;
  Uint8List? _image(ReadingCheck check) {
    final source = check.imageBytes;
    if (source != null) {
      // A read-only view cannot be sent to Chrome's image decoder. Keep the
      // original immutable and reuse one display copy for crop and enlargement.
      if (!identical(source, _sourceBytes)) {
        _sourceBytes = source;
        _displayBytes = Uint8List.fromList(source);
      }
      return _displayBytes;
    }
    final files = widget.repository.submissions.get(widget.id).attachments;
    final i = check.page - 1;
    return i >= 0 && i < files.length && !files[i].isPdf
        ? files[i].previewBytes
        : null;
  }

  void _done(TranscriptionDraft draft, _ConfirmItem item) {
    final store = widget.repository.submissions;
    if (item.check != null) {
      store.updateTranscription(
        widget.id,
        draft.updateReading(item.check!.key, confirmed: true),
      );
    }
    final nextItems = _items(store.transcription(widget.id)!);
    final next = nextItems.indexWhere((i) => !i.done);
    if (next < 0) {
      Navigator.pop(context);
      return;
    }
    Navigator.pushReplacement(
      context,
      MaterialPageRoute<void>(
        builder: (_) => _ConfirmDetail(
          repository: widget.repository,
          id: widget.id,
          index: next,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.repository.submissions,
    builder: (context, _) {
      final draft = widget.repository.submissions.transcription(widget.id)!;
      final items = _items(draft), item = _items(draft)[widget.index];
      final check = item.check,
          bytes = item.check == null ? null : _image(item.check!);
      final completed = items.where((i) => i.done).length;
      final display = check == null
          ? null
          : TranscriptionPresentation(check.reading);
      final valid = check != null
          ? display!.text.isNotEmpty && check.reading.length <= 20000
          : item.done;
      return B3Page(
        title: '${item.label} 확인',
        footer: [
          B3Button(
            radius: 18,
            label: '이 항목 확인 완료 → 다음',
            onPressed: valid ? () => _done(draft, item) : null,
          ),
          b3Caption('숫자·부호를 비교한 뒤 확인해주세요. 수정 내용은 채점에 반영돼요.'),
        ],
        child: b3Stack([
          b3Link(
            '$completed / ${items.length} 확인 완료 · 목록으로 돌아가기 ›',
            () => Navigator.pop(context),
          ),
          ClipRRect(
            borderRadius: BorderRadius.circular(8),
            child: LinearProgressIndicator(
              value: items.isEmpty ? 1 : completed / items.length,
              minHeight: 8,
              color: AppColors.action,
              backgroundColor: AppColors.border,
            ),
          ),
          if (check != null) ...[
            b3Caption(
              '사진 ${check.page} · ${check.bbox == null ? '원본 전체' : '확인이 필요한 부분'}',
            ),
            b3Section('이 부분이 맞게 읽혔나요?'),
            B3Card(
              radius: 16,
              padding: EdgeInsets.zero,
              selected: true,
              child: bytes == null
                  ? const Padding(
                      padding: EdgeInsets.all(16),
                      child: Text('연결된 사진이 없어요. 아래 인식한 내용을 확인해주세요.'),
                    )
                  : TranscriptionImage(bytes: bytes, bbox: check.bbox),
            ),
            if (bytes != null)
              b3Link(
                '사진 전체 보기 · 확대 ›',
                () => showDialog<void>(
                  context: context,
                  builder: (dialogContext) => AppAlertDialog(
                    title: Text('사진 ${check.page} 원본'),
                    content: SizedBox(
                      height: 360,
                      width: 320,
                      child: InteractiveViewer(
                        minScale: .5,
                        maxScale: 6,
                        child: Image.memory(bytes, fit: BoxFit.contain),
                      ),
                    ),
                    actions: [
                      TextButton(
                        onPressed: () => Navigator.pop(dialogContext),
                        child: const Text('닫기'),
                      ),
                    ],
                  ),
                ),
              ),
            B3Card(
              color: AppColors.warm,
              padding: const EdgeInsets.all(12),
              child: b3Stack([
                const Text(
                  '사진과 인식한 내용을 비교해주세요.',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                b3Caption('헷갈리는 부분은 사진 전체를 확대해서 확인해보세요.'),
              ], spacing: 4),
            ),
            B3Card(
              child: b3Stack([
                const Text(
                  '인식한 내용',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                if (editing)
                  TextFormField(
                    key: ValueKey('b3-reading-${check.key}'),
                    initialValue: check.reading,
                    maxLines: 5,
                    minLines: 2,
                    maxLength: 20000,
                    decoration: const InputDecoration(
                      labelText: '인식한 내용 간단 수정',
                    ),
                    onChanged: (text) =>
                        widget.repository.submissions.updateTranscription(
                          widget.id,
                          draft.updateReading(
                            check.key,
                            reading: text,
                            confirmed: false,
                          ),
                        ),
                  )
                else
                  MathText(
                    display!.text.isEmpty ? '이 부분을 읽지 못했어요.' : display.text,
                    selectable: true,
                    style: const TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                if (display!.hasReadingNote)
                  b3Caption('읽기 어려운 부분이 있어요. 사진을 확인하고 필요한 내용을 수정해주세요.'),
                b3Link(
                  editing ? '사진과 다시 비교해보세요' : '간단 수정하기 ›',
                  () => setState(() => editing = true),
                ),
              ], spacing: 8),
            ),
          ] else ...[
            b3Section('최종 답이 맞게 읽혔나요?'),
            B3Card(child: MathText(item.question!.question)),
            _B3AnswerEditor(
              question: item.question!,
              onChanged: (answer) =>
                  widget.repository.submissions.updateTranscription(
                    widget.id,
                    draft.answerQuestion(item.question!.itemIndex, answer),
                  ),
            ),
          ],
          if (draft.isExample) b3Caption('예시 인식 내용 · 실제 OCR 결과가 아니에요.'),
        ]),
      );
    },
  );
}

class _B3AnswerEditor extends StatefulWidget {
  const _B3AnswerEditor({required this.question, required this.onChanged});
  final FinalAnswerCheck question;
  final ValueChanged<String> onChanged;
  @override
  State<_B3AnswerEditor> createState() => _B3AnswerEditorState();
}

class _B3AnswerEditorState extends State<_B3AnswerEditor> {
  bool direct = false;
  @override
  Widget build(BuildContext context) => b3Stack([
    for (final choice in widget.question.choices)
      B3Card(
        key: ValueKey('b3-answer-${widget.question.itemIndex}-$choice'),
        selected: widget.question.answer == choice && !direct,
        onTap: () {
          setState(() => direct = false);
          widget.onChanged(choice);
        },
        child: MathText(
          '${widget.question.answer == choice && !direct ? '●' : '○'}  $choice',
        ),
      ),
    b3Link('직접 입력하기 ›', () => setState(() => direct = true)),
    if (direct || widget.question.choices.isEmpty)
      TextFormField(
        initialValue: widget.question.answer,
        maxLength: 256,
        decoration: const InputDecoration(labelText: '최종 답'),
        onChanged: widget.onChanged,
      ),
  ]);
}
