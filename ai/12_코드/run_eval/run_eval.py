"""v0.4 평가 실행기 — API 키만 있으면 기준 세트 14건 + 변형 시험 86건을 돌리고 분석까지 한다 (10/24)

순서 (사례 하나마다)
  1. 입력 전사 JSON 읽기 (reference_set/inputs/R##.json, variant_tests/cases/*.json)
  2. 오답 정리 사례(V9)는 final_select로 최종 풀이를 고르고 eval_role을 붙임 → ASK면 needs_confirm
  3. prompt_eval_v0.4.md의 [System]/[User]에 개념 목록·평가 요소표·정답·전사 JSON을 채움
  4. Messages API 호출 (표준 라이브러리 urllib만 사용, 추가 설치 없음)
  5. 응답에서 JSON을 꺼내 03 스키마(v0.4)로 검증 → 실패하면 1회 재시도 (서버 계획과 같음)
  6. 모델 출력 저장 + llm_to_api로 API 응답(02 스키마)까지 변환해 저장
  모두 끝나면 analysis/analyze_v11.py로 분석 → <결과 폴더>/analysis.md

API 키는 환경 변수 ANTHROPIC_API_KEY에서만 읽는다. 코드·파일에 키를 적지 않는다.
  export ANTHROPIC_API_KEY=...   (터미널을 닫으면 사라짐)

사용 (00_최신 폴더에서)
  python3 12_코드/run_eval/run_eval.py --dry-run              # API 없이 프롬프트만 만들어 확인 (토큰 수 추정)
  python3 12_코드/run_eval/run_eval.py --limit 3              # 3건만 실제 호출 (처음에 권장)
  python3 12_코드/run_eval/run_eval.py                        # 전체 100건 × 2회
  옵션: --set reference|variants|all  --runs 2  --model claude-sonnet-5-5  --out <폴더>
        --api-version 2023-06-01  --max-tokens 4000  --sleep 0.5
"""
import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
ROOT = CODE.parent
sys.path.insert(0, str(ROOT / "03_JSON_Schema"))
sys.path.insert(0, str(CODE / "final_select"))
sys.path.insert(0, str(CODE / "line_check"))
sys.path.insert(0, str(CODE / "analysis"))
from llm_to_api import convert, load_decisions, load_names  # noqa: E402
sys.path.insert(0, str(CODE / "pipeline"))
from ai_client import to_strict_schema  # noqa: E402
STRUCTURED = {"on": os.environ.get("AI_STRUCTURED", "1") != "0"}

API_URL = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/") + "/v1/messages"   # 시험용 가짜 서버 주소로 바꿀 수 있음
PROMPT = ROOT / "02_프롬프트" / "prompt_eval_v0.4.md"
SCHEMA = ROOT / "03_JSON_Schema" / "03_llm_eval_output.schema.json"
CONCEPTS = ROOT / "04_개념사전" / "highschool_math_2022.csv"
ELEMENTS = ROOT / "04_개념사전" / "평가요소표_미적분1_v0.json"
UNIT = "미적분Ⅰ"


# ---------------------------------------------------------------------------
# 프롬프트 만들기
# ---------------------------------------------------------------------------
def load_prompt():
    text = PROMPT.read_text(encoding="utf-8")       # --prompt 0.5 면 main()에서 PROMPT를 바꿈
    sys_part = text.split("## [System]", 1)[1].split("## [User]", 1)[0].strip()
    user_part = text.split("## [User]", 1)[1].strip()
    return sys_part, user_part


def concept_list():
    rows = [r for r in csv.DictReader(open(CONCEPTS, encoding="utf-8-sig")) if "-CAL1-" in r["개념코드"]]
    return "\n".join(f"{r['개념코드']} | {r['개념명']}" for r in rows)


def element_table():
    rows = json.loads(ELEMENTS.read_text(encoding="utf-8"))["rows"]
    return "\n".join(f"{r['concept_code']} | {r['concept_name']} | {' ｜ '.join(r['elements'])} | {r.get('allowed_omission', '—')} | "
                     f"{r.get('outside_method', '—')} | {r.get('common_error', '—')}" for r in rows)


def build(sys_t, user_t, case, fixed):
    s = (sys_t.replace("{{concept_list}}", fixed["concepts"]).replace("{{evaluation_elements}}", fixed["elements"])
         .replace("{{course_name}}", UNIT))                # v0.5부터 과정 이름 자리표시자
    u = (user_t.replace("{{type}}", case["type"]).replace("{{unit_name}}", UNIT)
         .replace("{{answer_key}}", case["answer_key"] or "없음")
         .replace("{{transcription_json}}", json.dumps(case["input"], ensure_ascii=False, indent=1)))
    left = re.findall(r"\{\{\w+\}\}", s + u)
    if left:
        raise ValueError(f"채우지 못한 자리표시자 {left}")
    return s, u


# ---------------------------------------------------------------------------
# 사례 목록
# ---------------------------------------------------------------------------
def load_cases(which):
    cases = []
    if which in ("reference", "all"):
        ref = json.loads((CODE / "reference_set" / "reference_14.json").read_text(encoding="utf-8"))["cases"]
        for c in ref:
            f = CODE / "reference_set" / "inputs" / f"{c['id']}.json"
            if not f.exists():          # R07~R14(실제 학생 풀이)는 저장소에 없음 → build_reference.py로 로컬에서 만든다
                print(f"[알림] {c['id']} 입력 없음, 건너뜀 ({c['source']})", file=sys.stderr)
                continue
            cases.append({"id": c["id"], "type": c["type"], "answer_key": c.get("answer_key"),
                          "input": json.loads(f.read_text(encoding="utf-8")), "needs_confirm": False})
    if which in ("variants", "all"):
        exp = json.loads((CODE / "variant_tests" / "expected.json").read_text(encoding="utf-8"))["cases"]
        for cid, e in exp.items():
            tr = json.loads((CODE / "variant_tests" / "cases" / f"{cid}.json").read_text(encoding="utf-8"))
            c = {"id": cid, "type": "PROBLEM_SOLVING", "answer_key": e["answer_key"], "input": tr, "needs_confirm": False}
            if e["variant"] == "V9":                         # 오답 정리 제출 → 최종 풀이 판단 먼저
                import final_select as fs
                dec = fs.select(tr)
                c["input"] = fs.to_eval_input(tr, dec)
                c["needs_confirm"] = any(d["decision"] == "ASK" for d in dec)
                c["decision"] = "ASK" if c["needs_confirm"] else "AUTO"
            cases.append(c)
    return cases


# ---------------------------------------------------------------------------
# API 호출 · 응답 검사
# ---------------------------------------------------------------------------
def call_api(key, args, system, user):
    body = {"model": args.model, "max_tokens": args.max_tokens,
            # 시스템 프롬프트(규칙·개념 목록·평가 요소표)는 100건 모두 같으므로 캐시 → 입력 비용 절감
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user}]}
    if STRUCTURED["on"]:      # 구조화 출력: 스키마에 맞는 JSON만 나오게 (JSON 깨짐 방지, 10/27)
        body["output_config"] = {"format": {"type": "json_schema",
                                            "schema": to_strict_schema(json.loads(SCHEMA.read_text(encoding="utf-8")))}}
    headers = {"Authorization": f"Bearer {key}", "anthropic-version": args.api_version, "content-type": "application/json"}
    if os.environ.get("ANTHROPIC_WORKSPACE_ID"):          # 워크스페이스에 묶지 않은 키면 필수 (없으면 400)
        headers["anthropic-workspace-id"] = os.environ["ANTHROPIC_WORKSPACE_ID"]
    req = urllib.request.Request(API_URL, data=json.dumps(body).encode("utf-8"), method="POST", headers=headers)
    for attempt in range(4):                                   # 429·5xx는 기다렸다 다시
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", "replace")[:300]
            if e.code in (429, 500, 502, 503, 529) and attempt < 3:
                wait = 5 * (attempt + 1)
                print(f"    HTTP {e.code} → {wait}초 뒤 다시 시도", file=sys.stderr)
                time.sleep(wait)
                continue
            if e.code == 400 and "output_config" in body:
                print(f"    구조화 출력 거부 → 일반 모드로 다시 보냄: {msg[:150]}", file=sys.stderr)
                STRUCTURED["on"] = False
                return call_api(key, args, system, user)
            raise RuntimeError(f"HTTP {e.code}: {msg}")
        except urllib.error.URLError as e:
            if attempt < 3:
                time.sleep(5)
                continue
            raise RuntimeError(f"연결 실패: {e.reason}")


def extract_json(text):
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", t, re.S)
    if m:
        t = m.group(1)
    a, b = t.find("{"), t.rfind("}")
    return json.loads(t[a:b + 1])


def make_validator():
    try:
        from jsonschema import Draft202012Validator
        v = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
        return lambda o: [f"{list(e.path)}: {e.message[:120]}" for e in v.iter_errors(o)]
    except ImportError:
        print("[알림] jsonschema가 없어 필수 키만 검사합니다 (python3 -m pip install jsonschema 권장)", file=sys.stderr)
        req = json.loads(SCHEMA.read_text(encoding="utf-8"))["required"]
        return lambda o: [f"필수 키 없음: {k}" for k in req if k not in o]


def run_case(key, args, system, user, validate):
    tries, usage = [], {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    for i in range(2):                                         # 스키마 실패 시 1회 재시도
        resp = call_api(key, args, system, user)
        for k in usage:
            usage[k] += resp.get("usage", {}).get(k, 0) or 0
        text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
        try:
            o = extract_json(text)
            errs = validate(o)
        except Exception as ex:
            o, errs = None, [f"JSON 해석 실패: {ex}"]
        tries.append({"stop_reason": resp.get("stop_reason"), "errors": errs, "text": text if errs else None})
        if not errs:
            return o, tries, usage
    return None, tries, usage


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="v0.4 평가 실행기")
    ap.add_argument("--set", default="all", choices=["reference", "variants", "all"])
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--limit", type=int, default=None, help="앞에서 N건만 (시험용)")
    ap.add_argument("--model", default="claude-sonnet-5-5")
    ap.add_argument("--api-version", default="2023-06-01")
    ap.add_argument("--max-tokens", type=int, default=8000)
    ap.add_argument("--sleep", type=float, default=0.5, help="호출 사이 대기(초)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--dry-run", action="store_true", help="API 없이 프롬프트만 만들기")
    ap.add_argument("--prompt", default="0.5", help="평가 프롬프트 버전 (0.5 기본 — 10/27 비교에서 채택, 0.4 = 이전 검증본)")
    args = ap.parse_args()
    global PROMPT
    PROMPT = ROOT / "02_프롬프트" / f"prompt_eval_v{args.prompt}.md"

    for p in (PROMPT, SCHEMA, CONCEPTS, ELEMENTS):
        if not p.exists():
            sys.exit(f"[오류] 파일이 없습니다: {p}\n  00_최신 폴더 구조가 맞는지 확인하세요.")
    sys_t, user_t = load_prompt()
    fixed = {"concepts": concept_list(), "elements": element_table()}
    cases = load_cases(args.set)[: args.limit]
    out = Path(args.out or ROOT / "12_코드" / "run_eval" / "results" / datetime.now().strftime("%m%d_%H%M"))
    out.mkdir(parents=True, exist_ok=True)

    if args.dry_run:
        pdir = out / "prompts"
        pdir.mkdir(exist_ok=True)
        total_chars = 0
        for c in cases:
            s, u = build(sys_t, user_t, c, fixed)
            total_chars += len(s) + len(u)
            (pdir / f"{c['id']}.txt").write_text(f"### SYSTEM\n{s}\n\n### USER\n{u}\n", encoding="utf-8")
        n = len(cases) * args.runs
        est = total_chars / len(cases) / 1.5 if cases else 0          # 한국어+수식 대략 1.5자/토큰
        print(f"[dry-run] 사례 {len(cases)}건 프롬프트 생성 → {pdir}")
        print(f"  사례당 입력 약 {est:,.0f} 토큰(추정) × {n}회 호출 = 약 {est * n:,.0f} 입력 토큰")
        print(f"  V9 확인 필요(ASK): {[c['id'] for c in cases if c['needs_confirm']]}")
        return

    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        sys.exit("[오류] ANTHROPIC_API_KEY 환경 변수가 없습니다.\n  export ANTHROPIC_API_KEY=... 후 다시 실행하세요. (키를 파일에 적지 마세요)")
    validate = make_validator()
    names = load_names(CONCEPTS)
    d = load_decisions()
    log = {"model": args.model, "prompt": args.prompt, "set": args.set, "runs": args.runs, "started": datetime.now().isoformat(), "usage": {}, "failed": []}
    for run in range(1, args.runs + 1):
        rd = out / f"run{run}"
        (rd / "api").mkdir(parents=True, exist_ok=True)
        meta, usage = {}, {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
        for i, c in enumerate(cases, 1):
            f = rd / f"{c['id']}.json"
            if f.exists():                                     # 중간에 끊겨도 이어서 실행
                print(f"[run{run} {i}/{len(cases)}] {c['id']} 이미 있음, 건너뜀")
                continue
            s, u = build(sys_t, user_t, c, fixed)
            t0 = time.time()
            try:
                o, tries, us = run_case(key, args, s, u, validate)
            except RuntimeError as ex:
                print(f"[run{run} {i}/{len(cases)}] {c['id']} 호출 실패: {ex}", file=sys.stderr)
                log["failed"].append({"run": run, "id": c["id"], "why": str(ex)})
                continue
            for k in usage:
                usage[k] += us[k]
            meta[c["id"]] = {"needs_confirm": c["needs_confirm"], "decision": c.get("decision"), "tries": len(tries),
                             "seconds": round(time.time() - t0, 1)}
            if o is None:
                (rd / f"_invalid_{c['id']}.json").write_text(json.dumps(tries, ensure_ascii=False, indent=1), encoding="utf-8")
                log["failed"].append({"run": run, "id": c["id"], "why": "LLM_OUTPUT_INVALID", "errors": tries[-1]["errors"]})
                print(f"[run{run} {i}/{len(cases)}] {c['id']} 스키마 실패 2회 → LLM_OUTPUT_INVALID")
                continue
            f.write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8")
            api = convert(o, names, {"_tid": None, "_model": args.model, "_evaluator": f"eval-v{args.prompt}", "caseId": c["id"]}, d, c["needs_confirm"])
            (rd / "api" / f"{c['id']}.json").write_text(json.dumps(api, ensure_ascii=False, indent=1), encoding="utf-8")
            ev = api.get("evaluation") or {}
            print(f"[run{run} {i}/{len(cases)}] {c['id']} → {ev.get('grade', 'REJECTED')} "
                  f"{[x['level'] for x in ev.get('criteria', [])]} {ev.get('appliedRules', [])} ({meta[c['id']]['seconds']}초)")
            time.sleep(args.sleep)
        old = json.loads((rd / "_meta.json").read_text(encoding="utf-8")) if (rd / "_meta.json").exists() else {}
        old.update(meta)
        (rd / "_meta.json").write_text(json.dumps(old, ensure_ascii=False, indent=1), encoding="utf-8")
        log["usage"][f"run{run}"] = usage
    log["finished"] = datetime.now().isoformat()
    (out / "run_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n토큰 사용: {log['usage']}  실패 {len(log['failed'])}건")
    from analyze_v11 import analyze
    analyze(out)
    print(f"\n결과 폴더: {out}  (analysis.md 를 여세요)")


if __name__ == "__main__":
    main()
