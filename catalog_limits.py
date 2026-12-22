"""Bounded catalogue limits and secret-free structured diagnostics."""
import json
import logging
import os

LOG = logging.getLogger('whovision.catalog.limits')
M3U_HARD_ITEMS = 10_000_000


def configured(name, default, hard_max, *, minimum=1):
    """Read on each import so a changed configuration applies to new jobs.

    Unset, malformed or out-of-range values cannot disable safety ceilings.
    Do not expose the raw environment value in diagnostics.
    """
    try:
        raw = os.environ.get(name)
        if raw is None:
            return default
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(hard_max, value))


def m3u_items():
    return configured('WV_CATALOG_M3U_MAX_ITEMS', 2_000_000, M3U_HARD_ITEMS)


def m3u_bytes():
    return configured('WV_CATALOG_M3U_MAX_BYTES', 1_000_000_000, 4_000_000_000)


def wire_bytes():
    return configured('WV_CATALOG_M3U_MAX_WIRE_BYTES', m3u_bytes(), 4_000_000_000)


def line_bytes():
    return configured('WV_CATALOG_M3U_MAX_LINE_BYTES', 65_536, 262_144)


def m3u_seconds():
    return configured('WV_CATALOG_M3U_MAX_SECONDS', 600, 3600)


def diagnostic(limit, current, ceiling, *, comparison='above'):
    # Limit name is always a static call-site identifier, measurements only.
    LOG.warning('catalog_limit %s', json.dumps(dict(event='catalog_limit', level='warning',
        limit=limit, current=int(current), ceiling=int(ceiling), comparison=comparison), separators=(',', ':')))


class CatalogLimitExceeded(ValueError):
    def __init__(self, limit, current, ceiling, message='Limite do catálogo excedido'):
        self.limit, self.current, self.ceiling = limit, int(current), int(ceiling)
        diagnostic(limit, current, ceiling)
        super().__init__(message)


def enforce(limit, current, ceiling, message='Limite do catálogo excedido'):
    if current > ceiling:
        raise CatalogLimitExceeded(limit, current, ceiling, message)
