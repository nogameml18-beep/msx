"""Clientes fixados: preferência individual por usuário do painel."""
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import client_pins
import server
from admin_v2_page import render


class PinModuleTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE devices(code TEXT PRIMARY KEY)")
        self.db.execute(
            "CREATE TABLE reseller_accounts(id INTEGER PRIMARY KEY, group_id INTEGER)")
        self.db.execute(
            "CREATE TABLE client_meta(code TEXT PRIMARY KEY, group_id INTEGER)")
        self.db.executemany("INSERT INTO devices VALUES (?)",
                            [("AAAAAAAAAA",), ("BBBBBBBBBB",), ("CCCCCCCCCC",)])
        self.db.executemany("INSERT INTO client_meta VALUES (?,?)",
                            [("AAAAAAAAAA", 1), ("BBBBBBBBBB", 1),
                             ("CCCCCCCCCC", 2)])
        self.db.executemany("INSERT INTO reseller_accounts VALUES (?,?)",
                            [(11, 1), (22, 2)])
        client_pins.migrate(self.db)
        client_pins.migrate(self.db)  # idempotente, sem travar boot legado
        self.master = {"role": "reseller", "id": 11, "group_id": 1}
        self.revenda = {"role": "reseller", "id": 22, "group_id": 2}
        self.admin = {"role": "admin"}

    def tearDown(self):
        self.db.close()

    def test_ordem_isolamento_e_idempotencia(self):
        first = client_pins.set_pinned(self.db, self.master, "BBBBBBBBBB", True, 100)
        second = client_pins.set_pinned(self.db, self.master, "AAAAAAAAAA", True, 101)
        again = client_pins.set_pinned(self.db, self.master, "BBBBBBBBBB", True, 102)
        self.assertLess(first, second)
        self.assertEqual(again, first)  # clique duplo não muda a ordem
        self.assertEqual(list(client_pins.pins(self.db, self.master)),
                         ["BBBBBBBBBB", "AAAAAAAAAA"])
        self.assertEqual(client_pins.pins(self.db, self.revenda), {})
        self.assertEqual(client_pins.pins(self.db, self.admin), {})
        client_pins.set_pinned(self.db, self.master, "BBBBBBBBBB", False, 103)
        self.assertEqual(list(client_pins.pins(self.db, self.master)),
                         ["AAAAAAAAAA"])
        # Delegado: identidade efetiva é a revenda visualizada.
        delegated = dict(self.master, delegated=True)
        self.assertEqual(client_pins.actor_key(delegated),
                         client_pins.actor_key(self.master))

    def test_transferencia_e_exclusao_limpam_orfaos(self):
        client_pins.set_pinned(self.db, self.master, "AAAAAAAAAA", True, 100)
        client_pins.set_pinned(self.db, self.master, "BBBBBBBBBB", True, 101)
        # Cliente transferido para outra revenda: pin de quem perdeu o
        # acesso some e não vaza para a nova conta.
        self.db.execute("UPDATE client_meta SET group_id=2 WHERE code='AAAAAAAAAA'")
        self.assertEqual(list(client_pins.pins(self.db, self.master)),
                         ["BBBBBBBBBB"])
        self.assertEqual(client_pins.pins(self.db, self.revenda), {})
        # Cliente excluído e conta excluída não deixam pin órfão.
        self.db.execute("DELETE FROM devices WHERE code='BBBBBBBBBB'")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM panel_client_pins").fetchone()[0], 0)
        client_pins.set_pinned(self.db, self.revenda, "CCCCCCCCCC", True, 102)
        self.db.execute("DELETE FROM reseller_accounts WHERE id=22")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM panel_client_pins").fetchone()[0], 0)


class PinHttpTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.multiple(
            server, DB=Path(folder.name) / "synthetic.sqlite3",
            ADMIN_EMAIL="pin-root@example.invalid",
            PASSWORD="synthetic-admin-123")
        env.start()
        self.addCleanup(env.stop)
        server.init()
        server.init()  # migração repetida não quebra o boot
        salt = "0123456789abcdef0123456789abcdef"
        now = int(time.time())
        with server.connect() as db:
            db.executemany("INSERT INTO client_groups VALUES (?,?)",
                           [(1, "Master Um"), (2, "Revenda Dois"),
                            (3, "Outra Revenda")])
            db.executemany(
                "INSERT INTO reseller_accounts(group_id,email,salt,password_hash)"
                " VALUES (?,?,?,?)",
                [(1, "pin-master@example.invalid", salt,
                  server.reseller_hash("synthetic-master-123", salt)),
                 (2, "pin-revenda@example.invalid", salt,
                  server.reseller_hash("synthetic-revenda-123", salt))])
            db.execute("INSERT INTO reseller_parents VALUES (2,1)")
            devices = [
                ("AAAAAAAAAA", "Cliente A", now + 86400, 300, 1),
                ("BBBBBBBBBB", "Cliente B", now + 86400, 200, 1),
                ("CCCCCCCCCC", "Cliente C", now + 86400, 100, 1),
                ("DDDDDDDDDD", "Cliente D", now + 86400, 90, 2),
                ("EEEEEEEEEE", "Cliente E", now + 86400, 80, 3),
            ]
            for code, name, expires, seen, group in devices:
                db.execute(
                    "INSERT INTO devices(code,tokenhash,name,expires,seen)"
                    " VALUES (?,?,?,?,?)",
                    (code, "hash-" + code, name, expires, seen))
                db.execute(
                    "INSERT INTO client_meta(code,group_id,category)"
                    " VALUES (?,?,'monthly')", (code, group))
        self.http = server.BoundedHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.shutdown)

    def request(self, path, cookie=None, body=None):
        conn = HTTPConnection("127.0.0.1", self.http.server_port, timeout=5)
        headers = {"Content-Type": "application/json"}
        if cookie:
            headers["Cookie"] = cookie
        try:
            conn.request("GET" if body is None else "POST", path,
                         body=None if body is None else json.dumps(body),
                         headers=headers)
            response = conn.getresponse()
            return response.status, response.read(), response.getheader("Set-Cookie")
        finally:
            conn.close()

    def login(self, email, password):
        status, body, cookie = self.request(
            "/api/admin/login", body={"email": email, "password": password})
        self.assertEqual(status, 200, body)
        return cookie.split(";", 1)[0]

    def devices(self, cookie):
        status, body, _ = self.request("/api/admin/devices", cookie)
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def pin(self, cookie, code, pinned=True):
        return self.request("/api/admin/clients", cookie,
                            {"action": "pin", "code": code, "pinned": pinned})

    def test_fixar_topo_persistencia_isolamento_e_escopo(self):
        master = self.login("pin-master@example.invalid", "synthetic-master-123")
        self.assertEqual([d["code"] for d in self.devices(master)],
                         ["AAAAAAAAAA", "BBBBBBBBBB", "CCCCCCCCCC"])
        for code in ("CCCCCCCCCC", "BBBBBBBBBB", "CCCCCCCCCC"):
            status, body, _ = self.pin(master, code)
            self.assertEqual(status, 200, body)
        rows = self.devices(master)
        self.assertEqual([d["code"] for d in rows],
                         ["CCCCCCCCCC", "BBBBBBBBBB", "AAAAAAAAAA"])
        self.assertEqual([d["pinned"] for d in rows], [True, True, False])
        self.assertLess(rows[0]["pin_order"], rows[1]["pin_order"])
        # Persistência após novo login (outro aparelho/navegador).
        master2 = self.login("pin-master@example.invalid", "synthetic-master-123")
        self.assertEqual([d["code"] for d in self.devices(master2)],
                         ["CCCCCCCCCC", "BBBBBBBBBB", "AAAAAAAAAA"])
        # Isolamento: Administrador e Revenda não herdam os pins do Master.
        admin = self.login("pin-root@example.invalid", "synthetic-admin-123")
        self.assertFalse(any(d["pinned"] for d in self.devices(admin)))
        revenda = self.login("pin-revenda@example.invalid", "synthetic-revenda-123")
        self.assertEqual([(d["code"], d["pinned"]) for d in self.devices(revenda)],
                         [("DDDDDDDDDD", False)])
        # Fora do escopo e inexistente: mesma recusa, sem vazar existência.
        for code in ("DDDDDDDDDD", "FFFFFFFFFF"):
            status, body, _ = self.pin(master, code)
            self.assertEqual(status, 403, body)
            self.assertEqual(json.loads(body)["error"], "Cliente não autorizado")
        # Desafixar devolve à ordem existente.
        status, body, _ = self.pin(master, "CCCCCCCCCC", False)
        self.assertEqual(status, 200, body)
        self.assertEqual([d["code"] for d in self.devices(master)],
                         ["BBBBBBBBBB", "AAAAAAAAAA", "CCCCCCCCCC"])

    def test_delegado_usa_pins_da_revenda_visualizada(self):
        master = self.login("pin-master@example.invalid", "synthetic-master-123")
        self.pin(master, "CCCCCCCCCC")
        admin = self.login("pin-root@example.invalid", "synthetic-admin-123")
        status, body, cookie = self.request(
            "/api/admin/delegation/start", admin, {"group_id": 1})
        self.assertEqual(status, 200, body)
        delegated = cookie.split(";", 1)[0]
        rows = self.devices(delegated)
        self.assertEqual(rows[0]["code"], "CCCCCCCCCC")
        self.assertTrue(rows[0]["pinned"])
        status, body, _ = self.pin(delegated, "AAAAAAAAAA")
        self.assertEqual(status, 200, body)
        status, body, cookie = self.request(
            "/api/admin/delegation/return", delegated, {})
        self.assertEqual(status, 200, body)
        admin_back = cookie.split(";", 1)[0]
        self.assertFalse(any(d["pinned"] for d in self.devices(admin_back)))
        self.assertEqual([d["code"] for d in self.devices(master)][:2],
                         ["CCCCCCCCCC", "AAAAAAAAAA"])

    def test_arquivar_restaurar_mantem_pin(self):
        master = self.login("pin-master@example.invalid", "synthetic-master-123")
        self.pin(master, "BBBBBBBBBB")
        status, body, _ = self.request(
            "/api/admin/clients", master,
            {"action": "archive", "codes": ["BBBBBBBBBB"]})
        self.assertEqual(status, 200, body)
        admin = self.login("pin-root@example.invalid", "synthetic-admin-123")
        status, body, _ = self.request(
            "/api/admin/clients", admin,
            {"action": "restore", "codes": ["BBBBBBBBBB"]})
        self.assertEqual(status, 200, body)
        rows = self.devices(master)
        self.assertEqual(rows[0]["code"], "BBBBBBBBBB")
        self.assertTrue(rows[0]["pinned"])


class PinBrowserTests(unittest.TestCase):
    def test_pin_card_paginacao_busca_erro_e_geometria(self):
        from playwright.sync_api import expect, sync_playwright
        now = int(time.time())
        devices = [
            dict(code="%010X" % i, name="Cliente %02d" % i,
                 mac="02:00:00:00:00:%02X" % (i % 256),
                 expires=now + 86400, platform="android_tv",
                 platform_observed_at=now, last_seen_at=now - i,
                 lists_count=1)
            for i in range(60)
        ]
        # Fixado chega por último no payload: a UI ordena antes de paginar.
        devices[-1].update(pinned=True, pin_order=1, name="Cliente fixado")
        posts = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("WV_CHROMIUM_PATH") or None)
            for width, height in ((320, 640), (390, 844), (1280, 800)):
                with self.subTest(width=width):
                    page = browser.new_page(
                        viewport={"width": width, "height": height},
                        has_touch=width <= 700)
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))

                    def serve(route):
                        path = urlsplit(route.request.url).path
                        if route.request.method == "POST":
                            body = route.request.post_data_json or {}
                            posts.append(body)
                            if body.get("code") == devices[1]["code"]:
                                return route.fulfill(
                                    status=403,
                                    json={"error": "Cliente não autorizado"})
                            return route.fulfill(json={
                                "ok": True, "code": body.get("code"),
                                "pinned": body.get("pinned"),
                                "pin_order": 99 if body.get("pinned") else None})
                        if path == "/admin":
                            return route.fulfill(
                                content_type="text/html", body=render())
                        return route.fulfill(json={
                            "/api/admin/account": dict(
                                role="reseller", email="op@example.test",
                                monthly_enabled=True, group_id=1,
                                hierarchy_label="Master"),
                            "/api/admin/devices": devices,
                            "/api/admin/client-groups": [],
                            "/api/admin/dashboard/summary": dict(credits=7),
                            "/api/admin/monitoring": dict(total=0, rows=[]),
                        }.get(path, {}))

                    page.route("http://whovision.invalid/**", serve)
                    page.goto("http://whovision.invalid/admin")
                    page.locator("[data-nav=clients]").click()
                    cards = page.locator(".client")
                    expect(cards).to_have_count(48)
                    expect(cards.first).to_contain_text("Cliente fixado")
                    pin = cards.first.locator("[data-client-action=pin]")
                    expect(pin).to_have_attribute("aria-pressed", "true")
                    expect(pin).to_have_attribute(
                        "aria-label", "Desafixar cliente")
                    box = pin.bounding_box()
                    self.assertGreaterEqual(box["width"], 44)
                    self.assertGreaterEqual(box["height"], 44)
                    self.assertTrue(page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth"))
                    if os.getenv("WV_PIN_SCREENSHOTS"):
                        page.screenshot(
                            path=os.path.join(
                                os.environ["WV_PIN_SCREENSHOTS"],
                                "clientes-fixados-%d.png" % width))
                    # Busca preservada ao fixar; card sobe e foco fica no pin.
                    page.locator("#search").fill("Cliente 05")
                    expect(cards).to_have_count(1)
                    target = cards.first.locator("[data-client-action=pin]")
                    target.click()
                    expect(page.locator("#search")).to_have_value("Cliente 05")
                    expect(target).to_have_attribute("aria-pressed", "true")
                    expect(target).to_be_focused()
                    # Erro do servidor reverte o estado otimista com aviso.
                    page.locator("#search").fill("Cliente 01")
                    failing = page.locator(
                        ".client [data-client-action=pin]").first
                    failing.click()
                    expect(failing).to_have_attribute("aria-pressed", "false")
                    expect(page.locator("#toast")).to_contain_text(
                        "Cliente não autorizado")
                    self.assertEqual(errors, [])
                    page.close()
            browser.close()
        self.assertTrue(any(p.get("action") == "pin" for p in posts))


if __name__ == "__main__":
    unittest.main()
