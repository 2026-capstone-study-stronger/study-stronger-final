import 'dart:async';

import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../api/api_failure.dart';
import '../../data/api_study_repository.dart';
import '../../theme/b3_components.dart';
import '../../theme/b3_layout.dart';
import '../../widgets/math_text.dart';

class SessionRecallPage extends StatefulWidget {
  const SessionRecallPage({super.key, required this.repository});
  final ApiStudyRepository repository;
  @override
  State<SessionRecallPage> createState() => _RecallState();
}

class _RecallState extends State<SessionRecallPage> {
  String? _sessionId, _error;
  String _kind = 'CONCEPT_EXPLANATION', _request = newRequestId();
  bool _busy = false, _pending = false, _submitted = false;
  int _generation = 0;
  Map<String, dynamic>? _options, _recall;
  List<Map<String, dynamic>> _history = [];
  final Map<int, String> _answers = {};
  Timer? _poll;
  bool get _done => _recall?['status'] == 'EVALUATED';
  bool get _ready => _recall?['status'] == 'READY';
  int get _available =>
      [
        for (final x in _options?['types'] as List? ?? [])
          if ((x as Map)['type'] == _kind) x['availableCount'] as int,
      ].firstOrNull ??
      0;
  @override
  void initState() {
    super.initState();
    _loadHistory();
    if (widget.repository.sessions.isNotEmpty) {
      _select(
        widget.repository.serverSessionId(widget.repository.sessions.first.id),
      );
    }
  }

  @override
  void dispose() {
    _poll?.cancel();
    super.dispose();
  }

  String _message(Object e) =>
      e is ApiFailure ? e.message : '회상 연결을 확인하지 못했어요. 다시 확인해주세요.';
  Future<void> _loadHistory() async {
    try {
      final p = await widget.repository.api.client.request('GET', '/recalls');
      if (mounted) {
        setState(
          () => _history = [
            for (final x in p['items'] as List)
              Map<String, dynamic>.from(x as Map),
          ],
        );
      }
    } catch (_) {}
  }

  Future<void> _select(String id) async {
    final generation = ++_generation;
    _poll?.cancel();
    setState(() {
      _sessionId = id;
      _options = null;
      _recall = null;
      _error = null;
      _busy = true;
      _pending = false;
      _submitted = false;
      _answers.clear();
      _request = newRequestId();
    });
    try {
      final o = await widget.repository.api.client.request(
        'GET',
        '/sessions/$id/recall-options',
      );
      if (mounted && generation == _generation) setState(() => _options = o);
    } catch (e) {
      if (mounted && generation == _generation) {
        setState(() => _error = _message(e));
      }
    } finally {
      if (mounted && generation == _generation) setState(() => _busy = false);
    }
  }

  Future<void> _create() async {
    setState(() {
      _busy = true;
      _error = null;
      _pending = true;
    });
    try {
      final r = await widget.repository.api.client.request(
        'POST',
        '/recalls',
        body: {
          'clientRequestId': _request,
          'sessionId': _sessionId,
          'countsByType': {_kind: 1},
        },
      );
      if (mounted) {
        setState(() {
          _recall = r;
          _pending = false;
        });
      }
      await _loadHistory();
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = _message(e);
          if (e is ApiFailure && e.kind == ApiFailureKind.rejected) {
            _pending = false;
          }
        });
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _startPolling() {
    _poll?.cancel();
    _poll = Timer.periodic(const Duration(seconds: 2), (_) {
      if (!_busy) _reload();
    });
  }

  Future<void> _reload() async {
    if (_recall == null) return;
    setState(() => _busy = true);
    try {
      final r = await widget.repository.api.client.request(
        'GET',
        '/recalls/${_recall!['recallId']}/result',
      );
      if (!mounted) return;
      setState(() => _recall = r);
      if (r['status'] == 'EVALUATED' ||
          r['evaluationStatus'] == 'FAILED' ||
          r['evaluationStatus'] == 'NOT_CONFIGURED') {
        _poll?.cancel();
      }
    } catch (e) {
      if (mounted) setState(() => _error = _message(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _submit() async {
    setState(() {
      _busy = true;
      _submitted = true;
      _error = null;
    });
    try {
      final r = await widget.repository.api.client.request(
        'POST',
        '/recalls/${_recall!['recallId']}/answers',
        body: {
          'answers': [
            for (final e in _answers.entries)
              {'questionNo': e.key, 'answer': e.value},
          ],
        },
      );
      if (mounted) setState(() => _recall = r);
      _startPolling();
      await _loadHistory();
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = _message(e);
          if (e is ApiFailure && e.kind == ApiFailureKind.rejected) {
            _submitted = false;
          }
        });
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _evaluate() async {
    setState(() => _busy = true);
    try {
      await widget.repository.learning.evaluateRecall(
        _recall!['recallId'] as String,
      );
      _startPolling();
    } catch (e) {
      if (mounted) setState(() => _error = _message(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => B3Page(
    title: '능동회상',
    footer: [
      if (_recall == null)
        B3Button(
          label: _busy
              ? '확인 중…'
              : _pending
              ? '같은 요청으로 확인'
              : '회상 질문 만들기',
          onPressed: !_busy && _available > 0 ? _create : null,
        ),
      if (_ready)
        B3Button(
          label: _busy
              ? '저장 중…'
              : _submitted
              ? '같은 답안으로 확인'
              : '답변 제출하고 피드백 받기',
          onPressed:
              !_busy &&
                  (_recall!['questions'] as List).every(
                    (q) => (_answers[(q as Map)['questionNo']] ?? '')
                        .trim()
                        .isNotEmpty,
                  )
              ? _submit
              : null,
        ),
      if (_recall != null && !_ready && !_done)
        TextButton(
          onPressed: _busy ? null : _reload,
          child: const Text('평가 결과 확인'),
        ),
      if (_recall?['evaluationStatus'] == 'FAILED' ||
          _recall?['evaluationStatus'] == 'NOT_CONFIGURED')
        TextButton(
          onPressed: _busy ? null : _evaluate,
          child: const Text('회상 평가 다시 요청'),
        ),
    ],
    child: b3Stack([
      b3Heading(_done ? '내 말로 설명한 내용을 확인해요' : '배운 내용을 내 말로 꺼내봐요'),
      if (widget.repository.sessions.isEmpty)
        const Text('공부한 자료를 제출하고 학습 범위를 확인한 뒤 회상을 시작할 수 있어요.'),
      if (widget.repository.sessions.isNotEmpty && _recall == null) ...[
        DropdownButtonFormField<String>(
          key: ValueKey(_sessionId),
          initialValue: _sessionId,
          isExpanded: true,
          decoration: const InputDecoration(labelText: '회상할 학습'),
          items: [
            for (final s in widget.repository.sessions)
              DropdownMenuItem(
                value: widget.repository.serverSessionId(s.id),
                child: Text(
                  '${s.startedAt.toString().split(' ').first} · ${s.subject.name} · ${s.units.map((u) => u.name).join(', ')}',
                  overflow: TextOverflow.ellipsis,
                ),
              ),
          ],
          onChanged: _busy || _pending
              ? null
              : (id) {
                  if (id != null) _select(id);
                },
        ),
        Wrap(
          spacing: 8,
          children: [
            for (final e in const {
              'CONCEPT_EXPLANATION': '개념 설명',
              'SOLUTION_STRATEGY': '풀이 전략',
            }.entries)
              ChoiceChip(
                label: Text(e.value),
                selected: _kind == e.key,
                onSelected: _busy || _pending
                    ? null
                    : (_) => setState(() {
                        _kind = e.key;
                        _request = newRequestId();
                      }),
              ),
          ],
        ),
        if (_options != null)
          TextButton(
            onPressed: _busy || _pending ? null : () => _select(_sessionId!),
            child: const Text('학습 범위 다시 확인'),
          ),
        if (_options != null)
          B3Card(
            child: Text(
              _available > 0 ? '학습 근거가 연결된 질문 $_available개 중 한 개를 회상해요.' : '이 유형의 회상 근거가 아직 부족해요. 제출한 자료의 학습 범위 분류를 확인하거나 다른 유형을 선택해주세요.',
            ),
          ),
      ],
      if (_busy) const LinearProgressIndicator(),
      if (_error != null)
        B3Card(
          child: b3Stack([
            Text(_error!),
            if (_recall == null && !_pending)
              TextButton(
                onPressed: _busy ? null : () => _select(_sessionId!),
                child: const Text('다시 불러오기'),
              ),
          ]),
        ),
      if (_recall != null)
        for (final raw in _recall!['questions'] as List) ...[
          Builder(
            builder: (context) {
              final q = Map<String, dynamic>.from(raw as Map);
              final number = q['questionNo'] as int;
              return B3Card(
                child: b3Stack([
                  b3Section('$number번 회상'),
                  MathText(q['question'] as String),
                  if (_ready)
                    TextFormField(
                      key: ValueKey('${_recall!['recallId']}:$number'),
                      initialValue: _answers[number],
                      minLines: 4,
                      maxLines: 10,
                      enabled: !_busy && !_submitted,
                      decoration: const InputDecoration(labelText: '나의 설명'),
                      onChanged: (value) =>
                          setState(() => _answers[number] = value),
                    )
                  else
                    MathText('내 답변: ${q['answer'] ?? ''}'),
                  if (q['feedback'] != null) MathText(q['feedback'] as String),
                  if (_done && q['result'] is Map)
                    Text(
                      '확인 결과: ${const {'CORRECT': '충분히 설명했어요', 'PARTIAL': '일부 내용을 더 확인해요', 'INCORRECT': '다시 정리해봐요', 'BLANK': '답변 없음'}[(q['result'] as Map)['verdict']] ?? '결과 확인'}',
                    ),
                ]),
              );
            },
          ),
        ],
      if (_recall != null && !_ready && !_done)
        const Text('답변을 저장했어요. 내용을 확인한 피드백을 기다리고 있어요.'),
      if (_history.isNotEmpty) ...[
        b3Section('이전 회상 기록'),
        for (final r in _history)
          ListTile(
            title: Text(
              r['status'] == 'EVALUATED' ? '회상 결과 다시 보기' : '저장된 회상 이어보기',
            ),
            subtitle: Text('${(r['questions'] as List).length}개 질문'),
            onTap: _busy
                ? null
                : () async {
                    _poll?.cancel();
                    setState(() {
                      _recall = r;
                      _error = null;
                      _answers.clear();
                      _submitted = false;
                      for (final q in r['questions'] as List) {
                        if ((q as Map)['answer'] is String) {
                          _answers[q['questionNo'] as int] =
                              q['answer'] as String;
                        }
                      }
                    });
                    if (r['status'] == 'SUBMITTED') _startPolling();
                  },
          ),
      ],
    ]),
  );
}
