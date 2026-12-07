import 'package:flutter/material.dart';

import '../../widgets/math_text.dart';

import '../../data/study_repository.dart';
import '../../models/submission.dart';
import 'learning_widgets.dart';
import 'transcription_image.dart';
import '../../theme/b3_layout.dart';
import 'b3_transcription_page.dart';
import 'evaluation_progress.dart';

/// Confirmation UI reads a variable checklist; it does not infer OCR content.
class TranscriptionConfirmationPage extends StatefulWidget {
  const TranscriptionConfirmationPage({
    super.key,
    required this.repository,
    required this.id,
  });
  final StudyRepository repository;
  final String id;
  @override
  State<TranscriptionConfirmationPage> createState() => _ConfirmationState();
}

class _ConfirmationState extends State<TranscriptionConfirmationPage> {
  bool _sending = false;
  String? _error;
  @override
  Widget build(BuildContext context) => B3Scope.active(context)
      ? B3TranscriptionPage(repository: widget.repository, id: widget.id)
      : ListenableBuilder(
          listenable: widget.repository.submissions,
          builder: (context, _) {
            final store = widget.repository.submissions;
            final draft = store.transcription(widget.id);
            if (draft == null ||
                store.get(widget.id).status != SubmissionStatus.needsConfirm) {
              return LearningPage(
                title: '읽은 내용 확인',
                child: const Text('확인이 완료되었거나 더 이상 확인할 내용이 없어요.'),
              );
            }
            void update(TranscriptionDraft next) {
              if (!_sending) store.updateTranscription(widget.id, next);
            }

            return LearningPage(
              title: '읽은 내용 확인',
              child: learningStack([
                if (draft.isExample) demoNotice,
                ExcludedItemsNotice(record: store.get(widget.id)),
                const Text(
                  '확인이 필요한 곳을 살펴봐요',
                  style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold),
                ),
                if (draft.isExample)
                  const Text('읽은 내용과 표시 위치는 고정 예시입니다. 실제 파일을 분석한 결과가 아니에요.'),
                for (var i = 0; i < draft.checks.length; i++)
                  _ReadingCard(
                    key: ValueKey(draft.checks[i].key),
                    check: draft.checks[i],
                    index: i,
                    enabled: !_sending,
                    onChanged: (reading, confirmed) => update(
                      store
                          .transcription(widget.id)!
                          .updateReading(
                            draft.checks[i].key,
                            reading: reading,
                            confirmed: confirmed,
                          ),
                    ),
                  ),
                for (final q in draft.questions)
                  _AnswerCard(
                    key: ValueKey('answer-${q.itemIndex}'),
                    question: q,
                    enabled: !_sending,
                    onChanged: (answer) => update(
                      store
                          .transcription(widget.id)!
                          .answerQuestion(q.itemIndex, answer),
                    ),
                  ),
                if (_error != null)
                  Text(
                    _error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                FilledButton(
                  key: const ValueKey('transcription-submit'),
                  onPressed: !draft.isComplete || _sending
                      ? null
                      : () async {
                          setState(() {
                            _sending = true;
                            _error = null;
                          });
                          try {
                            await store.confirmTranscription(widget.id);
                            if (context.mounted) Navigator.pop(context);
                          } catch (_) {
                            if (mounted) {
                              setState(
                                () => _error =
                                    '확인 내용을 보내지 못했어요. 입력을 유지했으니 다시 시도해주세요.',
                              );
                            }
                          } finally {
                            if (mounted) setState(() => _sending = false);
                          }
                        },
                  child: Text(_sending ? '확인 내용 저장 중…' : '확인하고 평가 이어가기'),
                ),
                if (draft.isExample)
                  const Text(
                    '입력은 앱을 열어 둔 동안만 보관됩니다.',
                    style: TextStyle(fontSize: 12),
                  ),
              ]),
            );
          },
        );
}

class _ReadingCard extends StatelessWidget {
  const _ReadingCard({
    super.key,
    required this.check,
    required this.index,
    required this.enabled,
    required this.onChanged,
  });
  final ReadingCheck check;
  final int index;
  final bool enabled;
  final void Function(String?, bool) onChanged;
  @override
  Widget build(BuildContext context) => learningPanel(
    '읽은 내용 · 확인 ${index + 1}',
    [
      Text('${check.page}쪽 · 확인할 부분'),
      if (check.imageBytes != null)
        TranscriptionImage(bytes: check.imageBytes!, bbox: check.bbox)
      else
        const Text('쪽 이미지가 아직 연결되지 않았어요. 아래 읽은 내용을 확인해주세요.'),
      TextFormField(
        key: ValueKey(
          index == 0 ? 'transcription-reading' : 'transcription-reading-$index',
        ),
        initialValue: check.reading,
        enabled: enabled,
        minLines: 1,
        maxLines: 4,
        decoration: const InputDecoration(labelText: '읽은 내용 수정'),
        onChanged: (v) => onChanged(v, false),
      ),
      CheckboxListTile(
        key: ValueKey(
          index == 0
              ? 'transcription-confirm-reading'
              : 'transcription-confirm-reading-$index',
        ),
        contentPadding: EdgeInsets.zero,
        title: const Text('읽은 내용이 맞아요'),
        value: check.confirmed,
        onChanged: !enabled ? null : (v) => onChanged(null, v ?? false),
      ),
    ],
  );
}

class _AnswerCard extends StatefulWidget {
  const _AnswerCard({
    super.key,
    required this.question,
    required this.enabled,
    required this.onChanged,
  });
  final FinalAnswerCheck question;
  final bool enabled;
  final ValueChanged<String> onChanged;
  @override
  State<_AnswerCard> createState() => _AnswerState();
}

class _AnswerState extends State<_AnswerCard> {
  late bool _direct =
      widget.question.choices.isEmpty ||
      widget.question.answer != null &&
          !widget.question.choices.contains(widget.question.answer);
  late final _text = TextEditingController(
    text: _direct ? widget.question.answer : '',
  );
  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) =>
      learningPanel('${widget.question.label}번 최종 풀이 확인', [
        MathText(widget.question.question),
        Wrap(
          spacing: 8,
          children: [
            for (final answer in widget.question.choices)
              ChoiceChip(
                label: MathText(answer),
                selected: !_direct && widget.question.answer == answer,
                onSelected: !widget.enabled
                    ? null
                    : (_) {
                        setState(() => _direct = false);
                        widget.onChanged(answer);
                      },
              ),
            ChoiceChip(
              label: const Text('직접 입력'),
              selected: _direct,
              onSelected: !widget.enabled
                  ? null
                  : (_) {
                      setState(() => _direct = true);
                      widget.onChanged(_text.text);
                    },
            ),
          ],
        ),
        if (_direct)
          TextField(
            controller: _text,
            enabled: widget.enabled,
            onChanged: widget.onChanged,
            decoration: const InputDecoration(labelText: '최종 풀이 입력'),
          ),
      ]);
}
