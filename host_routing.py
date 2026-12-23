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
    "/api/build", "/media/", "/download",
)
SHARED_PATHS = ("/", "/health", "/robots.txt", "/sitemap.xml", "/favicon.ico")


def classify(path):
    """'admin', 'app' ou 'shared' para um caminho de URL."""
    if path in SHARED_PATHS:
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
    """Raiz institucional mínima, sem formulário de senha e sem dado inventado."""
    if kind == "panel":
        title = "WhoVision | Painel administrativo"
        heading = "Painel administrativo WhoVision"
        text = "Área oficial de administração do WhoVision para administradores e revendedores autorizados."
        action = '<a href="/admin">Entrar no painel</a>'
    else:
        title = "WhoVision"
        heading = "WhoVision"
        text = "Aplicativo de TV e catálogo WhoVision para Android, Fire TV, LG, Samsung e Media Station X."
        action = '<a href="/tv">Abrir o aplicativo</a> <a href="/download">Baixar o aplicativo Android</a>'
    return (
        "<!doctype html><html lang=\"pt-BR\"><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>{title}</title>"
        "<style>body{margin:0;min-height:100vh;display:grid;place-items:center;"
        "background:#07080b;color:#f5f5f7;font:16px system-ui,Arial,sans-serif}"
        "main{max-width:560px;padding:32px;text-align:center}"
        "h1{font-size:34px;margin:0 0 12px}p{color:#b9b9c4;line-height:1.6}"
        "a{display:inline-block;margin:8px 4px;padding:12px 20px;border-radius:999px;"
        "background:linear-gradient(105deg,#6d28d9,#d946ef);color:#fff;"
        "text-decoration:none;font-weight:700}</style>"
        f"<main><h1>{heading}</h1><p>{text}</p>{action}</main></html>"
    )


ROBOTS = "User-agent: *\nAllow: /$\nDisallow: /admin\nDisallow: /api/\nDisallow: /tv\nDisallow: /msx/\n"


def sitemap(kind):
    host = PANEL_HOST if kind == "panel" else APP_HOST
    paths = ["/", "/admin"] if kind == "panel" else ["/", "/download"]
    urls = "".join(f"<url><loc>https://{host}{p}</loc></url>" for p in paths)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + urls + "</urlset>"
    )
