"""Páginas legais, denúncias e Ativar TV (fixtures sintéticas)."""
import http.client
import json
import time
import unittest

import admin_v2_page
import host_routing as hr
import legal_pages
import legal_reports
import server
import test_catalog_api as fixture
from test_login_alias_cliente import LoginAliasTests

PANEL = "painel.whovision.online"
APP = "tv.whovision.online"


class LegalPagesTests(unittest.TestCase):
    def test_routes_shared_and_in_sitemap(self):
        for host in (PANEL, APP):
            for path in ("/privacidade", "/termos", "/denuncias",
                         "/ativar", "/ativar-tv", "/api/public/copyright-reports",
                         "/api/public/activate-tv"):
                self.assertIsNone(hr.decision(host, path), (host, path))
        for kind in ("panel", "app"):
            sitemap = hr.sitemap(kind)
            for path in ("/privacidade", "/termos", "/denuncias", "/ativar"):
                self.assertIn(path, sitemap)

    def test_home_footer_and_no_public_help(self):
        for kind in ("panel", "app"):
            page = hr.landing_html(kind)
            for href, label in (("/privacidade", "Privacidade"),
                                ("/termos", "Termos de uso"),
                                ("/denuncias", "Denúncias"),
                                ("/ativar", "Ativar TV")):
                self.assertIn(f'href="{href}">{label}</a>', page)
            self.assertNotIn("/ajuda", page)
            self.assertNotIn("Ajudas e Links", page)
            self.assertIn("Área de revenda", page)

    def test_legal_texts_are_original_and_honest(self):
        terms = legal_pages.terms_html(PANEL, APP, "app")
        privacy = legal_pages.privacy_html(PANEL, APP, "app")
        reports = legal_pages.reports_html(PANEL, APP, "app")
        activate = legal_pages.activate_html(PANEL, APP, "app")
        for page in (terms, privacy, reports, activate):
            self.assertIn("Área de revenda", page)
            self.assertIn("/privacidade", page)
            self.assertIn("/termos", page)
            self.assertIn("/denuncias", page)
            self.assertIn("/ativar", page)
            self.assertNotIn("/ajuda", page)
            self.assertNotIn("Ajudas e Links", page)
            self.assertNotIn("Max Pro", page)
            self.assertNotIn("maxplayer", page.lower())
            self.assertNotIn("@", page.split("<footer")[0].replace(
                "@media", ""))
        self.assertIn("não vende, não fornece", terms)
        self.assertIn("plano do WhoVision é mensal, de 30 dias", terms)
        self.assertIn("até 4 perfis", terms)
        self.assertIn("4 sub-dispositivos", terms)
        self.assertIn("AES-GCM", privacy)
        self.assertIn("hash com", privacy)
        self.assertIn("7 dias sem atividade", privacy)
        self.assertIn("TMDB", privacy)
        self.assertIn("LGPD", privacy)
        self.assertIn("Não vendemos dados pessoais", privacy)
        self.assertIn("código de vínculo de 8 dígitos", activate)
        self.assertNotIn("QR", activate)
        self.assertNotIn("teste grátis", activate.lower())
        self.assertNotIn("Windows", activate)
        self.assertNotIn("Roku", activate)
        self.assertIn("reportDeclaration", reports)
        self.assertIn("processo ou decisão", reports.lower())

    def test_admin_settings_has_reports_card_only_for_admin(self):
        page = admin_v2_page.render()
        self.assertIn("copyright-reports", page)
        self.assertIn("Denúncias", page)
        self.assertIn("visíveis somente para o Administrador", page)
        self.assertIn("data-report-save", page)


class LegalHttpTests(unittest.TestCase):
    setUp = fixture.ApiTests.setUp
    tearDown = fixture.ApiTests.tearDown
    post = fixture.ApiTests.post
    admin = LoginAliasTests.admin
    reseller = LoginAliasTests.reseller
    add_dns = LoginAliasTests.add_dns
    provider_code = LoginAliasTests.provider_code
    accounts_opener = LoginAliasTests.accounts_opener
    mac_post = LoginAliasTests.mac_post
    mac_connect = LoginAliasTests.mac_connect
    bound = LoginAliasTests.bound
    setup_reseller = LoginAliasTests.setup_reseller
    cliente_com_lista = LoginAliasTests.cliente_com_lista
    set_alias = LoginAliasTests.set_alias

    def get(self, path, host=APP, cookie=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.http.server_port,
                                          timeout=5)
        headers = {"Host": host}
        if cookie:
            headers["Cookie"] = cookie
        try:
            conn.request("GET", path, headers=headers)
            res = conn.getresponse()
            return res.status, res.read().decode("utf-8", "replace")
        finally:
            conn.close()

    def pending_tv(self):
        status, device, _ = self.post("/api/device/register", {})
        self.assertEqual(status, 200, device)
        status, state = self.mac_post("/api/device/status",
                                      {"token": device["token"]})
        self.assertEqual(status, 200, state)
        self.assertEqual(state["status"], "pending", state)
        self.assertRegex(state["pairing_pin"], r"^[0-9]{8}$")
        return device, state

    def activate(self, device, state, provider, username, password,
                 pin=None, mac=None):
        return self.post("/api/public/activate-tv", {
            "mac": mac or device["mac"],
            "pin": pin if pin is not None else state["pairing_pin"],
            "provider": provider, "username": username,
            "password": password})[:2]

    def test_public_pages_on_both_hosts(self):
        for host in (PANEL, APP):
            for path, text in (("/privacidade", "Política de Privacidade"),
                               ("/termos", "Termos de uso"),
                               ("/denuncias", "Denúncias de direitos autorais"),
                               ("/ativar", "Ative sua TV")):
                status, body = self.get(path, host)
                self.assertEqual(status, 200, (host, path))
                self.assertIn(text, body)
                if path != "/ativar":
                    self.assertIn("Área de revenda", body)
                self.assertNotIn("/ajuda", body)

    def test_report_flow_admin_only_and_audit(self):
        payload = {
            "name": "Representante Exemplo",
            "contact": "direitos@example.invalid",
            "rights_holder": "Titular Exemplo",
            "source": "fonte-exemplo.invalid/canal",
            "work": "Obra Exemplo",
            "process": "0000000-00.2026.0.00.0000",
            "description": "A fonte indicada reproduz a obra sem autorização.",
            "declaration": True,
        }
        status, data, _ = self.post("/api/public/copyright-reports", payload)
        self.assertEqual(status, 201, data)
        self.assertRegex(data["protocol"], r"^WV-[0-9A-F]{8}$")
        # Inválida e honeypot não gravam.
        status, data, _ = self.post("/api/public/copyright-reports",
                                    dict(payload, declaration=False))
        self.assertEqual(status, 400, data)
        status, data, _ = self.post(
            "/api/public/copyright-reports",
            dict(payload, website="https://spam.example.invalid"))
        self.assertEqual(status, 200, data)
        with server.connect() as db:
            rows = db.execute("SELECT * FROM copyright_reports").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertNotIn("127.0.0.1", rows[0]["ip_hash"])
            audit = db.execute(
                "SELECT action FROM reseller_audit WHERE actor='publico'"
            ).fetchall()
            self.assertEqual(len(audit), 1)
            report_id = rows[0]["id"]
        # Sem sessão e revenda não leem; Administrador lê e atualiza.
        status, _ = self.get("/api/admin/copyright-reports", PANEL)
        self.assertEqual(status, 401)
        admin = self.admin()
        group = self.reseller(admin)
        status, login, cookie = self.post(
            "/api/admin/login",
            {"email": "r@example.invalid",
             "password": "fixture-password-123"})
        self.assertEqual(status, 200, login)
        reseller_cookie = cookie.split(";", 1)[0]
        status, _ = self.get("/api/admin/copyright-reports", PANEL,
                             reseller_cookie)
        self.assertEqual(status, 403)
        status, body = self.get("/api/admin/copyright-reports", PANEL, admin)
        self.assertEqual(status, 200, body)
        reports = json.loads(body)["reports"]
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]["rights_holder"], "Titular Exemplo")
        status, data, _ = self.post(
            "/api/admin/copyright-reports",
            {"id": report_id, "status": "reviewing"}, reseller_cookie)
        self.assertEqual(status, 403, data)
        status, data, _ = self.post(
            "/api/admin/copyright-reports",
            {"id": report_id, "status": "reviewing"}, admin)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["report"]["status"], "reviewing")
        with server.connect() as db:
            audit = db.execute(
                "SELECT action FROM reseller_audit WHERE actor='admin' "
                "AND action LIKE 'Denúncia%'").fetchall()
            self.assertEqual(len(audit), 1)

    def test_activate_new_list_imports_on_tv_shell(self):
        admin, group, code = self.setup_reseller(
            {"alice": {"exp_days": 20, "screens": 6}})
        device, state = self.pending_tv()
        # PIN errado: genérico, nada criado.
        status, data = self.activate(device, state, code, "alice", "fixture",
                                     pin="00000000"
                                     if state["pairing_pin"] != "00000000"
                                     else "11111111")
        self.assertEqual(status, 403, data)
        self.assertEqual(data["error_code"], "invalid_pairing")
        # Senha errada: recusada sem vazar credencial/DNS.
        status, data = self.activate(device, state, code, "alice", "errada")
        self.assertEqual(status, 401, data)
        self.assertNotIn("alice", json.dumps(data))
        self.assertNotIn("good.example.invalid", json.dumps(data))
        # Correto: importa no próprio aparelho, sem token na resposta.
        status, data = self.activate(device, state, code, "alice", "fixture")
        self.assertEqual(status, 202, data)
        self.assertEqual(data["state"], "importing")
        self.assertNotIn("token", data)
        self.assertNotIn("alice", json.dumps(data))
        self.assertTrue(server.CATALOG_V3.process_one())
        status, state = self.mac_post("/api/device/status",
                                      {"token": device["token"]})
        self.assertEqual((status, state["status"]), (200, "active"), state)
        self.assertEqual(state["code"], device["code"])

    def test_activate_existing_account_becomes_sub_via_handoff(self):
        admin, group, code, cliente = self.cliente_com_lista()
        status, data, _ = self.set_alias(admin, cliente)
        self.assertEqual(status, 200, data)
        device, state = self.pending_tv()
        status, data = self.activate(device, state, code, "doctor123",
                                     "admin123")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["state"], "linked")
        self.assertNotIn("token", data)
        self.assertNotIn("alice", json.dumps(data))
        self.assertNotIn("fixture", json.dumps(data))
        # Handoff selado: token não aparece em claro no banco.
        with server.connect() as db:
            handoff = db.execute(
                "SELECT sealed,parent_code FROM tv_activation_handoffs "
                "WHERE device=?", (device["code"],)).fetchone()
            self.assertIsNotNone(handoff)
            self.assertEqual(handoff["parent_code"], cliente)
            self.assertTrue(handoff["sealed"].startswith("enc:v1:"))
        # TV busca no status autenticado e adota; uso único.
        status, state = self.mac_post("/api/device/status",
                                      {"token": device["token"]})
        self.assertEqual(status, 200, state)
        session = state["adopt_session"]
        self.assertEqual(session["code"], cliente)
        self.assertIn("sub_device", session)
        status, adopted = self.mac_post("/api/device/status",
                                        {"token": session["token"]})
        self.assertEqual((status, adopted["status"], adopted["code"]),
                         (200, "active", cliente), adopted)
        status, state = self.mac_post("/api/device/status",
                                      {"token": device["token"]})
        self.assertNotIn("adopt_session", state)
        with server.connect() as db:
            self.assertIsNone(db.execute(
                "SELECT 1 FROM tv_activation_handoffs WHERE device=?",
                (device["code"],)).fetchone())
            subs = db.execute(
                "SELECT COUNT(*) FROM sub_devices WHERE parent_code=? "
                "AND revoked_at IS NULL", (cliente,)).fetchone()[0]
            self.assertEqual(subs, 1)

    def test_activate_traditional_existing_and_rate_limit(self):
        admin, group, code, cliente = self.cliente_com_lista()
        device, state = self.pending_tv()
        status, data = self.activate(device, state, code, "alice", "fixture")
        self.assertEqual((status, data["state"]), (200, "linked"), data)
        # Rate limit por aparelho: PIN errado repetido acaba em 429.
        device2, state2 = self.pending_tv()
        wrong = "00000000" if state2["pairing_pin"] != "00000000" else "11111111"
        statuses = []
        for _ in range(8):
            status, _data = self.activate(device2, state2, code, "alice",
                                          "fixture", pin=wrong)
            statuses.append(status)
        self.assertIn(429, statuses)

    def test_migration_is_idempotent(self):
        with server.connect() as db:
            legal_reports.migrate(db)
            legal_reports.migrate(db)
            tables = {row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("copyright_reports", tables)
            self.assertIn("tv_activation_handoffs", tables)


if __name__ == "__main__":
    unittest.main()
