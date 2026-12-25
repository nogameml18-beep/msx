"""Abertura vertical 9:16 em retrato; horizontal em paisagem/TV/MSX."""
import http.client
import io
import os
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image

import brand_assets
import host_routing
import opening_animation
import server


class AberturaVertical(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.http.server_port
        cls.addClassCleanup(cls.http.server_close)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.http.shutdown)

    def get(self, path, method="GET", headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, headers={
                "Host": host_routing.APP_HOST, **(headers or {})})
            response = conn.getresponse()
            return response.status, response.headers, response.read()
        finally:
            conn.close()

    def test_video_vertical_otimizado_range_etag(self):
        status, data, kind, headers = opening_animation.asset(
            opening_animation.VIDEO_VERTICAL_PATH)
        self.assertEqual((status, kind), (200, "video/mp4"))
        self.assertLess(len(data), 1_250_000)
        self.assertLess(data.find(b"moov"), data.find(b"mdat"))  # faststart
        self.assertIn("immutable", headers["Cache-Control"])

        status, chunk, _, headers = opening_animation.asset(
            opening_animation.VIDEO_VERTICAL_PATH, "bytes=100-199")
        self.assertEqual(status, 206)
        self.assertEqual(chunk, data[100:200])
        self.assertEqual(headers["Content-Range"],
                         f"bytes 100-199/{len(data)}")
        self.assertEqual(opening_animation.asset(
            opening_animation.VIDEO_VERTICAL_PATH, "bytes=99999999-")[0], 416)
        self.assertEqual(opening_animation.asset(
            opening_animation.VIDEO_VERTICAL_PATH, None, headers["ETag"])[0],
            304)

        status, headers, body = self.get(
            opening_animation.VIDEO_VERTICAL_PATH,
            headers={"Range": "bytes=0-99"})
        self.assertEqual(status, 206)
        self.assertEqual(len(body), 100)
        status, headers, body = self.get(
            opening_animation.VIDEO_VERTICAL_PATH, method="HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertEqual(int(headers["Content-Length"]), len(data))

        status, poster, kind, _ = opening_animation.asset(
            opening_animation.POSTER_VERTICAL_PATH)
        self.assertEqual((status, kind), (200, "image/jpeg"))
        with Image.open(io.BytesIO(poster)) as image:
            self.assertEqual(image.size, (540, 960))

    def test_shells_com_duas_orientacoes_e_paginas_sem(self):
        for name in ("msx-tv.html", "msx-cinema.html", "msx-classic.html"):
            html = server.ASSETS[name]
            self.assertIn(opening_animation.VIDEO_PATH, html, name)
            self.assertIn(opening_animation.VIDEO_VERTICAL_PATH, html, name)
            self.assertIn(opening_animation.POSTER_VERTICAL_PATH, html, name)
            self.assertIn("wvOpeningPortrait", html, name)
            self.assertIn("max-width:56.25vh", html, name)
            self.assertIn("max-width:177.78vh", html, name)
            self.assertIn("object-fit:contain", html, name)
            self.assertIn("innerHeight", html, name)
            self.assertIn('preload="none"', html, name)
        legacy = server.ASSETS["tv-layout-legacy.html"]
        self.assertNotIn("wvOpeningAnimation", legacy)
        for path in ("/", "/ativar", "/termos"):
            status, _, body = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertNotIn(
                opening_animation.VIDEO_VERTICAL_PATH.encode(), body, path)

    def _browser_page(self, browser, viewport, fail_vertical=False,
                      reduced_motion=None):
        requests = []

        def serve(route):
            path = urlsplit(route.request.url).path
            requests.append(path)
            if path == "/tv":
                route.fulfill(status=200, content_type="text/html",
                              body=server.ASSETS["msx-tv.html"])
            elif fail_vertical and path in (
                    opening_animation.VIDEO_VERTICAL_PATH,
                    opening_animation.POSTER_VERTICAL_PATH):
                route.fulfill(status=404, body="")
            elif path in opening_animation.ASSET_PATHS:
                status, data, kind, _ = opening_animation.asset(path)
                route.fulfill(status=status, content_type=kind, body=data)
            elif path in brand_assets.ASSET_PATHS:
                data, kind = brand_assets.asset(path)
                route.fulfill(status=200, content_type=kind, body=data)
            elif path == "/api/device/register":
                route.fulfill(json={"token": "t" * 40, "code": "ABCDEF1234",
                                    "mac": "02:11:22:33:44:55"})
            elif path.startswith("/api/device/status"):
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

        context = browser.new_context(
            viewport=viewport, reduced_motion=reduced_motion)
        page = context.new_page()
        page.route("**/*", serve)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("http://whovision.test/tv", wait_until="domcontentloaded")
        return context, page, requests, errors

    def test_navegador_selecao_geometria_rotacao_e_fallback(self):
        from playwright.sync_api import expect, sync_playwright

        shots = Path("/tmp/wv-abertura-vertical")
        shots.mkdir(parents=True, exist_ok=True)
        vertical = opening_animation.VIDEO_VERTICAL_PATH
        horizontal = opening_animation.VIDEO_PATH
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            try:
                # Retrato: só o vertical baixa, 9:16 contido sem overflow.
                for width, height in ((320, 568), (390, 844), (430, 932)):
                    context, page, requests, errors = self._browser_page(
                        browser, {"width": width, "height": height})
                    video = page.locator("#wvOpeningAnimation video")
                    expect(video).to_be_visible()
                    page.wait_for_function(
                        "document.querySelector('#wvOpeningAnimation video')"
                        ".currentTime > 0.2")
                    box = video.bounding_box()
                    self.assertLessEqual(box["x"], 1)
                    self.assertGreaterEqual(box["x"] + box["width"], width - 1)
                    self.assertAlmostEqual(
                        box["width"] / box["height"], 9 / 16, delta=0.02)
                    self.assertLessEqual(box["y"] + box["height"], height + 1)
                    overflow = page.evaluate(
                        "document.documentElement.scrollWidth - innerWidth")
                    self.assertLessEqual(overflow, 0)
                    self.assertIn(vertical, requests)
                    self.assertNotIn(horizontal, requests)
                    self.assertEqual(errors, [])
                    page.screenshot(
                        path=str(shots / f"retrato-{width}x{height}.png"))
                    context.close()

                # Paisagem e TV: só o horizontal baixa, 16:9 contido.
                for width, height in ((844, 390), (1280, 720)):
                    context, page, requests, errors = self._browser_page(
                        browser, {"width": width, "height": height})
                    video = page.locator("#wvOpeningAnimation video")
                    expect(video).to_be_visible()
                    page.wait_for_function(
                        "document.querySelector('#wvOpeningAnimation video')"
                        ".currentTime > 0.2")
                    box = video.bounding_box()
                    self.assertAlmostEqual(
                        box["width"] / box["height"], 16 / 9, delta=0.02)
                    self.assertLessEqual(box["x"] + box["width"], width + 1)
                    self.assertLessEqual(box["y"] + box["height"], height + 1)
                    self.assertIn(horizontal, requests)
                    self.assertNotIn(vertical, requests)
                    self.assertEqual(errors, [])
                    page.screenshot(
                        path=str(shots / f"paisagem-{width}x{height}.png"))
                    context.close()

                # Girar no meio não troca a fonte nem reinicia; toque pula.
                context, page, requests, errors = self._browser_page(
                    browser, {"width": 390, "height": 844})
                video = page.locator("#wvOpeningAnimation video")
                page.wait_for_function(
                    "document.querySelector('#wvOpeningAnimation video')"
                    ".currentTime > 0.5")
                before = page.evaluate(
                    "document.querySelector('#wvOpeningAnimation video')"
                    ".currentTime")
                page.set_viewport_size({"width": 844, "height": 390})
                page.wait_for_timeout(400)
                state = page.evaluate(
                    "() => { const v = document.querySelector("
                    "'#wvOpeningAnimation video');"
                    " return {src: v.getAttribute('src'), t: v.currentTime}; }")
                self.assertTrue(state["src"].endswith(vertical))
                self.assertGreaterEqual(state["t"], before)
                self.assertNotIn(horizontal, requests)
                page.mouse.click(200, 200)
                expect(page.get_by_role("heading", name="Entrar")).to_be_visible()
                expect(page.locator("#wvOpeningAnimation")).to_have_count(0)
                self.assertEqual(errors, [])
                context.close()

                # Vertical indisponível: cai para a horizontal, sem travar.
                context, page, requests, errors = self._browser_page(
                    browser, {"width": 390, "height": 844},
                    fail_vertical=True)
                page.wait_for_function(
                    "document.querySelector('#wvOpeningAnimation video')"
                    ".currentTime > 0.2", timeout=15000)
                self.assertIn(vertical, requests)
                self.assertIn(horizontal, requests)
                self.assertEqual(errors, [])
                context.close()

                # Reduced motion em retrato: poster vertical, sem vídeo.
                context, page, requests, errors = self._browser_page(
                    browser, {"width": 390, "height": 844},
                    reduced_motion="reduce")
                poster = page.locator("#wvOpeningAnimation img")
                expect(poster).to_be_visible()
                box = poster.bounding_box()
                self.assertAlmostEqual(
                    box["width"] / box["height"], 9 / 16, delta=0.02)
                self.assertNotIn(vertical, requests)
                self.assertNotIn(horizontal, requests)
                expect(page.get_by_role("heading", name="Entrar")).to_be_visible(
                    timeout=5000)
                self.assertEqual(errors, [])
                context.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
