import 'package:flutter/foundation.dart';

import '../models/study.dart';
import 'submission_repository.dart';
import 'submission_transfer.dart';
import 'preview_load.dart';
import 'feedback_repository.dart';
import 'pdf_selection_repository.dart';

// Compatibility for existing imports; app composition chooses the implementation.
export 'in_memory_study_repository.dart';

abstract class StudyRepository extends ChangeNotifier {
  bool get isDemo => true;
  Duration? get demoEvaluationDelay => null;
  Future<void> initialize() async {}
  Future<void> beginSession(
    StudySubject subject,
    List<StudyUnit> units,
  ) async {}
  Future<void> changeTimer(String action) async {}
  final subjectLoad = PreviewLoad();
  final historyLoad = PreviewLoad();
  List<StudySubject> get subjects;
  List<StudySession> get sessions;
  SubmissionRepository get submissions;

  /// Null keeps the original demo/legacy feedback path. Real repositories may
  /// provide the adapter for the selected submission and itemIndex.
  FeedbackRepository? get feedback => null;
  PdfSelectionRepository? get pdfSelection => null;
  SubmissionTransfer createSubmissionTransfer();
  Future<void> saveSession(StudySession session);
  Future<void> saveUntimedSession(StudySession session) => saveSession(session);
}
