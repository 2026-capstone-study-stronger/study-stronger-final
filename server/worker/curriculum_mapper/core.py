from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import uuid
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

POLICY = "question-concept-mapping-1.0"
DDL = """
CREATE TABLE IF NOT EXISTS qm_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qm_units (code TEXT PRIMARY KEY, name TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qm_knowledge (
 id TEXT PRIMARY KEY, unit_code TEXT NOT NULL REFERENCES qm_units(code),
 standard_code TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qm_concepts (
 code TEXT PRIMARY KEY, unit_code TEXT NOT NULL REFERENCES qm_units(code),
 name TEXT NOT NULL, namespace TEXT NOT NULL CHECK(namespace IN ('SERVICE','REFERENCE_STAGING')),
 payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qm_reference_links (
 concept_code TEXT NOT NULL REFERENCES qm_concepts(code),
 knowledge_id TEXT NOT NULL REFERENCES qm_knowledge(id),
 status TEXT NOT NULL CHECK(status IN ('CANDIDATE','CONFIRMED','REJECTED','CATALOG_EDGE')),
 method TEXT NOT NULL, reason TEXT NOT NULL, reviewed_by TEXT,
 PRIMARY KEY(concept_code,knowledge_id));
CREATE TABLE IF NOT EXISTS qm_questions (
 source_key TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>0),
 content_hash TEXT NOT NULL, source_status TEXT NOT NULL, payload TEXT NOT NULL,
 context_payload TEXT NOT NULL, created_at TEXT NOT NULL,
 PRIMARY KEY(source_key,version));
CREATE TABLE IF NOT EXISTS qm_jobs (
 id TEXT PRIMARY KEY, source_key TEXT NOT NULL, version INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('NEEDS_INPUT','NEEDS_REVIEW','REVIEWED')),
 policy_version TEXT NOT NULL, dataset_version TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(source_key,version), FOREIGN KEY(source_key,version) REFERENCES qm_questions(source_key,version));
CREATE TABLE IF NOT EXISTS qm_question_concepts (
 job_id TEXT NOT NULL REFERENCES qm_jobs(id), concept_code TEXT NOT NULL REFERENCES qm_concepts(code),
 role TEXT NOT NULL CHECK(role IN ('PRIMARY','SUPPORTING')),
 status TEXT NOT NULL CHECK(status IN ('CANDIDATE','CONFIRMED','REJECTED')),
 method TEXT NOT NULL, ranking_score REAL NOT NULL CHECK(ranking_score>=0 AND ranking_score<=1),
 evidence TEXT NOT NULL, reviewed_by TEXT, reviewed_at TEXT,
 PRIMARY KEY(job_id,concept_code));
CREATE TABLE IF NOT EXISTS qm_events (
 id TEXT PRIMARY KEY, entity TEXT NOT NULL, event TEXT NOT NULL,
 reviewer TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qm_unit_hints (
 job_id TEXT PRIMARY KEY REFERENCES qm_jobs(id), unit_code TEXT NOT NULL REFERENCES qm_units(code),
 evidence TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS qm_question_concepts_lookup ON qm_question_concepts(concept_code,status);
CREATE INDEX IF NOT EXISTS qm_reference_lookup ON qm_reference_links(knowledge_id,status);
"""


class MappingError(ValueError):
    pass


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def decode(value):
    return json.loads(value)


def now():
    return datetime.now(timezone.utc).isoformat()


class _PG:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, parameters=()):
        tables = {'qm_metadata','qm_units','qm_knowledge','qm_concepts','qm_reference_links',
                  'qm_questions','qm_jobs','qm_question_concepts','qm_events','qm_unit_hints','qm_server_outbox'}
        sql = re.sub(r"(?<![.\w])qm_[a-z_]+\b",
                     lambda m: "question_mapping." + m[0] if m[0] in tables else m[0], sql)
        return self.connection.execute(sql.replace("?", "%s"), parameters)


class Mapper:
    def __init__(self, database=None, *, connection=None):
        self.database = str(database)
        self.connection = connection
        self.postgres = connection is not None or self.database.startswith(("postgres://", "postgresql://"))

    @contextmanager
    def connect(self, initialize=False):
        if self.connection is not None:
            # Caller owns the transaction. Import + mapping either both commit or both roll back.
            if initialize:
                self.connection.execute("CREATE SCHEMA IF NOT EXISTS question_mapping")
            yield _PG(self.connection)
            return
        if self.postgres:
            try:
                import psycopg
                from psycopg.rows import dict_row
            except ImportError as exc:
                raise MappingError("PostgreSQL 연결에는 psycopg가 필요합니다.") from exc
            connection = psycopg.connect(self.database, row_factory=dict_row)
            if initialize:
                connection.execute("CREATE SCHEMA IF NOT EXISTS question_mapping")
            connection.execute("SET search_path TO question_mapping, public")
            wrapped = _PG(connection)
        else:
            connection = sqlite3.connect(self.database, timeout=30)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE")
            wrapped = connection
        try:
            yield wrapped
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self, curriculum, legacy, overrides):
        """One immutable reference snapshot per database/schema; reruns are safe."""
        version = curriculum["metadata"]["dataset_version"]
        catalog_digest = hashlib.sha256(encode([curriculum, legacy, overrides]).encode()).hexdigest()
        standards = {x["standard_code"]: x for x in curriculum["standards"]}
        subunits = {x["subunit_id"]: x for x in curriculum["subunits"]}
        guides = {x["unit_code"]: x for x in curriculum["unit_guides"]}
        know = {x["knowledge_id"]: x for x in curriculum["knowledge_groups"]}
        with self.connect(initialize=True) as c:
            for sql in DDL.split(";"):
                if sql.strip():
                    c.execute(sql)
            old = c.execute("SELECT value FROM qm_metadata WHERE key='catalog_hash'").fetchone()
            if old and old["value"] != catalog_digest:
                raise MappingError("참고자료가 변경되었습니다. 새 DB/스키마로 이관해 기존 승인 이력을 보존하세요.")
            if old:
                return {"datasetVersion": version, "reused": True}
            for key, value in [("dataset_version", version), ("catalog_hash", catalog_digest), ("metadata", encode(curriculum["metadata"]))]:
                c.execute("INSERT INTO qm_metadata(key,value) VALUES(?,?)", (key, value))
            for u in curriculum["units"]:
                c.execute("INSERT INTO qm_units VALUES(?,?,?)", (u["unit_code"], u["name"], encode(u)))
            for k in know.values():
                payload = {"knowledge": k, "standard": standards[k["standard_code"]],
                           "subunits": [subunits[s] for s in k["subunit_ids"]],
                           "unitGuide": guides[k["unit_code"]]}
                c.execute("INSERT INTO qm_knowledge VALUES(?,?,?,?)",
                          (k["knowledge_id"], k["unit_code"], k["standard_code"], encode(payload)))
            for concept in legacy:
                c.execute("INSERT INTO qm_concepts VALUES(?,?,?,?,?)", (concept["code"], concept["unit_code"],
                          concept["name"], "SERVICE", encode(concept)))
            for concept in curriculum["concepts"]:
                c.execute("INSERT INTO qm_concepts VALUES(?,?,?,?,?)", (concept["concept_code"], concept["unit_code"],
                          concept["name"], "REFERENCE_STAGING", encode(concept)))
            for edge in curriculum["concept_knowledge"]:
                c.execute("INSERT INTO qm_reference_links VALUES(?,?,?,?,?,?)", (edge["concept_code"],
                          edge["knowledge_id"], "CATALOG_EDGE", "REFERENCE_DATASET", "참고자료 내부 관계. 서비스 개념 승격 아님.", None))
            for edge in overrides:
                self._put_reference(c, edge["conceptCode"], edge["knowledgeId"], "ASSISTANT_SEMANTIC_PROPOSAL", edge["reason"])
        return {"datasetVersion": version, "reused": False}

    @staticmethod
    def _event(c, entity, event, reviewer, detail):
        c.execute("INSERT INTO qm_events VALUES(?,?,?,?,?,?)",
                  (str(uuid.uuid4()), entity, event, reviewer, encode(detail), now()))

    @staticmethod
    def _put_reference(c, concept, knowledge, method, reason):
        cc = c.execute("SELECT unit_code FROM qm_concepts WHERE code=?", (concept,)).fetchone()
        kk = c.execute("SELECT unit_code FROM qm_knowledge WHERE id=?", (knowledge,)).fetchone()
        if not cc or not kk or cc["unit_code"] != kk["unit_code"]:
            raise MappingError("개념과 참고자료가 없거나 단원이 다릅니다.")
        c.execute("INSERT INTO qm_reference_links VALUES(?,?,?,?,?,?) ON CONFLICT(concept_code,knowledge_id) DO NOTHING",
                  (concept, knowledge, "CANDIDATE", method, reason, None))

    def propose_reference(self, concept, knowledge, reason):
        if not reason.strip():
            raise MappingError("연결 근거가 필요합니다.")
        with self.connect() as c:
            self._put_reference(c, concept, knowledge, "REVIEWER_PROPOSAL", reason)

    def review_reference(self, concept, knowledge, decision, reviewer, note):
        self._review_inputs(decision, reviewer, note)
        with self.connect() as c:
            row = c.execute("SELECT * FROM qm_reference_links WHERE concept_code=? AND knowledge_id=?", (concept, knowledge)).fetchone()
            if not row or row["status"] == "CATALOG_EDGE":
                raise MappingError("검수할 서비스 개념 연결 후보가 없습니다.")
            status = "CONFIRMED" if decision == "approve" else "REJECTED"
            c.execute("UPDATE qm_reference_links SET status=?,reviewed_by=? WHERE concept_code=? AND knowledge_id=?",
                      (status, reviewer, concept, knowledge))
            self._event(c, concept + ":" + knowledge, "REFERENCE_" + status, reviewer, {"note": note, "previous": dict(row)})

    @staticmethod
    def _review_inputs(decision, reviewer, note):
        if decision not in {"approve", "reject"} or not reviewer.strip() or not note.strip():
            raise MappingError("approve/reject, 검수자, 검수 근거가 필요합니다.")

    @staticmethod
    def _texts(question, context):
        out = {}
        if not context.get("textTranscriptionPending", False):
            if question.get("prompt"):
                out["prompt"] = question["prompt"]
            if question.get("explanation"):
                out["explanation"] = question["explanation"]
            for index, ch in enumerate(question.get("choices", [])):
                out["choice:" + str(index)] = ch["text"]
        for key in ("sourceIntent", "aiTypeCandidate"):
            if context.get(key):
                out[key] = context[key]
        return out

    @staticmethod
    def _ngrams(text):
        clean = re.sub(r"[^가-힣a-zA-Z0-9]", "", text.lower())
        return {clean[i:i + 2] for i in range(max(0, len(clean) - 1))}

    def _rank(self, c, question, context, limit=8):
        texts = self._texts(question, context)
        if not texts:
            return []
        text = " ".join(texts.values())
        grams = self._ngrams(text)
        unit = question.get("unitCode")
        rows = c.execute("SELECT * FROM qm_concepts" + (" WHERE unit_code=?" if unit else ""), (unit,) if unit else ()).fetchall()
        ranked = []
        for row in rows:
            name = row["name"]
            names = [name] + decode(row["payload"]).get("aliases", [])
            exact = next(((field, name2) for name2 in names for field, value in texts.items() if name2 in value), None)
            tokens = self._ngrams(name)
            overlap = tokens & grams
            score = len(overlap) / len(tokens) if tokens else 0
            if not exact and (len(overlap) < 2 or score < 0.7):
                continue
            score = min(0.95, 0.85 if exact else 0.6 * score)
            if exact:
                evidence = {"field": exact[0], "quote": exact[1]}
            else:
                field = max(texts, key=lambda f: len(self._ngrams(texts[f]) & tokens))
                evidence = {"field": field, "quote": texts[field][:160], "matchedBigrams": sorted(overlap)}
            method = "TEXT_RETRIEVAL" if evidence["field"] in {"prompt", "explanation"} or evidence["field"].startswith("choice:") else "METADATA_HINT"
            ranked.append({"conceptCode": row["code"], "conceptName": name, "namespace": row["namespace"],
                           "rankingScore": score, "method": method, "evidence": evidence})
        ranked.sort(key=lambda x: (-x["rankingScore"], x["namespace"] != "SERVICE", x["conceptCode"]))
        return ranked[:limit]

    def ingest(self, question, context=None):
        """Register a new immutable version, enqueue mapping; never activate it or grant a grade."""
        context = context or {}
        key = question.get("sourceKey")
        version = question.get("version", 1)
        if not isinstance(key, str) or not key.strip() or type(version) is not int or version < 1:
            raise MappingError("유효한 sourceKey와 양의 정수 version이 필요합니다.")
        if len(encode(question)) > 500_000:
            raise MappingError("문항 JSON이 너무 큽니다. 이미지는 별도 자산으로 보관하세요.")
        codes = question.get("conceptCodes", [])
        if not isinstance(codes, list) or any(not isinstance(x, str) for x in codes) or len(codes) != len(set(codes)) or len(codes) > 20:
            raise MappingError("conceptCodes는 중복 없는 코드 배열(최대 20개)이어야 합니다.")
        question = dict(question, version=version)
        source_status = question.get("status", "DRAFT")
        if source_status not in {"DRAFT", "ACTIVE", "RETIRED"}:
            raise MappingError("잘못된 원본 공개 상태입니다.")
        # Placeholder text is not a transcription. Detect it even when inventory is omitted.
        context = {k: context[k] for k in ("sourceIntent", "aiTypeCandidate", "textTranscriptionPending", "contentMode") if k in context}
        if "전사" in question.get("prompt", "") and ("대기" in question.get("prompt", "") or "원본 이미지" in question.get("prompt", "")):
            context["textTranscriptionPending"] = True
        if question.get("assets") and not question.get("prompt", "").strip():
            context["textTranscriptionPending"] = True
        digest = hashlib.sha256(encode([question, context]).encode()).hexdigest()
        with self.connect() as c:
            dataset = c.execute("SELECT value FROM qm_metadata WHERE key='dataset_version'").fetchone()
            if not dataset:
                raise MappingError("참고자료를 먼저 초기화하세요.")
            if question.get("unitCode") and not c.execute("SELECT code FROM qm_units WHERE code=?", (question["unitCode"],)).fetchone():
                raise MappingError("없는 단원 코드입니다.")
            for code in codes:
                if not c.execute("SELECT code FROM qm_concepts WHERE code=?", (code,)).fetchone():
                    raise MappingError("없는 개념 코드: " + code)
            if self.postgres:
                c.execute("SELECT pg_advisory_xact_lock(hashtextextended(?,0))", ("question-mapping:" + key + ":" + str(version),))
            old = c.execute("SELECT * FROM qm_questions WHERE source_key=? AND version=?", (key, version)).fetchone()
            if old:
                if old["content_hash"] != digest:
                    raise MappingError("동일 출처·버전의 내용이 다릅니다. version을 올리세요.")
                return {"jobId": c.execute("SELECT id FROM qm_jobs WHERE source_key=? AND version=?", (key, version)).fetchone()["id"], "reused": True}
            candidates = [{"conceptCode": code, "method": "SOURCE_TAG", "rankingScore": 1.0,
                           "evidence": {"field": "conceptCodes", "code": code}} for code in codes]
            if not candidates:
                candidates = self._rank(c, question, context)
            job_id = str(uuid.uuid4())
            c.execute("INSERT INTO qm_questions VALUES(?,?,?,?,?,?,?)", (key, version, digest, source_status, encode(question), encode(context), now()))
            state = "NEEDS_REVIEW" if candidates else "NEEDS_INPUT"
            c.execute("INSERT INTO qm_jobs VALUES(?,?,?,?,?,?,?)", (job_id, key, version, state, POLICY, dataset["value"], now()))
            for index, candidate in enumerate(candidates):
                c.execute("INSERT INTO qm_question_concepts VALUES(?,?,?,?,?,?,?,?,?)", (job_id, candidate["conceptCode"],
                          "PRIMARY" if index == 0 else "SUPPORTING", "CANDIDATE", candidate["method"], candidate["rankingScore"], encode(candidate["evidence"]), None, None))
            self._event(c, job_id, "INGESTED", "system", {"sourceStatusPreserved": source_status, "candidateCount": len(candidates)})
        return {"jobId": job_id, "reused": False, "state": state}

    def job(self, job_id):
        with self.connect() as c:
            job = c.execute("SELECT * FROM qm_jobs WHERE id=?", (job_id,)).fetchone()
            if not job:
                raise MappingError("매핑 작업을 찾을 수 없습니다.")
            result = dict(job)
            result["candidates"] = [dict(r) for r in c.execute("SELECT qc.*,cc.name,cc.namespace FROM qm_question_concepts qc JOIN qm_concepts cc ON cc.code=qc.concept_code WHERE job_id=? ORDER BY ranking_score DESC,concept_code", (job_id,)).fetchall()]
            for candidate in result["candidates"]:
                candidate["evidence"] = decode(candidate["evidence"])
            return result

    def model_request(self, job_id):
        """Provider-neutral evidence request. No SDK call; image files remain external."""
        with self.connect() as c:
            job = c.execute("SELECT * FROM qm_jobs WHERE id=?", (job_id,)).fetchone()
            if not job:
                raise MappingError("매핑 작업이 없습니다.")
            row = c.execute("SELECT * FROM qm_questions WHERE source_key=? AND version=?", (job["source_key"], job["version"])).fetchone()
            q, ctx = decode(row["payload"]), decode(row["context_payload"])
            candidates = self._rank(c, q, ctx, 20)
            present = {r["concept_code"] for r in c.execute("SELECT concept_code FROM qm_question_concepts WHERE job_id=?", (job_id,)).fetchall()}
            allowed = present | {r["conceptCode"] for r in candidates}
            if not allowed:
                hint = c.execute("SELECT unit_code FROM qm_unit_hints WHERE job_id=?", (job_id,)).fetchone()
                unit = q.get("unitCode") or (hint["unit_code"] if hint else None)
                if unit:
                    allowed = {r["code"] for r in c.execute("SELECT code FROM qm_concepts WHERE unit_code=?", (unit,)).fetchall()}
            items = []
            for code in sorted(allowed):
                concept = dict(c.execute("SELECT * FROM qm_concepts WHERE code=?", (code,)).fetchone())
                concept["payload"] = decode(concept["payload"])
                concept["references"] = [decode(r["payload"]) for r in c.execute("SELECT k.payload FROM qm_reference_links r JOIN qm_knowledge k ON k.id=r.knowledge_id WHERE r.concept_code=? AND r.status<>'REJECTED'", (code,)).fetchall()]
                items.append(concept)
            return {"jobId": job_id, "policyVersion": POLICY, "datasetVersion": job["dataset_version"],
                    "instructions": "제시한 개념 코드만 선택. 텍스트 인용은 입력과 정확히 일치. 이미지 근거는 전달된 이미지의 file/sha256을 인용. 자료 부족은 NEEDS_INPUT. 단계·성취수준·등급을 자동 판정하지 말 것.",
                    "question": q, "textEvidenceSources": self._texts(q, ctx), "allowedConceptCodes": sorted(allowed),
                    "candidateReferences": items, "imageDeliveryRequired": bool(ctx.get("textTranscriptionPending")),
                    "classificationStage": "CONCEPT" if allowed else "UNIT",
                    "unitCandidates": [{"unitCode": r["code"], "name": r["name"], "courseKey": decode(r["payload"])["course_key"]} for r in c.execute("SELECT * FROM qm_units ORDER BY code").fetchall()] if not allowed else []}

    def submit_unit_hint(self, job_id, hint):
        """First model stage only narrows retrieval; it never confirms a concept."""
        request = self.model_request(job_id)
        self._validate_evidence(request, hint.get("evidence", {}))
        unit = hint.get("unitCode")
        with self.connect() as c:
            if not c.execute("SELECT code FROM qm_units WHERE code=?", (unit,)).fetchone():
                raise MappingError("목록에 없는 단원 코드입니다.")
            if request["question"].get("unitCode") not in (None, unit):
                raise MappingError("기존 단원을 바꾸려면 새 문항 버전으로 등록하세요.")
            c.execute("INSERT INTO qm_unit_hints VALUES(?,?,?) ON CONFLICT(job_id) DO UPDATE SET unit_code=excluded.unit_code,evidence=excluded.evidence", (job_id, unit, encode(hint["evidence"])))
            self._event(c, job_id, "UNIT_RETRIEVAL_HINT", "system", hint)

    def unit_catalog(self):
        with self.connect() as c:
            return [{"unitCode": r["code"], "name": r["name"], "courseKey": decode(r["payload"])["course_key"]} for r in c.execute("SELECT * FROM qm_units ORDER BY code").fetchall()]

    @staticmethod
    def _validate_evidence(request, ev):
        if "field" in ev:
            text = request["textEvidenceSources"].get(ev["field"], "")
            if not isinstance(ev.get("quote"), str) or not ev["quote"].strip() or ev["quote"] not in text:
                raise MappingError("문항/해설의 실제 인용과 일치하지 않습니다.")
        elif "assetFile" in ev:
            if not any(a.get("file") == ev["assetFile"] and a.get("sha256") == ev.get("assetSha256") for a in request["question"].get("assets", [])):
                raise MappingError("입력에 없는 이미지 자산입니다.")
            if not ev.get("description", "").strip():
                raise MappingError("이미지에서 확인한 근거 설명이 필요합니다.")
        else:
            raise MappingError("텍스트 인용 또는 이미지 근거가 필요합니다.")

    def submit_model_proposal(self, job_id, proposal):
        request = self.model_request(job_id)
        if proposal.get("datasetVersion") != request["datasetVersion"] or proposal.get("policyVersion") != POLICY:
            raise MappingError("참고자료 또는 정책 버전이 다릅니다.")
        items = proposal.get("concepts")
        if not isinstance(items, list) or not 1 <= len(items) <= 8:
            raise MappingError("concepts 후보가 1~8개 필요합니다.")
        if len({x.get("conceptCode") for x in items}) != len(items):
            raise MappingError("후보 코드가 중복됩니다.")
        for item in items:
            if item.get("conceptCode") not in request["allowedConceptCodes"]:
                raise MappingError("제공하지 않은 개념 코드입니다.")
            self._validate_evidence(request, item.get("evidence", {}))
            score = item.get("rankingScore", 0)
            if type(score) not in (float, int) or not math.isfinite(score) or not 0 <= score <= 1:
                raise MappingError("rankingScore는 0~1의 유한한 값이어야 합니다.")
            if item.get("role", "SUPPORTING") not in {"PRIMARY", "SUPPORTING"}:
                raise MappingError("잘못된 개념 역할입니다.")
        with self.connect() as c:
            # AI may add/update candidates, never erase a person's approval or rejection.
            for item in items:
                old = c.execute("SELECT status FROM qm_question_concepts WHERE job_id=? AND concept_code=?", (job_id, item["conceptCode"])).fetchone()
                if old and old["status"] != "CANDIDATE":
                    continue
                c.execute("INSERT INTO qm_question_concepts VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(job_id,concept_code) DO UPDATE SET method=excluded.method,ranking_score=excluded.ranking_score,evidence=excluded.evidence,role=excluded.role",
                          (job_id, item["conceptCode"], item.get("role", "SUPPORTING"), "CANDIDATE", "MODEL_PROPOSAL", item.get("rankingScore", 0), encode(item["evidence"]), None, None))
            self._refresh_state(c, job_id)
            self._event(c, job_id, "MODEL_PROPOSAL", "system", proposal)

    @staticmethod
    def _refresh_state(c, job_id):
        statuses = [r["status"] for r in c.execute("SELECT status FROM qm_question_concepts WHERE job_id=?", (job_id,)).fetchall()]
        state = "NEEDS_REVIEW" if "CANDIDATE" in statuses else "REVIEWED" if "CONFIRMED" in statuses else "NEEDS_INPUT"
        c.execute("UPDATE qm_jobs SET state=? WHERE id=?", (state, job_id))

    def review_question(self, job_id, concept, decision, reviewer, note):
        self._review_inputs(decision, reviewer, note)
        with self.connect() as c:
            row = c.execute("SELECT * FROM qm_question_concepts WHERE job_id=? AND concept_code=?", (job_id, concept)).fetchone()
            if not row:
                raise MappingError("검수할 개념 후보가 없습니다.")
            status = "CONFIRMED" if decision == "approve" else "REJECTED"
            c.execute("UPDATE qm_question_concepts SET status=?,reviewed_by=?,reviewed_at=? WHERE job_id=? AND concept_code=?", (status, reviewer, now(), job_id, concept))
            self._refresh_state(c, job_id)
            self._event(c, job_id + ":" + concept, "QUESTION_" + status, reviewer, {"note": note, "previous": dict(row)})

    def references(self, source_key, version=None, include_candidates=False):
        """The mapping is content alignment, not proof a student attained a standard."""
        with self.connect() as c:
            if version is None:
                row = c.execute("SELECT max(version) AS version FROM qm_questions WHERE source_key=?", (source_key,)).fetchone()
                version = row["version"]
            q = c.execute("SELECT * FROM qm_questions WHERE source_key=? AND version=?", (source_key, version)).fetchone()
            if not q:
                raise MappingError("문항을 찾을 수 없습니다.")
            job = c.execute("SELECT * FROM qm_jobs WHERE source_key=? AND version=?", (source_key, version)).fetchone()
            params = (job["id"],)
            rows = c.execute("SELECT qc.concept_code,qc.status AS mapping_status,qc.method,cc.name AS concept_name,cc.namespace,r.status AS reference_status,r.method AS reference_method,k.payload FROM qm_question_concepts qc JOIN qm_concepts cc ON cc.code=qc.concept_code JOIN qm_reference_links r ON r.concept_code=cc.code JOIN qm_knowledge k ON k.id=r.knowledge_id WHERE qc.job_id=? AND qc.status<>'REJECTED' AND r.status<>'REJECTED'" +
                             ("" if include_candidates else " AND qc.status='CONFIRMED' AND r.status IN ('CONFIRMED','CATALOG_EDGE')"), params).fetchall()
            output = []
            for row in rows:
                item = dict(row)
                item["reference"] = decode(item.pop("payload"))
                item["needsReview"] = row["mapping_status"] != "CONFIRMED" or row["reference_status"] == "CANDIDATE"
                output.append(item)
            return {"sourceKey": source_key, "version": version, "jobId": job["id"], "jobState": job["state"],
                    "sourceStatus": q["source_status"], "datasetVersion": job["dataset_version"], "policyVersion": POLICY,
                    "mappingPurpose": "CONTENT_ALIGNMENT_2015_TO_2022" if decode(q["payload"]).get("sourceMetadata", {}).get("curriculum") == "2015" else "CONTENT_ALIGNMENT",
                    "items": output, "includeCandidates": include_candidates,
                    "learningLevelPolicy": "L1~L3, 공식 A~E, 산출물 A/B/C는 별개. 한 문항의 정오답으로 성취수준을 확정하지 않음."}

    def find_questions(self, concept=None, standard=None, include_candidates=False, limit=30):
        if not concept and not standard:
            raise MappingError("concept 또는 standard가 필요합니다.")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise MappingError("limit은 1~100이어야 합니다.")
        with self.connect() as c:
            sql = "SELECT DISTINCT q.source_key,q.version,q.source_status,j.id AS job_id FROM qm_questions q JOIN qm_jobs j ON j.source_key=q.source_key AND j.version=q.version JOIN qm_question_concepts qc ON qc.job_id=j.id WHERE q.version=(SELECT max(q2.version) FROM qm_questions q2 WHERE q2.source_key=q.source_key) AND qc.status<>'REJECTED'"
            params = []
            if not include_candidates:
                sql += " AND q.source_status='ACTIVE' AND qc.status='CONFIRMED'"
            if concept:
                sql += " AND qc.concept_code=?"; params.append(concept)
            if standard:
                sql += " AND EXISTS (SELECT 1 FROM qm_reference_links r JOIN qm_knowledge k ON k.id=r.knowledge_id WHERE r.concept_code=qc.concept_code AND k.standard_code=? AND r.status<>'REJECTED'"
                sql += ")" if include_candidates else " AND r.status IN ('CONFIRMED','CATALOG_EDGE'))"
                params.append(standard)
            sql += " ORDER BY q.source_key LIMIT ?"; params.append(limit)
            return [dict(r) for r in c.execute(sql, tuple(params)).fetchall()]

    def summary(self):
        with self.connect() as c:
            return {"questions": c.execute("SELECT count(*) AS n FROM qm_questions").fetchone()["n"],
                    "jobs": {r["state"]: r["n"] for r in c.execute("SELECT state,count(*) AS n FROM qm_jobs GROUP BY state").fetchall()},
                    "referenceLinks": {r["status"]: r["n"] for r in c.execute("SELECT status,count(*) AS n FROM qm_reference_links GROUP BY status").fetchall()},
                    "policyVersion": POLICY}
