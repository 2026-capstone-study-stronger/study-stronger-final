import '../api/api_failure.dart';
import '../models/math_grades.dart';
import 'service_auth_repository.dart';

abstract class MathGradesRepository {
  bool get isExample => false;
  Future<MathGrades> load();
  Future<MathGrades> save(MathGradesPatch patch);
}

class AuthMathGradesRepository implements MathGradesRepository {
  AuthMathGradesRepository(this.auth) : revision = auth.accountRevision;
  final ServiceAuthRepository auth;
  final int revision;
  @override
  bool get isExample => false;
  void _check() {
    if (auth.accountRevision != revision || auth.session == null) {
      throw const ApiFailure(
        ApiFailureKind.rejected,
        '로그인이 바뀌었어요. 다시 로그인해주세요.',
        statusCode: 401,
      );
    }
  }

  MathGrades _require(MathGrades? grades) =>
      grades ??
      (throw const ApiFailure(
        ApiFailureKind.integrationWaiting,
        '수학 성적 연결을 준비하고 있어요. 잠시 뒤 다시 확인해주세요.',
        code: 'MATH_GRADES_DEPLOYMENT_REQUIRED',
      ));
  @override
  Future<MathGrades> load() async {
    _check();
    final user = await auth.me();
    _check();
    return _require(user.mathGrades);
  }

  @override
  Future<MathGrades> save(MathGradesPatch patch) async {
    _check();
    final user = await auth.updateMathGrades(patch);
    _check();
    return _require(user.mathGrades);
  }
}

/// Explicit UI preview, owned by one preview profile. Never used as API fallback.
class MemoryMathGradesRepository implements MathGradesRepository {
  MemoryMathGradesRepository({MathGrades initial = const MathGrades()})
    : _grades = initial;
  MathGrades _grades;
  @override
  bool get isExample => true;
  @override
  Future<MathGrades> load() async => _grades;
  @override
  Future<MathGrades> save(MathGradesPatch patch) async =>
      _grades = _grades.apply(patch);
}

String mathGradesError(Object error) => error is ApiFailure
    ? error.statusCode == 401
          ? '로그인 연결이 만료됐어요. 다시 로그인해주세요.'
          : error.statusCode == 404 || error.statusCode == 405
          ? '수학 성적 연결을 준비하고 있어요. 잠시 뒤 다시 확인해주세요.'
          : error.message
    : '성적을 확인하지 못했어요. 입력한 내용은 그대로 유지돼요.';
