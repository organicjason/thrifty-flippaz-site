"""Find readable phone, card/account numbers and street addresses in OCR lines.

Deterministic and local. Returns only which kinds were seen, never the text or
digits, so a receipt can say "cut second 12" without storing the number.
Ordinary resale digits (prices, sizes, RN and style numbers, barcodes) stay usable.
"""
import math
import re

PHONE = re.compile(r'(?<![\d.-])(?:\+?1[\s.\-]{0,2})?(?:\([2-9]\d{2}\)[\s.\-]{0,2}|[2-9]\d{2}[\s.\-]{1,2})[2-9]\d{2}[\s.\-]{1,2}\d{4}(?![\d-])')
PHONE_WORD = re.compile(r'\b(?:call|text|tel|phone|cell|mobile|fax)\b\D{0,8}(?:1?[2-9]\d{9})\b', re.I)
PLAIN_TEN = re.compile(r'(?<!\d)[2-9]\d{2}[2-9]\d{6}(?!\d)')
CARD = re.compile(r'(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)')
ACCOUNT = re.compile(r'\b(?:account|acct|routing|aba|iban|debit card|credit card|card)\b[^\d]{0,14}(?:\d[ -]?){6,17}', re.I)
ADDRESS = re.compile(r"(?<![\d$.])\d{1,6}\s+(?:[NSEW]\.?\s+)?(?:[A-Za-z0-9'.]+\s+){1,3}"
                     r'(?:street|st|avenue|ave|road|rd|boulevard|blvd|drive|dr|lane|ln|court|ct|way|highway|hwy|place|pl|circle|cir|terrace|ter|parkway|pkwy)\b\.?', re.I)


def luhn(digits):
    total = 0
    for i, c in enumerate(reversed(digits)):
        n = int(c)
        if i % 2:
            n = n*2-9 if n > 4 else n*2
        total += n
    return total % 10 == 0


def kinds(lines):
    """(certain, possible) kinds readable in one frame."""
    certain, possible = set(), set()
    for line in lines:
        if PHONE.search(line) or PHONE_WORD.search(line):
            certain.add('phone')
        elif PLAIN_TEN.search(line):
            possible.add('phone')  # also the shape of a style or stock number
        if ACCOUNT.search(line):
            certain.add('account')
        for m in CARD.finditer(line):
            digits = re.sub(r'\D', '', m[0])
            if len(digits) in (15, 16, 19) and luhn(digits):
                certain.add('account')
        if ADDRESS.search(line):
            certain.add('address')
    return sorted(certain), sorted(possible-certain)


def covered(times, seconds):
    """OCR reads about once a second, so also cut the second on each side of a reading."""
    last = max(0, math.ceil(seconds)-1)
    return sorted({c for t in times for c in (int(t)-1, int(t), int(t)+1) if 0 <= c <= last})


def from_saved_words(rows, seconds):
    """Older receipts kept only a short word list per frame. A partial check, and labeled so."""
    hits = {'seconds': [], 'possible': []}
    for r in rows:
        certain, possible = kinds([' '.join(r['words'])])
        if certain:
            hits['seconds'].append(r['at'])
        elif possible:
            hits['possible'].append(r['at'])
    return dict(status='saved_words_only', **{k: covered(v, seconds) for k, v in hits.items()})


def validate(data):
    """An optional field in the existing source receipt; missing means an older receipt."""
    d = data.get('sensitive_text')
    if d is None:
        return
    last = math.ceil(data['seconds'])
    if not isinstance(d, dict) or d.get('status') != 'measured':
        raise ValueError('Invalid sensitive text measurement')
    for k in ('seconds', 'possible'):
        v = d.get(k)
        if not isinstance(v, list) or v != sorted(set(v)) or any(type(c) is not int or not 0 <= c < last for c in v):
            raise ValueError('Invalid sensitive text seconds')
