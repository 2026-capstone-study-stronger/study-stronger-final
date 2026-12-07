/// One complete token pair per API server. Implementations must never log it.
abstract interface class SessionStore {
  Future<String?> read();
  Future<void> write(String? value);
}

class MemorySessionStore implements SessionStore {
  String? value;
  @override
  Future<String?> read() async => value;
  @override
  Future<void> write(String? value) async => this.value = value;
}
