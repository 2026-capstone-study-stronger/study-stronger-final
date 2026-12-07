import 'package:flutter/material.dart';

import '../../widgets/math_text.dart';

import '../../api/api_failure.dart';
import '../../data/api_question_repository.dart';
import '../../data/question_repository.dart';
import '../../models/subject_rating.dart';
import '../../theme/b3_layout.dart';
import '../../theme/b3_components.dart';
import '../practice/server_practice_pages.dart';
import 'question_library_controller.dart';
import 'question_history_page.dart';

class QuestionLibraryPage extends StatefulWidget {
  const QuestionLibraryPage({super.key, required this.repository});
  final ApiQuestionRepository repository;
  @override
  State<QuestionLibraryPage> createState() => _QuestionLibraryState();
}

class _QuestionLibraryState extends State<QuestionLibraryPage> {
  late final state = QuestionLibraryController(widget.repository);
  bool showSets = false;
  bool selecting = false;
  final selected = <String>{};
  List<CourseRating>? _ratings;
  String? _ratingsError;
  int _ratingsRequest = 0;
  @override
  void initState() {
    super.initState();
    state.initialize();
    _loadRatings();
  }

  Future<void> _loadRatings() async {
    if (!mounted) return;
    final request = ++_ratingsRequest;
    setState(() {
      _ratings = null;
      _ratingsError = null;
    });
    try {
      final ratings = await widget.repository.ratings();
      if (mounted && request == _ratingsRequest) {
        setState(() => _ratings = ratings);
      }
    } catch (error) {
      if (mounted && request == _ratingsRequest) {
        setState(
          () => _ratingsError = error is ApiFailure
              ? error.message
              : '과목별 Rating을 불러오지 못했어요.',
        );
      }
    }
  }

  Future<void> _startAssessment(List<String> questionIds) async {
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => ServerPracticePage.rated(
          repository: widget.repository,
          questionIds: questionIds,
          onRatedCompleted: _loadRatings,
        ),
      ),
    );
    if (!mounted) return;
    setState(() {
      selecting = false;
      selected.clear();
    });
    state.load();
  }

  @override
  void dispose() {
    state.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: state,
    builder: (context, _) => B3Page(
      title: '문제은행',
      largeTitle: true,
      trailing: IconButton(
        tooltip: '문제 풀이 기록',
        icon: const Icon(Icons.history),
        onPressed: () => Navigator.push<void>(
          context,
          MaterialPageRoute(
            builder: (_) => QuestionHistoryPage(
              repository: widget.repository,
              onRatedCompleted: _loadRatings,
            ),
          ),
        ),
      ),
      footer: [
        if (selecting)
          B3Button(
            label: '독립 평가 시작 (${selected.length}문항)',
            onPressed: selected.isEmpty
                ? null
                : () => _startAssessment(selected.toList(growable: false)),
          ),
      ],
      child: b3Stack([
        b3Heading('단원을 고르고, 차근차근 풀어요'),
        const Text('추천 이유를 확인하고 나에게 필요한 문제를 골라보세요.'),
        ExpansionTile(
          title: const Text('내 과목별 Rating'),
          children: [
            if (_ratingsError != null) ...[
              Text(_ratingsError!),
              TextButton(
                onPressed: _loadRatings,
                child: const Text('점수 다시 불러오기'),
              ),
            ] else if (_ratings == null)
              const LinearProgressIndicator(semanticsLabel: '과목별 Rating 조회 중')
            else if (_ratings!.isEmpty)
              const Text('표시할 과목이 없어요.')
            else
              for (final course in _ratings!)
                ListTile(
                  key: ValueKey(course.courseCode),
                  title: Text(course.courseName),
                  trailing: Text('${course.rating}점'),
                ),
          ],
        ),
        if (state.coverage != null)
          B3Card(
            child: Text(
              '전체 ${state.coverage!['total']}문항 · 정답률 ${state.coverage!['withCorrectRate']}문항 (${state.coverage!['withCorrectRatePercent']}%)\n'
              '분류 승인 ${state.coverage!['approved']}문항 (${state.coverage!['approvedPercent']}%) · 사용 가능 ${state.coverage!['published']}문항 (${state.coverage!['publishedPercent']}%)',
            ),
          ),
        DropdownButtonFormField<String>(
          key: ValueKey('course:${state.courseId}'),
          initialValue: state.courseId,
          isExpanded: true,
          decoration: const InputDecoration(labelText: '과정'),
          items: [
            for (final c in state.courses)
              DropdownMenuItem(
                value: c['courseId'] as String,
                child: Text('${c['name']} · ${c['questionCount']}문항'),
              ),
          ],
          onChanged: state.busy
              ? null
              : (v) {
                  if (v != null) state.select(course: v, clearCollection: true);
                },
        ),
        DropdownButtonFormField<String>(
          key: ValueKey('unit:${state.unitId}'),
          initialValue: state.unitId,
          isExpanded: true,
          decoration: const InputDecoration(labelText: '단원'),
          items: [
            for (final u in state.units)
              DropdownMenuItem(
                value: u['unitId'] as String,
                child: Text(
                  '${u['name']} · ${u['questionCount']}문항',
                  overflow: TextOverflow.ellipsis,
                ),
              ),
          ],
          onChanged: state.busy
              ? null
              : (v) {
                  if (v != null) state.select(unit: v, clearCollection: true);
                },
        ),
        DropdownButtonFormField<String>(
          key: ValueKey('difficulty:${state.difficulty}'),
          initialValue: state.difficulty,
          decoration: const InputDecoration(labelText: '난이도'),
          items: [
            for (final x in const {
              'ALL': '전체',
              'EASY': '쉬움',
              'MEDIUM': '보통',
              'HARD': '어려움',
              'UNKNOWN': '미정',
            }.entries)
              DropdownMenuItem(value: x.key, child: Text(x.value)),
          ],
          onChanged: state.busy
              ? null
              : (v) {
                  if (v != null) {
                    state.select(level: v, collection: state.collectionKey);
                  }
                },
        ),
        Wrap(
          spacing: 8,
          children: [
            ChoiceChip(
              label: const Text('추천 문제'),
              selected: !showSets,
              onSelected: (_) => setState(() => showSets = false),
            ),
            ChoiceChip(
              label: const Text('핵심 문제집'),
              selected: showSets,
              onSelected: (_) => setState(() => showSets = true),
            ),
            FilterChip(
              label: const Text('독립 평가 문항 선택'),
              selected: selecting,
              onSelected: (value) => setState(() {
                selecting = value;
                selected.clear();
                if (value) showSets = false;
              }),
            ),
          ],
        ),
        if (selecting)
          const Text('평가할 문항을 1~50개 선택하세요. 시작하면 문항별 Rating 반영 여부를 확인할 수 있어요.'),
        if (showSets) ...[
          const Text('주개념과 난이도를 골고루 담은 대표 문제집이에요.'),
          for (final group in state.sets)
            B3Card(
              onTap: () {
                setState(() => showSets = false);
                state.select(collection: group['collectionKey'] as String);
              },
              child: b3Stack([
                MathText(group['title'] as String, style: b3SectionStyle),
                MathText(group['description'] as String),
                Text(
                  '${group['completedCount']} / ${group['questionCount']}문항 풀이 · ${group['conceptCount']}개 주개념',
                ),
                const Text('문제집 열기 ›'),
              ]),
            ),
        ] else ...[
          if (state.collectionKey != null)
            Row(
              children: [
                const Expanded(child: Text('핵심 문제집')),
                TextButton(
                  onPressed: state.busy
                      ? null
                      : () => state.select(clearCollection: true),
                  child: const Text('전체 추천 보기'),
                ),
              ],
            ),
          for (final q in state.questions) _question(q),
        ],
        if (state.busy) const Center(child: CircularProgressIndicator()),
        if (state.error != null)
          B3Card(
            child: b3Stack([
              Text(state.error!),
              TextButton(
                onPressed: state.busy
                    ? null
                    : () => state.courses.isEmpty
                          ? state.initialize()
                          : state.load(),
                child: const Text('다시 불러오기'),
              ),
            ]),
          ),
        if (!state.busy && state.error == null && state.questions.isEmpty)
          const Text('선택한 조건에 제공할 문제가 없어요. 다른 난이도를 선택해보세요.'),
        if (!showSets && state.hasMore && !state.busy)
          TextButton(
            onPressed: () => state.load(more: true),
            child: const Text('더 불러오기'),
          ),
        ExpansionTile(
          title: const Text('문제은행 안내'),
          children: [
            Padding(
              padding: const EdgeInsets.all(12),
              child: Text(
                '현재 사용 가능한 승인 문항은 ${state.courses.fold<int>(0, (n, c) => n + (c['questionCount'] as int))}개입니다. 문제은행에서 처음 푼 문항은 과목별 Rating에 반영돼요. 핵심 문제집은 개념 다양성과 난이도 균형으로 자동 선정합니다.',
              ),
            ),
          ],
        ),
      ]),
    ),
  );
  Widget _question(BankQuestion q) => B3Card(
    child: b3Stack([
      MathText(q.title, style: b3SectionStyle),
      Wrap(
        spacing: 8,
        children: [
          Chip(label: Text(q.json['difficultyLabel'] as String? ?? '난이도 미정')),
          Chip(label: Text(questionRatingLabel(q.questionRating))),
          if (q.correctRate != null)
            Chip(
              label: Text('정답률 ${(q.correctRate! * 100).toStringAsFixed(1)}%'),
            ),
        ],
      ),
      for (final reason in q.json['recommendationReasons'] as List? ?? [])
        MathText('• $reason'),
      if (q.json['progress'] is Map &&
          ((q.json['progress'] as Map)['attempts'] as num? ?? 0) > 0)
        Text(
          '이전 풀이 ${(q.json['progress'] as Map)['attempts']}회 · ${(q.json['progress'] as Map)['lastIsCorrect'] == true ? '최근 정답' : '다시 확인할 문제'}',
        ),
      if (selecting)
        CheckboxListTile(
          title: const Text('평가에 포함'),
          value: selected.contains(q.id),
          onChanged: selected.length >= 50 && !selected.contains(q.id)
              ? null
              : (checked) => setState(() {
                  if (checked == true) {
                    selected.add(q.id);
                  } else {
                    selected.remove(q.id);
                  }
                }),
        )
      else
        B3Button(label: '풀기', onPressed: () => _startAssessment([q.id])),
    ]),
  );
}
