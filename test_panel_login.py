"""Login do painel por e-mail ou usuário, e-mail opcional, senha mín. 8."""
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import panel_identity
import server
from admin_v2_page import render


class PanelIdentityUnitTests(unittest.TestCase):
    def test_senha_minimo_8(self):
        self.assertFalse(panel_identity.valid_password("1234567"))
        self.assertTrue(panel_identity.valid_password("12345678"))
        self.assertFalse(panel_identity.valid_password(None))

    def test_email_opcional_e_usuario(self):
        self.assertIsNone(panel_identity.normalize_email(""))
        self.assertIsNone(panel_identity.normalize_email(None))
        self.assertEqual(panel_identity.normalize_email(" A@B.com "), "a@b.com")
        with self.assertRaises(ValueError):
            panel_identity.normalize_email("sem-arroba")
        self.assertEqual(panel_identity.normalize_username(" Master.Centro "),
                         "master.centro")
        for bad in ("ab", "com espaço", "@x", "a" * 33):
            with self.assertRaises(ValueError):
                panel_identity.normalize_username(bad)

    def test_migracao_contas_existentes(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE client_groups(id INTEGER PRIMARY KEY, name TEXT)")
        db.execute("CREATE TABLE admin_identity(singleton INTEGER PRIMARY KEY, email TEXT NOT NULL)")
        db.execute("INSERT INTO admin_identity VALUES (1,'root@example.invalid')")
        db.execute("""CREATE TABLE reseller_accounts(id INTEGER PRIMARY KEY,
            group_id INTEGER NOT NULL UNIQUE, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            salt TEXT NOT NULL, password_hash TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1, generation INTEGER NOT NULL DEFAULT 1)""")
        db.executemany("INSERT INTO client_groups VALUES (?,?)", [(1, "Um"), (2, "Dois")])
        db.executemany(
            "INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?)",
            [(1, "loja@example.invalid", "s", "h"), (2, "loja@outro.invalid", "s", "h")])
        panel_identity.migrate(db)
        panel_identity.migrate(db)  # idempotente
        rows = db.execute(
            "SELECT email,username FROM reseller_accounts ORDER BY id").fetchall()
        self.assertEqual([r["username"] for r in rows], ["loja", "loja-2"])
        self.assertEqual(rows[0]["email"], "loja@example.invalid")
        self.assertEqual(db.execute(
            "SELECT username FROM admin_identity").fetchone()[0], "root")
        # E-mail virou anulável: duas contas sem e-mail coexistem.
        db.executemany(
            "INSERT INTO reseller_accounts(group_id,email,username,salt,password_hash)"
            " VALUES (?,NULL,?,?,?)", [(3, "sem-email-1", "s", "h"), (4, "sem-email-2", "s", "h")])
        db.close()


class PanelLoginHttpTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.multiple(server, DB=Path(folder.name) / "synthetic.sqlite3",
                             ADMIN_EMAIL="root@example.invalid",
                             PASSWORD="synthetic-admin-123")
        env.start()
        self.addCleanup(env.stop)
        rates = patch.dict(os.environ, {"WV_RATE_LOGIN_IP": "9999",
                                        "WV_RATE_LOGIN_SUBJECT": "9999"})
        rates.start()
        self.addCleanup(rates.stop)
        server.init()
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

    def login(self, identifier, password, field="login"):
        status, body, cookie = self.request(
            "/api/admin/login", body={field: identifier, "password": password})
        self.assertEqual(status, 200, body)
        return cookie.split(";", 1)[0]

    def test_fluxo_completo(self):
        # Administrador entra por e-mail e pelo usuário derivado.
        admin = self.login("root@example.invalid", "synthetic-admin-123", "email")
        account = json.loads(self.request("/api/admin/account", admin)[1])
        self.assertEqual(account["username"], "root")
        self.login("root", "synthetic-admin-123")
        self.login("ROOT", "synthetic-admin-123", "username")

        # Criar Master sem e-mail, senha de 8: login só pelo usuário.
        status, body, _ = self.request(
            "/api/admin/subresellers", admin,
            {"name": "Master Centro", "username": "master.centro",
             "email": "", "password": "12345678", "annual": False, "monthly": True})
        self.assertEqual(status, 201, body)
        created = json.loads(body)
        self.assertEqual((created["username"], created["email"]), ("master.centro", ""))
        master = self.login("master.centro", "12345678")

        # Senha de 7 é recusada; usuário/e-mail duplicados também.
        for payload in (
                {"name": "Curta", "username": "curta", "password": "1234567"},
                {"name": "Dup", "username": "MASTER.CENTRO", "password": "12345678"},
                {"name": "Dup2", "username": "root", "password": "12345678"}):
            status, body, _ = self.request("/api/admin/subresellers", admin, payload)
            self.assertEqual(status, 400, body)

        # Master cria Revenda sem usuário/e-mail: usuário automático devolvido.
        status, body, _ = self.request(
            "/api/admin/subresellers", master,
            {"name": "Revenda Sul", "password": "87654321",
             "annual": False, "monthly": True})
        self.assertEqual(status, 201, body)
        auto = json.loads(body)["username"]
        self.assertTrue(auto)
        self.login(auto, "87654321")

        # Erro genérico igual p/ usuário inexistente e senha errada.
        for identifier, password in (("ninguem", "12345678"),
                                     ("master.centro", "errada-123"),
                                     ("ninguem@example.invalid", "12345678")):
            status, body, _ = self.request(
                "/api/admin/login", body={"login": identifier, "password": password})
            self.assertEqual(status, 401)
            self.assertIn("Usuário/e-mail ou senha inválidos", body.decode())

        # Perfil: trocar usuário/e-mail exige senha atual; e-mail pode sair.
        status, body, _ = self.request(
            "/api/admin/profile", master,
            {"action": "identity", "username": "centro.master",
             "email": "centro@example.invalid", "current_password": "errada"})
        self.assertEqual(status, 403, body)
        status, body, _ = self.request(
            "/api/admin/profile", master,
            {"action": "identity", "username": "centro.master",
             "email": "centro@example.invalid", "current_password": "12345678"})
        self.assertEqual(status, 200, body)
        self.login("centro.master", "12345678")
        self.login("centro@example.invalid", "12345678", "email")
        # Trocar senha p/ 8 caracteres e entrar com ela.
        status, body, _ = self.request(
            "/api/admin/profile", master,
            {"action": "password", "current_password": "12345678",
             "new_password": "abcd1234"})
        self.assertEqual(status, 200, body)
        self.login("centro.master", "abcd1234")

    def test_ui_login_e_criacao(self):
        html = render()
        self.assertIn("Usuário ou e-mail", html)
        self.assertIn("E-mail (opcional)", html)
        self.assertIn("Usuário de login", html)
        self.assertIn("mínimo 8 caracteres", html)
        self.assertNotIn("mínimo 12", html)


if __name__ == "__main__":
    unittest.main()
