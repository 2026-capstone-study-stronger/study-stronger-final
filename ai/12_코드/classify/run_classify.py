"""자동연결 시스템 문항에 AI 분류를 돌린다 (기본: DB 복사본에서, 원본은 그대로).

    python run_classify.py --package ~/curriculum_question_system \
        --assets ~/기출수집본_합친폴더 --keys KICE-2027-06-COMMON-17 GYEONGGI-2022-04-COMMON-10
    python run_classify.py --package … --assets … --unit MATH-2022-CAL1-INT --limit 20
    python run_classify.py … --in-place          # 원본 DB에 바로 기록 (검수 대기 후보로만 들어감)
    python run_classify.py … --audit --unit MATH-2022-CAL1-INT   # 분류 점검: DB에 쓰지 않음

--audit: 시스템은 수집 태그가 있으면 그 태그만 AI 허용 목록에 넣어서, 태그가 틀려도 AI가 고칠 수 없다.
점검 모드는 같은 단원의 서비스 개념 전체를 허용 목록으로 주고 AI 주개념이 태그와 다른 문항만 보고한다.

키가 없으면 가짜 응답(AI_MOCK=1)으로 연결만 시험한다. 실제 분류: export ANTHROPIC_API_KEY=...
결과: 문항별 '기존 후보(수집 태그)' vs 'AI 주개념'과 버린 항목. 사람이 검수할 때 참고한다.
"""
import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from predictor import ClassifyDeclined, make_predictor  # noqa: E402


def jobs_for(db, keys=None, unit=None, limit=20):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    sql = ("SELECT j.id, j.source_key, q.payload FROM qm_jobs j JOIN qm_questions q ON q.source_key=j.source_key AND q.version=j.version "
           "WHERE j.version=(SELECT max(version) FROM qm_jobs j2 WHERE j2.source_key=j.source_key)")
    rows = c.execute(sql).fetchall()
    out = []
    for r in rows:
        q = json.loads(r["payload"])
        if keys and r["source_key"] not in keys:
            continue
        if unit and q.get("unitCode") != unit:
            continue
        out.append((r["id"], r["source_key"]))
    return sorted(out, key=lambda t: t[1])[: (None if keys else limit)]


def candidates(db, job_id):
    c = sqlite3.connect(db)
    return [dict(zip(("code", "status", "method", "role"), r)) for r in
            c.execute("SELECT concept_code,status,method,role FROM qm_question_concepts WHERE job_id=?", (job_id,))]


def audit_one(mapper, db, job_id, predictor, asset_root, load_images):
    """수집 태그와 상관없이 같은 단원의 서비스 개념 전체 중에서 고르게 한다. DB에는 쓰지 않는다."""
    req = mapper.model_request(job_id)
    q = req["question"]
    unit = q.get("unitCode")
    if not unit:
        raise ClassifyDeclined("단원 없음 (점검 대상 아님)")
    c = sqlite3.connect(db)
    rows = c.execute("SELECT code,name FROM qm_concepts WHERE unit_code=? AND namespace='SERVICE' ORDER BY code", (unit,)).fetchall()
    req = {**req, "allowedConceptCodes": [r[0] for r in rows],
           "candidateReferences": [{"code": r[0], "name": r[1], "references": []} for r in rows]}
    images = load_images(q, asset_root) if q.get("assets") else []
    return predictor("CONCEPT", req, images)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", required=True, help="curriculum_question_system 폴더")
    ap.add_argument("--db", help="기본: 패키지의 mapped_questions.sqlite")
    ap.add_argument("--assets", required=True, help="기출 수집본 ZIP 4개를 합쳐 푼 폴더 (images/ 가 있는 곳)")
    ap.add_argument("--keys", nargs="*")
    ap.add_argument("--unit")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--in-place", action="store_true", help="원본 DB에 기록 (기본은 임시 복사본)")
    ap.add_argument("--out", help="결과 json 저장 경로")
    ap.add_argument("--audit", action="store_true", help="단원 전체 개념으로 분류해 태그와 비교만 (DB 기록 없음)")
    a = ap.parse_args()

    pkg = Path(a.package).expanduser().resolve()
    sys.path.insert(0, str(pkg))
    from curriculum_mapper import Mapper  # noqa: E402
    from curriculum_mapper.core import MappingError  # noqa: E402
    from curriculum_mapper.worker_adapter import load_images, run_model_job  # noqa: E402

    src = Path(a.db).expanduser() if a.db else pkg / "mapped_questions.sqlite"
    db = src if a.in_place else Path(tempfile.mkdtemp()) / "classify_copy.sqlite"
    if not a.in_place:
        shutil.copy(src, db)
    mapper = Mapper(str(db))
    rows, log = [], []
    predictor = make_predictor(log=log)
    for job_id, key in jobs_for(str(db), set(a.keys) if a.keys else None, a.unit, a.limit):
        before = candidates(str(db), job_id)
        n = len(log)
        try:
            if a.audit:
                audit_one(mapper, str(db), job_id, predictor, str(Path(a.assets).expanduser()), load_images)
                status = "점검"
            else:
                run_model_job(mapper, job_id, predictor, asset_root=str(Path(a.assets).expanduser()))
                status = "제안됨"
        except ClassifyDeclined as ex:
            status = f"보류: {ex}"
        except MappingError as ex:
            status = f"시스템 거부: {ex}"
        after = candidates(str(db), job_id)
        if a.audit:
            last = next((e for e in reversed(log[n:]) if e.get("result")), None)
            ai = [c["conceptCode"] for c in (last or {}).get("result", {}).get("concepts", []) if c["role"] == "PRIMARY"]
        else:
            ai = [x["code"] for x in after if x["method"] == "MODEL_PROPOSAL" and x["role"] == "PRIMARY"]
        tags = sorted(x["code"] for x in before if x["method"] == "SOURCE_TAG")
        dropped = [d for e in log[n:] for d in e.get("dropped", [])]
        rows.append({"sourceKey": key, "jobId": job_id, "sourceTags": tags, "aiPrimary": ai,
                     "agree": bool(ai) and ai[0] in tags, "status": status, "dropped": dropped})
        print(f"{key:<30} 태그 {','.join(t[-8:] for t in tags) or '-':<22} AI {','.join(t[-8:] for t in ai) or '-':<10} {status}", flush=True)
    done = [r for r in rows if r["aiPrimary"]]
    print(f"\n{len(rows)}문항 · AI 제안 {len(done)} · 수집 태그와 주개념 일치 {sum(r['agree'] for r in done)}/{len(done)}"
          f" · DB {'원본' if a.in_place else '복사본 ' + str(db)}")
    if a.out:
        Path(a.out).write_text(json.dumps({"version": predictor.version, "rows": rows, "log": log}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    if not os.environ.get("ANTHROPIC_API_KEY"):
        os.environ.setdefault("AI_MOCK", "1")
    main()
