import 'package:flutter/material.dart';

import 'evaluation_inbox.dart';

class EvaluationNotificationBar extends StatelessWidget {
  const EvaluationNotificationBar({
    super.key,
    required this.inbox,
    required this.openInbox,
  });
  final EvaluationInbox inbox;
  final VoidCallback? openInbox;
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: inbox,
    builder: (context, _) => Material(
      color: Colors.white,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: Row(
          children: [
            Expanded(
              child: Text(
                inbox.errorMessage ??
                    (inbox.active.isEmpty
                        ? (inbox.isDemo ? '앱 안 알림 · 메모리 보관' : '앱 안 알림')
                        : '채점 중 ${inbox.active.length}건${inbox.isDemo ? ' · 예시' : ''}'),
                style: const TextStyle(fontSize: 12),
              ),
            ),
            TextButton.icon(
              key: const ValueKey('evaluation-inbox-button'),
              onPressed: openInbox,
              icon: Badge(
                isLabelVisible: inbox.unreadCount > 0,
                label: Text('${inbox.unreadCount}'),
                child: const Icon(Icons.notifications_outlined),
              ),
              label: Text('알림 ${inbox.unreadCount}개'),
            ),
          ],
        ),
      ),
    ),
  );
}

class EvaluationInboxSheet extends StatelessWidget {
  const EvaluationInboxSheet({
    super.key,
    required this.inbox,
    required this.openResult,
  });
  final EvaluationInbox inbox;
  final ValueChanged<String> openResult;
  @override
  Widget build(BuildContext context) => SafeArea(
    child: SizedBox(
      height: MediaQuery.sizeOf(context).height * .75,
      child: ListenableBuilder(
        listenable: inbox,
        builder: (context, _) => Column(
          children: [
            Padding(
              padding: const EdgeInsets.all(16),
              child: Row(
                children: [
                  const Expanded(
                    child: Text(
                      '채점 알림',
                      style: TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                  ),
                  TextButton(
                    onPressed: inbox.unreadCount == 0
                        ? null
                        : inbox.markAllRead,
                    child: const Text('모두 읽음'),
                  ),
                  IconButton(
                    tooltip: '알림 닫기',
                    onPressed: () => Navigator.pop(context),
                    icon: const Icon(Icons.close),
                  ),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Text(
                inbox.isDemo
                    ? '다른 화면에서도 채점이 이어집니다. 앱을 닫거나 새로고침하면 예시 작업과 알림은 사라져요.'
                    : '다른 화면에서도 채점이 이어져요. 다시 연결하면 서버 기록을 불러옵니다. 알림 읽음은 이 실행 중에만 유지돼요.',
                style: TextStyle(fontSize: 12),
              ),
            ),
            Expanded(
              child: ListView(
                children: [
                  for (final record in inbox.active)
                    ListTile(
                      leading: const Icon(Icons.hourglass_top),
                      title: Text(record.title),
                      subtitle: Text(
                        inbox.isDemo
                            ? '채점 중 · 예시 / 다른 화면을 이용해도 돼요.'
                            : '채점 중 / 다른 화면을 이용해도 돼요.',
                      ),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => openResult(record.id),
                    ),
                  if (inbox.active.isEmpty && inbox.notices.isEmpty)
                    const Padding(
                      padding: EdgeInsets.all(24),
                      child: Text('아직 받은 채점 알림이 없어요.'),
                    ),
                  for (final notice in inbox.notices)
                    ListTile(
                      leading: Icon(
                        notice.isRead
                            ? Icons.notifications_none
                            : Icons.notifications_active_outlined,
                      ),
                      title: Text(notice.message),
                      subtitle: Text(
                        '${notice.recordTitle}\n${notice.createdAt.hour.toString().padLeft(2, '0')}:${notice.createdAt.minute.toString().padLeft(2, '0')} · ${notice.isRead ? '읽음' : '읽지 않음'}',
                      ),
                      isThreeLine: true,
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () {
                        inbox.markRead(notice.id);
                        openResult(notice.submissionId);
                      },
                    ),
                ],
              ),
            ),
          ],
        ),
      ),
    ),
  );
}
