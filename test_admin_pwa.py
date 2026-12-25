"""Check the public install resources and the private panel in Chromium."""
import http.client
import io
import json
import os
import threading
import unittest
from http.server import ThreadingHTTPServer

from PIL import Image

import host_routing
import server


class AdminPwa(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.http.server_port
        cls.addClassCleanup(cls.http.server_close)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.http.shutdown)

    def get(self, path, host=host_routing.PANEL_HOST, status=200, method="GET"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, headers={"Host": host})
            response = conn.getresponse()
            self.assertEqual(response.status, status, path)
            return response.headers, response.read()
        finally:
            conn.close()

    def test_panel_only_and_install_resources_without_session(self):
        for path in ("/", "/admin"):
            headers, body = self.get(path)
            self.assertIn(b'rel="manifest" href="/admin/manifest.webmanifest"', body)
            self.assertIn("no-store", headers["Cache-Control"])
        self.assertNotIn(b'rel="manifest"', self.get("/", host_routing.APP_HOST)[1])
        path = "/admin/manifest.webmanifest"
        redirect, _ = self.get(path, host_routing.APP_HOST, 302)
        self.assertEqual(redirect["Location"], "https://" + host_routing.PANEL_HOST + path)
        headers, body = self.get(path)
        self.assertEqual(headers.get_content_type(), "application/manifest+json")
        manifest = json.loads(body)
        self.assertEqual(manifest["start_url"], "/admin")
        self.assertEqual(manifest["id"], "/admin")
        self.assertEqual(manifest["scope"], "/")
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual({i["sizes"] for i in manifest["icons"]}, {"192x192", "512x512"})
        self.assertEqual({i["purpose"] for i in manifest["icons"]},
                         {"any", "maskable"})
        for icon in manifest["icons"]:
            self.assertIn("vplay-20261224", icon["src"])
            headers, data = self.get(icon["src"])
            self.assertEqual(headers.get_content_type(), "image/png")
            self.assertTrue({"any", "maskable"} & set(icon["purpose"].split()))
            with Image.open(io.BytesIO(data)) as image:
                self.assertEqual("%dx%d" % image.size, icon["sizes"])
                image.verify()
        headers, _ = self.get("/admin/panel-sw.js", method="HEAD")
        self.assertEqual(headers.get_content_type(), "text/javascript")
        self.assertEqual(headers["Service-Worker-Allowed"], "/admin")
        self.get("/api/admin/account", status=401)

    def test_chromium_install_and_reconnect(self):
        from playwright.sync_api import expect, sync_playwright

        url = f"http://127.0.0.1:{self.port}/admin"
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            page = browser.new_page(viewport={"width": 360, "height": 740}, has_touch=True)
            page.set_default_timeout(5000)
            page.goto(url)
            cdp = page.context.new_cdp_session(page)
            data = cdp.send("Page.getAppManifest")
            self.assertFalse(data["errors"])
            self.assertEqual(json.loads(data["data"])["scope"], "/admin")
            self.assertEqual(json.loads(data["data"])["name"], "WhoVision Web")
            self.assertEqual(cdp.send("Page.getInstallabilityErrors")["installabilityErrors"], [])
            page.wait_for_function("navigator.serviceWorker.getRegistration().then(r => !!r?.active)")
            page.reload()
            self.assertEqual(page.evaluate("navigator.serviceWorker.controller.scriptURL"), url + "/panel-sw.js")
            # Headless Chromium has no native install dialog. Exercise the one-shot event.
            offer = """() => {
              const e = new Event('beforeinstallprompt', {cancelable:true});
              e.prompt = async () => { window.calls = (window.calls || 0) + 1 };
              window.dispatchEvent(e);
            }"""
            page.evaluate(offer)
            page.locator("#login [data-install]").tap()
            self.assertEqual(page.evaluate("window.calls"), 1)
            expect(page.locator("#login [data-install]")).to_be_hidden()
            page.evaluate("() => {account={role:'admin'}; devices=[]; summary={}; "
                          "document.querySelector('#login').hidden=true; "
                          "document.querySelector('#app').hidden=false; drawHome()}")
            page.evaluate(offer)
            expect(page.locator("#installPanel")).to_be_visible()
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.evaluate("window.dispatchEvent(new Event('appinstalled'))")
            expect(page.locator("#installPanel")).to_be_hidden()
            self.assertEqual(page.evaluate("caches.keys()"), [])
            page.context.set_offline(True)
            page.goto(url)
            expect(page.get_by_text("Verifique sua conexão para abrir o painel.")).to_be_visible()
            page.context.set_offline(False)
            page.get_by_text("Tentar novamente").click()
            expect(page.locator("#login")).to_be_visible()
            browser.close()
