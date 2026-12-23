"""Exercise Configurações (provider code + DNS), SPA history and button audit.

Runs the real panel shell in Chromium against a stateful mock of the
GET/POST /api/admin/settings contract plus the usual panel APIs.
"""
import copy
import json
import os
import time
import unittest
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from admin_v2_page import render

NOW = int(time.time())
DEVICES = [
    dict(code='aaaaaaaaaa', name='Cliente ativo', mac='02:00:00:00:00:01',
         expires=NOW + 400000, platform='android_tv', last_seen_at=NOW - 60,
         whatsapp_draft=dict(message='Olá', url='')),
    dict(code='bbbbbbbbbb', name='Cliente pendente', mac='02:00:00:00:00:02', expires=0),
]


def settings_payload(role):
    own = dict(
        role=role,
        group_id=None if role == 'admin' else 2,
        code='ADMIN1' if role == 'admin' else 'MINHA1',
        alias='WhoVision' if role == 'admin' else 'Minha TV',
        aliases=['WhoVision'] if role == 'admin' else ['Minha TV', 'mtv'],
        servers=[
            dict(id=1, url='http://dns1.example:8080', label='Principal', position=0, enabled=True),
            dict(id=2, url='http://dns2.example:8080', label='Secundário', position=1, enabled=True),
        ],
        code_changed_at=NOW - 86400,
        next_code_change_at=None if role == 'admin' else NOW + 864000,
        can_change_code=role == 'admin',
    )
    if role == 'admin':
        own['resellers'] = [
            dict(group_id=5, name='Revenda Alfa', code='ALFA10', alias='Alfa',
                 aliases=['Alfa'],
                 servers=[dict(id=11, url='http://alfa.example:8080', label='Alfa DNS',
                               position=0, enabled=True)],
                 code_changed_at=NOW - 3600, next_code_change_at=NOW + 864000,
                 can_change_code=False),
            dict(group_id=6, name='Revenda Beta', code='BETA20', alias='',
                 aliases=[], servers=[],
                 code_changed_at=None, next_code_change_at=None,
                 can_change_code=True),
        ]
    return own


class PanelMock:
    """Stateful mock: settings POSTs mutate and return the updated config."""

    def __init__(self, role='reseller', empty_servers=False, settings_error=False):
        self.role = role
        self.settings = settings_payload(role)
        if empty_servers:
            self.settings['servers'] = []
        self.settings_error = settings_error
        self.posts = []          # (path, payload) for every POST
        self.settings_posts = []

    def _target(self, payload):
        group_id = payload.get('group_id')
        for reseller in self.settings.get('resellers', []):
            if group_id is not None and reseller['group_id'] == group_id:
                return reseller
        return self.settings

    def apply_settings(self, payload):
        cfg = self._target(payload)
        action = payload.get('action')
        servers = cfg.setdefault('servers', [])
        if action == 'add':
            servers.append(dict(id=max([s['id'] for s in servers], default=0) + 1,
                                url=payload['url'], label=payload.get('label', ''),
                                position=len(servers), enabled=True))
        elif action == 'edit':
            for s in servers:
                if s['id'] == payload['id']:
                    s['url'], s['label'] = payload['url'], payload.get('label', '')
        elif action == 'toggle':
            for s in servers:
                if s['id'] == payload['id']:
                    s['enabled'] = not s['enabled']
        elif action == 'remove':
            cfg['servers'] = [s for s in servers if s['id'] != payload['id']]
        elif action == 'move':
            ordered = sorted(servers, key=lambda s: s['position'])
            idx = [s['id'] for s in ordered].index(payload['id'])
            swap = idx - 1 if payload['direction'] == 'up' else idx + 1
            ordered[idx], ordered[swap] = ordered[swap], ordered[idx]
            for position, s in enumerate(ordered):
                s['position'] = position
        elif action == 'alias':
            cfg['alias'] = payload.get('alias', '')
        elif action == 'code':
            cfg['code'] = payload['code']
            cfg['code_changed_at'] = NOW
            cfg['can_change_code'] = False
            cfg['next_code_change_at'] = NOW + 2592000
        else:  # pragma: no cover - guards the contract in the test itself
            raise AssertionError('ação inesperada: %r' % (payload,))
        return copy.deepcopy(self.settings)

    def serve(self, route):
        request = route.request
        path = urlsplit(request.url).path
        if request.method == 'POST':
            payload = json.loads(request.post_data or '{}')
            self.posts.append((path, payload))
            if path == '/api/admin/settings':
                self.settings_posts.append(payload)
                return route.fulfill(json=self.apply_settings(payload))
            return route.fulfill(json={})
        if path.startswith('/admin'):
            return route.fulfill(content_type='text/html', body=render())
        if path == '/api/admin/settings' and self.settings_error:
            return route.fulfill(status=500, json=dict(error='Falha simulada ao carregar.'))
        return route.fulfill(json={
            '/api/admin/account': dict(role=self.role, email='operador@example.test',
                                       monthly_enabled=True,
                                       group_id=None if self.role == 'admin' else 2),
            '/api/admin/devices': DEVICES,
            '/api/admin/client-groups': [],
            '/api/admin/dashboard/summary': dict(credits=7),
            '/api/admin/credits': dict(network=[], wallets=[], monthly_enabled=True),
            '/api/admin/credits/history': dict(count=0, rows=[], page=1, pages=1),
            '/api/admin/settings': copy.deepcopy(self.settings),
        }.get(path, {}))


def open_page(browser, mock, url='/admin', width=1280, height=800):
    page = browser.new_page(viewport={'width': width, 'height': height},
                            has_touch=width <= 700)
    page.errors = []
    page.on('pageerror', lambda e: page.errors.append(str(e)))
    page.add_init_script(
        "window.__copied='';"
        "Object.defineProperty(navigator,'clipboard',"
        "{value:{writeText:t=>{window.__copied=t;return Promise.resolve()}}});")
    page.route('http://whovision.invalid/**', mock.serve)
    page.goto('http://whovision.invalid' + url)
    expect(page.locator('#app')).to_be_visible()
    return page


DEAD_BUTTONS_JS = """() => [...document.querySelectorAll('button')]
  .filter(b => b.getClientRects().length && getComputedStyle(b).visibility !== 'hidden')
  .filter(b => {
    const d = b.dataset;
    const delegated = d.nav || d.filter || d.clientAction || d.finance ||
      d.settingsAction || d.recent || d.move || d.delegate ||
      d.historyPage || d.clientPage;
    return !(delegated || b.id || b.onclick || b.type === 'submit' || b.closest('form'));
  })
  .map(b => b.textContent.trim())"""


class AdminPainelSettingsUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._pw = sync_playwright().start()
        cls.browser = cls._pw.chromium.launch(
            executable_path=os.getenv('WV_CHROMIUM_PATH') or None)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pw.stop()

    def test_reseller_blocked_code_and_full_dns_crud(self):
        mock = PanelMock('reseller')
        page = open_page(self.browser, mock, '/admin/settings')
        expect(page.locator('#page h1')).to_have_text('Configurações')
        expect(page.locator('[data-nav=settings]')).to_have_attribute('aria-current', 'page')
        expect(page.locator('#providerCode')).to_have_text('MINHA1')
        expect(page.locator('#settingsBody')).to_contain_text('Alias: Minha TV')
        expect(page.locator('#settingsBody')).to_contain_text('mtv')
        expect(page.locator('#settingsBody')).to_contain_text('Última alteração do código')
        expect(page.locator('#settingsBody')).to_contain_text('Próxima janela de troca')
        # Blocked window: input + button disabled, with the reason on screen.
        expect(page.locator('#codeChange')).to_be_disabled()
        expect(page.locator('#settingsNewCode')).to_be_disabled()
        expect(page.locator('#settingsBody')).to_contain_text('Troca bloqueada no momento')
        expect(page.locator('#settingsBody')).to_contain_text('Você poderá trocar novamente em')
        # How the client connects: code + user + password, with the real code.
        for text in ('Como o cliente conecta', 'Código do provedor', 'MINHA1', 'Usuário', 'Senha'):
            expect(page.locator('#settingsBody')).to_contain_text(text)
        page.get_by_role('button', name='Copiar código').click()
        self.assertEqual(page.evaluate('window.__copied'), 'MINHA1')
        self.assertEqual(mock.posts, [], 'ler/copiar não pode gravar nada')

        # Add (bare host is normalised to an http URL before posting).
        page.locator('#newServerLabel').fill('Reserva')
        page.locator('#newServerUrl').fill('dns3.example:8080')
        page.locator('#addServer').click()
        expect(page.locator('.serverRow')).to_have_count(3)
        expect(page.locator('#settingsBody')).to_contain_text('http://dns3.example:8080')

        # Edit the first server through the modal.
        page.locator('.serverRow').first.get_by_role('button', name='Editar').click()
        page.locator('#editServerLabel').fill('Principal 2')
        page.locator('#operationSubmit').click()
        expect(page.locator('.serverRow').first).to_contain_text('Principal 2')

        # Toggle it off.
        page.locator('.serverRow').first.get_by_role('button', name='Desativar').click()
        expect(page.locator('.serverRow').first).to_contain_text('Desativado')
        expect(page.locator('#settingsBody')).to_contain_text('3 cadastrados · 2 ativos')

        # Move down, then back up: order on screen follows the API result.
        page.locator('.serverRow').first.get_by_role('button', name='Descer Principal 2').click()
        expect(page.locator('.serverRow').first).to_contain_text('Secundário')
        page.locator('.serverRow').nth(1).get_by_role('button', name='Subir Principal 2').click()
        expect(page.locator('.serverRow').first).to_contain_text('Principal 2')
        expect(page.locator('.serverRow').first.get_by_role('button', name='Subir Principal 2')).to_be_disabled()
        expect(page.locator('.serverRow').last.get_by_role('button', name='Descer Reserva')).to_be_disabled()

        # Remove needs confirmation in the modal.
        page.locator('.serverRow').last.get_by_role('button', name='Remover').click()
        expect(page.locator('#operation')).to_contain_text('Reserva')
        page.locator('#operationSubmit').click()
        expect(page.locator('.serverRow')).to_have_count(2)

        # Alias save.
        page.locator('#settingsAlias').fill('Nova Marca')
        page.locator('#aliasSave').click()
        expect(page.locator('#settingsBody')).to_contain_text('Alias: Nova Marca')

        self.assertEqual([p['action'] for p in mock.settings_posts],
                         ['add', 'edit', 'toggle', 'move', 'move', 'remove', 'alias'])
        self.assertEqual(mock.settings_posts[0],
                         dict(action='add', label='Reserva', url='http://dns3.example:8080'))
        self.assertEqual(mock.settings_posts[1]['id'], 1)
        self.assertEqual(mock.settings_posts[3], dict(action='move', id=1, direction='down'))
        self.assertEqual(mock.settings_posts[4], dict(action='move', id=1, direction='up'))
        self.assertEqual(mock.settings_posts[6], dict(action='alias', alias='Nova Marca'))
        self.assertTrue(all('group_id' not in p for p in mock.settings_posts),
                        'revendedor altera a própria configuração sem group_id')
        self.assertEqual(page.errors, [])
        page.close()

    def test_admin_picks_reseller_and_changes_any_code(self):
        mock = PanelMock('admin')
        page = open_page(self.browser, mock, '/admin/settings')
        expect(page.locator('#providerCode')).to_have_text('ADMIN1')
        expect(page.locator('#codeChange')).to_be_enabled()
        page.locator('#settingsOwner').select_option('5')
        expect(page.locator('#providerCode')).to_have_text('ALFA10')
        expect(page.locator('#settingsBody')).to_contain_text('Alfa DNS')
        # Reseller window is blocked, but the admin can change it anyway.
        expect(page.locator('#settingsBody')).to_contain_text('Como administrador')
        expect(page.locator('#codeChange')).to_be_enabled()
        page.locator('#settingsNewCode').fill('NOVO99')
        page.locator('#codeChange').click()
        expect(page.locator('#operation')).to_contain_text('NOVO99')
        page.locator('#operationSubmit').click()
        expect(page.locator('#providerCode')).to_have_text('NOVO99')
        # DNS writes for the selected reseller carry its group_id.
        page.locator('#newServerLabel').fill('Alfa reserva')
        page.locator('#newServerUrl').fill('http://alfa2.example:8080')
        page.locator('#addServer').click()
        expect(page.locator('.serverRow')).to_have_count(2)
        self.assertEqual(mock.settings_posts[0],
                         dict(action='code', code='NOVO99', group_id=5))
        self.assertEqual(mock.settings_posts[1]['group_id'], 5)
        # Back to the admin's own config; Beta shows the clean empty state.
        page.locator('#settingsOwner').select_option('')
        expect(page.locator('#providerCode')).to_have_text('ADMIN1')
        page.locator('#settingsOwner').select_option('6')
        expect(page.locator('#settingsBody')).to_contain_text('Nenhum servidor DNS cadastrado')
        expect(page.locator('#settingsBody')).to_contain_text('Nunca alterado')
        self.assertEqual(page.errors, [])
        page.close()

    def test_settings_error_retry_and_empty_state(self):
        mock = PanelMock('reseller', empty_servers=True, settings_error=True)
        page = open_page(self.browser, mock, '/admin/settings')
        expect(page.locator('#settingsBody')).to_contain_text('Falha simulada ao carregar.')
        mock.settings_error = False
        page.locator('#settingsRetry').click()
        expect(page.locator('#providerCode')).to_have_text('MINHA1')
        expect(page.locator('#settingsBody')).to_contain_text('Nenhum servidor DNS cadastrado')
        expect(page.locator('#settingsBody')).to_contain_text('0 cadastrados · 0 ativos')
        self.assertEqual(page.errors, [])
        page.close()

    def test_history_push_pop_deep_links_and_home_guard(self):
        mock = PanelMock('admin')
        page = open_page(self.browser, mock, '/admin')
        expect(page.locator('#page h1')).to_have_text('Início')
        # First "back" on home stays in the panel (no exit, no logout).
        page.go_back()
        expect(page.locator('#page h1')).to_have_text('Início')
        expect(page.locator('#app')).to_be_visible()
        expect(page.locator('#login')).to_be_hidden()
        self.assertEqual(mock.posts, [])

        page.locator('[data-nav=clients]').click()
        expect(page.locator('#page h1')).to_have_text('Clientes')
        self.assertIn('view=clients', page.url)
        page.locator('[data-client-action=detail]').first.click()
        expect(page.locator('#page h1')).to_have_text('Cliente ativo')
        self.assertIn('client=aaaaaaaaaa', page.url)
        page.go_back()
        expect(page.locator('#page h1')).to_have_text('Clientes')
        page.go_forward()
        expect(page.locator('#page h1')).to_have_text('Cliente ativo')
        page.locator('#detailBack').click()
        expect(page.locator('#page h1')).to_have_text('Clientes')

        page.locator('[data-nav=settings]').click()
        expect(page.locator('#page h1')).to_have_text('Configurações')
        self.assertTrue(page.url.endswith('/admin/settings'), page.url)
        page.go_back()
        expect(page.locator('#page h1')).to_have_text('Clientes')
        page.go_forward()
        expect(page.locator('#page h1')).to_have_text('Configurações')
        page.reload()  # refresh keeps the tab
        expect(page.locator('#page h1')).to_have_text('Configurações')
        page.close()

        # Deep links land on the right tab, including legacy routes.
        for url, title in [('/admin/settings', 'Configurações'),
                           ('/admin/monthly', 'Ativação mensal'),
                           ('/admin/resellers', 'Revendas'),
                           ('/admin/credits', 'Revendas'),
                           ('/admin?view=clients', 'Clientes'),
                           ('/admin?view=clients&client=aaaaaaaaaa', 'Cliente ativo')]:
            with self.subTest(url=url):
                deep = open_page(self.browser, PanelMock('admin'), url)
                expect(deep.locator('#page h1')).to_have_text(title)
                if url == '/admin/credits':
                    expect(deep.locator('#historyPeriod')).to_be_visible()
                if url == '/admin/resellers':
                    expect(deep.locator('#newReseller')).to_be_visible()
                # Back from a deep link returns home instead of leaving.
                deep.go_back()
                expect(deep.locator('#page h1')).to_have_text('Início')
                self.assertEqual(deep.errors, [])
                deep.close()

    def test_five_tabs_no_dead_buttons_no_overflow(self):
        for role, width, height in (('admin', 320, 640), ('reseller', 390, 844),
                                    ('admin', 1280, 800)):
            with self.subTest(role=role, width=width):
                mock = PanelMock(role)
                page = open_page(self.browser, mock, '/admin', width, height)
                expect(page.locator('#nav button')).to_have_count(5)
                for button in page.locator('#nav button').all():
                    self.assertGreaterEqual(button.bounding_box()['height'], 44)
                settings_nav = page.locator('[data-nav=settings]')
                if width <= 700:
                    expect(settings_nav.locator('.navShort')).to_be_visible()
                    expect(settings_nav.locator('.navShort')).to_have_text('Ajustes')
                    expect(settings_nav.locator('.navFull')).to_be_hidden()
                    nav = page.locator('#nav').bounding_box()
                    self.assertAlmostEqual(nav['y'] + nav['height'], height, delta=1)
                else:
                    expect(settings_nav.locator('.navFull')).to_be_visible()
                    expect(settings_nav.locator('.navFull')).to_have_text('Configurações')
                for tab in ('home', 'clients', 'activate', 'resellers', 'settings'):
                    page.locator('[data-nav=%s]' % tab).click()
                    if tab == 'settings':
                        expect(page.locator('#providerCode')).to_be_visible()
                    self.assertTrue(
                        page.evaluate('document.documentElement.scrollWidth <= innerWidth'),
                        'overflow em %s %spx' % (tab, width))
                    self.assertEqual(page.evaluate(DEAD_BUTTONS_JS), [],
                                     'botão sem handler em %s' % tab)
                self.assertEqual(page.errors, [])
                page.close()


if __name__ == '__main__':
    unittest.main()
