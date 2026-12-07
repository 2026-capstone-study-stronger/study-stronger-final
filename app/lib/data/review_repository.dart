import '../models/review.dart';
import 'study_repository.dart';

/// UI examples and derived feedback concepts, never a server review schedule.
class ReviewRepository {
  ReviewRepository(StudyRepository study) : isExample = study.isDemo {
    if (isExample) {
      concepts = examples;
      return;
    }
    final items = <String, ReviewConcept>{};
    final records = study.submissions.records.toList()
      ..sort((a, b) => b.createdAt.compareTo(a.createdAt));
    for (final record in records) {
      for (final item in record.evaluation?.items ?? []) {
        if (item.conceptCode == null || item.conceptName == null) continue;
        items.putIfAbsent(
          item.conceptCode!,
          () => ReviewConcept(
            code: item.conceptCode!,
            title: item.conceptName!,
            description: item.suggestion,
            subject: record.session.subject.name,
            unit: record.session.units.map((u) => u.name).join(' · '),
            sourceSubmissionId: record.id,
          ),
        );
      }
    }
    concepts = List.unmodifiable(items.values);
  }
  final bool isExample;
  late final List<ReviewConcept> concepts;
  static const examples = [
    ReviewConcept(
      code: 'MATH-2022-CAL1-DIFF-006',
      title: '도함수의 부호 · 극대와 극소',
      description: '극값 후보를 찾은 뒤, 부호 변화까지 확인하는 연습을 해봐요.',
      subject: '미적분Ⅰ',
      unit: '도함수의 활용',
      question: ReviewQuestion(
        prompt: 'f(x) = x³ − 3x\n\nx = 1에서 함수 f(x)는 어떤 값을 가지나요?',
        choices: ['극대', '극소', '극대도 극소도 아님', '주어진 정보로 판단할 수 없음'],
        correct: 1,
        hint: 'f′(x)를 구하고 x=1의 양옆에서 부호를 비교해보세요.',
        formula: 'f′(x) = 3x² − 3',
        explanation:
            'x=1 근처에서 도함수의 부호가 음수(−)에서 양수(+)로 바뀌어요. 함수가 감소하다 증가하므로 극소예요.',
        signTable: [('0 < x < 1', '−'), ('x = 1', '0'), ('x > 1', '+')],
      ),
    ),
    ReviewConcept(
      code: 'MATH-2022-CAL1-DIFF-007',
      title: '함수의 증가와 감소',
      description: '도함수의 부호와 그래프를 연결해봐요.',
      subject: '미적분Ⅰ',
      unit: '도함수의 활용',
      question: ReviewQuestion(
        prompt: '어떤 구간에서 f′(x) > 0일 때, 그 구간에서 함수 f(x)는 어떻게 변하나요?',
        choices: ['증가한다', '감소한다', '항상 일정하다', '판단할 수 없다'],
        correct: 0,
        hint: '도함수는 함수의 순간적인 변화율을 나타내요.',
        explanation: '구간 전체에서 도함수가 양수이면 함수는 그 구간에서 증가해요.',
      ),
    ),
  ];
}
