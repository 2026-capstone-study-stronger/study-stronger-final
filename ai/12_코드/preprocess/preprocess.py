"""
사진 품질 검사 + 여백 자르기·크기 최적화 — 전사 오류 내부 개선 대안 ②·③
=====================================================================

전사(사진 → 글자)를 하기 *전에* 서버에서 돌리는 코드다. API를 부르지 않으므로 비용이 0이다.

(1) 품질 검사 → quality_flags
    - BLURRY    흐림: 글씨가 있는 칸만 골라 라플라시안 분산(경계가 얼마나 선명한가)을 잰다.
                빈 종이는 원래 경계가 없으므로 빼야 흐림과 '여백이 많음'을 구별할 수 있다.
    - TOO_DARK  어두움: 배경(밝은 쪽 상위 50%) 밝기가 낮음
    - LOW_CONTRAST 대비 부족: 글씨와 배경 밝기 차이가 작음 (연필이 흐리게 찍힘)
    - LOW_RES   해상도 부족: 글씨 높이(획 묶음 높이 중앙값)가 너무 작음
    flag는 전사 JSON의 quality_flags에 그대로 넣는다 (스키마 01에 이미 있는 필드).
    BLURRY·LOW_RES는 "다시 찍어 주세요" 안내, 나머지는 경고만.

(2) 여백 자르기
    글씨(인쇄+손글씨) 영역의 테두리 상자를 찾아 바깥 여백을 자른다.
    같은 토큰 예산이면 모델이 보는 글씨가 커지고, 원본이 작으면 토큰이 준다.

토큰·크기 가정 (모델마다 다를 수 있어 상수로 둠)
    Claude 비전 문서 기준: 이미지 토큰 ≈ 가로×세로/750, 긴 변 1568px·약 1.15MP를 넘으면 줄여서 본다.
    API 키를 받으면 실제 usage.input_tokens로 다시 확인한다.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

MAX_LONG = 1568
MAX_PIXELS = 1_150_000
TOKENS_PER_PIXEL = 1 / 750

# 임계값: 정상 사진 8장과 인공 열화본으로 정함 (calibrate.py). 실제 휴대폰 사진으로 다시 맞춰야 함.
TH = {
    "blur_min": 0.25,         # 선명도(정규화). 원본 2.0~9.0 / σ1 흐림 0.3~1.5 / σ2.5·손떨림 0.0~0.2
    "bg_min": 150.0,          # 배경 밝기. 원본 252~255 / 45% 어둡게 113~114 / 그림자 사진 214 이상
    "contrast_min": 90.0,     # 배경-획 밝기 차. 원본 128~236 / 대비 30% 39~71
    "char_h_min": 9.0,        # 모델이 보는 글씨 높이(px). 원본 14~19 / 30% 축소 4.4~7.5
}


# ---------------------------------------------------------------------------
def to_gray(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img


def ink_mask(gray):
    """글씨(어두운 획) 마스크. 조명이 고르지 않아도 되게 적응형 임계값을 쓴다."""
    g = cv2.GaussianBlur(gray, (3, 3), 0)
    m = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))   # 점 잡음 제거
    return m


def measure(img) -> dict:
    """품질 수치. 해상도에 덜 흔들리게 긴 변을 MAX_LONG으로 맞춘 뒤 잰다."""
    gray = to_gray(img)
    h, w = gray.shape
    s = MAX_LONG / max(h, w)
    g = cv2.resize(gray, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)

    # 밝기·대비
    flat = np.sort(g.ravel())
    bg = float(flat[len(flat) // 2:].mean())       # 밝은 절반 = 배경
    ink = float(flat[: max(1, len(flat) // 100)].mean())   # 가장 어두운 1% = 획
    contrast = bg - ink

    # 흐림: 글씨가 있는 64px 칸마다 '2차 미분 분산 / 밝기 분산'을 가로·세로로 따로 구해 작은 쪽을 쓴다.
    #  - 밝기 분산으로 나누므로 연필이 흐린(대비가 낮은) 사진을 흐림으로 오해하지 않는다.
    #  - 가로·세로 중 작은 쪽을 쓰므로 한 방향 손떨림(모션 블러)도 잡는다.
    gf = g.astype(np.float64)
    dxx = cv2.Sobel(gf, cv2.CV_64F, 2, 0, ksize=3)
    dyy = cv2.Sobel(gf, cv2.CV_64F, 0, 2, ksize=3)
    vals = []
    T = 64
    tile_min_std = max(8.0, 0.12 * contrast)
    for y in range(0, g.shape[0] - T + 1, T):
        for x in range(0, g.shape[1] - T + 1, T):
            tile = gf[y:y + T, x:x + T]
            v = tile.var()
            if tile.std() > tile_min_std:            # 글씨가 있는 칸만
                vals.append(min(dxx[y:y + T, x:x + T].var(), dyy[y:y + T, x:x + T].var()) / v)
    sharp = float(np.median(vals)) if vals else 0.0

    # 글씨 높이: 획 연결 요소 높이의 중앙값 (점 잡음·긴 선 제외)
    m = ink_mask(g)
    n, _, stats, _ = cv2.connectedComponentsWithStats(m, 8)
    hs = [stats[i, cv2.CC_STAT_HEIGHT] for i in range(1, n)
          if 6 <= stats[i, cv2.CC_STAT_HEIGHT] <= 120 and stats[i, cv2.CC_STAT_AREA] >= 20]
    char_h = float(np.median(hs)) if hs else 0.0
    # 원본이 MAX_LONG보다 작으면 모델이 보는 글씨는 원본 크기 그대로이므로 되돌린다
    char_h_model = char_h * min(1.0, 1 / s) if s > 1 else char_h

    return {"width": w, "height": h, "sharpness": round(sharp, 1), "background": round(bg, 1),
            "contrast": round(contrast, 1), "char_height_px": round(char_h_model, 1),
            "ink_tiles": len(vals)}


def quality_flags(q: dict, th=TH) -> list[str]:
    flags = []
    if q["sharpness"] < th["blur_min"]:
        flags.append("BLURRY")
    if q["background"] < th["bg_min"]:
        flags.append("TOO_DARK")
    if q["contrast"] < th["contrast_min"]:
        flags.append("LOW_CONTRAST")
    if q["char_height_px"] < th["char_h_min"]:
        flags.append("LOW_RES")
    return flags


# ---------------------------------------------------------------------------
def content_box(img, margin_ratio=0.02):
    """글씨가 있는 영역의 상자 (x0, y0, x1, y1). 가장자리 그림자·테두리선은 제외."""
    gray = to_gray(img)
    h, w = gray.shape
    m = ink_mask(gray)
    # 사진 테두리(스캔 가장자리 검은 선 등) 1.5%는 무시
    b = int(0.015 * min(h, w))
    m[:b, :] = 0; m[-b:, :] = 0; m[:, :b] = 0; m[:, -b:] = 0
    # 획을 덩어리로 묶어 작은 잡음 덩어리 제거
    blob = cv2.dilate(m, np.ones((15, 15), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(blob, 8)
    keep = np.zeros_like(m)
    for i in range(1, n):
        bw, bh = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT]
        if stats[i, cv2.CC_STAT_AREA] < 0.0005 * h * w:
            continue
        if bw > 12 * bh:          # 가로로 긴 선(화면 하단 바, 구분선)은 내용이 아님
            continue
        keep[lab == i] = 255
    ys, xs = np.nonzero(keep & m)
    if len(xs) == 0:
        return 0, 0, w, h
    mx, my = int(margin_ratio * w), int(margin_ratio * h)
    return max(0, xs.min() - mx), max(0, ys.min() - my), min(w, xs.max() + mx + 1), min(h, ys.max() + my + 1)


def model_view(w, h):
    """모델이 실제로 보는 크기와 토큰 (가정 상수 기준)."""
    s = min(1.0, MAX_LONG / max(w, h), math.sqrt(MAX_PIXELS / (w * h)))
    W, H = int(w * s), int(h * s)
    return {"scale": round(s, 3), "w": W, "h": H, "tokens": round(W * H * TOKENS_PER_PIXEL)}


def crop_report(img) -> dict:
    h, w = to_gray(img).shape
    x0, y0, x1, y1 = content_box(img)
    cw, ch = x1 - x0, y1 - y0
    before, after = model_view(w, h), model_view(cw, ch)
    return {
        "box": [int(x0), int(y0), int(x1), int(y1)],
        "content_area_ratio": round(cw * ch / (w * h), 3),
        "tokens_before": before["tokens"], "tokens_after": after["tokens"],
        "token_saving": round(1 - after["tokens"] / before["tokens"], 3),
        # 모델이 보는 글씨 크기 배율 = 자른 뒤 축소율 / 자르기 전 축소율
        "text_scale_gain": round(after["scale"] / before["scale"], 3),
    }


PDF_MAX_SIDE = 2000      # PDF 쪽을 이미지로 바꿀 때 긴 변 (모델이 보는 1568px보다 조금 크게 → 여백 자르기 후에도 글씨 해상도 유지)


def pdf_to_images(pdf, pages=None, max_side=PDF_MAX_SIDE, quality=90) -> list[bytes]:
    """PDF(경로 또는 bytes) → 쪽마다 JPEG bytes. 11/5 연동(결정 D5): 서버 워커가 PDF 제출을 사진처럼 넘길 때 쓴다.
    pages: 1부터 시작하는 쪽 번호 목록(서버의 selected_pages). None이면 전체.
    pip install pymupdf"""
    import pymupdf
    doc = pymupdf.open(stream=bytes(pdf), filetype="pdf") if isinstance(pdf, (bytes, bytearray)) else pymupdf.open(str(pdf))
    try:
        nums = pages or range(1, doc.page_count + 1)
        out = []
        for n in nums:
            if not 1 <= n <= doc.page_count:
                raise ValueError(f"PDF에 {n}쪽이 없습니다 (전체 {doc.page_count}쪽)")
            page = doc[n - 1]
            zoom = max_side / max(page.rect.width, page.rect.height)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, alpha=False)
            out.append(pix.tobytes("jpeg", jpg_quality=quality))
        return out
    finally:
        doc.close()


def process(path: Path, out_dir: Path | None = None) -> dict:
    img = cv2.imread(str(path))
    q = measure(img)
    flags = quality_flags(q)
    c = crop_report(img)
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
        x0, y0, x1, y1 = c["box"]
        cv2.imwrite(str(out_dir / f"{path.stem}_crop.jpg"), img[y0:y1, x0:x1], [cv2.IMWRITE_JPEG_QUALITY, 92])
        vis = img.copy()
        cv2.rectangle(vis, (x0, y0), (x1, y1), (0, 0, 255), 4)
        cv2.imwrite(str(out_dir / f"{path.stem}_box.jpg"), vis, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return {"file": path.name, **q, "quality_flags": flags, **c}


if __name__ == "__main__":
    src = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    imgs = sorted(src.glob("*.jpg"))
    if not imgs:
        sys.exit(f"[오류] 사진(*.jpg)을 찾지 못했습니다: {src.resolve()}\n"
                 '  → 예) python3 12_코드/preprocess/preprocess.py "../10_기록/01_사전검증(10.05)/검증작업/images" 12_코드/preprocess/out_imgs')
    rows = [process(p, out) for p in imgs]
    print(json.dumps(rows, ensure_ascii=False, indent=1))
