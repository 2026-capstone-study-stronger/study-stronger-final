import '../api/study_api.dart' show serverId;
import 'server_practice.dart';

enum ReviewDifficulty { easy, medium, hard, unknown, all }

class LearningContextSnapshot {
  const LearningContextSnapshot({
    required this.sessionId,
    required this.status,
    required this.conceptCount,
  });
  final String sessionId, status;
  final int conceptCount;
  factory LearningContextSnapshot.fromJson(Map<String, dynamic> data) =>
      LearningContextSnapshot(
        sessionId: serverId(practiceString(data, 'sessionId')),
        status: practiceString(data, 'status'),
        conceptCount: practiceObjects(data['concepts']).length,
      );
}

class ReviewCandidatesSnapshot {
  const ReviewCandidatesSnapshot({
    required this.sessionId,
    required this.classificationStatus,
    required this.availableCount,
    required this.items,
  });
  final String sessionId, classificationStatus;
  final int availableCount;
  final List<Map<String, dynamic>> items;
  factory ReviewCandidatesSnapshot.fromJson(Map<String, dynamic> data) {
    if (data['availableCount'] is! int || (data['availableCount'] as int) < 0) {
      invalidPracticeResponse();
    }
    return ReviewCandidatesSnapshot(
      sessionId: serverId(practiceString(data, 'sessionId')),
      classificationStatus: practiceString(data, 'classificationStatus'),
      availableCount: data['availableCount'] as int,
      items: List.unmodifiable(
        practiceObjects(data['items'])
            .map((item) => Map<String, dynamic>.unmodifiable(item)),
      ),
    );
  }
}
