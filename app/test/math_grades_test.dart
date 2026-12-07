import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/data/math_grades_repository.dart';
import 'package:study_stronger/data/service_auth_repository.dart';
import 'package:study_stronger/features/profile/math_grades_controller.dart';
import 'package:study_stronger/features/profile/math_grades_pages.dart';
import 'package:study_stronger/models/math_grades.dart';
import 'package:study_stronger/models/service_auth.dart';
import 'package:study_stronger/theme/app_theme.dart';

import 'api010_fixtures.dart';

Map<String, dynamic> gradeJson() => {
  'SCHOOL': {'grade': 3, 'gradeScale': 5, 'examDate': null},
  'MOCK': {'grade': 6, 'gradeScale': 9, 'examDate': '2026-09-02'},
  'CSAT': {'grade': 2, 'gradeScale': 9, 'examDate': '2025-11-13'},
};
MathGrades stored() => MathGrades.fromJson(gradeJson());
http.Response json(Object data, [int status = 200]) => http.Response(
  jsonEncode(data),
  status,
  headers: {'content-type': 'application/json; charset=utf-8'},
);
ServiceAuthRepository authFor(
  Future<http.Response> Function(http.Request) private,
) => ServiceAuthRepository(
  config: const ApiConfig(
    baseUrl: serverBase,
    developmentToken: 'must-not-send',
  ),
  client: MockClient(
    (r) async => r.url.path.endsWith('/connection')
        ? json({'apiVersion': '0.10.0'})
        : json(sessionJson(), 201),
  ),
  authenticatedClientFactory: () => MockClient(private),
);

class GradeDouble extends MemoryMathGradesRepository {
  GradeDouble({super.initial});
  final writes = <MathGradesPatch>[];
  Object? saveError, readError;
  bool loseSave = false;
  @override
  Future<MathGrades> load() async {
    if (readError != null) throw readError!;
    return super.load();
  }

  @override
  Future<MathGrades> save(MathGradesPatch patch) async {
    writes.add(patch);
    if (saveError != null) throw saveError!;
    final value = await super.save(patch);
    if (loseSave) {
      throw const ApiFailure(ApiFailureKind.outcomeUnknown, '응답 확인 필요');
    }
    return value;
  }
}

Future<void> press(WidgetTester t, String label) async {
  final f = find.text(label).last;
  await t.ensureVisible(f);
  await t.tap(f);
  await t.pumpAndSettle();
}

Future<void> target(WidgetTester t, Key key) async {
  final f = find.byKey(key);
  await t.ensureVisible(f);
  await t.tap(f);
  await t.pumpAndSettle();
}

Future<void> open(
  WidgetTester t,
  MathGradesRepository repository, {
  double scale = 1,
  bool signup = false,
}) async {
  await t.binding.setSurfaceSize(const Size(320, 568));
  addTearDown(() => t.binding.setSurfaceSize(null));
  await t.pumpWidget(
    MaterialApp(
      theme: AppTheme.light,
      builder: (_, child) => MediaQuery(
        data: MediaQueryData(textScaler: TextScaler.linear(scale)),
        child: child!,
      ),
      home: Builder(
        builder: (context) => Scaffold(
          body: TextButton(
            onPressed: () => Navigator.push(
              context,
              mathGradesEditorRoute(repository, signup: signup),
            ),
            child: const Text('성적 열기'),
          ),
        ),
      ),
    ),
  );
  await press(t, '성적 열기');
}

void main() {
  test('original scale, null and genuine calendar dates remain distinct', () {
    final grades = stored();
    expect(grades.school!.scale, 5);
    expect(grades.mock!.scale, 9);
    expect(grades.school!.grade, 3);
    expect(grades.mock!.grade, 6);
    expect(validMathExamDate('2024-02-29'), isTrue);
    for (final date in ['2025-02-29', '2026-04-31', '2026-9-2', '']) {
      expect(validMathExamDate(date), isFalse);
    }
    expect(
      () => MathGrades.fromJson({
        ...gradeJson(),
        'MOCK': {'grade': 3, 'gradeScale': 5},
      }),
      throwsFormatException,
    );
    expect(
      () => MathGrades.fromJson({
        ...gradeJson(),
        'SCHOOL': {'grade': 3.0, 'gradeScale': 5},
      }),
      throwsFormatException,
    );
    expect(() => MathGrades.fromJson({'SCHOOL': null}), throwsFormatException);
    expect(ServiceUser.fromJson(userJson()).mathGrades, isNull);
    expect(
      ServiceUser.fromJson({
        ...userJson(),
        'mathGrades': {'SCHOOL': null, 'MOCK': null, 'CSAT': null},
      }).mathGrades!.hasEditableGrades,
      isFalse,
    );
  });

  test(
    'partial update or deletion never overwrites another type or CSAT',
    () async {
      final repo = MemoryMathGradesRepository(initial: stored());
      await repo.save(
        MathGradesPatch({MathExamType.mock: MathGrade(grade: 4, scale: 9)}),
      );
      final next = await repo.save(
        MathGradesPatch({MathExamType.school: null}),
      );
      expect(next.school, isNull);
      expect(next.mock!.grade, 4);
      expect(next.csat, stored().csat);
      expect(
        () => MathGradesPatch({MathExamType.csat: null}),
        throwsFormatException,
      );
    },
  );

  test('untouched empty card is omitted and newly enabled card has no grade or school scale default', () async {
    final c = MathGradesController(MemoryMathGradesRepository());
    addTearDown(c.dispose);
    await c.load();
    expect(c.dirty, isFalse);
    expect(c.patch().toJson(), isEmpty);
    c.enable(MathExamType.school, true);
    expect(c.drafts[MathExamType.school]!.scale, isNull);
    expect(c.drafts[MathExamType.school]!.grade, isNull);
    expect(await c.save(), isNull);
    expect(c.errors(MathExamType.school), contains('scale'));
    c.scale(MathExamType.school, 9);
    c.grade(MathExamType.school, 8);
    c.scale(MathExamType.school, 5);
    expect(c.drafts[MathExamType.school]!.grade, isNull);
    c.grade(MathExamType.school, 3);
    c.date(MathExamType.school, '2026-02-30');
    expect(await c.save(), isNull);
    c.date(MathExamType.school, ' ');
    expect(c.patch().toJson(), {
      'SCHOOL': {'grade': 3, 'gradeScale': 5, 'examDate': null},
    });
    c.enable(MathExamType.school, false);
    expect(c.patch().toJson(), isEmpty);
  });

  test('definitive failure retains draft, clearing a date sends null and only changed kind', () async {
    final repo = GradeDouble(initial: stored())
      ..saveError = const ApiFailure(
        ApiFailureKind.rejected,
        '입력 확인',
        statusCode: 400,
      );
    final c = MathGradesController(repo);
    addTearDown(c.dispose);
    await c.load();
    c.date(MathExamType.mock, '');
    expect(await c.save(), isNull);
    expect(c.drafts[MathExamType.mock]!.date, '');
    expect(c.pending, isFalse);
    expect(c.editable, isTrue);
    expect(repo.writes.single.toJson(), {
      'MOCK': {'grade': 6, 'gradeScale': 9, 'examDate': null},
    });
    repo.saveError = null;
    final result = await c.save();
    expect(result!.school, stored().school);
    expect(result.csat, stored().csat);
  });

  test('unknown save freezes edits and readback acknowledges without another write', () async {
    final repo = GradeDouble(initial: stored())..loseSave = true;
    final c = MathGradesController(repo);
    addTearDown(c.dispose);
    await c.load();
    c.grade(MathExamType.mock, 4);
    await c.save();
    expect(c.pending, isTrue);
    c.grade(MathExamType.mock, 8);
    expect(c.drafts[MathExamType.mock]!.grade, 4);
    final result = await c.save();
    expect(result!.mock!.grade, 4);
    expect(repo.writes.length, 1);
    expect(c.pending, isFalse);
  });

  test('missing deployment never falls back to legacy grade PATCH', () async {
    var patches = 0;
    final auth = authFor((r) async {
      if (r.method == 'PATCH') patches++;
      return json(userJson());
    });
    addTearDown(auth.dispose);
    await auth.guestLogin();
    final repo = AuthMathGradesRepository(auth);
    await expectLater(
      repo.load(),
      throwsA(
        isA<ApiFailure>().having(
          (e) => e.code,
          'code',
          'MATH_GRADES_DEPLOYMENT_REQUIRED',
        ),
      ),
    );
    await expectLater(
      repo.save(MathGradesPatch({MathExamType.school: null})),
      throwsA(isA<ApiFailure>()),
    );
    expect(patches, 0);
  });

  test('runtime Bearer PATCH uses only mathGrades and installs acknowledged profile', () async {
    final requests = <http.Request>[];
    final auth = authFor((r) async {
      requests.add(r);
      expect(r.headers['authorization'], 'Bearer access-one');
      expect(r.headers['x-study-token'], isNull);
      final g = gradeJson();
      if (r.method == 'PATCH') {
        expect(jsonDecode(r.body), {
          'mathGrades': {'SCHOOL': null},
        });
        g['SCHOOL'] = null;
      }
      return json({...userJson(), 'mathGrades': g});
    });
    addTearDown(auth.dispose);
    await auth.guestLogin();
    final repo = AuthMathGradesRepository(auth);
    await repo.load();
    final saved = await repo.save(MathGradesPatch({MathExamType.school: null}));
    expect(saved.mock!.grade, 6);
    expect(saved.csat!.grade, 2);
    expect(auth.session!.user.mathGrades!.school, isNull);
    expect(requests.length, 2);
  });

  test(
    'late profile response after logout cannot install old grades',
    () async {
      final gate = Completer<http.Response>();
      final auth = authFor(
        (r) async => r.method == 'POST' ? http.Response('', 204) : gate.future,
      );
      addTearDown(auth.dispose);
      await auth.guestLogin();
      final repo = AuthMathGradesRepository(auth);
      final pending = repo.load();
      final rejected = expectLater(pending, throwsA(isA<ApiFailure>()));
      await Future<void>.delayed(Duration.zero);
      await auth.logout();
      gate.complete(json({...userJson(), 'mathGrades': gradeJson()}));
      await rejected;
      expect(auth.session, isNull);
    },
  );

  test(
    'signup adds optional separated grades without changing consent or ticket',
    () async {
      Map<String, dynamic>? body;
      final auth = authFor((r) async {
        body = jsonDecode(r.body) as Map<String, dynamic>;
        return json({
          ...sessionJson('member'),
          'user': {...userJson(guest: false), 'mathGrades': gradeJson()},
        });
      });
      addTearDown(auth.dispose);
      await auth.guestLogin();
      await auth.signup(
        ticket: SignupTicket(
          'registration-test',
          DateTime(2035),
          auth.accountRevision,
        ),
        nickname: '학생',
        policies: const [],
        accepted: const {},
        mathGrades: MathGradesPatch({
          MathExamType.school: MathGrade(grade: 3, scale: 5),
        }),
      );
      expect(body!['mathGrades'], {
        'SCHOOL': {'grade': 3, 'gradeScale': 5, 'examDate': null},
      });
      expect(body!['registrationToken'], 'registration-test');
      expect(body!['consents'], isEmpty);
      expect(auth.session!.user.mathGrades!.school!.scale, 5);
    },
  );

  for (final scale in [1.0, 2.0]) {
    testWidgets(
      'school and mock can be entered without losing input on a small screen scale $scale',
      (t) async {
        final repo = GradeDouble()
          ..saveError = const ApiFailure(
            ApiFailureKind.rejected,
            '입력을 다시 확인해주세요.',
            statusCode: 400,
          );
        await open(t, repo, scale: scale);
        await target(t, const ValueKey('math-enable-SCHOOL'));
        await press(t, '○  5등급제');
        await target(t, const ValueKey('math-grade-SCHOOL'));
        await press(t, '3등급');
        await target(t, const ValueKey('math-enable-MOCK'));
        await target(t, const ValueKey('math-grade-MOCK'));
        await press(t, '6등급');
        final date = find.byKey(const ValueKey('math-date-MOCK-1'));
        await t.ensureVisible(date);
        await t.enterText(date, '2026-09-02');
        await press(t, '저장하기');
        expect(repo.writes.length, 1);
        expect(find.text('3등급 ⌄'), findsOneWidget);
        expect(find.text('6등급 ⌄'), findsOneWidget);
        expect(t.takeException(), isNull);
        repo.saveError = null;
        await press(t, '저장하기');
        expect(find.text('성적 열기'), findsOneWidget);
        expect((await repo.load()).mock!.examDate, '2026-09-02');
      },
    );
  }

  testWidgets(
    'deleting only school asks once, cancel leaves data, confirm preserves mock and CSAT',
    (t) async {
      final repo = GradeDouble(initial: stored());
      await open(t, repo);
      await target(t, const ValueKey('math-enable-SCHOOL'));
      await press(t, '저장하기');
      expect(find.text('내신 성적을 삭제할까요?'), findsOneWidget);
      await press(t, '계속 수정');
      expect(repo.writes, isEmpty);
      await press(t, '저장하기');
      await press(t, '삭제하고 저장');
      expect(repo.writes.single.toJson(), {'SCHOOL': null});
      expect((await repo.load()).mock, stored().mock);
      expect((await repo.load()).csat, stored().csat);
    },
  );

  testWidgets(
    'skip preserves existing guest grades and unsaved exit asks before discarding',
    (t) async {
      final repo = GradeDouble(initial: stored());
      await open(t, repo, signup: true);
      await press(t, '나중에 입력하기');
      expect(repo.writes, isEmpty);
      expect((await repo.load()).school, stored().school);
      await press(t, '성적 열기');
      await target(t, const ValueKey('math-enable-SCHOOL'));
      await t.tap(find.byTooltip('뒤로'));
      await t.pumpAndSettle();
      expect(find.text('저장하지 않고 나갈까요?'), findsOneWidget);
      await press(t, '계속 수정');
      expect(find.text('나중에 입력하기'), findsOneWidget);
      await t.pumpWidget(const SizedBox());
      await t.pump();
    },
  );

  testWidgets(
    'unavailable deployment shows waiting, never presents a lowest grade as empty',
    (t) async {
      final repo = GradeDouble()
        ..readError = const ApiFailure(
          ApiFailureKind.integrationWaiting,
          '수학 성적 연결을 준비하고 있어요.',
        );
      await open(t, repo);
      expect(find.text('수학 성적 연결 준비 중'), findsOneWidget);
      expect(find.text('1등급'), findsNothing);
      expect(find.byKey(const ValueKey('math-enable-SCHOOL')), findsNothing);
      expect(
        t.widget<InkWell>(find.widgetWithText(InkWell, '저장하기')).onTap,
        isNull,
      );
      expect(repo.writes, isEmpty);
    },
  );
}
