"""Public installation metadata for the WhoVision panel. No account data."""
from pathlib import Path

HEAD = (
    '<link rel="manifest" href="/admin/manifest.webmanifest">'
    '<meta name="theme-color" content="#0b0d15">'
    '<link rel="icon" type="image/png" sizes="192x192" href="/admin/panel-192.png">'
    '<link rel="apple-touch-icon" href="/admin/panel-192.png">'
)
MANIFEST_PATH = "/admin/manifest.webmanifest"
ICON_PATHS = {size: f"/admin/panel-{size}.png" for size in (192, 512)}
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
            "background_color": "#0b0d15",
            "theme_color": "#0b0d15",
            "icons": [
                {"src": src, "sizes": f"{size}x{size}", "type": "image/png",
                 "purpose": "any maskable"}
                for size, src in ICON_PATHS.items()
            ],
        }, "application/manifest+json; charset=utf-8", {"Cache-Control": "no-cache"}
    if path not in ASSET_PATHS:
        raise KeyError(path)
    data = Path(__file__).with_name(path.split("/")[-1]).read_bytes()
    if path == WORKER_PATH:
        # /admin has no trailing slash, outside the script's default /admin/ scope.
        return data, "text/javascript; charset=utf-8", {
            "Service-Worker-Allowed": "/admin", "Cache-Control": "no-cache",
        }
    return data, "image/png", {"Cache-Control": "public, max-age=86400"}
