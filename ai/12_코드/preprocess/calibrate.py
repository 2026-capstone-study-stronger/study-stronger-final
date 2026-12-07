"""
품질 검사 임계값 확인용 인공 열화 시험
=====================================
사전검증 사진 8장은 모두 태블릿 화면 캡처라 깨끗하다(나쁜 사진이 없다).
그래서 원본을 일부러 나쁘게 만들어, 품질 검사가 (1) 원본에는 경고를 안 내고 (2) 나쁜 사진은 잡는지 본다.

열화 종류 (기대 flag)
  blur_s2.5   가우시안 흐림 σ=2.5 → BLURRY
  motion_15   손떨림(가로 15px) → BLURRY
  dark_0.45   밝기 45% → TOO_DARK
  lowcon      대비 30%로 (흐린 연필) → LOW_CONTRAST
  far_0.3     30% 크기로 축소(멀리서 찍음) → LOW_RES
  mild_blur1  가벼운 흐림 σ=1 → (경고 없음이 바람직: 읽을 수 있음)
  camera      원근 기울임 + 한쪽 그림자 + 잡음 → 경고 없음이 바람직(보정 대상)
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from preprocess import measure, quality_flags  # noqa: E402


def degrade(img, kind):
    h, w = img.shape[:2]
    if kind == "blur_s2.5":
        return cv2.GaussianBlur(img, (0, 0), 2.5)
    if kind == "mild_blur1":
        return cv2.GaussianBlur(img, (0, 0), 1.0)
    if kind == "motion_15":
        k = np.zeros((15, 15), np.float32); k[7, :] = 1 / 15
        return cv2.filter2D(img, -1, k)
    if kind == "dark_0.45":
        return np.clip(img.astype(np.float32) * 0.45, 0, 255).astype(np.uint8)
    if kind == "lowcon":
        return np.clip((img.astype(np.float32) - 255) * 0.3 + 255, 0, 255).astype(np.uint8)
    if kind == "far_0.3":
        return cv2.resize(img, (int(w * 0.3), int(h * 0.3)), interpolation=cv2.INTER_AREA)
    if kind == "camera":
        rng = np.random.default_rng(0)
        src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        dst = np.float32([[0.04 * w, 0.03 * h], [0.97 * w, 0], [w, h], [0.02 * w, 0.97 * h]])
        out = cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (w, h), borderValue=(200, 200, 200))
        grad = np.linspace(0.65, 1.0, w, dtype=np.float32)[None, :, None]   # 왼쪽 그림자
        out = out.astype(np.float32) * grad + rng.normal(0, 6, out.shape)
        return np.clip(out, 0, 255).astype(np.uint8)
    raise ValueError(kind)


EXPECT = {"orig": set(), "mild_blur1": set(), "camera": set(),
          "blur_s2.5": {"BLURRY"}, "motion_15": {"BLURRY"}, "dark_0.45": {"TOO_DARK"},
          "lowcon": {"LOW_CONTRAST"}, "far_0.3": {"LOW_RES"}}


def main(src, out_json):
    if not sorted(Path(src).glob("*.jpg")):
        sys.exit(f"[오류] 사진(*.jpg)을 찾지 못했습니다: {Path(src).resolve()}\n"
                 '  → 예) IMG="../10_기록/01_사전검증(10.05)/검증작업/images" 로 정한 뒤 "$IMG"를 넣으세요.')
    rows = []
    for p in sorted(Path(src).glob("*.jpg")):
        img = cv2.imread(str(p))
        for kind in EXPECT:
            im2 = img if kind == "orig" else degrade(img, kind)
            q = measure(im2)
            f = set(quality_flags(q))
            exp = EXPECT[kind]
            ok = (exp <= f) if exp else (not f)
            rows.append({"file": p.stem, "kind": kind, "flags": sorted(f), "expected": sorted(exp),
                         "ok": ok, **{k: q[k] for k in ("sharpness", "background", "contrast", "char_height_px")}})
    summary = {}
    for kind in EXPECT:
        r = [x for x in rows if x["kind"] == kind]
        summary[kind] = f'{sum(x["ok"] for x in r)}/{len(r)}'
    Path(out_json).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1),
                              encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for x in rows:
        print(x["file"], x["kind"].ljust(11), "sharp", x["sharpness"], "bg", x["background"],
              "con", x["contrast"], "ch", x["char_height_px"], x["flags"], "" if x["ok"] else "  <-- 기대와 다름")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
