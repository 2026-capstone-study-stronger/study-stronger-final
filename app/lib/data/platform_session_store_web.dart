import 'package:web/web.dart' as web;
import 'session_store.dart';

SessionStore createStore(String baseUrl) => _TabSessionStore(baseUrl);

class _TabSessionStore implements SessionStore {
  _TabSessionStore(String baseUrl) : key = 'study.session.$baseUrl';
  final String key;
  @override
  Future<String?> read() async => web.window.sessionStorage.getItem(key);
  @override
  Future<void> write(String? value) async {
    if (value == null) {
      web.window.sessionStorage.removeItem(key);
    } else {
      web.window.sessionStorage.setItem(key, value);
    }
  }
}
