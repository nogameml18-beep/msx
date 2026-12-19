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
    return bool(_WORD.search(text.replace('_',' ')))


def adult_category(value):
    """Honor explicit category labels, never guess from item titles."""
    return isinstance(value,str) and bool(value) and _labeled(value[:500])
