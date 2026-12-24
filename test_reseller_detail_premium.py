import re, unittest
import credits_page

class ResellerDetailPremiumTests(unittest.TestCase):
    html = credits_page.DETAIL_HTML
    def test_premium_structure(self):
        for marker in ['Gerenciar revenda','class="hero"','id="avatar"','class="tabs"',
                       'sectionGroup','Televisões','Plano e rede','Últimos acontecimentos']:
            self.assertIn(marker, self.html)
    def test_history_translated(self):
        self.assertIn('Servidor DNS removido', self.html)
        self.assertIn('Revenda responsável', self.html)
        self.assertIn('translateAction', self.html)
    def test_tabs_sticky_scrollable_and_back(self):
        self.assertIn('position:sticky', self.html)
        self.assertIn('overflow-x:auto', self.html)
        self.assertIn('popstate', self.html)
        self.assertIn('pushState', self.html)
    def test_actions_preserved(self):
        for marker in ['Passar créditos','Recolher','Entrar como a revenda',
                       '/api/admin/credits','/api/admin/delegation/start']:
            self.assertIn(marker, self.html)
    def test_no_scrollbar_on_tabs(self):
        self.assertIn('.tabs::-webkit-scrollbar{display:none}', self.html)

if __name__ == '__main__':
    unittest.main()
