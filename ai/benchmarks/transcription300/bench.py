"""Opt-in paired transcription benchmark. No web server, account creation or service database."""

import argparse
import fcntl
import json
import multiprocessing as mp
import os
import pwd
import socket
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from decimal import Decimal
from pathlib import Path

import worker
from dataset import fingerprint, import_zip, inventory, load, ordered, private_dir
from meter import Blocked, TOKENS, db, init, micros
from report import report

REVS = {
    "before": "69d8cc693aad77c92d0cf94d7d62a4e741c5fbb2",
    "after": "77d013fe9285b4e64efe5f5d7c4a7b0f4a3f2190",
}
ATTEST = Path("/etc/study-stronger/transcription-bench-v010.json")


def live_config(folder):
    if (
        not ATTEST.is_file()
        or ATTEST.is_symlink()
        or ATTEST.stat().st_uid != 0
        or ATTEST.stat().st_mode & 0o022
    ):
        raise Blocked("0.10 operator provisioning required")
    cfg = json.loads(ATTEST.read_text())
    if (
        cfg["environment"] != "lightsail-0.10"
        or cfg["hostname"] != socket.gethostname()
        or cfg["user"] != pwd.getpwuid(os.getuid()).pw_name
        or os.getuid() == 0
        or Path(cfg["campaign_dir"]).resolve() != folder.resolve()
        or not cfg["user"].startswith("bench-")
        or not os.environ.get("BENCH_ANTHROPIC_API_KEY")
    ):
        raise Blocked(
            "isolated 0.10 test user, campaign directory and dedicated secret required"
        )
    if (
        not cfg["tariff_verified_on"]
        or not cfg["model"]
        or type(cfg["context_tokens"]) is not int
        or cfg["context_tokens"] < 16000
        or set(cfg["rates"]) != set(TOKENS)
        or any(
            not Decimal(str(x)).is_finite() or Decimal(str(x)) <= 0
            for x in cfg["rates"].values()
        )
    ):
        raise Blocked("operator-verified maximum tariff and model context required")
    return cfg


def check_repo(repo, wanted):
    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(repo), *args], text=True
        ).strip()

    if git("rev-parse", "HEAD") != wanted or git(
        "status", "--porcelain", "--untracked-files=all"
    ):
        raise Blocked("use an unmodified detached worktree at " + wanted)


def choose(stage, docs):
    if stage == "pilot":
        selected = docs[:10]
        n = 10
    elif stage == "performance":
        selected = docs[10:40]
        n = 30
    elif stage == "full":
        selected = docs[40:]
        n = 260
    else:
        selected = docs[:3]
        n = 3
    if len(selected) != n:
        raise Blocked(f"{stage} requires {n} distinct available inputs")
    return selected


def configure(a, docs, folder):
    cfg = (
        live_config(folder)
        if a.live
        else dict(
            model="offline-fixture",
            rates=dict.fromkeys(TOKENS, 1),
            context_tokens=200000,
            user="bench-local",
        )
    )
    for arm in REVS:
        check_repo(getattr(a, arm), REVS[arm])
    cap = micros(a.budget)
    if cap <= 0 or a.live and cap > micros(cfg["max_budget_usd"]):
        raise Blocked("invalid or unapproved budget")
    script_dir = Path(__file__).parent
    harness = fingerprint(
        {
            p.name: p.read_bytes().hex()
            for p in sorted(script_dir.glob("*.py"))
            if not p.name.startswith("test")
        }
    )
    common = dict(
        harness=harness,
        revisions=REVS,
        model=cfg["model"],
        mode="live" if a.live else "mock",
        user=cfg["user"],
        rates=cfg["rates"],
        context_tokens=cfg["context_tokens"],
        pages=a.page_workers,
        slots=a.api_slots,
        retries=a.retries,
        timeout=a.timeout,
        pilot_workers=a.doc_workers,
    )
    profile = fingerprint(
        {
            **common,
            "ordered_input": [
                (
                    d["id"],
                    d["sha256"],
                    d["mime"],
                    d["pages"],
                    d.get("subject"),
                    d.get("category"),
                    d.get("chapter"),
                    d.get("sub_type"),
                )
                for d in docs
            ],
        }
    )
    ledger = folder / "ledger.sqlite"
    init(ledger)
    with db(ledger) as c:
        old = c.execute("SELECT v FROM config WHERE k='profile'").fetchone()
        if old and old[0] != profile:
            raise Blocked("input/configuration fingerprint mismatch; do not reuse")
        c.execute("INSERT OR IGNORE INTO config VALUES ('profile',?)", (profile,))
    return dict(common, profile=profile, ledger=str(ledger), cap=cap, stage=a.stage)


def cell_key(cfg, arm, n, doc):
    return fingerprint([cfg["profile"], cfg["stage"], arm, n, doc["id"], doc["sha256"]])


def execute(a, docs):
    folder = a.output.resolve()
    private_dir(folder)
    with (folder / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        docs = ordered(docs)
        cfg = configure(a, docs, folder)
        selected = choose(a.stage, docs)
        if a.live and any(d.get("approved_for_claude") is not True for d in selected):
            raise Blocked("selected inputs not cleared for external processing")
        with db(cfg["ledger"]) as c:
            saved = {
                r[0]: json.loads(r[1])
                for r in c.execute("SELECT job,result FROM results")
            }
            if c.execute(
                "SELECT 1 FROM calls WHERE state='pending' LIMIT 1"
            ).fetchone():
                raise Blocked(
                    "unreconciled in-flight request; inspect campaign before resuming"
                )
            if (
                a.live
                and not a.retry_failed
                and c.execute(
                    "SELECT 1 FROM calls LEFT JOIN results USING(job) WHERE results.job IS NULL LIMIT 1"
                ).fetchone()
            ):
                raise Blocked(
                    "interrupted document with metered calls; review ledger before --retry-failed"
                )
        approval = f"{a.stage}:{fingerprint([cfg['profile'],cfg['cap'],a.full_workers if a.stage=='full' else None])[:12]}"
        if a.live and a.approve != approval:
            raise Blocked(f"requires explicit stage approval: --approve {approval}")
        pilot = {r["id"]: {} for r in saved.values() if r["stage"] == "pilot"}
        for r in saved.values():
            if r["stage"] == "pilot" and r["ok"]:
                pilot[r["id"]][r["arm"]] = r["transcription"]
        if a.stage != "pilot" and (
            len(pilot) != 10 or any(len(pair) != 2 for pair in pilot.values())
        ):
            raise Blocked("10 complete pilot pairs required first")
        if a.live and a.stage in ("performance", "full"):
            forecast = report(folder, docs)["forecast"]
            if not forecast or forecast["projected_campaign_usd"] > cfg["cap"] / 1e6:
                raise Blocked(
                    "missing pilot invoice usage or projected campaign exceeds budget"
                )
        if a.stage == "full":
            if not inventory(docs)["full_design"]:
                raise Blocked("300 verified category and subject allocations required")
            if (
                sum(r["stage"] == "performance" and r["ok"] for r in saved.values())
                != 180
            ):
                raise Blocked(
                    "complete 30 paired documents at each performance setting first"
                )
            if any(
                r["doc_workers"] != a.full_workers
                for r in saved.values()
                if r["stage"] == "full"
            ):
                raise Blocked("resume full stage at original document concurrency")
        ctx = mp.get_context("spawn")
        slots = ctx.BoundedSemaphore(a.api_slots)
        for n in (
            (1, 3, 5)
            if a.stage == "performance"
            else (
                (1,)
                if a.stage == "grade"
                else (a.full_workers,) if a.stage == "full" else (a.doc_workers,)
            )
        ):
            for arm in REVS:
                todo = [(cell_key(cfg, arm, n, d), d) for d in selected]
                todo = [
                    (k, d)
                    for k, d in todo
                    if k not in saved or (not saved[k]["ok"] and a.retry_failed)
                ]
                if not todo:
                    continue
                context = {**cfg, "workers": n}
                repo = a.after if a.stage == "grade" else getattr(a, arm)
                start = time.monotonic()
                cell = []
                with ProcessPoolExecutor(
                    n,
                    mp_context=ctx,
                    initializer=worker.setup,
                    initargs=(
                        str(repo.resolve()),
                        "after" if a.stage == "grade" else arm,
                        slots,
                    ),
                ) as pool:
                    it = iter(todo)
                    fs = set()

                    def submit():
                        pair = next(it, None)
                        if pair:
                            k, d = pair
                            fs.add(
                                pool.submit(
                                    worker.run,
                                    d,
                                    context,
                                    arm,
                                    k,
                                    start,
                                    pilot[d["id"]][arm] if a.stage == "grade" else None,
                                )
                            )

                    for _ in range(n):
                        submit()
                    while fs:
                        done, _ = wait(fs, return_when=FIRST_COMPLETED)
                        for f in done:
                            fs.remove(f)
                            result = f.result()
                            cell.append(result)
                            if result.get("error") in (
                                "BUDGET_LIMIT",
                                "TARIFF_BOUND_INVALID",
                                "HTTP_401",
                                "HTTP_403",
                                "INVALID_USAGE",
                            ):
                                raise Blocked(result["error"])
                        for _ in done:
                            submit()
                elapsed = time.monotonic() - start
                # A resumed/mixed cohort is not a throughput benchmark.
                if len(todo) == len(selected):
                    with db(cfg["ledger"]) as c:
                        for r in cell:
                            r["batch_seconds"] = elapsed
                            c.execute(
                                "UPDATE results SET result=? WHERE job=?",
                                (json.dumps(r), r["job"]),
                            )
        return report(folder, docs)


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import-zip")
    imp.add_argument("zip", type=Path)
    imp.add_argument("directory", type=Path)
    for cmd in ("inventory", "run", "report"):
        s = sub.add_parser(cmd)
        s.add_argument("manifest", type=Path)
        if cmd != "inventory":
            s.add_argument("output", type=Path)
        if cmd == "run":
            for arm in REVS:
                s.add_argument("--" + arm, type=Path, required=True)
            s.add_argument(
                "--stage",
                choices=("pilot", "performance", "full", "grade"),
                default="pilot",
            )
            s.add_argument("--doc-workers", type=int, choices=(1, 3, 5), default=1)
            s.add_argument("--full-workers", type=int, choices=(1, 3, 5), default=3)
            s.add_argument("--page-workers", type=int, choices=(1, 2, 3, 4), default=2)
            s.add_argument("--api-slots", type=int, choices=range(1, 17), default=3)
            s.add_argument("--retries", type=int, choices=range(4), default=2)
            s.add_argument(
                "--timeout",
                type=int,
                choices=range(30, 1801),
                default=300,
                metavar="SECONDS",
            )
            s.add_argument("--budget", default="100")
            s.add_argument("--live", action="store_true")
            s.add_argument("--approve", default="")
            s.add_argument("--retry-failed", action="store_true")
    a = p.parse_args()
    if a.cmd == "import-zip":
        print(json.dumps(inventory(import_zip(a.zip, a.directory)), ensure_ascii=False))
        return
    docs = load(a.manifest)
    if a.cmd == "inventory":
        print(json.dumps(inventory(docs), ensure_ascii=False))
        return
    if a.cmd == "report":
        private_dir(a.output)
        with (a.output / "run.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            out = report(a.output, docs)
    else:
        out = execute(a, docs)
    print(
        json.dumps(
            {
                k: out[k]
                for k in (
                    "mode",
                    "total_calls",
                    "total_http_calls",
                    "billed_estimate_usd",
                    "unresolved_reserved_usd",
                    "forecast",
                )
            }
        )
    )
    if any(not r["ok"] for r in out["documents"]):
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except Blocked as e:
        raise SystemExit("BLOCKED: " + str(e))
