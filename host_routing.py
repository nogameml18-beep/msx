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
    """Área inicial oficial, sem formulário de senha e sem dado inventado."""
    if kind == "panel":
        return _panel_landing()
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


def _panel_landing():
    app = "https://" + APP_HOST
    panel = "https://" + PANEL_HOST
    cards = "".join(
        f"<article><h3>{t}</h3><p>{d}</p></article>" for t, d in (
            ("Clientes e dispositivos", "Ative e gerencie clientes e aparelhos com plano mensal de 30 dias."),
            ("Revendas e créditos", "Controle revendas, créditos e vencimentos em um só lugar."),
            ("DNS e código do provedor", "Cadastre a DNS do servidor e conecte o cliente pelo código do provedor, usuário e senha."),
            ("Listas e catálogo", "Listas M3U/Xtream sincronizadas, com capas e guia vindos da própria lista."),
        ))
    devices = "".join(f"<li>{d}</li>" for d in (
        "Android (celular e TV)", "Amazon Fire TV Stick", "LG webOS",
        "Samsung Tizen", "Media Station X (MSX)"))
    return (
        "<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<title>WhoVision | Painel administrativo</title>"
        "<meta name=\"description\" content=\"Área oficial do painel administrativo WhoVision para administradores e revendedores autorizados.\">"
        f"<link rel=\"canonical\" href=\"{panel}/\">"
        "<meta property=\"og:type\" content=\"website\">"
        "<meta property=\"og:title\" content=\"WhoVision | Painel administrativo\">"
        "<meta property=\"og:description\" content=\"Gestão de clientes, revendas, créditos, DNS e código do provedor.\">"
        f"<meta property=\"og:url\" content=\"{panel}/\">"
        "<link rel=\"icon\" href=\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='14' fill='%237c3aed'/%3E%3Ctext x='32' y='42' font-size='30' font-family='Arial' font-weight='700' fill='white' text-anchor='middle'%3EW%3C/text%3E%3C/svg%3E\">"
        "<style>*{box-sizing:border-box}body{margin:0;background:radial-gradient(900px 500px at 80% -10%,#3b1470 0,transparent 60%),radial-gradient(700px 420px at 0 0,#1b0f3a 0,transparent 55%),#07080b;color:#f5f5f7;font:16px/1.6 system-ui,Arial,sans-serif}"
        "a{color:inherit}.wrap{max-width:1080px;margin:0 auto;padding:24px 20px 48px}"
        "header{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:10px 0 28px;flex-wrap:wrap}"
        ".brand{font-size:26px;font-weight:800;letter-spacing:-.02em}.brand b{color:#c084fc}"
        ".hero{padding:36px 0 30px;max-width:720px}.tag{color:#c084fc;font-weight:700;letter-spacing:.14em;font-size:12px;text-transform:uppercase}"
        "h1{font-size:clamp(34px,6vw,56px);line-height:1.05;margin:12px 0;letter-spacing:-.03em}"
        ".sub{color:#b9b9c4;font-size:18px;margin:0 0 26px}"
        ".cta{display:flex;gap:12px;flex-wrap:wrap}.btn{display:inline-block;padding:14px 24px;border-radius:999px;text-decoration:none;font-weight:700;border:1px solid #3a3a4a}"
        ".btn.primary{background:linear-gradient(105deg,#6d28d9,#d946ef);border-color:transparent;color:#fff}"
        ".btn:focus-visible,a:focus-visible{outline:3px solid #fff;outline-offset:3px}"
        "section{margin-top:38px}h2{font-size:24px;margin:0 0 16px}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}"
        "article{background:#101018;border:1px solid #23232f;border-radius:18px;padding:20px}"
        "article h3{margin:0 0 8px;font-size:17px}article p{margin:0;color:#b9b9c4}"
        "ul.devices{display:flex;flex-wrap:wrap;gap:10px;list-style:none;margin:0;padding:0}"
        "ul.devices li{border:1px solid #2c2c3c;border-radius:999px;padding:8px 14px;color:#e7e7ee}"
        "footer{margin-top:44px;border-top:1px solid #1e1e2a;padding-top:20px;color:#9a9aa8;font-size:14px}"
        "footer strong{color:#e7e7ee}</style></head><body><div class=\"wrap\">"
        "<header><div class=\"brand\">Who<b>Vision</b></div>"
        "<a class=\"btn primary\" href=\"/admin\">Entrar no painel</a></header>"
        "<main><div class=\"hero\"><div class=\"tag\">Painel administrativo oficial</div>"
        "<h1>Gestão WhoVision em um só lugar</h1>"
        "<p class=\"sub\">Área oficial para administradores e revendedores autorizados gerenciarem clientes, revendas, créditos, DNS e código do provedor.</p>"
        "<div class=\"cta\"><a class=\"btn primary\" href=\"/admin\">Entrar no painel</a>"
        f"<a class=\"btn\" href=\"{app}/tv\">Abrir o aplicativo</a>"
        f"<a class=\"btn\" href=\"{app}/download\">Baixar o aplicativo</a></div></div>"
        f"<section aria-label=\"Recursos do painel\"><h2>Recursos do painel</h2><div class=\"grid\">{cards}</div></section>"
        f"<section aria-label=\"Dispositivos suportados\"><h2>Dispositivos suportados</h2><ul class=\"devices\">{devices}</ul></section>"
        "</main><footer><p><strong>Domínio oficial:</strong> " + PANEL_HOST +
        ". Só digite sua senha neste endereço. O aplicativo fica em " + APP_HOST +
        ".</p><p>WhoVision · Painel administrativo</p></footer></div></body></html>"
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
