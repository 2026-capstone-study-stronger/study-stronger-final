"""
수식 연결 검사 실측 (10/23)
==========================

1) 실제 전사 8건(사전검증 S01~S08, 손글씨 106줄)
   - 변환 성공률: 수식 진술 중 SymPy로 바뀐 비율
   - 검사 범위: 앞뒤 비교가 실제로 이루어진 쌍 수
   - 의심 줄(FLAG)을 사람이 확인한 결과로 분류:
       전사 오류 / 학생의 실제 계산 오류 / 정상 단계인데 잘못 잡음(오경보)
   - 재현율: 사람 검토로 확인된 전사 수식 오류 3건 중 몇 건을 잡았나

2) 인공 오독 주입 (표본이 작아서 추가)
   - 전사 JSON의 수식에서 숫자 하나 또는 부호 하나를 손글씨에서 헷갈리기 쉬운 값으로 바꾸고
     (1↔7, 3↔8, 5↔6, 0↔6, 4↔9, 2↔3, +↔−),
     검사기가 새 의심 줄을 내는지 본다.
   - "검사 범위 안의 줄에서 생긴 오독을 몇 % 잡나"와 "전체 오독 중 몇 % 잡나"를 따로 낸다.

사용: python3 -I evaluate.py <전사 폴더> <결과 폴더>
"""
import copy
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from line_check import check_transcription, statements_from_block  # noqa: E402

# 사람 확인 결과 (사진 대조, 10/23). key = (샘플, 블록, 앞 줄 번호)
FLAG_TRUTH = {
    ("S05", "p1-b9", 2): ("전사 오류", "사진 28/3을 20/3으로 읽음 (review_S05와 일치). 차이 8/3"),
    ("S05", "p1-b9", 3): ("오경보", "넓이 조건 A=2B로 새 식을 세운 정상 단계"),
    ("S04", "p1-b12", 1): ("오경보", "다른 넓이 98/7을 더한 정상 단계"),
    ("S05", "p1-b10", 3): ("학생 오류", "사진에도 22/9 (−1/3×(−22)=22/3이 맞음)"),
    ("S05", "p1-b10", 4): ("학생 오류", "앞 줄을 계산하면 2(40/9+26/9√7)인데 28/9+2/3√7로 씀"),
    ("S05", "p1-b10", 6): ("학생 오류", "사진에도 56/3 (56/9가 맞음)"),
    ("S06", "p1-b3", 5): ("학생 오류", "사진에도 0+π+2π=6π (3π가 맞음)"),
}
KNOWN_TRANSCRIPTION_ERRORS = [
    ("S02", "p1-b12", "b_7을 b_4로 읽음 (첨자)"),
    ("S04", "p1-b5", "9(b-a)^2의 9를 [판독 불가]로 둠"),
    ("S05", "p1-b9", "28/3을 20/3으로 읽음 (값)"),
]

CONFUSE = {"0": "6", "1": "7", "2": "3", "3": "8", "4": "9",
           "5": "6", "6": "0", "7": "1", "8": "3", "9": "4", "+": "-", "-": "+"}
MATH_RE = re.compile(r"\$(.+?)\$", re.S)


def flags_of(pairs):
    return {(p.a_block, p.a_line, p.a, p.b) for p in pairs if p.status == "FLAG"}


def checked_lines(pairs):
    """비교가 실제로 이루어진(OK 또는 FLAG) 줄 (블록, 줄번호) 집합."""
    out = set()
    for p in pairs:
        if p.status.startswith("OK") or p.status == "FLAG":
            out.add((p.a_block, p.a_line))
            out.add((p.b_block, p.b_line))
    return out


def mutations(data):
    """학생 블록의 수식 안 숫자·부호를 하나씩 바꾼 변형을 만든다."""
    for ii, item in enumerate(data["items"]):
        for bi, block in enumerate(item["student_blocks"]):
            content = block["content"]
            if content.strip().startswith("["):
                continue
            for m in MATH_RE.finditer(content):
                seg_start = m.start(1)
                seg = m.group(1)
                for k, ch in enumerate(seg):
                    if ch not in CONFUSE:
                        continue
                    prev = seg[k - 1] if k else ""
                    if ch.isdigit() and (prev == "_" or prev.isdigit() and k >= 2 and seg[k - 2] == "_"):
                        kind = "첨자"
                    elif ch.isdigit():
                        kind = "숫자"
                    else:
                        if prev in ("{", "(", "") and ch == "+":
                            continue
                        kind = "부호"
                    pos = seg_start + k
                    new = content[:pos] + CONFUSE[ch] + content[pos + 1:]
                    line_no = content[:pos].count("\n") + 1
                    d2 = copy.deepcopy(data)
                    d2["items"][ii]["student_blocks"][bi]["content"] = new
                    yield d2, block["block_id"], line_no, kind, f"{ch}→{CONFUSE[ch]}"


def log(msg):
    """진행 상황 표시 (결과 JSON과 섞이지 않게 stderr로)."""
    print(msg, file=sys.stderr, flush=True)


def main(tr_dir, out_dir, inject=True):
    import time
    t0 = time.time()
    tr_dir, out_dir = Path(tr_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    all_pairs, n_stmt, n_parsed = [], 0, 0
    inj_rows = []
    files = sorted(tr_dir.glob("S0[1-8].json"))
    if not files:
        sys.exit(f"[오류] 전사 파일(S01~S08.json)을 찾지 못했습니다: {tr_dir.resolve()}\n"
                 "  → 00_최신 폴더에서 실행하고, 첫 번째 인자로 전사 폴더를 주세요.\n"
                 '     예) python3 12_코드/line_check/evaluate.py "../10_기록/03_W3_전사·평가실험(10.13)/전사_1차실험" 12_코드/line_check/out')
    for f in files:
        sid = f.stem
        data = json.loads(f.read_text(encoding="utf-8"))
        stmts, pairs = check_transcription(sid, data)
        n_stmt += len(stmts)
        n_parsed += sum(all(x is not None for x in s.parts) for s in stmts)
        all_pairs.extend(pairs)
        base_flags = flags_of(pairs)
        covered = checked_lines(pairs)
        log(f"[{sid}] 실제 전사 검사 끝 (의심 줄 {len(base_flags)}개)")
        if not inject:
            continue
        muts = list(mutations(data))
        for k, (d2, bid, line_no, kind, change) in enumerate(muts, 1):
            if k == 1 or k % 50 == 0 or k == len(muts):
                log(f"[{sid}]   인공 오독 {k}/{len(muts)} (경과 {time.time() - t0:.0f}초)")
            _, p2 = check_transcription(sid, d2)
            new_flags = flags_of(p2) - base_flags
            inj_rows.append({
                "sample": sid, "block": bid, "line": line_no, "kind": kind, "change": change,
                "in_checked_line": (bid, line_no) in covered,
                "detected": bool(new_flags),
            })

    # ---- 1) 실제 전사 결과
    status = Counter(p.status for p in all_pairs)
    flags = []
    for p in all_pairs:
        if p.status != "FLAG":
            continue
        label, why = FLAG_TRUTH.get((p.sample, p.a_block, p.a_line), ("미분류", ""))
        flags.append({"sample": p.sample, "block": p.a_block, "line": p.a_line,
                      "앞": p.a, "뒤": p.b, "검사기 메모": p.note.strip(),
                      "low_confidence": p.low_confidence, "사람 확인": label, "근거": why})
    label_cnt = Counter(f["사람 확인"] for f in flags)
    checked = sum(v for k, v in status.items() if k.startswith("OK") or k == "FLAG")
    detected_known = [e for e in KNOWN_TRANSCRIPTION_ERRORS
                      if any(f["sample"] == e[0] and f["block"] == e[1] and f["사람 확인"] == "전사 오류"
                             for f in flags)]

    # ---- 2) 인공 오독
    def rate(rows):
        n = len(rows)
        d = sum(r["detected"] for r in rows)
        return {"n": n, "detected": d, "rate": round(d / n, 3) if n else None}

    inj = {
        "전체": rate(inj_rows),
        "검사 범위 안 줄": rate([r for r in inj_rows if r["in_checked_line"]]),
        "검사 범위 밖 줄": rate([r for r in inj_rows if not r["in_checked_line"]]),
        "종류별(검사 범위 안)": {k: rate([r for r in inj_rows if r["in_checked_line"] and r["kind"] == k])
                          for k in ("숫자", "부호", "첨자")},
        "샘플별(전체)": {s: rate([r for r in inj_rows if r["sample"] == s])
                     for s in sorted({r["sample"] for r in inj_rows})},
    }

    summary = {
        "대상": "사전검증 전사 8건 (손글씨 106줄)",
        "수식 진술 수": n_stmt,
        "SymPy 변환 성공": n_parsed,
        "변환 성공률": round(n_parsed / n_stmt, 3),
        "비교 쌍 판정": dict(status),
        "실제로 비교한 쌍(OK+FLAG)": checked,
        "의심 줄(FLAG)": len(flags),
        "의심 줄 사람 확인": dict(label_cnt),
        "알려진 전사 수식 오류": len(KNOWN_TRANSCRIPTION_ERRORS),
        "그중 탐지": len(detected_known),
        "탐지한 오류": [e[2] for e in detected_known],
        "놓친 오류": [e[2] for e in KNOWN_TRANSCRIPTION_ERRORS if e not in detected_known],
        "인공 오독 주입": inj if inject else "건너뜀 (--quick)",
    }
    name = "summary.json" if inject else "summary_quick.json"     # 빠른 실행은 전체 실측 결과를 덮어쓰지 않음
    (out_dir / name).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "flags.json").write_text(json.dumps(flags, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "pairs.json").write_text(json.dumps([p.__dict__ for p in all_pairs], ensure_ascii=False, indent=1),
                                        encoding="utf-8")
    if inject:
        (out_dir / "injection.json").write_text(json.dumps(inj_rows, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"완료 {time.time() - t0:.0f}초 → {out_dir.resolve() / name}")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    # 사용: evaluate.py <전사 폴더> <결과 폴더> [--quick]
    #   --quick: 인공 오독 509건(약 3분)을 건너뛰고 실제 전사 8건만 (몇 초)
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        sys.exit("사용법: python3 12_코드/line_check/evaluate.py <전사 폴더> <결과 폴더> [--quick]")
    main(args[0], args[1], inject="--quick" not in sys.argv)
