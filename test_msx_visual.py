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
import qrcode
from qrcode.image.svg import SvgPathImage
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
    "cinema-entry-qr-pending": "Abrir login e ativação",
    "cinema-entry-qr-waiting": "Licença ativa",
    "cinema-entry-qr-renewal": "Licença vencida",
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
                        # Real QR encoding for a synthetic device, not generic poster art.
                        code = re.search(r"/activation/qr/([0-9A-F]{10})\.svg", route.request.url)
                        assert code and code.group(1) == "A1B2C3D4E5"
                        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=4)
                        qr.add_data("https://example.invalid/admin#activate=" + code.group(1))
                        out = io.BytesIO()
                        qr.make_image(image_factory=SvgPathImage).save(out)
                        qr_loaded.append(True)
                        route.fulfill(status=200, content_type="image/svg+xml", body=out.getvalue(), headers={"Access-Control-Allow-Origin": "*"})
                        return
                    if route.request.url.endswith("/msx/cinema-bg.png"):
                        import re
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
                    if name in ("cinema-entry-pending", "cinema-entry-mac", "cinema-entry-consent", "cinema-entry-exit"):
                        required = {
                            "cinema-entry-pending": ["Bem-vindo ao WhoVision", "Informe o MAC", "Endereço MAC", "02:00:00:00:00:01", "Abrir login e ativação", "Ativar por MAC"],
                            "cinema-entry-mac": ["Endereço MAC", "02:00:00:00:00:01", "Código de vínculo", "123456", "Verificar ativação", "Voltar"],
                            "cinema-entry-consent": ["Entre direto no WhoVision", "Desativa a confirmação de links externos em todo o MSX.", "Links incompatíveis podem travar o MSX.", "Reative a validação nas configurações do MSX.", "Ativar abertura direta", "Entrar mantendo validação", "Fechar Media Station X"],
                            "cinema-entry-exit": ["O Media Station X retornou", "Não, continuar", "Sim, sair"],
                        }[name]
                        bounds = []
                        for needle in required:
                            found = [r for r in data if needle.casefold() in r["text"].casefold()]
                            assert found, f"Missing visible activation text: {needle}"
                            r = max(found, key=lambda x: x["w"] * x["h"])
                            assert r["x"] >= 0 and r["y"] >= 0 and r["x"] + r["w"] <= width + 1 and r["y"] + r["h"] <= height + 1, f"Clipped activation text: {needle}"
                            if needle.startswith(('Informe o MAC', 'Desativa a confirmação', 'Links incompatíveis', 'Reative a validação', 'O Media Station X retornou')):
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
                    qr_bounds = None
                    if name.startswith("cinema-entry-qr-"):
                        page.wait_for_function("""() => Array.from(document.querySelectorAll('*')).some(e=>{
                            const s=getComputedStyle(e),r=e.getBoundingClientRect();
                            return ((e.currentSrc||e.src||'')+' '+s.backgroundImage).includes('/activation/qr/') && r.width>0 && r.height>0 && s.visibility!=='hidden' && s.display!=='none';
                        })""", timeout=15000)
                        assert qr_loaded, "Native renderer did not load the real QR SVG"
                        qr_bounds = page.evaluate("""() => Array.from(document.querySelectorAll('*')).map(e=>{
                            const s=getComputedStyle(e),r=e.getBoundingClientRect();
                            return {match:((e.currentSrc||e.src||'')+' '+s.backgroundImage).includes('/activation/qr/'),x:r.x,y:r.y,w:r.width,h:r.height,visible:s.visibility!=='hidden'&&s.display!=='none'};
                        }).filter(r=>r.match&&r.visible&&r.w>0&&r.h>0).sort((a,b)=>b.w*b.h-a.w*a.h)[0]""")
                        assert qr_bounds and min(qr_bounds["w"],qr_bounds["h"]) >= 90, f"Native QR too small: {qr_bounds}"
                        assert qr_bounds["x"]>=-1 and qr_bounds["y"]>=-1 and qr_bounds["x"]+qr_bounds["w"]<=width+1 and qr_bounds["y"]+qr_bounds["h"]<=height+1, f"Native QR clipped: {qr_bounds}"
                        for r in data:
                            ox=min(r["x"]+r["w"],qr_bounds["x"]+qr_bounds["w"])-max(r["x"],qr_bounds["x"])
                            oy=min(r["y"]+r["h"],qr_bounds["y"]+qr_bounds["h"])-max(r["y"],qr_bounds["y"])
                            assert ox<=1 or oy<=1, f"Native QR overlaps text: {r['text']}"
                    screenshot = page.screenshot(path=str(OUT / (label + ".png")), animations="disabled")
                    if qr_bounds:
                        q=qr_bounds
                        crop=Image.open(io.BytesIO(screenshot)).convert("L").crop((max(0,int(q["x"])),max(0,int(q["y"])),min(width,int(q["x"]+q["w"])),min(height,int(q["y"]+q["h"]))))
                        hist=crop.histogram()
                        pixels=sum(hist)
                        assert pixels and sum(hist[:45])>pixels*.05 and sum(hist[210:])>pixels*.10, "QR not visibly rendered in screenshot"
                        print("WV_MSX_NATIVE_QR_RENDERED PASS",label,flush=True)
                    report.append({"screen": label, "rendered": True, "visibleTextBounds": data, "qrBounds":qr_bounds})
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
