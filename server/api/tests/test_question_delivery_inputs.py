"""Validate handoff loading and reject tampering before database access."""
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
import shutil
import tempfile
import unittest

from tools.approve_classified_questions import SOURCE_SHA, read_handoff


class PublishedClassificationTests(unittest.TestCase):
    def test_published_handoff_is_complete_and_excludes_stale_correct_rates(self):
        directory = Path(__file__).resolve().parents[1] / 'data' / 'ai_classifications_20261114'
        rows, proposals, _ = read_handoff(directory)
        self.assertEqual(Counter(r['finalStatus'] for r in rows),
                         {'READY_FOR_REVIEW': 2144, 'NEEDS_INPUT': 5, 'OUT_OF_SCOPE': 18})
        self.assertEqual(set(proposals), {r['sourceKey'] for r in rows
                                         if r['finalStatus'] == 'READY_FOR_REVIEW'})
        self.assertTrue(all('correctRate' not in r and 'usage' not in r for r in rows))
        for row in rows:
            if row['sourceKey'] not in proposals:
                continue
            concepts = proposals[row['sourceKey']]['proposal']['concepts']
            self.assertEqual([c['conceptCode'] for c in concepts],
                             [row['primaryConcept'], *row['supportingConcepts']])
            self.assertTrue(all(len(c['evidence']['assetSha256']) == 64 for c in concepts))


class ClassificationInputTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data = Path(self.temp.name) / "source"
        self.data.mkdir()
        self.rows = [{"sourceKey": f"SYNTHETIC-{i}", "version": 1,
                      "finalStatus": "READY_FOR_REVIEW" if i < 2144 else "NEEDS_INPUT"}
                     for i in range(2167)]
        self.proposals = [{"sourceKey": row["sourceKey"], "proposal": {}}
                          for row in self.rows[:2144]]
        manifest = {"schemaVersion": 1, "sourceArchiveSha256": SOURCE_SHA, "files": {}}
        for name, rows in (("classification_results.jsonl", self.rows),
                           ("mapping_proposals.jsonl", self.proposals)):
            raw = "".join(json.dumps(row) + "\n" for row in rows).encode()
            (self.data / (name + ".gz")).write_bytes(gzip.compress(raw, mtime=0))
            manifest["files"][name] = {"count": len(rows), "sha256": hashlib.sha256(raw).hexdigest()}
        (self.data / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def test_directory_preserves_records_and_ignores_unrelated_files(self):
        (self.data / "unrelated.txt").write_text("must not be imported", encoding="utf-8")
        rows, proposals, members = read_handoff(self.data)
        self.assertEqual(rows, self.rows)
        self.assertEqual(proposals, {r["sourceKey"]: r for r in self.proposals})
        self.assertEqual(set(members), {"classification_results.jsonl", "mapping_proposals.jsonl"})

    def test_modified_data_is_rejected_before_database_access(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "input"
            shutil.copytree(self.data, target)
            manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
            manifest["files"]["classification_results.jsonl"]["sha256"] = "0" * 64
            (target / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "input hash mismatch"):
                read_handoff(target)

    def test_unrelated_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp)
            (target / "manifest.json").write_text(json.dumps({"schemaVersion": 1,
                "sourceArchiveSha256": "0" * 64}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "source hash"):
                read_handoff(target)


if __name__ == "__main__":
    unittest.main()
