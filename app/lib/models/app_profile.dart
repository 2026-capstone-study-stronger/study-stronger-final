/// UI identity only. Preview/legacy identities are never service credentials.
class AppProfile {
  const AppProfile({
    required this.nickname,
    required this.preview,
    this.guest = false,
    this.guestExpiresAt,
    this.serviceUserId,
    this.serverConnectionLabel,
  });
  final String nickname;
  final bool preview, guest;
  final DateTime? guestExpiresAt;
  final String? serviceUserId, serverConnectionLabel;
  bool get serviceAuthenticated => serviceUserId != null;
  String get modeLabel => preview
      ? '예시 체험 · 메모리 보관'
      : serviceAuthenticated
      ? serverConnectionLabel ?? '개인 서버 연결 · 로그인은 현재 실행 동안 유지'
      : '기존 개발 서버 · 공통 사용자';
}
