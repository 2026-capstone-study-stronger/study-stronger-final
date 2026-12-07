import 'session_store.dart';
import 'platform_session_store_native.dart'
    if (dart.library.js_interop) 'platform_session_store_web.dart' as platform;

SessionStore createSessionStore(String baseUrl) => platform.createStore(baseUrl);
