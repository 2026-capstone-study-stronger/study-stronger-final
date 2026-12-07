import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/app_dependencies.dart';
import 'package:study_stronger/data/in_memory_study_repository.dart';
import 'package:study_stronger/features/submissions/record_pages.dart';
import 'package:study_stronger/models/submission.dart';

import 'submission_flow_test.dart' as flow;

void main() {
  testWidgets(
    'presentation says three seconds and completes after three seconds',
    (tester) async {
      final repo =
          createPresentationStudyRepository() as InMemoryStudyRepository;
      addTearDown(repo.dispose);
      final record = (await tester.runAsync(
        () => repo.submissions.submit(
          session: flow.sessionFor(repo),
          title: '발표용 제출',
          content: '',
          type: OutputType.solution,
          attachments: [
            StudyAttachment(
              id: 'photo',
              name: 'study.jpg',
              bytes: Uint8List.fromList([1]),
            ),
          ],
          scenario: DemoScenario.normal,
        ),
      ))!;
      unawaited(repo.submissions.evaluate(record.id));
      await tester.pumpWidget(
        MaterialApp(
          home: EvaluationPage(repository: repo, id: record.id),
        ),
      );
      expect(find.textContaining('약 3초 후'), findsOneWidget);
      await tester.pump(const Duration(seconds: 2));
      expect(
        repo.submissions.get(record.id).status,
        SubmissionStatus.analyzing,
      );
      await tester.pump(const Duration(seconds: 1));
      await tester.pumpAndSettle();
      expect(
        repo.submissions.get(record.id).status,
        SubmissionStatus.completed,
      );
      expect(find.textContaining('약 35초 후'), findsNothing);
    },
  );
}
