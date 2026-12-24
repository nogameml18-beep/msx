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
SHARED_PATHS = ("/", "/ajuda", "/health", "/robots.txt", "/sitemap.xml", "/favicon.ico")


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


def _landing_shell(title, description, canonical, body, pwa=False):
    return (
        "<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">"
        f"<title>{title}</title><meta name=\"description\" content=\"{description}\">"
        f"<link rel=\"canonical\" href=\"{canonical}\">"
        "<meta property=\"og:type\" content=\"website\">"
        f"<meta property=\"og:title\" content=\"{title}\">"
        f"<meta property=\"og:description\" content=\"{description}\">"
        f"<meta property=\"og:url\" content=\"{canonical}\">"
        + (admin_pwa.HEAD if pwa else "") +
        "<style>*{box-sizing:border-box}body{margin:0;min-height:100vh;color:#f7f5ff;"
        "background:radial-gradient(900px 520px at 85% -10%,#3b1470 0,transparent 60%),"
        "radial-gradient(720px 460px at 0 0,#1b0f3a 0,transparent 55%),#07080b;"
        "font:16px/1.6 Inter,system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',Arial,sans-serif}"
        ".wrap{width:min(1120px,100%);margin:0 auto;padding:22px clamp(16px,4vw,42px) 52px}"
        "header{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;padding:8px 0 30px}"
        ".brand{font-size:1.65rem;font-weight:900;letter-spacing:-.045em;color:#fff;text-decoration:none}.brand b{color:#c6acff}"
        ".headActions{display:flex;gap:9px;align-items:center;flex-wrap:wrap}"
        ".btn{display:inline-flex;align-items:center;justify-content:center;min-height:48px;padding:11px 19px;"
        "border:1px solid #454b60;border-radius:999px;background:#171b29;color:#f7f5ff;text-decoration:none;font-weight:800;"
        "transition:transform .18s ease,border-color .18s ease,background .18s ease}"
        ".btn:hover{transform:translateY(-1px);border-color:#9276cc}.btn.primary{background:linear-gradient(105deg,#6d28d9,#c026d3);border-color:transparent;color:#fff}"
        ".helpBtn{width:48px;padding:0;font-size:1.3rem;background:#2a2142;border-color:#7252b5}"
        ".hero{max-width:760px;padding:28px 0 34px}.tag{color:#c6acff;font-size:.72rem;font-weight:850;letter-spacing:.16em;text-transform:uppercase}"
        "h1{margin:12px 0;font-size:clamp(2.35rem,6vw,4.4rem);line-height:1.02;letter-spacing:-.05em}"
        ".sub{margin:0 0 26px;color:#bcc1d4;font-size:1.08rem;max-width:640px}.cta{display:flex;gap:11px;flex-wrap:wrap}"
        "section{margin-top:34px}h2{margin:0 0 16px;font-size:1.45rem;letter-spacing:-.025em}"
        ".grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}"
        "article{display:grid;align-content:start;gap:12px;min-height:168px;padding:20px;border:1px solid #343a4f;border-radius:22px;"
        "background:linear-gradient(155deg,#1a1e2e,#121522 72%);box-shadow:0 14px 36px #05070d33}"
        ".icon{display:grid;place-items:center;width:46px;height:46px;border:1px solid #5d477d;border-radius:15px;background:#2a2142;color:#e2cfff;font-weight:850}"
        "article h3{margin:0;font-size:1.05rem;line-height:1.3;letter-spacing:-.01em}article p{margin:0;color:#bcc1d4;font-size:.94rem;line-height:1.5}"
        "ul.devices{display:flex;flex-wrap:wrap;gap:9px;list-style:none;margin:0;padding:0}"
        "ul.devices li{border:1px solid #3b4053;border-radius:999px;padding:8px 14px;background:#141827;color:#e9e6f5;font-weight:650}"
        "footer{margin-top:44px;border-top:1px solid #2c3040;padding-top:20px;color:#aeb4c8;font-size:.92rem}footer strong{color:#f2efff}"
        "a:focus-visible{outline:3px solid #e3c6ff;outline-offset:3px}"
        "@media(max-width:900px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}}"
        "@media(max-width:560px){.wrap{padding-top:16px}header{padding-bottom:20px}.headActions{width:100%}.headActions .btn{flex:1}.headActions .helpBtn{flex:0 0 48px}"
        ".hero{padding-top:18px}.cta .btn{flex:1 1 100%}.grid{grid-template-columns:minmax(0,1fr)}article{min-height:0}}"
        "@media(prefers-reduced-motion:reduce){.btn{transition:none}.btn:hover{transform:none}}"
        "</style></head><body><div class=\"wrap\">" + body + "</div></body></html>"
    )


def _landing_header(primary_label, primary_href):
    return (
        "<header><a class=\"brand\" href=\"/\">Who<b>Vision</b></a>"
        "<nav class=\"headActions\" aria-label=\"Atalhos\">"
        "<a class=\"btn helpBtn\" href=\"/ajuda\" aria-label=\"Ajudas e Links\" title=\"Ajudas e Links\">?</a>"
        f"<a class=\"btn primary\" href=\"{primary_href}\">{primary_label}</a>"
        "</nav></header>"
    )


def _landing_cards(cards):
    return "".join(
        f"<article><span class=\"icon\" aria-hidden=\"true\">{icon}</span><h3>{title}</h3><p>{text}</p></article>"
        for icon, title, text in cards
    )


def landing_html(kind):
    """Área inicial oficial, sem formulário de senha e sem dado inventado."""
    if kind == "panel":
        return _panel_landing()
    panel = "https://" + PANEL_HOST
    cards = _landing_cards((
        ("▶", "Android e Fire TV", "Aplicativo oficial para celular, TV e Fire TV Stick."),
        ("TV", "Smart TVs", "LG webOS e Samsung Tizen pelo aplicativo da TV."),
        ("MSX", "Media Station X", "Use tv.whovision.online no Start Parameter, com HTTPS."),
        ("?", "Ajudas e Links", "Tutoriais curtos de login, painel e solução de problemas."),
    ))
    body = (
        _landing_header("Entrar no painel", panel + "/admin")
        + "<main><div class=\"hero\"><div class=\"tag\">Aplicativo oficial</div>"
        "<h1>WhoVision na sua TV</h1>"
        "<p class=\"sub\">Filmes, séries e canais da sua lista, em um só aplicativo.</p>"
        "<div class=\"cta\"><a class=\"btn primary\" href=\"/tv\">Abrir o aplicativo</a>"
        "<a class=\"btn\" href=\"/download\">Baixar o aplicativo Android</a></div></div>"
        f"<section aria-label=\"Dispositivos suportados\"><h2>Onde assistir</h2><div class=\"grid\">{cards}</div></section>"
        "</main><footer><strong>Domínio oficial:</strong> " + APP_HOST +
        ". Painel administrativo em " + PANEL_HOST + ".</footer>"
    )
    return _landing_shell(
        "WhoVision | Aplicativo oficial",
        "Aplicativo WhoVision para Android, Fire TV, LG, Samsung e Media Station X.",
        "https://" + APP_HOST + "/",
        body,
    )


def _panel_landing():
    app = "https://" + APP_HOST
    panel = "https://" + PANEL_HOST
    cards = _landing_cards((
        ("◎", "Clientes e dispositivos", "Ativação mensal e aparelhos em um só lugar."),
        ("◆", "Revendas e créditos", "Master, Revenda e créditos mensais."),
        ("⌘", "DNS e código do provedor", "O cliente conecta sem digitar a DNS."),
        ("≣", "Listas e catálogo", "Capas e guia vindos da própria lista."),
    ))
    devices = "".join(f"<li>{d}</li>" for d in (
        "Android (celular e TV)", "Amazon Fire TV Stick", "LG webOS",
        "Samsung Tizen", "Media Station X (MSX)"))
    body = (
        _landing_header("Entrar no painel", "/admin")
        + "<main><div class=\"hero\"><div class=\"tag\">Painel administrativo oficial</div>"
        "<h1>Gestão WhoVision em um só lugar</h1>"
        "<p class=\"sub\">Clientes, revendas, créditos, DNS e código do provedor.</p>"
        "<div class=\"cta\">"
        f"<a class=\"btn primary\" href=\"{app}/tv\">Abrir o aplicativo</a>"
        f"<a class=\"btn\" href=\"{app}/download\">Baixar o aplicativo</a></div></div>"
        f"<section aria-label=\"Recursos do painel\"><h2>Recursos do painel</h2><div class=\"grid\">{cards}</div></section>"
        f"<section aria-label=\"Dispositivos suportados\"><h2>Dispositivos suportados</h2><ul class=\"devices\">{devices}</ul></section>"
        "</main><footer><p><strong>Domínio oficial:</strong> " + PANEL_HOST +
        ". Só digite sua senha neste endereço. O aplicativo fica em " + APP_HOST +
        ".</p><p>WhoVision · Painel administrativo</p></footer>"
    )
    return _landing_shell(
        "WhoVision | Painel administrativo",
        "Área oficial do painel administrativo WhoVision para administradores e revendedores autorizados.",
        panel + "/",
        body,
        pwa=True,
    )


ROBOTS = "User-agent: *\nAllow: /$\nDisallow: /admin\nDisallow: /api/\nDisallow: /tv\nDisallow: /msx/\n"


def sitemap(kind):
    host = PANEL_HOST if kind == "panel" else APP_HOST
    paths = ["/", "/ajuda", "/admin"] if kind == "panel" else ["/", "/ajuda", "/download"]
    urls = "".join(f"<url><loc>https://{host}{p}</loc></url>" for p in paths)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + urls + "</urlset>"
    )
