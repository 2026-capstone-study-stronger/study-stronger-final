"""최종 풀이 판단 시험

1) V9 인공 사례 6건 (자기 채점 + 고친 풀이): 기대한 판정이 나오는지
2) (선택) 실제 사전검증 전사 8건: 보통 제출이 '학생에게 묻기'로 잘못 빠지지 않는지 (모두 AUTO여야 함)

사용: python3 12_코드/final_select/run_tests.py ["$TR"]
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from final_select import select, to_eval_input  # noqa: E402

exp = json.loads((HERE / "tests" / "expected.json").read_text(encoding="utf-8"))
ok_all = 0
for name, e in exp.items():
    data = json.loads((HERE / "tests" / f"{name}.json").read_text(encoding="utf-8"))
    d = select(data)[0]
    got = {k: d[k] for k in e}
    ok = got == e
    ok_all += ok
    print(f"{'통과' if ok else '실패'}  {name:14s} decision={d['decision']:4s} 최종답={d['final_answer']}  "
          f"최종블록={d['final_block_ids']}  답만고침={d['answer_only_correction']}")
    for r in d["reasons"]:
        print(f"        - {r}")
    if d["confirm_question"]:
        print(f"        ? 학생에게: {d['confirm_question']}")
    if not ok:
        print(f"        기대 {e} / 실제 {got}")
ev = to_eval_input(json.loads((HERE / "tests" / "T1_역할근거있음.json").read_text(encoding="utf-8")),
                   select(json.loads((HERE / "tests" / "T1_역할근거있음.json").read_text(encoding="utf-8"))))
print("\n평가 입력 예시(T1) eval_role:", [(b["block_id"], b["eval_role"]) for b in ev["items"][0]["student_blocks"]])
print(f"\n[1] V9 인공 사례: {ok_all}/{len(exp)} 통과")
total_ok = ok_all == len(exp)

if len(sys.argv) > 1:
    files = sorted(Path(sys.argv[1]).glob("S0[1-8].json"))
    if not files:
        sys.exit(f"[오류] 전사 파일을 찾지 못했습니다: {Path(sys.argv[1]).resolve()}")
    auto = 0
    for f in files:
        ds = select(json.loads(f.read_text(encoding="utf-8")))
        a = all(d["decision"] == "AUTO" for d in ds)
        auto += a
        print(f"  {f.stem}: {'AUTO' if a else 'ASK (잘못 물음)'}  답 후보 {[x for d in ds for x in d['attempt_answers']]}")
    print(f"[2] 실제 보통 제출: {auto}/{len(files)} 자동 처리 (묻지 않음)")
    total_ok = total_ok and auto == len(files)
sys.exit(0 if total_ok else 1)
