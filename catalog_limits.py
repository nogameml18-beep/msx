"""Import budgets. Log only internal identifiers, units and measured numbers."""
import json
import logging
import os

_LOG = logging.getLogger('whovision.catalog')
MiB = 1024 * 1024

# A new import cap must not prevent playback from an already published list.
MAX_SEQUENCE = 50_000_000

# (default, largest supported configuration). Read at import-job boundaries.
_LIMITS = {
    'MAX_ITEMS': (3_000_000, MAX_SEQUENCE),
    'M3U_MAX_BYTES': (2048 * MiB, 64 * 1024 * MiB),
    'M3U_MAX_LINE_BYTES': (256 * 1024, 8 * MiB),
    'XTREAM_MAX_BUFFERED_BYTES': (16 * MiB, 64 * MiB),
    'XTREAM_MAX_RESPONSE_BYTES': (2048 * MiB, 64 * 1024 * MiB),
    'XTREAM_MAX_RECORD_BYTES': (2 * MiB, 16 * MiB),
    'XTREAM_MAX_CATEGORIES': (50_000, 500_000),
    'XTREAM_MAX_CATEGORY_BYTES': (32 * MiB, 128 * MiB),
    'XTREAM_MAX_REQUESTS': (10_000, 100_000),
    'XTREAM_MAX_STAGED_BYTES': (2048 * MiB, 64 * 1024 * MiB),
    'SYNC_SECONDS': (3600, 86400),
}


def budget(name):
    default, maximum = _LIMITS[name]
    raw = os.getenv('WV_CATALOG_' + name, '').strip()
    if raw.isascii() and raw.isdecimal() and len(raw) <= 12:
        value = int(raw)
        if 0 < value <= maximum:
            return value
    return default


def log_limit(limit, current, ceiling, unit, *, stage, minimum=False):
    _LOG.warning(json.dumps(dict(event='catalog_sync_limit', level='warning',
        limit=limit, current=current, ceiling=ceiling, unit=unit, stage=stage,
        comparison='minimum' if minimum else 'maximum'), separators=(',', ':')))


class CatalogStoragePressure(ValueError):
    def __init__(self, cause='storage_pressure'):
        super().__init__('Espaço de armazenamento insuficiente para importar')
        self.cause = cause


class CatalogLimitError(ValueError):
    """Already logged at the measurement site, before any catch or fallback."""

    def __init__(self, limit, message):
        super().__init__(message)
        self.limit = limit


def check_limit(limit, current, ceiling, unit, *, stage, message='Limite do catálogo excedido'):
    if current > ceiling:
        log_limit(limit, current, ceiling, unit, stage=stage)
        raise CatalogLimitError(limit, message)
