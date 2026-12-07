import 'package:flutter/material.dart';

import '../../data/preview_load.dart';

class LoadPreviewControls extends StatelessWidget {
  const LoadPreviewControls({super.key, required this.load});
  final PreviewLoad load;
  @override
  Widget build(BuildContext context) => ExpansionTile(
    title: const Text('조회 상태 미리보기', style: TextStyle(fontSize: 12)),
    subtitle: const Text(
      '더미 데이터로 로딩·실패·빈 목록을 확인해요.',
      style: TextStyle(fontSize: 12),
    ),
    children: [
      Wrap(
        spacing: 6,
        children: [
          for (final scenario in PreviewLoadScenario.values)
            OutlinedButton(
              onPressed: load.phase == PreviewLoadPhase.loading
                  ? null
                  : () => load.load(scenario),
              child: Text(switch (scenario) {
                PreviewLoadScenario.normal => '정상 조회',
                PreviewLoadScenario.failure => '조회 실패',
                PreviewLoadScenario.empty => '빈 목록',
                PreviewLoadScenario.timeout => '응답 지연',
              }),
            ),
        ],
      ),
    ],
  );
}

class LoadPreviewPanel extends StatelessWidget {
  const LoadPreviewPanel({super.key, required this.load});
  final PreviewLoad load;
  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      if (load.phase == PreviewLoadPhase.loading) ...[
        const LinearProgressIndicator(),
        const SizedBox(height: 12),
        const Text('목록을 불러오는 중이에요…'),
      ] else ...[
        Text(
          load.phase == PreviewLoadPhase.empty
              ? '조회된 항목이 없어요.'
              : load.error?.message ?? '목록을 불러오지 못했어요.',
        ),
        const SizedBox(height: 8),
        OutlinedButton(
          onPressed: () => load.load(),
          child: const Text('다시 불러오기'),
        ),
      ],
    ],
  );
}
