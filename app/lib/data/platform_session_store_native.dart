import 'dart:convert';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'session_store.dart';

SessionStore createStore(String baseUrl) => _SecureSessionStore(baseUrl);

class _SecureSessionStore implements SessionStore {
  _SecureSessionStore(String baseUrl)
    : key = 'study.session.${base64Url.encode(utf8.encode(baseUrl))}';
  final String key;
  final storage = const FlutterSecureStorage();
  @override
  Future<String?> read() => storage.read(key: key);
  @override
  Future<void> write(String? value) => value == null
      ? storage.delete(key: key)
      : storage.write(key: key, value: value);
}
