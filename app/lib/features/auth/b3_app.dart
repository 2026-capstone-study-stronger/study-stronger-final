import 'package:flutter/material.dart';

import '../../app.dart';
import '../../app_dependencies.dart';
import '../../data/study_repository.dart';
import '../../data/api_study_repository.dart';
import '../../data/service_auth_repository.dart';
import '../../data/math_grades_repository.dart';
import '../../api/api_failure.dart';
import '../../api/study_api.dart';
import '../../models/app_profile.dart';
import '../../models/service_auth.dart';
import '../../theme/app_theme.dart';
import '../../theme/b3_components.dart';
import '../../navigation/app_overlays.dart';
import '../profile/math_grades_pages.dart';
import 'auth_controller.dart';

/// B3 entry. UI preview identities are kept separate from real service login.
class B3App extends StatefulWidget {
  const B3App({
    super.key,
    this.preview = false,
    this.createRepository = createStudyRepository,
    this.authRepository,
    this.allowLegacyConnection = true,
  });
  final bool preview;
  final StudyRepository Function() createRepository;
  final ServiceAuthRepository? authRepository;
  final bool allowLegacyConnection;
  @override
  State<B3App> createState() => _B3AppState();
}

class _B3AppState extends State<B3App> {
  AppProfile? _profile;
  int _generation = 0;
  late final ServiceAuthRepository _auth;
  bool _service = false, _authBusy = false;
  String? _authMessage;
  MathGradesRepository? _gradeRepository;
  MemoryMathGradesRepository _previewGrades = MemoryMathGradesRepository();

  @override
  void initState() {
    super.initState();
    _auth = widget.authRepository ?? ServiceAuthRepository.configured();
    _auth.addListener(_sessionChanged);
    if (!widget.preview) {
      _authBusy = true;
      _resume();
    }
  }

  void _openSession(ServiceSession session) {
    _service = true;
    _gradeRepository = AuthMathGradesRepository(_auth);
    _generation++;
    _profile = AppProfile(
      nickname: session.user.nickname,
      preview: false,
      guest: session.user.isGuest,
      guestExpiresAt: session.user.guestExpiresAt,
      serviceUserId: session.user.id,
    );
  }

  Future<void> _resume() async {
    try {
      final session = await _auth.restore();
      if (mounted && session != null) setState(() => _openSession(session));
    } catch (_) {
      if (mounted) {
        setState(() => _authMessage = '이전 로그인을 확인하지 못했어요. 연결 후 다시 시도해주세요.');
      }
    } finally {
      if (mounted) setState(() => _authBusy = false);
    }
  }

  void _sessionChanged() {
    if (mounted && _service && _auth.session == null) {
      setState(() {
        _profile = null;
        _service = false;
        _generation++;
        _gradeRepository = null;
        _authMessage = '로그인이 만료됐어요. 다시 로그인해주세요.';
      });
    }
  }

  Future<void> _guest() async {
    if (_authBusy) return;
    setState(() {
      _authBusy = true;
      _authMessage = null;
    });
    try {
      final session = await _auth.restore() ?? await _auth.guestLogin();
      if (!mounted) return;
      setState(() => _openSession(session));
    } on ApiFailure catch (error) {
      if (mounted) {
        setState(
          () => _authMessage = error.code == 'GUEST_LOGIN_DISABLED'
              ? '서버에서 게스트 체험을 아직 열지 않았어요.'
              : error.message,
        );
      }
    } catch (_) {
      if (mounted) {
        setState(() => _authMessage = '로그인 연결을 확인하지 못했어요. 다시 시도해주세요.');
      }
    } finally {
      if (mounted) setState(() => _authBusy = false);
    }
  }

  Future<void> _logout() async {
    final service = _service;
    _service = false;
    setState(() {
      _profile = null;
      _gradeRepository = null;
      _previewGrades = MemoryMathGradesRepository();
      _generation++;
      _authBusy = service;
      _authMessage = null;
    });
    if (!service) return;
    try {
      await _auth.logout();
    } catch (_) {
      if (mounted) {
        setState(() => _authMessage = '이 기기에서는 로그아웃했어요. 서버의 연결 종료는 확인하지 못했어요.');
      }
    } finally {
      if (mounted) setState(() => _authBusy = false);
    }
  }

  @override
  void dispose() {
    _auth.removeListener(_sessionChanged);
    if (widget.authRepository == null) _auth.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final profile = _profile;
    if (profile != null) {
      return MyApp(
        key: ValueKey(_generation),
        createRepository: widget.preview
            ? createPresentationStudyRepository
            : _service
            ? () => ApiStudyRepository(StudyApi(_auth.createClient()))
            : widget.createRepository,
        profile: profile,
        mathGradesRepository: widget.preview
            ? _previewGrades
            : _gradeRepository,
        onLogout: _logout,
        onPreviewUpgrade: (name) => setState(
          () => _profile = AppProfile(nickname: name, preview: true),
        ),
      );
    }
    return MaterialApp(
      title: '공부해야 강해짐',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light,
      home: WelcomePage(
        preview: widget.preview,
        mathGradesRepository: widget.preview ? _previewGrades : null,
        onServiceGuest: _guest,
        busy: _authBusy,
        message: _authMessage,
        allowLegacyConnection: widget.allowLegacyConnection,
        onEnter: (profile) => setState(() => _profile = profile),
      ),
    );
  }
}

class AuthLayout extends StatelessWidget {
  const AuthLayout({
    super.key,
    required this.title,
    required this.children,
    required this.footer,
  });
  final String title;
  final List<Widget> children, footer;
  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: Center(
        child: SizedBox(
          width: appViewportWidth,
          child: Column(
            children: [
              Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 24,
                  vertical: 18,
                ),
                child: Row(
                  children: [
                    if (Navigator.canPop(context))
                      BackButton(onPressed: () => Navigator.pop(context)),
                    Expanded(
                      child: Text(
                        title,
                        style: Theme.of(context).textTheme.titleLarge,
                      ),
                    ),
                  ],
                ),
              ),
              Expanded(
                child: SingleChildScrollView(
                  padding: const EdgeInsets.fromLTRB(24, 12, 24, 24),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    spacing: 16,
                    children: children,
                  ),
                ),
              ),
              Flexible(
                flex: 0,
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(24, 8, 24, 24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    spacing: 10,
                    children: footer,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    ),
  );
}

class WelcomePage extends StatelessWidget {
  const WelcomePage({
    super.key,
    required this.preview,
    required this.onEnter,
    this.onServiceGuest,
    this.busy = false,
    this.message,
    this.allowLegacyConnection = true,
    this.mathGradesRepository,
  });
  final bool preview;
  final ValueChanged<AppProfile> onEnter;
  final VoidCallback? onServiceGuest;
  final bool busy;
  final String? message;
  final bool allowLegacyConnection;
  final MathGradesRepository? mathGradesRepository;

  Future<void> _social(BuildContext context, String provider) async {
    if (!preview) {
      await showDialog<void>(
        context: context,
        builder: (dialogContext) => AppAlertDialog(
          title: Text('$provider 로그인 준비 중'),
          content: Text(
            allowLegacyConnection
                ? '소셜 제공자 설정과 SDK 연결이 남아 있어요. 현재는 기존 개발 서버 연결을 이용해주세요.'
                : '소셜 제공자 설정과 SDK 연결이 남아 있어요. 현재는 게스트로 체험해주세요.',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext),
              child: const Text('확인'),
            ),
          ],
        ),
      );
      return;
    }
    final name = await Navigator.push<String>(
      context,
      MaterialPageRoute(
        builder: (_) =>
            SignupPreviewPage(mathGradesRepository: mathGradesRepository),
      ),
    );
    if (name != null) onEnter(AppProfile(nickname: name, preview: true));
  }

  @override
  Widget build(BuildContext context) => AuthLayout(
    title: '시작하기',
    footer: [
      B3Button(
        label: busy
            ? '연결 확인 중…'
            : !preview && allowLegacyConnection
            ? '기존 개발 서버로 계속하기'
            : '게스트로 체험하기',
        onPressed: busy
            ? null
            : () {
                if (preview) {
                  onEnter(
                    const AppProfile(
                      nickname: '게스트',
                      preview: true,
                      guest: true,
                    ),
                  );
                } else if (allowLegacyConnection) {
                  onEnter(const AppProfile(nickname: '개발 사용자', preview: false));
                } else {
                  onServiceGuest?.call();
                }
              },
      ),
      Text(
        preview
            ? '예시 데이터 · 새로고침하면 기록이 사라져요.'
            : allowLegacyConnection
            ? '0.9 운영 서버 · 팀 공용 개발 계정으로 연결해요.'
            : '새 인증 서버 전용 · 로그인은 현재 실행 동안만 유지돼요.',
        textAlign: TextAlign.center,
        style: Theme.of(context).textTheme.bodySmall,
      ),
    ],
    children: [
      if (message != null)
        B3Panel(child: Text(message!, key: const Key('auth-message'))),
      const Center(child: Gonggang(size: 150)),
      Text(
        '오늘도 한 걸음!',
        textAlign: TextAlign.center,
        style: Theme.of(context).textTheme.headlineSmall,
      ),
      const Text('공강이와 함께 나의 공부를 쌓아가요.', textAlign: TextAlign.center),
      const SizedBox(height: 12),
      B3Button(
        label: 'Google로 계속하기',
        secondary: true,
        onPressed: busy ? null : () => _social(context, 'Google'),
      ),
      B3Button(
        label: 'Kakao로 계속하기',
        secondary: true,
        onPressed: busy ? null : () => _social(context, 'Kakao'),
      ),
      Text(
        preview
            ? '로그인 UI 미리보기 · 실제 소셜 인증이나 회원가입은 하지 않아요.'
            : allowLegacyConnection
            ? 'Google·Kakao 연결 준비 중 · 기존 개발 서버는 아래에서 이용할 수 있어요.'
            : '0.10 테스트 · Google·Kakao 연결 준비 중이에요.',
        textAlign: TextAlign.center,
        style: Theme.of(context).textTheme.bodySmall,
      ),
    ],
  );
}

class SignupPreviewPage extends StatefulWidget {
  const SignupPreviewPage({super.key, this.mathGradesRepository});
  final MathGradesRepository? mathGradesRepository;
  @override
  State<SignupPreviewPage> createState() => _SignupPreviewPageState();
}

class _SignupPreviewPageState extends State<SignupPreviewPage> {
  final controller = SignupPreviewController();
  late final grades =
      widget.mathGradesRepository ?? MemoryMathGradesRepository();
  bool proceeding = false;
  Future<void> _continue() async {
    if (!controller.valid || proceeding) return;
    setState(() => proceeding = true);
    final result = await Navigator.push<MathGradesEditResult>(
      context,
      mathGradesEditorRoute(grades, signup: true),
    );
    if (!mounted) return;
    setState(() => proceeding = false);
    if (result != null) Navigator.pop(context, controller.nickname.trim());
  }

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  void _notice() => showDialog<void>(
    context: context,
    builder: (dialogContext) => AppAlertDialog(
      title: const Text('동의 화면 예시'),
      content: const Text(
        '화면 검토를 위한 예시 항목입니다. 실제 약관이 아니며 체크한 내용은 서버에 저장되지 않아요. 실제 가입에는 승인된 정책을 연결합니다.',
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(dialogContext),
          child: const Text('확인'),
        ),
      ],
    ),
  );
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) => AuthLayout(
      title: '회원가입 · 화면 예시',
      footer: [
        B3Button(
          label: '예시 프로필로 시작하기',
          onPressed: controller.valid && !proceeding ? _continue : null,
        ),
        const Text(
          '실제 회원가입·개인정보 전송은 하지 않아요.',
          textAlign: TextAlign.center,
          style: TextStyle(fontSize: 12),
        ),
      ],
      children: [
        Text('어떻게 불러드릴까요?', style: Theme.of(context).textTheme.headlineSmall),
        const Text('예시 프로필에 사용할 닉네임을 정해주세요.'),
        TextField(
          key: const Key('signup-nickname'),
          maxLength: 40,
          decoration: const InputDecoration(
            labelText: '닉네임',
            hintText: '공강이친구',
          ),
          onChanged: controller.updateNickname,
        ),
        Text('내용을 확인하고 동의해주세요', style: Theme.of(context).textTheme.titleLarge),
        for (final required in [true, false])
          B3Panel(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                CheckboxListTile(
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  title: Text(required ? '필수 동의 항목 · 예시' : '선택 동의 항목 · 예시'),
                  value: required
                      ? controller.requiredConsent
                      : controller.optionalConsent,
                  onChanged: (v) => required
                      ? controller.setRequired(v!)
                      : controller.setOptional(v!),
                ),
                TextButton(onPressed: _notice, child: const Text('고지 내용 보기 ›')),
              ],
            ),
          ),
      ],
    ),
  );
}

class AccountPage extends StatelessWidget {
  const AccountPage({
    super.key,
    required this.profile,
    required this.onLogout,
    this.onPreviewUpgrade,
    this.mathGradesRepository,
  });
  final AppProfile profile;
  final VoidCallback onLogout;
  final ValueChanged<String>? onPreviewUpgrade;
  final MathGradesRepository? mathGradesRepository;
  Future<void> _logout(BuildContext context) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AppAlertDialog(
        title: const Text('로그아웃할까요?'),
        content: Text(
          profile.preview
              ? '이 실행의 예시 기록과 프로필은 사라져요.'
              : profile.serviceAuthenticated
              ? '이 기기의 로그인과 화면 기록을 비워요. 서버에 저장된 기록은 삭제하지 않아요.'
              : '기존 개발 연결을 종료해요. 서버에 저장된 기록은 삭제하지 않아요.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('계속 이용'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('로그아웃'),
          ),
        ],
      ),
    );
    if (confirmed == true) onLogout();
  }

  @override
  Widget build(BuildContext context) => AuthLayout(
    title: '내 계정',
    footer: [
      B3Button(
        label: '로그아웃',
        secondary: true,
        onPressed: () => _logout(context),
      ),
    ],
    children: [
      const Center(child: Gonggang(size: 100)),
      Text('내 계정', style: Theme.of(context).textTheme.headlineSmall),
      B3Panel(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 8,
          children: [
            Text(
              profile.nickname,
              style: Theme.of(context).textTheme.headlineSmall,
            ),
            Text(
              profile.serviceAuthenticated
                  ? profile.guest
                        ? '게스트 · 개인 서버 연결'
                        : '개인 서버 연결'
                  : profile.guest
                  ? '게스트 · 예시'
                  : profile.preview
                  ? '회원 화면 · 예시 프로필'
                  : '기존 개발 연결',
            ),
          ],
        ),
      ),
      Text(profile.modeLabel),
      if (mathGradesRepository != null)
        MathGradesAccountSection(
          key: ObjectKey(mathGradesRepository),
          repository: mathGradesRepository!,
        ),
      if (profile.serviceAuthenticated)
        const Text(
          '로그인은 메모리에만 보관돼요. 새로고침하면 다시 로그인해야 해요. 게스트는 새로 발급될 수 있으므로 이 화면을 닫기 전 기록을 확인해주세요.',
        ),
      if (profile.guestExpiresAt != null)
        Text('게스트 만료: ${profile.guestExpiresAt!.toLocal()}'),
      if (profile.guest && profile.preview && onPreviewUpgrade != null)
        TextButton(
          onPressed: () async {
            final name = await Navigator.push<String>(
              context,
              MaterialPageRoute(
                builder: (_) => SignupPreviewPage(
                  mathGradesRepository: mathGradesRepository,
                ),
              ),
            );
            if (name != null && context.mounted) {
              onPreviewUpgrade!(name);
              Navigator.pop(context);
            }
          },
          child: const Text('기록을 유지하고 가입하기 · 예시'),
        ),
    ],
  );
}
