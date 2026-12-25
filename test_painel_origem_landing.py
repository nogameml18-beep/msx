import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import host_routing as hr
import server

PANEL = "painel.whovision.online"
APP = "tv.whovision.online"


class PanelOriginLandingTests(unittest.TestCase):
    """Regressão: login em painel.* recusava 'Origem não autorizada'
    porque origin() devolvia o domínio único do app (PUBLIC)."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        cls.tmp = tempfile.TemporaryDirectory()
        server.DB = Path(cls.tmp.name) / "fixture.sqlite3"
        server.init()
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.http.server_address[1]
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def request(self, method, path, host, origin=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": host, "Content-Type": "application/json"}
        if origin:
            headers["Origin"] = origin
        conn.request(method, path, body=json.dumps(body) if body is not None else None,
                     headers=headers)
        resp = conn.getresponse()
        data = resp.read().decode("utf-8", "replace")
        conn.close()
        return resp.status, data, dict(resp.getheaders())

    def login(self, host, origin):
        # Produção: PUBLIC é o domínio único do app; PUBLIC_ORIGINS vazio.
        with patch.object(server, "PUBLIC", "https://" + APP), \
                patch.object(server, "PUBLIC_ORIGINS", {}):
            return self.request("POST", "/api/admin/login", host, origin,
                                {"email": "fixture@example.invalid",
                                 "password": "fixture-invalida"})

    def test_panel_login_passes_origin_check(self):
        status, data, _ = self.login(PANEL, "https://" + PANEL)
        self.assertNotIn("Origem não autorizada", data)
        self.assertIn(status, (400, 401, 403, 429))
        if status != 429:
            self.assertNotEqual(status, 403, data)

    def test_malicious_origin_blocked(self):
        status, data, _ = self.login(PANEL, "https://evil.example")
        self.assertEqual(status, 403)
        self.assertIn("Origem não autorizada", data)

    def test_app_origin_on_panel_blocked(self):
        status, data, _ = self.login(PANEL, "https://" + APP)
        self.assertEqual(status, 403)
        self.assertIn("Origem não autorizada", data)

    def test_admin_api_on_app_host_not_found(self):
        status, _, _ = self.login(APP, "https://" + APP)
        self.assertEqual(status, 404)

    def test_panel_landing(self):
        status, data, headers = self.request("GET", "/", PANEL)
        self.assertEqual(status, 200)
        self.assertIn("Entrar no painel", data)
        self.assertIn('href="/admin"', data)
        self.assertIn("https://" + APP + "/tv", data)
        self.assertIn("https://" + APP + "/download", data)
        self.assertIn("Área de revenda", data)
        self.assertIn("Escolha um dispositivo", data)
        for termo in ("EPG", "DNS", "código do provedor", "login novo",
                      "sub-dispositivo", "MSX"):
            self.assertNotIn(termo, data)
        self.assertNotIn("password", data.lower())
        self.assertNotIn("<form", data.lower())
        self.assertNotIn("Windows", data)
        self.assertNotIn("Roku", data)
        self.assertIn("Strict-Transport-Security", headers)

    def test_app_root_unchanged(self):
        status, data, _ = self.request("GET", "/", APP)
        self.assertEqual(status, 200)
        self.assertIn("/tv", data)
        self.assertNotIn("password", data.lower())

    def test_landing_unit(self):
        page = hr.landing_html("panel")
        for text in ("WhoVision oficial", "Área de revenda",
                     "Abrir o aplicativo", "Baixar o aplicativo"):
            self.assertIn(text, page)


if __name__ == "__main__":
    unittest.main()
