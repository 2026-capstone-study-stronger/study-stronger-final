import 'package:flutter/material.dart';

import '../../widgets/math_text.dart';

import '../../data/demo_practice_store.dart';
import '../../data/api_question_repository.dart';
import '../../models/practice.dart';
import '../../navigation/app_navigation.dart';
import '../../theme/app_components.dart';
import '../../theme/b3_layout.dart';
import '../submissions/learning_widgets.dart';
import 'service_ranking_panel.dart';

class PracticePage extends StatelessWidget {
  const PracticePage({
    super.key,
    required this.store,
    required this.course,
    required this.showRankings,
    this.rankingRepository,
  });

  final DemoPracticeStore? store;
  final ValueNotifier<PracticeCourse> course;
  final bool showRankings;
  final ApiQuestionRepository? rankingRepository;

  @override
  Widget build(BuildContext context) {
    final data = store;
    final title = showRankings ? '과목별 랭킹' : '문제은행';
    if (showRankings && rankingRepository != null) {
      return _PracticeScreen(
        title: title,
        child: ServiceRankingPanel(
          key: ObjectKey(rankingRepository),
          repository: rankingRepository!,
        ),
      );
    }
    if (data == null) {
      return _PracticeScreen(
        title: title,
        child: learningPanel('서비스 준비 중', [
          Text(showRankings ? '과목별 랭킹을 준비하고 있어요.' : '풀이할 문제를 준비하고 있어요.'),
        ]),
      );
    }
    return ListenableBuilder(
      listenable: Listenable.merge([data, course]),
      builder: (context, _) {
        final selected = course.value;
        final rankings = showRankings
            ? data.rankings(selected)
            : const <PracticeRank>[];
        return _PracticeScreen(
          title: title,
          child: learningStack([
            const AppBadge('예시 모드'),
            Text(
              showRankings
                  ? '예시 참가자와 내 Rating을 비교해요. 새로고침하면 초기화돼요.'
                  : '예시 문항을 풀어보세요. 처음 푼 문항의 결과만 Rating에 반영돼요.',
            ),
            Wrap(
              spacing: 8,
              runSpacing: 4,
              children: [
                for (final option in PracticeCourse.values)
                  ChoiceChip(
                    label: Text(option.label),
                    selected: selected == option,
                    onSelected: (_) => course.value = option,
                  ),
              ],
            ),
            learningPanel('${selected.label} 내 Rating', [
              Text('${data.rating(selected)}점'),
            ]),
            if (showRankings)
              for (final row in rankings)
                AppCard(
                  selected: row.isMe,
                  child: Row(
                    children: [
                      Text('${row.place}위'),
                      const SizedBox(width: 12),
                      Expanded(child: Text(row.name)),
                      Text('${row.rating}점'),
                    ],
                  ),
                )
            else
              for (final problem in data.problems(selected))
                learningPanel(problem.title, [
                  Text('문제 Rating ${problem.difficulty} · 정수 단답형'),
                  OutlinedButton(
                    onPressed: () => Navigator.of(context).push<void>(
                      MaterialPageRoute<void>(
                        builder: (_) => _SolvePage(
                          problem: problem,
                          store: data,
                          course: course,
                        ),
                      ),
                    ),
                    child: Text(switch (data.eligibility(problem)) {
                      PracticeEligibility.rated => '${problem.title} 풀기',
                      PracticeEligibility.hintViewed => '${problem.title} 연습하기',
                      PracticeEligibility.alreadyAttempted =>
                        '${problem.title} 다시 풀기',
                    }),
                  ),
                ]),
          ]),
        );
      },
    );
  }
}

class _SolvePage extends StatefulWidget {
  const _SolvePage({
    required this.problem,
    required this.store,
    required this.course,
  });

  final PracticeProblem problem;
  final DemoPracticeStore store;
  final ValueNotifier<PracticeCourse> course;

  @override
  State<_SolvePage> createState() => _SolvePageState();
}

class _SolvePageState extends State<_SolvePage> {
  final _form = GlobalKey<FormState>();
  final _answer = TextEditingController();
  PracticeResult? _result;

  @override
  void dispose() {
    _answer.dispose();
    super.dispose();
  }

  int? _readAnswer(String? value) {
    final text = value?.trim().replaceFirst('−', '-') ?? '';
    if (!RegExp(r'^[+-]?\d{1,9}$').hasMatch(text)) return null;
    return int.tryParse(text);
  }

  void _submit() {
    if (_result != null || !_form.currentState!.validate()) return;
    FocusScope.of(context).unfocus();
    final result = widget.store.submit(
      widget.problem,
      _readAnswer(_answer.text)!,
    );
    setState(() => _result = result);
  }

  @override
  Widget build(BuildContext context) {
    final problem = widget.problem;
    final eligibility = widget.store.eligibility(problem);
    final result = _result;
    return _PracticeScreen(
      title: problem.title,
      onBack: () => Navigator.of(context).pop(),
      child: learningStack([
        const AppBadge('예시 모드'),
        learningPanel(problem.course.label, [MathText(problem.prompt)]),
        if (result == null) ...[
          Text(switch (eligibility) {
            PracticeEligibility.rated => '힌트를 보지 않고 제출하면 Rating에 반영돼요.',
            PracticeEligibility.hintViewed => '힌트를 열었어요. 이번 답은 연습으로 처리돼요.',
            PracticeEligibility.alreadyAttempted =>
              '이미 제출한 문항이에요. 다시 풀어도 Rating은 그대로예요.',
          }),
          if (eligibility == PracticeEligibility.hintViewed)
            learningPanel('힌트', [MathText(problem.hint)])
          else if (eligibility == PracticeEligibility.rated)
            OutlinedButton(
              onPressed: () => setState(() => widget.store.revealHint(problem)),
              child: const Text('힌트 보기 · Rating 미반영'),
            ),
          Form(
            key: _form,
            child: TextFormField(
              controller: _answer,
              keyboardType: const TextInputType.numberWithOptions(signed: true),
              textInputAction: TextInputAction.done,
              decoration: const InputDecoration(labelText: '정수 답안'),
              validator: (value) =>
                  _readAnswer(value) == null ? '정수로 답을 입력해주세요.' : null,
              onFieldSubmitted: (_) => _submit(),
            ),
          ),
          FilledButton(onPressed: _submit, child: const Text('답 제출하기')),
        ] else ...[
          learningPanel(result.correct ? '정답이에요' : '오답이에요', [
            MathText('정답 ${problem.answer}'),
            MathText(problem.explanation),
            Text(
              'Rating ${result.before} → ${result.after} (${result.delta > 0 ? '+' : ''}${result.delta})',
            ),
            Text(switch (result.eligibility) {
              PracticeEligibility.rated => '첫 풀이 결과를 반영했어요.',
              PracticeEligibility.hintViewed => '힌트를 먼저 본 풀이라 점수를 반영하지 않았어요.',
              PracticeEligibility.alreadyAttempted => '재풀이여서 점수를 반영하지 않았어요.',
            }),
          ]),
          FilledButton(
            onPressed: () {
              widget.course.value = problem.course;
              AppNavigation.maybeOf(context)?.selectTab(AppTab.ranking);
            },
            child: const Text('과목별 랭킹 보기'),
          ),
          OutlinedButton(
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('문제 목록으로'),
          ),
        ],
      ]),
    );
  }
}

class _PracticeScreen extends StatelessWidget {
  const _PracticeScreen({
    required this.title,
    required this.child,
    this.onBack,
  });

  final String title;
  final Widget child;
  final VoidCallback? onBack;

  @override
  Widget build(BuildContext context) => B3Scope.active(context)
      ? B3Page(
          title: title,
          onBack: onBack,
          largeTitle: onBack == null,
          child: child,
        )
      : Scaffold(
          body: Column(
            children: [
              AppPageHeader(title: title, onBack: onBack),
              Expanded(
                child: SingleChildScrollView(
                  padding: const EdgeInsets.all(20),
                  child: child,
                ),
              ),
            ],
          ),
        );
}
