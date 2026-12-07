"""전사 단계 — 사진 → (품질 검사·여백 자르기) → AI 전사 → 전사 JSON (10/27 프로토타입)

피그마 「산출물 제출」 다음 단계. 결과는 「읽은 내용 확인」 화면과 평가 단계의 입력이 된다.

  prepare_image(사진)        품질 검사(quality_flags) + 글씨 영역 자르기 + 모델 크기로 줄이기 → JPEG
  transcribe(사진들, client) 사진(쪽) 최대 20장을 5장씩 나눠 전사 → 합쳐서 06 스키마 모양 전사 JSON
                             bbox(블록 위치)는 자른 사진 기준으로 오므로, 원본 사진 기준 비율로 되돌려 놓는다.

사진은 파일 경로 또는 bytes(업로드된 파일 내용) 둘 다 받는다.
PDF는 preprocess.pdf_to_images()로 쪽마다 JPEG로 바꿔서 넘긴다 (서버 워커, 11/5 연동 결정 D5).

여러 묶음 합치기 (11/5 연동, A2)
  - 묶음마다 모델은 1쪽부터 센다 → 블록 ID·page를 실제 쪽 번호로 바꾼다 (p2-b3 → p7-b3).
  - 묶음 첫 문항의 번호가 없으면(null) 앞 묶음 마지막 문항이 이어지는 것으로 보고 합친다.
  - 같은 문항 번호가 앞 묶음에도 있으면 그 문항에 블록을 이어 붙인다.
"""
from __future__ import annotations

import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from contextvars import copy_context
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
ROOT = CODE.parent
sys.path.insert(0, str(CODE / "preprocess"))
sys.path.insert(0, str(HERE))

from ai_client import image_block, make_validator  # noqa: E402

PROMPT = ROOT / "02_프롬프트" / f"prompt_transcription_v{os.environ.get('AI_TRANSCRIBE_PROMPT', '0.2')}.md"   # 11/26 v0.2: 잘린 문항(in_frame)
SCHEMA = ROOT / "03_JSON_Schema" / "06_llm_transcription_output.schema.json"
MAX_IMAGES = 20                     # 서버 제출 한도: 전체 합계 20쪽 (11/5 연동)
CHUNK = 5                           # 한 번 호출에 넣는 쪽 수 (출력 16000 토큰 안에 들어가게)
MAX_BYTES = 10 * 1024 * 1024        # 파일당 10MB
RETAKE_FLAGS = {"BLURRY", "LOW_RES"}   # 다시 찍기 권장 (나머지는 경고만, 채점은 계속)


def _cv2():
    import cv2
    import numpy as np
    return cv2, np


def load_image(src):
    cv2, np = _cv2()
    if isinstance(src, (bytes, bytearray)):
        if len(src) > MAX_BYTES:
            raise ValueError("사진 한 장이 10MB를 넘습니다")
        img = cv2.imdecode(np.frombuffer(bytes(src), np.uint8), cv2.IMREAD_COLOR)
    else:
        if Path(src).stat().st_size > MAX_BYTES:
            raise ValueError(f"사진 한 장이 10MB를 넘습니다: {src}")
        img = cv2.imread(str(src))
    if img is None:
        raise ValueError("사진을 읽을 수 없습니다 (JPG/PNG만 지원)")
    return img


def prepare_image(src) -> dict:
    """품질 검사 + 여백 자르기 + 모델이 보는 크기로 줄이기. 결과 JPEG와 좌표 변환 정보를 돌려준다."""
    import preprocess as pp
    cv2, _ = _cv2()
    img = load_image(src)
    h, w = img.shape[:2]
    q = pp.measure(img)
    flags = pp.quality_flags(q)
    x0, y0, x1, y1 = pp.content_box(img)
    crop = img[y0:y1, x0:x1]
    mv = pp.model_view(x1 - x0, y1 - y0)
    if mv["scale"] < 1:
        crop = cv2.resize(crop, (mv["w"], mv["h"]), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise ValueError("사진 변환 실패")
    before = pp.model_view(w, h)["tokens"]
    return {"jpeg": buf.tobytes(), "width": w, "height": h, "box": [int(x0), int(y0), int(x1), int(y1)],
            "quality_flags": flags, "retake_recommended": bool(set(flags) & RETAKE_FLAGS),
            "quality": {k: q[k] for k in ("sharpness", "background", "contrast", "char_height_px")},
            "tokens_before": before, "tokens_after": mv["tokens"]}


def to_original_bbox(bbox, prep):
    """자른 사진 기준 비율 bbox → 원본 사진 기준 비율."""
    if not bbox or len(bbox) != 4:
        return None
    x0, y0, x1, y1 = prep["box"]
    cw, ch, W, H = x1 - x0, y1 - y0, prep["width"], prep["height"]
    out = [(x0 + bbox[0] * cw) / W, (y0 + bbox[1] * ch) / H, (x0 + bbox[2] * cw) / W, (y0 + bbox[3] * ch) / H]
    return [round(min(1.0, max(0.0, v)), 3) for v in out]


def load_system_prompt():
    text = PROMPT.read_text(encoding="utf-8")
    return text.split("## [System]", 1)[1].strip()


def _transcribe_chunk(preps, client, schema, validate) -> tuple[dict, dict]:
    """사진 최대 CHUNK장 → 전사 1회 (page·block_id는 이 묶음 안에서 1부터)."""
    content = []
    for i, p in enumerate(preps, 1):
        content.append({"type": "text", "text": f"{i}쪽"})
        content.append(image_block(p["jpeg"]))
    content.append({"type": "text", "text": f"위 사진 {len(preps)}장을 규칙대로 전사하고 JSON만 출력하세요."})
    # 사진 한 장 전사에 출력 약 5~6천 토큰 (10/27 실측) → 여유 있게 16000
    tr, info = client.ask_json("transcription", load_system_prompt(), content, validate, max_tokens=16000, schema=schema)
    for it in tr["items"]:
        for b in it["student_blocks"]:
            page = b.get("page", 1)
            if b.get("bbox") and 1 <= page <= len(preps):
                b["bbox"] = to_original_bbox(b["bbox"], preps[page - 1])
    return tr, info


def _renumber(tr, offset):
    """묶음 안 쪽 번호 → 실제 쪽 번호."""
    if not offset:
        return
    for it in tr["items"]:
        for b in it["printed_blocks"] + it["student_blocks"]:
            page = b.get("page", 1) + offset
            b["page"] = page
            b["block_id"] = re.sub(r"^p\d+-", f"p{page}-", b["block_id"])


def merge_chunks(parts: list[dict]) -> dict:
    """묶음별 전사 → 하나로. 이어지는 문항(번호 null로 시작)과 같은 번호 문항은 합친다."""
    out = {"quality_flags": [], "items": []}
    for k, tr in enumerate(parts):
        for f in tr.get("quality_flags", []):
            if f not in out["quality_flags"]:
                out["quality_flags"].append(f)
        for j, it in enumerate(tr["items"]):
            label = it.get("item_label")
            target = None
            if k > 0 and j == 0 and label is None and out["items"]:
                target = out["items"][-1]
            elif label is not None:
                target = next((x for x in out["items"] if x.get("item_label") == label), None)
            if target is None:
                out["items"].append(it)
            else:
                target["printed_blocks"] += it["printed_blocks"]
                target["student_blocks"] += it["student_blocks"]
                if it.get("in_frame", "FULL") == "FULL":     # 다음 장으로 이어진 문항: 한쪽이라도 온전하면 온전한 문항
                    target["in_frame"], target["cut_reason"] = "FULL", None
    return out


def split_cut_off(tr: dict) -> dict:
    """사진 경계에 걸린 조각(in_frame=CUT_OFF, 규칙 12)과 학생 풀이가 없는 인쇄물 문항을 채점 대상(items)에서 빼 excluded_items로 옮긴다 (11/26).
    모든 문항이 CUT_OFF이면 아무것도 빼지 않는다 (채점할 문항이 하나도 없어지는 것보다 채점하고 확인 필요로 두는 편이 낫다).
    서버는 items만 채점하므로 서버 코드를 바꾸지 않아도 잘린 조각이 C를 받지 않는다."""
    def why(it):
        if it.get("in_frame") == "CUT_OFF":
            return "CUT_OFF"
        if not it["student_blocks"]:              # 인쇄된 글만 있고 학생이 쓴 것이 없음 (예: 사진 아래 '대표 기출 문제', 11/26 실측)
            return "NO_STUDENT_WORK"              # → 채점하면 REJECTED NO_HANDWRITING인데, 서버는 실패 문항이 하나라도 있으면 작업 전체를 실패 처리
        return None
    cut = [it for it in tr["items"] if why(it)]
    keep = [it for it in tr["items"] if not why(it)]
    tr.setdefault("excluded_items", [])
    if cut and keep:
        tr["items"] = keep
        tr["excluded_items"] += [{"item_label": it.get("item_label"), "reason": why(it),
                                  "note": it.get("cut_reason") or ("학생이 쓴 풀이가 없음" if why(it) == "NO_STUDENT_WORK" else ""),
                                  "pages": sorted({b.get("page", 1) for b in it["printed_blocks"] + it["student_blocks"]}) or [1],
                                  "student_block_count": len(it["student_blocks"])} for it in cut]
    for it in tr["items"]:
        it.setdefault("in_frame", "FULL")
    return tr


def _chunk_outputs(preps, client, schema, validate, concurrency):
    starts = list(range(0, len(preps), CHUNK))
    if concurrency == 1 or len(starts) == 1:
        for start in starts:
            yield start, _transcribe_chunk(preps[start:start + CHUNK], client, schema, validate)
        return
    pool = ThreadPoolExecutor(max_workers=min(concurrency, len(starts)), thread_name_prefix='ai-transcribe')
    try:
        # Consume results in source order so continuation merging and offsets match.
        futures = [(start, pool.submit(copy_context().run, _transcribe_chunk, preps[start:start + CHUNK], client, schema, validate))
                   for start in starts]
        for start, future in futures:
            yield start, future.result()
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def transcribe(images, client, preps=None) -> tuple[dict, list[dict], dict]:
    """사진들 → (전사 JSON, 사진별 전처리 정보, 호출 정보). 5장 넘으면 나눠 부르고 합친다."""
    if not images:
        raise ValueError("사진이 없습니다")
    if len(images) > MAX_IMAGES:
        raise ValueError(f"사진(쪽)은 최대 {MAX_IMAGES}장입니다")
    # The caller opts into concurrent provider requests.
    concurrency = getattr(client, 'transcription_concurrency', 1)
    if isinstance(concurrency, bool) or not isinstance(concurrency, int) or not 1 <= concurrency <= 4:
        raise ValueError('transcription_concurrency must be an integer from 1 to 4')
    preps = preps or [prepare_image(x) for x in images]
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    validate = make_validator(SCHEMA)
    parts, info = [], {"usage": {}, "calls": 0}
    with closing(_chunk_outputs(preps, client, schema, validate, concurrency)) as chunks:
        for start, (tr_k, info_k) in chunks:
            _renumber(tr_k, start)
            parts.append(tr_k)
            info["calls"] += 1
            for k, v in info_k.get("usage", {}).items():
                info["usage"][k] = info["usage"].get(k, 0) + v
            for k, v in info_k.items():
                if k != "usage":
                    info.setdefault(k, v)
    tr = merge_chunks(parts)

    # 서버 품질 검사 결과를 합친다
    flags = tr["quality_flags"]
    for p in preps:
        for f in p["quality_flags"]:
            if f not in flags:
                flags.append(f)
    for it in tr["items"]:
        for b in it["student_blocks"]:
            # 빈 줄 정리 (전사가 줄 사이에 빈 줄을 넣는 경우가 있음 → 확인 화면 줄 번호가 어긋나지 않게)
            b["content"] = "\n".join(l for l in b["content"].split("\n") if l.strip())
            b.setdefault("role", "ATTEMPT")
            # 보기 체크는 답 표시 → SELF_MARK로 잘못 붙이면 최종 답을 못 찾으므로 바로잡는다 (10/27 실측)
            if b["role"] == "SELF_MARK" and re.search(r"\[보기[^\]]*(체크|동그라미|표시|V)", b["content"]):
                b["role"], b["role_evidence"] = "ATTEMPT", ""
            b.setdefault("role_evidence", "")
    split_cut_off(tr)
    tr["page_count"] = len(preps)
    info["tokens_image_saved"] = sum(p["tokens_before"] - p["tokens_after"] for p in preps)
    return tr, [{k: v for k, v in p.items() if k != "jpeg"} for p in preps], info
