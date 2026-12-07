"""Combined PR #10/#11/#12 migrations, DB regressions and HTTP checks."""
from run_account_isolation import main

if __name__ == "__main__":
    raise SystemExit(main(include_learning=True))
