"""Public installation metadata for the WhoVision panel. No account data."""
from pathlib import Path

import brand_assets

MANIFEST_HEAD = '<link rel="manifest" href="/admin/manifest.webmanifest">'
HEAD = MANIFEST_HEAD + brand_assets.HEAD
MANIFEST_PATH = "/admin/manifest.webmanifest"
# URLs antigas continuam respondendo, agora com a logomarca V+play, para
# atalhos e caches criados antes da troca não ficarem com o ícone só "W".
ICON_PATHS = {192: "/admin/panel-192.png", 512: "/admin/panel-512.png"}
WORKER_PATH = "/admin/panel-sw.js"
ASSET_PATHS = {MANIFEST_PATH, WORKER_PATH, *ICON_PATHS.values()}


def asset(path, dedicated_panel):
    if path == MANIFEST_PATH:
        return {
            "id": "/admin",
            "name": "WhoVision Web",
            "short_name": "WhoVision",
            "lang": "pt-BR",
            "description": "Painel de gestão de clientes, revendas e créditos do WhoVision.",
            "start_url": "/admin",
            # The public landing page belongs to the app only on painel.*.
            "scope": "/" if dedicated_panel else "/admin",
            "display": "standalone",
            "background_color": "#11091C",
            "theme_color": "#11091C",
            "icons": brand_assets.manifest_icons(),
        }, "application/manifest+json; charset=utf-8", {"Cache-Control": "no-cache"}
    if path not in ASSET_PATHS:
        raise KeyError(path)
    if path == WORKER_PATH:
        data = Path(__file__).with_name(path.split("/")[-1]).read_bytes()
        # /admin has no trailing slash, outside the script's default /admin/ scope.
        return data, "text/javascript; charset=utf-8", {
            "Service-Worker-Allowed": "/admin", "Cache-Control": "no-cache",
        }
    size = 192 if path.endswith("192.png") else 512
    data, kind = brand_assets.asset(
        brand_assets.ICON_192_PATH if size == 192 else brand_assets.ICON_512_PATH)
    return data, kind, {"Cache-Control": "public, max-age=86400"}
