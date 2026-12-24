import json
import sqlite3
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import credits
import server
from admin_v2_page import render


class HierarquiaPerfilTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE client_groups(id INTEGER PRIMARY KEY, name TEXT)")
        self.db.execute(
            "CREATE TABLE reseller_accounts(group_id INTEGER PRIMARY KEY, email TEXT, enabled INTEGER)")
        self.db.execute(
            "CREATE TABLE client_meta(code TEXT PRIMARY KEY, group_id INTEGER, category TEXT, archived INTEGER)")
        self.db.execute(
            "CREATE TABLE devices(code TEXT PRIMARY KEY, name TEXT, expires INTEGER, blocked INTEGER, seen INTEGER)")
        # 1 Master (direto do Administrador) -> 2 Revenda -> 3 Revenda -> 4 Revenda
        # 5 outro Master, fora da árvore do 1
        self.db.executemany("INSERT INTO client_groups VALUES (?,?)",
                            [(1, "Master Um"), (2, "Revenda Dois"), (3, "Revenda Três"),
                             (4, "Revenda Quatro"), (5, "Master Cinco")])
        self.db.executemany("INSERT INTO reseller_accounts VALUES (?,?,1)",
                            [(i, f"conta{i}@example.test") for i in range(1, 6)])
        credits.init(self.db)
        credits.init(self.db)  # migração idempotente (brand_name)
        self.db.executemany("INSERT INTO reseller_parents VALUES (?,?)",
                            [(2, 1), (3, 2), (4, 3)])

    def tearDown(self):
        self.db.close()

    def test_rotulos_master_e_revenda_continuamente(self):
        self.assertEqual(credits.hierarchy_label(None), "Master")
        rows = {r["group_id"]: r for r in credits.network(self.db)}
        self.assertEqual(rows[1]["hierarchy_label"], "Master")
        self.assertEqual(rows[5]["hierarchy_label"], "Master")
        for group in (2, 3, 4):
            self.assertEqual(rows[group]["hierarchy_label"], "Revenda")
        wallets = {w["group_id"]: w for w in credits.snapshot(self.db)["wallets"]}
        self.assertEqual(wallets[1]["hierarchy_label"], "Master")
        self.assertEqual(wallets[4]["hierarchy_label"], "Revenda")

    def test_ninguem_ve_fora_da_propria_arvore(self):
        self.assertEqual({r["group_id"] for r in credits.network(self.db, 1)}, {2, 3, 4})
        self.assertEqual({r["group_id"] for r in credits.network(self.db, 2)}, {3, 4})
        self.assertEqual(credits.network(self.db, 4), [])
        # Gerenciar continua só direto: Master não gerencia neto, Revenda
        # não gerencia o superior nem o outro Master.
        self.assertTrue(credits.can_manage(self.db, 2, 1))
        self.assertFalse(credits.can_manage(self.db, 3, 1))
        self.assertFalse(credits.can_manage(self.db, 1, 2))
        self.assertFalse(credits.can_manage(self.db, 5, 1))
        with self.assertRaises(PermissionError):
            credits.detail(self.db, 5, 1, 100)
        with self.assertRaises(PermissionError):
            credits.detail(self.db, 1, 2, 100)

    def test_marca_padrao_e_personalizada(self):
        self.assertEqual(credits.brand_name(self.db, 1), "Master Um")
        self.assertEqual(credits.brand_name(self.db, None), "WhoVision")
        self.assertEqual(
            credits.set_brand_name(self.db, 2, "  Marca da Revenda  ", "reseller:2", 100),
            "Marca da Revenda")
        self.assertEqual(credits.brand_name(self.db, 2), "Marca da Revenda")
        rows = {r["group_id"]: r for r in credits.network(self.db)}
        self.assertEqual(rows[2]["brand_name"], "Marca da Revenda")
        self.assertEqual(rows[1]["brand_name"], "Master Um")
        for invalid in ("", "   ", "x" * 61, "a\nb", None, 42):
            with self.assertRaises(ValueError):
                credits.set_brand_name(self.db, 2, invalid, "reseller:2", 100)
        with self.assertRaises(ValueError):
            credits.set_brand_name(self.db, 999, "Marca", "reseller:999", 100)

    def test_detalhe_rotulo_e_superior(self):
        master = credits.detail(self.db, 1, None, 100)
        self.assertEqual(master["hierarchy_label"], "Master")
        self.assertEqual(master["parent_name"], "Administrador")
        revenda = credits.detail(self.db, 3, 1, 100)
        self.assertEqual(revenda["hierarchy_label"], "Revenda")
        self.assertEqual(revenda["parent_name"], "Revenda Dois")

    def test_painel_icone_perfil_sem_botao_sair(self):
        html = render()
        self.assertIn('id="profileBtn"', html)
        self.assertIn('aria-label="Meu perfil"', html)
        self.assertNotIn('id="logout"', html)
        self.assertIn("Meu perfil", html)
        self.assertIn("Nome da marca", html)
        self.assertIn("Senha atual", html)
        self.assertIn('id="profileLogout"', html)
        self.assertIn("profileBrandSave", html)
        self.assertIn("profilePasswordSave", html)
        self.assertIn("hierarchy_label", html)
        self.assertIn("'+ Novo Master'", html)
        self.assertIn("'+ Nova Revenda'", html)

    def test_endpoint_perfil_so_propria_conta(self):
        server = Path(__file__).with_name("server.py").read_text()
        start = server.index("if path=='/api/admin/profile':")
        block = server[start:server.index("if path=='/api/admin/logout':", start)]
        # Sem group_id vindo do pedido: ninguém edita outra conta.
        self.assertNotIn("d.get('group_id')", block)
        self.assertIn("identity.get('delegated')", block)
        self.assertIn("Senha atual incorreta", block)
        self.assertIn("generation=generation+1", block)
        self.assertIn("credits.set_brand_name(c,identity['group_id']", block)


class PerfilHttpTests(unittest.TestCase):
    """Perfil individual ponta a ponta: Master, Revenda e Administrador."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.multiple(server, DB=Path(folder.name) / "synthetic.sqlite3",
                             ADMIN_EMAIL="root@example.invalid",
                             PASSWORD="synthetic-admin-123")
        env.start()
        self.addCleanup(env.stop)
        server.init()
        salt = "0123456789abcdef0123456789abcdef"
        with server.connect() as db:
            db.executemany("INSERT INTO client_groups VALUES (?,?)",
                           [(1, "Master Um"), (2, "Revenda Dois")])
            db.executemany(
                "INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?)",
                [(1, "master@example.invalid", salt,
                  server.reseller_hash("synthetic-master-123", salt)),
                 (2, "revenda@example.invalid", salt,
                  server.reseller_hash("synthetic-revenda-123", salt))])
            db.execute("INSERT INTO reseller_parents VALUES (2,1)")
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
                         body=None if body is None else json.dumps(body), headers=headers)
            response = conn.getresponse()
            return response.status, response.read(), response.getheader("Set-Cookie")
        finally:
            conn.close()

    def login(self, email, password):
        status, body, cookie = self.request(
            "/api/admin/login", body={"email": email, "password": password})
        self.assertEqual(status, 200, body)
        return cookie.split(";", 1)[0]

    def test_perfil_master_revenda_admin(self):
        # Master: rótulo, marca própria e troca de senha só da própria conta.
        master = self.login("master@example.invalid", "synthetic-master-123")
        status, body, _ = self.request("/api/admin/account", master)
        account = json.loads(body)
        self.assertEqual((status, account["hierarchy_label"], account["brand_name"]),
                         (200, "Master", "Master Um"))
        status, body, _ = self.request(
            "/api/admin/profile", master,
            {"action": "brand", "brand_name": "Marca Master", "group_id": 2})
        self.assertEqual(status, 200, body)
        status, body, _ = self.request(
            "/api/admin/profile", master,
            {"action": "password", "current_password": "errada-123456",
             "new_password": "nova-senha-master-123"})
        self.assertEqual(status, 403, body)
        status, body, _ = self.request(
            "/api/admin/profile", master,
            {"action": "password", "current_password": "synthetic-master-123",
             "new_password": "nova-senha-master-123"})
        self.assertEqual(status, 200, body)
        # Sessão atual continua; senha antiga não entra mais, a nova entra.
        self.assertEqual(self.request("/api/admin/account", master)[0], 200)
        self.assertEqual(self.request(
            "/api/admin/login",
            body={"email": "master@example.invalid",
                  "password": "synthetic-master-123"})[0], 401)
        self.login("master@example.invalid", "nova-senha-master-123")

        # Revenda: marca do Master não vazou para ela (group_id ignorado).
        revenda = self.login("revenda@example.invalid", "synthetic-revenda-123")
        account = json.loads(self.request("/api/admin/account", revenda)[1])
        self.assertEqual((account["hierarchy_label"], account["brand_name"]),
                         ("Revenda", "Revenda Dois"))

        # Administrador: rótulo, marca e senha própria com precedência.
        admin = self.login("root@example.invalid", "synthetic-admin-123")
        account = json.loads(self.request("/api/admin/account", admin)[1])
        self.assertEqual((account["hierarchy_label"], account["brand_name"]),
                         ("Administrador", "WhoVision"))
        status, body, _ = self.request(
            "/api/admin/profile", admin, {"action": "brand", "brand_name": "Marca Raiz"})
        self.assertEqual(status, 200, body)
        status, body, _ = self.request(
            "/api/admin/profile", admin,
            {"action": "password", "current_password": "synthetic-admin-123",
             "new_password": "nova-senha-admin-123"})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.request(
            "/api/admin/login",
            body={"email": "root@example.invalid",
                  "password": "synthetic-admin-123"})[0], 401)
        admin = self.login("root@example.invalid", "nova-senha-admin-123")
        account = json.loads(self.request("/api/admin/account", admin)[1])
        self.assertEqual(account["brand_name"], "Marca Raiz")

        # Delegado não altera o perfil da revenda visitada.
        status, body, cookie = self.request(
            "/api/admin/delegation/start", admin, {"group_id": 2})
        self.assertEqual(status, 200, body)
        delegated = cookie.split(";", 1)[0]
        status, body, _ = self.request(
            "/api/admin/profile", delegated,
            {"action": "brand", "brand_name": "Marca Indevida"})
        self.assertEqual(status, 403, body)
        account = json.loads(self.request("/api/admin/account", revenda)[1])
        self.assertEqual(account["brand_name"], "Revenda Dois")


if __name__ == "__main__":
    unittest.main()
