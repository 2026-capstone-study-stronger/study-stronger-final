import '../models/submission.dart';

enum TransferPreview { normal, fileFailure, unknownOutcome }

/// Optional mock controls. These are deliberately absent from transfer payloads
/// and from the repository contract used by real server implementations.
abstract interface class SubmissionPreviewControls {
  TransferPreview get preview;
  DemoScenario get scenario;
  void selectPreview(TransferPreview value);
  void selectScenario(DemoScenario value);
}
