import 'data/api_study_repository.dart';
import 'data/study_repository.dart';
import 'data/submission_store.dart';
import 'data/example_feedback_repository.dart';
import 'data/feedback_repository.dart';

FeedbackRepository createExampleFeedbackRepository() =>
    ExampleFeedbackRepository();

/// Composition root. Keep demo selection out of screens and controllers.
/// A real StudyRepository/SubmissionTransfer adapter can be injected into MyApp
/// here once server response mapping and supported operations are implemented.
StudyRepository createDemoStudyRepository() =>
    InMemoryStudyRepository(withDemoRecords: true);

StudyRepository createStudyRepository() => ApiStudyRepository.configured();

StudyRepository createPresentationStudyRepository() => InMemoryStudyRepository(
  withDemoRecords: true,
  submissionStore: SubmissionStore(
    service: const DummyEvaluationService(delay: Duration(seconds: 3)),
  ),
);
