enum ApiFailureKind {
  network,
  timeout,
  invalidResponse,
  rejected,
  integrationWaiting,
  outcomeUnknown,
}

class ApiFailure implements Exception {
  const ApiFailure(this.kind, this.message, {this.code, this.statusCode});
  final ApiFailureKind kind;
  final String message;
  final String? code;
  final int? statusCode;
  @override
  String toString() => message;
}
