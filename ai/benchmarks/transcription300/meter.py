"""One local SQLite ledger per campaign. All amounts are integer micro-USD."""

import http.client
import json
import math
import os
import random
import sqlite3
import ssl
import threading
import time
from contextlib import closing, contextmanager
from decimal import Decimal, ROUND_CEILING
from email.utils import parsedate_to_datetime
from uuid import uuid4

TOKENS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)
PAGE = threading.local()


class Blocked(RuntimeError):
    pass


def micros(usd):
    n = Decimal(str(usd))
    if not n.is_finite() or n <= 0:
        raise ValueError("expected positive USD limit")
    return int(n * 1_000_000)


def price(usage, rates):
    cost = sum(Decimal(str(rates[k])) * usage[k] for k in TOKENS)
    return int(cost.to_integral_value(rounding=ROUND_CEILING))


@contextmanager
def db(path):
    with closing(sqlite3.connect(path, timeout=30)) as con, con:
        con.row_factory = sqlite3.Row
        yield con


def init(path):
    with db(path) as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS config(k TEXT PRIMARY KEY,v TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY, job TEXT NOT NULL, page INTEGER,
          state TEXT NOT NULL, reserve INTEGER NOT NULL, cost INTEGER, usage TEXT, duration REAL,
          wait REAL NOT NULL, reason TEXT, retry_no INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS calls_job ON calls(job);
        CREATE TABLE IF NOT EXISTS results(job TEXT PRIMARY KEY, result TEXT NOT NULL);
        """)


def reserve(path, job, page, bound, cap, wait, retry_no=0):
    with db(path) as c:
        c.execute("BEGIN IMMEDIATE")
        total = c.execute(
            "SELECT COALESCE(SUM(COALESCE(cost,reserve)),0) FROM calls"
        ).fetchone()[0]
        if total + bound > cap:
            raise Blocked("BUDGET_LIMIT")
        rid = uuid4().hex
        c.execute(
            "INSERT INTO calls(id,job,page,state,reserve,wait,retry_no) VALUES(?,?,?,'pending',?,?,?)",
            (rid, job, page, bound, wait, retry_no),
        )
        return rid


def finish(path, rid, state, cost, usage, start, reason=None):
    with db(path) as c:
        c.execute(
            "UPDATE calls SET state=?,cost=?,usage=?,duration=?,reason=? WHERE id=?",
            (
                state,
                cost,
                json.dumps(usage) if usage is not None else None,
                time.monotonic() - start,
                reason,
                rid,
            ),
        )


def retry_delay(n, header):
    jitter = random.uniform(0, min(16, 2**n))
    if header:
        try:
            value = float(header)
        except ValueError:
            try:
                value = parsedate_to_datetime(header).timestamp() - time.time()
            except (TypeError, ValueError, OverflowError):
                value = 0
        if math.isfinite(value):
            return max(jitter, value)
    return jitter


def transport(body, timeout):
    # Fixed host, verified TLS, no redirects/proxies, no key in argv, responses or logs.
    with closing(
        http.client.HTTPSConnection(
            "api.anthropic.com", timeout=timeout, context=ssl.create_default_context()
        )
    ) as conn:
        conn.request(
            "POST",
            "/v1/messages",
            body=json.dumps(body).encode(),
            headers={
                "content-type": "application/json",
                "anthropic-version": "2023-06-01",
                "x-api-key": os.environ["BENCH_ANTHROPIC_API_KEY"],
            },
        )
        r = conn.getresponse()
        return (
            r.status,
            r.getheader("Retry-After"),
            r.read(4_000_001 if r.status == 200 else 4096),
        )


class Meter:
    def __init__(self, cfg, job, slots, mock_reply):
        self.cfg, self.job, self.slots, self.mock_reply = cfg, job, slots, mock_reply
        self.deadline = time.monotonic() + cfg["timeout"]
        self.no_schema = threading.Event()

    def post(self, body):
        cfg = self.cfg
        body = dict(body)
        live = cfg["mode"] == "live"
        rates = cfg["rates"]
        max_out = body["max_tokens"]
        if body["model"] != cfg["model"] or not 1 <= max_out <= 64000:
            raise Blocked("UNPRICED_MODEL")
        # Reserve the published model context ceiling at the most expensive INPUT rate.
        # No image-size heuristic or historical average is a hard spending boundary.
        bound = (
            price(
                dict(zip(TOKENS, [cfg["context_tokens"], max_out, 0, 0])),
                {
                    **rates,
                    "input_tokens": max(
                        Decimal(str(rates[k])) for k in TOKENS if k != "output_tokens"
                    ),
                },
            )
            if live
            else 0
        )
        for n in range(cfg["retries"] + 1):
            t = time.monotonic()
            if not self.slots.acquire(timeout=max(0, self.deadline - t)):
                raise Blocked("API_QUEUE_TIMEOUT")
            try:
                left = self.deadline - time.monotonic()
                if left <= 0:
                    raise Blocked("TIMEOUT")
                if self.no_schema.is_set():
                    body.pop("output_config", None)
                rid = reserve(
                    cfg["ledger"],
                    self.job,
                    getattr(PAGE, "number", None),
                    bound,
                    cfg["cap"],
                    time.monotonic() - t,
                    n,
                )
                start = time.monotonic()
                try:
                    if live:
                        status, header, raw = transport(body, min(90, left))
                    else:
                        time.sleep(0.012)
                        status, header, raw = (
                            200,
                            None,
                            json.dumps(
                                {
                                    "content": [
                                        {
                                            "type": "text",
                                            "text": json.dumps(self.mock_reply()),
                                        }
                                    ],
                                    "usage": dict.fromkeys(TOKENS, 0),
                                    "stop_reason": "end_turn",
                                }
                            ).encode(),
                        )
                except (OSError, http.client.HTTPException):
                    status, header, raw = 0, None, b""
                if status == 200:
                    try:
                        resp = json.loads(raw)
                        u = resp["usage"]
                        usage = {
                            k: u.get(k, 0) if k.startswith("cache") else u[k]
                            for k in TOKENS
                        }
                        if any(type(v) is not int or v < 0 for v in usage.values()):
                            raise ValueError("invalid usage")
                        if any(u.get("server_tool_use", {}).values()) or u.get(
                            "service_tier", "standard"
                        ) not in ("standard", None):
                            raise ValueError("unpriced service")
                        charged = price(usage, rates) if live else 0
                    except (TypeError, KeyError, ValueError, AttributeError):
                        finish(
                            cfg["ledger"],
                            rid,
                            "unknown",
                            None,
                            None,
                            start,
                            "INVALID_USAGE",
                        )
                        raise Blocked("INVALID_USAGE") from None
                    finish(cfg["ledger"], rid, "ok", charged, usage, start)
                    if charged > bound:
                        raise Blocked("TARIFF_BOUND_INVALID")
                    return resp
                reason = f"HTTP_{status}" if status else "TRANSPORT_UNKNOWN"
                definite = status in (400, 401, 403, 404, 413, 422, 429)
                finish(
                    cfg["ledger"],
                    rid,
                    "refused" if definite else "unknown",
                    0 if definite else None,
                    None,
                    start,
                    reason,
                )
            finally:
                self.slots.release()
            grammar = (
                status == 400
                and "output_config" in body
                and any(
                    key in raw.lower()
                    for key in (b"grammar", b"json_schema", b"output_config")
                )
            )
            if grammar:
                self.no_schema.set()
            if n == cfg["retries"] or not (
                grammar or status in (0, 408, 429) or 500 <= status < 600
            ):
                raise Blocked(reason)
            delay = retry_delay(n, header)
            if delay >= self.deadline - time.monotonic():
                raise Blocked("RETRY_AFTER_DEADLINE")
            time.sleep(delay)
