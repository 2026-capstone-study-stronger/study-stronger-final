"""채점 흐름 시험 (가짜 모드, 키 없이) — python3 12_코드/pipeline/test_pipeline.py [사진.jpg]

확인하는 것
  1. 전사 단계: 사진 처리 → 가짜 전사 → 수식 연결 검사가 '7+k' 오독 줄을 「읽은 내용 확인」에 띄우는지
  2. 화면용 전사(01 스키마)가 스키마를 통과하는지
  3. 학생이 그 줄을 고치면 확인할 줄이 사라지는지
  4. 평가 단계: 결과(02 스키마)가 스키마를 통과하고 등급 B, 잘한 점·보완할 점·다음에 할 일이 있는지
  5. (fastapi가 있으면) /ai/transcribe → /ai/evaluate API 경로
"""
import json
import os
import sys
from pathlib import Path

os.environ["AI_MOCK"] = "1"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import pipeline as pl  # noqa: E402
from ai_client import make_validator  # noqa: E402

img = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if img is None:                                  # 사진을 안 주면 흰 바탕에 글씨 몇 줄을 그려 시험
    import cv2
    import numpy as np
    a = np.full((1200, 900, 3), 255, np.uint8)
    for i, t in enumerate(["f'(x)=3x^2-6x-9", "x=-1, 3", "f(-1)=-1-3+9+k=5+k=10", "k=5"]):
        cv2.putText(a, t, (80, 200 + i * 120), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (40, 40, 40), 3)
    img = Path(__file__).with_name("_test.jpg")
    cv2.imwrite(str(img), a)

ok = 0
def check(name, cond, extra=""):
    global ok
    ok += bool(cond)
    print(("통과 " if cond else "실패 ") + name, extra)

client = pl.make_client(mock=True)
st1 = pl.transcribe_stage([str(img)], client)
checks = st1["checkItems"]
check("1. 확인할 줄 = 7+k 오독 줄", len(checks) == 1 and "7+k" in checks[0]["aiReading"], checks[0]["aiReading"] if checks else "")
v1 = make_validator(ROOT / "03_JSON_Schema" / "01_transcription.schema.json")
check("2. 화면용 전사 01 스키마", not v1(st1["transcriptionApi"]), v1(st1["transcriptionApi"])[:2])
c = checks[0]
tr2 = pl.apply_student_edits(st1["transcription"], [{"blockId": c["blockId"], "lineIndex": c["lineIndex"], "content": "$f(-1)=-1-3+9+k=5+k=10$"}])
check("3. 고친 뒤 확인할 줄 없음", pl.find_check_items(tr2) == [])
st2 = pl.evaluate_stage(tr2, "5", "PROBLEM_SOLVING", client=client)
res = st2["evaluations"][0]["result"]
v2 = make_validator(ROOT / "03_JSON_Schema" / "02_evaluation_result.schema.json")
ev = res["evaluation"]
fs = ev["feedbackSummary"]
check("4. 평가 결과 02 스키마 · B · 세 칸", not v2(res) and ev["grade"] == "B" and fs["strength"] and fs["nextAction"],
      f"{ev['grade']} / {fs}")
total = 4
try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api_router import router
    app = FastAPI()
    app.include_router(router)
    tc = TestClient(app)
    r1 = tc.post("/ai/transcribe", files=[("files", (img.name, img.read_bytes(), "image/jpeg"))]).json()
    r2 = tc.post("/ai/evaluate", json={"transcription": r1["transcription"], "answerKey": "5"}).json()
    check("5. API /ai/transcribe → /ai/evaluate", r2["evaluations"][0]["result"]["evaluation"]["grade"] == "B")
    total += 1
except ImportError as ex:
    print(f"건너뜀 5. API 시험 (fastapi 없음: {ex.name}) — pip install fastapi python-multipart httpx")
if img.name == "_test.jpg":
    img.unlink(missing_ok=True)
print(f"\n결과: {ok}/{total}")
sys.exit(0 if ok == total else 1)
