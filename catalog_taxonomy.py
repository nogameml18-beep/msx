"""Shared, conservative cleanup and ordering for provider category labels."""
import re
import unicodedata


_DECORATION = re.compile(r'^[\s=*_\-–—|•·.]+$')
_PLACEHOLDER = re.compile(
    r'^\s*(?:\|\s*)?(?:area\s+do\s+cliente|listas?\s+de\s+jogos\s+de\s+futebol|'
    r'agenda\s+esportiva\s+diaria)(?:\b|\s|\d|[|:])', re.I)
_DERIVED = re.compile(r'^\s*(?:coletani[aa]|shows)\s*[|:/-]', re.I)


def _adult(name):
    text=''.join(c for c in unicodedata.normalize('NFKD',str(name).casefold())
                 if not unicodedata.combining(c))
    return bool(re.search(r'(?:\+\s*18|18\s*\+|adult|xxx)',text))


def clean_categories(rows, *, keep_unknown=False):
    """Remove known provider noise and sort derived/adult groups last.

    Category IDs and provider counts are preserved. Categories with unknown
    counts are kept only for category-only Xtream indexes still being resolved.
    """
    cleaned=[]
    for source in rows:
        row=dict(source)
        name=str(row.get('name') or '').strip()
        count=row.get('count')
        if not name or _DECORATION.fullmatch(name) or _PLACEHOLDER.match(name):
            continue
        if count == 0 or 'count' in row and count is None and not keep_unknown:
            continue
        derived=bool(_DERIVED.match(name))
        adult=bool(row.get('adult')) or _adult(name)
        row['name']=name
        if adult:
            row['adult']=True
        row['_derived']=derived
        cleaned.append(row)
    cleaned.sort(key=lambda row:(bool(row.get('adult')),bool(row.get('_derived'))))
    for row in cleaned:
        row.pop('_derived',None)
    return cleaned
