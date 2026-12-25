"""Logomarca oficial WhoVision (V branco + play roxo) para web/PWA/social.

Os PNGs são gerados no servidor a partir do mesmo desenho vetorial do
aplicativo, sem depender de binários versionados. Isso mantém painel, site,
atalho do iOS/Android e capa de compartilhamento com a mesma marca.
"""
from functools import lru_cache
from html import escape
from io import BytesIO

VERSION = "vplay-20261224"
SVG_PATH = "/brand/whovision-logo.svg"
ICON_192_PATH = "/brand/whovision-icon-192.png"
ICON_512_PATH = "/brand/whovision-icon-512.png"
ICON_MASKABLE_PATH = "/brand/whovision-icon-maskable-512.png"
APPLE_ICON_PATH = "/brand/whovision-apple-touch-icon.png"
COVER_PATH = "/brand/whovision-cover-1200x630.png"
FAVICON_PATH = "/favicon.ico"
# Splash escuro do atalho iOS: sem isto o iPhone mostra tela branca/cinza
# vazia entre tocar no atalho e o primeiro paint do aplicativo.
SPLASH_SIZES = (
    (1320, 2868, 3), (1260, 2736, 3), (1206, 2622, 3),
    (1290, 2796, 3), (1179, 2556, 3), (1284, 2778, 3), (1170, 2532, 3),
    (1242, 2688, 3), (1125, 2436, 3), (828, 1792, 2), (750, 1334, 2),
    (2048, 2732, 2), (1668, 2388, 2), (1536, 2048, 2),
)
SPLASH_PATHS = {
    f"/brand/whovision-splash-{w}x{h}.png": (w, h, ratio)
    for w, h, ratio in SPLASH_SIZES
}
ASSET_PATHS = frozenset((
    SVG_PATH, ICON_192_PATH, ICON_512_PATH, ICON_MASKABLE_PATH,
    APPLE_ICON_PATH, COVER_PATH, FAVICON_PATH, *SPLASH_PATHS,
))

DARK = (17, 9, 28, 255)       # #11091C
PURPLE = (167, 98, 255, 255)  # #A762FF
WHITE = (255, 255, 255, 255)
LILAC = (198, 172, 255, 255)

SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96" '
    'role="img" aria-label="WhoVision">'
    '<path fill="#11091C" d="M20 0h56q20 0 20 20v56q0 20-20 20H20'
    'Q0 96 0 76V20Q0 0 20 0Z"/>'
    '<path fill="#A762FF" d="M44 24l33 24-33 24Z"/>'
    '<path fill="#FFFFFF" d="M14 24h9l6 32 7-19 6 5-12 30h-7Z"/>'
    '</svg>'
)


def _versioned(path):
    return f"{path}?v={VERSION}"


HEAD = (
    f'<link rel="icon" type="image/svg+xml" href="{_versioned(SVG_PATH)}">'
    f'<link rel="icon" type="image/png" sizes="192x192" href="{_versioned(ICON_192_PATH)}">'
    f'<link rel="apple-touch-icon" sizes="180x180" href="{_versioned(APPLE_ICON_PATH)}">'
    '<meta name="theme-color" content="#11091C">'
)

_SPLASH_LINKS = "".join(
    f'<link rel="apple-touch-startup-image" '
    f'media="(device-width: {w // ratio}px) and '
    f'(device-height: {h // ratio}px) and '
    f'(-webkit-device-pixel-ratio: {ratio}) and (orientation: portrait)" '
    f'href="{_versioned(path)}">'
    for path, (w, h, ratio) in SPLASH_PATHS.items()
)

APP_HEAD = (
    HEAD
    + _SPLASH_LINKS
    + '<link rel="manifest" href="/tv/manifest.webmanifest">'
    + '<meta name="mobile-web-app-capable" content="yes">'
    + '<meta name="apple-mobile-web-app-capable" content="yes">'
    + '<meta name="apple-mobile-web-app-title" content="WhoVision">'
    + '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">'
)


def mark_html(css_class="brandMark"):
    return (
        f'<img class="{escape(css_class, quote=True)}" '
        f'src="{_versioned(SVG_PATH)}" alt="" aria-hidden="true" '
        'width="40" height="40" decoding="async">'
    )


def social_head(host, title, description, url):
    image = f"https://{host}{_versioned(COVER_PATH)}"
    return (
        f'<meta property="og:type" content="website">'
        f'<meta property="og:site_name" content="WhoVision">'
        f'<meta property="og:title" content="{escape(title, quote=True)}">'
        f'<meta property="og:description" content="{escape(description, quote=True)}">'
        f'<meta property="og:url" content="{escape(url, quote=True)}">'
        f'<meta property="og:image" content="{escape(image, quote=True)}">'
        '<meta property="og:image:type" content="image/png">'
        '<meta property="og:image:width" content="1200">'
        '<meta property="og:image:height" content="630">'
        '<meta property="og:image:alt" content="Logomarca WhoVision">'
        '<meta name="twitter:card" content="summary_large_image">'
        f'<meta name="twitter:title" content="{escape(title, quote=True)}">'
        f'<meta name="twitter:description" content="{escape(description, quote=True)}">'
        f'<meta name="twitter:image" content="{escape(image, quote=True)}">'
        '<meta name="twitter:image:alt" content="Logomarca WhoVision">'
    )


def _draw_symbol(draw, x, y, size):
    """Desenha V + play nas coordenadas 96x96 do vetor original."""
    k = size / 96.0
    draw.polygon(
        [(x + 44 * k, y + 24 * k), (x + 77 * k, y + 48 * k),
         (x + 44 * k, y + 72 * k)],
        fill=PURPLE,
    )
    draw.polygon(
        [(x + 14 * k, y + 24 * k), (x + 23 * k, y + 24 * k),
         (x + 29 * k, y + 56 * k), (x + 36 * k, y + 37 * k),
         (x + 42 * k, y + 42 * k), (x + 30 * k, y + 72 * k),
         (x + 23 * k, y + 72 * k)],
        fill=WHITE,
    )


def _icon_image(size, *, full_bleed=False, safe_zone=False):
    from PIL import Image, ImageDraw

    scale = 4
    canvas = size * scale
    image = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    if full_bleed:
        draw.rectangle((0, 0, canvas, canvas), fill=DARK)
    else:
        draw.rounded_rectangle(
            (0, 0, canvas - 1, canvas - 1),
            radius=canvas * 20 / 96,
            fill=DARK,
        )
    symbol = canvas * (0.78 if safe_zone else 1.0)
    offset = (canvas - symbol) / 2
    _draw_symbol(draw, offset, offset, symbol)
    return image.resize((size, size), Image.LANCZOS)


def _png(image):
    out = BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


def _cover_image():
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    width, height = 1200, 630
    image = Image.new("RGB", (width, height), (7, 4, 18))
    pixels = image.load()
    for yy in range(height):
        for xx in range(width):
            # Degradê roxo/preto discreto, sem arte de conteúdo fictícia.
            glow = max(0.0, 1.0 - (((xx - 300) / 620) ** 2 + ((yy - 300) / 430) ** 2))
            edge = max(0.0, 1.0 - (((xx - 1080) / 520) ** 2 + ((yy - 80) / 360) ** 2))
            pixels[xx, yy] = (
                int(7 + 54 * glow + 28 * edge),
                int(4 + 18 * glow + 8 * edge),
                int(18 + 92 * glow + 58 * edge),
            )

    glow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow_layer)
    glow_draw.ellipse((70, 105, 520, 555), fill=(124, 58, 237, 105))
    glow_draw.ellipse((860, -150, 1320, 300), fill=(167, 98, 255, 58))
    image = Image.alpha_composite(
        image.convert("RGBA"),
        glow_layer.filter(ImageFilter.GaussianBlur(70)),
    )
    draw = ImageDraw.Draw(image)

    icon = _icon_image(300)
    image.alpha_composite(icon, (105, 165))
    draw = ImageDraw.Draw(image)

    def font(size):
        try:
            return ImageFont.load_default(size=size)
        except TypeError:  # Pillow antigo: mantém a capa gerável.
            return ImageFont.load_default()

    def bold_text(xy, text, size, fill):
        face = font(size)
        stroke = max(1, round(size / 42))
        draw.text(xy, text, font=face, fill=fill,
                  stroke_width=stroke, stroke_fill=fill)
        return draw.textbbox(xy, text, font=face, stroke_width=stroke)

    x, y = 455, 205
    who_box = bold_text((x, y), "Who", 118, WHITE)
    bold_text((who_box[2] - 4, y), "Vision", 118, LILAC)
    bold_text((x + 4, y + 145), "Painel e aplicativo oficial", 38, (226, 216, 245, 255))
    draw.rounded_rectangle((x + 4, y + 205, x + 330, y + 213), radius=4, fill=PURPLE)
    return image.convert("RGB")


def _splash_image(width, height):
    """Fundo escuro WhoVision + símbolo central, no tamanho exato do iOS."""
    from PIL import Image, ImageDraw, ImageFilter

    image = Image.new("RGB", (width, height), (7, 4, 18))
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(glow)
    cx, cy = width // 2, height // 2
    radius = int(min(width, height) * 0.62)
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius),
                 fill=(124, 58, 237, 96))
    image = Image.alpha_composite(
        image.convert("RGBA"), glow.filter(ImageFilter.GaussianBlur(90)))
    icon_size = int(min(width, height) * 0.34)
    icon = _icon_image(icon_size)
    image.alpha_composite(icon, (cx - icon_size // 2, cy - icon_size // 2))
    return image.convert("RGB")


@lru_cache(maxsize=24)
def asset(path):
    """Retorna (bytes, content-type) de um asset de marca conhecido."""
    if path == SVG_PATH:
        return SVG.encode("utf-8"), "image/svg+xml; charset=utf-8"
    if path == ICON_192_PATH:
        return _png(_icon_image(192)), "image/png"
    if path == ICON_512_PATH:
        return _png(_icon_image(512)), "image/png"
    if path == ICON_MASKABLE_PATH:
        return _png(_icon_image(512, full_bleed=True, safe_zone=True)), "image/png"
    if path == APPLE_ICON_PATH:
        return _png(_icon_image(180, full_bleed=True, safe_zone=True)), "image/png"
    if path == COVER_PATH:
        return _png(_cover_image()), "image/png"
    if path in SPLASH_PATHS:
        width, height, _ratio = SPLASH_PATHS[path]
        return _png(_splash_image(width, height)), "image/png"
    if path == FAVICON_PATH:
        out = BytesIO()
        _icon_image(64).save(out, format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])
        return out.getvalue(), "image/x-icon"
    raise KeyError(path)


def manifest_icons():
    return [
        {"src": _versioned(ICON_192_PATH), "sizes": "192x192",
         "type": "image/png", "purpose": "any"},
        {"src": _versioned(ICON_512_PATH), "sizes": "512x512",
         "type": "image/png", "purpose": "any"},
        {"src": _versioned(ICON_MASKABLE_PATH), "sizes": "512x512",
         "type": "image/png", "purpose": "maskable"},
    ]
