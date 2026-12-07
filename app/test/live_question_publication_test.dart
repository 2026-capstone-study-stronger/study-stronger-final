import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/data/api_question_repository.dart';
import 'package:study_stronger/data/service_auth_repository.dart';
import 'package:study_stronger/data/session_store.dart';

const live = bool.fromEnvironment('RUN_QUESTION_PUBLICATION_LIVE');
const base = 'https://v010.15-134-69-148.sslip.io/api/v1';
const privateRoot =
    '/home/ubuntu/study-stronger-server/backups/question-publication-live-20261115';
const config = ApiConfig(
  baseUrl: base,
  localDevelopment: false,
  timeout: Duration(seconds: 30),
);

void main() {
  test(
    'real app guest transport loads approved bank images and server grades a pinned run',
    () async {
      final auth = ServiceAuthRepository(config: config);
      final client = auth.createClient();
      try {
        final session = await auth.guestLogin();
        expect((await auth.me()).id, session.user.id);
        final repo = ApiQuestionRepository(client);
        final page = await repo.list();
        expect(page.coverage?['total'], 2167);
        expect(page.coverage?['withCorrectRate'], 2167);
        expect(page.coverage?['published'], 2144);
        expect(page.coverage?['classified'], 2144);
        final question = page.items.first;
        expect(question.correctRate, isNotNull);
        expect(question.rateSource, isNotEmpty);
        final image = await repo.image(question.promptImages.first);
        expect(image.length, greaterThan(100));
        expect(image.take(8).toList(), [137, 80, 78, 71, 13, 10, 26, 10]);
        final run = await repo.start(question.id, newRequestId());
        final item = (run['items'] as List).single as Map;
        expect(item['questionVersionId'], question.json['questionVersionId']);
        final answer = question.format == 'CHOICE'
            ? question.choices.first['id'] as String
            : '0';
        final graded = await repo.answer(
          run['runId'] as String,
          item['itemId'] as String,
          answer,
        );
        expect(graded['status'], 'COMPLETED');
        final result = (graded['items'] as List).single as Map;
        expect(result['correctAnswer'], isA<String>());
        for (final image in result['explanationImages'] as List) {
          expect(
            (await repo.image((image as Map)['url'] as String)).length,
            greaterThan(100),
          );
        }
        await File('$privateRoot/flutter-live-bank.json').writeAsString(
          jsonEncode({
            'baseUrl': base,
            'guestLogin': true,
            'coverage': page.coverage,
            'image': true,
            'serverGrading': true,
            'questionId': question.id,
            'versionId': item['questionVersionId'],
            'explanationAfterSubmission': true,
          }),
        );
      } finally {
        await auth.logout();
        client.close();
        auth.dispose();
      }
    },
    skip: !live,
    timeout: const Timeout(Duration(minutes: 2)),
  );

  test(
    'real app restores its session and links evaluation recommendations and owned review completion',
    () async {
      final fixture = jsonDecode(
        await File('$privateRoot/app-live-fixture.private.json').readAsString(),
      ) as Map<String, dynamic>;
      final store = MemorySessionStore();
      store.value = await File('$privateRoot/verified-session.private.json')
          .readAsString();
      final auth = ServiceAuthRepository(config: config, store: store);
      final client = auth.createClient();
      try {
        expect(await auth.restore(), isNotNull);
        final repo = ApiQuestionRepository(client);
        final review = await repo.forReview(fixture['reviewId'] as String);
        expect(review.items, isNotEmpty);
        final run = await repo.start(
          fixture['questionId'] as String,
          newRequestId(),
          reviewId: fixture['reviewId'] as String,
        );
        final item = (run['items'] as List).single as Map;
        expect(item['questionVersionId'], fixture['questionVersionId']);
        final result = await repo.answer(
          run['runId'] as String,
          item['itemId'] as String,
          fixture['correctAnswer'] as String,
        );
        expect(result['correctCount'], 1);
        final schedules = await client.request('GET', '/reviews');
        expect(
          (schedules['items'] as List).any(
            (x) => (x as Map)['reviewId'] == fixture['reviewId'],
          ),
          false,
        );
        final recommendations = await repo.forSubmission(
          fixture['submissionId'] as String,
        );
        expect(recommendations.items, isNotEmpty);
        final question = recommendations.items.first;
        final evalRun = await repo.start(
          question.id,
          newRequestId(),
          sourceSubmissionId: fixture['submissionId'] as String,
        );
        expect(evalRun['sourceSubmissionId'], fixture['submissionId']);
        expect(
          ((evalRun['items'] as List).single as Map)['questionVersionId'],
          question.json['questionVersionId'],
        );
        await File('$privateRoot/flutter-live-review.json').writeAsString(
          jsonEncode({
            'baseUrl': base,
            'restoredLogin': true,
            'ownedReviewRecommendations': review.items.length,
            'sameQuestionVersion': true,
            'reviewCompleted': true,
            'evaluationRecommendations': recommendations.items.length,
            'sourceSubmissionPreserved': true,
          }),
        );
        if (store.value != null) {
          await File('$privateRoot/verified-session.private.json')
              .writeAsString(store.value!);
        }
      } finally {
        client.close();
        auth.dispose();
      }
    },
    skip: !live,
    timeout: const Timeout(Duration(minutes: 2)),
  );
}
