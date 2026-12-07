"""첨삭 품질 평가 (사람 채점). '틀린 내용이 없다'(정확도 검사 6종) 다음 단계: '학생에게 도움이 되는가'.

    python quality_sheet.py make ~/fb_final2 --out 품질채점_대경.csv          # 채점 시트 만들기 (사람마다 한 부)
    python quality_sheet.py score 품질채점_대경.csv 품질채점_승준.csv         # 평균·채점자 일치도

기준 6개, 각 0~2점 (0 아니다 · 1 일부 · 2 그렇다). 근거: Hattie & Timperley 2007(과제·과정 수준 피드백),
Shute 2008(구체적·실행 가능한 피드백), Kluger & DeNisi 1996(사람 평가·칭찬 위주는 효과 낮음).
"""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agreement"))

RUBRIC = [
    ("Q1_정확성", "수학적으로 틀린 말이 없다 (설명·반례·고친 줄)"),
    ("Q2_진단적중", "학생의 실제 오류(또는 빠진 근거)를 정확히 짚었다"),
    ("Q3_구체성", "학생이 쓴 줄과 숫자를 인용해 설명했다 (일반론이 아님)"),
    ("Q4_힌트단계", "힌트 1→2→3이 점점 구체적이고 정답을 드러내지 않는다"),
    ("Q5_실행가능", "다음 할 일·자기 설명 질문이 바로 해 볼 수 있는 형태다"),
    ("Q6_말투길이", "짧고 존댓말이며 학생을 평가하지 않고 풀이에 대해 말한다"),
]


def make(folder, out):
    rows = []
    for f in sorted(Path(folder).glob("*.feedback.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        mf = r.get("modelFeedback") or {}
        d = r["diagnoses"][0] if r["diagnoses"] else {}
        rows.append({"사례": f.name.split(".")[0], "등급": r["grade"],
                     "요약": r["summary"]["headline"], "다음할일": r["summary"]["nextAction"],
                     "진단": f"[{d.get('errorTypeLabel', '')}] {d.get('explanation', '')}" if d else "",
                     "힌트1": (r["hints"][0]["text"] if len(r["hints"]) > 0 else ""),
                     "힌트2": (r["hints"][1]["text"] if len(r["hints"]) > 1 else ""),
                     "힌트3": (r["hints"][2]["text"] if len(r["hints"]) > 2 else ""),
                     "모범설명": mf.get("explanation", ""), "고친줄": " / ".join(x["fixed"] for x in mf.get("fixedLines", [])),
                     "자기설명질문": mf.get("selfExplainPrompt", ""),
                     **{k: "" for k, _ in RUBRIC}, "메모": ""})
    with open(out, "w", encoding="utf-8-sig", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)}건 → {out}\n기준: " + " · ".join(f"{k}={v}" for k, v in RUBRIC))


def read(path):
    with open(path, encoding="utf-8-sig") as fp:
        return {r["사례"]: r for r in csv.DictReader(fp)}


def score(paths):
    from fine_agreement import qwk
    sheets = [read(p) for p in paths]
    print("| 기준 | " + " | ".join(Path(p).stem for p in paths) + (" | 채점자 QWK |" if len(paths) == 2 else " |"))
    print("|---" * (len(paths) + 1 + (len(paths) == 2)) + "|")
    for k, desc in RUBRIC:
        means = []
        for s in sheets:
            v = [int(r[k]) for r in s.values() if r[k].strip() in ("0", "1", "2")]
            means.append(f"{sum(v) / len(v):.2f} (n={len(v)})" if v else "—")
        extra = ""
        if len(paths) == 2:
            common = [c for c in sheets[0] if c in sheets[1] and sheets[0][c][k].strip() and sheets[1][c][k].strip()]
            q = qwk([sheets[0][c][k].strip() for c in common], [sheets[1][c][k].strip() for c in common], ["0", "1", "2"])
            extra = f" | {q:.2f}" if q is not None else " | —"
        print(f"| {k} {desc} | " + " | ".join(means) + extra + " |")


if __name__ == "__main__":
    if sys.argv[1] == "make":
        out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "품질채점.csv"
        make(sys.argv[2], out)
    else:
        score(sys.argv[2:])
