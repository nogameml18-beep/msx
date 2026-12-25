import hashlib
import sqlite3
import unittest

import activate_page
import credits
import host_routing
import legal_pages


def h(value):
    return hashlib.sha256(value.encode()).hexdigest()


class FreeTrialTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE devices(code TEXT PRIMARY KEY,name TEXT DEFAULT '',
                expires INTEGER DEFAULT 0,blocked INTEGER DEFAULT 0,
                playlist TEXT DEFAULT '[]',seen INTEGER DEFAULT 0);
            CREATE TABLE client_meta(code TEXT PRIMARY KEY,group_id INTEGER,
                category TEXT DEFAULT 'unclassified',contact TEXT DEFAULT '',
                notes TEXT DEFAULT '',archived INTEGER DEFAULT 0,
                was_blocked INTEGER DEFAULT 0);
            CREATE TABLE claimable_devices(code TEXT PRIMARY KEY);
            CREATE TABLE client_groups(id INTEGER PRIMARY KEY,name TEXT);
            INSERT INTO client_groups VALUES(7,'Revenda teste');
            INSERT INTO devices(code) VALUES('ABCDEF1234');
            INSERT INTO claimable_devices VALUES('ABCDEF1234');
        """)
        credits.init(self.db)
        self.db.executescript("""
            CREATE TABLE reseller_accounts(id INTEGER PRIMARY KEY,group_id INTEGER,enabled INTEGER DEFAULT 1);
            INSERT INTO reseller_accounts VALUES(1,7,1);
            INSERT INTO monthly_access VALUES(7,1);
        """)
        self.now = 1_800_000_000

    def test_trial_ownerless_seven_days_and_no_repeat(self):
        result = credits.start_free_trial(
            self.db, "ABCDEF1234", h("mac|AA"), h("xtream|srv|user"),
            "xtream", self.now)
        self.assertEqual(result["expires"], self.now + 7 * 86400)
        meta = self.db.execute(
            "SELECT group_id,category FROM client_meta WHERE code='ABCDEF1234'"
        ).fetchone()
        self.assertIsNone(meta["group_id"])
        self.assertEqual(meta["category"], "free_trial")
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM monthly_operations").fetchone()[0], 0)
        public = credits.free_trial_public(self.db, "ABCDEF1234", self.now)
        self.assertEqual(public["state"], "active")
        self.assertEqual(public["remaining_seconds"], 7 * 86400)
        with self.assertRaises(PermissionError):
            credits.start_free_trial(
                self.db, "ABCDEF1234", h("mac|AA"), h("outra"),
                "m3u", self.now)
        # Mesma lista em outro aparelho também não ganha novo teste.
        self.db.execute("INSERT INTO devices(code) VALUES('1234ABCDEF')")
        with self.assertRaises(PermissionError):
            credits.start_free_trial(
                self.db, "1234ABCDEF", h("mac|BB"), h("xtream|srv|user"),
                "xtream", self.now)

    def test_conversion_binds_and_charges_only_then(self):
        credits.start_free_trial(
            self.db, "ABCDEF1234", h("mac|AA"), h("lista"), "m3u", self.now)
        converted = credits.convert_free_trial(
            self.db, "ABCDEF1234", 7, "reseller:1", self.now + 86400,
            "claim-convert-test-1")
        self.assertEqual(converted["expires"], self.now + 7 * 86400 + 30 * 86400)
        meta = self.db.execute(
            "SELECT group_id,category FROM client_meta WHERE code='ABCDEF1234'"
        ).fetchone()
        self.assertEqual((meta["group_id"], meta["category"]), (7, "monthly"))
        row = credits.free_trial_row(self.db, "ABCDEF1234")
        self.assertEqual(row["state"], "converted")
        self.assertEqual(row["converted_group"], 7)
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM monthly_operations").fetchone()[0], 1)

    def test_expired_trial_state_and_grace(self):
        credits.start_free_trial(
            self.db, "ABCDEF1234", h("mac|AA"), h("lista"), "m3u", self.now)
        later = self.now + 8 * 86400
        public = credits.free_trial_public(self.db, "ABCDEF1234", later)
        self.assertEqual(public["state"], "expired")
        self.assertEqual(public["grace_until"], self.now + 37 * 86400)
        converted = credits.convert_free_trial(
            self.db, "ABCDEF1234", 7, "provider-login", later,
            "provider-paid-test-1")
        self.assertEqual(converted["expires"], later + 30 * 86400)

    def test_page_and_routes(self):
        page = activate_page.html()
        for text in ("Ative sua TV", "Como funciona",
                     "Tenho usuário e senha",
                     "Testar grátis por 7 dias — Com a sua própria lista",
                     "Comprar com uma revenda", "Copiar o MAC",
                     "Mandar pelo WhatsApp", "Começar o teste",
                     "não fica vinculado a nenhum painel"):
            self.assertIn(text, page)
        self.assertIn('href="/termos"', page)
        self.assertIn('href="/privacidade"', page)
        self.assertNotIn("Ajuda", page)
        self.assertEqual(host_routing.classify("/ativar"), "shared")
        self.assertEqual(host_routing.classify("/api/public/free-trial"), "shared")
        self.assertIn("/ativar", host_routing.sitemap("panel"))
        terms = legal_pages.terms_html("painel.whovision.online",
                                       "tv.whovision.online", "panel")
        self.assertIn("testar grátis por 7 dias", terms)
        self.assertIn("30 dias para conversão", terms)


if __name__ == "__main__":
    unittest.main()
