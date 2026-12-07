"""문제은행 Rating (rating-v1.0-draft) — 10/30 중간발표 22·23쪽 팀 수식(이승준 설계) 그대로 구현.

중간발표 자료에 '아직 검증 전이며 사용자 테스트로 조정할 예정'으로 표시된 식이다. 계수는 아래 상수에 모아 두었다.

문제 Rating (22쪽)
  P: 고정된 기준집단의 문항 정답률 (0~100), G: 선택과목 보정계수 (기본 1.0)
  L(P) = 2250 + 1250 · ln((101−P)/(P+1)) / ln 101
  S(P) = 3500 − 2500 · (3x² − 2x³),  x = P/100
  D_base = round(0.7·L(P) + 0.3·S(P))          (L, S는 반올림하지 않고 결합)
  D = round(clamp(1000 + (D_base − 1000)·G, 1000, 3500))

학생 Rating (23쪽, 과목별)
  t = clamp((P − 2)/68, 0, 1),  W(P) = 1.5 − 0.5·t^0.6   (중간 반올림 없음)
  M(D) = 1 if D ≥ 3000 else 0
  C = ⌊clamp((4 + 0.01(D − R))·W(P), M(D), 18)⌋      정답 상승량
  H = ⌊clamp(4 + 0.004(R − D), 1, 8)⌋                 오답 감소량
  R_new = clamp(R + y·C − (1 − y)·H, 1000, 4500)

시작값 (24쪽 '등급별 추산 Rating' 표, IRT 모형 추산값 · 실측 아님)
  1등급 3100 · 2등급 2800 · 3등급 2600 · 4등급 2500 · 5등급 2200 · 6등급 2000 · 7등급 1800
  8·9등급과 '입력 없음'의 시작값은 발표 자료에 없다 → START_DEFAULT(1000, 최저값)로 두고 팀 결정을 기다린다.

이 모듈이 덧붙인 운영 규칙 (발표 자료에 없는 부분, 팀 확인 필요)
  - 같은 문항(sourceKey)은 과목별로 처음 푼 것만 반영 (REPEAT)
  - 정답 비교(RULE_DIRECT) 채점만 넣는다. AI 평가 결과는 넣지 않는다 (10/15 검토 의견 6번)
  - P가 없으면 반영하지 않는다 (SKIPPED_NO_RATE). AI 난이도 추정으로 P를 대신하는 것은
    allow_ai_estimate=True일 때만 (기출 902문항 실측 평균 정답률 EASY 78.5 · MEDIUM 44.2 · HARD 18.3)
"""
from __future__ import annotations

import math
import time

VERSION = "rating-v1.0-draft"
R_MIN, R_MAX = 1000, 4500
D_MIN, D_MAX = 1000, 3500
C_MAX, H_MIN, H_MAX = 18, 1, 8
GRADE_START = {1: 3100, 2: 2800, 3: 2600, 4: 2500, 5: 2200, 6: 2000, 7: 1800}
START_DEFAULT = 1000
AI_ESTIMATE_P = {"EASY": 78.5, "MEDIUM": 44.2, "HARD": 18.3}
HISTORY_KEEP = 50


def clamp(x, a, b):
    return max(a, min(b, x))


# ── 문제 Rating ──────────────────────────────────────────
def L(P):
    return 2250 + 1250 * math.log((101 - P) / (P + 1)) / math.log(101)


def S(P):
    x = P / 100
    return 3500 - 2500 * (3 * x * x - 2 * x ** 3)


def problem_rating(P, G=1.0) -> int:
    """정답률 P(0~100) → 문제 Rating D (1000~3500)."""
    P = clamp(float(P), 0.0, 100.0)
    d_base = round(0.7 * L(P) + 0.3 * S(P))
    return int(round(clamp(1000 + (d_base - 1000) * G, D_MIN, D_MAX)))


# ── 학생 Rating 갱신량 ────────────────────────────────────
def W(P):
    t = clamp((P - 2) / 68, 0.0, 1.0)
    return 1.5 - 0.5 * t ** 0.6


def M(D):
    return 1 if D >= 3000 else 0


def gain(R, D, P) -> int:
    """정답 상승량 C."""
    return math.floor(clamp((4 + 0.01 * (D - R)) * W(P), M(D), C_MAX))


def loss(R, D) -> int:
    """오답 감소량 H (양수)."""
    return math.floor(clamp(4 + 0.004 * (R - D), H_MIN, H_MAX))


def next_rating(R, D, P, correct: bool) -> int:
    y = 1 if correct else 0
    return int(clamp(R + y * gain(R, D, P) - (1 - y) * loss(R, D), R_MIN, R_MAX))


# ── 상태 관리 (과목별) ─────────────────────────────────────
def new_state(now=None) -> dict:
    return {"version": VERSION, "subjects": {}, "updatedAt": now or time.time()}


def _subject(state, subject_id):
    return state["subjects"].setdefault(str(subject_id), {
        "rating": START_DEFAULT, "source": "DEFAULT", "n": 0, "seen": {}, "history": []})


def start_rating_of_grade(grade):
    """모의고사 9등급 → 시작 Rating. 표에 없는 등급(8·9)은 None."""
    return GRADE_START.get(int(grade))


def start_from_grade(state, subject_id, grade, source="SELF_REPORT") -> bool:
    """등급 입력(또는 진단 시험 추정 등급, source='DIAGNOSTIC')으로 시작값.
    이미 반영된 풀이가 있으면 바꾸지 않는다. 표에 없는 등급은 START_DEFAULT."""
    sub = _subject(state, subject_id)
    if sub["n"] > 0:
        return False
    r = start_rating_of_grade(grade)
    sub.update(rating=r if r is not None else START_DEFAULT, source=source, startGrade=int(grade))
    return True


def start_from_diagnostic(state, subject_id, estimate) -> bool:
    """learner/bkt.estimate_grade 결과({grade, ...})로 시작값."""
    if not estimate or estimate.get("grade") is None:
        return False
    return start_from_grade(state, subject_id, estimate["grade"], source="DIAGNOSTIC")


def resolve_P(correct_rate=None, difficulty=None, allow_ai_estimate=False):
    """→ (P 0~100, 'REAL'|'AI_ESTIMATE') 또는 (None, None).
    correct_rate는 0~1 또는 0~100 모두 받는다 (1 이하면 0~1로 본다)."""
    if correct_rate is not None:
        p = float(correct_rate)
        return (p * 100 if p <= 1 else p), "REAL"
    if allow_ai_estimate:
        if isinstance(difficulty, dict):
            difficulty = difficulty.get("value")
        p = AI_ESTIMATE_P.get(str(difficulty or "").upper())
        if p is not None:
            return p, "AI_ESTIMATE"
    return None, None


def update(state, subject_id, responses, now=None, G=1.0, allow_ai_estimate=False) -> list:
    """문제은행 응답을 차례로 반영.
    responses: [{"sourceKey", "correct": bool, "correctRate": 0~1|0~100|None,
                 "difficulty": EASY|MEDIUM|HARD|{"value": …}|None, "gradingMethod": "RULE_DIRECT"(기본)}]
    → 응답마다 {"sourceKey", "status", "delta", "D", "P", "basis", "rating"}"""
    now = now or time.time()
    sub = _subject(state, subject_id)
    out = []
    for r in responses:
        key = r.get("sourceKey")
        base = {"sourceKey": key, "delta": 0, "D": None, "P": None, "basis": None}
        if r.get("gradingMethod", "RULE_DIRECT") != "RULE_DIRECT":
            out.append({**base, "status": "SKIPPED_NOT_RULE_DIRECT", "rating": sub["rating"]})
            continue
        if key and key in sub["seen"]:
            sub["seen"][key] += 1
            out.append({**base, "status": "REPEAT", "rating": sub["rating"]})
            continue
        P, basis = resolve_P(r.get("correctRate"), r.get("difficulty"), allow_ai_estimate)
        if P is None:
            out.append({**base, "status": "SKIPPED_NO_RATE", "rating": sub["rating"]})
            continue
        D = problem_rating(P, G)
        before = sub["rating"]
        after = next_rating(before, D, P, bool(r["correct"]))
        sub["rating"], sub["n"] = after, sub["n"] + 1
        if key:
            sub["seen"][key] = 1
        rec = {"sourceKey": key, "correct": bool(r["correct"]), "P": round(P, 1), "D": D,
               "basis": basis, "delta": after - before, "rating": after, "at": now}
        sub["history"] = (sub["history"] + [rec])[-HISTORY_KEEP:]
        out.append({**rec, "status": "APPLIED"})
    state["updatedAt"] = now
    return out


def display(state, subject_id) -> dict:
    sub = _subject(state, subject_id)
    return {"subjectId": str(subject_id), "rating": sub["rating"], "solved": sub["n"],
            "source": sub["source"], "version": VERSION}
