"""Metadata-only exclusion of provider-labeled adult categories."""
from functools import lru_cache
import re
import unicodedata


_WORD = re.compile(
    r'\b(?:adult[oa]s?|adults?|adultos|xxx+|only\s*fans|brasileirinh[ao]s?|'
    r'eroti(?:c|co|ca|cs|cos|cas)|porn(?:o|os|ografia|ography|ographic)?|sex)\b'
    r'|(?<!\w)\+\s*18(?!\d)|(?<!\d)18\s*\+(?!\w)',
    re.IGNORECASE,
)


@lru_cache(maxsize=8192)
def _labeled(value):
    text=''.join(c for c in unicodedata.normalize('NFKD',value.casefold())
                 if not unicodedata.combining(c))
    text=text.replace('_',' ').strip()
    return bool(_WORD.search(text) or re.search(r'(?:^|[\s|:/])\[\s*18\s*\](?:$|[\s|:/])',text) or
                re.search(r'\b(?:classificacao\s*[:=-]?\s*18|18\s+anos)\b',text))


def adult_category(value):
    """Honor explicit category labels, never guess from item titles."""
    return isinstance(value,str) and bool(value) and _labeled(value[:500])


# Only explicit age classifications are used; a provider's 0–10 editorial
# score (usually called "rating") is deliberately not an age classification.
_FLAG_KEYS=('is_adult','adult','adult_content','tvg-adult','is-adult','tvg_adult')
_AGE_KEYS=('age_rating','content_rating','parental_rating','mpaa_rating',
           'certification','classificacao','classificação','tvg-rating',
           'tvg_rating','tvg-age','tvg_age','minimum_age','min_age')
_NESTED_KEYS=('info','movie_data','series_data')
_ADULT_CERT=re.compile(
    r'(?:\+\s*18|18\s*\+?|(?:18\s*anos)|br[\s:-]*18|bbfc[\s:-]*18|'
    r'r\s*18\s*\+?|18a|nc[\s-]*17|tv[\s-]*ma|x{1,3}|adults?\s*only|ao)',
    re.IGNORECASE,
)

def _explicit_flag(value):
    if value is True or type(value) is int and value==1:return True
    return isinstance(value,str) and len(value)<=40 and value.strip().casefold() in {
        '1','true','yes','sim','adult','adulto','adulta'
    }

def _explicit_age(value):
    if type(value) is int:return 18<=value<=21
    if not isinstance(value,str) or len(value)>80:return False
    normalized=''.join(c for c in unicodedata.normalize('NFKD',value.casefold())
                       if not unicodedata.combining(c)).strip()
    if normalized.isascii() and normalized.isdigit():
        return len(normalized)<=2 and 18<=int(normalized)<=21
    return bool(_ADULT_CERT.fullmatch(normalized))

def adult_metadata(row):
    """Recognize real provider-declared adult flags or age certificates.

    Item names/plots/IMDb scores cannot establish age eligibility. A missing
    or unknown certificate is not evidence of adult content; categories are
    checked separately by the caller. Inspect only known provider objects.
    """
    if not isinstance(row,dict):return False
    for source in (row,*(row.get(key) for key in _NESTED_KEYS)):
        if not isinstance(source,dict):continue
        if any(_explicit_flag(source.get(key)) for key in _FLAG_KEYS):return True
        if any(_explicit_age(source.get(key)) for key in _AGE_KEYS):return True
    return False

# Generic provider warning-cover labels are artwork, not title classifications.
# A title such as Sex Education is not an adult-content decision; only the
# *entire basename* of a known generic warning is rejected.
_GENERIC_ADULT_ART=re.compile(
    r'(?:sex|xxx+|porn(?:o|ography)?|adult(?:o|a)?|18\s*\+|\+\s*18|18[-_ ]?(?:plus|anos)|adult[-_ ]?(?:only|content))'
    r'(?:[-_ ]?(?:poster|cover|logo|warning|image|placeholder))?(?:[-_ ]?[0-9]{1,3})?', re.I)

def generic_adult_art(value):
    from urllib.parse import unquote, urlsplit
    if not isinstance(value,str):return False
    try:
        basename=unquote(urlsplit(value).path.rsplit('/',1)[-1])
        stem=basename.rsplit('.',1)[0] if '.' in basename else basename
        return bool(_GENERIC_ADULT_ART.fullmatch(stem.strip()))
    except ValueError:return False


def artwork_fingerprint(value):
    """Identity of one artwork resource, never the credentials themselves.
    HTTP and HTTPS delivery of the same URL share one identity; retain path
    and query exactly because they may select different image resources.
    The caller always scopes this digest to one catalogue storage revision.
    """
    import hashlib
    from urllib.parse import urlsplit
    if not isinstance(value,str) or not value:return None
    try:
        uri=urlsplit(value)
        if uri.scheme not in ('http','https') or not uri.hostname or uri.username or uri.password:return None
        authority=uri.hostname.lower()+(':'+str(uri.port) if uri.port not in (None,80,443) else '')
        return hashlib.sha256((authority+uri.path+'?'+uri.query).encode()).digest()
    except (ValueError,UnicodeError):return None


ARTWORK_FIELDS=frozenset((
    'logo','_relay_logo','tvg-logo','stream_icon','cover','poster','cover_big','movie_image',
    'series_poster','backdrop','_relay_backdrop','series_backdrop','backdrop_path','backdrops',
    'fanart','thumb','poster_url','poster_thumb','backdrop_thumb','backdrop_url',
    'snapshot_logo','snapshot_backdrop','tmdb_poster','tmdb_backdrop','_provider_posters',
))

def artwork_values(row):
    """Only known image aliases and trusted nested metadata objects."""
    if not isinstance(row,dict):return
    for name,value in row.items():
        if name in ARTWORK_FIELDS:
            for candidate in value if isinstance(value,list) else [value]:
                if isinstance(candidate,str) and candidate:yield candidate
        elif name in ('_provider_metadata','snapshot'):
            yield from artwork_values(value)


def scrub_artwork(row,rejected):
    """Remove unsafe aliases without mutating unrelated metadata fields."""
    if not isinstance(row,dict):return
    for name,value in list(row.items()):
        if name in ARTWORK_FIELDS:
            if isinstance(value,list):row[name]=[x for x in value if not rejected(x)]
            elif rejected(value):row[name]=''
        elif name in ('_provider_metadata','snapshot') and isinstance(value,dict):
            scrub_artwork(value,rejected)
