"""Render actual native interaction fixture JSON with the official MSX web app.
No production endpoint or customer data is accessed. Fixture images are
generated solely for visual QA; MSX itself performs all layout rendering.
"""
import base64
import io
import json
import pathlib
import os
import re
import sys
from urllib.parse import urlencode
from PIL import Image
from tv_browser_test_setup import select_startup_profile

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path("msx-visual-json")
OUT = pathlib.Path("msx-visual-evidence")
OUT.mkdir(exist_ok=True)
EXPECTED = {
    "native-entry-pending": "Já ativei / Verificar agora",
    "native-entry-waiting": "Licença ativa",
    "native-entry-blocked": "Acesso bloqueado",
    "native-entry-renewal": "Licença vencida",
    "native-entry-home": "TV ao vivo",
    "native-player-live": "Assistir",
    "native-player-movie": "Assistir",
    "native-player-series": "Assistir",
}
ART = """<svg xmlns="http://www.w3.org/2000/svg" width="600" height="900"><defs><linearGradient id="g" x2="1" y2="1"><stop stop-color="#433b80"/><stop offset="1" stop-color="#112335"/></linearGradient></defs><rect width="600" height="900" fill="url(#g)"/><circle cx="300" cy="350" r="130" fill="#7c65a5"/><path d="M0 750L300 430 600 750V900H0Z" fill="#141b29"/></svg>"""
BACKDROP = """<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080"><defs><linearGradient id="g"><stop stop-color="#101019"/><stop offset="1" stop-color="#283b65"/></linearGradient></defs><rect width="1920" height="1080" fill="url(#g)"/><circle cx="1420" cy="470" r="280" fill="#645386"/><path d="M0 1080L1100 540 1920 900V1080Z" fill="#182037"/></svg>"""

def structural():
    """Validate native visual data without claiming a host renderer screenshot."""
    source = pathlib.Path("server.py").read_text()
    match = re.search(r"base64\.b64decode\('([A-Za-z0-9+/=]+)'\),'image/png'", source)
    assert match, "Missing MSX background"
    background = Image.open(io.BytesIO(base64.b64decode(match.group(1)))).convert("RGB")
    assert background.getcolors() == [(background.width * background.height, (9, 8, 14))]
    for name, expected in EXPECTED.items():
        payload = json.loads((ROOT / (name + ".json")).read_text())
        assert payload["background"].endswith("/msx/cinema-bg.png")
        assert payload["type"] == "pages" and payload["compress"] is True
        assert not payload.get("action")
        raw = json.dumps(payload, ensure_ascii=False)
        assert expected in raw and "link:" not in raw and "/activation/qr/" not in raw
        pages = payload.get("pages") or [payload]
        for page in pages:
            items = page["items"]
            assert items
            occupied = set()
            for item in items:
                if item.get("layout"):
                    x, y, w, h = map(int, item["layout"].split(","))
                    assert min(x, y) >= 0 and min(w, h) > 0 and x+w <= 16 and y+h <= 8
                    for cell in ((a,b) for a in range(x,x+w) for b in range(y,y+h)):
                        assert cell not in occupied, f"{name}: overlapping grid cell {cell}"
                        occupied.add(cell)
                if item.get("type") != "space":
                    assert item["color"] in ("#20172a", "#7424dc")
                    assert item["selection"]["color"] == "#7424dc"
                    assert item["selection"]["colorFocused"] == "#b879ff"
                if item.get("action"):
                    assert item["action"].startswith(("content:request:interaction:", "video:http", "exit"))
        if name.startswith("native-entry-"):
            assert sum(i.get("focus") is True for i in pages[0]["items"]) == 1
        if name.startswith("native-player-"):
            assert any(i.get("action", "").startswith("video:https:") for i in pages[0]["items"])
        print("WV_NATIVE_VISUAL_STRUCTURE PASS", name, flush=True)
    print(f"Native JSON visual structure: {len(EXPECTED)}/{len(EXPECTED)}; renderer not exercised")


def run():
    failures = []
    report = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=os.environ.get("WV_CHROMIUM_PATH") or None)
        for name, expected in EXPECTED.items():
            fixture = ROOT / (name + ".json")
            if not fixture.exists():
                failures.append(name + ": fixture missing")
                continue
            payload = json.loads(fixture.read_text())
            # Fixtures reuse one poster URL; give each test card its own asset URL
            # to avoid shared image-loader/cache ambiguity in the renderer.
            for page_index, page_data in enumerate(payload.get("pages") or [payload]):
                for item_index, item in enumerate(page_data.get("items", [])):
                    # Static visual fixtures do not load an interaction bridge;
                    # its focus-update actions are tested by test_msx_plugin.cjs.
                    if isinstance(item.get("selection"),dict):
                        item["selection"].pop("action",None)
                    if str(item.get("image", "")).startswith("https://example.invalid/"):
                        item["image"] += f"?visual={page_index}-{item_index}"
            for width, height in ((1280, 720), (1920, 1080)):
                label = f"{name}-{width}x{height}"
                context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
                page = context.new_page()
                select_startup_profile(page)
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
                    if name.startswith("native-entry-") and name != "native-entry-home":
                        required = {
                            "native-entry-pending": ["Aguardando ativação", "Endereço MAC", "02:00:00:00:00:01", "Código de vínculo", "12345678", "Informe o MAC", "Já ativei / Verificar agora", "Fechar MSX"],
                            "native-entry-waiting": ["Licença ativa", "Endereço MAC", "02:00:00:00:00:01", "Cadastre a lista no painel", "Verificar catálogo", "Fechar MSX"],
                            "native-entry-blocked": ["Acesso bloqueado", "Endereço MAC", "02:00:00:00:00:01", "Verificar ativação", "Fechar MSX"],
                            "native-entry-renewal": ["Licença vencida", "Endereço MAC", "02:00:00:00:00:01", "Informe o MAC", "Verificar renovação", "Fechar MSX"],
                        }[name]
                        bounds = []
                        if name == "native-entry-waiting":
                            required.append("Configurações")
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
                    if name.startswith("native-entry-"):
                        assert not qr_loaded, "MSX must not request an activation QR"
                        assert not any("Escaneie" in r["text"] for r in data), "Stale QR instruction in MSX"
                        assert not page.evaluate("""() => Array.from(document.querySelectorAll('*')).some(e=>
                            ((e.currentSrc||e.src||'')+' '+getComputedStyle(e).backgroundImage).includes('/activation/qr/')
                        )"""), "Activation QR leaked into renderer"
                        print("WV_MSX_NATIVE_QR_FREE PASS",label,flush=True)
                    screenshot = page.screenshot(path=str(OUT / (label + ".png")), animations="disabled")
                    if name in ("native-entry-pending","native-entry-home"):
                        # The focused card must actually be visibly purple in the
                        # official renderer, not only contain undocumented fields.
                        rendered = Image.open(io.BytesIO(screenshot)).convert("RGB")
                        vivid = sum(1 for r,g,b in rendered.getdata() if r >= 65 and b >= 120 and b > r*1.2 and g < r*0.8)
                        assert vivid >= width*height*0.001, "No visible purple focused card"
                        print("WV_MSX_PURPLE_FOCUS_RENDERED PASS",label,flush=True)
                    report.append({"screen": label, "rendered": True, "visibleTextBounds": data})
                    print("WV_RENDERED", label, flush=True)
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
    structural()
    if "--structural-only" not in sys.argv:
        run()
