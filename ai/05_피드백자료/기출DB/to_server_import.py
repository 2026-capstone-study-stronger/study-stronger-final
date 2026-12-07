"""검사 통과한 기출 파일 → 서버 import_questions.py 입력 파일.

    python to_server_import.py 기출.json 서버용.json                  # 지금 서버 형식 (12개 필드만)
    python to_server_import.py 기출.json 서버용.json --with-new-fields  # 서버에 attribute 추가된 뒤

- 지금 서버 importer는 등록 즉시 ACTIVE로 넣으므로 status=ACTIVE 문항만 내보낸다 (DRAFT를 넣으면 학생에게 바로 보임).
  서버에 status 입력이 생기면 --with-new-fields 로 DRAFT까지 넣어 서버에서 검수 대기로 보관
- 지금 서버는 모르는 필드를 거부(extra='forbid')하므로 기본은 추가 제안 필드를 뗀다
- 이미지는 이 파일에 들어가지 않는다. images/ 폴더는 서버 file_assets 등록 단계에서 따로 올린다
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

SERVER_FIELDS = ["sourceKey", "version", "sourceType", "sourceMetadata", "subjectCode", "unitCode", "conceptCodes",
                 "format", "prompt", "choices", "correctAnswer", "explanation"]
NEW_FIELDS = ["examSource", "correctRate", "correctRateSource", "correctRateSourceUrl", "aiDifficultyEstimate", "typeCode",
              "typeNameRaw", "misconceptionIds", "assets", "status", "review"]


def convert(items, with_new=False):
    keep = SERVER_FIELDS + (NEW_FIELDS if with_new else [])
    return [{k: q[k] for k in keep if k in q} for q in items if with_new or q["status"] == "ACTIVE"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--with-new-fields", action="store_true")
    a = ap.parse_args()
    here = Path(__file__).resolve().parent
    r = subprocess.run([sys.executable, str(here / "validate_questions.py"), a.src])
    if r.returncode != 0:
        sys.exit("검사 오류가 있어 내보내지 않습니다.")
    items = json.loads(Path(a.src).read_text(encoding="utf-8"))
    out = convert(items, a.with_new_fields)
    Path(a.dst).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"서버용 {len(out)}개 저장 (지금 형식이면 ACTIVE만, 전체 {len(items)}개): {a.dst}")


if __name__ == "__main__":
    main()
