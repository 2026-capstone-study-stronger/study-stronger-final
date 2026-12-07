"""문제은행 Rating 시험 (키 없이): python test_rating.py
기대값은 10/30 중간발표 22·23쪽 그래프에 찍힌 값이다."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rating as r  # noqa: E402

passed = failed = 0


def ok(c, m):
    global passed, failed
    if c:
        passed += 1
    else:
        failed += 1
        print("실패:", m)


# 1. 문제 Rating (22쪽 그래프 표시값)
ok(r.problem_rating(10) == 3005, "P=10% → D=3005")
ok(r.problem_rating(30) == 2620, "P=30% → D=2620")
ok(r.problem_rating(50) == 2250, "P=50% → D=2250")
ok(r.problem_rating(90) == 1495, "P=90% → D=1495")
ok(r.problem_rating(0) == 3500 and r.problem_rating(100) == 1000, "양 끝 3500·1000 (무한대 없음)")
ok(all(r.problem_rating(p) >= r.problem_rating(p + 1) for p in range(100)), "정답률이 낮을수록 D가 높거나 같다")
ok(r.problem_rating(50, G=1.2) == 2500 and r.problem_rating(10, G=2) == 3500, "G 보정 후 1000~3500으로 자름")

# 2. 정답 상승량 C (23쪽 왼쪽 그래프)
ok(r.gain(1000, 3005, 10) == 18 and r.gain(4500, 3005, 10) == 1, "P=10%: R 1000에서 18(상한), 4500에서도 최소 1 (M(D)=1)")
ok(r.gain(1000, 1495, 90) == 8 and r.gain(3000, 1495, 90) == 0, "P=90%: R 1000에서 8, 높은 R에서는 0")
ok(r.gain(1000, 2620, 30) == 18 and r.gain(4500, 2620, 30) == 0, "P=30%: D<3000이라 최소 상승량 없음")
ok(abs(r.W(2) - 1.5) < 1e-12 and abs(r.W(70) - 1.0) < 1e-12 and abs(r.W(95) - 1.0) < 1e-12, "W(P): 1.5(어려움)~1.0(쉬움)")

# 3. 오답 감소량 H (23쪽 오른쪽 그래프)
ok(r.loss(1000, 3005) == 1 and r.loss(4500, 3005) == 8, "D=3005: R 1000에서 1, 4500에서 8")
ok(r.loss(1000, 1495) == 2 and r.loss(2000, 1495) == 6, "D=1495: R 1000에서 2, 2000에서 6")

# 4. 학생 Rating 범위
ok(r.next_rating(4500, 3005, 10, True) == 4500, "상한 4500")
ok(r.next_rating(1000, 1495, 90, False) == 1000, "하한 1000")
ok(r.next_rating(2000, 3005, 10, True) == 2018, "2000에서 P=10% 정답 → +18")

# 5. 시작값 (24쪽 표)
st = r.new_state(now=0)
ok(r.start_from_grade(st, "MATH", 3) and r.display(st, "MATH")["rating"] == 2600, "3등급 입력 → 2600")
ok(r.start_from_grade(st, "MATH", 8) and r.display(st, "MATH")["rating"] == r.START_DEFAULT, "표에 없는 8등급 → 기본값")
ok(r.start_from_diagnostic(st, "MATH", {"grade": 1, "theta": 1.9}) and st["subjects"]["MATH"]["source"] == "DIAGNOSTIC"
   and r.display(st, "MATH")["rating"] == 3100, "진단 시험 1등급 → 3100")

# 6. 갱신 규칙
st = r.new_state(now=0)
r.start_from_grade(st, "MATH", 5)
out = r.update(st, "MATH", [
    {"sourceKey": "Q1", "correct": True, "correctRate": 0.30},
    {"sourceKey": "Q1", "correct": False, "correctRate": 0.30},
    {"sourceKey": "Q2", "correct": True, "correctRate": None, "difficulty": "HARD"},
    {"sourceKey": "Q3", "correct": True, "correctRate": 50, "gradingMethod": "AI_EVAL"},
    {"sourceKey": "Q4", "correct": False, "correctRate": 90},
], now=10)
ok([o["status"] for o in out] == ["APPLIED", "REPEAT", "SKIPPED_NO_RATE", "SKIPPED_NOT_RULE_DIRECT", "APPLIED"],
   "처음 푼 문항만 · 정답률 없으면 제외 · AI 평가 제외")
ok(out[0]["D"] == 2620 and out[0]["delta"] == r.gain(2200, 2620, 30), "0~1 정답률도 % 로 환산")
ok(out[4]["delta"] == -r.loss(2200 + out[0]["delta"], 1495), "쉬운 문항 오답 → H만큼 감소")
ok(r.start_from_grade(st, "MATH", 1) is False, "풀이가 반영된 뒤에는 시작값을 바꾸지 않음")
out = r.update(st, "MATH", [{"sourceKey": "Q2", "correct": True, "difficulty": {"value": "HARD"}}],
               now=20, allow_ai_estimate=True)
ok(out[0]["status"] == "APPLIED" and out[0]["basis"] == "AI_ESTIMATE" and out[0]["P"] == 18.3,
   "allow_ai_estimate일 때만 AI 추정 난이도로 대신함")
ok(st["subjects"]["MATH"]["n"] == 3 and "PHYS" not in st["subjects"], "과목별로 따로 관리")

print(f"\n{passed}개 통과, {failed}개 실패")
sys.exit(1 if failed else 0)
