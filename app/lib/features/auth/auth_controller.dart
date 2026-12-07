import 'package:flutter/foundation.dart';

/// Form state for the explicitly labelled UI preview; never creates an account.
class SignupPreviewController extends ChangeNotifier {
  String nickname = '';
  bool requiredConsent = false, optionalConsent = false;
  bool get valid =>
      nickname.trim().isNotEmpty &&
      nickname.trim().runes.length <= 40 &&
      requiredConsent;
  void updateNickname(String value) {
    nickname = value;
    notifyListeners();
  }

  void setRequired(bool value) {
    requiredConsent = value;
    notifyListeners();
  }

  void setOptional(bool value) {
    optionalConsent = value;
    notifyListeners();
  }
}
