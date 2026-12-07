#!/usr/bin/env python3
"""기출 2,167문항 교육과정 분류 (OpenAI Responses API · Batch) — classify-openai-v0.2 (11/13)

하는 일: 문제 이미지(PROMPT)를 실제로 보고 과목·단원·주개념·보조 개념·풀이 경로별 필수 개념·AI 난이도 추정을 고른다.
하지 않는 일: 원문 전사(다음 단계), 정답 검수(NOT_CHECKED), 사람 검수 상태 변경. 결과는 모두 CANDIDATE.

파이썬 표준 라이브러리만 쓴다 (설치할 것 없음). 키는 환경 변수 OPENAI_API_KEY에서만 읽는다.

    python3 classify_openai.py prepare            # 실행 목록·이미지 확인·예상 비용 (API 호출 없음)
    python3 classify_openai.py pilot --n 30       # 대표 30문항 실시간 호출 → 실제 비용으로 전체 예상
    python3 classify_openai.py submit --cap 18    # 남은 문항을 Batch로 제출 (예상 비용이 상한을 넘으면 제출 안 함)
    python3 classify_openai.py status             # 진행 확인, 끝난 배치 결과 가져오기
    python3 classify_openai.py retry --cap 18     # 실패·잘림·누락만 다시 제출
    python3 classify_openai.py report             # 결과 파일·검토 목록·요약 만들기

설정 (환경 변수, 없으면 기본값)
    OPENAI_CLASSIFY_MODEL   기본 gpt-6.1-sol
    OPENAI_REASONING_EFFORT 기본 low (모델이 거부하면 자동으로 빼고 기록)
    OPENAI_PRICE_IN / _CACHED / _OUT   100만 토큰당 표준 가격 (기본: gpt-6.1-sol 2.00 / 0.10 / 10.00, 11/13 공식 가격표)
    OPENAI_BASE_URL         기본 https://api.openai.com/v1 (시험용 가짜 서버를 쓸 때만 바꿈)
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import os
import random
import struct
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
BANK = HERE.parent                                  # question_bank_all_2167
OUT = HERE / "out"
GROUPS = {"existing_902": "questions_v03_all_902.json", "additional_1265": "questions_v03_new.json"}
PROMPT_VERSION = "classify-openai-v0.2"
SCHEMA_VERSION = "classification-candidate-v0.2"
POLICY = "question-concept-mapping-1.0"
MODEL = os.environ.get("OPENAI_CLASSIFY_MODEL", "gpt-6.1-sol")
EFFORT = os.environ.get("OPENAI_REASONING_EFFORT", "low")
BASE = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
PRICE = {k: float(os.environ.get(f"OPENAI_PRICE_{k.upper()}", v)) for k, v in (("in", 2.00), ("cached", 0.10), ("out", 10.00))}
BATCH_FACTOR = 0.5
MAX_OUT = 2500
CHUNK_BYTES = 150_000_000                           # 배치 입력 파일 상한 200MB보다 여유 있게
CATALOG = json.loads((HERE / "catalog.json").read_text(encoding="utf-8"))
FINAL = ["READY_FOR_REVIEW", "NEEDS_INPUT", "OUT_OF_SCOPE", "FAILED", "PENDING"]

COURSES = list(CATALOG["courses"])
UNITS = {u: (c, d["unitName"]) for c, us in CATALOG["courses"].items() for u, d in us.items()}
CONCEPTS = {x["code"]: {"course": c, "unit": u, "name": x["name"], "standards": x["standards"]}
            for c, us in CATALOG["courses"].items() for u, d in us.items() for x in d["concepts"]}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def jdump(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def jload(p: Path, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def png_size(p: Path):
    with open(p, "rb") as f:
        head = f.read(24)
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", head[16:24])
    return None


def image_tokens(w, h):                             # 공식 문서: 32px 패치, ×1.2 (gpt-6 계열 기준)
    return int(-(-((-(-w // 32)) * (-(-h // 32))) * 12 // 10))


# ---------------------------------------------------------------------------------------------
# 프롬프트와 출력 형식
# ---------------------------------------------------------------------------------------------
def catalog_text():
    lines = []
    for c, us in CATALOG["courses"].items():
        lines.append(f"## {c}")
        for u, d in us.items():
            lines.append(f"- 단원 {u} ({d['unitName']})")
            for x in d["concepts"]:
                lines.append(f"  - {x['code']} {x['name']}")
    return "\n".join(lines)


SYSTEM = f"""너는 고등학교 수학 기출 문항의 교육과정 분류 보조다. 결과는 사람이 검수하기 전의 후보(CANDIDATE)다.

입력: 문제 이미지(PROMPT)와 출처 정보, 수집 단계의 분류 힌트(틀릴 수 있음), 정답표의 정답.
할 일: 이미지를 직접 읽고 아래 2022 개정 서비스 개념 목록에서만 고른다.

규칙
1. 이미지에서 실제로 읽은 내용만 근거로 쓴다. 이미지가 잘렸거나 그림·글자가 읽히지 않으면 readable=false로 하고 이유를 쓴다. 읽은 척하지 않는다.
2. 수집 힌트(hintUnitCode, hintConceptCodes)는 참고만 한다. 문제 내용과 다르면 내용을 따르고 hintDisagrees=true.
3. primaryConcept: 답을 구하는 데 핵심인 개념 1개. supportingConcepts: 함께 꼭 쓰이는 개념 0~3개. 식에 잠깐 등장하는 기초 계산(인수분해 등)은 넣지 않는다.
4. solutionPaths: 올바른 풀이 경로 1~3개. 경로마다 그 경로로 풀기 위해 필요한 개념 집합(requiredConcepts). 서로 다른 경로의 개념을 합치지 않는다.
   requiredCompleteness: 필수 개념을 다 확인했으면 COMPLETE, 일부만이면 PARTIAL, 확신 없으면 UNKNOWN. 분류에 자신 있다고 COMPLETE로 하지 않는다.
5. 2022 서비스 개념 목록에 대응이 없으면(예: 현재 교육과정에 없는 내용) course=OUT_OF_SCOPE, 개념은 비우고 이유를 쓴다. 가장 가까운 것을 억지로 고르지 않는다.
6. 구별: 도함수 f'로 f를 구함 = 부정적분(CAL1-INT-001) / 정적분 값·성질 = INT-002 / 넓이 = INT-003 / 위치·속도·움직인 거리 = INT-004.
   극값 = CAL1-DIFF-006 / 구간의 최대·최소 = DIFF-007 / 실근 개수·부등식 = DIFF-008.
7. difficultyEstimate는 AI 추정(EASY/MEDIUM/HARD)이다. 정답률을 지어내지 않는다.
8. problemSummary는 문제가 무엇을 주고 무엇을 묻는지 1~2문장(수식은 $...$). 전사가 아니라 요약이다.
9. evidence는 이미지에서 본 식·조건·묻는 것을 짧게 적는다(왜 그 주개념인지).

서비스 개념 목록 (이 코드만 쓴다)
{catalog_text()}
"""

UNIT_ENUM = list(UNITS) + [None]
CODE_ENUM = list(CONCEPTS)
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["readable", "notReadableReason", "problemSummary", "course", "unitCode", "primaryConcept",
                 "supportingConcepts", "solutionPaths", "requiredCompleteness", "difficultyEstimate",
                 "evidence", "hintDisagrees", "outOfScopeReason"],
    "properties": {
        "readable": {"type": "boolean"},
        "notReadableReason": {"type": ["string", "null"]},
        "problemSummary": {"type": "string"},
        "course": {"type": "string", "enum": COURSES + ["OUT_OF_SCOPE"]},
        "unitCode": {"type": ["string", "null"], "enum": UNIT_ENUM},
        "primaryConcept": {"type": ["string", "null"], "enum": CODE_ENUM + [None]},
        "supportingConcepts": {"type": "array", "items": {"type": "string", "enum": CODE_ENUM}},
        "solutionPaths": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["description", "requiredConcepts"],
            "properties": {"description": {"type": "string"},
                           "requiredConcepts": {"type": "array", "items": {"type": "string", "enum": CODE_ENUM}}}}},
        "requiredCompleteness": {"type": "string", "enum": ["COMPLETE", "PARTIAL", "UNKNOWN"]},
        "difficultyEstimate": {"type": "string", "enum": ["EASY", "MEDIUM", "HARD"]},
        "evidence": {"type": "string"},
        "hintDisagrees": {"type": "boolean"},
        "outOfScopeReason": {"type": ["string", "null"]},
    },
}


def fingerprint(q, assets):
    payload = hashlib.sha256(json.dumps(q, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    key = json.dumps([q["sourceKey"], q.get("version"), payload, [a["sha256"] for a in assets], MODEL,
                      PROMPT_VERSION, SCHEMA_VERSION, CATALOG["version"], POLICY], ensure_ascii=False)
    return hashlib.sha256(key.encode()).hexdigest()[:24]


def user_text(q):
    s = q.get("sourceMetadata", {})
    return json.dumps({
        "sourceKey": q["sourceKey"], "exam": s.get("exam"), "section": s.get("section"), "number": s.get("number"),
        "points": s.get("points"), "originalCurriculum": s.get("curriculum"), "format": q.get("format"),
        "correctAnswer": q.get("correctAnswer"),
        "hintUnitCode": q.get("unitCode"), "hintConceptCodes": q.get("conceptCodes") or [],
    }, ensure_ascii=False)


def request_body(item):
    content = [{"type": "input_text", "text": "문제 정보: " + item["userText"]}]
    for a in item["assets"]:
        b64 = base64.b64encode((BANK / item["group"] / a["file"]).read_bytes()).decode()
        mime = "image/png" if a["file"].lower().endswith(".png") else "image/jpeg"
        content.append({"type": "input_image", "image_url": f"data:{mime};base64,{b64}"})
    body = {"model": MODEL, "instructions": SYSTEM, "input": [{"role": "user", "content": content}],
            "text": {"format": {"type": "json_schema", "name": "question_classification", "schema": SCHEMA, "strict": True}},
            "max_output_tokens": MAX_OUT, "store": False}
    if EFFORT and not STATE().get("noReasoning"):
        body["reasoning"] = {"effort": EFFORT}
    return body


# ---------------------------------------------------------------------------------------------
# 상태
# ---------------------------------------------------------------------------------------------
_state = None


def STATE():
    global _state
    if _state is None:
        _state = jload(OUT / "state.json", {"batches": {}, "spentUSD": 0.0, "pilot": None, "noReasoning": False})
    return _state


def save_state():
    """다른 창에서 동시에 실행해도 서로의 배치 기록을 지우지 않게, 저장 전에 파일의 배치 목록을 합친다."""
    disk = jload(OUT / "state.json", {"batches": {}})
    for bid, b in disk.get("batches", {}).items():
        if bid not in STATE()["batches"]:
            STATE()["batches"][bid] = b
        elif b.get("ingested") and not STATE()["batches"][bid].get("ingested"):
            STATE()["batches"][bid] = b
    jdump(OUT / "state.json", STATE())


def manifest():
    p = OUT / "run_manifest.jsonl"
    if not p.exists():
        sys.exit("먼저 prepare를 실행하세요.")
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def results():
    p = OUT / "results.jsonl"                       # fingerprint → 검증된 결과 (덧붙이기만 함)
    out = {}
    if p.exists():
        for l in p.read_text(encoding="utf-8").splitlines():
            if l.strip():
                r = json.loads(l)
                out[r["fingerprint"]] = r
    return out


def append_result(r):
    with open(OUT / "results.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------------------------
# prepare
# ---------------------------------------------------------------------------------------------
def cmd_prepare(a):
    items, problems = [], []
    seen = set()
    for g, fname in GROUPS.items():
        p = BANK / g / fname
        if not p.exists():
            sys.exit(f"{p} 가 없습니다.")
        arr = json.loads(p.read_text(encoding="utf-8"))
        arr = arr if isinstance(arr, list) else arr.get("questions", [])
        latest = {}
        for q in arr:                               # sourceKey별 최신 버전만
            k = q["sourceKey"]
            if k not in latest or (q.get("version") or 0) > (latest[k].get("version") or 0):
                latest[k] = q
        for q in latest.values():
            if q["sourceKey"] in seen:
                problems.append(f"중복 sourceKey {q['sourceKey']} ({g})")
                continue
            seen.add(q["sourceKey"])
            assets = [x for x in q.get("assets", []) if x.get("role") == "PROMPT"]
            status, reason, tokens = "PENDING", None, 0
            if not assets:
                status, reason = "NEEDS_INPUT", "PROMPT 이미지 없음"
            for x in assets:
                f = BANK / g / x["file"]
                if not f.exists():
                    status, reason = "NEEDS_INPUT", f"이미지 파일 없음: {x['file']}"
                    break
                if a.verify and sha256_file(f) != x["sha256"]:
                    status, reason = "NEEDS_INPUT", f"이미지 해시 불일치: {x['file']}"
                    break
                wh = png_size(f)
                tokens += image_tokens(*wh) if wh else 1200
            items.append({"sourceKey": q["sourceKey"], "version": q.get("version"), "group": g,
                          "course": UNITS.get(q.get("unitCode") or "", (None,))[0], "hintUnit": q.get("unitCode"),
                          "hintConcepts": q.get("conceptCodes") or [], "correctRate": q.get("correctRate"),
                          "assets": [{"file": x["file"], "sha256": x["sha256"]} for x in assets],
                          "imageTokens": tokens, "userText": user_text(q), "fingerprint": fingerprint(q, assets),
                          "prepStatus": status, "prepReason": reason})
    OUT.mkdir(exist_ok=True)
    with open(OUT / "run_manifest.jsonl", "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    ok = [i for i in items if i["prepStatus"] == "PENDING"]
    sys_tok = len(SYSTEM) // 2                       # 한글 위주: 대략 2자당 1토큰
    est = estimate(ok, sys_tok, out_tok=900)
    log(f"실행 목록 {len(items)}문항 (문제 파일 기준 최신 버전) · 이미지 준비됨 {len(ok)} · 이미지 문제 {len(items) - len(ok)}")
    for g in GROUPS:
        log(f"  {g}: {sum(i['group'] == g for i in items)}")
    for p in problems[:10]:
        log("  주의:", p)
    bad = [i for i in items if i["prepStatus"] != "PENDING"]
    for i in bad[:5]:
        log("  이미지 문제 예:", i["sourceKey"], i["prepReason"])
    log(f"이미지 토큰 평균 {sum(i['imageTokens'] for i in ok) / max(1, len(ok)):.0f} · 시스템 프롬프트 약 {sys_tok} 토큰(캐시)")
    log(f"예상 비용 (모델 {MODEL}, 배치, 출력 900토큰 가정): 약 ${est:.2f}  ← pilot으로 실제 값 확인")


def estimate(items, sys_tok, out_tok):
    tin = sum(i["imageTokens"] + 250 for i in items)
    return BATCH_FACTOR * (tin * PRICE["in"] + len(items) * sys_tok * PRICE["cached"] + len(items) * out_tok * PRICE["out"]) / 1e6


# ---------------------------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------------------------
def key():
    k = os.environ.get("OPENAI_API_KEY", "").strip()
    if not k:
        sys.exit("OPENAI_API_KEY 환경 변수가 없습니다. run.sh로 실행하거나 export 하세요.")
    return k


def http(method, path, body=None, raw=None, ctype="application/json", timeout=300):
    url = BASE + path
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Authorization": f"Bearer {key()}", "Content-Type": ctype})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                b = r.read()
                return json.loads(b) if r.headers.get_content_type() == "application/json" else b
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "replace")
            if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {e.code} {path}: {msg[:600]}")
        except urllib.error.URLError as e:
            if attempt < 4:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"접속 실패 {path}: {e}")


def upload(path: Path):
    bnd = uuid.uuid4().hex
    head = (f"--{bnd}\r\nContent-Disposition: form-data; name=\"purpose\"\r\n\r\nbatch\r\n"
            f"--{bnd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\n"
            f"Content-Type: application/jsonl\r\n\r\n").encode()
    raw = head + path.read_bytes() + f"\r\n--{bnd}--\r\n".encode()
    return http("POST", "/files", raw=raw, ctype=f"multipart/form-data; boundary={bnd}", timeout=1800)["id"]


# ---------------------------------------------------------------------------------------------
# 응답 검사
# ---------------------------------------------------------------------------------------------
def usage_cost(u, batch):
    if not u:
        return 0.0, {}
    tin = u.get("input_tokens", 0)
    cached = (u.get("input_tokens_details") or {}).get("cached_tokens", 0)
    tout = u.get("output_tokens", 0)
    cost = ((tin - cached) * PRICE["in"] + cached * PRICE["cached"] + tout * PRICE["out"]) / 1e6
    return cost * (BATCH_FACTOR if batch else 1), {"input": tin, "cached": cached, "output": tout,
                                                   "reasoning": (u.get("output_tokens_details") or {}).get("reasoning_tokens", 0)}


def output_text(resp):
    for o in resp.get("output", []) or []:
        for c in o.get("content", []) or []:
            if c.get("type") == "refusal":
                return None, "REFUSAL: " + c.get("refusal", "")
            if c.get("type") == "output_text":
                return c.get("text", ""), None
    return None, "출력 없음"


def check(item, resp, batch):
    """응답 1건 → 결과 레코드 (finalStatus 포함)."""
    cost, use = usage_cost(resp.get("usage"), batch)
    rec = {"sourceKey": item["sourceKey"], "version": item["version"], "group": item["group"],
           "fingerprint": item["fingerprint"], "model": resp.get("model", MODEL), "promptVersion": PROMPT_VERSION,
           "schemaVersion": SCHEMA_VERSION, "catalogVersion": CATALOG["version"], "usage": use, "costUSD": round(cost, 6),
           "batch": batch, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "reviewReasons": [], "output": None}
    if resp.get("status") == "incomplete":
        rec.update(finalStatus="FAILED", error=f"출력 잘림: {(resp.get('incomplete_details') or {}).get('reason')}")
        return rec
    text, err = output_text(resp)
    if err:
        rec.update(finalStatus="FAILED", error=err)
        return rec
    try:
        o = json.loads(text)
    except Exception as ex:
        rec.update(finalStatus="FAILED", error=f"JSON 아님: {ex}")
        return rec
    errs = validate(o)
    if errs:
        rec.update(finalStatus="FAILED", error="; ".join(errs), output=o)
        return rec
    rec["output"] = o
    rr = rec["reviewReasons"]
    if not o["readable"]:
        rec["finalStatus"] = "NEEDS_INPUT"
        rr.append("NOT_READABLE: " + (o.get("notReadableReason") or ""))
        return rec
    if o["course"] == "OUT_OF_SCOPE":
        rec["finalStatus"] = "OUT_OF_SCOPE"
        rr.append("OUT_OF_SCOPE: " + (o.get("outOfScopeReason") or ""))
        return rec
    rec["finalStatus"] = "READY_FOR_REVIEW"
    rec["reviewReasons"] = review_reasons(item, o)
    return rec


def review_reasons(item, o):
    """사람이 먼저 볼 이유. 수집 힌트와 '실제로' 다를 때만 (AI 주개념이 힌트 개념 목록에 있으면 같은 것으로 봄)."""
    rr = []
    if item["hintUnit"] and item["hintUnit"] != o["unitCode"]:
        rr.append(f"UNIT_DIFFERS: 수집 단원 {item['hintUnit']} → AI {o['unitCode']} ({o['primaryConcept']})")
    elif item["hintConcepts"] and o["primaryConcept"] not in item["hintConcepts"]:
        rr.append(f"CONCEPT_DIFFERS: 수집 개념 {item['hintConcepts']} → AI {o['primaryConcept']}")
    if item["course"] and item["course"] != o["course"]:
        rr.append(f"COURSE_DIFFERS: 수집 {item['course']} → AI {o['course']} (2022 개정에서 과목이 옮겨진 내용일 수 있음)")
    if o["requiredCompleteness"] != "COMPLETE":
        rr.append(f"REQUIRED_{o['requiredCompleteness']}")
    return rr


def validate(o):
    e = []
    if not o["readable"] or o["course"] == "OUT_OF_SCOPE":
        return e
    p = o["primaryConcept"]
    if p not in CONCEPTS:
        e.append(f"주개념 코드 없음 {p}")
        return e
    if o["unitCode"] != CONCEPTS[p]["unit"]:
        e.append(f"단원 {o['unitCode']} ≠ 주개념의 단원 {CONCEPTS[p]['unit']}")
    if o["course"] != CONCEPTS[p]["course"]:
        e.append(f"과목 {o['course']} ≠ 주개념의 과목 {CONCEPTS[p]['course']}")
    if p in o["supportingConcepts"]:
        e.append("주개념이 보조 개념에도 있음")
    if len(o["supportingConcepts"]) > 3:
        e.append("보조 개념 3개 초과")
    if not o["solutionPaths"] or len(o["solutionPaths"]) > 3:
        e.append("풀이 경로는 1~3개")
    if any(not sp["requiredConcepts"] for sp in o["solutionPaths"]):
        e.append("필수 개념이 빈 풀이 경로")
    return e


# ---------------------------------------------------------------------------------------------
# pilot (실시간 소수 호출)
# ---------------------------------------------------------------------------------------------
def pick_pilot(items, n):
    random.seed(13)
    by = {}
    for i in items:
        by.setdefault((i["group"], i["course"]), []).append(i)
    pick = []
    for k in sorted(by, key=str):                   # 과목·묶음마다 최소 1개 (보류 4건 포함)
        pick.append(random.choice(by[k]))
    rest = [i for i in items if i not in pick]
    random.shuffle(rest)
    return (pick + rest)[:max(n, len(pick))]


def call_sync(item):
    body = request_body(item)
    try:
        return http("POST", "/responses", body)
    except RuntimeError as ex:
        if "reasoning" in str(ex) and "reasoning" in body:
            log("이 모델은 reasoning 설정을 받지 않아 빼고 다시 보냅니다.")
            STATE()["noReasoning"] = True
            save_state()
            return http("POST", "/responses", request_body(item))
        raise


def cmd_pilot(a):
    items = [i for i in manifest() if i["prepStatus"] == "PENDING"]
    done = results()
    pick = [i for i in pick_pilot(items, a.n) if i["fingerprint"] not in done]
    log(f"대표 {len(pick)}문항 실시간 호출 (모델 {MODEL})")
    recs = []
    for k, it in enumerate(pick, 1):
        try:
            resp = call_sync(it)
            rec = check(it, resp, batch=False)
        except RuntimeError as ex:
            rec = {"sourceKey": it["sourceKey"], "fingerprint": it["fingerprint"], "finalStatus": "FAILED",
                   "error": str(ex)[:500], "costUSD": 0.0, "usage": {}, "batch": False}
            log(f"  [{k}] {it['sourceKey']} 호출 실패: {str(ex)[:200]}")
            if k == 1:
                sys.exit("첫 호출부터 실패했습니다. 키·모델 이름·결제를 확인하세요.")
        STATE()["spentUSD"] += rec.get("costUSD", 0.0)
        if rec["finalStatus"] != "FAILED":
            append_result(rec)
        recs.append(rec)
        o = rec.get("output") or {}
        log(f"  [{k}/{len(pick)}] {it['sourceKey']} → {rec['finalStatus']} {o.get('primaryConcept')} "
            f"({o.get('difficultyEstimate')}) 출력 {rec['usage'].get('output', 0)}토큰 ${rec['costUSD']:.4f}")
    ok = [r for r in recs if r.get("usage")]
    if ok:
        avg_in = sum(r["usage"]["input"] - r["usage"]["cached"] for r in ok) / len(ok)
        avg_c = sum(r["usage"]["cached"] for r in ok) / len(ok)
        avg_out = sum(r["usage"]["output"] for r in ok) / len(ok)
        per = BATCH_FACTOR * (avg_in * PRICE["in"] + avg_c * PRICE["cached"] + avg_out * PRICE["out"]) / 1e6
        remain = len([i for i in items if i["fingerprint"] not in results()])
        STATE()["pilot"] = {"n": len(ok), "avgIn": avg_in, "avgCached": avg_c, "avgOut": avg_out, "perItemBatchUSD": per}
        log(f"평균 입력 {avg_in:.0f} · 캐시 {avg_c:.0f} · 출력 {avg_out:.0f}(추론 포함) 토큰")
        log(f"배치 1건당 약 ${per:.4f} → 남은 {remain}문항 약 ${per * remain:.2f} (지금까지 쓴 돈 ${STATE()['spentUSD']:.2f})")
    fails = [r for r in recs if r["finalStatus"] == "FAILED"]
    for r in fails[:5]:
        log("  실패:", r["sourceKey"], r.get("error", "")[:200])
    save_state()


# ---------------------------------------------------------------------------------------------
# submit / retry / status
# ---------------------------------------------------------------------------------------------
def todo(include_failed=True):
    done = results()
    inflight = {fp for b in STATE()["batches"].values() if b["status"] not in ("completed", "failed", "expired", "cancelled")
                for fp in b["fingerprints"]}
    return [i for i in manifest() if i["prepStatus"] == "PENDING" and i["fingerprint"] not in done
            and i["fingerprint"] not in inflight]


def cmd_submit(a):
    items = todo()
    if not items:
        log("제출할 문항이 없습니다.")
        return
    pil = STATE().get("pilot")
    if not pil and not a.force:
        sys.exit("pilot을 먼저 실행해 실제 비용을 확인하세요 (--force로 건너뛸 수 있음).")
    per = pil["perItemBatchUSD"] if pil else estimate(items[:1], len(SYSTEM) // 2, 900)
    projected = per * len(items) * 1.15             # 15% 여유
    spent = STATE()["spentUSD"]
    log(f"제출 대상 {len(items)}문항 · 예상 ${projected:.2f} (+15% 여유 포함) · 지금까지 ${spent:.2f} · 상한 ${a.cap:.2f}")
    if spent + projected > a.cap:
        n = max(0, int((a.cap - spent) / (per * 1.15)))
        if n == 0:
            sys.exit("상한 안에서 보낼 수 있는 문항이 없습니다.")
        log(f"상한 때문에 {n}문항만 보냅니다. 나머지는 PENDING으로 남습니다.")
        items = items[:n]
    if getattr(a, "max_items", 0) and len(items) > a.max_items:
        log(f"이번에는 {a.max_items}문항만 보냅니다 (배치 하나 크기 제한).")
        items = items[:a.max_items]
    chunk, size, k = [], 0, 0
    lines = []
    for it in items:
        line = json.dumps({"custom_id": it["fingerprint"], "method": "POST", "url": "/v1/responses",
                           "body": request_body(it)}, ensure_ascii=False) + "\n"
        b = len(line.encode())
        if chunk and size + b > CHUNK_BYTES:
            lines.append(chunk)
            chunk, size = [], 0
        chunk.append((it, line))
        size += b
    if chunk:
        lines.append(chunk)
    for chunk in lines:
        k += 1
        f = OUT / "batch_in" / f"in_{time.strftime('%m%d_%H%M%S')}_{k}.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("".join(l for _, l in chunk), encoding="utf-8")
        log(f"  묶음 {k}: {len(chunk)}문항 {f.stat().st_size / 1e6:.0f}MB 올리는 중")
        fid = upload(f)
        b = http("POST", "/batches", {"input_file_id": fid, "endpoint": "/v1/responses", "completion_window": "24h",
                                      "metadata": {"job": PROMPT_VERSION}})
        STATE()["batches"][b["id"]] = {"status": b.get("status", "validating"), "inputFile": fid, "local": f.name,
                                       "fingerprints": [it["fingerprint"] for it, _ in chunk], "submittedAt": time.time()}
        save_state()
        f.unlink()                                  # 이미지가 든 큰 파일은 지움 (다시 만들 수 있음)
        log(f"  제출 {b['id']}")
    log("제출 끝. 보통 수십 분~몇 시간 걸립니다. `status`로 확인하세요.")


def cmd_status(a):
    man = {i["fingerprint"]: i for i in manifest()}
    done = results()
    for bid, b in list(STATE()["batches"].items()):
        if b["status"] in ("completed", "failed", "expired", "cancelled") and b.get("ingested"):
            continue
        info = http("GET", f"/batches/{bid}")
        b["status"] = info.get("status")
        c = info.get("request_counts") or {}
        log(f"{bid}: {b['status']} (완료 {c.get('completed', 0)} · 실패 {c.get('failed', 0)} / {c.get('total', len(b['fingerprints']))})")
        if b["status"] == "failed":
            errs = (info.get("errors") or {}).get("data") or []
            b["errors"] = errs
            b["ingested"] = True                    # 통째로 거절된 배치: 문항은 다시 보낼 대상으로 돌아감
            for e in errs[:3]:
                log(f"  거절 이유: {e.get('code')} {e.get('message')}")
            log(f"  이 배치의 {len(b['fingerprints'])}문항은 돈이 들지 않았고, 다시 보낼 대상으로 돌아갑니다.")
        if b["status"] in ("completed", "expired", "cancelled") and not b.get("ingested"):
            n_ok = n_bad = 0
            for fkey in ("output_file_id", "error_file_id"):
                fid = info.get(fkey)
                if not fid:
                    continue
                raw = http("GET", f"/files/{fid}/content", timeout=1800)
                raw = raw.decode() if isinstance(raw, bytes) else json.dumps(raw)
                for line in raw.splitlines():
                    if not line.strip():
                        continue
                    r = json.loads(line)
                    it = man.get(r.get("custom_id"))
                    if not it or it["fingerprint"] in done:
                        continue
                    resp = (r.get("response") or {})
                    if r.get("error") or resp.get("status_code") != 200:
                        err = r.get("error") or (resp.get("body") or {}).get("error")
                        bad = {"sourceKey": it["sourceKey"], "fingerprint": it["fingerprint"], "finalStatus": "FAILED",
                               "error": json.dumps(err, ensure_ascii=False)[:500], "batch": True, "costUSD": 0.0}
                        with open(OUT / "failures.jsonl", "a", encoding="utf-8") as f:
                            f.write(json.dumps(bad, ensure_ascii=False) + "\n")
                        n_bad += 1
                        continue
                    rec = check(it, resp["body"], batch=True)
                    STATE()["spentUSD"] += rec["costUSD"]
                    if rec["finalStatus"] == "FAILED":
                        with open(OUT / "failures.jsonl", "a", encoding="utf-8") as f:
                            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        n_bad += 1
                    else:
                        append_result(rec)
                        done[rec["fingerprint"]] = rec
                        n_ok += 1
            b["ingested"] = True
            log(f"  가져옴: 성공 {n_ok} · 실패 {n_bad} (실패는 retry로 다시)")
        save_state()
    left = len(todo())
    log(f"검증된 결과 {len(results())} · 아직 결과 없는 문항 {left} · 쓴 돈 ${STATE()['spentUSD']:.2f}")


def cmd_retry(a):
    a.force = True
    cmd_submit(a)


def cmd_cancel(a):
    """마지막 몇 문항에서 오래 멈춘 배치를 취소. 이미 끝난 문항 결과는 취소 후에도 받아 올 수 있고(status/auto가 가져옴),
    끝나지 않은 문항만 다시 보낼 대상으로 돌아간다. 끝나지 않은 문항에는 요금이 붙지 않는다."""
    b = STATE()["batches"].get(a.batch_id)
    if not b:
        sys.exit(f"기록에 없는 배치입니다: {a.batch_id}")
    info = http("POST", f"/batches/{a.batch_id}/cancel", {})
    log(f"{a.batch_id}: 취소 요청 → {info.get('status')}. 몇 분 뒤 cancelled가 되면 끝난 문항 결과를 자동으로 가져옵니다.")


def inflight():
    return [bid for bid, b in STATE()["batches"].items() if b["status"] not in ("completed", "failed", "expired", "cancelled")]


def cmd_auto(a):
    """한 번에 배치 하나(max_items문항)만 올리고, 끝나면 결과를 가져와 다음 배치를 올린다. 다 끝나거나 상한에 닿으면 멈춤.
    배치가 통째로 거절되면(대기열 토큰 한도 등) 크기를 반으로 줄여 다시 시도."""
    a.force = True
    cmd_status(a)                                   # 이전 배치 결과·거절 이유부터 정리
    fails = 0
    while True:
        if inflight():
            cmd_status(a)
            if inflight():
                time.sleep(a.every)
                continue
            last = STATE()["batches"][list(STATE()["batches"])[-1]]
            if last["status"] == "failed":
                fails += 1
                if fails >= 4:
                    sys.exit("배치가 4번 연속 거절되었습니다. 위 거절 이유를 알려 주세요.")
                a.max_items = max(a.min_items, min(a.max_items, len(last["fingerprints"])) // 2)
                log(f"거절되어 배치 크기를 {a.max_items}문항으로 줄여 다시 보냅니다.")
            else:
                fails = 0
        left = todo()
        if not left:
            log("모든 문항을 보냈고 결과도 다 받았습니다. 이제 `./run.sh report`를 실행하세요.")
            return
        try:
            cmd_submit(a)
        except SystemExit as ex:
            log(str(ex))
            return
        time.sleep(a.every)


# ---------------------------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------------------------
def cmd_report(a):
    man = manifest()
    res = results()
    fails = {}
    if (OUT / "failures.jsonl").exists():
        for l in (OUT / "failures.jsonl").read_text(encoding="utf-8").splitlines():
            if l.strip():
                r = json.loads(l)
                fails[r["fingerprint"]] = r
    rows, props, queue = [], [], []
    counts = {s: 0 for s in FINAL}
    cost = {"pilotUSD": 0.0, "batchUSD": 0.0}
    for it in man:
        r = res.get(it["fingerprint"])
        if it["prepStatus"] == "NEEDS_INPUT":
            st, reasons = "NEEDS_INPUT", [it["prepReason"]]
        elif r:
            st, reasons = r["finalStatus"], r["reviewReasons"]
            if st == "READY_FOR_REVIEW":
                reasons = review_reasons(it, r["output"])   # 판정 규칙이 바뀌어도 API 다시 안 부르고 반영
            cost["batchUSD" if r.get("batch") else "pilotUSD"] += r.get("costUSD", 0.0)
        elif it["fingerprint"] in fails:
            st, reasons = "FAILED", [fails[it["fingerprint"]].get("error", "")]
        else:
            st, reasons = "PENDING", []
        counts[st] += 1
        o = (r or {}).get("output") or {}
        row = {"sourceKey": it["sourceKey"], "version": it["version"], "group": it["group"], "finalStatus": st,
               "stageStatus": "CLASSIFIED" if r else "NOT_CLASSIFIED", "transcription": "NOT_DONE", "answerCheck": "NOT_CHECKED",
               "mappingStatus": "CANDIDATE" if st == "READY_FOR_REVIEW" else None,
               "course": o.get("course"), "unitCode": o.get("unitCode"), "primaryConcept": o.get("primaryConcept"),
               "supportingConcepts": o.get("supportingConcepts"), "solutionPaths": o.get("solutionPaths"),
               "requiredCompleteness": o.get("requiredCompleteness"),
               "standards": sorted({s for c in [o.get("primaryConcept")] + (o.get("supportingConcepts") or []) if c in CONCEPTS
                                    for s in CONCEPTS[c]["standards"]}),
               "aiDifficultyEstimate": ({"value": o["difficultyEstimate"], "by": (r or {}).get("model"), "promptVersion": PROMPT_VERSION}
                                        if o.get("difficultyEstimate") else None),
               "correctRate": it["correctRate"], "problemSummary": o.get("problemSummary"), "evidence": o.get("evidence"),
               "hint": {"unitCode": it["hintUnit"], "conceptCodes": it["hintConcepts"]}, "reviewReasons": reasons,
               "fingerprint": it["fingerprint"], "model": (r or {}).get("model"), "usage": (r or {}).get("usage")}
        rows.append(row)
        if st == "READY_FOR_REVIEW":
            a0 = it["assets"][0]
            ev = {"assetFile": a0["file"], "assetSha256": a0["sha256"], "description": o.get("evidence") or o.get("problemSummary")}
            concepts = [{"conceptCode": o["primaryConcept"], "role": "PRIMARY", "rankingScore": 0.9, "evidence": ev}]
            concepts += [{"conceptCode": c, "role": "SUPPORTING", "rankingScore": round(0.6 - 0.1 * k, 2), "evidence": ev}
                         for k, c in enumerate(o["supportingConcepts"][:3])]
            props.append({"sourceKey": it["sourceKey"], "version": it["version"],
                          "proposal": {"datasetVersion": "SET_FROM_MAPPER_JOB", "policyVersion": POLICY, "concepts": concepts},
                          "learningScope": {"solutionPaths": o["solutionPaths"], "completeness": o["requiredCompleteness"],
                                            "version": SCHEMA_VERSION},
                          "note": "rankingScore는 상대 순위일 뿐 정확도가 아님. datasetVersion은 매퍼 작업에서 채움."})
        if st != "READY_FOR_REVIEW" or reasons:
            queue.append({"sourceKey": it["sourceKey"], "version": it["version"], "finalStatus": st,
                          "reasons": " | ".join(reasons), "aiConcept": o.get("primaryConcept") or "",
                          "hintConcepts": " ".join(it["hintConcepts"]), "summary": o.get("problemSummary") or ""})
    with open(OUT / "classification_results.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(OUT / "mapping_proposals.jsonl", "w", encoding="utf-8") as f:
        for p in props:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    with open(OUT / "review_queue.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["sourceKey", "version", "finalStatus", "reasons", "aiConcept", "hintConcepts", "summary"])
        w.writeheader()
        w.writerows(queue)
    by_course = {}
    for r in rows:
        if r["course"]:
            d = by_course.setdefault(r["course"], {"n": 0, "EASY": 0, "MEDIUM": 0, "HARD": 0})
            d["n"] += 1
            if r["aiDifficultyEstimate"]:
                d[r["aiDifficultyEstimate"]["value"]] += 1
    hint_diff = {k: sum(any(x.startswith(k) for x in r["reviewReasons"]) for r in rows)
                 for k in ("UNIT_DIFFERS", "CONCEPT_DIFFERS", "COURSE_DIFFERS")}
    summary = {"createdAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "model": MODEL, "promptVersion": PROMPT_VERSION,
               "targets": len(man), "finalStatus": counts, "sumCheck": sum(counts.values()) == len(man),
               "byCourseAI": by_course, "hintDiffers": hint_diff,
               "requiredCompleteness": {k: sum(r["requiredCompleteness"] == k for r in rows) for k in ("COMPLETE", "PARTIAL", "UNKNOWN")},
               "costUSD": {k: round(v, 4) for k, v in cost.items()}, "spentUSD(state)": round(STATE()["spentUSD"], 4),
               "notDone": ["원문 전사(transcriptions.jsonl)는 이번 실행 범위가 아님", "정답 독립 검수 NOT_CHECKED",
                           "정확도는 사람이 확정한 라벨과 비교해야 측정 가능 (미측정)"]}
    jdump(OUT / "classification_summary.json", summary)
    log(json.dumps(summary, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("prepare")
    p.add_argument("--no-verify", dest="verify", action="store_false", help="이미지 해시 확인 생략")
    p = sp.add_parser("pilot")
    p.add_argument("--n", type=int, default=30)
    for name in ("submit", "retry"):
        p = sp.add_parser(name)
        p.add_argument("--cap", type=float, required=True, help="전체 비용 상한 (USD, 지금까지 쓴 돈 포함)")
        p.add_argument("--force", action="store_true")
        p.add_argument("--max-items", type=int, default=0, help="배치 하나에 넣을 최대 문항 수")
    p = sp.add_parser("auto")
    p.add_argument("--cap", type=float, required=True)
    p.add_argument("--max-items", type=int, default=400)
    p.add_argument("--every", type=int, default=60, help="확인 간격(초)")
    p.add_argument("--min-items", type=int, default=25)
    p = sp.add_parser("cancel")
    p.add_argument("batch_id")
    sp.add_parser("status")
    sp.add_parser("report")
    a = ap.parse_args()
    {"prepare": cmd_prepare, "pilot": cmd_pilot, "submit": cmd_submit, "retry": cmd_retry, "auto": cmd_auto, "cancel": cmd_cancel,
     "status": cmd_status, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    main()
