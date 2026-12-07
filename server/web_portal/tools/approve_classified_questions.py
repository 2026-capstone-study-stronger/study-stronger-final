"""Merge image-based AI classifications into the latest rate-enriched bank.

All source material is data. No code from the handoff archive is executed.
Publication records the user's explicit bulk approval and enables image delivery.
It does not claim independent human transcription or solution verification.
Run without --commit first: all database writes are rehearsed and rolled back.
"""
from __future__ import annotations

import argparse
import ast
import base64
import copy
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile
from datetime import datetime, timezone

SOURCE_SHA = "756f985c8adb059e19e8849e36824868f7c94babb236ed988301bede60d3e1e7"
POLICY = "question-user-bulk-ai-approval-20261115-v1"
PATCH_OLD = "(unit and concept['unit_id']!=unit['id'])"
PATCH_NEW = "(unit and not concepts and concept['unit_id']!=unit['id'])"


def require(value, message):
    if not value:
        raise ValueError(message)


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str, allow_nan=False)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(value) + "\n", encoding="utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_handoff(path):
    path = Path(path)
    if path.is_dir():
        manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
        require(manifest.get("schemaVersion") == 1, "Unexpected classification manifest version")
        require(manifest.get("sourceArchiveSha256") == SOURCE_SHA, "Unexpected handoff source hash")
        by_name = {}
        for name, count in (("classification_results.jsonl", 2167), ("mapping_proposals.jsonl", 2144)):
            entry = manifest["files"][name]
            require(entry["count"] == count, "Unexpected manifest record count")
            with gzip.open(path / (name + ".gz"), "rb") as stream:
                raw = stream.read(10_000_000)
            require(len(raw) < 10_000_000, "Classification input is too large")
            require(sha(raw) == entry["sha256"], "Classification input hash mismatch: " + name)
            by_name[name] = raw
        require(sum(map(len, by_name.values())) < 10_000_000, "Classification input is too large")
    else:
        raw = path.read_bytes()
        require(sha(raw) == SOURCE_SHA, "Unexpected handoff archive hash")
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            require(len(z.infolist()) == 9, "Unexpected archive member count")
            require(sum(x.file_size for x in z.infolist()) < 10_000_000, "Archive is too large")
            by_name = {}
            for item in z.infolist():
                name = Path(item.filename).name
                require(name not in by_name and not item.is_dir(), "Duplicate archive member")
                by_name[name] = z.read(item)
    rows = [json.loads(x) for x in by_name["classification_results.jsonl"].decode("utf-8-sig").splitlines() if x.strip()]
    proposals = [json.loads(x) for x in by_name["mapping_proposals.jsonl"].decode("utf-8-sig").splitlines() if x.strip()]
    require(len(rows) == 2167 and len({x["sourceKey"] for x in rows}) == 2167, "Classification keys are not unique")
    require(len(proposals) == 2144 and len({x["sourceKey"] for x in proposals}) == 2144, "Proposal keys are not unique")
    return rows, {x["sourceKey"]: x for x in proposals}, by_name


def latest_rows(c):
    return c.execute("SELECT q.source_key,q.source_metadata,q.status AS question_status,v.* "
                     "FROM public.questions q JOIN LATERAL (SELECT * FROM public.question_versions "
                     "WHERE question_id=q.id ORDER BY version_no DESC LIMIT 1)v ON true ORDER BY q.source_key").fetchall()


def load_recommendation_bank(questions, classification):
    """Explicitly accepted AI classifications; preserve the source lifecycle.

    This is a recommendation view, not approval of prompt/answer/explanation.
    A caller may pass the returned list to feedback.build_feedback(bank=...).
    """
    latest = {}
    for q in questions:
        if q["sourceKey"] not in latest or q["version"] > latest[q["sourceKey"]]["version"]:
            latest[q["sourceKey"]] = q
    out = []
    for r in classification:
        if r.get("usageStatus") != "AI_CLASSIFIED" or not r.get("useInRecommendations"):
            continue
        q = latest.get(r["sourceKey"])
        require(q is not None and q["version"] == r["version"], "Stale classification version")
        if q["status"] == "RETIRED":
            continue
        codes = [r["primaryConcept"], *r.get("supportingConcepts", [])]
        require(q["unitCode"] == r["unitCode"] and q["conceptCodes"] == codes, "Classification was not applied")
        require(q["correctRate"] == r["correctRate"] and q["correctRateSource"] == r["correctRateSource"]
                and q["correctRateSourceUrl"] == r["correctRateSourceUrl"], "Rate provenance mismatch")
        out.append({**q, "classificationSource": "AI", "classificationModel": r["model"],
                    "classificationPolicy": POLICY, "typeCode": q.get("typeCode"),
                    "misconceptionIds": q.get("misconceptionIds") or []})
    return out


def patched_importer(root):
    """Primary concept anchors unitCode; supporting concepts can cross units."""
    import import_questions
    path = root / "import_questions.py"
    source = path.read_text(encoding="utf-8")
    require(source.count(PATCH_OLD) == 1 or source.count(PATCH_NEW) == 1, "Importer changed; inspect before patching")
    updated = source.replace(PATCH_OLD, PATCH_NEW)
    tree = ast.parse(updated, filename=str(path))
    node = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == "import_question")
    namespace = dict(import_questions.__dict__)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), namespace)
    return namespace["import_question"], source, updated


class ExistingAssetLinks:
    def __init__(self, root, old):
        self.root, self.old = root, old

    def verify(self, c, payload):
        require(payload["assets"] == self.old["import_payload"]["assets"], "Assets changed during classification merge")
        records = c.execute("SELECT a.original_path,f.sha256,f.storage_key FROM public.question_version_assets a "
                            "JOIN public.file_assets f ON f.id=a.file_asset_id WHERE a.question_version_id=%s",
                            (self.old["id"],)).fetchall()
        for asset in payload["assets"]:
            matches = [x for x in records if x["original_path"] == asset["file"] and x["sha256"].strip() == asset["sha256"]]
            require(len(matches) == 1, "Existing asset link mismatch: " + asset["file"])
            path = (self.root / "storage" / matches[0]["storage_key"]).resolve()
            require(path.is_relative_to((self.root / "storage").resolve()) and path.is_file(), "Missing stored asset")
            require(sha(path.read_bytes()) == asset["sha256"], "Stored asset bytes changed")

    def link(self, c, version_id, body, inventory):
        c.execute("INSERT INTO public.question_version_assets(question_version_id,position_no,file_asset_id,role,original_path,provenance) "
                  "SELECT %s,position_no,file_asset_id,role,original_path,provenance FROM public.question_version_assets WHERE question_version_id=%s",
                  (version_id, self.old["id"]))


def validate(c, rows, proposals, latest):
    by_key = {x["source_key"]: x for x in latest}
    require(set(by_key) == {x["sourceKey"] for x in rows}, "Bank and classification keys differ")
    require(all(x["source_correct_rate"] is not None for x in latest), "Rate coverage is incomplete")
    catalog = {x["code"]: x["unit_code"] for x in c.execute("SELECT code,unit_code FROM question_mapping.qm_concepts").fetchall()}
    public = {x["code"]: x["unit_code"] for x in c.execute("SELECT c.code,u.code AS unit_code FROM public.concepts c "
                    "JOIN public.learning_units u ON u.id=c.unit_id WHERE c.is_active AND u.is_active").fetchall()}
    usable, blocked, cross_units, changed_versions = [], [], 0, 0
    for r in rows:
        old = by_key[r["sourceKey"]]
        payload = old["import_payload"]
        require(payload["sourceKey"] == r["sourceKey"] and payload["version"] == old["version_no"], "Stored source identity mismatch")
        require(payload["correctRate"] == float(old["source_correct_rate"]), "Stored rate column disagrees with JSON")
        if r["version"] != old["version_no"]:
            changed_versions += 1
        if r["finalStatus"] != "READY_FOR_REVIEW":
            require(r["sourceKey"] not in proposals, "Blocked classification has a proposal")
            blocked.append(r["sourceKey"])
            continue
        require(r.get("primaryConcept") and r.get("unitCode"), "Missing primary classification")
        codes = [r["primaryConcept"], *r.get("supportingConcepts", [])]
        require(1 <= len(codes) <= 8 and len(codes) == len(set(codes)), "Invalid concept list")
        require(all(x in catalog and x in public for x in codes), "Unknown concept code: " + r["sourceKey"])
        require(catalog[codes[0]] == r["unitCode"] == public[codes[0]], "Primary unit mismatch")
        cross_units += any(catalog[x] != r["unitCode"] for x in codes)
        p = proposals[r["sourceKey"]]["proposal"]
        require([x["conceptCode"] for x in p["concepts"]] == codes, "Proposal and classification concepts differ")
        for item in p["concepts"]:
            evidence = item["evidence"]
            require(any(a["role"] == "PROMPT" and a["file"] == evidence.get("assetFile")
                        and a["sha256"] == evidence.get("assetSha256") for a in payload["assets"]),
                    "Classification image differs from current prompt: " + r["sourceKey"])
        usable.append(r["sourceKey"])
    require(len(usable) == 2144 and len(blocked) == 23, "Unexpected usable/blocked classification counts")
    decisions = c.execute("SELECT count(*) AS n FROM question_mapping.qm_question_concepts WHERE status<>'CANDIDATE'").fetchone()["n"]
    return {"total": len(latest), "usableAI": len(usable), "imageInputNeeded": 5, "scopeReview": 18,
            "crossUnitSupporting": cross_units, "priorVersionDifference": changed_versions,
            "withRate": len(latest), "historicReviewedLinks": decisions,
            "usableKeys": usable, "blockedKeys": blocked}


def export(out, rows, proposals, current, dataset, summary, archive_members):
    current = {x["source_key"]: x for x in current}
    merged, bound = [], []
    for original in rows:
        r = copy.deepcopy(original)
        old = current[r["sourceKey"]]
        q = old["import_payload"]
        r.update(sourceClassificationVersion=r["version"], version=q["version"], correctRate=q["correctRate"],
                 correctRateSource=q["correctRateSource"], correctRateSourceUrl=q["correctRateSourceUrl"],
                 usageStatus="AI_CLASSIFIED" if r["finalStatus"] == "READY_FOR_REVIEW" else r["finalStatus"],
                 useInRecommendations=r["finalStatus"] == "READY_FOR_REVIEW", classificationUsePolicy=POLICY)
        if r["sourceKey"] == "KICE-2021-11-GA-23":
            r["inputRepairStatus"] = "PROMPT_REPAIRED_RECLASSIFICATION_NEEDED"
        if r['useInRecommendations']:
            r['sourceMappingStatus'] = r['mappingStatus']
            r['mappingStatus'] = 'CONFIRMED'
            r['sourceFinalStatus'] = r['finalStatus']
            r['finalStatus'] = 'APPROVED' if summary['committed'] else 'APPROVAL_REHEARSAL'
            r['approvedBy'] = summary['approvedBy']
            r['approvalCommitted'] = summary['committed']
        merged.append(r)
        if r["sourceKey"] in proposals:
            p = copy.deepcopy(proposals[r["sourceKey"]])
            p.update(sourceClassificationVersion=p["version"], version=q["version"])
            p["proposal"]["datasetVersion"] = dataset
            p["useInRecommendations"] = True
            p["classificationUsePolicy"] = POLICY
            bound.append(p)
    out.mkdir(parents=True, exist_ok=True)
    (out / "classification_results.jsonl").write_text("".join(dumps(x) + "\n" for x in merged), encoding="utf-8")
    (out / "mapping_proposals.jsonl").write_text("".join(dumps(x) + "\n" for x in bound), encoding="utf-8")
    questions = [x["import_payload"] for x in current.values()]
    write_json(out / "questions_v03_all_2167_integrated.json", questions)
    write_json(out / "recommendation_bank_2144.json", load_recommendation_bank(questions, merged))
    write_json(out / "integration_summary.json", summary)
    sources, source_index, records = [], {}, []
    for r in merged:
        pair = (r["correctRateSource"], r["correctRateSourceUrl"])
        if pair not in source_index:
            source_index[pair] = len(sources)
            sources.append(pair)
        records.append([r["version"], r["correctRate"], source_index[pair]])
    compact = {"sourceArchiveSha256": SOURCE_SHA, "datasetVersion": dataset,
               "sources": sources, "recordsInSourceOrder": records, "summary": summary}
    raw = dumps(compact).encode()
    (out / "merge_snapshot.json.gz").write_bytes(gzip.compress(raw, mtime=0))
    (out / "merge_snapshot.b64").write_text(base64.b64encode(gzip.compress(raw, mtime=0)).decode(), encoding="ascii")


def export_mapper(c, path):
    """Latest immutable versions and confirmed links for the existing AI adapter."""
    import sqlite3
    from curriculum_mapper.core import DDL
    temp = path.with_suffix('.sqlite.tmp')
    require(not temp.exists(), 'A previous mapper export is incomplete; inspect its temporary file')
    def scalar(v):
        if v is None or isinstance(v, (str, int, float, bytes)): return v
        if isinstance(v, (dict, list)): return dumps(v)
        return str(v)
    with sqlite3.connect(temp) as db:
        db.executescript(DDL)
        for table in ('qm_metadata', 'qm_units', 'qm_knowledge', 'qm_concepts', 'qm_reference_links',
                      'qm_questions', 'qm_jobs', 'qm_question_concepts', 'qm_unit_hints'):
            query = 'SELECT t.* FROM question_mapping.' + table + ' t'
            if table in ('qm_questions', 'qm_jobs'):
                query += ' WHERE t.version=(SELECT max(v.version_no) FROM public.question_versions v JOIN public.questions q ON q.id=v.question_id WHERE q.source_key=t.source_key)'
            elif table in ('qm_question_concepts', 'qm_unit_hints'):
                query += ' JOIN question_mapping.qm_jobs j ON j.id=t.job_id WHERE j.version=(SELECT max(v.version_no) FROM public.question_versions v JOIN public.questions q ON q.id=v.question_id WHERE q.source_key=j.source_key)'
            records = c.execute(query).fetchall()
            for row in records:
                columns = list(row)
                db.execute('INSERT INTO ' + table + '(' + ','.join(columns) + ') VALUES(' + ','.join('?' for _ in columns) + ')',
                           [scalar(row[k]) for k in columns])
        db.commit()
    temp.replace(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--root", default=".")
    ap.add_argument("--database", default="study_rpg")
    ap.add_argument("--local-admin", action="store_true")
    ap.add_argument("--commit", action="store_true")
    ap.add_argument("--approved-by", required=True, help="User authorizing bulk approval; not an independent expert reviewer")
    args = ap.parse_args()
    root, out = Path(args.root).resolve(), Path(args.out).resolve()
    sys.path.insert(0, str(root))
    from collection_admin import Administrator
    from import_questions import QuestionImport
    from curriculum_mapper.core import Mapper
    from question_delivery import approve_ai_payload
    rows, proposals, members = read_handoff(args.source)
    importer, original_importer, updated_importer = patched_importer(root)
    administrator = Administrator(args.database, args.local_admin)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    mode = "committed" if args.commit else "rehearsal"
    backup = None
    if args.commit:
        backup = out / ("before-classification-" + stamp + ".dump")
        with backup.open("xb") as f:
            administrator.utility("pg_dump", ["--format=custom"], stdout=f)
        require(backup.stat().st_size > 0, "Empty database backup")
    changes = []
    with administrator.connect() as c:
        c.execute("BEGIN")
        try:
            c.execute("SET LOCAL lock_timeout='5s'")
            c.execute("SET LOCAL statement_timeout='120s'")
            c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (POLICY,))
            before = latest_rows(c)
            summary = validate(c, rows, proposals, before)
            write_json(out / (mode + "_before.json"), before)
            hashes = {str(x["id"]): x["digest"] for x in c.execute("SELECT id,md5(to_jsonb(v)::text) AS digest FROM public.question_versions v").fetchall()}
            by_key = {x["source_key"]: x for x in before}
            mapper = Mapper(connection=c)
            for r in rows:
                if r["finalStatus"] != "READY_FOR_REVIEW":
                    continue
                old = by_key[r["sourceKey"]]
                c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("question-import:" + r["sourceKey"],))
                locked = c.execute("SELECT max(version_no) AS v FROM public.question_versions WHERE question_id=%s", (old["question_id"],)).fetchone()["v"]
                require(locked == old["version_no"], "Question changed during integration")
                existing = old["collection_provenance"].get("aiClassification", {})
                if existing.get("sourceArchiveSha256") == SOURCE_SHA and existing.get("usePolicy") == POLICY:
                    continue
                payload = approve_ai_payload(old["import_payload"], r, proposals[r["sourceKey"]]["proposal"], args.approved_by)
                inventory = copy.deepcopy(old["collection_provenance"])
                inventory["aiClassification"] = {"sourceArchiveSha256": SOURCE_SHA, "usePolicy": POLICY,
                    "useInRecommendations": True, "classificationSource": "AI", "sourceVersion": r["version"],
                    "independentlyReviewed": False, "approvedBy": args.approved_by,
                    "approvalBasis": "USER_BULK_AI_APPROVAL", "classified": r}
                body = QuestionImport.model_validate(payload)
                assets = ExistingAssetLinks(root, old)
                assets.verify(c, payload)
                new_id = importer(c, body, inventory=inventory, assets=assets, mapping=True)
                c.execute("UPDATE public.question_versions SET content_mode=%s,text_transcription_pending=%s,explanation_origin=%s,delivery_ready=%s WHERE id=%s",
                          (old["content_mode"], old["text_transcription_pending"], old["explanation_origin"], True, new_id))
                job = c.execute("SELECT id,dataset_version FROM question_mapping.qm_jobs WHERE source_key=%s AND version=%s",
                                (r["sourceKey"], body.version)).fetchone()
                p = copy.deepcopy(proposals[r["sourceKey"]]["proposal"])
                p["datasetVersion"] = job["dataset_version"]
                mapper.submit_model_proposal(job["id"], p)
                for concept in p['concepts']:
                    mapper.review_question(job['id'], concept['conceptCode'], 'approve', args.approved_by,
                                           'User-authorized bulk use of image-based AI classification; no independent solution check.')
                with mapper.connect() as mc:
                    Mapper._event(mc, job["id"], "AI_CLASSIFICATION_USE_ENABLED", "user-authorized-ai-import",
                                  {"policy": POLICY, "sourceArchiveSha256": SOURCE_SHA,
                                   "independentlyReviewed": False, "learningScope": proposals[r["sourceKey"]]["learningScope"]})
                new = c.execute("SELECT * FROM public.question_versions WHERE id=%s", (new_id,)).fetchone()
                for column in ("source_correct_rate", "correct_rate_source", "correct_rate_source_url", "format", "prompt_text", "choices", "answer_spec", "explanation", "content_mode", "text_transcription_pending", "explanation_origin"):
                    require(new[column] == old[column], "Protected question field changed: " + column)
                require(all(new["import_payload"][k] == old["import_payload"][k] for k in payload
                            if k not in {"version", "unitCode", "conceptCodes", "aiDifficultyEstimate", "status", "review"}), "Unexpected question JSON change")
                require(new['delivery_ready'], 'Approved image question is not deliverable')
                changes.append({"sourceKey": r["sourceKey"], "oldVersion": old["version_no"], "newVersion": body.version})
            after = latest_rows(c)
            after_by_key = {x["source_key"]: x for x in after}
            require(len(after) == len(before), "Question count changed")
            for old in before:
                new = after_by_key[old["source_key"]]
                require(new["source_correct_rate"] == old["source_correct_rate"] and new["correct_rate_source"] == old["correct_rate_source"]
                        and new["correct_rate_source_url"] == old["correct_rate_source_url"], "Rate or source changed")
                expected_status = 'ACTIVE' if old['source_key'] in summary['usableKeys'] else old['question_status']
                require(new["question_status"] == expected_status and new["import_payload"]["assets"] == old["import_payload"]["assets"], "Unexpected lifecycle or asset change")
                QuestionImport.model_validate(new["import_payload"])
            new_hashes = {str(x["id"]): x["digest"] for x in c.execute("SELECT id,md5(to_jsonb(v)::text) AS digest FROM public.question_versions v").fetchall()}
            require(all(new_hashes.get(k) == v for k, v in hashes.items()), "An immutable version was modified")
            require(len(new_hashes) == len(hashes) + len(changes), "Unexpected version growth")
            dataset = c.execute("SELECT value FROM question_mapping.qm_metadata WHERE key='dataset_version'").fetchone()["value"]
            summary = {k: v for k, v in summary.items() if not k.endswith("Keys")}
            summary.update(committed=args.commit, addedVersions=len(changes), preservedVersions=len(hashes),
                           independentlyReviewed=False, approvalBasis='USER_BULK_AI_APPROVAL', approvedBy=args.approved_by,
                           correctRatesAndSourcesPreserved=2167,
                           sourceArchiveSha256=SOURCE_SHA, policy=POLICY, datasetVersion=dataset,
                           checkedAt=datetime.now(timezone.utc).isoformat(), backup=str(backup) if backup else None)
            export(out / mode, rows, proposals, after, dataset, summary, members)
            export_mapper(c, out / mode / 'approved_mapping.sqlite')
            write_json(out / (mode + "_changes.json"), changes)
            if args.commit:
                c.commit()
            else:
                c.rollback()
        except BaseException:
            c.rollback()
            raise
    if args.commit and updated_importer != original_importer:
        (out / "import_questions.before.py").write_text(original_importer, encoding="utf-8")
        (root / "import_questions.py").write_text(updated_importer, encoding="utf-8")
    print(dumps(summary), flush=True)


if __name__ == "__main__":
    main()
