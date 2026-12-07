"""Connect the team's chosen model without binding the mapping database to a provider."""
import hashlib
import mimetypes
from pathlib import Path

from .core import MappingError


def load_images(question, asset_root, maximum_bytes=32_000_000):
    root = Path(asset_root).resolve()
    images = []
    total = 0
    for asset in question.get("assets", []):
        if asset.get("role") not in {"PROMPT", "EXPLANATION"}:
            continue
        path = (root / asset["file"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise MappingError("허용한 자산 폴더에 이미지가 없습니다.")
        total += path.stat().st_size
        if total > maximum_bytes:
            raise MappingError("이미지 묶음 크기를 줄여서 다시 처리하세요.")
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != asset.get("sha256"):
            raise MappingError("이미지 SHA-256이 등록 정보와 다릅니다.")
        mime = mimetypes.guess_type(str(path))[0]
        if mime not in {"image/png", "image/jpeg", "image/webp"}:
            raise MappingError("지원하지 않는 이미지 형식입니다.")
        images.append({"file": asset["file"], "sha256": asset["sha256"], "mimeType": mime, "bytes": content})
    return images


def run_model_job(mapper, job_id, predictor, asset_root=None):
    """predictor(stage, request, images) -> parsed dict; calls are synchronous."""
    request = mapper.model_request(job_id)
    question = request["question"]
    images = load_images(question, asset_root) if asset_root and question.get("assets") else []
    if request["imageDeliveryRequired"] and not images:
        raise MappingError("전사 대기 문항은 실제 문제 이미지를 모델에 전달해야 합니다.")
    if not request["allowedConceptCodes"]:
        unit_request = {**request, "unitCandidates": mapper.unit_catalog()}
        hint = predictor("UNIT", unit_request, images)
        mapper.submit_unit_hint(job_id, hint)
        request = mapper.model_request(job_id)
    if not request["allowedConceptCodes"]:
        raise MappingError("개념 후보 범위를 확보하지 못했습니다. 전사 또는 분류 검토가 필요합니다.")
    proposal = predictor("CONCEPT", request, images)
    mapper.submit_model_proposal(job_id, proposal)
    return mapper.job(job_id)
