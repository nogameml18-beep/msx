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
