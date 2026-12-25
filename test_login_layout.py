"""Login em dois cards com Aguardando ativação funcional."""
import os
import unittest
from pathlib import Path
from urllib.parse import urlsplit

import brand_assets
import login_layout
import server


class LoginLayoutTests(unittest.TestCase):
    def test_shells_recebem_layout_sem_legado(self):
        for name in ("msx-tv.html", "msx-cinema.html", "msx-classic.html"):
            html = server.ASSETS[name]
            self.assertIn(login_layout.MARKER, html, name)
            self.assertIn("Aguardando ativação", html, name)
            self.assertIn("wvActivationDot", html, name)
            self.assertIn("#wvCinemaMacHelp{display:none!important}", html, name)
            self.assertIn("*::-webkit-scrollbar{display:none!important;", html, name)
            self.assertIn("scrollbar-width:none", html, name)
            self.assertIn("viewport-fit=cover", html, name)
            self.assertIn("-webkit-tap-highlight-color:transparent", html, name)
            # Centralizado sem arrasto lateral: margens de irmão da
            # entrada horizontal antiga zeradas e largura travada.
            self.assertIn("#activation.entry>*{", html, name)
            self.assertIn("#activation .entryGrid>*{", html, name)
            self.assertIn("margin-left:0!important", html, name)
            self.assertIn("overflow-x:clip", html, name)
            self.assertIn("touch-action:pan-y", html, name)
            self.assertIn("overscroll-behavior-x:none", html, name)
            self.assertIn("prefers-reduced-motion", html, name)
            self.assertNotIn("teste grátis por 7 dias", html.lower(), name)
        self.assertNotIn(login_layout.MARKER,
                         server.ASSETS["tv-layout-legacy.html"])
        self.assertEqual(login_layout.apply(server.ASSETS["msx-tv.html"]),
                         server.ASSETS["msx-tv.html"])

    def test_navegador_retrato_paisagem_tv_e_botao(self):
        from playwright.sync_api import expect, sync_playwright

        status_calls = []

        def serve(route):
            path = urlsplit(route.request.url).path
            if path == "/tv":
                route.fulfill(status=200, content_type="text/html",
                              body=server.ASSETS["msx-tv.html"])
            elif path in brand_assets.ASSET_PATHS:
                data, kind = brand_assets.asset(path)
                route.fulfill(status=200, content_type=kind, body=data)
            elif path == "/api/device/register":
                route.fulfill(json={"token": "t" * 40, "code": "ABCDEF1234",
                                    "mac": "02:11:22:33:44:55"})
            elif path.startswith("/api/device/status"):
                status_calls.append(path)
                route.fulfill(json={
                    "status": "pending", "provider_login": True,
                    "mac": "02:11:22:33:44:55", "code": "ABCDEF1234",
                    "pairing_pin": "12345678", "pairing_state": "pending",
                    "catalog_v3": False, "playlist_detached": False,
                })
            elif path.startswith("/api/"):
                route.fulfill(json={})
            else:
                route.fulfill(status=404, body="")

        shots = Path("/tmp/wv-opening")
        shots.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            try:
                for name, viewport, ua in (
                        ("retrato320", {"width": 320, "height": 700}, None),
                        ("retrato", {"width": 390, "height": 844}, None),
                        ("retrato430", {"width": 430, "height": 932}, None),
                        ("paisagem", {"width": 844, "height": 390}, None),
                        ("tv", {"width": 1280, "height": 720},
                         "Mozilla/5.0 (SMART-TV; Linux; Tizen 6.0) Chrome/87.0")):
                    context = browser.new_context(
                        viewport=viewport, user_agent=ua,
                        has_touch=name != "tv")
                    page = context.new_page()
                    page.route("**/*", serve)
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.goto("http://whovision.test/tv",
                              wait_until="domcontentloaded")
                    page.keyboard.press("Escape")
                    page.locator("#wvOpeningAnimation").wait_for(
                        state="detached", timeout=3000)
                    expect(page.get_by_role("heading", name="Entrar")).to_be_visible()
                    expect(page.get_by_text(
                        "Use os dados que o seu revendedor enviou.")).to_be_visible()
                    expect(page.locator("#connect-provider")).to_have_attribute(
                        "placeholder", "Código ou nome do provedor")
                    expect(page.locator("#connect-username")).to_have_attribute(
                        "placeholder", "Seu usuário")
                    expect(page.locator("#connect-password")).to_have_attribute(
                        "placeholder", "Sua senha")
                    expect(page.locator(".wvLoginDivider")).to_have_text("ou")
                    expect(page.get_by_role(
                        "heading", name="Ativar este aparelho")).to_be_visible()
                    expect(page.locator("#code")).to_have_text("02:11:22:33:44:55")
                    expect(page.locator("#pairing")).to_have_text("12345678")
                    check = page.locator("#check")
                    expect(check).to_contain_text("Aguardando ativação")
                    expect(check).to_have_attribute("data-state", "waiting")
                    # Status pequeno piscando, sem cara de botão.
                    self.assertEqual(
                        check.evaluate("e=>getComputedStyle(e).animationName"),
                        "none")
                    self.assertEqual(check.evaluate(
                        "e=>getComputedStyle(e.querySelector("
                        "'.wvActivationDot')).animationName"),
                        "wvActivationDot")
                    self.assertEqual(check.evaluate(
                        "e=>getComputedStyle(e).backgroundColor"),
                        "rgba(0, 0, 0, 0)")
                    self.assertLess(check.bounding_box()["height"], 40)
                    expect(page.get_by_role(
                        "button", name="Senha do MAC")).to_have_count(0)
                    for selector in ("#code", "#pairing"):
                        node = page.locator(selector)
                        self.assertLess(node.bounding_box()["height"], 30,
                                        selector)
                        self.assertTrue(node.evaluate(
                            "e=>e.scrollWidth<=e.clientWidth+1"), selector)
                    self.assertTrue(page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth + 1"))
                    self.assertTrue(page.evaluate(
                        "document.body.scrollWidth <= innerWidth + 1"))
                    # Sem pan lateral: tentar rolar para o lado não desloca.
                    self.assertEqual(page.evaluate(
                        "() => {window.scrollTo(200, 0); return window.scrollX}"),
                        0)
                    # Cards centralizados: margens esquerda/direita iguais.
                    geo = page.evaluate("""() => {
                      const r = s => document.querySelector(s)
                        .getBoundingClientRect();
                      const grid = r('.entryGrid'), left = r('.entryLogin'),
                            right = r('.entryRight');
                      return {inner: innerWidth, gridX: grid.x,
                              gridRight: innerWidth - grid.right,
                              leftX: left.x, rightRight: innerWidth - right.right,
                              centerOff: Math.abs((grid.x + grid.right) / 2
                                                  - innerWidth / 2)};
                    }""")
                    self.assertLessEqual(
                        abs(geo["gridX"] - geo["gridRight"]), 1, geo)
                    self.assertLessEqual(geo["centerOff"], 1, geo)
                    if name.startswith("retrato"):
                        self.assertLessEqual(
                            abs(geo["leftX"] - geo["rightRight"]), 1, geo)
                        self.assertEqual(page.evaluate(
                            "getComputedStyle(document.body).touchAction"),
                            "pan-y")
                    boxes = page.evaluate("""() => {
                      const box = s => {const r=document.querySelector(s)
                        .getBoundingClientRect(); return [r.x,r.y,r.width,r.height]};
                      return {left:box('.entryLogin'),right:box('.entryRight')};
                    }""")
                    if name.startswith("retrato"):
                        self.assertLess(boxes["left"][1], boxes["right"][1])
                    else:
                        self.assertLess(boxes["left"][0], boxes["right"][0])
                    page.screenshot(path=str(shots / f"login-{name}.png"),
                                    full_page=True)
                    before = len(status_calls)
                    check.click()
                    expect(check).to_contain_text("Verificando ativação")
                    page.wait_for_function(
                        f"window.__statusCalls === undefined || true")
                    page.wait_for_timeout(700)
                    self.assertGreater(len(status_calls), before)
                    self.assertFalse(errors, errors)
                    context.close()

                context = browser.new_context(
                    viewport={"width": 390, "height": 844},
                    reduced_motion="reduce")
                page = context.new_page()
                page.route("**/*", serve)
                page.goto("http://whovision.test/tv",
                          wait_until="domcontentloaded")
                page.locator("#wvOpeningAnimation").wait_for(
                    state="detached", timeout=3000)
                expect(page.locator("#check")).to_contain_text(
                    "Aguardando ativação")
                self.assertEqual(page.locator("#check").evaluate(
                    "e=>getComputedStyle(e.querySelector("
                    "'.wvActivationDot')).animationName"), "none")
                context.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
