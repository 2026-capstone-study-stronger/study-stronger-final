"""Explicit administrator connections for offline collection tools only."""
from contextlib import contextmanager
import os
import subprocess

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row


def require(condition, message):
    if not condition:
        raise ValueError(message)


class Administrator:
    def __init__(self, database, local):
        self.database, self.local = database, local
        self.dsn = os.environ.get('COLLECTION_ADMIN_DSN', '')
        if local:
            import pwd
            require(os.getuid() == 0 and int(os.environ.get('SUDO_UID', '0')) > 0,
                    '--local-admin requires sudo from the server file owner.')
            self.postgres = pwd.getpwnam('postgres')
            # All files are created as the invoking user. Elevation is confined
            # to peer authentication and spawning PostgreSQL backup utilities.
            os.setegid(int(os.environ['SUDO_GID']))
            os.seteuid(int(os.environ['SUDO_UID']))
        else:
            require(bool(self.dsn), 'Set COLLECTION_ADMIN_DSN or use sudo --local-admin.')

    @contextmanager
    def elevated(self):
        uid = os.geteuid()
        if self.local:
            os.seteuid(0)
        try:
            yield
        finally:
            if self.local:
                os.seteuid(uid)

    def connect(self, database=None):
        name = database or self.database
        if self.local:
            with self.elevated():
                os.seteuid(self.postgres.pw_uid)
                try:
                    c = psycopg.connect(host='/var/run/postgresql', dbname=name,
                                        user='postgres', autocommit=True, row_factory=dict_row)
                finally:
                    os.seteuid(0)
        else:
            c = psycopg.connect(self.dsn, dbname=name, autocommit=True, row_factory=dict_row)
        require(c.execute('SELECT rolsuper FROM pg_roles WHERE rolname=current_user').fetchone()['rolsuper'],
                'Administrator connection required.')
        return c

    def utility(self, program, arguments, *, database=None, stdout=None, stdin=None):
        env = os.environ.copy()
        kwargs = {}
        if self.local:
            env.update(PGHOST='/var/run/postgresql', PGUSER='postgres')
            env.pop('PGPASSWORD', None)
            kwargs.update(user=self.postgres.pw_uid, group=self.postgres.pw_gid, extra_groups=[])
        else:
            config = conninfo_to_dict(self.dsn)
            for key in ('host', 'port', 'user', 'password', 'sslmode', 'sslrootcert', 'service'):
                if key in config:
                    env['PG' + key.upper()] = config[key]
        env['PGDATABASE'] = database or self.database
        # The child is started while privileged, then the parent immediately
        # returns to the file owner while waiting. No secret enters argv/output.
        with self.elevated():
            process = subprocess.Popen([program, '--no-password', *arguments], env=env,
                                       stdin=stdin, stdout=stdout or subprocess.PIPE, stderr=subprocess.PIPE, **kwargs)
        output, error = process.communicate()
        require(process.returncode == 0, f'{program} failed; database operation stopped.')
        return output
