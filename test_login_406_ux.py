"""HTTP 406 / UX de senha do login e perfis tentados no painel.

O comportamento é do JS embutido (Android/TV/MSX em server.py e painel em
admin_v2_page.py); o harness Node executa os formulários reais com DOM
falso e fixtures sintéticas, por tipo de erro: indisponível/406 preserva
provedor/usuário/senha e foca o retry, credencial recusada limpa só a
senha, sucesso limpa a senha.
"""
import shutil
import subprocess
import unittest
from pathlib import Path


class Login406UxTest(unittest.TestCase):
    def test_js_harness(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node indisponível')
        root = Path(__file__).parent
        result = subprocess.run(
            [node, 'test_login_406_ux.cjs'], cwd=root,
            capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('login 406 UX', result.stdout)

    def test_password_never_cleared_on_submit(self):
        source = (Path(__file__).parent / 'server.py').read_text()
        self.assertNotIn("inputs.password.value='';post('provider/connect'", source)
        self.assertNotIn("inputs.password.value='';request('provider/connect'", source)
        # As três superfícies classificam o erro do mesmo jeito.
        self.assertGreaterEqual(source.count('function wvProviderLoginFailure'), 2)
        self.assertIn('Tentar novamente', source)

    def test_panel_profiles_optional_and_sanitized(self):
        admin = (Path(__file__).parent / 'admin_v2_page.py').read_text()
        self.assertIn('function attemptedProfilesText(r)', admin)
        self.assertIn('attemptedProfilesText(r)', admin)
        self.assertIn('Perfis tentados: ', admin)


if __name__ == '__main__':
    unittest.main()
