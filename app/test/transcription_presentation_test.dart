import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/features/submissions/transcription_presentation.dart';
import 'package:study_stronger/models/transcription.dart';

void main() {
  test('reading annotations are hidden without corrupting math or payload', () {
    const raw = r'x ∈ [0,1], \sqrt{x} [판독 불가]';
    final view = TranscriptionPresentation(raw);
    expect(view.text, r'x ∈ [0,1], \sqrt{x}');
    expect(view.hasReadingNote, isTrue);
    final draft = TranscriptionDraft(
      checks: [
        ReadingCheck(blockId: 'p1-b1', originalReading: raw, confirmed: true),
      ],
      questions: [],
    );
    expect(draft.checks.single.reading, raw);
    expect(draft.toConfirmationJson()['edits'], isEmpty);
    final edited = draft.updateReading(
      'p1-b1:block',
      reading: r'x ∈ [0,1]',
      confirmed: true,
    );
    expect(
      (edited.toConfirmationJson()['edits'] as List).single['content'],
      r'x ∈ [0,1]',
    );
  });

  test('only known annotations are hidden, not arbitrary bracket text', () {
    expect(TranscriptionPresentation('[첫 괄호의 a 위쪽에 4가 적혀 있음]').text, isEmpty);
    expect(TranscriptionPresentation('[인식 메모: 흐림]').text, isEmpty);
    const math = r'[a,b] + [행렬] + \left[1,2\right]';
    expect(TranscriptionPresentation(math).text, math);
    expect(TranscriptionPresentation(math).hasReadingNote, isFalse);
  });
}
