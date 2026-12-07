"""임계값을 정할 때 쓰지 않은 강도로 다시 시험 (과적합 확인)."""
import json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, str(Path(__file__).parent))
from preprocess import measure, quality_flags

def deg(img, k):
    h, w = img.shape[:2]
    if k == "blur_s1.8": return cv2.GaussianBlur(img, (0, 0), 1.8)
    if k == "motion_v11":
        ker = np.zeros((11, 11), np.float32); ker[:, 5] = 1 / 11; return cv2.filter2D(img, -1, ker)
    if k == "dark_0.55": return np.clip(img * 0.55, 0, 255).astype(np.uint8)
    if k == "lowcon_0.4": return np.clip((img.astype(np.float32) - 255) * 0.4 + 255, 0, 255).astype(np.uint8)
    if k == "far_0.45": return cv2.resize(img, (int(w * .45), int(h * .45)), interpolation=cv2.INTER_AREA)
    if k == "jpeg_q30":
        ok, b = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 30]); return cv2.imdecode(b, 1)
EXP = {"blur_s1.8": "BLURRY", "motion_v11": "BLURRY", "dark_0.55": "TOO_DARK",
       "lowcon_0.4": "LOW_CONTRAST", "far_0.45": "LOW_RES", "jpeg_q30": None}
if not sorted(Path(sys.argv[1]).glob("*.jpg")):
    sys.exit(f"[오류] 사진(*.jpg)을 찾지 못했습니다: {Path(sys.argv[1]).resolve()}\n"
             '  → 예) IMG="../10_기록/01_사전검증(10.05)/검증작업/images" 로 정한 뒤 "$IMG"를 넣으세요.')
res = {}
for k, e in EXP.items():
    hits = []
    for p in sorted(Path(sys.argv[1]).glob("*.jpg")):
        f = quality_flags(measure(deg(cv2.imread(str(p)), k)))
        hits.append((e in f) if e else (not f))
        if not hits[-1]: print(" 기대와 다름:", k, p.stem, f)
    res[k] = f"{sum(hits)}/{len(hits)}"
print(json.dumps(res, ensure_ascii=False))
Path(sys.argv[2]).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
