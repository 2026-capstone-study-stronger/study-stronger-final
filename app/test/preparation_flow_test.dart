import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/app.dart';
import 'package:study_stronger/features/submissions/submission_form.dart';
import 'package:study_stronger/data/study_repository.dart';

import 'submission_flow_test.dart' as flow;

void main() {
  for (final size in [const Size(390, 844), const Size(320, 568)]) {
    testWidgets('query recovery and uncertain submission readback $size', (
      tester,
    ) async {
      await tester.binding.setSurfaceSize(size);
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(
        MyApp(
          createRepository: () =>
              InMemoryStudyRepository(withDemoRecords: true),
        ),
      );
      await tester.pumpAndSettle();
      await flow.tap(tester, '조회 상태 미리보기');
      await tester.ensureVisible(find.text('조회 실패'));
      await tester.tap(find.text('조회 실패'));
      await tester.pump();
      expect(find.text('목록을 불러오는 중이에요…'), findsOneWidget);
      await tester.pumpAndSettle();
      expect(find.text('목록을 불러오지 못했어요.'), findsOneWidget);
      await flow.tap(tester, '다시 불러오기');
      expect(find.text('미적분Ⅰ'), findsOneWidget);
      await flow.tap(tester, '빈 목록');
      expect(find.text('조회된 항목이 없어요.'), findsOneWidget);
      await flow.tap(tester, '다시 불러오기');
      final repo = InMemoryStudyRepository();
      addTearDown(repo.dispose);
      final session = flow.sessionFor(repo);
      await tester.pumpWidget(
        MaterialApp(
          home: SubmissionForm(
            repository: repo,
            session: session,
            attachmentService: flow.FakeAttachments(),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextFormField), '검수 기록');
      FocusManager.instance.primaryFocus?.unfocus();
      await tester.pumpAndSettle();
      await flow.tap(tester, '사진 · PDF 첨부');
      await flow.tap(tester, '전송 상태 미리보기');
      await flow.tap(tester, '제출 응답 유실');
      await flow.tap(tester, '산출물 제출하기');
      expect(find.text('제출 결과 확인'), findsOneWidget);
      expect(repo.submissions.records.length, 1);
      expect(
        tester.widget<TextFormField>(find.byType(TextFormField)).enabled,
        isFalse,
      );
      await flow.tap(tester, '제출 결과 확인');
      expect(find.text('채점 기록 상세'), findsOneWidget);
      expect(repo.submissions.records.length, 1);
      expect(tester.takeException(), isNull);
    });
  }
}
