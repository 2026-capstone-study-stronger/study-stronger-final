"""All migrations through 015, account regressions and learning-link acceptance tests.

Creates/stops a temporary PostgreSQL cluster and isolated storage. Never uses
the .env database, real AI keys or deployment services. --learning-only for iteration.
"""
from run_account_isolation import main

if __name__=='__main__':
    raise SystemExit(main(include_learning=True))
