"""Worker-only PDF reader. Never send document text or images off the machine."""
from collections import defaultdict
from dataclasses import dataclass
import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time

import pymupdf
from PIL import Image

from pdf_page_mapping import MAX_BOOK_PAGE, page_row


@dataclass(frozen=True)
class Mark:
    number: int
    x: float
    y: float


def number(text):
    match = re.fullmatch(r'[-–—]?\s*([1-9][0-9]{0,3})\s*[-–—]?', text.strip())
    return int(match[1]) if match else None


def line_marks(words, width, height):
    """Accept an isolated number, not the number token inside 'Chapter 2' or '3.'."""
    lines = defaultdict(list)
    for x0, y0, x1, y1, text, block, line, *_ in words:
        lines[block, line].append((x0, y0, x1, y1, text))
    marks = []
    for line in lines.values():
        groups = []
        for word in sorted(line):
            if not groups or word[0] - groups[-1][-1][2] > width * .20:
                groups.append([])
            groups[-1].append(word)
        for group in groups:
            n = number(' '.join(w[4] for w in group))
            if n and not 1900 <= n <= 2099:
                marks.append(Mark(n, (group[0][0] + group[-1][2]) / (2 * width),
                                  (group[0][1] + group[0][3]) / (2 * height)))
    return marks


def ocr_margins(page, clips, executable, timeout):
    # Run one sparse OCR pass over the isolated regions of a page. A strip
    # with a running title can otherwise merge its folio into a long text line.
    tiles = []
    height = 0
    for clip in clips:
        scale = min(3.0, 800 / clip.width, 240 / clip.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=clip,
                              colorspace=pymupdf.csGRAY, alpha=False, annots=False)
        image = Image.frombytes('L', (pix.width, pix.height), pix.samples)
        if image.getextrema()[0] > 220:
            continue
        tiles.append((height, image, pix.x, pix.y, scale))
        height += pix.height + 28
    if not tiles:
        return []
    combined = Image.new('L', (max(tile[1].width for tile in tiles) + 28, height + 14), 255)
    for top, image, *_ in tiles:
        combined.paste(image, (14, top + 14))
    encoded = io.BytesIO()
    combined.save(encoded, format='PNG')
    process = subprocess.run(
        [executable, 'stdin', 'stdout', '-l', 'eng', '--psm', '11', '--dpi', '220',
         '-c', 'tessedit_char_whitelist=0123456789–—-', 'tsv'],
        input=encoded.getvalue(), capture_output=True, check=True,
        timeout=timeout, env={**os.environ, 'OMP_THREAD_LIMIT': '1'})
    words = []
    for row in csv.DictReader(io.StringIO(process.stdout.decode('utf-8', 'replace')),
                              delimiter='\t', quoting=csv.QUOTE_NONE):
        if row['level'] != '5' or not row['text'] or float(row['conf']) < 30:
            continue
        px, py = int(row['left']), int(row['top']) - 14
        for tile, image, left, top, scale in tiles:
            if tile <= py < tile + image.height:
                x, y = (left + px - 14) / scale, (top + py - tile) / scale
                words.append((x, y, x + int(row['width']) / scale, y + int(row['height']) / scale,
                              row['text'], (row['block_num'], row['par_num']), row['line_num']))
                break
    return line_marks(words, page.rect.width, page.rect.height)


def evidence(page, label, decimal, executable, deadline, warnings):
    if label is not None and decimal is None:
        return label, decimal, [], 'NON_DECIMAL_LABEL'
    # PyMuPDF text is in unrotated coordinates, pixmaps in displayed coordinates.
    # Don't silently compare positions in different coordinate frames.
    if page.rotation:
        return label, decimal, [], 'UNSUPPORTED_ROTATION'
    w, h = page.rect.width, page.rect.height
    clips = [pymupdf.Rect(0, 0, w, .12 * h), pymupdf.Rect(0, .88 * h, w, h)]
    marks = [m for clip in clips for m in line_marks(page.get_text('words', clip=clip), w, h)]
    if marks:
        return label, decimal, marks, 'TEXT'
    if not page.get_image_info():  # no raster layer to OCR
        return label, decimal, [], 'NO_NUMBER'
    if not executable:
        warnings.add('OCR_UNAVAILABLE')
        return label, decimal, [], 'OCR_UNAVAILABLE'
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        warnings.add('OCR_BUDGET_REACHED')
        return label, decimal, [], 'NO_NUMBER'
    positions = ((.02, .24), (.36, .64), (.76, .98))
    ocr_clips = [pymupdf.Rect(left * w, top * h, right * w, bottom * h)
                 for top, bottom in ((0, .14), (.86, 1)) for left, right in positions]
    try:
        marks = ocr_margins(page, ocr_clips, executable, min(4, remaining))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, RuntimeError):
        warnings.add('OCR_FAILED')
    return label, decimal, marks, 'OCR' if marks else 'NO_NUMBER'


def support_score(observations, index, mark):
    """Score matching numbers in the same or mirrored position across pages."""
    score = 0
    for j in (index - 1, index + 1):
        if not 0 <= j < len(observations):
            continue
        distances = []
        for other in observations[j][2]:
            if other.number - mark.number != j - index:
                continue
            y = abs(other.y - mark.y)
            x = min(abs(other.x - mark.x), abs(1 - other.x - mark.x))
            if y < .035 and x < .12:
                distances.append(x + y)
        if distances:
            score += 2 - min(distances)
    return score


def resolve(observations):
    rows = []
    for i, (label, decimal, marks, source) in enumerate(observations):
        numbers = sorted({m.number for m in marks})
        kw = {'label': label}
        if len(numbers) > 1:
            left, right = min(marks, key=lambda m: m.x), max(marks, key=lambda m: m.x)
            spread = (len(numbers) == 2 and right.number == left.number + 1
                      and right.x - left.x > .32 and abs(left.y - right.y) < .04)
            ranked = sorted(
                ((max(support_score(observations, i, m) for m in marks if m.number == n), n)
                 for n in numbers), reverse=True)
            strongest, runner_up = ranked[:2]
            uniquely_supported = strongest[0] > 0 and (
                runner_up[0] == 0 or strongest[0] - runner_up[0] > .35)
            if spread:
                row = page_row(i + 1, numbers, reason='POSSIBLE_SPREAD', method=source, **kw)
            elif decimal in numbers:
                row = page_row(i + 1, [decimal], method='PAGE_LABEL', confidence='CORROBORATED',
                               review=False, **kw)
            elif label is None and uniquely_supported:
                row = page_row(i + 1, [strongest[1]], method=source, confidence='CORROBORATED',
                               review=False, **kw)
            else:
                row = page_row(i + 1, reason='MULTIPLE_CANDIDATES', method=source, **kw)
        elif numbers:
            agrees = decimal == numbers[0]
            corroborated = any(support_score(observations, i, m) for m in marks)
            conflict = label is not None and not agrees
            confident = (agrees or corroborated) and not conflict
            if source == 'OCR' and not confident and not conflict:
                row = page_row(i + 1, method=source, reason='NO_NUMBER', **kw)
            else:
                row = page_row(i + 1, numbers, method='PAGE_LABEL' if agrees else source,
                               confidence='CORROBORATED' if confident else 'LOW', review=not confident,
                               reason=None if confident else 'LABEL_CONFLICT' if conflict else 'ISOLATED', **kw)
        elif decimal:
            row = page_row(i + 1, [decimal], method='PAGE_LABEL', reason='UNVERIFIED_LABEL', **kw)
        else:
            row = page_row(i + 1, reason='NON_DECIMAL_LABEL' if label is not None else source, **kw)
        rows.append(row)

    # Bridge at most two completely unnumbered pages between corroborated observations.
    trusted = [i for i, r in enumerate(rows) if not r['needsConfirmation']]
    for left, right in zip(trusted, trusted[1:]):
        gap = right - left
        if (2 <= gap <= 3 and rows[right]['bookPages'][0] - rows[left]['bookPages'][0] == gap
                and all(r['reason'] == 'NO_NUMBER' for r in rows[left + 1:right])):
            for j in range(left + 1, right):
                rows[j] = page_row(j + 1, [rows[left]['bookPages'][0] + j - left], method='CONTINUITY',
                                   confidence='INFERRED', reason='BOUNDED_GAP')
    return rows


def analyze(content, expected_pages, *, ocr_seconds=90):
    executable = shutil.which('tesseract')
    deadline = time.monotonic() + ocr_seconds
    observations, warnings = [], set()
    with pymupdf.open(stream=content, filetype='pdf') as doc:
        if doc.needs_pass or doc.page_count != expected_pages:
            raise ValueError('source metadata mismatch')
        rules = {r['startpage']: r for r in doc.get_page_labels()}
        rule = None
        for index, page in enumerate(doc):  # only the library boundary is zero-based
            rule = rules.get(index, rule)
            label = (page.get_label()[:128] or None) if rule is not None else None
            decimal = None
            if rule and rule.get('style') == 'D' and not rule.get('prefix'):
                n = rule.get('firstpagenum', 1) + index - rule['startpage']
                decimal = n if 1 <= n <= MAX_BOOK_PAGE else None
            observations.append(evidence(page, label, decimal, executable, deadline, warnings))
    return {'pages': resolve(observations), 'warnings': sorted(warnings)}


if __name__ == '__main__':
    from contextlib import redirect_stdout
    import resource
    # Limit the parser and its OCR children; the parent enforces a wall clock deadline.
    soft, _ = resource.getrlimit(resource.RLIMIT_AS)
    cap = 1024**3 if soft == resource.RLIM_INFINITY else min(1024**3, soft)
    resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
    with redirect_stdout(sys.stderr):
        result = analyze(sys.stdin.buffer.read(), int(sys.argv[1]))
    json.dump(result, sys.stdout)
