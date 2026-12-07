"""Private corpus intake. The problem and answer sheets are never model input."""

import csv
import hashlib
import io
import json
import os
import re
import stat
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

QUOTAS = dict(
    handwriting=80,
    formula=60,
    notes=50,
    multipage_pdf=40,
    graph=30,
    corrections=20,
    degraded=20,
)
SUBJECTS = (
    "공통수학1",
    "공통수학2",
    "대수",
    "미적분Ⅰ",
    "미적분Ⅱ",
    "확률과 통계",
    "기하",
)
MIMES = {"JPEG": "image/jpeg", "PNG": "image/png", "PDF": "application/pdf"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(value):
    return digest(
        json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    )


def private_dir(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        path.is_symlink()
        or path.stat().st_uid != os.getuid()
        or stat.S_IMODE(path.stat().st_mode) & 0o077
    ):
        raise ValueError(
            "output directory must be owned by the benchmark user with mode 0700"
        )


def write_json(path, value):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    tmp.replace(path)


def import_zip(archive, folder):
    private_dir(folder)
    if any(folder.iterdir()):
        raise ValueError("import destination must be empty")
    docs = []
    seen = set()
    with ZipFile(archive) as z:
        names = z.namelist()
        if (
            len(names) > 4000
            or len(set(names)) != len(names)
            or z.getinfo("manifest.csv").file_size > 2_000_000
        ):
            raise ValueError("invalid archive directory")
        rows = list(
            csv.DictReader(io.StringIO(z.read("manifest.csv").decode("utf-8-sig")))
        )
        if not 1 <= len(rows) <= 300:
            raise ValueError("expected 1..300 sample rows")
        for r in rows:
            sid = r["sample_id"]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", sid) or sid in seen:
                raise ValueError("invalid/duplicate sample ID")
            seen.add(sid)
            for col, prefix in (
                ("handwriting", "hand"),
                ("problem", "prob"),
                ("answer", "ans"),
            ):
                name = r[col]
                if not name or Path(name).name != name or "\\" in name:
                    raise ValueError("invalid manifest file name")
                if not 0 < z.getinfo(prefix + "/" + name).file_size <= 10 * 1024**2:
                    raise ValueError("source asset size outside limit")
            data = z.read("hand/" + r["handwriting"])
            from PIL import Image

            with Image.open(io.BytesIO(data)) as image:
                if image.format != "JPEG":
                    raise ValueError("handwriting must be JPEG")
                image.verify()
            path = folder / (sid + ".jpg")
            path.write_bytes(data)
            docs.append(
                dict(
                    id=sid,
                    file=path.name,
                    sha256=digest(data),
                    chapter=r["chapter"],
                    subject=None,
                    category=None,
                    approved_for_claude=False,
                )
            )
    out = folder / "documents.json"
    write_json(out, docs)
    return load(out)


def load(manifest):
    rows = json.loads(manifest.read_text("utf-8"))
    if not isinstance(rows, list) or not 1 <= len(rows) <= 300:
        raise ValueError("expected 1..300 documents")
    ids, hashes = set(), set()
    docs = []
    for row in rows:
        sid = row["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", sid) or sid in ids:
            raise ValueError("invalid/duplicate document ID")
        path = (manifest.parent / row["file"]).resolve()
        if (
            not path.is_relative_to(manifest.parent.resolve())
            or not 0 < path.stat().st_size <= 10 * 1024**2
        ):
            raise ValueError("document outside dataset or size limit")
        data = path.read_bytes()
        sha = digest(data)
        if sha in hashes or sha != row["sha256"]:
            raise ValueError("duplicate or changed document bytes")
        ids.add(sid)
        hashes.add(sha)
        if data.startswith(b"%PDF-"):
            import pymupdf

            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                if pdf.needs_pass:
                    raise ValueError("encrypted PDF")
                pages, mime = len(pdf), MIMES["PDF"]
        else:
            from PIL import Image

            with Image.open(io.BytesIO(data)) as image:
                pages, mime = 1, MIMES[image.format]
                image.verify()
        if (
            not 1 <= pages <= 20
            or row.get("category") == "multipage_pdf"
            and pages == 1
        ):
            raise ValueError("invalid page count/category")
        if row.get("category") not in (*QUOTAS, None) or row.get("subject") not in (
            *SUBJECTS,
            None,
        ):
            raise ValueError("unknown category/subject")
        if row.get("sub_type", "PROBLEM_SOLVING") not in (
            "PROBLEM_SOLVING",
            "CONCEPT_NOTE",
        ):
            raise ValueError("unknown submission type")
        truth = row.get("truth")
        if truth is not None and (
            not isinstance(truth, dict)
            or truth.get("human_reviewed") is not True
            or not isinstance(truth.get("pages"), list)
            or len(truth["pages"]) != pages
            or not all(isinstance(t, str) for t in truth["pages"])
        ):
            raise ValueError("truth requires a human-reviewed text per source page")
        docs.append({**row, "path": str(path), "pages": pages, "mime": mime})
    return docs


def inventory(docs):
    subjects = Counter(d.get("subject") or "unknown" for d in docs)
    cats = Counter(d.get("category") or "unknown" for d in docs)
    return dict(
        documents=len(docs),
        formats=dict(Counter(d["mime"] for d in docs)),
        subjects=dict(subjects),
        categories=dict(cats),
        category_deficit={k: max(0, n - cats[k]) for k, n in QUOTAS.items()},
        approved=sum(d.get("approved_for_claude") is True for d in docs),
        human_truth=sum(d.get("truth") is not None for d in docs),
        full_design=len(docs) == 300
        and cats == QUOTAS
        and all(42 <= subjects[s] <= 43 for s in SUBJECTS),
    )


def ordered(docs):
    # Deterministic round robin across annotated strata (or source chapter when not annotated).
    groups = defaultdict(list)
    for doc in sorted(docs, key=lambda d: d["sha256"]):
        groups[
            (
                doc.get("subject") or "",
                doc.get("category") or "",
                doc.get("chapter") or "",
            )
        ].append(doc)
    return [
        group[i]
        for i in range(max(map(len, groups.values())))
        for _, group in sorted(groups.items())
        if i < len(group)
    ]
