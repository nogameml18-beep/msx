"""Bounded, conservative matching of an authorized catalog's alternate VOD."""
from dataclasses import dataclass
import re
import unicodedata

_RESOLUTION_4K = re.compile(r'\b(?:4\s*k|uhd|[234]\d{3}\s*[x×]\s*2160|2160p?|ultra\s*hd)\b')
_FHD = re.compile(r'\b(?:1080p?|fhd|full\s*hd)\b')
_HD = re.compile(r'\b(?:720p?|hd)\b')
_TECH = re.compile(r'\b(?:dolby\s+vision|hdr(?:10|\s*10)?(?:\+|plus)?|dv|(?:h|x)\s*26[45]|hevc|avc|av1|10\s*bit|8\s*bit|sdr|sd|480p?)\b')
_LANG = re.compile(r'\b(?:leg(?:endad[oa])?|l|dub(?:lad[oa])?|dual(?:\s+audio)?|original)\b')
_LANG_TAG = re.compile(r'[\[(]([^\])]+)[\])]')
_YEAR = re.compile(r'(?:\(\s*|\[\s*)((?:19|20)[0-9]{2})(?:\s*\)|\s*\])')
_VALID_REF = re.compile(r'^[0-9]{1,18}$')


def _normalize(value):
    if not isinstance(value, str):
        return ''
    return ''.join(ch for ch in unicodedata.normalize('NFKD', value[:512].casefold())
                   if not unicodedata.combining(ch))


def _languages(title, group):
    tokens = set()
    for value in [m[1] for m in _LANG_TAG.finditer(title)] + [group, title]:
        # Prefer explicit bracket tags or complete unambiguous language words.
        for m in _LANG.finditer(value):
            tag = m[0]
            if tag in ('l', 'original') and value in (title, group):
                continue
            tokens.add('dual' if tag.startswith('dual') else 'dub' if tag.startswith('dub') else
                       'leg' if tag.startswith(('l', 'leg')) else 'original')
    return frozenset(tokens)


@dataclass(frozen=True)
class Identity:
    title: str
    year: str
    languages: frozenset
    quality: int


def identify(row):
    title = _normalize(row.get('name') or row.get('title'))
    group = _normalize(row.get('group') or row.get('category_name') or row.get('category'))
    combined = title + ' ' + group
    year = str(row.get('year') or row.get('release_year') or '')
    if not re.fullmatch(r'(?:19|20)[0-9]{2}', year):
        date = _YEAR.search(title)
        year = date[1] if date else ''
    quality = 3 if _RESOLUTION_4K.search(combined) else 2 if _FHD.search(combined) else 1 if _HD.search(combined) else 0
    languages = _languages(title, group)
    value = _YEAR.sub(' ', title)
    value = _LANG_TAG.sub(lambda m: ' ' if _LANG.fullmatch(m[1].strip()) else m[0], value)
    value = re.sub(r'(?:\s|[|:·-])+(?:dub(?:lad[oa])?|leg(?:endad[oa])?|dual(?:\s+audio)?)\s*$', ' ', value)
    for pattern in (_RESOLUTION_4K, _FHD, _HD, _TECH):
        value = pattern.sub(' ', value)
    title = ' '.join(re.findall(r'[^\W_]+', value, flags=re.UNICODE))
    return Identity(title, year, languages, quality)


def _ref(row):
    seq = row.get('seq')
    if type(seq) is int and 0 < seq < 2**31:
        return {'seq': seq}
    cat, item = str(row.get('category', '')), str(row.get('id', ''))
    if _VALID_REF.fullmatch(cat) and _VALID_REF.fullmatch(item):
        return {'category': cat, 'id': item}
    idx = row.get('_wvLegacyIndex', row.get('legacy_index'))
    if type(idx) is int and 0 <= idx < 200000:
        return {'legacy_index': idx}
    return None


def ranked_equivalents(original, fetch, *, max_pages=3):
    """Return up to three playable references, never upstream URLs."""
    key, original_ref = identify(original), _ref(original)
    if not key.title or original.get('kind', 'movie') != 'movie':
        return []
    cursor, matches, seen, found_refs = None, [], set(), set()
    for _ in range(max(1, min(3, max_pages))):
        batch = fetch(key.title[:180].rsplit(' ', 1)[0] if len(key.title) > 180 else key.title, cursor)
        if not isinstance(batch, dict) or not isinstance(batch.get('items'), list):
            break
        for row in batch['items'][:60]:
            if not isinstance(row, dict) or row.get('kind') != 'movie':
                continue
            candidate, ref = identify(row), _ref(row)
            if (not ref or ref == original_ref or candidate.quality == 3 or candidate.title != key.title
                    or key.year and candidate.year and key.year != candidate.year
                    or key.languages and key.languages != candidate.languages):
                continue
            # Rank known release and language ahead of ambiguous copies in a tie.
            score = (candidate.quality, bool(key.year and candidate.year == key.year), not candidate.languages)
            ref_key = tuple(ref.items())
            if ref_key not in found_refs:
                found_refs.add(ref_key)
                matches.append((score, {**ref, 'quality': ('Padrão', 'HD', 'Full HD')[candidate.quality]}))
        cursor = batch.get('next')
        marker = repr(cursor)
        if cursor is None or marker in seen:
            break
        seen.add(marker)
    matches.sort(key=lambda match: match[0], reverse=True)
    return [ref for _, ref in matches[:3]]


def find_equivalent(original, fetch, *, max_pages=3):
    """Return the best reference, never URLs. Fetch reads the authorized catalog."""
    matches = ranked_equivalents(original, fetch, max_pages=max_pages)
    return matches[0] if matches else None
