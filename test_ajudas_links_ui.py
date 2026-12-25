"""Contratos da tela Ajudas e Links e dos cards premium enxutos."""
import http.client
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

import admin_v2_page
import help_page
import host_routing as hr
import server

PANEL = "painel.whovision.online"
APP = "tv.whovision.online"


class HelpContentTests(unittest.TestCase):
    def test_public_help_is_not_exposed(self):
        for host in (PANEL, APP):
            self.assertIsNone(hr.decision(host, "/ajuda"))
        self.assertNotIn("/ajuda", hr.sitemap("panel"))
        self.assertNotIn("/ajuda", hr.sitemap("app"))

    def test_landings_have_no_help_and_minimal_cards(self):
        for kind in ("panel", "app"):
            page = hr.landing_html(kind)
            self.assertNotIn("/ajuda", page)
            self.assertNotIn("Ajudas e Links", page)
            self.assertNotIn("tutorial", page.lower())
            self.assertNotIn(">?</a>", page)
            self.assertGreaterEqual(page.count("<article"), 9)
            self.assertNotIn("<form", page.lower())
            self.assertNotIn("password", page.lower())
        panel = hr.landing_html("panel")
        for text in ("WhoVision oficial", "Área de revenda",
                     "Privacidade", "Termos de uso", "Denúncias",
                     "Ativar TV"):
            self.assertIn(text, panel)
        for termo in ("EPG", "DNS", "código do provedor", "login novo",
                      "sub-dispositivo", "MSX"):
            self.assertNotIn(termo, panel)
        self.assertNotIn("Área oficial para administradores e revendedores autorizados gerenciarem", panel)

    def test_help_covers_panel_app_problems_and_security(self):
        page = help_page.help_html(PANEL, APP, "panel")
        for text in (
            "Ajudas e Links", "Primeiros passos no painel", "Clientes e sub-dispositivos",
            "Master, Revenda e créditos", "DNS e código do provedor", "Listas e importação",
            "Monitoramento", "Login tradicional e login novo", "Android, Android TV e Fire TV",
            "Media Station X", "tv.whovision.online", "Perfis", "Login não entra",
            "Lista não importa", "Capas ou EPG não aparecem", "MSX não abre",
            "Nunca envie captura com usuário, senha ou MAC visíveis",
        ):
            self.assertIn(text, page)
        for href in (
            f"https://{PANEL}/admin", f"https://{APP}/tv", f"https://{APP}/download",
            f"https://{PANEL}/admin?view=clients", f"https://{PANEL}/admin/resellers",
            f"https://{PANEL}/admin/settings",
        ):
            self.assertIn(f'href="{href}"', page)
        self.assertIn("data-help-search", page)
        self.assertIn("data-help-filter", page)
        self.assertNotIn("plano anual", page.lower())
        self.assertNotIn("Windows", page)
        self.assertNotIn("Roku", page)

    def test_admin_header_opens_internal_help_and_preserves_history(self):
        page = admin_v2_page.render()
        self.assertIn('id="helpBtn"', page)
        self.assertIn('aria-label="Ajudas e Links"', page)
        self.assertNotIn("loginHelp", page)
        login = page[page.index('id="login"'):page.index('id="app"')]
        self.assertNotIn("Ajudas e Links", login)
        self.assertNotIn("/ajuda", login)
        self.assertIn("help:'Ajudas e Links'", page)
        self.assertIn("path==='/admin/ajuda'", page)
        self.assertIn("return '/admin/ajuda'", page)
        self.assertIn("function drawHelp()", page)
        self.assertIn("window.wvBindHelp", page)
        self.assertIn("history.back()", page)
        self.assertIn("Ajudas e Links", page)

    def test_home_metric_cards_are_title_and_number_only(self):
        rendered = admin_v2_page.render()
        page = rendered[rendered.index("function drawHome()"):rendered.index("function visibleClients()")]
        for removed in (
            "Todos os aparelhos", "Com validade vigente", "Incluídos nos ativos",
            "Validade encerrada", "Acesso suspenso", "Sem validade definida",
            "Toque para consultar", "Até 6 aparelhos", "Todos os aparelhos cadastrados",
            "Atualização automática a cada 10 s",
        ):
            self.assertNotIn(removed, page)
        self.assertIn("aria-label=\"'+n+': '+num(counts[f])+'\"", page)


class HelpHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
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
        cls.tmp.cleanup()

    def request(self, path, host):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", path, headers={"Host": host})
        response = conn.getresponse()
        body = response.read().decode("utf-8", "replace")
        headers = dict(response.getheaders())
        conn.close()
        return response.status, body, headers

    def test_public_help_route_redirects_home_on_both_hosts(self):
        for host in (PANEL, APP):
            status, body, headers = self.request("/ajuda", host)
            self.assertEqual(status, 302)
            self.assertEqual(headers.get("Location"), "/")
            self.assertNotIn("Ajudas e Links", body)

    def test_internal_help_requires_panel_session(self):
        status, body, _ = self.request("/admin/ajuda", PANEL)
        self.assertEqual(status, 401)
        self.assertIn("Entre primeiro em /admin", body)

    def test_download_has_no_help_header(self):
        status, body, _ = self.request("/download", APP)
        self.assertEqual(status, 200)
        self.assertNotIn("/ajuda", body)
        self.assertNotIn("Ajudas e Links", body)


if __name__ == "__main__":
    unittest.main()
