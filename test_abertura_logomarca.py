"""Abertura animada e logomarca V+play no app, painel, site e capa."""
import http.client
import io
import json
import os
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from PIL import Image

import brand_assets
import host_routing
import opening_animation
import server


class AberturaLogomarca(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.http.server_port
        cls.addClassCleanup(cls.http.server_close)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.http.shutdown)

    def get(self, path, host=host_routing.APP_HOST, method="GET", headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, headers={"Host": host, **(headers or {})})
            response = conn.getresponse()
            return response.status, response.headers, response.read()
        finally:
            conn.close()

    def test_video_otimizado_range_etag_e_erro(self):
        status, data, kind, headers = opening_animation.asset(
            opening_animation.VIDEO_PATH)
        self.assertEqual((status, kind), (200, "video/mp4"))
        self.assertLess(len(data), 1_100_000)
        self.assertLess(data.find(b"moov"), data.find(b"mdat"))  # faststart
        self.assertIn("immutable", headers["Cache-Control"])

        status, chunk, _, headers = opening_animation.asset(
            opening_animation.VIDEO_PATH, "bytes=100-199")
        self.assertEqual(status, 206)
        self.assertEqual(chunk, data[100:200])
        self.assertEqual(headers["Content-Range"],
                         f"bytes 100-199/{len(data)}")
        self.assertEqual(opening_animation.asset(
            opening_animation.VIDEO_PATH, "bytes=99999999-")[0], 416)
        self.assertEqual(opening_animation.asset(
            opening_animation.VIDEO_PATH, None, headers["ETag"])[0], 304)

        status, headers, body = self.get(
            opening_animation.VIDEO_PATH, headers={"Range": "bytes=0-99"})
        self.assertEqual(status, 206)
        self.assertEqual(len(body), 100)
        self.assertEqual(headers["Accept-Ranges"], "bytes")
        status, headers, body = self.get(
            opening_animation.VIDEO_PATH, method="HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertEqual(int(headers["Content-Length"]), len(data))

    def test_shells_com_abertura_e_legado_sem(self):
        for name in ("msx-tv.html", "msx-cinema.html", "msx-classic.html"):
            html = server.ASSETS[name]
            self.assertIn('id="wvOpeningAnimation"', html, name)
            self.assertIn(opening_animation.VIDEO_PATH, html, name)
            self.assertIn("object-fit:contain", html, name)
            self.assertIn("max-width:177.78vh", html, name)
            self.assertIn("sessionStorage", html, name)
            self.assertIn("prefers-reduced-motion", html, name)
            self.assertIn("/tv/manifest.webmanifest", html, name)
            self.assertIn(brand_assets.APPLE_ICON_PATH, html, name)
            self.assertIn('class="brandMark"', html, name)
        legacy = server.ASSETS["tv-layout-legacy.html"]
        self.assertNotIn("wvOpeningAnimation", legacy)

    def test_logomarca_dimensoes_cores_e_capa(self):
        expected = {
            brand_assets.ICON_192_PATH: (192, 192),
            brand_assets.ICON_512_PATH: (512, 512),
            brand_assets.ICON_MASKABLE_PATH: (512, 512),
            brand_assets.APPLE_ICON_PATH: (180, 180),
            brand_assets.COVER_PATH: (1200, 630),
        }
        for path, size in expected.items():
            data, kind = brand_assets.asset(path)
            self.assertEqual(kind, "image/png")
            with Image.open(io.BytesIO(data)) as image:
                self.assertEqual(image.size, size, path)
                image.verify()
        with Image.open(io.BytesIO(
                brand_assets.asset(brand_assets.ICON_512_PATH)[0])) as icon:
            rgb = icon.convert("RGB")
            self.assertEqual(rgb.getpixel((256, 40)), (17, 9, 28))
            # Play roxo e V branco do vetor original.
            self.assertEqual(rgb.getpixel((330, 256)), (167, 98, 255))
            self.assertEqual(rgb.getpixel((105, 180)), (255, 255, 255))
        svg, kind = brand_assets.asset(brand_assets.SVG_PATH)
        self.assertIn(b"#11091C", svg)
        self.assertIn(b"#A762FF", svg)
        self.assertIn("image/svg+xml", kind)
        favicon, kind = brand_assets.asset(brand_assets.FAVICON_PATH)
        self.assertTrue(favicon.startswith(b"\x00\x00\x01\x00"))
        self.assertEqual(kind, "image/x-icon")

    def test_rotas_marca_manifest_e_paginas(self):
        for path, host in (
                ("/", host_routing.PANEL_HOST),
                ("/", host_routing.APP_HOST),
                ("/admin", host_routing.PANEL_HOST),
                ("/termos", host_routing.APP_HOST),
                ("/privacidade", host_routing.PANEL_HOST),
                ("/denuncias", host_routing.APP_HOST),
                ("/ativar", host_routing.PANEL_HOST),
                ("/download", host_routing.APP_HOST)):
            status, _, body = self.get(path, host)
            self.assertEqual(status, 200, path)
            self.assertIn(brand_assets.SVG_PATH.encode(), body, path)
            self.assertIn(b'class="brandMark"', body, path)
            self.assertNotIn(opening_animation.VIDEO_PATH.encode(), body, path)
            if path != "/admin":
                self.assertIn(b'property="og:image"', body, path)
                self.assertIn(b'name="twitter:image"', body, path)
                self.assertIn(brand_assets.COVER_PATH.encode(), body, path)

        for path, host, start in (
                ("/admin/manifest.webmanifest", host_routing.PANEL_HOST, "/admin"),
                ("/tv/manifest.webmanifest", host_routing.APP_HOST, "/tv")):
            status, headers, body = self.get(path, host)
            self.assertEqual(status, 200)
            manifest = json.loads(body)
            self.assertEqual(manifest["start_url"], start)
            self.assertEqual({i["sizes"] for i in manifest["icons"]},
                             {"192x192", "512x512"})
            self.assertEqual({i["purpose"] for i in manifest["icons"]},
                             {"any", "maskable"})
            for icon in manifest["icons"]:
                self.assertIn(brand_assets.VERSION, icon["src"])
                icon_status, icon_headers, icon_body = self.get(icon["src"], host)
                self.assertEqual(icon_status, 200)
                self.assertEqual(icon_headers.get_content_type(), "image/png")
                self.assertIn("immutable", icon_headers["Cache-Control"])
                with Image.open(io.BytesIO(icon_body)) as image:
                    self.assertEqual("%dx%d" % image.size, icon["sizes"])

        # URL antiga do painel também entrega a nova logomarca.
        status, _, old_icon = self.get("/admin/panel-192.png",
                                       host_routing.PANEL_HOST)
        self.assertEqual(status, 200)
        self.assertEqual(old_icon,
                         brand_assets.asset(brand_assets.ICON_192_PATH)[0])

        status, _, body = self.get("/msx/start.json")
        self.assertEqual(status, 200)
        self.assertEqual(set(json.loads(body)), {"name", "version", "parameter"})

    def test_navegador_geometria_pulo_sessao_e_fallback(self):
        from playwright.sync_api import sync_playwright

        base = "http://whovision.test"
        shots = Path("/tmp/wv-opening")
        shots.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            def serve(route):
                from urllib.parse import urlsplit
                path = urlsplit(route.request.url).path
                if path == "/tv":
                    route.fulfill(status=200, content_type="text/html",
                                  body=server.ASSETS["msx-tv.html"])
                elif path in opening_animation.ASSET_PATHS:
                    _, data, kind, _ = opening_animation.asset(path)
                    route.fulfill(status=200, content_type=kind, body=data)
                elif path in brand_assets.ASSET_PATHS:
                    data, kind = brand_assets.asset(path)
                    route.fulfill(status=200, content_type=kind, body=data)
                elif path.startswith("/api/"):
                    route.fulfill(status=200, content_type="application/json",
                                  body="{}")
                else:
                    route.fulfill(status=404, body="")

            try:
                for name, viewport in (
                        ("retrato", {"width": 390, "height": 844}),
                        ("paisagem", {"width": 844, "height": 390}),
                        ("tv", {"width": 1920, "height": 1080})):
                    context = browser.new_context(viewport=viewport)
                    page = context.new_page()
                    page.route("**/*", serve)
                    page.goto(base + "/tv", wait_until="domcontentloaded")
                    overlay = page.locator("#wvOpeningAnimation")
                    overlay.wait_for(state="visible", timeout=5000)
                    page.wait_for_function(
                        "document.querySelector('.wvOpeningVideo').readyState >= 2",
                        timeout=8000)
                    box = page.locator(".wvOpeningVideo").bounding_box()
                    self.assertIsNotNone(box, name)
                    self.assertAlmostEqual(box["width"] / box["height"],
                                           16 / 9, delta=0.02, msg=name)
                    self.assertGreaterEqual(box["x"], -1, name)
                    self.assertGreaterEqual(box["y"], -1, name)
                    self.assertLessEqual(box["x"] + box["width"],
                                         viewport["width"] + 1, name)
                    self.assertLessEqual(box["y"] + box["height"],
                                         viewport["height"] + 1, name)
                    page.evaluate(
                        "const v=document.querySelector('.wvOpeningVideo');"
                        "v.currentTime=11.8;v.pause()")
                    page.wait_for_timeout(350)
                    page.screenshot(path=str(shots / f"browser-{name}.png"))
                    if name == "tv":
                        page.keyboard.press("Enter")
                    else:
                        page.mouse.click(viewport["width"] // 2,
                                         viewport["height"] // 2)
                    overlay.wait_for(state="detached", timeout=3000)
                    self.assertTrue(page.locator("body").is_visible())
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_timeout(400)
                    self.assertEqual(page.locator("#wvOpeningAnimation").count(), 0)
                    context.close()

                # Reduced motion: poster curto, sem baixar/tocar o vídeo.
                context = browser.new_context(
                    viewport={"width": 390, "height": 844},
                    reduced_motion="reduce")
                page = context.new_page()
                page.route("**/*", serve)
                page.goto(base + "/tv", wait_until="domcontentloaded")
                page.wait_for_function(
                    "document.querySelector('#wvOpeningAnimation')"
                    "?.classList.contains('wvOpeningStatic')",
                    timeout=5000)
                self.assertEqual(page.evaluate(
                    "document.querySelector('.wvOpeningVideo').getAttribute('src')"),
                    None)
                page.locator("#wvOpeningAnimation").wait_for(
                    state="detached", timeout=3000)
                context.close()

                # Falha do asset: poster/fallback e login, nunca tela presa.
                context = browser.new_context(
                    viewport={"width": 844, "height": 390})
                page = context.new_page()
                page.route("**/*", serve)
                page.route("**" + opening_animation.VIDEO_PATH,
                           lambda route: route.abort())
                page.goto(base + "/tv", wait_until="domcontentloaded")
                page.locator("#wvOpeningAnimation").wait_for(
                    state="detached", timeout=8000)
                context.close()
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
