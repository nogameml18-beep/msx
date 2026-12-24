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

class ResellerScreensRecreatedTests(unittest.TestCase):
    detail = credits_page.DETAIL_HTML
    provider = credits_page.PROVIDER_HTML
    def test_sticky_no_overlap(self):
        # abas colam abaixo da topbar medida, fundo opaco (sem texto vazando)
        self.assertIn('top:var(--topbar-h,68px)', self.detail)
        self.assertIn('syncTopbar', self.detail)
        self.assertNotIn('top:64px', self.detail)
        self.assertNotIn('#0a0910ee', self.detail)
        self.assertIn('scroll-margin-top', self.detail)
    def test_dados_grouped(self):
        for marker in ["grp('Conta')","grp('Modalidades comerciais')",
                       "grp('Limite de TVs mensais ativas')","grp('Dados da revenda')",
                       "grp('Segurança')",'dangerZone','Nova senha (mínimo 12 caracteres)']:
            self.assertIn(marker, self.detail)
    def test_provider_tab_card_and_history_count(self):
        self.assertIn('Como o cliente entra na TV', self.detail)
        self.assertIn('btnLink', self.detail)
        self.assertIn('acontecimento(s) registrado(s)', self.detail)
    def test_provider_page_premium(self):
        for marker in ['class="topbar"','id="backBtn"','Como o cliente entra na TV',
                       'Servidores cadastrados','Migrar listas entre DNS','Adicionar DNS',
                       'Testar conexão','history.back()']:
            self.assertIn(marker, self.provider)
    def test_provider_ids_preserved(self):
        for marker in ['id="aliasForm"','id="codeForm"','id="rows"','id="migrationForm"',
                       'id="migrationOld"','id="migrationNew"','id="dnsForm"','id="testForm"',
                       'id="refreshDnsUsage"','/api/admin/reseller-provider',
                       '/api/admin/dns-migration','/api/admin/provider-test']:
            self.assertIn(marker, self.provider)
