"""Abertura em vídeo com som: orientação, autoplay, toque e fallback."""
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


class AberturaVideoComSom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.http.server_port
        cls.addClassCleanup(cls.http.server_close)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.http.shutdown)

    def get(self, path, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", path,
                         headers={"Host": host_routing.APP_HOST,
                                  **(headers or {})})
            response = conn.getresponse()
            return response.status, response.headers, response.read()
        finally:
            conn.close()

    def test_shells_com_video_som_e_toque_para_entrar(self):
        self.assertEqual(len(opening_animation.ASSET_PATHS), 4)
        for name in ("msx-tv.html", "msx-cinema.html", "msx-classic.html"):
            html = server.ASSETS[name]
            self.assertIn('id="wvOpeningAnimation"', html, name)
            self.assertIn("wvOpeningVideo", html, name)
            self.assertIn(opening_animation.VIDEO_PATH, html, name)
            self.assertIn(opening_animation.VIDEO_VERTICAL_PATH, html, name)
            self.assertIn("Toque para entrar", html, name)
            self.assertIn("NotAllowedError", html, name)
            self.assertIn("video.muted=false", html, name)
            self.assertIn("prefers-reduced-motion", html, name)
            self.assertIn("pageshow", html, name)
            opening = html.split("wv-opening-animation")[1].split(
                "entryBrand")[0]
            self.assertNotIn("sessionStorage", opening, name)
            self.assertNotIn("muted playsinline", opening, name)
        legacy = server.ASSETS["tv-layout-legacy.html"]
        self.assertNotIn("wvOpeningAnimation", legacy)
        for path in ("/", "/ativar", "/termos"):
            status, _headers, body = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertNotIn(b"wvOpeningAnimation", body, path)

    def test_assets_video_com_audio_range_e_cache(self):
        for path in (opening_animation.VIDEO_PATH,
                     opening_animation.VIDEO_VERTICAL_PATH):
            status, headers, body = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers.get("Content-Type"), "video/mp4")
            self.assertIn("immutable", headers.get("Cache-Control", ""))
            self.assertEqual(headers.get("Accept-Ranges"), "bytes")
            self.assertIn(b"mp4a", body, path)
            self.assertLess(body.find(b"moov"), body.find(b"mdat"), path)
            status, headers, part = self.get(
                path, headers={"Range": "bytes=0-99"})
            self.assertEqual(status, 206, path)
            self.assertEqual(len(part), 100)
            self.assertTrue(
                headers.get("Content-Range", "").startswith("bytes 0-99/"))
        for path in (opening_animation.POSTER_PATH,
                     opening_animation.POSTER_VERTICAL_PATH):
            status, headers, _body = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers.get("Content-Type"), "image/jpeg")

    def test_navegador_orientacao_toque_para_entrar_e_pulo(self):
        from playwright.sync_api import sync_playwright

        shots = Path("/tmp/wv-abertura-video")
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
                    elif path in opening_animation.ASSET_PATHS:
                        status, data, kind, _h = opening_animation.asset(path)
                        route.fulfill(status=status, content_type=kind,
                                      body=data)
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
                for name, viewport, touch, expected in (
                        ("retrato", {"width": 390, "height": 844}, True,
                         opening_animation.VIDEO_VERTICAL_PATH),
                        ("paisagem", {"width": 844, "height": 390}, True,
                         opening_animation.VIDEO_PATH),
                        ("tv", {"width": 1280, "height": 720}, False,
                         opening_animation.VIDEO_PATH)):
                    context, page, requests, errors = make_page(
                        viewport, has_touch=touch)
                    page.goto("http://whovision.test/tv",
                              wait_until="domcontentloaded")
                    overlay = page.locator("#wvOpeningAnimation")
                    overlay.wait_for(state="visible", timeout=5000)
                    page.wait_for_timeout(900)
                    page.screenshot(path=str(shots / f"{name}.png"))
                    videos = [r for r in requests if r.endswith(".mp4")]
                    self.assertTrue(videos, (name, requests))
                    self.assertTrue(
                        all(v == expected for v in videos), (name, videos))
                    if touch:
                        page.touchscreen.tap(viewport["width"] // 2,
                                             viewport["height"] // 2)
                    else:
                        page.keyboard.press("Enter")
                    page.wait_for_function(
                        "() => { const v = document.querySelector("
                        "'#wvOpeningAnimation video');"
                        " return !v || (!v.paused && !v.muted"
                        " && v.currentTime > 0.2); }",
                        timeout=5000)
                    if overlay.count():
                        page.screenshot(
                            path=str(shots / f"{name}-tocando.png"))
                        if touch:
                            page.touchscreen.tap(viewport["width"] // 2,
                                                 viewport["height"] // 2)
                        else:
                            page.keyboard.press("Enter")
                        overlay.wait_for(state="detached", timeout=3000)
                    self.assertFalse(errors, (name, errors))
                    context.close()

                context, page, requests, errors = make_page(
                    {"width": 390, "height": 844}, reduced_motion="reduce",
                    has_touch=True)
                page.goto("http://whovision.test/tv",
                          wait_until="domcontentloaded")
                page.locator("#wvOpeningAnimation").wait_for(
                    state="detached", timeout=3000)
                self.assertFalse(
                    [r for r in requests if r.endswith(".mp4")], requests)
                self.assertFalse(errors, errors)
                context.close()
            finally:
                browser.close()


class AberturaSessaoAtivaEPrimeiroPaint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.http.server_port
        cls.addClassCleanup(cls.http.server_close)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.http.shutdown)

    def get(self, path, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", path,
                         headers={"Host": host_routing.APP_HOST,
                                  **(headers or {})})
            response = conn.getresponse()
            return response.status, response.headers, response.read()
        finally:
            conn.close()

    def test_abertura_independe_de_sessao_e_vem_antes_da_sincronizacao(self):
        # Overlay é o primeiro elemento do body, fora de qualquer gate de
        # login/sessão: logado ou não, toca antes de sincronizar/Home.
        for name in ("msx-tv.html", "msx-cinema.html", "msx-classic.html"):
            html = server.ASSETS[name]
            body = html.split("<body", 1)[1]
            self.assertLess(body.find('id="wvOpeningAnimation"'), 400, name)
            opening = html.split("wv-opening-animation")[1].split(
                "</script>", 2)[0]
            for gate in ("sessionStorage", "localStorage", "token",
                         "Sincronizando"):
                self.assertNotIn(gate, opening, (name, gate))
            self.assertIn("AbortError", html, name)
            self.assertIn("enterTapMode", html, name)

    def test_primeiro_paint_escuro_e_splash_ios(self):
        html = server.ASSETS["msx-tv.html"]
        # Paint escuro e abertura cedo no head, antes do CSS grande do shell.
        self.assertLess(html.find("wv-first-paint"), 6000)
        self.assertIn("html,body{background:#070412!important", html)
        self.assertIn('name="theme-color" content="#11091C"', html)
        self.assertIn("apple-touch-startup-image", html)
        for path in brand_assets.SPLASH_PATHS:
            self.assertIn(path, html)
            status, headers, body = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers.get("Content-Type"), "image/png")
            self.assertTrue(body.startswith(b"\x89PNG"), path)

    def test_shell_tv_revalida_sem_bundle_antigo(self):
        status, headers, body = self.get("/tv")
        self.assertEqual(status, 200)
        self.assertIn(b"wvOpeningAnimation", body)
        self.assertEqual(headers.get("Cache-Control"),
                         "no-cache, must-revalidate")
        etag = headers.get("ETag")
        self.assertTrue(etag)
        status, headers, _body = self.get(
            "/tv", headers={"If-None-Match": etag})
        self.assertEqual(status, 304)
        self.assertEqual(headers.get("Cache-Control"),
                         "no-cache, must-revalidate")


class VerificacaoLoginRetry(unittest.TestCase):
    def test_timeout_retry_automatico_mensagem_unica(self):
        html = server.ASSETS["msx-tv.html"]
        self.assertNotIn("Reconecte ou tente novamente", html)
        self.assertIn("Tentando novamente automaticamente", html)
        self.assertIn("wvStatusRetrySchedule", html)
        self.assertIn("Math.max(0,18000-", html)
        self.assertIn("Tentar novamente", html)


if __name__ == "__main__":
    unittest.main()
