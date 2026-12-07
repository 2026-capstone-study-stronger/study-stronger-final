"""Each process imports exactly one pinned adapter. Never import the server or write learning data."""

import contextlib
import json
import os
import resource
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

from dataset import digest
from meter import Blocked, Meter, PAGE, db


class DrainingPool(ThreadPoolExecutor):
    def shutdown(self, wait=True, *, cancel_futures=False):
        # Do not reuse a worker (or remove its metering hooks) while an old request is in flight.
        return super().shutdown(wait=True, cancel_futures=cancel_futures)


def setup(repo, arm, slots):
    global adapter, transcribe, slots_shared
    for k in list(os.environ):
        if k.startswith(("ANTHROPIC_", "AI_", "DB_", "PG", "LEARNING_")):
            del os.environ[k]
    os.environ.update(AI_MOCK="1", OPENBLAS_NUM_THREADS="1", OPENCV_FOR_THREADS_NUM="1")
    sys.path.insert(0, str(Path(repo) / "12_코드/pipeline"))
    import worker_adapter as adapter
    import transcribe

    if arm == "before":
        transcribe.CHUNK = 1
    slots_shared = slots


def metrics():
    cpu = Path("/proc/stat").read_text().splitlines()[0].split()[1:9]
    cpu = list(map(int, cpu))
    mem = dict(
        line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines()
    )
    return sum(cpu), cpu[3] + cpu[4], int(mem["MemAvailable"].split()[0])


def run(doc, cfg, arm, job, queued, grade_input=None):
    sid = doc["id"]
    uid = lambda s: str(uuid5(NAMESPACE_URL, cfg["user"] + "/" + sid + "/" + s))
    meta = {
        "submissionId": uid("document"),
        "transcriptionId": uid(arm),
        "evaluationId": uid("evaluation"),
    }
    result = dict(
        id=sid,
        arm=arm,
        stage=cfg["stage"],
        mode=cfg["mode"],
        doc_workers=cfg["workers"],
        page_workers=cfg["pages"],
        global_slots=cfg["slots"],
        sha256=doc["sha256"],
        subject=doc.get("subject"),
        category=doc.get("category"),
        mime=doc["mime"],
        pages=doc["pages"],
        model=cfg["model"],
        revision=cfg["revisions"][arm if grade_input is None else "after"],
        prompt=transcribe.PROMPT.stem,
        job=job,
        queue_s=time.monotonic() - queued,
    )
    t = time.monotonic()
    cpu = time.process_time()
    machine = metrics()
    kind = "transcription" if grade_input is None else "evaluation"
    # Use the real JSON/schema path in both modes; replace only the Messages transport.
    client = adapter.make_client(mock=True, model=cfg["model"])
    client.mock = False
    met = Meter(cfg, job, slots_shared, lambda: adapter.pl.mock_responder(kind))
    client._post = met.post
    client.transcription_concurrency = cfg["pages"]
    if hasattr(adapter, "TranscriptionOptions"):
        client.transcription_options = adapter.TranscriptionOptions(
            total_seconds=cfg["timeout"]
        )
    prepare, chunk = transcribe.prepare_image, transcribe._transcribe_chunk
    page_times = {}
    serial = iter(range(1, doc["pages"] + 1))

    def prep(*a, **kw):
        p = prepare(*a, **kw)
        p["_bench_index"] = (
            getattr(PAGE, "number", None) if kw.get("detail") else next(serial)
        )
        return p

    def timed(preps, *a):
        n = preps[0]["_bench_index"]
        previous = getattr(PAGE, "number", None)
        PAGE.number = n
        start = time.monotonic()
        try:
            return chunk(preps, *a)
        finally:
            page_times.setdefault(n, []).append(time.monotonic() - start)
            PAGE.number = previous

    read_page = getattr(transcribe, "_read_page", None)

    def indexed(index, *a):
        PAGE.number = index + 1
        try:
            return read_page(index, *a)
        finally:
            PAGE.number = None

    try:
        with contextlib.ExitStack() as stack:
            stack.enter_context(
                patch(
                    "urllib.request.urlopen", side_effect=Blocked("UNMETERED_NETWORK")
                )
            )
            stack.enter_context(
                patch.object(transcribe, "ThreadPoolExecutor", DrainingPool)
            )
            stack.enter_context(
                patch.object(transcribe, "prepare_image", side_effect=prep)
            )
            stack.enter_context(
                patch.object(transcribe, "_transcribe_chunk", side_effect=timed)
            )
            if read_page is not None:
                stack.enter_context(
                    patch.object(transcribe, "_read_page", side_effect=indexed)
                )
            if grade_input is not None:
                result["grading_prompt"] = str(adapter.pl.EVAL_PROMPT_VERSION)
                out = adapter.run_evaluation(
                    grade_input,
                    None,
                    sub_type=doc.get("sub_type", "PROBLEM_SOLVING"),
                    client=client,
                    meta={"jobId": uid("grade")},
                )
                result["grades"] = [
                    (
                        r["evaluation"].get("evaluation", {}).get("grade")
                        if r["status"] == "COMPLETED"
                        else None
                    )
                    for r in out["results"]
                ]
                result["ok"] = bool(result["grades"]) and None not in result["grades"]
                if not result["ok"]:
                    result["error"] = "GRADE_UNAVAILABLE"
            else:
                data = Path(doc["path"]).read_bytes()
                if digest(data) != doc["sha256"]:
                    raise Blocked("INPUT_CHANGED")
                file_id = uid("file")
                answer = adapter.run_transcription(
                    [dict(fileId=file_id, content=data, mimeType=doc["mime"])],
                    meta,
                    client,
                )
                result["ok"] = answer["ok"]
                if answer["ok"]:
                    result["transcription"] = answer["transcription"]
                    manifest = result["transcription"]["pages"]
                    expected = list(range(1, doc["pages"] + 1))
                    actual = [p["pageInFile"] for p in manifest]
                    visible = {
                        b["page"]
                        for it in result["transcription"]["items"]
                        for b in it["studentBlocks"] + it["printedBlocks"]
                    }
                    result["pages_without_blocks"] = sorted(set(expected) - visible)
                    result["missing_source_pages"] = len(set(expected) - set(actual))
                    result["source_order_error"] = (
                        actual != expected
                        or [p["page"] for p in manifest] != expected
                        or any(p["fileId"] != file_id for p in manifest)
                    )
                    if result["source_order_error"]:
                        result.update(ok=False, error="SOURCE_PAGE_MISMATCH")
                    result["page_metrics"] = answer.get("metrics", {}).get("pages", [])
                else:
                    result["error"] = answer["failure"]["error"]["errorCode"]
    except Blocked as ex:
        result.update(ok=False, error=str(ex))
    except Exception as ex:
        # Private provider/input text and auth headers must not enter even a failure report.
        result.update(ok=False, error="ADAPTER_" + type(ex).__name__)
    total, idle, available = metrics()
    result.update(
        seconds=time.monotonic() - t,
        cpu_s=time.process_time() - cpu,
        process_peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        host_cpu_busy_fraction=1 - (idle - machine[1]) / max(1, total - machine[0]),
        host_available_kib=available,
        page_request_s=dict(page_times),
    )
    with db(cfg["ledger"]) as c:
        c.execute(
            "INSERT OR REPLACE INTO results VALUES (?,?)", (job, json.dumps(result))
        )
    return result
