import sqlite3
import unittest

import credits
import login_alias
import sub_devices


class ExcluirRevendaTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE client_groups(id INTEGER PRIMARY KEY, name TEXT)")
        self.db.execute(
            "CREATE TABLE reseller_accounts(id INTEGER PRIMARY KEY, group_id INTEGER UNIQUE,"
            " email TEXT, username TEXT, salt TEXT, password_hash TEXT,"
            " enabled INTEGER DEFAULT 1, generation INTEGER DEFAULT 1)")
        self.db.execute(
            "CREATE TABLE client_meta(code TEXT PRIMARY KEY, group_id INTEGER,"
            " category TEXT DEFAULT 'monthly', archived INTEGER DEFAULT 0)")
        self.db.execute(
            "CREATE TABLE devices(code TEXT PRIMARY KEY, name TEXT DEFAULT '',"
            " expires INTEGER DEFAULT 0, blocked INTEGER DEFAULT 0, seen INTEGER DEFAULT 0)")
        # 1 Master -> 2 Revenda -> 3 Revenda; 5 outro Master
        self.db.executemany("INSERT INTO client_groups VALUES (?,?)",
                            [(1, "Master Um"), (2, "Revenda Dois"),
                             (3, "Revenda Três"), (5, "Master Cinco")])
        self.db.executemany(
            "INSERT INTO reseller_accounts(group_id,email,username,salt,password_hash)"
            " VALUES (?,?,?,'s','h')",
            [(i, f"conta{i}@example.test", f"user{i}") for i in (1, 2, 3, 5)])
        credits.init(self.db)
        login_alias.migrate(self.db)
        sub_devices.migrate(self.db)
        self.db.executemany("INSERT INTO reseller_parents VALUES (?,?)", [(2, 1), (3, 2)])
        self.db.executemany("INSERT INTO devices(code) VALUES (?)",
                            [("AAAAAAAAAA",), ("BBBBBBBBBB",), ("CCCCCCCCCC",)])
        self.db.executemany("INSERT INTO client_meta(code,group_id) VALUES (?,?)",
                            [("AAAAAAAAAA", 1), ("BBBBBBBBBB", 2), ("CCCCCCCCCC", 3)])
        self.db.execute(
            "INSERT INTO client_login_alias(code,group_id,alias,alias_norm,salt,password_hash)"
            " VALUES ('BBBBBBBBBB',2,'cliente1','cliente1','s','h')")
        self.db.execute(
            "INSERT INTO sub_devices(id,parent_code,mac,tokenhash,created_at,last_seen_at)"
            " VALUES ('sub1','BBBBBBBBBB','AA:BB','th1',100,100)")
        self.db.execute(
            "INSERT INTO reseller_dns(group_id,url,label,position)"
            " VALUES (2,'https://dns.example.test','DNS',0)")
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def grant(self, group, amount, request):
        self.db.execute("BEGIN IMMEDIATE")
        credits.adjust(self.db, dict(group_id=group, delta=amount,
                       request_id=request, reason="saldo inicial"), "admin", 100)
        self.db.commit()

    def delete(self, target, viewer, mode, name):
        self.db.execute("BEGIN IMMEDIATE")
        result = credits.delete_reseller(
            self.db, target, viewer,
            {"mode": mode, "confirm_name": name, "confirm_word": "EXCLUIR",
             "request_id": "excluir-teste-1234567890"},
            "admin" if viewer is None else f"reseller:{viewer}", 200)
        self.db.commit()
        return result

    def test_impacto_e_permissoes(self):
        self.grant(2, 10, "grant-dois-1234567890")
        impact = credits.delete_impact(self.db, 2, 1)
        self.assertEqual(impact["hierarchy_label"], "Revenda")
        self.assertEqual(impact["sub_resellers"], 1)
        self.assertEqual(impact["clients"], 2)
        self.assertEqual(impact["monthly_credits"], 10)
        self.assertEqual(impact["dns"], 1)
        self.assertEqual(impact["login_alias"], 1)
        self.assertEqual(impact["sub_devices"], 1)
        # Neto não é direto do Master; outro Master não exclui; si mesmo não.
        with self.assertRaises(PermissionError):
            credits.delete_impact(self.db, 3, 1)
        with self.assertRaises(PermissionError):
            credits.delete_impact(self.db, 2, 5)
        with self.assertRaises(PermissionError):
            credits.delete_impact(self.db, 2, 2)
        with self.assertRaises(ValueError):
            credits.delete_impact(self.db, 999, None)

    def test_confirmacao_obrigatoria(self):
        for data in ({"mode": "transfer", "confirm_name": "Errado",
                      "confirm_word": "EXCLUIR", "request_id": "excluir-teste-1234567890"},
                     {"mode": "transfer", "confirm_name": "Revenda Dois",
                      "confirm_word": "excluir", "request_id": "excluir-teste-1234567890"},
                     {"mode": "apagar", "confirm_name": "Revenda Dois",
                      "confirm_word": "EXCLUIR", "request_id": "excluir-teste-1234567890"}):
            self.db.execute("BEGIN IMMEDIATE")
            with self.assertRaises(ValueError):
                credits.delete_reseller(self.db, 2, 1, data, "reseller:1", 200)
            self.db.rollback()
        self.assertIsNotNone(self.db.execute(
            "SELECT 1 FROM reseller_accounts WHERE group_id=2").fetchone())

    def test_transferir_sobe_rede_clientes_e_creditos(self):
        self.grant(1, 5, "grant-um-12345678901")
        self.grant(2, 10, "grant-dois-1234567890")
        result = self.delete(2, 1, "transfer", "Revenda Dois")
        self.assertEqual(result["deleted_groups"], [2])
        self.assertEqual(result["credits_collected"], 10)
        # Conta some (sessão não valida mais), rede/cliente sobem ao Master.
        self.assertIsNone(self.db.execute(
            "SELECT 1 FROM reseller_accounts WHERE group_id=2").fetchone())
        self.assertEqual(credits.parent_of(self.db, 3), 1)
        self.assertEqual(self.db.execute(
            "SELECT group_id FROM client_meta WHERE code='BBBBBBBBBB'").fetchone()[0], 1)
        self.assertEqual(self.db.execute(
            "SELECT group_id FROM client_login_alias WHERE code='BBBBBBBBBB'").fetchone()[0], 1)
        self.assertEqual(self.db.execute(
            "SELECT group_id FROM reseller_dns").fetchone()[0], 1)
        # Créditos recolhidos ao superior, histórico preservado.
        self.assertEqual(credits.balance(self.db, 1), 15)
        self.assertEqual(credits.balance(self.db, 2), 0)
        self.assertGreaterEqual(self.db.execute(
            "SELECT count(*) FROM reseller_credit_ledger WHERE group_id=2").fetchone()[0], 2)
        # Tombstone + auditoria permanentes.
        tomb = self.db.execute(
            "SELECT name,mode FROM reseller_tombstones WHERE group_id=2").fetchone()
        self.assertEqual(tuple(tomb), ("Revenda Dois", "transfer"))
        self.assertTrue(self.db.execute(
            "SELECT 1 FROM reseller_audit WHERE group_id=2 AND action LIKE 'Exclusão permanente%'"
        ).fetchone())

    def test_cascade_exclui_subarvore_e_clientes(self):
        self.grant(2, 10, "grant-dois-1234567890")
        self.grant(3, 7, "grant-tres-1234567890")
        result = self.delete(2, 1, "cascade", "Revenda Dois")
        self.assertEqual(sorted(result["deleted_groups"]), [2, 3])
        self.assertEqual(result["credits_collected"], 17)
        self.assertEqual(result["clients_deleted"], 2)
        self.assertEqual(credits.balance(self.db, 1), 17)
        for group in (2, 3):
            self.assertIsNone(self.db.execute(
                "SELECT 1 FROM client_groups WHERE id=?", (group,)).fetchone())
            self.assertIsNotNone(self.db.execute(
                "SELECT 1 FROM reseller_tombstones WHERE group_id=?", (group,)).fetchone())
        self.assertEqual([r[0] for r in self.db.execute("SELECT code FROM devices")],
                         ["AAAAAAAAAA"])
        self.assertEqual(self.db.execute(
            "SELECT count(*) FROM client_login_alias").fetchone()[0], 0)
        self.assertEqual(self.db.execute(
            "SELECT count(*) FROM sub_devices").fetchone()[0], 0)
        # Histórico financeiro append-only continua.
        self.assertGreaterEqual(self.db.execute(
            "SELECT count(*) FROM reseller_credit_ledger").fetchone()[0], 4)

    def test_admin_exclui_master_transferindo_para_raiz(self):
        result = self.delete(1, None, "transfer", "Master Um")
        self.assertEqual(result["deleted_groups"], [1])
        self.assertIsNone(credits.parent_of(self.db, 2))
        self.assertEqual(credits.hierarchy_label(credits.parent_of(self.db, 2)), "Master")
        self.assertIsNone(self.db.execute(
            "SELECT group_id FROM client_meta WHERE code='AAAAAAAAAA'").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
