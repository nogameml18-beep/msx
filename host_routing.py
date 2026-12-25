"""Separação de domínios WhoVision: painel x aplicativo/MSX.

- painel.whovision.online  -> somente painel administrativo e APIs admin
- tv.whovision.online      -> aplicativo, MSX, APIs do app e OTA (inalterado)
- qualquer outro Host (local, preview, domínio padrão do Railway) -> sem
  restrição, para desenvolvimento e contingência continuarem funcionando.

A decisão usa apenas o Host da requisição comparado a nomes exatos
configurados por ambiente; X-Forwarded-Host nunca é aceito como prova,
porque pode ser forjado por quem chama a origem diretamente.
"""
import os
import re

import admin_pwa
import home_page

PANEL_HOST = (os.environ.get("WV_PANEL_HOST") or "painel.whovision.online").strip().lower()
APP_HOST = (os.environ.get("WV_APP_HOST") or "tv.whovision.online").strip().lower()

_HOST_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+")


def normalize_host(value):
    """Host normalizado (minúsculo, sem porta) ou '' se inválido/ausente."""
    host = (value or "").strip().lower()
    if host.endswith(":443") or host.endswith(":80"):
        host = host.rsplit(":", 1)[0]
    if not host or len(host) > 253 or not _HOST_RE.fullmatch(host):
        return ""
    return host


def surface(host):
    """'panel', 'app' ou None (host desconhecido = sem restrição)."""
    host = normalize_host(host)
    if host and host == PANEL_HOST:
        return "panel"
    if host and host == APP_HOST:
        return "app"
    return None


ADMIN_PREFIXES = ("/admin", "/api/admin")
APP_PREFIXES = (
    "/tv", "/msx", "/api/device", "/api/msx", "/api/android", "/api/sync",
    "/api/presence",
    "/api/build", "/media/", "/download",
)
SHARED_PATHS = ("/", "/ajuda", "/privacidade", "/termos", "/denuncias",
                "/ativar", "/ativar-tv", "/api/public/copyright-reports",
                "/api/public/activate-tv", "/api/public/activate-state",
                "/api/public/free-trial", "/api/public/activation-qr", "/health", "/robots.txt",
                "/sitemap.xml", "/favicon.ico")


def classify(path):
    """'admin', 'app' ou 'shared' para um caminho de URL."""
    if path in SHARED_PATHS or path.startswith("/brand/"):
        return "shared"
    if path in ("/admin", "/admin-original", "/reseller/signup") or path.startswith("/admin/") or path == "/api/admin" or path.startswith("/api/admin/") or path == "/api/reseller/signup":
        return "admin"
    for prefix in APP_PREFIXES:
        if path == prefix or path.startswith(prefix.rstrip("/") + "/") or (prefix.endswith("/") and path.startswith(prefix)):
            return "app"
    return "shared"


def decision(host, path, method="GET"):
    """None = seguir normal; ('redirect', url) ou ('not_found', None).

    Páginas (GET/HEAD) redirecionam para o domínio certo preservando o
    caminho; APIs respondem 404 no domínio errado, sem vazar existência
    nem quebrar clientes instalados com erro de CORS em redirect POST.
    """
    kind = surface(host)
    if kind is None:
        return None
    area = classify(path)
    if area == "shared" or area == ("admin" if kind == "panel" else "app"):
        return None
    target_host = PANEL_HOST if area == "admin" else APP_HOST
    if path.startswith("/api/") or path.endswith(".json") or method.upper() not in ("GET", "HEAD"):
        return ("not_found", None)
    return ("redirect", "https://" + target_host + path)


def security_headers(path, https):
    """Headers de segurança por área; CSP do app é compatível com player/MSX."""
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    }
    if https:
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if classify(path) == "admin":
        headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; "
            "connect-src 'self'; font-src 'self' data:; object-src 'none'; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        headers["X-Frame-Options"] = "DENY"
    else:
        headers["Content-Security-Policy"] = (
            "default-src 'self' https: data: blob:; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval' https:; "
            "style-src 'self' 'unsafe-inline' https:; img-src * data: blob:; "
            "media-src * blob: data:; connect-src *; font-src * data:; "
            "frame-ancestors *; base-uri 'self'"
        )
    return headers


def landing_html(kind):
    """Tela inicial oficial compartilhada, sem formulário de senha."""
    return home_page.home_html(
        kind, PANEL_HOST, APP_HOST, pwa_head=admin_pwa.MANIFEST_HEAD)


ROBOTS = "User-agent: *\nAllow: /$\nDisallow: /admin\nDisallow: /api/\nDisallow: /tv\nDisallow: /msx/\n"


def sitemap(kind):
    host = PANEL_HOST if kind == "panel" else APP_HOST
    legal = ["/privacidade", "/termos", "/denuncias", "/ativar"]
    paths = ["/", "/admin"] + legal if kind == "panel" else ["/", "/download"] + legal
    urls = "".join(f"<url><loc>https://{host}{p}</loc></url>" for p in paths)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + urls + "</urlset>"
    )
