"""기준 세트 14건 정답표 만들기 (교사 자문 사례 ①~⑥ + 사전검증 S01~S08)

사람이 판단한 결과가 있는 사례만 모은 것이다. 10/27 v0.4 실행 결과를 여기에 대어
항목별 3단계 일치율·등급 일치율을 낸다(analysis/analyze_v11.py).

정답 기준
  교사 사례 ①~⑥  루브릭 v1.1 anchor_cases (두 교사 채점 + 팀 규칙). ②는 협의 ①에 따라 개념 수준이 바뀐다.
  사전검증 S01~S08  사람 채점(1~5점, samples.csv)을 3단계로 변환: 4~5 충족, 3 부분충족, 1~2 미충족
                    최종 답: 학생 답 = 정답이면 충족

출력: reference_14.json (정답표), inputs/R01~R14.json (평가 모델에 넣을 전사 JSON)
사용: python3 build_reference.py <사전검증 전사 폴더> <samples.csv>
"""
import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROBLEM = "함수 $f(x)=x^3-3x^2-9x+k$의 극댓값이 $10$일 때, 상수 $k$의 값을 구하시오."
L = {5: "충족", 4: "충족", 3: "부분충족", 2: "미충족", 1: "미충족"}

TEACHER = [
    ("①", ["$f'(x)=3x^2-6x-9=3(x-3)(x+1)$\n$x=-1, 3$",
           "[증감표: $x=-1$ 앞뒤에서 $f'(x)$의 부호가 $+$에서 $-$로, $x=3$ 앞뒤에서 $-$에서 $+$로 바뀜]\n$x=-1$에서 극대",
           "$f(-1)=-1-3+9+k=5+k=10$\n$k=5$"]),
    ("②", ["$f'(x)=3x^2-6x-9=3(x-3)(x+1)$\n$x=-1, 3$",
           "$x=-1$에서 극대",
           "$f(-1)=-1-3+9+k=5+k=10$\n$k=5$"]),
    ("③", ["$f'(x)=3x^2-6x-9=3(x-3)(x+1)$\n$x=-1, 3$",
           "$x=3$에서 극대",
           "$f(3)=27-27-27+k=k-27=10$\n$k=37$"]),
    ("④", ["$f'(x)=3x^2-6x-9=3(x-3)(x+1)$\n$x=-1, 3$",
           "[증감표: $x=-1$ 앞뒤에서 $f'(x)$의 부호가 $+$에서 $-$로 바뀜]\n$x=-1$에서 극대",
           "$f(-1)=-1-3+9+k=7+k=10$\n$k=3$"]),
    ("⑤", ["$f'(x)=0$", "$k=10$"]),
    ("⑥", ["5"]),
]


def transcription(blocks, problem, item_label=None):
    return {"quality_flags": [], "items": [{
        "item_label": item_label,
        "printed_blocks": [{"block_id": "p1-b1", "page": 1, "content": problem}],
        "student_blocks": [{"block_id": f"p1-b{i + 2}", "page": 1, "content": c, "low_confidence": False}
                           for i, c in enumerate(blocks)]}]}


def main(tr_dir, samples_csv):
    rubric = json.loads((HERE.parents[1] / "01_루브릭" / "rubric_v1.1.json").read_text(encoding="utf-8"))
    anchors = {a["id"]: a for a in rubric["anchor_cases"]["cases"]}
    ref, inputs = [], HERE / "inputs"
    inputs.mkdir(exist_ok=True)

    for i, (cid, blocks) in enumerate(TEACHER, 1):
        a = anchors[cid]
        c, p, f = a["v1.1"]
        rid = f"R{i:02d}"
        (inputs / f"{rid}.json").write_text(json.dumps(transcription(blocks, PROBLEM), ensure_ascii=False, indent=1), encoding="utf-8")
        ref.append({"id": rid, "source": f"교사 사례 {cid}", "type": "PROBLEM_SOLVING", "summary": a["summary"],
                    "answer_key": "5", "unit_code": "MATH-2022-CAL1-DIFF",
                    "expected": {"CONCEPT_UNDERSTANDING": c, "SOLUTION_PROCESS": p,
                                 "FINAL_ANSWER": "충족" if f == "정답" else "미충족"},
                    "expected_grade": a["grade"], "teachers_10pt": a["teachers_10pt"],
                    "depends_on": ["no_double_penalty"] if cid == "②" else [],
                    "answer_only": cid == "⑥"})

    rows = {r["sample_id"]: r for r in csv.DictReader(open(samples_csv, encoding="utf-8-sig"))}
    for j, sid in enumerate([f"S0{k}" for k in range(1, 9)], 7):
        r = rows[sid]
        rid = f"R{j:02d}"
        data = json.loads((Path(tr_dir) / f"{sid}.json").read_text(encoding="utf-8"))
        (inputs / f"{rid}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        c, p = L[int(r["human_concept"])], L[int(r["human_process"])]
        if r["type"] == "CONCEPT_NOTE":
            exp = {"CONCEPT_UNDERSTANDING": c, "EXPLANATION_ACCURACY": p}
            pts = {"충족": 2, "부분충족": 1, "미충족": 0}
            total = pts[c] + pts[p]
            grade = "A" if total == 4 else "B" if total >= 2 else "C"
        else:
            correct = r["student_answer"].strip() and r["answer_key"].strip().startswith(r["student_answer"].strip())
            fa = "충족" if correct else "미충족"
            exp = {"CONCEPT_UNDERSTANDING": c, "SOLUTION_PROCESS": p, "FINAL_ANSWER": fa}
            pts = {"충족": 2, "부분충족": 1, "미충족": 0}
            total = pts[c] + pts[p]
            grade = "A" if total == 4 else "B" if total >= 2 else "C"
            if fa == "미충족" and grade == "A":
                grade = "B"
        ref.append({"id": rid, "source": f"사전검증 {sid}", "type": r["type"], "summary": r["unit"] + (" · " + r["note"] if r["note"] else ""),
                    "answer_key": r["answer_key"], "student_answer": r["student_answer"],
                    "human_1_5": [int(r["human_concept"]), int(r["human_process"])],
                    "expected": exp, "expected_grade": grade, "depends_on": [],
                    "answer_only": "답만" in (r["note"] or "")})

    out = {"_설명": "기준 세트 14건 정답표 (10/24). 교사 사례는 루브릭 v1.1 anchor_cases, 사전검증은 사람 채점 1~5점을 3단계로 변환. "
                    "depends_on에 있는 결정값이 바뀌면 analyze_v11.py가 기대값을 그에 맞춰 바꾼다.",
           "cases": ref}
    (HERE / "reference_14.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for c in ref:
        print(c["id"], c["source"].ljust(12), c["expected"], c["expected_grade"])


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("사용법: python3 build_reference.py <사전검증 전사 폴더> <samples.csv>")
    main(sys.argv[1], sys.argv[2])
