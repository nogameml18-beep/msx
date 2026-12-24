"""Login novo em qualquer dispositivo — frente B (interface web/MSX/Android).

O comportamento é do JS embutido em server.py; o harness Node executa os
formulários reais com DOM falso e fixtures sintéticas. Este wrapper
também confere os contratos de entrada (formulário do pendente, espera
da bridge) e que o bundle novo invalida cache pelo hash existente.
"""
import shutil
import subprocess
import unittest
from pathlib import Path


class LoginQualquerDispositivoUiTest(unittest.TestCase):
    def test_js_harness(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node indisponível')
        root = Path(__file__).parent
        result = subprocess.run(
            [node, 'test_login_qualquer_dispositivo_ui.cjs'], cwd=root,
            capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('login qualquer dispositivo UI', result.stdout)

    def test_entry_contracts_and_cache_busting(self):
        import server
        msx = server.ASSETS['msx-tv.html']
        tv = server.ASSETS['tv.html']
        for surface in (msx, tv):
            for marker in ('sub_device_limit', 'sub_device_other_client',
                           'screen_limit', 'list_not_ready', 'importing',
                           'wvAdoptProviderSession', 'wvStableDeviceMac',
                           'sub-device/profile', 'Limite de 4 perfis'):
                self.assertIn(marker, surface)
        # Pendente/vencido com provider_login: formulário acessível.
        self.assertIn(
            "premiumEntryLogin(!!d.provider_login&&d.status!=='blocked')",
            msx)
        # Bridge Android atrasada: formulário preenchível, sem registro web.
        self.assertIn('wvCaptureWaitingLogin', msx)
        self.assertIn('Identificando o aparelho', msx)
        # Bundle novo invalida cache pelo mecanismo existente (hash).
        self.assertTrue(server.TV_BUILD)
        self.assertIn(server.TV_BUILD, msx)
        self.assertNotIn('WV_BUILD_HASH', msx)


if __name__ == '__main__':
    unittest.main()
