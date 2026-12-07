"""Resumable private EBSi/KICE math collection, with the existing v0.3 contract.

Network discovery/download and preparation are separate from administrator import.
No collection command approves questions or replaces existing versions.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import re
import time
import unicodedata

import httpx
import pymupdf as fitz


LIST_URL = 'https://www.ebsi.co.kr/ebs/xip/xipc/previousPaperListAjax.ajax'
DOWNLOAD_ROOT = 'https://wdown.ebsi.co.kr/W61001/01exam'
TRACKS = {'140119': 'PROB', '140120': 'CAL2', '140121': 'GEO',
          '61001': 'GA', '61007': 'NA'}
CIRCLED = dict(zip('①②③④⑤', '12345'))
CIRCLED.update(zip('⓵⓶⓷⓸⓹', '12345'))
CIRCLED.update(zip('➀➁➂➃➄', '12345'))
HWP_DIGITS = str.maketrans(dict(zip('\ue03d\ue034\ue035\ue036\ue037\ue038\ue039\ue03a\ue03b\ue03c', '0123456789')))


def digest_file(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.part')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)


def parse_listing(text, year):
    """Read only the public download buttons; do not invoke login or tracking calls."""
    rows = []
    for block in text.split('<div class="qus_box math">')[1:]:
        title = html.unescape(re.search(r'<div class="qus_tit">(.*?)</div>', block, re.S)[1])
        title = ' '.join(re.sub('<[^>]*>', '', title).split())
        calls = {}
        for name, args in re.findall(r'onclick="(goDownLoad\w+)\((.*?)\);?"', block):
            calls[name] = re.findall(r"'([^']*)'", html.unescape(args))
        p = calls.get('goDownLoadP')
        if not p or p[5] not in TRACKS or p[6] != '0' or '짝수형' in title:
            continue
        if '평가원' not in title and '대학수학능력시험' not in title:
            continue
        date_digits = p[2][:8]
        month = int(date_digits[4:6])
        final = '대학수학능력시험' in title
        mock_month = re.search(r'(\d+)월\s*모평', title)
        if not final and (not mock_month or int(mock_month[1]) not in (6, 9)):
            continue
        if int(date_digits[:4]) != year:
            raise ValueError('Unexpected year in EBS listing')
        explanation = calls.get('goDownLoadH')
        if not explanation:
            raise ValueError(f'Missing solution PDF: {title}')
        # Keep the named exam month independently of the actual administration date.
        # For example, the 2021 CSAT was held in December.
        exam_month = 11 if final else int(mock_month[1])
        rows.append(dict(
            title=title, calendarYear=year, schoolYear=year + 1,
            month=exam_month, examDate=f'{date_digits[:4]}-{date_digits[4:6]}-{date_digits[6:]}',
            examKind='CSAT' if final else 'MOCK', track=TRACKS[p[5]],
            irecord=p[2], subjectId=p[5], paperId=p[8] if len(p) > 8 else None,
            formCode=p[6], questionUrl=DOWNLOAD_ROOT + p[0],
            explanationUrl=DOWNLOAD_ROOT + explanation[0],
            answerUrl=(calls.get('goDownLoadJ') or [None])[0],
        ))
    identities = [(r['examDate'], r['track']) for r in rows]
    if len(set(identities)) != len(identities):
        raise ValueError('Duplicate paper in listing')
    total = re.search(r'<em class="tot">(\d+)개</em>', text)
    if total and int(total[1]) != len(text.split('<div class="qus_box math">')) - 1:
        raise ValueError('Listing pagination needs to be fetched in full')
    return rows


def fetch_bytes(url):
    for attempt in range(4):
        try:
            r = httpx.get(url, timeout=60, follow_redirects=True,
                          headers={'User-Agent': 'StudyStronger-ResearchCollector/1.0'})
            r.raise_for_status()
            return r.content
        except (httpx.HTTPError, OSError):
            if attempt == 3:
                raise
            time.sleep(1 + attempt)


def discover(root, start, end):
    snapshot_dir = root / 'source_snapshots'
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    papers = []
    for year in range(start, end + 1):
        path = snapshot_dir / f'ebsi-math-{year}.html'
        if not path.exists():
            params = dict(targetCd='D300', yearList=str(year), monthList='06,08,09,11,12',
                          arOrd='2', subjIdList='140119,140120,140121,mathPast',
                          sort='recent', currentPage='1')
            url = str(httpx.URL(LIST_URL, params=params))
            path.write_bytes(fetch_bytes(url))
        rows = parse_listing(path.read_text('utf-8'), year)
        if not rows:
            raise ValueError(f'No math papers found for {year}')
        for row in rows:
            row['listingSnapshot'] = str(path.relative_to(root))
            row['listingSha256'] = digest_file(path)
        papers.extend(rows)
        print(json.dumps({'discovered': year, 'papers': len(rows)}), flush=True)
    save_json(root / 'papers.json', papers)
    return papers


def download_paper(root, paper):
    result = dict(paper)
    for role in ('question', 'explanation'):
        url = paper[role + 'Url']
        name = f"originals/{paper['irecord']}-{paper['track']}-{role}.pdf"
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            raw = fetch_bytes(url)
            if not raw.startswith(b'%PDF-'):
                raise ValueError(f'Expected PDF: {url}')
            tmp = path.with_suffix('.part')
            tmp.write_bytes(raw)
            tmp.replace(path)
        with fitz.open(path) as doc:
            if doc.is_encrypted or not len(doc):
                raise ValueError(f'Invalid PDF: {name}')
            result[role + 'Original'] = dict(file=name, sha256=digest_file(path),
                                           sourceUrl=url, pages=len(doc), kind=role.upper())
    return result


def download(root):
    papers = json.loads((root / 'papers.json').read_text('utf-8'))
    results = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for result in pool.map(lambda p: download_paper(root, p), papers):
            results.append(result)
            print(json.dumps({'downloaded': result['irecord'], 'track': result['track']},
                             ensure_ascii=False), flush=True)
    save_json(root / 'papers_downloaded.json', results)
    return results


def answer_tables(doc, track=None):
    """Require a complete ordered table, never scrape numbers from solution prose."""
    answers, evidence, tables = {}, {}, []
    for page_no, page in enumerate(doc, 1):
        for col in (0, 1):
            rect = fitz.Rect(col * page.rect.width / 2, 0,
                             (col + 1) * page.rect.width / 2, page.rect.height)
            text = page.get_text(clip=rect, sort=True).translate(HWP_DIGITS)
            labels = list(re.finditer(r'(\d{1,2})\.', text))
            consumed = 0
            for start, label in enumerate(labels):
                first = int(label[1])
                if start < consumed or first not in (1, 23):
                    continue
                table = {}
                for index in range(start, len(labels)):
                    m = labels[index]
                    n = int(m[1])
                    if n != first + len(table) or n > 30:
                        break
                    end = labels[index + 1].start() if index + 1 < len(labels) else len(text)
                    raw = text[m.end():end].strip()
                    token = re.match('([' + ''.join(CIRCLED) + r']|\d{1,3})(?:\s|$)', raw)
                    if not token:
                        break
                    table[n] = CIRCLED.get(token[1], token[1])
                if set(table) not in (set(range(1, 23)), set(range(1, 31)), set(range(23, 31))):
                    continue
                tables.append((page_no, table, text[:label.start()]))
                consumed = start + len(table)
    common = [t for t in tables if 1 in t[1]]
    electives = [t for t in tables if 1 not in t[1]]
    selected = list(common)
    if len(electives) == 1:
        selected += electives
    elif len(electives) == 3 and track in ('PROB', 'CAL2', 'GEO'):
        selected.append(electives[('PROB', 'CAL2', 'GEO').index(track)])
    elif electives:
        raise ValueError(f'Cannot uniquely select elective tables in {doc.name}')
    for page_no, table, heading in selected:
        for n, value in table.items():
            if n in answers and answers[n] != value:
                raise ValueError('Conflicting answer tables in one solution PDF')
            answers[n] = value
            evidence[n] = {'page': page_no, 'method': 'PDF_ORDERED_ANSWER_TABLE',
                           'electiveTableCount': len(electives), 'track': track}
    return answers, evidence


def question_segments(doc, overrides=None):
    segments = []
    for page_no, page in enumerate(doc, 1):
        w, h = page.rect.width, page.rect.height
        columns = defaultdict(list)
        for word in page.get_text('words'):
            if not re.fullmatch(r'\d{1,2}\.', word[4]):
                continue
            if not .04 * w < word[0] < .57 * w:
                continue
            n = int(word[4][:-1])
            if 1 <= n <= 30:
                columns[int(word[0] >= w / 2)].append((n, word[0], word[1]))
        for col, anchors in columns.items():
            anchors.sort(key=lambda a: a[2])
            for index, (n, x, y) in enumerate(anchors):
                left = .09 * w if col == 0 else .51 * w
                right = .495 * w if col == 0 else .92 * w
                top = max(.105 * h, y - .035 * h)
                bottom = anchors[index + 1][2] - .035 * h if index + 1 < len(anchors) else .91 * h
                rect = fitz.Rect(left, top, right, bottom)
                if rect.height < .05 * h:
                    raise ValueError('Question crop too small')
                text = page.get_text(clip=rect)
                segments.append(dict(number=n, page=page_no,
                    crop=[left / w, top / h, right / w, bottom / h],
                    rawText=text, boundaryMethod='PDF_NUMBER_ANCHORS'))
    if not segments and overrides:
        for row in overrides:
            page = doc[row['page'] - 1]
            rect = fitz.Rect([v * (page.rect.width if i % 2 == 0 else page.rect.height)
                              for i, v in enumerate(row['crop'])])
            segments.append(dict(row, rawText=page.get_text(clip=rect),
                                 boundaryMethod='AI_VISUAL_PAGE_BOUNDARIES'))
    if sorted(s['number'] for s in segments) != list(range(1, 31)):
        raise ValueError('Expected exactly one region for each question 1..30')
    return sorted(segments, key=lambda s: s['number'])


def repair_hangul(text):
    """Repair the observed HCR Batang ToUnicode offset; retain the raw PDF too."""
    if '㱲㛲㘮⊚' not in text:
        return text
    return ''.join(chr(ord(ch) + 0x912A)
                   if 0x1AD6 <= ord(ch) <= 0x4679 and ch not in CIRCLED else ch
                   for ch in text)


def solution_sections(doc, track):
    sections, run = [], -1
    header = re.compile(r'(?:(\d{1,2})\.\s*출제\s*의도|출제\s*의도\s*(\d{1,2})\.)\s*:?\s*')
    for page_no, page in enumerate(doc, 1):
        raw = unicodedata.normalize('NFKC', repair_hangul(page.get_text()))
        matches = list(header.finditer(raw))
        for index, m in enumerate(matches):
            n = int(m[1] or m[2])
            if not 1 <= n <= 30:
                continue
            if n == 23:
                run += 1
            end = matches[index + 1].start() if index + 1 < len(matches) else len(raw)
            body = raw[m.end():end]
            intent = re.split(r'정답\s*풀이|(?:^|\n)\s*풀이\s*:', body)[0]
            intent = ' '.join(intent.replace(':', '').split())[:400]
            sections.append(dict(number=n, page=page_no, intent=intent, run=run))
    max_run = max((s['run'] for s in sections), default=-1)
    wanted = ('PROB', 'CAL2', 'GEO').index(track) if track in ('PROB', 'CAL2', 'GEO') and max_run == 2 else 0
    result = {}
    for index, s in enumerate(sections):
        n = s['number']
        if track in ('PROB', 'CAL2', 'GEO') and n >= 23 and s['run'] != wanted:
            continue
        last = sections[index + 1]['page'] if index + 1 < len(sections) else len(doc)
        result[n] = dict(intent=s['intent'], pages=list(range(s['page'], last + 1)))
    return result


def classify(intent, raw_text, track, common):
    """Unapproved service-catalog candidates, with explicit evidence and holds."""
    t = re.sub(r'\s+', '', intent or '')
    q = re.sub(r'\s+', '', raw_text or '')
    source = t or q
    if not intent:
        if '\ue05b' in q:
            source = '적분 ' + q
        elif 'lim' in q:
            source = '함수의극한 ' + q
        elif '′' in q:
            source = '미분 ' + q
        elif re.search('[0-9\ue034-\ue03d]H[0-9\ue034-\ue03d]', q):
            source = '중복조합 ' + q
    unit, concept = None, None
    def pick(part, number=None):
        return 'MATH-2022-' + part, ['MATH-2022-' + part + '-' + number] if number else []
    if re.search('정규분포|이항분포|확률변수|확률분포|기댓값|표준편차|분산|모평균|표본|신뢰구간|모비율', source):
        unit, concept = pick('PROB-STAT')
    elif re.search('이항정리|중복순열|중복조합|같은것이|원순열', source):
        unit, concept = pick('PROB-COUNT', '003' if '이항정리' in source else None)
    elif re.search('확률|사건|독립시행', source):
        unit, concept = pick('PROB-PROB', '003' if '조건부' in source else None)
    elif re.search('포물선|쌍곡선|타원|이차곡선', source):
        unit, concept = pick('GEO-CONIC', '001' if '포물선' in source else '002' if '타원' in source else '003' if '쌍곡선' in source else None)
    elif re.search('공간|삼수선|정사영|구의방정식|정다면체', source):
        unit, concept = pick('GEO-SPACE')
    elif '벡터' in source:
        unit, concept = pick('GEO-VECTOR', '003' if '내적' in source else None)
    elif re.search('급수|수열의극한|수열의수렴|수열의발산|등비수열의극한', source):
        unit, concept = pick('CAL2-LIMIT', '003' if '급수' in source else None)
    elif re.search('적분|넓이|부피|거리', source) and (re.search('적분|넓이|부피', source) or re.search('속도|수직선', source)):
        advanced = (not common and track == 'CAL2') or bool(re.search('치환적분|부분적분|급수|구분구적', source))
        if track == 'GA' and re.search('sin|cos|tan|ln|log|지수함수|로그함수|삼각함수', t + q):
            advanced = True
        unit, concept = pick(('CAL2' if advanced else 'CAL1') + '-INT')
    elif re.search('미분|도함수|접선|극대|극소|극값|극댓|극솟|최댓|최솟|최대|최소|증가|감소|속도|속력|가속도|변곡점|평균값정리', source):
        advanced = (not common and track == 'CAL2') or bool(re.search('매개변수|음함수|역함수의미분|이계도함수|변곡점|평면위의운동', source))
        if track == 'GA' and re.search('sin|cos|tan|ln|log|\ue0e9|지수함수|로그함수|삼각함수', t + q):
            advanced = True
        unit, concept = pick(('CAL2' if advanced else 'CAL1') + '-DIFF')
    elif re.search('극한|연속|사잇값|lim', source):
        advanced = (not common and track == 'CAL2') or (track == 'GA' and bool(re.search('지수|로그|삼각|sin|cos|ln', t + q)))
        unit, concept = pick('CAL2-DIFF' if advanced else 'CAL1-LIMIT')
    elif re.search('지수|로그|거듭제곱근|log', source):
        unit, concept = pick('ALG-EXPLOG')
    elif re.search('삼각함수|사인법칙|코사인법칙|sin|cos|tan', source):
        unit, concept = pick('ALG-TRIG')
    elif re.search('수열|시그마|귀납|합의기호|\ue067', source):
        unit, concept = pick('ALG-SEQ')
    elif re.search('집합|명제|충분조건|필요조건|진리집합|대우', source):
        unit, concept = pick('CM2-SET')
    elif re.search('합성함수|역함수|유리함수|분수함수|무리함수|대응관계|함숫값', source):
        unit, concept = pick('CM2-FUNC')
    elif re.search('나머지정리|인수정리|인수분해|항등식|다항식', source):
        unit, concept = pick('CM1-POLY')
    elif re.search('방정식|부등식|판별식|복소수', source):
        unit, concept = pick('CM1-EQ')
    elif re.search('경우의수|순열|조합|합의법칙|곱의법칙', source):
        unit, concept = pick('CM1-COUNT')
    elif re.search('직선|원의방정식|평행이동|대칭이동|내분|좌표', source):
        unit, concept = pick('CM2-COORD')
    elif not common and track == 'PROB' and re.search('개수|순서쌍', source):
        unit, concept = pick('PROB-COUNT')
    elif re.search('독립', source):
        unit, concept = pick('PROB-PROB')
    elif re.search('곡선의길이|평면위의점이움직인거리', source):
        unit, concept = pick('CAL2-INT')
    elif '\ue05b' in source:
        unit, concept = pick('CAL2-INT' if track in ('GA', 'CAL2') else 'CAL1-INT')
    elif '′' in source:
        unit, concept = pick('CAL2-DIFF' if track in ('GA', 'CAL2') else 'CAL1-DIFF')
    elif re.search('함수의그래프', source) and track in ('NA', 'CAL2'):
        unit, concept = pick('CAL2-DIFF' if track == 'CAL2' else 'CM2-FUNC')
    elif not intent and '함수' in source:
        unit, concept = pick('CM2-FUNC')
    elif not intent and '순서쌍' in source and '개수' in source:
        unit, concept = pick('PROB-COUNT')
    if not unit and intent:
        fallback = classify(None, raw_text, track, common)
        if fallback['unitCode']:
            fallback.update(evidence=intent, method='SOURCE_INTENT_WITH_RAW_PDF_TEXT_FALLBACK')
            return fallback
    return dict(unitCode=unit, conceptCodes=concept or [], status='CANDIDATE' if unit else 'HOLD',
                method='SOURCE_INTENT_AND_PAPER_TRACK', evidence=intent or None,
                requiredCoverage='UNKNOWN', targetCurriculum='2022',
                courseCandidate=track if not common and track in ('PROB', 'CAL2', 'GEO') else None)


def content_fingerprint(page, segment, *, include_diagrams=True, include_raster=False):
    text = segment['rawText'].translate(HWP_DIGITS)
    if not text.strip():
        return None
    # Printed page numbers and form headers may fall inside the safe crop margin.
    # They are not part of question identity.
    label = re.search(r'(?<!\d)' + str(segment['number']) + r'\.\s*', text)
    if label:
        text = text[label.end():]
    for label in ('5지선다형', '단답형'):
        text = text.replace(label, '')
    text = re.split(r'\*\s*확인\s*사항|이 문제지에 관한 저작권', text)[0]
    pieces = re.split('[' + ''.join(CIRCLED) + ']', text)
    normalize = lambda t: re.sub(r'\s+', '', unicodedata.normalize('NFKC', t))
    stem = normalize(pieces[0])
    if len(stem) < 12:
        return None
    choices = sorted(normalize(t) for t in pieces[1:])
    crop = fitz.Rect([v * (page.rect.width if i % 2 == 0 else page.rect.height)
                      for i, v in enumerate(segment['crop'])])
    drawings = [d for d in page.get_drawings() if crop.contains(d['rect'])] if include_diagrams else []
    geometry = []
    if drawings:
        x0 = min(d['rect'].x0 for d in drawings)
        y0 = min(d['rect'].y0 for d in drawings)
        def encode(value):
            if isinstance(value, fitz.Point):
                return [round((value.x - x0) / page.rect.width, 4),
                        round((value.y - y0) / page.rect.width, 4)]
            if isinstance(value, fitz.Rect):
                return [encode(value.tl), encode(value.br)]
            if isinstance(value, fitz.Quad):
                return [encode(v) for v in value]
            if isinstance(value, (tuple, list)):
                return [encode(v) for v in value]
            return value
        geometry = [encode(d['items']) for d in drawings]
    identity = [stem, choices, geometry]
    if include_raster:
        # A graph may be an embedded image whose labels are absent from the text
        # layer. Equal text/vector paths alone cannot establish duplication.
        raster = []
        for item in page.get_image_info(hashes=True):
            if crop.intersects(fitz.Rect(item['bbox'])):
                raster.append(item['digest'].hex())
        identity.append(sorted(raster))
    canonical = json.dumps(identity, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def render_asset(root, doc, page_no, name, source, crop=None, scale=2):
    page = doc[page_no - 1]
    rect = fitz.Rect([v * (page.rect.width if i % 2 == 0 else page.rect.height)
                      for i, v in enumerate(crop)]) if crop else page.rect
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=rect, alpha=False).save(path)
    from PIL import Image
    with Image.open(path) as im:
        width, height = im.size
    return dict(file=name, sha256=digest_file(path), width=width, height=height,
                sourcePage=page_no, sourceUrl=source['sourceUrl'],
                sourcePdfSha256=source['sha256'], normalizedCrop=crop)


def prepare(root, existing_storage=None):
    from import_questions import QuestionImport
    if json.loads((root / 'analysis_issues.json').read_text()):
        raise ValueError('Resolve all analysis issues before preparing imports')
    papers = json.loads((root / 'analysis.json').read_text('utf-8'))
    existing = {r['source_key']: r for r in json.loads((root / 'existing_questions.json').read_text('utf-8'))}
    override_path = root / 'duplicate_overrides.json'
    duplicate_overrides = json.loads(override_path.read_text('utf-8')) if override_path.exists() else {}
    visual_path = root / 'visual_duplicate_checks.json'
    visual_checks = json.loads(visual_path.read_text('utf-8')) if visual_path.exists() else {}
    version_path = root / 'version_overrides.json'
    versions = json.loads(version_path.read_text('utf-8')) if version_path.exists() else {}
    questions, contexts, occurrences, duplicates, conflicts = {}, {}, [], [], []
    fingerprints, originals, images = {}, {}, {}
    if existing_storage:
        docs = {}
        try:
            for source_key, record in existing.items():
                context = record.get('collection_provenance') or {}
                name = record.get('source_storage_key')
                if not name or not context.get('normalizedCrop') or not context.get('questionPage'):
                    raise ValueError('Existing question lacks source crop evidence')
                path = existing_storage / name
                if name not in docs:
                    docs[name] = fitz.open(path)
                page = docs[name][context['questionPage'] - 1]
                crop = context['normalizedCrop']
                rect = fitz.Rect([v * (page.rect.width if i % 2 == 0 else page.rect.height)
                                  for i, v in enumerate(crop)])
                segment = dict(number=record['source_metadata']['number'], crop=crop,
                               rawText=page.get_text(clip=rect))
                fingerprint = content_fingerprint(page, segment, include_raster=True)
                if fingerprint:
                    fingerprints.setdefault(fingerprint, source_key)
        finally:
            for doc in docs.values():
                doc.close()
    # Seed existing common questions before any newly encountered older paper.
    papers.sort(key=lambda p: (p['calendarYear'] < 2021, p['schoolYear'], p['month'], p['track']))
    for paper in papers:
        for role in ('questionOriginal', 'explanationOriginal'):
            source = paper[role]
            originals[source['file']] = source
        key = paper['irecord'] + '-' + paper['track']
        with fitz.open(root / paper['questionOriginal']['file']) as qdoc, \
             fitz.open(root / paper['explanationOriginal']['file']) as edoc:
            solutions = solution_sections(edoc, paper['track'])
            for segment in paper['segments']:
                number = segment['number']
                common = paper['calendarYear'] >= 2021 and number <= 22
                section = 'COMMON' if common else paper['track']
                source_key = f"KICE-{paper['schoolYear']}-{paper['month']:02d}-{section}-{number}"
                answer = paper['answers'][str(number)]
                fmt = 'CHOICE' if number <= (15 if common else 28 if paper['calendarYear'] >= 2021 else 21) else 'INTEGER'
                if fmt == 'CHOICE' and answer not in '12345':
                    raise ValueError(f'Invalid choice answer: {source_key}')
                # Keep the immutable v1 provenance hash for already collected
                # questions, but use the complete image-aware identity to merge.
                fingerprint = content_fingerprint(qdoc[segment['page'] - 1], segment)
                identity = content_fingerprint(qdoc[segment['page'] - 1], segment, include_raster=True)
                canonical = source_key
                reason = 'EXISTING_SOURCE_KEY' if source_key in existing else 'NEW'
                if source_key in questions:
                    reason = 'SHARED_COMMON_SECTION'
                elif source_key in duplicate_overrides:
                    override = duplicate_overrides[source_key]
                    canonical = override['canonicalSourceKey']
                    target = contexts.get(canonical) or existing.get(canonical, {}).get('collection_provenance')
                    if (override['sourcePdfSha256'] != paper['questionOriginal']['sha256'] or not target or
                            target['questionOriginal']['sha256'] != override['canonicalPdfSha256']):
                        raise ValueError('Visual duplicate evidence does not match source PDFs')
                    reason = 'AI_VISUAL_SAME_SOURCE_QUESTION'
                elif source_key in visual_checks:
                    override = visual_checks[source_key]
                    canonical = override['canonicalSourceKey']
                    target = contexts.get(canonical) or existing.get(canonical, {}).get('collection_provenance')
                    if (override['sourcePdfSha256'] != paper['questionOriginal']['sha256'] or not target or
                            target['questionOriginal']['sha256'] != override['canonicalPdfSha256']):
                        raise ValueError('Visual source check does not match PDFs')
                    reason = override['originalReason']
                elif source_key not in existing and identity and identity in fingerprints:
                    canonical = fingerprints[identity]
                    reason = 'EXISTING_CONTENT_AND_DIAGRAMS' if canonical in existing else 'IDENTICAL_CONTENT_AND_DIAGRAMS'
                occurrence = dict(paper=key, sourceKey=source_key, canonicalSourceKey=canonical,
                                  questionNumber=number, reason=reason, contentSha256=fingerprint,
                                  questionOriginal=paper['questionOriginal'],
                                  explanationOriginal=paper['explanationOriginal'],
                                  questionPage=segment['page'], normalizedCrop=segment['crop'],
                                  sourceFormat=fmt, answer=answer,
                                  answerEvidence=paper['answerEvidence'][str(number)])
                if source_key in duplicate_overrides:
                    occurrence['duplicateEvidence'] = duplicate_overrides[source_key]
                occurrences.append(occurrence)
                if reason != 'NEW':
                    reference = existing.get(canonical, {}).get('import_payload') or questions.get(canonical)
                    if reference and reason in ('EXISTING_SOURCE_KEY', 'SHARED_COMMON_SECTION') and reference['correctAnswer'] != answer:
                        conflicts.append(dict(sourceKey=canonical, kind='ANSWER_CONFLICT',
                                              existing=reference['correctAnswer'], new=answer, paper=key))
                    duplicates.append(dict(sourceKey=source_key, canonicalSourceKey=canonical, reason=reason, paper=key))
                    if canonical in contexts:
                        contexts[canonical]['sourceOccurrences'].append(occurrence)
                    if identity:
                        fingerprints.setdefault(identity, canonical)
                    continue
                solution = solutions.get(number, {})
                intent = solution.get('intent')
                classification = classify(intent, segment['rawText'], paper['track'], common)
                pimg = render_asset(root, qdoc, segment['page'], f'images/{source_key}_p.png',
                                    paper['questionOriginal'], segment['crop'])
                images[pimg['file']] = pimg
                assets = [dict(role='PROMPT', file=pimg['file'], sha256=pimg['sha256'])]
                pages = solution.get('pages') or list(range(1, len(edoc) + 1))
                for page_no in pages:
                    eimg = render_asset(root, edoc, page_no,
                                        f'images/{key}_e_{page_no:02d}.png', paper['explanationOriginal'], scale=1.6)
                    images[eimg['file']] = eimg
                    assets.append(dict(role='EXPLANATION', file=eimg['file'], sha256=eimg['sha256']))
                points = re.search(r'\[([234])점\]', segment['rawText'])
                exam = f"{paper['schoolYear']}학년도 대학수학능력시험 홀수형" if paper['examKind'] == 'CSAT' else f"고3 {paper['month']}월 모평(평가원)"
                notes = ['사람 검수 전. 본문·보기·해설 텍스트 전사 대기.',
                         '정답은 EBS 원본 정답표에서 추출했으며 독립 풀이 검증 전.',
                         '2022 교육과정 분류와 개념은 검수 전 후보. 필수 개념 완전성 UNKNOWN.']
                if not solution:
                    notes.append('문항별 해설 경계 미확정: 원본 해설 PDF 전체 페이지를 연결함.')
                if segment['boundaryMethod'] != 'PDF_NUMBER_ANCHORS':
                    notes.append('스캔 문제지의 이미지 경계는 AI 시각 판독이며 사람 재확인 필요.')
                question = dict(
                    sourceKey=source_key, version=versions.get(source_key, {}).get('version', 1), sourceType='OFFICIAL',
                    sourceMetadata=dict(org='KICE', exam=exam, schoolYear=paper['schoolYear'],
                        month=paper['month'], grade='고3', section='공통' if common else paper['track'],
                        number=number, points=int(points[1]) if points else None,
                        curriculum='2015' if paper['calendarYear'] >= 2020 else '2009'),
                    subjectCode='MATH', unitCode=classification['unitCode'],
                    conceptCodes=classification['conceptCodes'], format=fmt,
                    prompt=f"{exam} · 수학 {section} {number}번. 본문·보기·도형은 원본 이미지에 보관했습니다. 수식 텍스트 전사는 대기 중입니다.",
                    choices=[dict(id=str(i), text=f'보기 {i} (원본 이미지 참조)') for i in range(1, 6)] if fmt == 'CHOICE' else [],
                    correctAnswer=answer,
                    explanation=f"EBS 원본 정답·해설 PDF의 연결된 페이지를 참조하세요. 수식 텍스트 전사는 대기 중입니다.",
                    examSource='KICE', correctRate=None, correctRateSource=None, correctRateSourceUrl=None,
                    aiDifficultyEstimate=None, typeCode=None, typeNameRaw=None, misconceptionIds=[],
                    assets=assets, status='DRAFT', review=dict(extractedBy='collect_kice_math-v1: PDF source extraction',
                        checkedBy=None, checked=dict(prompt=False, answer=False, explanation=False, classification=False),
                        notes=' '.join(notes)))
                question = QuestionImport.model_validate(question).model_dump(mode='json')
                questions[source_key] = question
                contexts[source_key] = dict(
                    sourceKey=source_key, localSourceKey=f"kice:{paper['examDate']}:math:{section}:{number}",
                    examDate=paper['examDate'], sourcePaperTitle=paper['title'], sourceIrecord=paper['irecord'],
                    sourcePaperMetadata=dict(irecord=paper['irecord'], subjectId=paper['subjectId'],
                        paperId=paper['paperId'], rawTitle=paper['title'], formCode=paper['formCode']),
                    v03ShapeEligible=True, status='DRAFT', contentMode='IMAGE_PRIMARY', textTranscriptionPending=True,
                    explanationOrigin='SOURCE_PDF_REFERENCE', sourceIntent=intent, classificationCandidate=classification,
                    questionOriginal=paper['questionOriginal'], explanationOriginal=paper['explanationOriginal'],
                    questionPage=segment['page'], normalizedCrop=segment['crop'], boundaryMethod=segment['boundaryMethod'],
                    explanationPages=[dict(file=f'images/{key}_e_{p:02d}.png', page=p) for p in pages],
                    answerEvidence=paper['answerEvidence'][str(number)], sourceOccurrences=[occurrence],
                    rawPdfText=segment['rawText'], contentSha256=fingerprint, issues=notes,
                    humanReview=None, question=question)
                if identity:
                    fingerprints[identity] = source_key
        print(json.dumps({'prepared': key, 'newQuestionsSoFar': len(questions)}, ensure_ascii=False), flush=True)
    save_json(root / 'questions_v03_new.json', list(questions.values()))
    save_json(root / 'questions_inventory_new.json', list(contexts.values()))
    manifest = dict(images=list(images.values()), originals=list(originals.values()),
        orderPolicy='PROMPT then EXPLANATION pages ascending. Source PDF and shared solutions retained.',
        collectorVersion='kice-math-v2-raster-aware', occurrenceCoverage=occurrences,
        visualDuplicateChecks=visual_checks)
    save_json(root / 'assets_manifest.json', manifest)
    save_json(root / 'duplicate_report.json', duplicates)
    save_json(root / 'answer_conflicts.json', conflicts)
    batches = root / 'batches'
    batches.mkdir(exist_ok=True)
    values = list(questions.values())
    for offset in range(0, len(values), 500):
        batch = values[offset:offset + 500]
        label = f'{offset // 500 + 1:02d}'
        save_json(batches / f'questions_{label}.json', batch)
        save_json(batches / f'inventory_{label}.json', [contexts[q['sourceKey']] for q in batch])
    summary = dict(papers=len(papers), examEvents=len({p['examDate'] for p in papers}),
        rawOccurrences=len(occurrences), newQuestions=len(questions), reusedOccurrences=len(duplicates),
        existingQuestions=len(existing), answerConflicts=len(conflicts),
        classifications=dict(Counter((q['unitCode'] or 'HOLD') for q in questions.values())),
        images=len(images), originalPdfs=len(originals),
        draftOnly=True, complete=not conflicts)
    save_json(root / 'collection_summary.json', summary)
    with (root / 'coverage.csv').open('w', encoding='utf-8-sig', newline='') as f:
        fields = ['paper', 'sourceKey', 'canonicalSourceKey', 'questionNumber', 'reason', 'contentSha256']
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader(); writer.writerows(occurrences)
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


def load_prepared(root, storage):
    from import_questions import QuestionImport
    from question_assets import QuestionAssets
    data = json.loads((root / 'questions_v03_new.json').read_text('utf-8'))
    bodies = [QuestionImport.model_validate(q) for q in data]
    rows = json.loads((root / 'questions_inventory_new.json').read_text('utf-8'))
    contexts = {r['sourceKey']: r for r in rows}
    if not bodies or len(contexts) != len(rows) or set(contexts) != {b.sourceKey for b in bodies} or len(bodies) != len(contexts):
        raise ValueError('Duplicate or missing prepared questions')
    for b in bodies:
        if b.status != 'DRAFT' or b.review.checkedBy or any(b.review.checked.model_dump().values()):
            raise ValueError('Collector may import unapproved DRAFT questions only')
        if contexts[b.sourceKey]['question'] != b.model_dump(mode='json'):
            raise ValueError('Question and inventory snapshots differ')
    if json.loads((root / 'answer_conflicts.json').read_text('utf-8')):
        raise ValueError('Unresolved answer conflicts')
    manifest = json.loads((root / 'assets_manifest.json').read_text('utf-8'))
    assets = QuestionAssets(root, storage, manifest)
    assets.verify_all()
    for b in bodies:
        for a in b.assets:
            assets.verify(a.file, a.sha256)
        for role in ('questionOriginal', 'explanationOriginal'):
            a = contexts[b.sourceKey][role]
            assets.verify(a['file'], a['sha256'])
    return bodies, contexts, assets, manifest


def verify_prepared(c, bodies, contexts, assets):
    from feature_common import payload_hash
    from question_assets import COLLECTION_OWNER_ID, file_hash
    records = c.execute('SELECT q.source_key,q.source_metadata,q.status,v.* FROM public.questions q '
                        'JOIN public.question_versions v ON v.question_id=q.id').fetchall()
    by_key = {(r['source_key'], r['version_no']): r for r in records}
    linked = defaultdict(set)
    for r in c.execute('SELECT x.*,f.sha256 FROM public.question_version_assets x '
                       'JOIN public.file_assets f ON f.id=x.file_asset_id'):
        linked[r['question_version_id']].add((r['role'], r['position_no'], r['original_path'], r['sha256'].strip()))
    jobs = {(r['source_key'], r['version']): r for r in c.execute('SELECT j.source_key,j.version,j.state,o.state AS outbox '
            'FROM question_mapping.qm_jobs j JOIN public.questions q ON q.source_key=j.source_key '
            'JOIN public.question_versions v ON v.question_id=q.id AND v.version_no=j.version '
            'JOIN question_mapping.qm_server_outbox o ON o.question_version_id=v.id::text')}
    total_links = 0
    for b in bodies:
        row = by_key.get((b.sourceKey, b.version))
        context = {k: v for k, v in contexts[b.sourceKey].items() if k != 'question'}
        if not row or row['import_payload'] != b.model_dump(mode='json') or row['collection_provenance'] != context:
            raise ValueError('Stored payload/provenance mismatch: ' + b.sourceKey)
        if row['payload_sha256'].strip() != payload_hash(b.model_dump(mode='json')):
            raise ValueError('Stored payload hash mismatch')
        if row['status'] != 'DRAFT' or row['delivery_ready'] or not row['text_transcription_pending']:
            raise ValueError('Unreviewed question became deliverable')
        if row['answer_spec'] != {'value': b.correctAnswer} or row['source_metadata'] != b.sourceMetadata:
            raise ValueError('Stored answer/source mismatch')
        expected = {(a.role, i, a.file, a.sha256) for i, a in enumerate(b.assets, 1)}
        for name, role in [('questionOriginal', 'QUESTION_SOURCE'), ('explanationOriginal', 'EXPLANATION_SOURCE')]:
            a = context[name]
            expected.add((role, 1, a['file'], a['sha256']))
        if linked[row['id']] != expected:
            raise ValueError('Stored asset links/order mismatch')
        total_links += len(expected)
        job = jobs.get((b.sourceKey, b.version))
        if not job or job['version'] != b.version or job['outbox'] != 'DONE' or job['state'] not in ('NEEDS_REVIEW', 'NEEDS_INPUT'):
            raise ValueError('Mapping job is missing or approved unexpectedly')
    registry = {r['id']: r for r in c.execute("SELECT * FROM public.file_assets WHERE asset_kind='QUESTION_ASSET'")}
    for item in assets.checked.values():
        row = registry.get(item['id'])
        path = assets.storage / item['storage_key']
        if not row or row['owner_id'] != COLLECTION_OWNER_ID or row['visibility'] != 'PRIVATE' or row['status'] != 'READY':
            raise ValueError('Asset registry/privacy mismatch')
        if row['sha256'].strip() != item['sha256'] or row['storage_key'] != item['storage_key'] or not path.is_file() or file_hash(path) != item['sha256']:
            raise ValueError('Stored asset checksum mismatch')
    return dict(questions=len(bodies), assets=len(assets.checked), assetLinks=total_links,
                draftOnly=True, deliveryReady=0, mappingUnapproved=True)


def ingest(root, *, database, local_admin, storage, backup, check_only=False):
    from collection_admin import Administrator
    from feature_common import payload_hash
    from import_questions import import_question
    from manage_question_collection import verify_backup, assert_preserved
    from psycopg.types.json import Jsonb
    admin = Administrator(database, local_admin)
    baseline = verify_backup(admin, backup)
    bodies, contexts, assets, manifest = load_prepared(root, storage)
    with admin.connect() as c, c.transaction():
        if check_only:
            c.execute('SET TRANSACTION READ ONLY')
        c.execute("SET LOCAL lock_timeout='5s'")
        preserved = assert_preserved(c, baseline['tables'])
        before = c.execute('SELECT count(*) AS n FROM public.questions').fetchone()['n']
        if not check_only:
            assets.register_all(c)
            data = [b.model_dump(mode='json') for b in bodies]
            context_hash = payload_hash(contexts)
            old = c.execute('SELECT inventory_sha256,manifest FROM public.question_collection_batches WHERE input_sha256=%s',
                            (payload_hash(data),)).fetchone()
            if old and (old['inventory_sha256'].strip() != context_hash or old['manifest'] != manifest):
                raise ValueError('Existing batch evidence differs')
            c.execute('INSERT INTO public.question_collection_batches(input_sha256,inventory_sha256,manifest) '
                      'VALUES(%s,%s,%s) ON CONFLICT DO NOTHING',
                      (payload_hash(data), context_hash, Jsonb(manifest)))
            for b in sorted(bodies, key=lambda b: b.sourceKey):
                import_question(c, b, inventory=contexts[b.sourceKey], assets=assets, mapping=True)
        result = verify_prepared(c, bodies, contexts, assets)
        assert_preserved(c, baseline['tables'])
        result.update(database=database, preserved=preserved,
            inserted=c.execute('SELECT count(*) AS n FROM public.questions').fetchone()['n'] - before,
            operation='verify' if check_only else 'ingest',
            totalQuestions=c.execute('SELECT count(*) AS n FROM public.questions').fetchone()['n'],
            totalVersions=c.execute('SELECT count(*) AS n FROM public.question_versions').fetchone()['n'])
    save_json(root / f"{database}-{'verify' if check_only else 'ingest'}-report.json", result)
    print(json.dumps(result, ensure_ascii=False))
    return result


def analyze(root):
    papers = json.loads((root / 'papers_downloaded.json').read_text('utf-8'))
    answer_overrides = json.loads((root / 'answer_overrides.json').read_text('utf-8')) if (root / 'answer_overrides.json').exists() else {}
    boundary_overrides = json.loads((root / 'boundary_overrides.json').read_text('utf-8')) if (root / 'boundary_overrides.json').exists() else {}
    results, issues = [], []
    for paper in papers:
        key = paper['irecord'] + '-' + paper['track']
        row = dict(paper)
        with fitz.open(root / paper['explanationOriginal']['file']) as doc:
            answers, evidence = answer_tables(doc, paper['track'])
        override = answer_overrides.get(key)
        if override:
            if override['pdfSha256'] != paper['explanationOriginal']['sha256']:
                raise ValueError('Answer override PDF hash changed')
            for n, value in override['answers'].items():
                answers[int(n)] = value
                evidence[int(n)] = dict(page=1, method=override['method'], note=override['evidence'])
        row['answers'] = answers
        row['answerEvidence'] = evidence
        if set(answers) != set(range(1, 31)):
            issues.append({'paper': key, 'kind': 'MISSING_ANSWERS', 'missing': sorted(set(range(1, 31)) - set(answers))})
        try:
            override = boundary_overrides.get(key)
            if override and override['pdfSha256'] != paper['questionOriginal']['sha256']:
                raise ValueError('Boundary override PDF hash changed')
            with fitz.open(root / paper['questionOriginal']['file']) as doc:
                row['segments'] = question_segments(doc, override['segments'] if override else None)
        except ValueError as error:
            issues.append({'paper': key, 'kind': 'QUESTION_BOUNDARIES', 'message': str(error)})
        results.append(row)
    save_json(root / 'analysis.json', results)
    save_json(root / 'analysis_issues.json', issues)
    print(json.dumps({'papers': len(results), 'issues': issues}, ensure_ascii=False))
    return results, issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['discover', 'download', 'analyze', 'prepare', 'ingest', 'verify'])
    parser.add_argument('--root', type=Path, required=True,
                        help='Private output folder, e.g. backups/kice_math_10y_20261112')
    parser.add_argument('--start-year', type=int, default=2016)
    parser.add_argument('--end-year', type=int, default=2026)
    parser.add_argument('--database', default='study_rpg')
    parser.add_argument('--local-admin', action='store_true')
    parser.add_argument('--storage-root', type=Path)
    parser.add_argument('--backup', type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    if args.command == 'discover':
        discover(root, args.start_year, args.end_year)
    elif args.command == 'download':
        download(root)
    elif args.command == 'analyze':
        analyze(root)
    elif args.command == 'prepare':
        prepare(root, args.storage_root.resolve() if args.storage_root else None)
    else:
        if not args.storage_root or not args.backup:
            parser.error('ingest/verify require --storage-root and --backup')
        ingest(root, database=args.database, local_admin=args.local_admin,
               storage=args.storage_root.resolve(), backup=args.backup.resolve(), check_only=args.command == 'verify')


if __name__ == '__main__':
    main()
