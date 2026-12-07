import '../models/server_practice.dart';
import 'api_learning_repository.dart';
import 'api_question_repository.dart';

abstract class RecallRepository {
  bool get isExample => false;
  Future<ServerRecall> create(String sessionId, String requestId);
  Future<ServerRecall> read(String id);
  Future<ServerRecall> submit(ServerRecall recall, Map<int, String> answers);
  Future<void> evaluate(String id);
  Future<List<ServerRecall>> history();
}

class ApiRecallRepository extends RecallRepository {
  ApiRecallRepository(this.learning, this.questions);
  final ApiLearningRepository learning;
  final ApiQuestionRepository questions;
  @override
  Future<ServerRecall> create(String sessionId, String requestId) =>
      learning.createRecall(requestId: requestId, sessionId: sessionId);
  @override
  Future<ServerRecall> read(String id) => learning.recallResult(id);
  @override
  Future<ServerRecall> submit(ServerRecall recall, Map<int, String> answers) =>
      questions.submitRecall(recall, answers);
  @override
  Future<void> evaluate(String id) async {
    await learning.evaluateRecall(id);
  }

  @override
  Future<List<ServerRecall>> history() async =>
      (await questions.recalls()).items;
}

/// Explicit preview. Answers are held in memory; no AI grade or reward is made.
class ExampleRecallRepository extends RecallRepository {
  final _records = <String, ServerRecall>{};
  @override
  bool get isExample => true;
  @override
  Future<ServerRecall> create(String sessionId, String requestId) async =>
      _records.putIfAbsent(
        requestId,
        () => ServerRecall(
          id: requestId,
          status: 'READY',
          questions: const [
            ServerRecallQuestion(
              number: 1,
              questionType: 'CONCEPT_EXPLANATION',
              question: '최근 공부한 개념의 뜻과 적용 조건을 자료 없이 설명해보세요.',
            ),
            ServerRecallQuestion(
              number: 2,
              questionType: 'SOLUTION_STRATEGY',
              question: '그 개념을 사용한 풀이에서 어떤 조건을 먼저 확인했는지, 풀이 순서와 함께 설명해보세요.',
            ),
          ],
        ),
      );
  @override
  Future<ServerRecall> read(String id) async => _records[id]!;
  @override
  Future<ServerRecall> submit(
    ServerRecall recall,
    Map<int, String> answers,
  ) async => _records[recall.id] = ServerRecall(
    id: recall.id,
    status: 'SUBMITTED',
    evaluationStatus: 'NOT_CONFIGURED',
    questions: [
      for (final q in recall.questions)
        ServerRecallQuestion(
          number: q.number,
          question: q.question,
          questionType: q.questionType,
          answer: answers[q.number],
        ),
    ],
  );
  @override
  Future<void> evaluate(String id) async {}
  @override
  Future<List<ServerRecall>> history() async => _records.values.toList();
}
