"""기출 입력 파일 검사기 (v0.1).

사용:
    python validate_questions.py 기출.json            # 검사만
    python validate_questions.py 기출.json --images 폴더   # 이미지 파일·sha256까지 검사

검사 항목
  1. JSON Schema (question.schema.json)
  2. sourceKey 중복
  3. 서버(import_questions.py) 규칙: CHOICE면 보기 id 중복 없음·정답=보기 id, INTEGER면 보기 없음·정답 정수
  4. unitCode·conceptCodes가 개념 사전에 있고 개념이 그 단원 소속 (서버도 같은 검사)
  5. typeCode가 그 단원의 유형 코드 목록에 있음
  6. 정답률이 있으면 출처 필수. 출처가 AI/GPT 추정이면 오류
  7. ACTIVE면 checkedBy 필수(추출자와 다름) + 문제·정답·해설·분류 4가지 확인. 나머지는 DRAFT(검수 대기)
  7-1. typeCode는 합의 전이라 null 허용, 대신 수집 원문 유형명 typeNameRaw 보존
  7-2. AI 추정 난이도는 aiDifficultyEstimate에만. correctRate는 실제 정답률만 (모르면 null → 등급 표시·Rating 보류)
  8. misconceptionIds가 오개념 사전에 있음 (사전에 없으면 경고)
  9. (--images) 이미지 파일 존재, sha256 일치
종료 코드: 오류 0개면 0, 아니면 1. 경고는 종료 코드에 영향 없음.
"""
import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

import jsonschema

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CONCEPT_CSV = REPO / "04_개념사전" / "highschool_math_2022.csv"
TYPE_CODES = HERE / "type_codes_미적분1.json"
MISCONCEPTIONS = HERE.parent / "misconceptions_미적분1_v0.json"
SCHEMA = HERE / "question.schema.json"

# 수능 누적 비율 기준 (1등급 4%, 2등급 11%, 3등급 23%, 4등급 40%). 정답률이 이보다 낮을수록 어려운 문항.
BANDS = [(0.04, "약 1등급"), (0.11, "약 2등급"), (0.23, "약 3등급"), (0.40, "약 4등급")]
FORBIDDEN_RATE_SOURCES = re.compile(r"gpt|claude|gemini|llm|\bai\b|추정|예상|estimate", re.I)


def band_of(rate):
    if rate is None:
        return None
    for cut, name in BANDS:
        if rate < cut:
            return name
    return "약 5등급 이하"


def load_concepts():
    units, concepts = set(), {}
    with open(CONCEPT_CSV, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            units.add(row["단원코드"])
            concepts[row["개념코드"]] = row["단원코드"]
    return units, concepts


def load_types():
    data = json.loads(TYPE_CODES.read_text(encoding="utf-8"))
    return {u: {t["code"] for t in lst} for u, lst in data["units"].items()}


def load_misconceptions():
    if not MISCONCEPTIONS.exists():
        return None
    data = json.loads(MISCONCEPTIONS.read_text(encoding="utf-8"))
    return {m["id"] for m in data["items"]}


def validate(items, images_dir=None):
    errors, warnings = [], []
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    units, concepts = load_concepts()
    types = load_types()
    mcs = load_misconceptions()
    seen = set()
    notype = []

    if not isinstance(items, list):
        return ["파일 최상위는 문항 배열이어야 합니다"], []

    for i, q in enumerate(items):
        key = q.get("sourceKey", f"#{i}") if isinstance(q, dict) else f"#{i}"
        err = lambda m: errors.append(f"[{key}] {m}")
        warn = lambda m: warnings.append(f"[{key}] {m}")

        schema_errs = sorted(validator.iter_errors(q), key=lambda e: list(e.path))
        for e in schema_errs:
            path = "/".join(str(p) for p in e.path) or "(문항)"
            err(f"형식: {path}: {e.message}")
        if schema_errs:
            continue

        if key in seen:
            err("sourceKey 중복")
        seen.add(key)

        fmt, ans, choices = q["format"], q["correctAnswer"], q.get("choices", [])
        ids = [c["id"] for c in choices]
        if fmt == "CHOICE":
            if len(ids) != len(set(ids)):
                err("보기 id 중복")
            if len(choices) != 5:
                err(f"CHOICE는 보기 5개 필요 (현재 {len(choices)})")
            if ans not in ids:
                err(f"CHOICE 정답은 보기 id 중 하나 (현재 {ans}, 보기 {ids})")
            if ids != [str(i) for i in range(1, len(ids) + 1)]:
                warn("보기 id는 '1'~'5' 로 맞추면 앱의 choice_no(1~5)와 바로 대응됨")
        else:
            if choices:
                err("INTEGER 문항에는 보기를 넣지 않음 (서버가 거부)")
            if q["sourceType"] == "OFFICIAL" and not (ans.lstrip("+").isdigit() and 0 <= int(ans) <= 999):
                warn(f"수능·모의고사 단답형 정답은 보통 0~999 (현재 {ans})")
        if q["sourceType"] == "OFFICIAL" and q["sourceMetadata"]["org"] == "TEAM":
            err("TEAM 문항은 sourceType AUTHORED")
        if q["sourceType"] == "OFFICIAL" and q["examSource"] is None:
            err("기출(OFFICIAL)은 examSource 필수 (KICE/EDU_OFFICE/OTHER_PAST)")

        unit = q["unitCode"]
        if unit not in units:
            err(f"unitCode {unit} 가 개념 사전에 없음")
        for c in q["conceptCodes"]:
            if c not in concepts:
                err(f"개념 코드 {c} 가 개념 사전에 없음")
            elif concepts[c] != unit:
                err(f"개념 {c} 는 {concepts[c]} 소속인데 문항 단원은 {unit} (서버가 거부. 단원 간 복합이면 대표 단원 개념만)")

        if q["typeCode"] is None:
            if not q.get("typeNameRaw"):
                notype.append(key)      # 유형 합의 전에는 흔하므로 문항마다 경고하지 않고 끝에 개수만 알림
        elif unit in types:
            if q["typeCode"] not in types[unit]:
                err(f"typeCode {q['typeCode']} 가 {unit} 유형 목록에 없음")
        else:
            warn(f"{unit} 의 유형 코드 목록이 아직 없음 (미적분Ⅰ만 있음)")

        rate = q["correctRate"]
        if rate is not None:
            src = (q.get("correctRateSource") or "").strip()
            if not src:
                err("정답률이 있으면 rateSource(출처) 필수")
            elif FORBIDDEN_RATE_SOURCES.search(src):
                err(f"정답률 출처가 AI 추정으로 보임 ({src}). AI 추정 정답률은 넣지 않음 → null")
        if rate is not None and rate > 1:
            err("정답률은 0~1 (23.4% → 0.234)")

        r = q["review"]
        if q["status"] == "ACTIVE":
            if not r.get("checkedBy"):
                err("ACTIVE 문항은 checkedBy(검수자) 필수")
            elif r["checkedBy"] == r["extractedBy"]:
                err("검수자는 추출자와 달라야 함")
            miss = [k for k, v in r["checked"].items() if not v]
            if miss:
                err(f"ACTIVE인데 확인 안 된 항목 {miss} (문제·정답·해설·분류 모두 확인해야 ACTIVE)")
            if q["typeCode"] is None:
                warn("ACTIVE인데 typeCode 없음 (유형 합의 후 채우기)")
        est = q.get("aiDifficultyEstimate")
        if est and rate is not None and est.get("by") == q.get("correctRateSource"):
            err("AI 추정 난이도와 실제 정답률 출처가 같음 → 섞인 것으로 보임")

        if mcs is not None:
            for m in q.get("misconceptionIds", []):
                if m not in mcs:
                    warn(f"오개념 {m} 가 오개념 사전에 없음")

        roles = [a["role"] for a in q["assets"]]
        if "PROMPT" not in roles and len(q["prompt"]) < 20:
            warn("문제 글이 짧은데 문제 이미지(PROMPT)도 없음")
        if images_dir is not None:
            for a in q["assets"]:
                p = Path(images_dir) / a["file"]
                if not p.exists():
                    err(f"이미지 없음: {a['file']}")
                    continue
                h = hashlib.sha256(p.read_bytes()).hexdigest()
                if h != a["sha256"]:
                    err(f"sha256 불일치: {a['file']}")

    if notype:
        warnings.append(f"[알림] 유형(typeCode·typeNameRaw)이 비어 있는 문항 {len(notype)}개 (유형 합의 후 채우기)")
    return errors, warnings


def summary(items):
    from collections import Counter
    st = Counter(q.get("status") for q in items if isinstance(q, dict))
    ty = Counter(q.get("typeCode") for q in items if isinstance(q, dict))
    rated = sum(1 for q in items if isinstance(q, dict) and q.get("correctRate") is not None)
    return st, ty, rated


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--images", help="images/ 가 들어 있는 폴더 (보통 json과 같은 폴더)")
    a = ap.parse_args()

    items = json.loads(Path(a.file).read_text(encoding="utf-8"))
    errors, warnings = validate(items, a.images)
    for w in warnings:
        print("경고", w)
    for e in errors:
        print("오류", e)
    st, ty, rated = summary(items)
    print(f"\n문항 {len(items)}개 · 상태 {dict(st)} · 정답률 있음 {rated}개 · 오류 {len(errors)} · 경고 {len(warnings)}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
