"""Manage test-web invites and account access using the test DB administrator."""

import argparse
import secrets
import sys
from uuid import UUID

import psycopg

from service_auth import token_hash


def issue_invite(connection, hours):
    code = secrets.token_urlsafe(18)
    row = connection.execute(
        'INSERT INTO public.web_beta_invites(code_hash,expires_at) '
        "VALUES(%s,clock_timestamp()+%s*interval '1 hour') RETURNING id,expires_at",
        (token_hash(code), hours),
    ).fetchone()
    return code, row


def disable_account(connection, username):
    user = connection.execute(
        "UPDATE public.users SET status='DISABLED' WHERE status='ACTIVE' "
        'AND id=(SELECT user_id FROM public.web_beta_credentials WHERE username=%s) RETURNING id',
        (username.lower(),),
    ).fetchone()
    if user:
        connection.execute(
            "UPDATE public.auth_sessions SET revoked_at=clock_timestamp(),revoke_reason='ACCOUNT_DISABLED' "
            'WHERE user_id=%s AND revoked_at IS NULL', (user[0],),
        )
    return bool(user)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default='study_rpg_v010')
    commands = parser.add_subparsers(dest='command', required=True)
    create = commands.add_parser('issue-invite')
    create.add_argument('--hours', type=int, choices=range(1, 721), metavar='1..720', default=168)
    commands.add_parser('list-invites')
    revoke = commands.add_parser('revoke-invite')
    revoke.add_argument('invite_id', type=UUID)
    disable = commands.add_parser('disable-account')
    disable.add_argument('username')
    args = parser.parse_args()
    with psycopg.connect(dbname=args.database, connect_timeout=5) as connection:
        if args.command == 'issue-invite':
            code, (invite_id, expires) = issue_invite(connection, args.hours)
            connection.commit()
            print(f'Invite {invite_id} expires at {expires.isoformat()}', file=sys.stderr)
            print(code)
        elif args.command == 'list-invites':
            for row in connection.execute(
                'SELECT id,expires_at,redeemed_at,revoked_at FROM public.web_beta_invites ORDER BY created_at DESC',
            ):
                print(*row, sep='\t')
        elif args.command == 'revoke-invite':
            row = connection.execute(
                'UPDATE public.web_beta_invites SET revoked_at=clock_timestamp() '
                'WHERE id=%s AND redeemed_at IS NULL AND revoked_at IS NULL RETURNING id', (args.invite_id,),
            ).fetchone()
            if not row:
                raise SystemExit('No unused invite found.')
        elif not disable_account(connection, args.username):
            raise SystemExit('No active test-web account found.')


if __name__ == '__main__':
    main()
