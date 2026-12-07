import csv
import json
import math
import re
import statistics as stats
from collections import Counter, defaultdict

from dataset import write_json
from meter import TOKENS, db


def distance(a, b):
    if len(b) > len(a):
        a, b = b, a
    last = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(last[j] + 1, row[-1] + 1, last[j - 1] + (x != y)))
        last = row
    return last[-1]


def quality(r, truth):
    if not truth or not r.get("transcription"):
        return {"truth_status": "unverified"}
    blocks = defaultdict(list)
    for it in r["transcription"]["items"]:
        for b in it["studentBlocks"]:
            order = int(b["blockId"].split("-b")[-1])
            blocks[b["page"]].append((order, b["content"]))
    errors = chars = math_errors = math_count = missing = 0
    for p, text in enumerate(truth["pages"], 1):
        got = "\n".join(v for _, v in sorted(blocks[p]))
        errors += distance(text, got)
        chars += len(text)
        missing += bool(text.strip() and not got.strip())

        def formulas(s):
            return [
                tuple(
                    re.findall(
                        r"\\[A-Za-z]+|\\.|[^\s]",
                        x.replace(r"\dfrac", r"\frac").replace(r"\tfrac", r"\frac"),
                    )
                )
                for group in re.findall(
                    r"(?<!\\)\$\$(.+?)(?<!\\)\$\$|\\\((.+?)\\\)|\\\[(.+?)\\\]|(?<!\\)\$(.+?)(?<!\\)\$",
                    s,
                    re.S,
                )
                for x in group
                if x
            ]

        ref, hyp = formulas(text), formulas(got)
        math_count += len(ref)
        math_errors += distance(ref, hyp)
    # Meaning is explicitly human judged against the exact candidate hash, never inferred from an answer key.
    from dataset import fingerprint

    key = fingerprint(r["transcription"]["items"])
    judgment = truth.get("semantic_reviews", {}).get(key)
    semantic = None
    if judgment is not None:
        yes, total = judgment["matches"], judgment["reviewed"]
        if (
            type(yes) is not int
            or type(total) is not int
            or not 0 <= yes <= total
            or not total
        ):
            raise ValueError("invalid human semantic review")
        semantic = yes / total
    return dict(
        truth_status="human",
        cer=errors / chars if chars else None,
        formula_accuracy=max(0, 1 - math_errors / math_count) if math_count else None,
        semantic_match=semantic,
        review_hash=key,
        missing_written_pages=missing,
    )


def distribution(times):
    if not times:
        return dict(mean=None, median=None, p95=None, p99=None)
    xs = sorted(times)
    return dict(
        mean=stats.mean(xs),
        median=stats.median(xs),
        p95=xs[math.ceil(len(xs) * 0.95) - 1],
        p99=xs[math.ceil(len(xs) * 0.99) - 1],
    )


def report(folder, docs):
    corpus = {d["id"]: d for d in docs}
    with db(folder / "ledger.sqlite") as c:
        results = [
            json.loads(r[0])
            for r in c.execute("SELECT result FROM results ORDER BY job")
        ]
        calls = [dict(r) for r in c.execute("SELECT * FROM calls ORDER BY rowid")]
    by_job = defaultdict(list)
    for req in calls:
        by_job[req["job"]].append(req)
    groups = defaultdict(list)
    for r in results:
        source = corpus.get(r["id"])
        if not source or source["sha256"] != r["sha256"]:
            raise ValueError("report inputs do not match the stored transcription")
        reqs = by_job[r["job"]]
        usage = Counter()
        for req in reqs:
            if req["usage"]:
                usage.update(json.loads(req["usage"]))
        r.update(quality(r, source.get("truth") if r["mode"] == "live" else None))
        r.update(
            calls=len(reqs),
            cost_usd=sum(a["cost"] or 0 for a in reqs) / 1e6,
            held_usd=sum(a["reserve"] for a in reqs if a["cost"] is None) / 1e6,
            api_wait_s=sum(a["wait"] for a in reqs),
            errors_by_attempt=dict(Counter(a["reason"] for a in reqs if a["reason"])),
            transport_retries=sum(a["retry_no"] > 0 for a in reqs),
            retry_or_review_calls=(
                sum(max(0, n - 1) for n in Counter(a["page"] for a in reqs).values())
                if r["stage"] != "grade"
                else None
            ),
            **{k: usage[k] for k in TOKENS},
        )
        groups[(r["stage"], r["arm"], r["doc_workers"])].append(r)
    summary = []
    for (stage, arm, con), rs in sorted(groups.items()):
        good = [r for r in rs if r["ok"]]

        def avg(k):
            vals = [r[k] for r in good if r.get(k) is not None]
            return stats.mean(vals) if vals else None

        cost = sum(r["cost_usd"] for r in rs)
        summary.append(
            dict(
                stage=stage,
                arm=arm,
                doc_workers=con,
                documents=len(rs),
                successes=len(good),
                success_rate=len(good) / len(rs),
                **distribution([r["seconds"] for r in good]),
                by_pages={
                    p: distribution([r["seconds"] for r in good if r["pages"] == p])
                    for p in sorted({r["pages"] for r in rs})
                },
                cer=avg("cer"),
                formula_accuracy=avg("formula_accuracy"),
                semantic_match=avg("semantic_match"),
                failures=dict(Counter(r["error"] for r in rs if not r["ok"])),
                cost_usd=cost,
                per_document_usd=cost / len(rs),
            )
        )
    pilot = [r for r in results if r["stage"] == "pilot"]
    projection = None
    if (
        len(pilot) == 20
        and all(r["ok"] and r["mode"] == "live" for r in pilot)
        and all(
            any(a["state"] == "ok" and a["usage"] for a in by_job[r["job"]])
            for r in pilot
        )
        and all(a["cost"] is not None for a in calls)
    ):
        # 10 pairs once; 30 pairs at three document concurrencies; 260 pairs once.
        pair = sum(r["cost_usd"] for r in pilot) / 10
        projection = {
            "pilot_per_pair_usd": pair,
            "planned_pairs": 360,
            "projected_campaign_usd": pair * 360,
            "excludes_optional_grade": True,
        }
    perf = [r for r in results if r["stage"] == "performance" and r["arm"] == "after"]
    rates = {}
    for n in (1, 3, 5):
        cell = [r for r in perf if r["doc_workers"] == n]
        if len(cell) == 30 and all(
            r["ok"] and not r["held_usd"] and r.get("batch_seconds") for r in cell
        ):
            rates[n] = len(cell) / max(r["batch_seconds"] for r in cell)
    grades = defaultdict(dict)
    for r in results:
        if r["stage"] == "grade":
            grades[r["id"]][r["arm"]] = r.get("grades") if r["ok"] else None
    for pair in grades.values():
        pair["same_grades"] = (
            pair.get("before") == pair.get("after")
            if pair.get("before") and pair.get("after")
            else None
        )
    mode = results[0]["mode"] if results else "unstarted"
    out = dict(
        mode=mode,
        summary=summary,
        documents=results,
        billed_estimate_usd=sum(r["cost"] or 0 for r in calls) / 1e6,
        unresolved_reserved_usd=sum(r["reserve"] for r in calls if r["cost"] is None)
        / 1e6,
        total_calls=len(calls),
        total_http_calls=len(calls) if mode == "live" else 0,
        forecast=projection,
        throughput_docs_s=rates,
        recommended_doc_workers=(
            max(rates, key=rates.get) if len(rates) == 3 and mode == "live" else None
        ),
        grade_pairs=dict(grades),
    )
    write_json(folder / "results.json", out)
    fields = (
        "id",
        "stage",
        "mode",
        "arm",
        "subject",
        "category",
        "mime",
        "pages",
        "model",
        "prompt",
        "doc_workers",
        "page_workers",
        "ok",
        "seconds",
        "queue_s",
        "page_request_s",
        "cpu_s",
        "process_peak_kib",
        "host_cpu_busy_fraction",
        "host_available_kib",
        "truth_status",
        "cer",
        "formula_accuracy",
        "semantic_match",
        "missing_source_pages",
        "pages_without_blocks",
        "source_order_error",
        "calls",
        "retry_or_review_calls",
        "transport_retries",
        "errors_by_attempt",
        "error",
        "api_wait_s",
        *TOKENS,
        "cost_usd",
        "held_usd",
    )
    with (folder / "results.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in results:
            w.writerow(
                {
                    k: json.dumps(v) if isinstance(v, (list, dict)) else v
                    for k, v in r.items()
                }
            )

    def fmt(n):
        return "N/A" if n is None else f"{n:.3f}"

    lines = [
        f"# Transcription benchmark · {mode}",
        f"Calls: {len(calls)} · metered ${out['billed_estimate_usd']:.6f} · unresolved reservations ${out['unresolved_reserved_usd']:.6f}",
        "",
        "|Stage / arm / workers|Success|Mean s|Median s|P95 s|P99 s|CER|Formula|Semantic|USD/doc|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in summary:
        lines.append(
            f"|{s['stage']} / {s['arm']} / {s['doc_workers']}|{s['successes']}/{s['documents']}|"
            + "|".join(
                fmt(s[k])
                for k in (
                    "mean",
                    "median",
                    "p95",
                    "p99",
                    "cer",
                    "formula_accuracy",
                    "semantic_match",
                    "per_document_usd",
                )
            )
            + "|"
        )
    lines += [
        "",
        "|Stage / arm / workers|Pages|Mean s|P95 s|Total USD|Failure reasons|",
        "|---|---:|---:|---:|---:|---|",
    ]
    for s in summary:
        for n, t in s["by_pages"].items():
            lines.append(
                f"|{s['stage']} / {s['arm']} / {s['doc_workers']}|{n}|{fmt(t['mean'])}|{fmt(t['p95'])}|"
                f"{s['cost_usd']:.6f} (cell)|{s['failures'] or 'none'}|"
            )
    pilot_cost = sum(r["cost_usd"] for r in pilot)
    lines += [
        "",
        f"Pilot: {len(pilot)} arm results, metered ${pilot_cost:.6f}.",
        f"Projected paid campaign: {projection or 'N/A — requires 10 complete live pairs with usage.'}",
        f"Throughput-tested recommendation: {out['recommended_doc_workers'] or 'N/A'}",
        "Page-count breakdown, per-page timings, failures and paired outputs: results.json.",
        "Next checks: review failed pages, label unknown strata, obtain human references and adjudicate semantic disagreements.",
    ]
    (folder / "report.md").write_text("\n".join(lines) + "\n")
    return out
