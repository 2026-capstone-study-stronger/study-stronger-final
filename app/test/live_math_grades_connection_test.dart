// Opt-in: creates/logs out one synthetic guest; never writes a grade.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:study_stronger/api/api_client.dart';
import 'package:study_stronger/api/api_failure.dart';
import 'package:study_stronger/data/math_grades_repository.dart';
import 'package:study_stronger/data/service_auth_repository.dart';

void main() {
  test('live separated-grade deployment check is read-only', () async {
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
    try {
      await auth.guestLogin();
      final repository = AuthMathGradesRepository(auth);
      final report = <String, dynamic>{
        'gradeWrites': 0,
        'syntheticGuestOnly': true,
      };
      try {
        final grades = await repository.load();
        report['separateGradesAvailable'] = true;
        expect(grades.hasEditableGrades, isFalse);
      } on ApiFailure catch (failure) {
        expect(failure.code, 'MATH_GRADES_DEPLOYMENT_REQUIRED');
        report['separateGradesAvailable'] = false;
        report['status'] = failure.code;
      }
      final file = File('artifacts/math-grades-deployment-20261117.json');
      await file.parent.create(recursive: true);
      await file.writeAsString(jsonEncode(report));
    } finally {
      try {
        await auth.logout();
      } finally {
        auth.dispose();
      }
    }
  }, skip: !const bool.fromEnvironment('RUN_LIVE_MATH_GRADES_CHECK'));
}
