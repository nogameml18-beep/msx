"""Abertura imersiva renderizada pelo app: sem vídeo, retrato e paisagem."""
import http.client
import os
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import brand_assets
import host_routing
import opening_animation
import server


class AberturaImersiva(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.http.server_port
        cls.addClassCleanup(cls.http.server_close)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.http.shutdown)

    def get(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", path, headers={"Host": host_routing.APP_HOST})
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def test_sem_video_nem_poster_nos_shells(self):
        self.assertEqual(opening_animation.ASSET_PATHS, frozenset())
        for name in ("msx-tv.html", "msx-cinema.html", "msx-classic.html"):
            html = server.ASSETS[name]
            self.assertIn('id="wvOpeningAnimation"', html, name)
            self.assertIn("wvOpeningCanvas", html, name)
            self.assertIn("wvOpeningCard", html, name)
            self.assertIn("wvOpeningMark", html, name)
            self.assertIn("Who<b>Vision</b>", html, name)
            self.assertIn("prefers-reduced-motion", html, name)
            self.assertIn("pageshow", html, name)
            self.assertNotIn("abertura-whovision", html, name)
            self.assertNotIn(".mp4", html.split("wvOpeningAnimation")[1]
                             .split("</script>")[0], name)
            self.assertNotIn("sessionStorage", html.split(
                "wv-opening-animation")[1].split("entryBrand")[0], name)
        legacy = server.ASSETS["tv-layout-legacy.html"]
        self.assertNotIn("wvOpeningAnimation", legacy)
        for path in ("/", "/ativar", "/termos"):
            status, body = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertNotIn(b"wvOpeningAnimation", body, path)
        # Rota antiga do vídeo não serve mais abertura.
        status, _ = self.get("/tv/abertura-whovision-20261224.mp4")
        self.assertIn(status, (404, 405))

    def test_navegador_cold_start_sem_requisicao_de_video(self):
        from playwright.sync_api import sync_playwright

        shots = Path("/tmp/wv-abertura-imersiva")
        shots.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)

            def make_page(viewport, reduced_motion=None, has_touch=False):
                requests = []

                def serve(route):
                    path = urlsplit(route.request.url).path
                    requests.append(path)
                    if path == "/tv":
                        route.fulfill(status=200, content_type="text/html",
                                      body=server.ASSETS["msx-tv.html"])
                    elif path in brand_assets.ASSET_PATHS:
                        data, kind = brand_assets.asset(path)
                        route.fulfill(status=200, content_type=kind, body=data)
                    elif path.startswith("/api/"):
                        route.fulfill(status=200,
                                      content_type="application/json",
                                      body="{}")
                    else:
                        route.fulfill(status=404, body="")

                context = browser.new_context(
                    viewport=viewport, reduced_motion=reduced_motion,
                    has_touch=has_touch)
                page = context.new_page()
                page.route("**/*", serve)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                return context, page, requests, errors

            try:
                for name, viewport, touch in (
                        ("retrato", {"width": 390, "height": 844}, True),
                        ("paisagem", {"width": 844, "height": 390}, True),
                        ("tv", {"width": 1280, "height": 720}, False)):
                    context, page, requests, errors = make_page(
                        viewport, has_touch=touch)
                    page.goto("http://whovision.test/tv",
                              wait_until="domcontentloaded")
                    overlay = page.locator("#wvOpeningAnimation")
                    overlay.wait_for(state="visible", timeout=5000)
                    for delay, tag in ((350, "inicio"), (900, "meio"),
                                       (1100, "fim")):
                        page.wait_for_timeout(delay)
                        if overlay.count():
                            page.screenshot(
                                path=str(shots / f"{name}-{tag}.png"))
                    self.assertFalse(
                        [r for r in requests if r.endswith((".mp4", ".webm"))],
                        (name, requests))
                    self.assertEqual(
                        page.locator("#wvOpeningAnimation video").count(), 0)
                    overlay.wait_for(state="detached", timeout=5000)
                    # Cold start de novo mostra; pulo por toque/tecla encerra.
                    page.reload(wait_until="domcontentloaded")
                    overlay = page.locator("#wvOpeningAnimation")
                    overlay.wait_for(state="visible", timeout=5000)
                    if touch:
                        page.touchscreen.tap(viewport["width"] // 2,
                                             viewport["height"] // 2)
                    else:
                        page.keyboard.press("Enter")
                    overlay.wait_for(state="detached", timeout=3000)
                    self.assertFalse(errors, (name, errors))
                    context.close()

                # Reduced motion: curta, sem prender a tela.
                context, page, requests, errors = make_page(
                    {"width": 390, "height": 844}, reduced_motion="reduce",
                    has_touch=True)
                page.goto("http://whovision.test/tv",
                          wait_until="domcontentloaded")
                page.locator("#wvOpeningAnimation").wait_for(
                    state="detached", timeout=3000)
                self.assertFalse(errors, errors)
                context.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()


class VerificacaoLoginRetry(unittest.TestCase):
    def test_timeout_retry_automatico_mensagem_unica(self):
        html = server.ASSETS["msx-tv.html"]
        self.assertNotIn("Reconecte ou tente novamente", html)
        self.assertIn("Tentando novamente automaticamente", html)
        self.assertIn("wvStatusRetrySchedule", html)
        self.assertIn("Math.max(0,18000-", html)
        self.assertIn("Tentar novamente", html)
