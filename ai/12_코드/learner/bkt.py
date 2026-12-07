"""학생 모델 (learner-v0.3, 11/16 · 팀 검토 전).

학생(계정)마다 개념별 숙달 확률과 오개념 이력을 쌓고, 첨삭이 그 학생에 맞게 길이·설명 방식을 바꾸도록 돕는다.

두 층
  개념 기본값 (모든 계정 공통)  05_피드백자료/learner_params_<과목>_v0.json — pInit, pLearn, pSlip, pGuess, 쓸 수 있는 설명 방식
  개인 상태   (계정마다)        LearnerState — 개념별 숙달 확률·관찰 수, 오개념 사건, 설명 방식 결과, 초기값 출처

흐름 (서버 워커)
  (가입·과목 시작, 선택) set_prior(state, 과정, 등급, …)   학생이 넣은 등급으로 처음 숙달을 정함 — 앱 등급 입력칸 (구현 예정)
  (선택)                 observe_diagnostic(state, 응답)   초기 진단 시험 결과 반영 + 과목 수준 추정 — 앱 초기 시험 (구현 예정)
  평가 저장 → observe_evaluation(state, 02)   개념 숙달 갱신 (확인 필요·실패 평가, 이미 반영한 평가는 무시)
  첨삭 전   → feedback_context(state, 02)     첨삭 프롬프트에 넣을 '학생 이력' (코드가 판단, AI는 따르기만)
  첨삭 후   → enforce(07, ctx)                이력 문장·설명 방식 검사 (C7·C8)
            → record_feedback(state, 07, ctx) 진단된 오개념과 쓴 설명 방식을 기록
  다음 평가 → 같은 개념을 맞히면 직전 설명 방식이 '효과 있음'으로 기록됨

원칙
  - 불확실한 채점(NEEDS_REVIEW, needsReview 첨삭)은 상태를 바꾸지 않는다
  - 관찰이 적으면(확신 낮음) 첨삭에서 이력을 언급하지 않는다
  - 계산 실수는 개념을 모르는 것으로 보지 않는다 (slip으로만 집계)
  - 학생이 직접 넣은 등급은 짧은 첨삭(BRIEF)의 근거로 쓰지 않는다 (부풀린 입력의 손해가 크므로). 자세한 첨삭(DETAILED)만 허용

v0.1 → v0.2 (11/12)
  1. 망각: 기본값보다 높은 숙달만 내려간다 (v0.1은 낮은 숙달이 시간이 지나면 올라갔음)
  2. 이력 언급: 첨삭이 확정한 오개념이 반복 목록에 있을 때만 남기고, 아니면 이력 문장을 지운다 (C7)
  3. 설명 방식: 개념마다 쓸 수 있는 방식만 (GRAPH는 y=f(x) 그림이 되는 개념, PREREQ는 선행 개념이 있는 개념). GRAPH인데 그림이 없으면 표시 (C8)
  4. 7과목 120개 개념 기본값 (v0.1은 미적분Ⅰ 17개만, 다른 과목은 조용히 꺼졌음)
  5. 같은 평가를 두 번 반영하지 않음 (워커 재시도 대비)
  6. 부분충족 다음 결과는 PARTIAL (v0.1은 NOT_YET)
  7. 등급 입력·초기 진단 대비 (set_prior, observe_diagnostic, estimate_grade)
  8. (11/13) 서버 API 0.10에 맞춤: 프로필 등급 일괄 적용·삭제(set_prior_from_profile, clear_prior), 내신 9등급·수능 체계,
     시험일이 오래될수록 약하게(mathExamDate), 정답률 없는 문항은 난이도(EASY/MEDIUM/HARD)로 추정, 문제은행 풀이 반영(observe_practice)
v0.3 (11/16, 승준 님 저장 구조 협의)
  1. 관찰마다 문항 방식(산출물·단답·n지선다·OX·서술)과 난이도(실제 정답률 > 채점 AI 추정)로 guess·slip을 다르게 준다 (item_params)
     OX 정답 < 4지 < 5지 < 단답·서술 정답 순으로 무게가 크고, 어려운 문항 정답은 크게 오르고 쉬운 문항 오답은 크게 내려간다
  2. 능동회상 반영(observe_recall): 단답·4지선다·OX는 정오, 서술형은 AI 평가 판정. 확인 필요는 반영 안 함
  3. 모든 반영이 관찰 행(log)을 남긴다 → 서버 learner_observations. replay로 행만 가지고 숙달을 다시 계산
  4. 산출물 평가 02에 evaluation.difficulty(채점 AI 추정)가 들어오면 주 개념 관찰에 반영
"""
from __future__ import annotations

import json
import math
import re
import time
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "05_피드백자료"
PARAM_FILES = "learner_params_*_v0.json"
PRIORS = DATA / "learner_priors_v0.json"
VERSION = "learner-v0.3"   # 11/16 문항 방식×난이도 관찰 무게, 관찰 기록·재생

LEVEL_OBS = {"충족": 1.0, "부분충족": 0.5, "미충족": 0.0}
STRATEGIES = ["REFUTATION", "GRAPH", "PREREQ", "WORKED_STEPS"]   # 바꿔 갈 설명 방식 순서
STRATEGY_LABEL = {"REFUTATION": "반례로 틀린 규칙 깨기", "GRAPH": "그래프·증감표로 보여 주기",
                  "PREREQ": "선행 개념부터 짧게 복습", "WORKED_STEPS": "한 단계씩 따라 하는 풀이"}
MIN_OBS_FOR_HISTORY = 2      # 이 미만이면 이력 언급 안 함 (확신 LOW)
REPEAT_WINDOW_DAYS = 60
SEEN_KEEP = 500              # 이미 반영한 평가 ID를 이만큼만 기억 (서버는 표로 따로 둠)
DAY = 86400
P_MIN, P_MAX = 0.05, 0.95    # 초기값을 만들 때 숙달 범위
HISTORY_RE = re.compile(r"지난\s?번|전에도|이전에도|저번|또다시|또 같은|다시 같은|반복해서|같은 실수를 또")
SENT_RE = re.compile(r"[^.!?。\n]*[.!?。]?\s*")


# ------------------------------------------------------------------ 설정
@lru_cache
def load_params():
    """→ (개념별 기본값 dict, 망각 반감기 일수). 과목 파일을 모두 합친다."""
    concepts, half = {}, None
    for f in sorted(DATA.glob(PARAM_FILES)):
        d = json.loads(f.read_text(encoding="utf-8"))
        concepts.update(d["concepts"])
        half = half or d.get("halfLifeDays", 30)
    return concepts, half or 30


@lru_cache
def load_priors():
    return json.loads(PRIORS.read_text(encoding="utf-8"))


def allowed_strategies(code, params=None):
    prm = (params or load_params())[0].get(code) or {}
    return prm.get("strategies") or ["REFUTATION", "WORKED_STEPS"]


# ------------------------------------------------------------------ 상태
@dataclass
class ConceptState:
    p: float                  # 숙달 확률 (마지막 갱신 시점)
    n: int = 0                # 반영한 관찰 수 (채점 + 진단 문항)
    updatedAt: float = 0.0
    slips: int = 0            # 계산 실수 횟수 (참고용)
    source: str = "DEFAULT"   # 처음 값의 출처: DEFAULT | SELF_REPORT | DIAGNOSTIC


@dataclass
class LearnerState:
    learnerId: str
    concepts: dict = field(default_factory=dict)          # code -> ConceptState
    misconceptions: list = field(default_factory=list)    # [{id, conceptCode, at, strategy, outcome, visualMissing}]
    priors: dict = field(default_factory=dict)            # 과정 접두어 -> {grade, scale, source, at, theta?}
    seenEvaluations: list = field(default_factory=list)   # 이미 반영한 evaluationId (최근 SEEN_KEEP개)
    seenObservations: list = field(default_factory=list)  # 이미 반영한 관찰 키 '출처:원본ID:개념' (11/16, 최근 SEEN_KEEP개)
    version: str = VERSION

    def to_json(self):
        return asdict(self)

    @classmethod
    def from_json(cls, d):
        s = cls(d["learnerId"], misconceptions=d.get("misconceptions", []), priors=d.get("priors", {}),
                seenEvaluations=d.get("seenEvaluations", []), seenObservations=d.get("seenObservations", []),
                version=VERSION)
        s.concepts = {k: ConceptState(**v) for k, v in d.get("concepts", {}).items()}
        return s


def _now(now):
    return time.time() if now is None else now


# ------------------------------------------------------------------ BKT
def _bkt(p, obs, prm, learn=True):
    """관찰 obs∈[0,1] (부분충족 0.5는 맞음·틀림 사후확률의 가중 평균) → (학습 반영 뒤) 숙달 확률.
    learn=False: 진단 문항처럼 가르침 없이 재기만 한 관찰 (pLearn을 더하지 않음)."""
    s, g, t = prm["pSlip"], prm["pGuess"], prm["pLearn"]
    right = p * (1 - s) / (p * (1 - s) + (1 - p) * g)
    wrong = p * s / (p * s + (1 - p) * (1 - g))
    post = obs * right + (1 - obs) * wrong
    return post + (1 - post) * t if learn else post


def mastery(state, code, now=None, params=None):
    """망각 반영 숙달 확률 → (p, 관찰 수).
    기본값(pInit)보다 높은 숙달만 반감기마다 기본값과의 차이가 절반씩 줄어든다. 낮은 숙달은 그대로 (v0.2 수정)."""
    prm, half = params or load_params()
    base = (prm.get(code) or {"pInit": 0.4})["pInit"]
    c = state.concepts.get(code)
    if not c:
        return base, 0
    if c.p <= base:
        return c.p, c.n
    days = max(0.0, (_now(now) - c.updatedAt) / DAY)
    return base + (c.p - base) * 0.5 ** (days / half), c.n


def _ev(e02):
    return e02.get("evaluation") if "evaluation" in e02 else e02


def _outcome(o):
    return "IMPROVED" if o >= 1.0 else "PARTIAL" if o > 0 else "NOT_YET"


def _update(state, code, o, now, params, learn=True, source=None, item=None):
    """item: 이 관찰에만 쓰는 {pGuess, pSlip} (문항 방식·난이도 반영, item_params). 없으면 개념 기본값."""
    prm = params[0].get(code)
    if not prm:
        return False
    if item:
        prm = {**prm, **item}
    p, _ = mastery(state, code, now, params)
    c = state.concepts.get(code) or ConceptState(p=p)
    c.p, c.n, c.updatedAt = _bkt(p, o, prm, learn), c.n + 1, now
    if source and c.source == "DEFAULT":
        c.source = source
    state.concepts[code] = c
    return True


# ------------------------------------------------------------------ 관찰 하나의 무게: 문항 방식 × 난이도 (11/16)
# 표준 BKT의 추측(guess)·실수(slip) 확률을 관찰마다 다르게 준다 (문항별 guess/slip: KT-IDEM, Pardos & Heffernan 2011).
#   - 문항 방식: 몰라도 맞힐 확률 = 개념 guess + (1 − 개념 guess) × 찍기 확률. OX 0.5, n지선다 1/n, 단답·서술·산출물 0
#   - 난이도: 쉬운 문항은 몰라도 맞히기 쉽고(guess↑) 알면 거의 안 틀린다(slip↓) → 틀리면 크게 내려감
#             어려운 문항은 몰라서 맞히기 어렵고(guess↓) 알아도 틀릴 수 있다(slip↑) → 맞히면 크게 올라감
#   - 난이도 근거: 실제 정답률(REAL) > AI 추정 EASY/MEDIUM/HARD(AI_ESTIMATE, 기출 902문항 실측 평균 정답률로 환산)
#   - 방식·난이도를 모두 모르면 개념 기본값 그대로 (v0.2와 같음)
FORMATS = ("SUBMISSION", "SHORT_ANSWER", "MULTIPLE_CHOICE", "TRUE_FALSE", "ESSAY")
SERVER_FORMAT = {"CHOICE": "MULTIPLE_CHOICE", "INTEGER": "SHORT_ANSWER"}   # 서버 문제은행 format → 이 모듈 이름
CHANCE = {"TRUE_FALSE": 0.5, "SHORT_ANSWER": 0.0, "ESSAY": 0.0, "SUBMISSION": 0.0}
DEFAULT_CHOICES = 5                       # 문제은행 객관식(수능 5지). 능동회상 4지선다는 nChoices=4로 넘긴다
AI_DIFFICULTY_RATE = {"EASY": 0.785, "MEDIUM": 0.442, "HARD": 0.183}   # 11/14 기출 902문항: AI 난이도별 실제 평균 정답률
DIFF_ANCHORS = [(0.183, 0.5, 1.6), (0.442, 1.0, 1.0), (0.785, 1.6, 0.6)]   # (정답률, guess 배수, slip 배수) — 가정값, 사용자 데이터로 보정
G_MAX, S_MAX, GS_MAX = 0.45, 0.35, 0.9    # 개념 guess·slip 상한, guess+slip 상한 (넘으면 관찰이 거꾸로 해석됨)
OBS_FIELDS = ("sourceType", "sourceId", "conceptCode", "format", "nChoices", "value", "rate", "rateBasis", "learn", "at")


def resolve_rate(correct_rate=None, difficulty=None):
    """→ (정답률 0~1, 'REAL'|'AI_ESTIMATE') 또는 (None, None). correct_rate는 0~1 또는 0~100."""
    if correct_rate is not None:
        r = float(correct_rate)
        return (r / 100 if r > 1 else r), "REAL"
    if isinstance(difficulty, dict):
        if difficulty.get("correctRate") is not None:
            return resolve_rate(difficulty["correctRate"])
        difficulty = difficulty.get("value")
    r = AI_DIFFICULTY_RATE.get(str(difficulty or "").upper())
    return (r, "AI_ESTIMATE") if r is not None else (None, None)


def _diff_mult(rate):
    a = DIFF_ANCHORS
    if rate <= a[0][0]:
        return a[0][1:]
    if rate >= a[-1][0]:
        return a[-1][1:]
    for (r0, g0, s0), (r1, g1, s1) in zip(a, a[1:]):
        if r0 <= rate <= r1:
            t = (rate - r0) / (r1 - r0)
            return g0 + t * (g1 - g0), s0 + t * (s1 - s0)


def norm_format(fmt):
    f = str(fmt or "").upper()
    return SERVER_FORMAT.get(f, f) if f else None


def item_params(prm, fmt=None, n_choices=None, rate=None):
    """개념 기본값 prm({pGuess, pSlip, …}) → 이 관찰에 쓸 {pGuess, pSlip}. 방식·난이도 둘 다 없으면 None(기본값 그대로)."""
    fmt = norm_format(fmt)
    if fmt is None and rate is None:
        return None
    gm, sm = _diff_mult(rate) if rate is not None else (1.0, 1.0)
    g0 = min(max(prm["pGuess"] * gm, 0.01), G_MAX)
    s = min(max(prm["pSlip"] * sm, 0.01), S_MAX)
    chance = 1 / (n_choices or DEFAULT_CHOICES) if fmt == "MULTIPLE_CHOICE" else CHANCE.get(fmt, 0.0)
    g = g0 + (1 - g0) * chance
    if g + s > GS_MAX:
        s = max(GS_MAX - g, 0.01)
    return {"pGuess": round(g, 4), "pSlip": round(s, 4)}


def _apply(state, rec, now, params, log, source=None):
    """관찰 기록 하나 반영 (중복 키는 건너뜀) → 반영했으면 True. log가 list면 서버 저장용 행을 붙인다."""
    code = rec["conceptCode"]
    key = f"{rec.get('sourceType')}:{rec['sourceId']}:{code}" if rec.get("sourceId") else None
    if key and key in state.seenObservations:
        return False
    prm = params[0].get(code)
    if not prm:
        return False
    item = item_params(prm, rec.get("format"), rec.get("nChoices"), rec.get("rate"))
    before, _ = mastery(state, code, now, params)
    if not _update(state, code, rec["value"], now, params, rec.get("learn", True), source, item):
        return False
    if key:
        state.seenObservations = (state.seenObservations + [key])[-SEEN_KEEP:]
    if log is not None:
        row = {k: rec.get(k) for k in OBS_FIELDS}
        row.update(at=now, learn=rec.get("learn", True), pGuess=(item or prm)["pGuess"], pSlip=(item or prm)["pSlip"],
                   before=round(before, 4), after=round(state.concepts[code].p, 4), version=VERSION)
        log.append(row)
    return True


def observe(state, records, now=None, params=None, log=None):
    """관찰 기록을 그대로 반영하는 공통 입구 (서버 learner_observations 행과 같은 모양).
    records: [{sourceType: SUBMISSION|BANK|REVIEW|RECALL|DIAGNOSTIC, sourceId, conceptCode,
               format: SUBMISSION|SHORT_ANSWER|MULTIPLE_CHOICE|TRUE_FALSE|ESSAY (서버 CHOICE·INTEGER도 됨), nChoices,
               value: 0~1, rate: 0~1 또는 None, rateBasis, learn: bool}]
    → 반영한 개념 목록"""
    params = params or load_params()
    now = _now(now)
    return [r["conceptCode"] for r in records if _apply(state, r, now, params, log)]


def replay(state, rows, params=None):
    """저장해 둔 관찰 행을 시간 순서대로 다시 반영 (계수를 바꿨거나 교사가 채점을 고쳤을 때).
    state는 초기값(set_prior·진단 추정)만 들어 있는 새 상태를 넘긴다. 행의 pGuess·pSlip은 무시하고 지금 계수로 다시 계산."""
    params = params or load_params()
    done = []
    for r in sorted(rows, key=lambda x: x.get("at") if x.get("at") is not None else 0):
        src = "DIAGNOSTIC" if r.get("sourceType") == "DIAGNOSTIC" else None
        at = r["at"] if r.get("at") is not None else _now(None)
        if _apply(state, r, at, params, None, src):
            done.append(r["conceptCode"])
    return done


def observe_evaluation(state, e02, now=None, params=None, log=None):
    """평가(02 또는 그 안의 evaluation) 하나를 반영 → 반영한 개념 목록.
    반영하지 않는 것: NEEDS_REVIEW·FAILED, needsReview, 이미 반영한 evaluationId.
    11/16: evaluation.difficulty(채점 AI 추정 또는 실제 정답률)가 있으면 주 개념 관찰의 무게에 반영 (item_params).
    log가 list면 서버 learner_observations에 넣을 행을 붙인다."""
    if e02.get("status") not in (None, "COMPLETED"):
        return []
    ev = _ev(e02)
    if not ev or ev.get("needsReview"):
        return []
    eid = e02.get("evaluationId") or ev.get("evaluationId")
    if eid and eid in state.seenEvaluations:
        return []
    params = params or load_params()
    now = _now(now)
    obs = {}
    main = ev.get("mainConceptId")
    lv = {c["criterionId"]: c["level"] for c in ev.get("criteria", [])}
    if main and lv.get("CONCEPT_UNDERSTANDING") in LEVEL_OBS:
        obs[main] = LEVEL_OBS[lv["CONCEPT_UNDERSTANDING"]]
    calc = False
    for e in ev.get("errors", []):
        if e.get("type") == "CONCEPT_ERROR" and e.get("conceptId"):
            obs[e["conceptId"]] = 0.0
        elif e.get("type") == "CALCULATION_ERROR":
            calc = True
    rate, basis = resolve_rate(None, ev.get("difficulty"))
    done = []
    for code, o in obs.items():
        rec = {"sourceType": "SUBMISSION", "sourceId": eid, "conceptCode": code, "format": "SUBMISSION", "value": o,
               "rate": rate if code == main else None, "rateBasis": basis if code == main else None}
        if not _apply(state, rec, now, params, log):
            continue
        if calc and code == main:
            state.concepts[code].slips += 1
        done.append(code)
        for m in state.misconceptions:                      # 결과가 비어 있는 이 개념의 오개념 사건 → 이번 결과로 채움
            if m["conceptCode"] == code and m.get("outcome") is None:
                m["outcome"] = _outcome(o)
    if eid:
        state.seenEvaluations = (state.seenEvaluations + [eid])[-SEEN_KEEP:]
    return done


# ------------------------------------------------------------------ 초기값 (앱 등급 입력칸·초기 시험: 구현 예정)
def _courses(params):
    return sorted({"-".join(c.split("-")[:3]) for c in params[0]})


def concepts_of(course, params=None):
    params = params or load_params()
    return [c for c in params[0] if c.startswith(course + "-")]


def grade_rate(grade, scale="MOCK_9", priors=None):
    """등급 → 그 등급 학생의 평균 정답률 (환산표 learner_priors_v0.json)."""
    pr = priors or load_priors()
    if scale not in pr["scales"]:
        raise ValueError(f"없는 등급 체계: {scale}")
    sc = pr["scales"][scale]
    g = str(int(grade))
    table = sc.get("toMock9") or sc.get("rate")
    if g not in table:
        raise ValueError(f"{scale}에 없는 등급: {grade}")
    if "toMock9" in sc:                                   # 내신 5등급 → 모의고사 9등급 대응 후 정답률
        return pr["scales"]["MOCK_9"]["rate"][str(sc["toMock9"][g])]
    return sc["rate"][g]


def scale_from_server(exam_type, grade_scale, priors=None):
    """서버 프로필(mathExamType: SCHOOL|MOCK|CSAT, mathGradeScale: 5|9) → 등급 체계 키. 없는 조합이면 ValueError."""
    pr = priors or load_priors()
    key = f"{str(exam_type).upper()}/{int(grade_scale)}"
    if key not in pr["serverScale"]:
        raise ValueError(f"지원하지 않는 등급 조합: {key}")
    return pr["serverScale"][key]


def _staleness(exam_date, now, priors):
    """시험일이 오래될수록 처음 값의 무게(0~1)를 줄인다. 날짜가 없으면 1."""
    if not exam_date:
        return 1.0
    import datetime as _dt
    try:
        t = _dt.datetime.fromisoformat(str(exam_date)[:10]).replace(tzinfo=_dt.timezone.utc).timestamp()
    except ValueError:
        return 1.0
    days = max(0.0, (now - t) / DAY)
    return 0.5 ** (days / priors.get("staleHalfLifeDays", 180))


def prior_from_rate(rate, prm):
    """정답률 P = p(1-slip) + (1-p)guess → p = (P-guess)/(1-slip-guess), [P_MIN, P_MAX]로 자름."""
    p = (rate - prm["pGuess"]) / (1 - prm["pSlip"] - prm["pGuess"])
    return min(P_MAX, max(P_MIN, p))


def set_prior(state, course, grade, scale="MOCK_9", source="SELF_REPORT", learned_units=None, now=None,
              params=None, priors=None, exam_date=None):
    """과정(예: MATH-2022-CAL1) 하나의 처음 숙달을 등급으로 정한다. 이미 관찰이 있는 개념은 건드리지 않는다.
    learned_units: 배운 단원 코드 목록(예: ["MATH-2022-CAL1-LIMIT"]). 주면 그 밖의 단원은 notLearnedCap 이하로 둔다.
    → 값을 정한 개념 수."""
    params = params or load_params()
    pr = priors or load_priors()
    now = _now(now)
    rate = grade_rate(grade, scale, pr)
    cap = pr.get("notLearnedCap", 0.15)
    w = _staleness(exam_date, now, pr)                    # 오래된 시험일수록 기본값 쪽으로
    k = 0
    for code in concepts_of(course, params):
        c = state.concepts.get(code)
        if c and c.n > 0:
            continue
        prm = params[0][code]
        p0 = prior_from_rate(rate + (prm.get("difficultyOffset") or 0.0), prm)
        p0 = prm["pInit"] + (p0 - prm["pInit"]) * w
        if learned_units is not None and not any(code.startswith(u + "-") or code == u for u in learned_units):
            p0 = min(p0, cap)
        state.concepts[code] = ConceptState(p=p0, n=0, updatedAt=now, source=source)
        k += 1
    state.priors[course] = {"grade": int(grade), "scale": scale, "source": source, "at": now,
                            "learnedUnits": learned_units, "examDate": exam_date, "weight": round(w, 3)}
    return k


def clear_prior(state, course=None, source="SELF_REPORT"):
    """등급 삭제({mathGrade: null}): 그 출처로 정한 처음 값 중 아직 관찰이 없는 개념을 기본값으로 되돌린다 → 되돌린 수."""
    k = 0
    for code in list(state.concepts):
        c = state.concepts[code]
        if (course is None or code.startswith(course + "-")) and c.n == 0 and c.source == source:
            del state.concepts[code]
            k += 1
    for crs in [x for x in state.priors if (course is None or x == course) and state.priors[x].get("source") == source]:
        del state.priors[crs]
    return k


def set_prior_from_profile(state, profile, courses=None, learned_units=None, now=None, params=None, priors=None):
    """서버 프로필(API 0.10 signup·PATCH /me의 mathGrade, mathGradeScale, mathExamType, mathExamDate)을 반영.
    등급은 수학 전체 하나라 courses(기본: 7과목 전부)에 같이 적용한다. mathGrade가 null이면 처음 값을 지운다.
    → {"courses": {과정: 정한 개념 수}, "scale", "weight"} 또는 {"cleared": 개수}"""
    params = params or load_params()
    pr = priors or load_priors()
    now = _now(now)
    courses = courses or _courses(params)
    if profile.get("mathGrade") is None:
        return {"cleared": sum(clear_prior(state, c) for c in courses)}
    scale = scale_from_server(profile.get("mathExamType"), profile.get("mathGradeScale"), pr)
    out = {c: set_prior(state, c, profile["mathGrade"], scale, "SELF_REPORT", learned_units, now, params, pr,
                        exam_date=profile.get("mathExamDate")) for c in courses}
    return {"courses": out, "scale": scale, "weight": round(_staleness(profile.get("mathExamDate"), now, pr), 3)}


def observe_practice(state, responses, now=None, params=None, log=None):
    """문제은행 풀이(서버 question-runs, 정답 비교 채점) 반영 → 반영한 개념 목록.
    responses: [{"correct": bool, "primaryConcept": 코드, "requiredConceptSets": [[코드…], …] (선택),
                 "completeness": "COMPLETE"|"PARTIAL"|"UNKNOWN" (선택)}]
      맞힘 + 필수 개념 COMPLETE: 모든 풀이 경로에 공통인 필수 개념과 주 개념을 '앎'으로 반영 (어느 경로로 풀었는지 모르므로)
      맞힘 + PARTIAL/UNKNOWN·필수 개념 없음: 주 개념만
      틀림: 주 개념만 '모름' (여러 개념 중 무엇이 막혔는지 모르므로 나머지는 건드리지 않음)
    채점 첨삭이 없어도 풀이 자체로 배우므로 pLearn을 적용한다.
    11/16 (선택): "format"(서버 CHOICE·INTEGER 또는 MULTIPLE_CHOICE·SHORT_ANSWER), "nChoices", "correctRate"(실제 정답률),
      "difficulty"(EASY|MEDIUM|HARD 또는 {"value"…}), "sourceType"(BANK|REVIEW), "sourceId"(답안 ID, 중복 반영 방지)
      → 관찰 무게에 반영 (item_params). 없으면 v0.2와 같다."""
    params = params or load_params()
    now = _now(now)
    done = []
    for r in responses:
        main = r.get("primaryConcept")
        codes = [main] if main else []
        sets = [set(x) for x in (r.get("requiredConceptSets") or []) if x]
        if r.get("correct") and sets and r.get("completeness") == "COMPLETE":
            codes += sorted(set.intersection(*sets) - {main})
        o = 1.0 if r.get("correct") else 0.0
        rate, basis = resolve_rate(r.get("correctRate"), r.get("difficulty"))
        for code in codes:
            rec = {"sourceType": r.get("sourceType", "BANK"), "sourceId": r.get("sourceId"), "conceptCode": code,
                   "format": r.get("format"), "nChoices": r.get("nChoices"), "value": o, "rate": rate, "rateBasis": basis}
            if _apply(state, rec, now, params, log):
                done.append(code)
    return done


RECALL_VERDICT = {"CORRECT": 1.0, "PARTIAL": 0.5, "INCORRECT": 0.0, "BLANK": 0.0}


def observe_recall(state, responses, now=None, params=None, log=None):
    """능동회상 응답 반영 (06_능동회상_문항사전: 개념마다 단답·4지선다·OX·서술 각 1개, 난이도 없음).
    responses: [{"conceptCode", "type": SHORT_ANSWER|MULTIPLE_CHOICE|TRUE_FALSE|ESSAY, "verdict": CORRECT|PARTIAL|INCORRECT|BLANK
                 또는 "score": 0~1 (서술형 AI 평가: 충족 1·부분충족 0.5·미충족 0), "nChoices"(기본 4), "sourceId", "needsReview"}]
      - 방식마다 찍기 확률이 달라 같은 정답이라도 무게가 다르다 (OX 정답 < 4지선다 정답 < 단답·서술 정답)
      - BLANK('모름')는 0으로 반영. needsReview(서술형 AI 평가 불확실, 단답 수식 답 판정 불확실 등)는 반영하지 않는다
    → 반영한 개념 목록"""
    params = params or load_params()
    now = _now(now)
    done = []
    for r in responses:
        if r.get("needsReview") or not r.get("conceptCode"):
            continue
        fmt = str(r.get("type") or "").upper()
        o = r["score"] if r.get("score") is not None else RECALL_VERDICT.get(str(r.get("verdict") or "").upper())
        if o is None or fmt not in FORMATS:
            continue
        rec = {"sourceType": "RECALL", "sourceId": r.get("sourceId"), "conceptCode": r["conceptCode"], "format": fmt,
               "nChoices": r.get("nChoices") or (4 if fmt == "MULTIPLE_CHOICE" else None), "value": float(o),
               "rate": None, "rateBasis": None}
        if _apply(state, rec, now, params, log):
            done.append(r["conceptCode"])
    return done


# 과목 수준 추정 (1PL 로지스틱, 중간발표 부록과 같은 가정: θ~N(0,1), 기울기 a=1.5)
_A = 1.5
_GRID = [i / 50 for i in range(-200, 201)]            # θ -4..4


def _phi(x):
    return math.exp(-x * x / 2) / math.sqrt(2 * math.pi)


def _p_correct(theta, b):
    return 1 / (1 + math.exp(-_A * (theta - b)))


@lru_cache(maxsize=512)
def item_difficulty(correct_rate):
    """집단 정답률 → 문항 난이도 b (θ~N(0,1)에서 평균 정답률이 correct_rate가 되도록 이분법)."""
    w = [_phi(t) for t in _GRID]
    W = sum(w)
    lo, hi = -6.0, 6.0
    for _ in range(60):
        mid = (lo + hi) / 2
        m = sum(wi * _p_correct(t, mid) for wi, t in zip(w, _GRID)) / W
        lo, hi = (mid, hi) if m > correct_rate else (lo, mid)
    return (lo + hi) / 2


def _norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def estimate_grade(responses, priors=None):
    """진단 응답 [{correct: bool, correctRate: 0~1 또는 difficulty: EASY|MEDIUM|HARD}] → {theta, se, grade(모의고사 9등급), n}.
    정답률도 난이도도 없는(UNKNOWN) 문항은 추정에서 뺀다. θ는 N(0,1) 사전분포를 둔 사후 평균 (다 맞히거나 다 틀려도 값이 나옴)."""
    pr = priors or load_priors()
    rate_of = pr.get("difficultyRate", {})

    def _rate(r):                                        # 정답률이 없으면 문제은행 난이도의 대표 정답률 (가정값)
        if r.get("correctRate") is not None:
            return float(r["correctRate"])
        return rate_of.get(str(r.get("difficulty", "")).upper())
    items = [(bool(r["correct"]), item_difficulty(round(_rate(r), 3))) for r in responses if _rate(r) is not None]
    if not items:
        return None
    post = []
    for t in _GRID:
        lp = math.log(_phi(t))
        for ok, b in items:
            q = _p_correct(t, b)
            lp += math.log(q if ok else 1 - q)
        post.append(lp)
    mx = max(post)
    w = [math.exp(v - mx) for v in post]
    W = sum(w)
    mean = sum(wi * t for wi, t in zip(w, _GRID)) / W
    sd = math.sqrt(sum(wi * (t - mean) ** 2 for wi, t in zip(w, _GRID)) / W)
    top = 1 - _norm_cdf(mean)                              # 상위 비율
    cum = pr["scales"]["MOCK_9"]["cumulativeTop"]          # [0.04, 0.11, ...]
    grade = next((i + 1 for i, c in enumerate(cum) if top <= c), 9)
    return {"theta": round(mean, 3), "se": round(sd, 3), "grade": grade, "n": len(items)}


def observe_diagnostic(state, course, responses, now=None, params=None, priors=None, learned_units=None, log=None):
    """초기 진단 시험 결과 반영.
    responses: [{conceptCode, correct: bool, correctRate: 0~1 또는 None, itemId(선택)}]
      1) 응답한 개념: 진단 문항은 가르치지 않으므로 pLearn 없이 BKT 갱신, 관찰 수에 넣는다 (→ 확신도 계산에 쓰임)
      2) 정답률이 있는 문항으로 과목 수준(등급)을 추정해, 응답하지 않은 개념의 처음 값을 정한다 (source=DIAGNOSTIC)
    → {"updated": [개념], "estimate": estimate_grade 결과 또는 None, "priorSet": 개수}"""
    params = params or load_params()
    pr = priors or load_priors()
    now = _now(now)
    est = estimate_grade(responses, pr)
    prior_set = 0
    if est:
        before = {k: v for k, v in state.concepts.items()}
        prior_set = set_prior(state, course, est["grade"], "MOCK_9", "DIAGNOSTIC", learned_units, now, params, pr)
        state.priors[course]["theta"], state.priors[course]["se"] = est["theta"], est["se"]
        for k, v in before.items():                        # 관찰이 있던 개념은 set_prior가 건드리지 않음
            state.concepts[k] = v
    updated = []
    for r in responses:
        code = r.get("conceptCode")
        if not code:
            continue
        rate, basis = resolve_rate(r.get("correctRate"), r.get("difficulty"))
        rec = {"sourceType": "DIAGNOSTIC", "sourceId": r.get("itemId"), "conceptCode": code, "format": r.get("format"),
               "nChoices": r.get("nChoices"), "value": 1.0 if r["correct"] else 0.0, "rate": rate, "rateBasis": basis,
               "learn": False}
        if _apply(state, rec, now, params, log, source="DIAGNOSTIC"):
            updated.append(code)
    return {"updated": updated, "estimate": est, "priorSet": prior_set}


# ------------------------------------------------------------------ 첨삭용 맥락
def _recent(state, mc_id, now):
    return [m for m in state.misconceptions if m["id"] == mc_id and now - m["at"] <= REPEAT_WINDOW_DAYS * DAY]


def next_strategy(history, allowed=None):
    """이미 써서 효과 없던 방식은 건너뛰고 다음 방식. 효과 있던 방식이 있으면 그것. allowed 밖의 방식은 쓰지 않는다.
    그림을 지시했는데 그림이 없었던 사건(visualMissing)은 '써 본 것'으로 치지 않는다."""
    allowed = [s for s in STRATEGIES if s in (allowed or STRATEGIES)]
    worked = [m["strategy"] for m in history if m.get("outcome") == "IMPROVED" and m["strategy"] in allowed]
    if worked:
        return worked[-1]
    tried = {m["strategy"] for m in history if m.get("outcome") in ("NOT_YET", "PARTIAL") and not m.get("visualMissing")}
    return next((s for s in allowed if s not in tried), allowed[-1])


def feedback_context(state, e02, candidate_mc_ids=(), now=None, params=None):
    """첨삭에 넣을 학생 맥락. 판단은 코드가 하고 AI에는 결과만 준다."""
    params = params or load_params()
    now = _now(now)
    ev = _ev(e02) or {}
    main = ev.get("mainConceptId")
    p, n = mastery(state, main, now, params) if main else (None, 0)
    c = state.concepts.get(main) if main else None
    prior_source = c.source if c else "DEFAULT"
    enough = n >= MIN_OBS_FOR_HISTORY
    etypes = {e.get("type") for e in ev.get("errors", [])}
    if p is not None and enough and p >= 0.8 and etypes <= {"CALCULATION_ERROR", "NOTATION"}:
        verbosity = "BRIEF"          # 잘 아는 개념의 사소한 실수 → 위치만 짧게 (관찰로 확인된 경우만)
    elif p is not None and p < 0.4 and (enough or prior_source in ("SELF_REPORT", "DIAGNOSTIC")):
        verbosity = "DETAILED"       # 낮은 숙달은 초기값만으로도 자세히 (자세히 해서 생기는 손해는 작음)
    else:
        verbosity = "NORMAL"
    allowed = allowed_strategies(main, params) if main else ["REFUTATION", "WORKED_STEPS"]
    repeats = []
    for mc in candidate_mc_ids:
        h = _recent(state, mc, now)
        if h:
            repeats.append({"misconceptionId": mc, "times": len(h), "lastAt": max(m["at"] for m in h),
                            "triedStrategies": [m["strategy"] for m in h], "recommended": next_strategy(h, allowed)})
    strategy = repeats[0]["recommended"] if repeats else allowed[0]
    return {"version": VERSION, "conceptCode": main, "mastery": None if p is None else round(p, 2),
            "observations": n, "confidence": "ENOUGH" if enough else "LOW", "priorSource": prior_source,
            "verbosity": verbosity, "repeatedMisconceptions": repeats if enough else [], "strategy": strategy,
            "allowedStrategies": allowed,
            "mentionHistory": bool(repeats) and enough and bool(etypes & {"CONCEPT_ERROR", "REASONING_ERROR"})}


def context_text(ctx):
    """프롬프트 {{learner}} 자리에 넣을 몇 줄."""
    if not ctx:
        return "(이력 없음: 이력을 언급하지 말고 이 풀이만 보고 쓴다)"
    lines = [f"- 첨삭 길이: {ctx['verbosity']}  (BRIEF=위치만 짧게, NORMAL, DETAILED=단계별로 자세히)",
             f"- 설명 방식: {ctx['strategy']} ({STRATEGY_LABEL[ctx['strategy']]})"]
    for r in ctx["repeatedMisconceptions"]:
        lines.append(f"- 반복 착각 후보: {r['misconceptionId']} 최근 {r['times']}번. 이미 쓴 설명 방식: {', '.join(r['triedStrategies'])}")
    if ctx["mentionHistory"]:
        lines.append("- 이력 언급: 오늘 진단한 오개념이 위 반복 착각 후보와 같을 때만 한 문장으로 ('지난번에도 …'). 다르면 언급하지 않는다")
    else:
        lines.append("- 이력 언급: 하지 않음 (과거 풀이를 말하지 않는다)")
    return "\n".join(lines)


# ------------------------------------------------------------------ 첨삭 뒤 검사 (C7·C8)
def _diagnosed_ids(f07):
    ids = [d["misconception"]["id"] for d in f07.get("diagnoses", []) if d.get("misconception")]
    mf = f07.get("modelFeedback") or {}
    if mf.get("misconception"):
        ids.append(mf["misconception"]["id"])
    return ids


def _strip_history(text):
    if not text or not HISTORY_RE.search(text):
        return text, False
    keep = [s for s in SENT_RE.findall(text) if s.strip() and not HISTORY_RE.search(s)]
    return "".join(keep).strip(), True


def enforce(f07, ctx):
    """첨삭 결과(07)를 학생 맥락에 맞게 고친다 → 검사 결과 2개 (07 checks에 붙임).
    C7_HISTORY: 이력 문장은 '언급 허용' + 확정 오개념이 반복 목록에 있을 때만. 아니면 그 문장을 지운다.
    C8_STRATEGY: GRAPH를 지시했는데 그림(visuals)이 없으면 표시 (다음에 GRAPH를 다시 시도할 수 있게 기록)."""
    out = []
    repeated = {r["misconceptionId"] for r in ctx.get("repeatedMisconceptions", [])}
    allowed = ctx.get("mentionHistory") and bool(repeated & set(_diagnosed_ids(f07)))
    hit = []
    if not allowed:
        def scrub(obj, key, where):
            if obj and obj.get(key):
                new, bad = _strip_history(obj[key])
                if bad:
                    obj[key] = new
                    hit.append(where)
        scrub(f07.get("summary"), "headline", "요약")
        scrub(f07.get("summary"), "nextAction", "다음 행동")
        for i, d in enumerate(f07.get("diagnoses", [])):
            scrub(d, "explanation", f"진단{i + 1}")
        scrub(f07.get("modelFeedback"), "explanation", "모범 피드백")
        f07["hints"] = [dict(h, text=_strip_history(h["text"])[0]) if HISTORY_RE.search(h.get("text", "")) else h
                        for h in f07.get("hints", [])]
    why = "이력 언급 허용·오개념 일치" if allowed else ("이력 언급 없음" if not hit else
          f"이력 문장 삭제 ({', '.join(hit)}): " + ("언급 금지 지시" if not ctx.get("mentionHistory") else "확정 오개념이 반복 목록과 다름"))
    out.append({"id": "C7_HISTORY", "passed": not hit, "detail": why})
    visual_missing = ctx.get("strategy") == "GRAPH" and bool(f07.get("diagnoses")) and not f07.get("visuals")
    out.append({"id": "C8_STRATEGY", "passed": not visual_missing,
                "detail": "GRAPH 지시했지만 그림 없음" if visual_missing else f"설명 방식 {ctx.get('strategy')}"})
    ctx["mentionHistory"] = bool(allowed)
    ctx["visualMissing"] = visual_missing
    return out


def record_feedback(state, f07, ctx, now=None):
    """첨삭(07)에서 확정된 오개념과 쓴 설명 방식을 기록 → 기록한 사건 수. needsReview 첨삭은 기록하지 않음."""
    if f07.get("needsReview"):
        return 0
    now = _now(now)
    k = 0
    for mid in dict.fromkeys(_diagnosed_ids(f07)):
        code = (f07.get("conceptCard") or {}).get("conceptCode") or ctx.get("conceptCode")
        state.misconceptions.append({"id": mid, "conceptCode": code, "at": now, "strategy": ctx.get("strategy", STRATEGIES[0]),
                                     "outcome": None, "visualMissing": bool(ctx.get("visualMissing"))})
        k += 1
    return k
