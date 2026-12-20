"""Conservative presentation and separator rules for provider catalogues.

A category label is not proof a stream is missing. Keep authorization and
lookup on source IDs/raw labels; use these rules for display and importer
records which are demonstrably not media.
"""
from functools import lru_cache
import re
import unicodedata
from urllib.parse import unquote, urlsplit

from parental_categories import adult_category

_LEADING_PIPES = re.compile(r'^(?:\|\s*)+')
_INVISIBLE = re.compile(r'[\ufeff\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069]')
_DERIVED = re.compile(r'^(?:coletan[ie]a|shows?)(?:\s*[:|/—–-]|\s*$)')
_NONMEDIA = re.compile(r'\.(?:html?|xhtml|css|js|txt|pdf|xml|json|png|gif|avif|webp|svg|jpe?g)$', re.I)
_ALNUM = re.compile(r'[^\W_]')
_WARNING_PREFIX = re.compile(r'^(?:[^\w]|_)*(?:[aá]rea|agenda|listas?)\b', re.I)
_WARNINGS = {
    'area do cliente',
    'lista de jogos de futebol',
    'listas de jogos de futebol',
    'agenda esportiva diaria',
}


def category_label(raw):
    """Remove a display prefix, not an internal pipe, brand suffix or qualifier."""
    if not isinstance(raw,str):return ''
    return _LEADING_PIPES.sub('',_INVISIBLE.sub('',raw).strip()).strip()


def _fold(value):
    return ''.join(char for char in unicodedata.normalize('NFKD',value.casefold())
                   if not unicodedata.combining(char))


@lru_cache(maxsize=4096)
def _order(raw):
    if adult_category(raw):return 2
    return int(bool(_DERIVED.match(_fold(category_label(raw)))))


def category_order(raw):
    """Stable sort band: primary, derived collections, then adult."""
    return _order(raw) if isinstance(raw,str) else 0


def decorative_label(raw):
    if not isinstance(raw,str) or not raw.strip():return False
    if not _ALNUM.search(raw):return True
    if not _WARNING_PREFIX.match(raw):return False
    label=category_label(raw)
    words=' '.join(re.findall(r'[^\W_]+',_fold(label),flags=re.UNICODE))
    return any(words==prefix or words.startswith(prefix+' ') for prefix in _WARNINGS)


def playable_reference(url):
    """True for plausible HTTP media; deliberately no network/extension requirement."""
    if not isinstance(url,str) or not url or re.search(r'[\s\\\x00-\x1f\x7f]',url):return False
    try:
        source=urlsplit(url)
        return (source.scheme in ('http','https') and bool(source.hostname) and
                not source.username and not source.password and source.port!=0 and
                not _NONMEDIA.search(unquote(source.path)))
    except ValueError:return False


def nonplayable_separator(name,group='',url=None):
    """Known decoration can be ignored only absent a plausible playable URL."""
    decorated=decorative_label(name) or decorative_label(group)
    return decorated and not playable_reference(url)
