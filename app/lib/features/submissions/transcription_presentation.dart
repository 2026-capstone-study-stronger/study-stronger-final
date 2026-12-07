/// Presentation only: preserve raw OCR content for editing and confirmation.
/// Do not strip mathematical intervals, matrix brackets or arbitrary comments.
class TranscriptionPresentation {
  TranscriptionPresentation(String raw)
    : text = raw.replaceAll(_notes, '').trim(),
      hasReadingNote = _notes.hasMatch(raw);

  static final _notes = RegExp(
    r'\[(?:판독[^\]\n]*|인식\s*(?:불가|메모)[^\]\n]*|읽을 수 없[^\]\n]*|첫 괄호[^\]\n]*적혀[^\]\n]*)\]',
  );
  final String text;
  final bool hasReadingNote;
}
