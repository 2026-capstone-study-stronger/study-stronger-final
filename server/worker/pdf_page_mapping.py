"""1-based mapping and conversion; independent of PDF libraries and the database."""
from collections import Counter, defaultdict
from itertools import pairwise

VERSION = 'book-pages-v2'
MAX_BOOK_PAGE = 9999


def page_row(pdf, books=(), *, label=None, method='UNKNOWN', confidence='LOW',
             review=True, reason=None):
    return {'pdfPage': pdf, 'bookPages': list(books), 'label': label, 'method': method,
            'confidence': confidence, 'needsConfirmation': review, 'reason': reason,
            'manual': method == 'MANUAL'}


def effective_pages(auto, anchors):
    """Overlay anchors; interpolate only inside a compatible pair, never extrapolate."""
    pages = [row.copy() for row in auto]
    for pdf, books in anchors.items():
        pages[pdf - 1] = page_row(pdf, books, label=pages[pdf - 1]['label'],
                                  method='MANUAL', confidence='CONFIRMED', review=False)
    for left, right in pairwise(sorted(anchors)):
        a, b = anchors[left], anchors[right]
        if len(a) != 1 or len(b) != 1 or b[0] - a[0] != right - left:
            continue
        inside = pages[left:right - 1]
        # Don't conceal an insert, spread, or reset visible between the anchors.
        offsets = {r['bookPages'][0] - r['pdfPage'] for r in inside
                   if len(r['bookPages']) == 1 and not r['needsConfirmation']}
        if len(offsets) > 1 or any(len(r['bookPages']) > 1
               or r['reason'] in ('NON_DECIMAL_LABEL', 'MULTIPLE_CANDIDATES') for r in inside):
            continue
        for row in inside:
            pdf = row['pdfPage']
            if row['bookPages'] != [a[0] + pdf - left] or row['needsConfirmation']:
                pages[pdf - 1] = page_row(pdf, [a[0] + pdf - left], label=row['label'],
                                          method='ANCHOR_INTERVAL', confidence='INFERRED',
                                          reason='BETWEEN_ANCHORS')
    counts = Counter(book for row in pages for book in row['bookPages'])
    for row in pages:
        if any(counts[book] > 1 for book in row['bookPages']):
            row.update(needsConfirmation=True, reason='DUPLICATE_BOOK_PAGE')
    return pages


def convert_range(pages, first, last):
    """Return candidates, not a bounding-box selection that could include other pages."""
    if not 1 <= first <= last <= MAX_BOOK_PAGE:
        raise ValueError('invalid book range')
    by_book = defaultdict(list)
    for row in pages:
        for book in row['bookPages']:
            by_book[book].append(row)
    missing, ambiguous, selected, segments = [], {}, set(), []
    review = False
    for book in range(first, last + 1):
        matches = by_book.get(book, [])
        if not matches:
            missing.append(book)
            continue
        selected.update(row['pdfPage'] for row in matches)
        if len(matches) != 1:
            ambiguous[str(book)] = [row['pdfPage'] for row in matches]
            continue
        row, = matches
        pdf = row['pdfPage']
        # A confirmed spread can still include an unrequested book page.
        review |= row['needsConfirmation'] or any(not first <= n <= last for n in row['bookPages'])
        if (segments and segments[-1]['lastBookPage'] + 1 == book
                and pdf in (segments[-1]['lastPdfPage'], segments[-1]['lastPdfPage'] + 1)):
            segments[-1].update(lastBookPage=book, lastPdfPage=pdf)
        else:
            segments.append({'firstBookPage': book, 'lastBookPage': book,
                             'firstPdfPage': pdf, 'lastPdfPage': pdf})

    def endpoint(book):
        matches = by_book.get(book, [])
        return matches[0]['pdfPage'] if len(matches) == 1 else None

    return {'firstBookPage': first, 'lastBookPage': last, 'firstPdfPage': endpoint(first),
            'lastPdfPage': endpoint(last), 'pdfPages': sorted(selected), 'segments': segments,
            'missingBookPages': missing, 'ambiguousBookPages': ambiguous,
            'needsConfirmation': bool(review or missing or ambiguous or len(segments) != 1)}
