import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/data/api_evaluation_feedback_repository.dart';
import 'package:study_stronger/data/api_submission_repository.dart';
import 'package:study_stronger/models/submission.dart';

import 'result_feedback_connection_test.dart' as helpers;

Map<String, dynamic> details() => {
  'contractVersion': 'FEEDBACK_20261101',
  'version': 1,
  'status': 'COMPLETED',
  'needsReview': false,
  'mode': 'live',
  'payload':
      jsonDecode(File('assets/examples/feedback_live.json').readAsStringSync())
        ..['needsReview'] = false
        ..['grade'] = 'B',
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  Future<dynamic> load(Object? detailed) async {
    final response = helpers.arrayResult([
      helpers.fixture('evaluation_result'),
    ]);
    response['items'][0]['detailedFeedback'] = detailed;
    final api = helpers.fakeApi(result: response);
    try {
      return await ApiEvaluationFeedbackRepository(api).load(helpers.query);
    } finally {
      api.client.close();
    }
  }

  test('server detailed feedback preserves hints/model/visuals and evaluation evidence', () async {
    final bundle = (await load(details()))!;
    expect(bundle.feedback.hints.length, 3);
    expect(bundle.feedback.model, isNotNull);
    expect(bundle.feedback.concept, isNotNull);
    expect(bundle.evaluationDetails.criteria, isNotEmpty);
    expect(bundle.feedbackNotice, isNull);
    expect(bundle.isExample, isFalse);
    expect(bundle.feedback.needsReview, isTrue);
  });

  for (final status in ['FAILED', 'SKIPPED', 'PENDING']) {
    test(
      '$status detailed feedback preserves the independently saved grade',
      () async {
        final bundle = (await load({'status': status, 'payload': null}))!;
        expect(bundle.feedback.grade, 'B');
        expect(bundle.feedback.hints, isEmpty);
        expect(bundle.feedbackNotice, isNotNull);
      },
    );
  }

  test(
    'missing detail keeps 0.9 evaluation, mock detail is explicitly labelled',
    () async {
      expect((await load(null)).feedback.hints, isEmpty);
      final mock = details()..['mode'] = 'mock';
      expect((await load(mock)).feedbackNotice, contains('모의 첨삭'));
    },
  );

  test('wrong item/grade/version and malformed payload cannot replace real grading', () async {
    for (final value in [
      details()..['payload']['itemIndex'] = 2,
      details()..['payload']['grade'] = 'C',
      details()..['contractVersion'] = 'UNKNOWN',
      details()..['payload'] = {},
    ]) {
      final bundle = (await load(value))!;
      expect(bundle.feedback.grade, 'B');
      expect(bundle.feedback.hints, isEmpty);
      expect(bundle.feedbackNotice, contains('기존 평가 결과'));
    }
  });

  test('a failed/null question result does not hide a completed sibling', () {
    final response = helpers.arrayResult([
      helpers.fixture('evaluation_result'),
    ]);
    response['items'].add({'itemIndex': 1, 'status': 'FAILED', 'result': null});
    final result = parseResult(response);
    expect(result.questions.first.grade, 'B');
    expect(
      result.strength,
      contains(result.questions.first.feedback!.strength),
    );
    expect(
      result.nextAction,
      contains(result.questions.first.feedback!.nextAction),
    );
    expect(result.questions.last.status, QuestionEvaluationStatus.failed);
    expect(result.items.single.conceptCode, 'MATH-2022-CAL1-DIFF-006');
  });
}
