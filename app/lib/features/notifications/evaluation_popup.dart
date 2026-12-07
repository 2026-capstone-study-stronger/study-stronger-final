import 'package:flutter/material.dart';

import '../../models/evaluation_notice.dart';
import '../../models/submission.dart';

class EvaluationPopup extends StatelessWidget {
  const EvaluationPopup({
    super.key,
    required this.notice,
    required this.onOpen,
    required this.onDismiss,
  });
  final EvaluationNotice notice;
  final VoidCallback? onOpen;
  final VoidCallback onDismiss;

  @override
  Widget build(BuildContext context) => Semantics(
    liveRegion: true,
    container: true,
    child: Material(
      key: const ValueKey('evaluation-top-popup'),
      color: Colors.white,
      elevation: 8,
      shadowColor: Colors.black26,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: const BorderSide(color: Color(0xFFD7DEEC)),
      ),
      clipBehavior: Clip.antiAlias,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            child: InkWell(
              onTap: onOpen,
              child: Padding(
                padding: const EdgeInsets.fromLTRB(14, 16, 0, 16),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Icon(
                      Icons.notifications_active_outlined,
                      color: Color(0xFF3D66C4),
                      size: 22,
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            notice.status == SubmissionStatus.completed
                                ? '채점이 완료됐어요.'
                                : notice.message,
                            style: const TextStyle(
                              fontWeight: FontWeight.bold,
                              fontSize: 14,
                              color: Color(0xFF212E4A),
                            ),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            onOpen == null
                                ? '학습이나 작성을 마친 뒤 기록에서 확인해 주세요.'
                                : '기록에서 확인할 수 있어요.',
                            style: const TextStyle(
                              fontSize: 12,
                              color: Color(0xFF58647A),
                            ),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            notice.recordTitle,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontSize: 11,
                              color: Color(0xFF7B8494),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
          IconButton(
            tooltip: '완료 팝업 닫기',
            onPressed: onDismiss,
            icon: const Icon(Icons.close, size: 18),
          ),
        ],
      ),
    ),
  );
}
