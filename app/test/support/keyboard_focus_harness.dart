import 'package:flutter/material.dart';
import 'package:study_stronger/theme/app_theme.dart';
import 'package:study_stronger/theme/b3_layout.dart';

const keyboardFieldKey = ValueKey('keyboard-focus-field');

/// The same nested scaffolds, shared page and bottom bar as the service app.
/// No login, network request or student data is involved.
class KeyboardFocusHarness extends StatelessWidget {
  const KeyboardFocusHarness({super.key, this.textScale = 1});

  final double textScale;

  @override
  Widget build(BuildContext context) => MaterialApp(
    theme: AppTheme.light,
    builder: (context, child) => MediaQuery(
      data: MediaQuery.of(context)
          .copyWith(textScaler: TextScaler.linear(textScale)),
      child: child!,
    ),
    home: Scaffold(
      bottomNavigationBar: const SizedBox(height: 76),
      body: B3Page(
        title: '입력 확인',
        footer: [FilledButton(onPressed: () {}, child: const Text('완료'))],
        child: B3Card(
          child: TextFormField(
            key: keyboardFieldKey,
            initialValue: '수열의 극한',
            minLines: 2,
            maxLines: 4,
            decoration: const InputDecoration(labelText: '풀이 내용'),
          ),
        ),
      ),
    ),
  );
}
