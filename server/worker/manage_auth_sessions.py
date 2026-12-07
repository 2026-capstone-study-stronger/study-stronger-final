"""Auth maintenance: dry-run by default. Never deletes users or learning files.

--apply revokes expired sessions. Optional --purge-auth-before YYYY-MM-DD
removes only expired auth metadata, with a minimum 30-day retention and a
separate database role that has DELETE permissions. API role cannot purge.
"""
import argparse
from datetime import date, datetime, time, timedelta, timezone
import json

from database import connect_db

AUTH_TABLES = ('auth_login_attempts', 'auth_registration_tickets', 'auth_refresh_tokens', 'auth_sessions')
EXPIRED = """s.revoked_at IS NULL AND (s.expires_at<=clock_timestamp() OR EXISTS(
    SELECT 1 FROM public.users u WHERE u.id=s.user_id
      AND u.account_type='GUEST' AND u.guest_expires_at<=clock_timestamp()))"""


def maintain(c, *, apply=False, purge_before=None):
    with c.transaction():
        now = c.execute('SELECT clock_timestamp() AS now').fetchone()['now']
        if purge_before is not None and purge_before > now - timedelta(days=30):
            raise ValueError('인증 이력은 최소 30일 보존하세요.')
        report = {'dryRun': not apply, 'serverNow': now, 'purgeBefore': purge_before,
                  'expiredGuestAccounts': c.execute("SELECT count(*) AS n FROM public.users WHERE account_type='GUEST' AND guest_expires_at<=clock_timestamp()").fetchone()['n'],
                  'sessionsToRevoke': c.execute('SELECT count(*) AS n FROM public.auth_sessions s WHERE ' + EXPIRED).fetchone()['n']}
        if apply:
            c.execute("UPDATE public.auth_sessions s SET revoked_at=clock_timestamp(),revoke_reason='EXPIRED' WHERE " + EXPIRED)
        if purge_before is not None:
            conditions = {
                'auth_login_attempts': 'expires_at<=%s',
                'auth_registration_tickets': 'expires_at<=%s',
                'auth_refresh_tokens': 'expires_at<=%s AND EXISTS(SELECT 1 FROM public.auth_sessions s WHERE s.id=session_id AND s.expires_at<=%s)',
                'auth_sessions': ('expires_at<=%s AND revoked_at<=%s '
                                  'AND NOT EXISTS(SELECT 1 FROM public.auth_login_attempts a WHERE a.guest_session_id=auth_sessions.id AND a.expires_at>%s) '
                                  'AND NOT EXISTS(SELECT 1 FROM public.auth_registration_tickets t WHERE t.guest_session_id=auth_sessions.id AND t.expires_at>%s) '
                                  'AND NOT EXISTS(SELECT 1 FROM public.auth_refresh_tokens r WHERE r.session_id=auth_sessions.id AND r.expires_at>%s)')}
            report['expiredAuthRows'] = {}
            if apply:
                for table in AUTH_TABLES:
                    permitted = c.execute('SELECT has_table_privilege(current_user,%s,%s) AS allowed',
                                          ('public.' + table, 'DELETE')).fetchone()['allowed']
                    if not permitted:
                        raise ValueError('인증 이력 삭제에는 별도 유지관리 DB 권한이 필요합니다. 앱 계정은 삭제할 수 없습니다.')
            for table, condition in conditions.items():
                params = (purge_before,) * condition.count('%s')
                report['expiredAuthRows'][table] = c.execute('SELECT count(*) AS n FROM public.' + table + ' WHERE ' + condition, params).fetchone()['n']
                if apply:
                    c.execute('DELETE FROM public.' + table + ' WHERE ' + condition, params)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--purge-auth-before', type=date.fromisoformat)
    args = parser.parse_args()
    cutoff = datetime.combine(args.purge_auth_before, time.min, timezone.utc) if args.purge_auth_before else None
    with connect_db() as c:
        result = maintain(c, apply=args.apply, purge_before=cutoff)
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))


if __name__ == '__main__':
    main()
