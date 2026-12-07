import copy
import hashlib
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from curriculum_mapper import Mapper, MappingError
from curriculum_mapper.core import POLICY
from curriculum_mapper.worker_adapter import run_model_job, load_images

ROOT = Path(__file__).resolve().parent.parent
def load(p):
    if p == "data/curriculum.json":
        path = ROOT / "data/curriculum_2022/curriculum.json"
    elif p.startswith("data/"):
        path = ROOT / "data/curriculum_mapping" / p.removeprefix("data/")
    else:
        path = ROOT / p
    return json.loads(path.read_text("utf-8"))
CURRICULUM = load("data/curriculum.json")
LEGACY = load("data/legacy_concepts.json")
BRIDGES = load("data/reference_bridge_proposals.json")
CODE = "MATH-2022-ALG-SEQ-001"
KNOWLEDGE = "KN-12대수03-02"


class MappingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.mapper = Mapper(Path(self.temp.name) / "test.sqlite")
        self.mapper.initialize(CURRICULUM, LEGACY, BRIDGES)
        self.question = dict(load("tests/fixtures/mapping_question.json"), conceptCodes=[CODE], status="ACTIVE")

    def tearDown(self):
        self.temp.cleanup()

    def approve(self, job_id):
        self.mapper.review_question(job_id, CODE, "approve", "test-reviewer", "테스트용 문항 연결 확인")
        self.mapper.review_reference(CODE, KNOWLEDGE, "approve", "test-reviewer", "테스트용 개념-기준 연결 확인")

    def test_reimport_is_idempotent(self):
        first = self.mapper.ingest(self.question)
        second = self.mapper.ingest(self.question)
        self.assertEqual(first["jobId"], second["jobId"])
        self.assertTrue(second["reused"])
        self.assertEqual(self.mapper.summary()["questions"], 1)

    def test_concurrent_duplicate_import(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.mapper.ingest(self.question), range(8)))
        self.assertEqual(len({r["jobId"] for r in results}), 1)
        self.assertEqual(sum(not r["reused"] for r in results), 1)

    def test_changed_same_version_is_rejected(self):
        self.mapper.ingest(self.question)
        changed = dict(self.question, prompt="다른 문제")
        with self.assertRaises(MappingError):
            self.mapper.ingest(changed)
        self.assertEqual(self.mapper.summary()["questions"], 1)

    def test_unknown_concept_rolls_back(self):
        with self.assertRaises(MappingError):
            self.mapper.ingest(dict(self.question, conceptCodes=["INVENTED-CODE"]))
        self.assertEqual(self.mapper.summary()["questions"], 0)

    def test_blank_code_text_question_gets_candidate(self):
        result = self.mapper.ingest(load("tests/fixtures/mapping_question.json"))
        codes = {x["concept_code"] for x in self.mapper.job(result["jobId"])["candidates"]}
        self.assertIn(CODE, codes)
        self.assertEqual(result["state"], "NEEDS_REVIEW")

    def test_image_without_text_or_tags_waits(self):
        q = dict(self.question, prompt="", explanation=None, conceptCodes=[], assets=[{"role": "PROMPT", "file": "images/x.png", "sha256": "a" * 64}])
        result = self.mapper.ingest(q, {"textTranscriptionPending": True})
        self.assertEqual(result["state"], "NEEDS_INPUT")
        self.assertFalse(self.mapper.job(result["jobId"])["candidates"])

    def test_placeholder_is_not_text_evidence(self):
        q = dict(self.question, prompt="등차수열: 본문·보기는 원본 이미지. 텍스트 전사는 대기 중입니다.", explanation=None, conceptCodes=[])
        result = self.mapper.ingest(q)
        self.assertEqual(result["state"], "NEEDS_INPUT")

    def test_source_active_does_not_approve_mapping(self):
        result = self.mapper.ingest(self.question)
        self.assertEqual(self.mapper.job(result["jobId"])["candidates"][0]["status"], "CANDIDATE")
        self.assertFalse(self.mapper.references(self.question["sourceKey"])["items"])
        self.assertFalse(self.mapper.find_questions(concept=CODE))

    def test_both_approval_layers_required(self):
        result = self.mapper.ingest(self.question)
        self.mapper.review_question(result["jobId"], CODE, "approve", "reviewer", "문항 이미지와 분류 확인")
        self.assertFalse(self.mapper.references(self.question["sourceKey"])["items"])
        self.mapper.review_reference(CODE, KNOWLEDGE, "approve", "reviewer", "내용 범위 일치 확인")
        refs = self.mapper.references(self.question["sourceKey"])
        self.assertEqual(refs["items"][0]["reference"]["standard"]["standard_code"], "12대수03-02")
        self.assertIn("unitGuide", refs["items"][0]["reference"])
        self.assertEqual(len(self.mapper.find_questions(standard="12대수03-02")), 1)

    def test_draft_never_enters_default_recommendations(self):
        q = dict(self.question, status="DRAFT")
        result = self.mapper.ingest(q)
        self.approve(result["jobId"])
        self.assertFalse(self.mapper.find_questions(concept=CODE))
        self.assertEqual(len(self.mapper.find_questions(concept=CODE, include_candidates=True)), 1)

    def test_new_version_never_inherits_approval(self):
        result = self.mapper.ingest(self.question)
        self.approve(result["jobId"])
        self.mapper.ingest(dict(self.question, version=2, status="DRAFT"))
        self.assertEqual(self.mapper.references(self.question["sourceKey"])["version"], 2)
        self.assertFalse(self.mapper.references(self.question["sourceKey"])["items"])
        self.assertFalse(self.mapper.find_questions(concept=CODE))
        self.assertTrue(self.mapper.references(self.question["sourceKey"], version=1)["items"])

    def proposal(self, job_id, **kwargs):
        return {"datasetVersion": CURRICULUM["metadata"]["dataset_version"], "policyVersion": POLICY,
                "concepts": [dict({"conceptCode": CODE, "role": "PRIMARY", "rankingScore": 0.9,
                                    "evidence": {"field": "prompt", "quote": "등차수열"}}, **kwargs)]}

    def test_model_quote_and_catalog_allowlist(self):
        job = self.mapper.ingest(self.question)["jobId"]
        with self.assertRaises(MappingError):
            self.mapper.submit_model_proposal(job, self.proposal(job, conceptCode="INVENTED"))
        with self.assertRaises(MappingError):
            self.mapper.submit_model_proposal(job, self.proposal(job, evidence={"field": "prompt", "quote": "없는 인용"}))
        self.mapper.submit_model_proposal(job, self.proposal(job))
        self.assertEqual(self.mapper.job(job)["candidates"][0]["method"], "MODEL_PROPOSAL")

    def test_model_version_guard(self):
        job = self.mapper.ingest(self.question)["jobId"]
        proposal = self.proposal(job); proposal["datasetVersion"] = "old-version"
        with self.assertRaises(MappingError):
            self.mapper.submit_model_proposal(job, proposal)

    def test_model_image_must_belong_to_question(self):
        q = dict(self.question, assets=[{"file": "images/x.png", "sha256": "a" * 64}])
        job = self.mapper.ingest(q)["jobId"]
        with self.assertRaises(MappingError):
            self.mapper.submit_model_proposal(job, self.proposal(job, evidence={"assetFile": "images/other.png", "assetSha256": "a" * 64, "description": "정의 사용"}))
        self.mapper.submit_model_proposal(job, self.proposal(job, evidence={"assetFile": "images/x.png", "assetSha256": "a" * 64, "description": "등차수열의 일반항 사용"}))

    def test_model_never_rewrites_human_rejection(self):
        job = self.mapper.ingest(self.question)["jobId"]
        self.mapper.review_question(job, CODE, "reject", "reviewer", "문항의 주개념이 아님")
        self.mapper.submit_model_proposal(job, self.proposal(job))
        self.assertEqual(self.mapper.job(job)["candidates"][0]["status"], "REJECTED")

    def test_catalog_cannot_be_silently_replaced(self):
        changed = copy.deepcopy(CURRICULUM); changed["metadata"]["dataset_version"] = "new"
        with self.assertRaises(MappingError):
            self.mapper.initialize(changed, LEGACY, BRIDGES)

    def test_reference_cannot_cross_unrelated_units(self):
        with self.assertRaises(MappingError):
            self.mapper.propose_reference(CODE, "KN-12미적Ⅰ-02-01", "잘못된 단원")

    def test_review_needs_named_reviewer_and_note(self):
        job = self.mapper.ingest(self.question)["jobId"]
        with self.assertRaises(MappingError):
            self.mapper.review_question(job, CODE, "approve", "", "")

    def test_fixed_semantic_bridges(self):
        expected = {"MATH-2022-ALG-SEQ-004": "12대수03-06", "MATH-2022-CAL1-DIFF-006": "12미적Ⅰ-02-07", "MATH-2022-CAL1-INT-002": "12미적Ⅰ-03-04"}
        for concept, standard in expected.items():
            links = [r for r in BRIDGES if r["conceptCode"] == concept]
            self.assertIn(standard, {r["standardCode"] for r in links})

    def test_image_unknown_unit_runs_two_provider_stages(self):
        asset_root = Path(self.temp.name) / "assets"; asset_root.mkdir()
        content = b"image-bytes-for-provider-interface-test"
        (asset_root / "x.png").write_bytes(content)
        sha = hashlib.sha256(content).hexdigest()
        q = dict(self.question, prompt="", explanation=None, conceptCodes=[], assets=[{"role": "PROMPT", "file": "x.png", "sha256": sha}])
        q.pop("unitCode")
        job = self.mapper.ingest(q)["jobId"]
        stages = []

        def predictor(stage, request, images):
            stages.append(stage)
            self.assertEqual(images[0]["bytes"], content)
            evidence = {"assetFile": "x.png", "assetSha256": sha, "description": "테스트용 수열 개념 근거"}
            if stage == "UNIT":
                self.assertEqual(len(request["unitCandidates"]), 70)
                return {"unitCode": "MATH-2022-ALG-SEQ", "evidence": evidence}
            self.assertIn(CODE, request["allowedConceptCodes"])
            return {"datasetVersion": request["datasetVersion"], "policyVersion": POLICY,
                    "concepts": [{"conceptCode": CODE, "evidence": evidence, "rankingScore": 0.8}]}

        result = run_model_job(self.mapper, job, predictor, asset_root)
        self.assertEqual(stages, ["UNIT", "CONCEPT"])
        self.assertEqual(result["state"], "NEEDS_REVIEW")

    def test_image_worker_requires_real_assets(self):
        q = dict(self.question, prompt="", assets=[{"role": "PROMPT", "file": "x.png", "sha256": "a" * 64}])
        job = self.mapper.ingest(q)["jobId"]
        with self.assertRaises(MappingError):
            run_model_job(self.mapper, job, lambda *args: {})

    def test_image_path_and_hash_are_checked(self):
        q = {"assets": [{"role": "PROMPT", "file": "../outside.png", "sha256": "a" * 64}]}
        with self.assertRaises(MappingError):
            load_images(q, self.temp.name)
        (Path(self.temp.name) / "wrong.png").write_bytes(b"changed")
        q["assets"][0]["file"] = "wrong.png"
        with self.assertRaises(MappingError):
            load_images(q, self.temp.name)


if __name__ == "__main__":
    unittest.main()
