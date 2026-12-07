import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/study_api.dart';
import 'package:study_stronger/data/service_auth_repository.dart';
import 'package:study_stronger/data/recall_bank_repository.dart';
import 'package:study_stronger/api/api_failure.dart';

void main() {
  test(
    'explicit single-guest 0.10 study storage and context smoke check',
    () async {
      final auth = ServiceAuthRepository(
        config: const ApiConfig(
          baseUrl: String.fromEnvironment(
            'API_BASE_URL',
            defaultValue: 'https://v010.15-134-69-148.sslip.io/api/v1',
          ),
          localDevelopment: false,
          timeout: Duration(seconds: 30),
        ),
      );
      final client = auth.createClient();
      try {
        final session = await auth.guestLogin();
        expect((await auth.me()).id, session.user.id);
        final api = StudyApi(client);
        final math = (await api.subjects()).items.singleWhere(
          (s) => s['code'] == 'MATH',
        );
        final units = (await api.units(math['subjectId'] as String)).items;
        final unit = units.firstWhere((u) => u['parentUnitId'] != null);
        final saved = await api.createSession(
          SessionCreateRequest(
            clientRequestId: newRequestId(),
            subjectId: math['subjectId'] as String,
            unitIds: [unit['unitId'] as String],
          ),
        );
        final id = saved['sessionId'] as String;
        final context = await client.request(
          'GET',
          '/sessions/$id/learning-context',
        );
        final candidates = await client.request(
          'GET',
          '/sessions/$id/review-candidates',
          query: {'difficulty': 'ALL', 'limit': '20'},
        );
        final questions = await client.request('GET', '/questions');
        final reviews = await client.request('GET', '/reviews');
        final recalls = await client.request('GET', '/recalls');
        expect(context['status'], 'NOT_CLASSIFIED');
        expect(candidates['availableCount'], 0);
        expect(questions['items'], isA<List>());
        expect(reviews['items'], isA<List>());
        expect(recalls['items'], isA<List>());
        final bank = ApiRecallBankRepository(client);
        final recallConfig = await bank.config();
        expect(recallConfig.available, isTrue);
        expect(recallConfig.types.length, 4);
        expect((await bank.history(id)).items, isEmpty);
        var contextNotReady = false;
        try {
          expect(await bank.concepts(id), isEmpty);
        } on ApiFailure catch (failure) {
          expect(failure.code, 'LEARNING_CONTEXT_NOT_READY');
          contextNotReady = true;
        }
        final report = {
          'singleGuestOnly': true,
          'context': context,
          'candidates': candidates,
          'questionCount': (questions['items'] as List).length,
          'reviewCount': (reviews['items'] as List).length,
          'recallCount': (recalls['items'] as List).length,
          'recallBankAvailable': recallConfig.available,
          'recallBankTypes': recallConfig.types.map((t) => t.code).toList(),
          'recallBankUnclassifiedContextBlocked': contextNotReady,
        };
        final file = File('artifacts/v010-single-guest-report.json');
        await file.parent.create(recursive: true);
        await file.writeAsString(jsonEncode(report));
      } finally {
        try {
          await auth.logout();
        } finally {
          client.close();
          auth.dispose();
        }
      }
    },
    skip: !const bool.fromEnvironment('RUN_LIVE_V010_CHECK'),
  );
}
