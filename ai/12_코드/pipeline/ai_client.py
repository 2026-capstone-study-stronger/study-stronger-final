"""AI(Messages API) 호출 공통 모듈 — 전사·평가가 함께 쓴다 (10/27 프로토타입)

하는 일
  - 요청 보내기 (표준 라이브러리 urllib만 사용 → 서버에 추가 설치 없음)
  - 429·5xx·연결 끊김은 5·10·15초 기다렸다 다시 보냄
  - 응답 글에서 JSON만 꺼내기 (```json … ``` 로 감싸도 됨)
  - JSON Schema로 검증, 실패하면 1회 다시 요청 → 또 실패면 AIOutputInvalid (서버는 LLM_OUTPUT_INVALID로 기록)
  - 시스템 프롬프트 캐시(같은 규칙을 매번 보내므로 입력 비용 절감)
  - 사진 보내기 (image_block)
  - 가짜 모드: 키 없이 정해 둔 응답을 돌려줌 → 프론트·서버 연결을 키 받기 전에 먼저 해 볼 수 있음

설정 (환경 변수, 코드나 파일에 키를 쓰지 않는다)
  ANTHROPIC_API_KEY   API 키 (가짜 모드면 필요 없음)
  AI_MOCK=1           가짜 모드
  AI_MODEL            기본 claude-sonnet-5-5
  AI_API_VERSION      기본 2023-06-01
  ANTHROPIC_BASE_URL  시험용 가짜 서버 주소 (기본 https://api.anthropic.com)
  ANTHROPIC_WORKSPACE_ID  키를 특정 워크스페이스에 묶지 않고 만들었으면 필수 (없으면 400 오류). 워크스페이스용 키면 비워 둠

인증 헤더: Authorization: Bearer <키> (공식 문서 기준 표준. 예전 x-api-key도 지원되지만 둘 중 하나만 보냄)
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_MODEL = "claude-sonnet-5-5"


class AIOutputInvalid(Exception):
    """두 번 모두 스키마를 통과하지 못함 → 서버는 LLM_OUTPUT_INVALID로 처리."""

    def __init__(self, name, tries, usage=None):
        self.name, self.tries, self.usage = name, tries, usage or {}
        super().__init__(f"{name}: 모델 출력이 스키마를 통과하지 못함 ({tries[-1]['errors'][:2]})")


class AICallFailed(Exception):
    """네트워크·인증·요청 오류 (재시도 후에도 실패)."""


def extract_json(text: str):
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", t, re.S)
    if m:
        t = m.group(1)
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b < a:
        raise ValueError("응답에 JSON이 없음")
    return json.loads(t[a:b + 1])


def make_validator(schema_path: Path):
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    try:
        from jsonschema import Draft202012Validator
        v = Draft202012Validator(schema)
        return lambda o: [f"{list(e.path)}: {e.message[:120]}" for e in v.iter_errors(o)]
    except ImportError:
        print("[알림] jsonschema(4.x)가 없어 필수 키만 검사합니다. python3 -m pip install -U jsonschema", file=sys.stderr)
        req = schema.get("required", [])
        return lambda o: [f"필수 키 없음: {k}" for k in req if k not in o]


# 구조화 출력(output_config.format)이 받지 않는 키워드 → 보낼 때만 빼고, 받은 뒤 원래 스키마로 다시 검증한다
_STRICT_DROP = {"$schema", "$id", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
                "minLength", "maxLength", "maxItems", "format", "pattern", "description", "title",
                "if", "then", "else", "not", "const"}   # 조건부 규칙(채점 불가 출력 허용 등)은 받은 뒤 원래 스키마로 검사
# pattern·description도 뺀다: 10/27 실측에서 전사 스키마가 "compiled grammar is too large"로 거부됨.
# (형식 검사는 받은 뒤 원래 스키마로 그대로 한다)


# 모든 키를 required로 보내는 스키마 이름. 선택 키 하나마다 문법 상태 공간이 대략 두 배가 된다(공식 문서: 선택 키 합계 24개 제한,
# 'Make parameters required where possible'). 채점 스키마는 선택 키 16개 + 중첩이라 "compiled grammar is too large"(11/13 실측)
# → 모두 required로 보내고 모델이 기본값(빈 배열·null)을 직접 쓰게 한다. 검증은 받은 뒤 원래 스키마로 한다
REQUIRE_ALL = set(filter(None, os.environ.get("AI_STRICT_REQUIRE_ALL", "evaluation").split(",")))


def to_strict_schema(schema, require_all=False):
    """우리 JSON Schema → 구조화 출력용 스키마 (모든 object에 additionalProperties=false, 지원 안 되는 제약 제거).
    require_all: 모든 object의 properties를 required로 (문법 크기 줄이기)."""
    if isinstance(schema, list):
        return [to_strict_schema(x, require_all) for x in schema]
    if not isinstance(schema, dict):
        return schema
    out = {}
    for k, v in schema.items():
        if k in _STRICT_DROP:
            continue
        if k == "minItems":
            if v in (0, 1):
                out[k] = v
            elif isinstance(v, int) and v > 1:
                out[k] = 1
            continue
        if k in ("properties", "$defs", "definitions"):
            out[k] = {name: to_strict_schema(sub, require_all) for name, sub in v.items()}
        else:
            out[k] = to_strict_schema(v, require_all)
    t = out.get("type")
    if t == "object" or (isinstance(t, list) and "object" in t) or "properties" in out:
        out["additionalProperties"] = False
        if require_all and "properties" in out:
            out["required"] = list(out["properties"])
    return out


def image_block(jpeg_bytes: bytes, media_type="image/jpeg"):
    return {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                        "data": base64.b64encode(jpeg_bytes).decode("ascii")}}


class AIClient:
    def __init__(self, key=None, model=None, api_version=None, mock=None, mock_responder=None, timeout=180):
        self.mock = (os.environ.get("AI_MOCK") == "1") if mock is None else mock
        self.key = key or os.environ.get("ANTHROPIC_API_KEY")
        self.model = model or os.environ.get("AI_MODEL", DEFAULT_MODEL)
        self.api_version = api_version or os.environ.get("AI_API_VERSION", "2023-06-01")
        self.url = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/") + "/v1/messages"
        self.workspace_id = os.environ.get("ANTHROPIC_WORKSPACE_ID")
        self.mock_responder = mock_responder          # (kind) -> dict  가짜 모드에서 돌려줄 JSON
        self.timeout = timeout
        # 구조화 출력: 모델이 스키마에 맞는 JSON만 내도록 강제 (따옴표·역슬래시 때문에 JSON이 깨지는 문제 방지)
        self.structured = os.environ.get("AI_STRUCTURED", "1") != "0"
        self._no_structured = set()        # 서버가 거부한 스키마 이름 (그 스키마만 일반 모드로)
        if not self.mock and not self.key:
            raise AICallFailed("ANTHROPIC_API_KEY가 없습니다. export ANTHROPIC_API_KEY=... 또는 가짜 모드(AI_MOCK=1)")

    @property
    def mode(self):
        return "mock" if self.mock else "live"

    # ------------------------------------------------------------------
    def _post(self, body):
        headers = {"Authorization": f"Bearer {self.key}", "anthropic-version": self.api_version, "content-type": "application/json"}
        if self.workspace_id:
            headers["anthropic-workspace-id"] = self.workspace_id
        req = urllib.request.Request(self.url, data=json.dumps(body).encode("utf-8"), method="POST", headers=headers)
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                msg = e.read().decode("utf-8", "replace")[:300]
                if e.code in (429, 500, 502, 503, 529) and attempt < 3:
                    time.sleep(5 * (attempt + 1))
                    continue
                hint = ""
                if e.code == 400 and "workspace" in msg.lower():
                    hint = " → 워크스페이스에 묶이지 않은 키입니다. ANTHROPIC_WORKSPACE_ID를 설정하거나 워크스페이스용 키를 쓰세요"
                elif e.code in (401, 403):
                    hint = " → 키가 틀렸거나 권한이 없습니다 (ANTHROPIC_API_KEY 확인)"
                raise AICallFailed(f"HTTP {e.code}: {msg}{hint}")
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < 3:
                    time.sleep(5)
                    continue
                raise AICallFailed(f"연결 실패: {getattr(e, 'reason', e)}")

    def call(self, system: str, content, max_tokens=4000, schema=None, name="default"):
        """한 번 호출 → (응답 글, usage, stop_reason). content는 문자열 또는 블록 목록(사진 포함).
        schema를 주면 구조화 출력(output_config.format)으로 요청한다. 서버가 그 스키마를 거부(400)하면
        구조화 출력 없이 한 번 더 보낸다 (이후 이 클라이언트는 구조화 출력을 끈다)."""
        body = {"model": self.model, "max_tokens": max_tokens,
                "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                "messages": [{"role": "user", "content": content}]}
        if schema is not None and self.structured and name not in self._no_structured:
            body["output_config"] = {"format": {"type": "json_schema", "schema": to_strict_schema(schema, name in REQUIRE_ALL)}}
        try:
            resp = self._post(body)
        except AICallFailed as ex:
            if "output_config" in body and "HTTP 400" in str(ex):
                print(f"[알림] '{name}' 구조화 출력이 거부되어 일반 모드로 다시 보냅니다: {str(ex)[:160]}", file=sys.stderr)
                self._no_structured.add(name)
                body.pop("output_config")
                resp = self._post(body)
            else:
                raise
        text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
        return text, resp.get("usage", {}), resp.get("stop_reason")

    def ask_json(self, name: str, system: str, content, validate, max_tokens=4000, schema=None):
        """JSON을 받아 검증. 실패하면 1회 재시도. → (객체, 정보{tries, usage, mode})
        schema: 구조화 출력에 쓸 JSON Schema(dict). 검증은 validate(원래 스키마 전체)로 따로 한다."""
        if self.mock:
            o = self.mock_responder(name) if self.mock_responder else None
            if o is None:
                raise AICallFailed(f"가짜 모드에서 '{name}' 응답이 준비되지 않았습니다")
            errs = validate(o)
            if errs:
                raise AIOutputInvalid(name, [{"errors": errs}])
            return o, {"tries": 1, "usage": {}, "mode": "mock"}
        tries, usage = [], {}
        for attempt in range(2):
            ask = content
            if attempt and tries[-1]["errors"]:
                # 다시 물을 때 무엇이 틀렸는지 알려 준다 (같은 질문을 그대로 다시 보내면 같은 틀린 답이 나오기 쉬움, 11/13)
                note = ("[형식 검사 실패] 직전 응답이 아래 이유로 형식 검사를 통과하지 못했습니다. 내용 판단은 그대로 두고, "
                        "필수 키를 모두 채운 JSON만 다시 출력하세요.\n- " + "\n- ".join(str(e)[:200] for e in tries[-1]["errors"][:8]))
                ask = (content + "\n\n" + note) if isinstance(content, str) else list(content) + [{"type": "text", "text": note}]
            text, us, stop = self.call(system, ask, max_tokens, schema, name)
            for k, v in us.items():
                if isinstance(v, int):
                    usage[k] = usage.get(k, 0) + v
            try:
                o = extract_json(text)
                errs = validate(o)
            except Exception as ex:
                o, errs = None, [f"JSON 해석 실패: {ex}"]
            if errs and stop == "max_tokens":
                errs = [f"출력이 max_tokens({max_tokens})에서 잘림"] + errs
            tries.append({"stop_reason": stop, "errors": errs, "text": text[:2000] if errs else None})
            if not errs:
                return o, {"tries": len(tries), "usage": usage, "mode": "live"}
        raise AIOutputInvalid(name, tries, usage)
