"""Tela Revendas: saldo existente é crédito mensal, sem anual na UI/backend."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import credits
import server


class RevendasCreditosMensaisTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.multiple(server, DB=Path(folder.name) / 'synthetic.sqlite3',
                             ADMIN_EMAIL='root@example.invalid',
                             PASSWORD='fixture-admin-123')
        env.start()
        self.addCleanup(env.stop)
        server.init()
        self.now = 1_800_000_000
        with server.connect() as db:
            db.executemany('INSERT INTO client_groups VALUES (?,?)',
                           [(1, 'Master fixture'), (2, 'Revenda fixture')])
            db.executemany(
                'INSERT INTO reseller_accounts(group_id,email,salt,password_hash) VALUES (?,?,?,?)',
                [(1, 'master@example.invalid', '0123456789abcdef0123456789abcdef',
                  server.reseller_hash('fixture-reseller-123', '0123456789abcdef0123456789abcdef')),
                 (2, 'revenda@example.invalid', '0123456789abcdef0123456789abcdef',
                  server.reseller_hash('fixture-reseller-123', '0123456789abcdef0123456789abcdef'))])
            db.execute('INSERT INTO reseller_parents VALUES (2,1)')
            db.executemany('INSERT INTO monthly_access VALUES (?,1)', [(1,), (2,)])
            db.commit()
            # Saldo preexistente no ledger: deve ser preservado 1:1 como mensal.
            db.execute('BEGIN IMMEDIATE')
            credits.adjust(db, dict(group_id=1, delta=1000,
                                    request_id='revendas-mensais-seed-01',
                                    reason='Saldo existente'), 'admin:fixture', self.now)
            db.commit()

    def test_saldo_preservado_um_para_um_como_mensal(self):
        with server.connect() as db:
            self.assertEqual(credits.monthly_credits(db, 1), 1000)
            rows = {r['group_id']: r for r in credits.network(db)}
            self.assertEqual(rows[1]['monthly_credits'], 1000)
            self.assertEqual(rows[1]['balance'], 1000)
            wallets = {w['group_id']: w for w in credits.snapshot(db)['wallets']}
            self.assertEqual(wallets[1]['monthly_credits'], 1000)

    def test_mais_e_menos_mensais_auditado_e_idempotente(self):
        move = dict(action='transfer', group_id=2, quantity=40,
                    request_id='revendas-mensais-move-01', reason='Repasse mensal')
        with server.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            result = credits.operation(db, move, 'reseller:1', self.now + 1, 1)
            self.assertEqual((result['monthly_credits'], result['own_monthly_credits']), (40, 960))
            replay = credits.operation(db, move, 'reseller:1', self.now + 2, 1)
            self.assertTrue(replay['replayed'])
            self.assertEqual(replay['monthly_credits'], 40)
            collect = dict(move, action='collect', quantity=15,
                           request_id='revendas-mensais-move-02', reason='Recolhimento mensal')
            result = credits.operation(db, collect, 'reseller:1', self.now + 3, 1)
            self.assertEqual((result['monthly_credits'], result['own_monthly_credits']), (25, 975))
            db.commit()
            self.assertEqual((credits.monthly_credits(db, 1), credits.monthly_credits(db, 2)), (975, 25))
            audit = [r[0] for r in db.execute(
                "SELECT action FROM reseller_audit WHERE action LIKE 'Créditos mensais%' ORDER BY id")]
            # Replay idempotente não duplica auditoria nem saldo.
            self.assertEqual(len(audit), 4)
            self.assertTrue(any('adicionados: +40' in a for a in audit))
            self.assertTrue(any('recolhidos: -15' in a for a in audit))

    def test_anual_nao_liberado_para_revenda_mensal(self):
        with server.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            with self.assertRaises(PermissionError):
                credits.operation(db, dict(action='annual', group_id=1, code='AABBCCDDEE',
                                           request_id='revendas-mensais-anual-01',
                                           reason='Tentativa anual'),
                                  'reseller:1', self.now + 1, 1)
            db.rollback()
            self.assertEqual(credits.monthly_credits(db, 1), 1000)

    def test_tela_revendas_sem_anual_e_botoes_mensais(self):
        admin = Path('admin_v2_page.py').read_text()
        credits_page = Path('credits_page.py').read_text()
        for label in ('Créditos mensais', '+ Mensais', '− Mensais', 'Gerenciar', 'Entrar',
                      'Adicionar créditos mensais', 'Recolher créditos mensais', '+ Pré-pago'):
            self.assertIn(label, admin)
        for banned in ('Créditos anuais', '+ Anuais', '− Anuais', 'créditos anuais'):
            self.assertNotIn(banned, admin)
            self.assertNotIn(banned, credits_page)


if __name__ == '__main__':
    unittest.main()
