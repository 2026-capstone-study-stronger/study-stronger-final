import csv
import io
import json
import multiprocessing as mp
import os
import tempfile
import threading
import time
import unittest
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
import bench
import dataset
import meter
import report
import worker


class PrivateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ledger = self.root / "ledger.sqlite"
        meter.init(self.ledger)
        self.cfg = dict(
            mode="live",
            ledger=str(self.ledger),
            model="model",
            rates=dict(zip(meter.TOKENS, [2, 4, 3, 1])),
            context_tokens=100,
            retries=2,
            timeout=30,
            cap=5000,
        )
        self.body = dict(model="model", max_tokens=10)

    def counts(self):
        with meter.db(self.ledger) as c:
            return [dict(r) for r in c.execute("select * from calls order by rowid")]

    def test_retry_after_uncertain_reservation_and_four_token_classes(self):
        reply = {"usage": dict(zip(meter.TOKENS, [5, 3, 4, 6]))}
        responses = [
            (429, "2", b""),
            (503, None, b""),
            (200, None, json.dumps(reply).encode()),
        ]
        m = meter.Meter(self.cfg, "job", threading.Semaphore(1), None)
        with patch.object(meter, "transport", side_effect=responses), patch.object(
            meter.time, "sleep"
        ) as sleep:
            self.assertEqual(m.post(self.body), reply)
        self.assertEqual(sleep.call_args_list[0].args, (2,))
        rows = self.counts()
        self.assertEqual([r["state"] for r in rows], ["refused", "unknown", "ok"])
        self.assertIsNone(rows[1]["cost"])
        self.assertEqual(rows[1]["reserve"], 340)
        self.assertEqual(rows[-1]["cost"], 40)
        with self.assertRaisesRegex(meter.Blocked, "BUDGET_LIMIT"):
            meter.reserve(self.ledger, "next", None, 340, 719, 0)

    def test_inflight_allocation_is_atomic(self):
        def claim(i):
            try:
                meter.reserve(self.ledger, str(i), 1, 30, 100, 0)
                return True
            except meter.Blocked:
                return False

        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(sum(pool.map(claim, range(16))), 3)

    def test_no_paid_network_in_mock_and_global_slots(self):
        peak = active = 0
        lock = threading.Lock()
        semaphore = threading.Semaphore(2)

        def reply():
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.02)
            with lock:
                active -= 1
            return {}

        def call(i):
            return meter.Meter(
                {**self.cfg, "mode": "mock"}, str(i), semaphore, reply
            ).post(self.body)

        with patch.object(
            meter, "transport", side_effect=AssertionError
        ), ThreadPoolExecutor(8) as pool:
            list(pool.map(call, range(10)))
        self.assertEqual(peak, 2)
        self.assertTrue(all(r["cost"] == 0 for r in self.counts()))

    def test_invalid_usage_and_timeout_fail_closed(self):
        m = meter.Meter(self.cfg, "x", threading.Semaphore(1), None)
        with patch.object(
            meter, "transport", return_value=(200, None, b'{"usage":{}}')
        ):
            with self.assertRaisesRegex(meter.Blocked, "INVALID_USAGE"):
                m.post(self.body)
        with patch.object(meter, "transport", return_value=(429, "7200", b"")):
            with self.assertRaisesRegex(meter.Blocked, "RETRY_AFTER_DEADLINE"):
                m.post(self.body)
        self.assertEqual([r["state"] for r in self.counts()], ["unknown", "refused"])

    def test_zip_input_roles_and_duplicate_detection(self):
        def archive(target, duplicate=False):
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(
                "sample_id problem_key chapter label handwriting problem answer".split()
            )
            with ZipFile(target, "w") as z:
                for name in ("prob/p.png", "ans/a.png"):
                    z.writestr(name, b"reference only")
                for i in range(2):
                    stream = io.BytesIO()
                    Image.new(
                        "RGB", (32, 32), ("red" if duplicate or not i else "blue")
                    ).save(stream, "JPEG")
                    z.writestr(f"hand/{i}.jpg", stream.getvalue())
                    w.writerow([f"id{i}", "p", "H", "X", f"{i}.jpg", "p.png", "a.png"])
                z.writestr("manifest.csv", buf.getvalue())

        archive(self.root / "in.zip")
        docs = dataset.import_zip(self.root / "in.zip", self.root / "in")
        self.assertEqual(
            {p.suffix for p in (self.root / "in").iterdir()}, {".jpg", ".json"}
        )
        inv = dataset.inventory(docs)
        self.assertEqual(
            (
                inv["approved"],
                inv["human_truth"],
                inv["category_deficit"]["multipage_pdf"],
            ),
            (0, 0, 40),
        )
        archive(self.root / "duplicate.zip", True)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            dataset.import_zip(self.root / "duplicate.zip", self.root / "dup")

    def test_quality_never_corrects_student_or_assumes_meaning(self):
        item = {
            "studentBlocks": [
                {"page": 1, "blockId": "p1-b1", "content": r"$\frac{1}{2}=3$"}
            ]
        }
        r = {"transcription": {"items": [item]}}
        self.assertEqual(report.quality(r, None), {"truth_status": "unverified"})
        truth = {"pages": [r"$\tfrac{1}{2}=3$"]}
        q = report.quality(r, truth)
        self.assertEqual(q["formula_accuracy"], 1)
        self.assertIsNone(q["semantic_match"])
        item["studentBlocks"][0]["content"] = r"$\frac{1}{2}=0.5$"
        self.assertEqual(report.quality(r, truth)["formula_accuracy"], 0)

    def test_resume_profile_and_phase_gates(self):
        a = SimpleNamespace(
            before=None,
            after=None,
            live=False,
            budget="100",
            output=self.root,
            stage="performance",
            page_workers=2,
            api_slots=3,
            retries=2,
            timeout=30,
            doc_workers=1,
            full_workers=3,
            approve="",
        )
        docs = [
            dict(id=str(i), sha256=str(i), pages=1, mime="image/jpeg")
            for i in range(300)
        ]
        with patch.object(bench, "check_repo"):
            with self.assertRaisesRegex(meter.Blocked, "pilot pairs"):
                bench.execute(a, docs)
            a.api_slots = 1
            with self.assertRaisesRegex(meter.Blocked, "fingerprint"):
                bench.execute(a, docs)
            a.api_slots = 3
            meter.reserve(self.ledger, "unsettled", 1, 10, 100, 0)
            with self.assertRaisesRegex(meter.Blocked, "unreconciled"):
                bench.execute(a, docs)
        stages = [bench.choose(s, docs) for s in ("pilot", "performance", "full")]
        self.assertEqual([len(s) for s in stages], [10, 30, 260])
        self.assertEqual(sum(stages, []), docs)

    def test_live_default_deny(self):
        with patch.object(bench, "ATTEST", self.root / "not-provisioned"):
            with self.assertRaisesRegex(meter.Blocked, "provisioning"):
                bench.live_config(self.root)

    def test_projection_requires_twenty_metered_results_and_no_unsettled_calls(self):
        docs = [dict(id=str(i), sha256=str(i)) for i in range(10)]
        usage = dict(zip(meter.TOKENS, [1, 2, 1, 0]))
        for d in docs:
            for arm in bench.REVS:
                job = ":".join((d["id"], arm))
                rid = meter.reserve(self.ledger, job, 1, 300, 100_000, 0)
                meter.finish(self.ledger, rid, "ok", 100, usage, time.monotonic())
                result = dict(
                    **d,
                    stage="pilot",
                    arm=arm,
                    job=job,
                    mode="live",
                    doc_workers=1,
                    ok=True,
                    seconds=1,
                    pages=1,
                )
                with meter.db(self.ledger) as c:
                    c.execute(
                        "INSERT INTO results VALUES (?,?)", (job, json.dumps(result))
                    )
        measured = report.report(self.root, docs)
        self.assertAlmostEqual(measured["forecast"]["projected_campaign_usd"], 0.072)
        self.assertEqual(measured["recommended_doc_workers"], None)
        meter.reserve(self.ledger, "interrupted", 1, 300, 100_000, 0)
        self.assertIsNone(report.report(self.root, docs)["forecast"])

    def test_stage_approval_does_not_grant_external_data_permission(self):
        docs = [
            dict(id=str(i), sha256=str(i), pages=1, mime="image/jpeg")
            for i in range(10)
        ]
        profile = {**self.cfg, "profile": "fixture", "stage": "pilot"}
        a = SimpleNamespace(
            output=self.root,
            live=True,
            stage="pilot",
            retry_failed=False,
            approve="",
            full_workers=1,
        )
        with patch.object(bench, "configure", return_value=profile):
            with self.assertRaisesRegex(meter.Blocked, "not cleared"):
                bench.execute(a, docs)
            for d in docs:
                d["approved_for_claude"] = True
            with self.assertRaisesRegex(meter.Blocked, "--approve pilot:"):
                bench.execute(a, docs)

    @unittest.skipUnless(
        os.getenv("BENCH_TEST_BEFORE") and os.getenv("BENCH_TEST_AFTER"),
        "set both test checkout paths",
    )
    def test_pinned_adapters_multipage_offline(self):
        import pymupdf

        with pymupdf.open() as pdf:
            for i in range(3):
                pdf.new_page().insert_text((50, 50), f"{i+1}. x = -3")
            pdf.save(self.root / "synthetic.pdf")
        data = (self.root / "synthetic.pdf").read_bytes()
        manifest = self.root / "documents.json"
        dataset.write_json(
            manifest,
            [dict(id="synthetic", sha256=dataset.digest(data), file="synthetic.pdf")],
        )
        doc = dataset.load(manifest)[0]
        ctx = mp.get_context("spawn")
        slots = ctx.BoundedSemaphore(1)
        for arm, name in (
            ("before", "BENCH_TEST_BEFORE"),
            ("after", "BENCH_TEST_AFTER"),
        ):
            repo = Path(os.environ[name]).resolve()
            bench.check_repo(repo, bench.REVS[arm])
            cfg = {
                **self.cfg,
                "mode": "mock",
                "user": "bench-fixture",
                "model": "mock",
                "workers": 1,
                "slots": 1,
                "pages": 2,
                "stage": "pilot",
                "revisions": bench.REVS,
            }
            with ProcessPoolExecutor(
                1,
                mp_context=ctx,
                initializer=worker.setup,
                initargs=(str(repo), arm, slots),
            ) as pool:
                r = pool.submit(
                    worker.run, doc, cfg, arm, arm, time.monotonic()
                ).result()
            self.assertTrue(r["ok"], r.get("error"))
            self.assertFalse(r["source_order_error"])
            self.assertEqual(set(r["page_request_s"]), {1, 2, 3})
            self.assertEqual(
                {row["page"] for row in self.counts() if row["job"] == arm}, {1, 2, 3}
            )


if __name__ == "__main__":
    unittest.main()
