"""Render actual native interaction fixture JSON with the official MSX web app.
No production endpoint or customer data is accessed. Fixture images are
generated solely for visual QA; MSX itself performs all layout rendering.
"""
import base64
import io
import json
import pathlib
import re
import sys
from urllib.parse import urlencode
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path("msx-visual-json")
OUT = pathlib.Path("msx-visual-evidence")
OUT.mkdir(exist_ok=True)
EXPECTED = {
    "home-empty-ranking": "Futebol",
    "home-ranked": "Futebol",
    "home-recent": "Adicionados recentemente",
    "home-long-title": "Cinematográfica",
    "top-filmes": "Top 10 filmes",
    "categories": "Categoria 12",
    "personal-recent": "Visto por último",
    "personal-watching": "Continuar assistindo",
    "cinema-entry-pending": "Abrir login e ativação",
    "cinema-entry-mac": "Código de vínculo",
    "cinema-entry-consent": "Entrar mantendo validação",
    "cinema-entry-exit": "Não, continuar",
    "cinema-entry-no-qr-pending": "Abrir login e ativação",
    "cinema-entry-no-qr-waiting": "Licença ativa",
    "cinema-entry-no-qr-renewal": "Licença vencida",
}
ART = """<svg xmlns="http://www.w3.org/2000/svg" width="600" height="900"><defs><linearGradient id="g" x2="1" y2="1"><stop stop-color="#433b80"/><stop offset="1" stop-color="#112335"/></linearGradient></defs><rect width="600" height="900" fill="url(#g)"/><circle cx="300" cy="350" r="130" fill="#7c65a5"/><path d="M0 750L300 430 600 750V900H0Z" fill="#141b29"/></svg>"""
BACKDROP = """<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080"><defs><linearGradient id="g"><stop stop-color="#101019"/><stop offset="1" stop-color="#283b65"/></linearGradient></defs><rect width="1920" height="1080" fill="url(#g)"/><circle cx="1420" cy="470" r="280" fill="#645386"/><path d="M0 1080L1100 540 1920 900V1080Z" fill="#182037"/></svg>"""

def run():
    failures = []
    report = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for name, expected in EXPECTED.items():
            fixture = ROOT / (name + ".json")
            if not fixture.exists():
                failures.append(name + ": fixture missing")
                continue
            payload = json.loads(fixture.read_text())
            # Fixtures reuse one poster URL; give each test card its own asset URL
            # to avoid shared image-loader/cache ambiguity in the renderer.
            for page_index, page_data in enumerate(payload.get("pages", [])):
                for item_index, item in enumerate(page_data.get("items", [])):
                    if str(item.get("image", "")).startswith("https://example.invalid/"):
                        item["image"] += f"?visual={page_index}-{item_index}"
            for width, height in ((1280, 720), (1920, 1080)):
                label = f"{name}-{width}x{height}"
                context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
                page = context.new_page()
                loaded = []
                qr_loaded = []
                def json_route(route):
                    loaded.append(True)
                    route.fulfill(status=200, content_type="application/json", body=json.dumps(payload), headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "no-store"})
                def art_route(route):
                    if "/activation/qr/" in route.request.url:
                        qr_loaded.append(True)
                        route.fulfill(status=404, body="")
                        return
                    if route.request.url.endswith("/msx/cinema-bg.png"):
                        source = pathlib.Path("server.py").read_text()
                        match = re.search(r"base64\.b64decode\('([A-Za-z0-9+/=]+)'\),'image/png'", source)
                        if not match:
                            raise AssertionError("Actual cinema background not found")
                        route.fulfill(status=200, content_type="image/png", body=base64.b64decode(match.group(1)), headers={"Access-Control-Allow-Origin": "*"})
                        return
                    route.fulfill(status=200, content_type="image/svg+xml", body=BACKDROP if "backdrop" in route.request.url else ART, headers={"Access-Control-Allow-Origin": "*"})
                page.route("**/__wv_visual_fixture__*", json_route)
                page.route("https://example.invalid/**", art_route)
                try:
                    url = "https://msx.benzac.de/?" + urlencode({"start": "content:https://msx.benzac.de/__wv_visual_fixture__.json"})
                    page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_function("(needle) => document.body && document.body.innerText.toLowerCase().includes(needle.toLowerCase())", arg=expected, timeout=20000)
                    if not loaded:
                        raise AssertionError("Official renderer did not request fixture JSON")
                    page.wait_for_timeout(1800)
                    data = page.evaluate("""() => {
                      const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                      const result = [];
                      let n;
                      while ((n = walk.nextNode())) {
                        const text = n.textContent.trim();
                        if (!text) continue;
                        const range = document.createRange(); range.selectNodeContents(n);
                        const box = range.getBoundingClientRect();
                        if (box.width > 0 && box.height > 0 && box.right > 0 && box.bottom > 0 && box.left < innerWidth && box.top < innerHeight)
                          result.push({text: text.slice(0,180), x: Math.round(box.x), y: Math.round(box.y), w: Math.round(box.width), h: Math.round(box.height), color: getComputedStyle(n.parentElement).color, fontSize: getComputedStyle(n.parentElement).fontSize});
                      }
                      return result;
                    }""")
                    if name in ("cinema-entry-pending", "cinema-entry-mac", "cinema-entry-consent", "cinema-entry-exit") or name.startswith("cinema-entry-no-qr-"):
                        required = {
                            "cinema-entry-pending": ["Bem-vindo ao WhoVision", "Informe o MAC", "Endereço MAC", "02:00:00:00:00:01", "Abrir login e ativação", "Ativar por MAC"],
                            "cinema-entry-mac": ["Endereço MAC", "02:00:00:00:00:01", "Código de vínculo", "123456", "Verificar ativação", "Voltar"],
                            "cinema-entry-consent": ["Entre direto no WhoVision", "Desativa a confirmação de links externos em todo o MSX.", "Links incompatíveis podem travar o MSX.", "Reative a validação nas configurações do MSX.", "Ativar abertura direta", "Entrar mantendo validação", "Fechar Media Station X"],
                            "cinema-entry-exit": ["O Media Station X retornou", "Não, continuar", "Sim, sair"],
                            "cinema-entry-no-qr-pending": ["Bem-vindo ao WhoVision", "Informe o MAC", "Endereço MAC", "02:00:00:00:00:01", "Abrir login e ativação", "Ativar por MAC"],
                            "cinema-entry-no-qr-waiting": ["Licença ativa", "Cadastre a lista no painel", "Abrir login e ativação", "Verificar novamente", "Fechar Media Station X"],
                            "cinema-entry-no-qr-renewal": ["Licença vencida", "Informe o MAC", "02:00:00:00:00:01", "Verificar renovação", "Fechar MSX"],
                        }[name]
                        bounds = []
                        for needle in required:
                            found = [r for r in data if needle.casefold() in r["text"].casefold()]
                            assert found, f"Missing visible activation text: {needle}"
                            r = max(found, key=lambda x: x["w"] * x["h"])
                            assert r["x"] >= 0 and r["y"] >= 0 and r["x"] + r["w"] <= width + 1 and r["y"] + r["h"] <= height + 1, f"Clipped activation text: {needle}"
                            if needle.startswith(('Informe o MAC', 'Cadastre a lista no painel', 'Desativa a confirmação', 'Links incompatíveis', 'Reative a validação', 'O Media Station X retornou')):
                                rgb = [float(x) for x in re.findall(r'[0-9.]+', r['color'])[:3]]
                                assert len(rgb) == 3 and min(rgb) >= 200, f'Low contrast activation instruction: {needle} / {r["color"]}'
                            bounds.append((needle, r))
                        for index, (a, r) in enumerate(bounds):
                            for b, q in bounds[index+1:]:
                                overlap_x = min(r["x"]+r["w"], q["x"]+q["w"]) - max(r["x"], q["x"])
                                overlap_y = min(r["y"]+r["h"], q["y"]+q["h"]) - max(r["y"], q["y"])
                                assert overlap_x <= 0 or overlap_y <= 0, f"Overlapping activation texts: {a} / {b}"
                        print("WV_MSX_ACTIVATION_GEOMETRY PASS", label, flush=True)
                        print("WV_MSX_ACTIVATION_LEGIBILITY PASS", label, flush=True)
                    if name.startswith("cinema-entry-"):
                        assert not qr_loaded, "MSX must not request an activation QR"
                        assert not any("Escaneie" in r["text"] for r in data), "Stale QR instruction in MSX"
                        assert not page.evaluate("""() => Array.from(document.querySelectorAll('*')).some(e=>
                            ((e.currentSrc||e.src||'')+' '+getComputedStyle(e).backgroundImage).includes('/activation/qr/')
                        )"""), "Activation QR leaked into renderer"
                        print("WV_MSX_NATIVE_QR_FREE PASS",label,flush=True)
                    screenshot = page.screenshot(path=str(OUT / (label + ".png")), animations="disabled")
                    report.append({"screen": label, "rendered": True, "visibleTextBounds": data})
                    print("WV_RENDERED", label, flush=True)
                    # Small JPEG previews of real screenshots allow review from CI logs.
                    if width == 1280:
                        image = Image.open(io.BytesIO(screenshot)).convert("RGB")
                        image.thumbnail((640, 360))
                        thumb = io.BytesIO()
                        image.save(thumb, format="JPEG", quality=55)
                        print("WV_VISUAL_JPEG " + label + " " + base64.b64encode(thumb.getvalue()).decode(), flush=True)
                except Exception as e:
                    failures.append(label + ": " + str(e).splitlines()[0])
                    page.screenshot(path=str(OUT / (label + "-failed.png")))
                    print("WV_RENDER_FAILED", label, str(e).splitlines()[0], flush=True)
                finally:
                    context.close()
        browser.close()
    (OUT / "report.json").write_text(json.dumps({"rendered": report, "failures": failures}, ensure_ascii=False, indent=2))
    print(f"MSX renderer: {len(report)}/{len(EXPECTED)*2} screens captured; {len(failures)} failures")
    if failures:
        sys.exit(1)

if __name__ == "__main__":
    run()
