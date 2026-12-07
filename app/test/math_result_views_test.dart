import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/api_submission_repository.dart';
import 'package:study_stronger/dev/math_rendering_preview.dart';
import 'package:study_stronger/features/history/history_page.dart';
import 'package:study_stronger/features/submissions/b3_transcription_page.dart';
import 'package:study_stronger/main_result_feedback_preview.dart';
import 'package:study_stronger/models/submission.dart';
import 'package:study_stronger/widgets/math_text.dart';

Finder formula(String tex) =>
    find.byWidgetPredicate((w) => w is Formula && w.tex == tex);

Future<void> press(WidgetTester t, Finder target) async {
  await t.ensureVisible(target);
  await t.pumpAndSettle();
  await t.tap(target);
  await t.pumpAndSettle();
}

void main() {
  testWidgets(
    'history reopens a saved single-result evaluation and its transcription evidence',
    (t) async {
      final raw = jsonDecode(mathPreviewResult) as Map<String, dynamic>;
      final repo = resultPreviewRepository(raw, mathPreviewTranscription);
      addTearDown(repo.dispose);
      final record = repo.submissions.records.single;
      // Historical single-result shape, not the newer items[] envelope.
      repo.submissions.publish(
        record.withStatus(
          SubmissionStatus.completed,
          evaluation: parseResult(raw),
        ),
      );
      await t.pumpWidget(MaterialApp(home: HistoryPage(repository: repo)));
      await press(t, find.byKey(ValueKey('history-card-${record.session.id}')));
      await press(t, find.text('평가 결과 확인'));
      expect(formula(r'f(x)=\sqrt{x}'), findsOneWidget);
      await press(t, find.text('1번 문항 피드백 보기'));
      expect(formula('F(4)-F(0)'), findsOneWidget);
      // Neither the student's incorrect sign nor the uncertain reading is fixed.
      expect(formula(r'\int_0^4\sqrt{x}\,dx=F(4)+F(0)'), findsWidgets);
      expect(find.textContaining('[판독 불가]'), findsWidgets);
      expect(
        repo.submissions.get(record.id).evaluation!.questions.single.grade,
        'B',
      );
      expect(t.takeException(), isNull);
    },
  );

  testWidgets(
    'transcription is rendered in read mode, editor receives the exact OCR text',
    (t) async {
      final repo = resultPreviewRepository(
        jsonDecode(mathPreviewResult),
        mathPreviewTranscription,
      );
      addTearDown(repo.dispose);
      final record = repo.submissions.records.single;
      const reading = r'\(\frac{1}{2}=3\) [판독 불가]';
      repo.submissions.publish(
        record.withStatus(SubmissionStatus.needsConfirm),
      );
      repo.submissions.updateTranscription(
        record.id,
        TranscriptionDraft(
          checks: [ReadingCheck(blockId: 'p1-b1', originalReading: reading)],
          questions: [],
        ),
      );
      await t.pumpWidget(
        MaterialApp(
          home: B3TranscriptionPage(repository: repo, id: record.id),
        ),
      );
      await press(t, find.text('확인할 부분 1'));
      expect(formula(r'\frac{1}{2}=3'), findsOneWidget);
      expect(find.textContaining('읽기 어려운 부분'), findsOneWidget);
      await press(t, find.text('간단 수정하기 ›'));
      expect(
        t.widget<EditableText>(find.byType(EditableText)).controller.text,
        reading,
      );
      expect(
        repo.submissions.transcription(record.id)!.checks.single.edited,
        isFalse,
      );
      expect(t.takeException(), isNull);
    },
  );
}
