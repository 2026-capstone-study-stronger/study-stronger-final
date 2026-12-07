import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/data/api_question_repository.dart';
import 'package:study_stronger/features/practice/practice_page.dart';
import 'package:study_stronger/models/practice.dart';
import 'package:study_stronger/navigation/app_navigation.dart';
import 'package:study_stronger/theme/app_components.dart';

http.Response json(Object data, [int status = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(data)), status);
const courses = {
  'items': [
    {'courseCode': 'A', 'courseName': '기하', 'rating': 1000},
    {'courseCode': 'B', 'courseName': '미적분', 'rating': 1000},
  ],
};
Map<String, dynamic> board(
  String code, {
  List<Object> items = const [],
  int? rank,
  int rating = 1000,
  bool more = false,
}) => {
  'courseCode': code,
  'items': items,
  'me': {'rank': rank, 'rating': rating},
  'hasMore': more,
};
Map<String, Object> row(int rank, String name, int rating, {bool me = false}) =>
    {'rank': rank, 'nickname': name, 'rating': rating, 'isMe': me};

Widget ranking(
  Future<http.Response> Function(http.Request) handler,
  ValueNotifier<AppTab> tab,
) {
  final client = ApiClient(
    config: const ApiConfig(baseUrl: 'https://example.test/api/v1'),
    accessToken: () => 'synthetic',
    client: MockClient((r) {
      expect(r.headers['authorization'], 'Bearer synthetic');
      expect(r.method, 'GET');
      return handler(r);
    }),
  );
  addTearDown(client.close);
  final demoCourse = ValueNotifier(PracticeCourse.commonMath);
  addTearDown(demoCourse.dispose);
  return MaterialApp(
    home: ValueListenableBuilder<AppTab>(
      valueListenable: tab,
      child: PracticePage(
        store: null,
        course: demoCourse,
        showRankings: true,
        rankingRepository: ApiQuestionRepository(client),
      ),
      builder: (_, selected, child) => AppNavigation(
        selectedTab: selected,
        selectTab: (t) => tab.value = t,
        showHistory: () {},
        onEvaluationViewed: (_) {},
        isCurrentPage: (_) => true,
        child: child!,
      ),
    ),
  );
}

void main() {
  testWidgets(
    'a late response cannot replace the selected course; re-entering fetches fresh scores',
    (t) async {
      final tab = ValueNotifier(AppTab.home);
      addTearDown(tab.dispose);
      final lateA = Completer<http.Response>();
      var catalogs = 0, requestsB = 0;
      await t.pumpWidget(
        ranking((r) async {
          if (r.url.path == '/api/v1/ratings') {
            catalogs++;
            return json(courses);
          }
          expect(r.url.path, '/api/v1/ratings/leaderboard');
          expect(r.url.queryParameters['limit'], '20');
          expect(r.url.queryParameters['offset'], '0');
          if (r.url.queryParameters['courseCode'] == 'A') return lateA.future;
          requestsB++;
          return json(
            board(
              'B',
              rank: requestsB == 1 ? 12 : 8,
              rating: 1100 + requestsB,
              items: [row(1, '상위 회원', 1800)],
            ),
          );
        }, tab),
      );
      expect(catalogs, 0);
      tab.value = AppTab.ranking;
      await t.pump();
      await t.pump();
      expect(find.byType(LinearProgressIndicator), findsOneWidget);
      await t.tap(find.text('미적분'));
      await t.pumpAndSettle();
      lateA.complete(json(board('A')));
      await t.pumpAndSettle();
      expect(find.text('12위 · 1101점'), findsOneWidget);
      expect(find.text('상위 회원'), findsOneWidget);
      expect(find.text('순위 미산정 · 1000점'), findsNothing);
      tab.value = AppTab.problems;
      await t.pump();
      tab.value = AppTab.ranking;
      await t.pumpAndSettle();
      expect(catalogs, 2);
      expect(find.text('8위 · 1102점'), findsOneWidget);
    },
  );

  testWidgets(
    'retry the catalog, display an unranked empty course, and retry the same next page',
    (t) async {
      final tab = ValueNotifier(AppTab.ranking);
      addTearDown(tab.dispose);
      var catalogs = 0, nextAttempts = 0;
      await t.pumpWidget(
        ranking((r) async {
          if (r.url.path.endsWith('/ratings')) {
            return ++catalogs == 1 ? json({}, 503) : json(courses);
          }
          final q = r.url.queryParameters;
          if (q['courseCode'] == 'A') return json(board('A'));
          if (q['offset'] == '0') {
            return json(
              board(
                'B',
                rank: 2,
                rating: 1212,
                items: [row(1, '앞 회원', 1240)],
                more: true,
              ),
            );
          }
          expect(q['offset'], '1');
          return ++nextAttempts == 1
              ? json({}, 503)
              : json(
                  board(
                    'B',
                    rank: 2,
                    rating: 1212,
                    items: [row(2, '내 닉네임', 1212, me: true)],
                  ),
                );
        }, tab),
      );
      await t.pumpAndSettle();
      await t.tap(find.text('다시 시도'));
      await t.pumpAndSettle();
      expect(find.text('순위 미산정 · 1000점'), findsOneWidget);
      expect(find.textContaining('아직 이 과목에'), findsOneWidget);
      await t.tap(find.text('미적분'));
      await t.pumpAndSettle();
      await t.tap(find.text('더 보기'));
      await t.pumpAndSettle();
      expect(find.text('앞 회원'), findsOneWidget);
      await t.tap(find.text('다시 시도'));
      await t.pumpAndSettle();
      expect(find.text('앞 회원'), findsOneWidget);
      final card = find.ancestor(
        of: find.text('내 닉네임'),
        matching: find.byType(AppCard),
      );
      expect(t.widget<AppCard>(card).selected, isTrue);
      expect(find.text('나'), findsOneWidget);
      expect(find.text('더 보기'), findsNothing);
      expect(nextAttempts, 2);
    },
  );
}
