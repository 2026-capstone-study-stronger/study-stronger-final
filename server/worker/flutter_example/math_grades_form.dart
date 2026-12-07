import 'package:flutter/material.dart';
import 'study_api.dart';

// onSave: api.updateMathGrades. 가입 화면에서는 api.signup(mathGrades: changes)의 user를 반환한다.
class MathGradesForm extends StatefulWidget {
  final Map<String, dynamic> initialGrades;
  final Future<Map<String, dynamic>> Function(Map<String, dynamic> changes) onSave;
  final VoidCallback? onSkip;
  const MathGradesForm({super.key, required this.initialGrades, required this.onSave, this.onSkip});
  @override
  State<MathGradesForm> createState() => _MathGradesFormState();
}

class _MathGradesFormState extends State<MathGradesForm> {
  final _form = GlobalKey<FormState>();
  final _enabled = <String, bool>{};
  final _scales = <String, int?>{};
  final _grades = <String, int?>{};
  final _dates = <String, String>{};
  final _dirty = <String>{};
  bool _saving = false;
  String? _error;
  int _revision = 0;

  @override
  void initState() { super.initState(); _load(widget.initialGrades); }

  void _load(Map<String, dynamic> values) {
    for (final exam in ['SCHOOL', 'MOCK']) {
      final value = values[exam] as Map<String, dynamic>?;
      _enabled[exam] = value != null;
      _scales[exam] = value?['gradeScale'] as int? ?? (exam == 'MOCK' ? 9 : null);
      _grades[exam] = value?['grade'] as int?;
      _dates[exam] = value?['examDate'] as String? ?? '';
    }
    _dirty.clear();
    _revision++;
  }

  String? _dateError(String? value) {
    if (value == null || value.trim().isEmpty) return null;
    final text = value.trim();
    if (!RegExp(r'^\d{4}-\d{2}-\d{2}$').hasMatch(text)) return 'YYYY-MM-DD 형식으로 입력하세요.';
    final parsed = DateTime.tryParse(text);
    if (parsed == null || parsed.toIso8601String().substring(0, 10) != text) return '실제 날짜를 입력하세요.';
    return null;
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    final changes = <String, dynamic>{};
    for (final exam in _dirty) {
      changes[exam] = _enabled[exam] == true ? {
        'grade': _grades[exam], 'gradeScale': _scales[exam],
        'examDate': _dates[exam]!.trim().isEmpty ? null : _dates[exam]!.trim(),
      } : null;
    }
    setState(() { _saving = true; _error = null; });
    try {
      final profile = await widget.onSave(changes);
      if (!mounted) return;
      setState(() { _load(Map<String, dynamic>.from(profile['mathGrades'] as Map)); });
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('성적을 저장했어요.')));
    } on StudyApiException catch (error) {
      if (mounted) setState(() { _error = error.message; });
    } catch (_) {
      if (mounted) setState(() { _error = '저장 결과를 확인하지 못했어요. 입력을 유지했으니 다시 시도해 주세요.'; });
    } finally {
      if (mounted) setState(() { _saving = false; });
    }
  }

  Widget _card(String exam, String title) {
    final enabled = _enabled[exam] == true;
    final scale = _scales[exam];
    return Card(child: Padding(padding: const EdgeInsets.all(16), child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(title),
          subtitle: Text(enabled ? '선택 입력' : '미입력'), value: enabled,
          onChanged: _saving ? null : (value) => setState(() { _enabled[exam] = value; _dirty.add(exam); })),
        if (enabled) ...[
          if (exam == 'SCHOOL') DropdownButtonFormField<int>(
            key: ValueKey('$_revision:$exam:scale'), initialValue: scale,
            decoration: const InputDecoration(labelText: '등급체계'),
            items: [5, 9].map((n) => DropdownMenuItem(value: n, child: Text('$n등급제'))).toList(),
            validator: (n) => n == null ? '등급체계를 선택하세요.' : null,
            onChanged: _saving ? null : (n) => setState(() {
              _scales[exam] = n;
              if ((_grades[exam] ?? 0) > (n ?? 0)) _grades[exam] = null;
              _dirty.add(exam);
            })),
          if (exam == 'MOCK') const Text('9등급제'),
          DropdownButtonFormField<int>(
            key: ValueKey('$_revision:$exam:$scale:grade'), initialValue: _grades[exam],
            decoration: const InputDecoration(labelText: '수학 등급'),
            items: List.generate(scale ?? 0, (i) => DropdownMenuItem(value: i + 1, child: Text('${i + 1}등급'))),
            validator: (n) => n == null ? '등급을 선택하세요.' : null,
            onChanged: _saving || scale == null ? null : (n) => setState(() { _grades[exam] = n; _dirty.add(exam); })),
          TextFormField(key: ValueKey('$_revision:$exam:date'), initialValue: _dates[exam],
            enabled: !_saving, decoration: const InputDecoration(labelText: '시험일 (선택)', hintText: 'YYYY-MM-DD'),
            validator: _dateError, onChanged: (value) { _dates[exam] = value; _dirty.add(exam); }),
        ],
      ],
    )));
  }

  @override
  Widget build(BuildContext context) => Form(key: _form, child: ListView(padding: const EdgeInsets.all(16), children: [
    const Text('수학 성적 (선택)', style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold)),
    const Text('내신과 모의고사를 각각 저장할 수 있어요. 나중에 입력하거나 삭제할 수 있어요.'),
    _card('SCHOOL', '내신 성적'), _card('MOCK', '모의고사 성적'),
    if (_error != null) Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
    FilledButton(onPressed: _saving ? null : _save, child: Text(_saving ? '저장 중…' : '저장하기')),
    if (widget.onSkip != null) TextButton(onPressed: _saving ? null : widget.onSkip, child: const Text('건너뛰기')),
  ]));
}
