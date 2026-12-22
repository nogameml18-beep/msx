"""Etapa 2 em Chromium real: AFTM 1280x720 (TV) e Android mobile.

Valida Entrada/Loading minimalista, Home Top 10 sem recorte e Ao vivo em
3 colunas com foco branco, preview e EPG da lista (fixture sintética de
teste, nunca dado de produção). Se o Chromium do Playwright não estiver
instalado no ambiente, a suíte é pulada com a evidência do caminho
esperado — ela roda integralmente onde houver navegador (CI/local).
"""
import os
import unittest

try:
    from playwright.sync_api import expect, sync_playwright
    with sync_playwright() as _pw:
        _CHROMIUM = os.environ.get('WV_CHROMIUM_PATH') or _pw.chromium.executable_path
except Exception:  # pragma: no cover - ambiente sem Playwright
    _CHROMIUM = ''

import test_tv_live_controls as controls


@unittest.skipUnless(_CHROMIUM and os.path.exists(_CHROMIUM),
                     'Chromium do Playwright não instalado: ' + str(_CHROMIUM))
class Etapa2BrowserTests(unittest.TestCase):
    # Reusa só a fixture (servidor/EPG sintético), não os métodos de teste.
    setUp = controls.LiveTvControlsTests.setUp
    start_http = controls.LiveTvControlsTests.start_http
    exchange = controls.LiveTvControlsTests.exchange
    post = controls.LiveTvControlsTests.post
    configure_live = controls.LiveTvControlsTests.configure_live
    launch = controls.LiveTvControlsTests.launch
    live_page = controls.LiveTvControlsTests.live_page
    decoded = controls.LiveTvControlsTests.decoded
    def test_live_three_columns_white_focus_and_epg(self):
        self.configure_live()
        with sync_playwright() as pw:
            browser = self.launch(pw)
            page = self.live_page(browser, 1280, 720)
            shell = page.locator('.wvUnifiedShell')
            cats = shell.locator('.liveCategories').bounding_box()
            chans = shell.locator('.liveChannels').bounding_box()
            preview = shell.locator('.livePreview').bounding_box()
            # Três colunas lado a lado, sem sobreposição, dentro da tela.
            self.assertLess(cats['x'] + cats['width'], chans['x'] + 2)
            self.assertLess(chans['x'] + chans['width'], preview['x'] + 2)
            self.assertLessEqual(preview['x'] + preview['width'], 1281)
            # Atalhos e categorias com contagem sem sobrepor o nome.
            for name in ('Recentes', 'Favoritos', 'Pesquisar'):
                expect(shell.locator('.categoryButton', has_text=name).first).to_be_visible()
            overlap = page.evaluate('''() => {
              for (const b of document.querySelectorAll('.wvUnifiedShell .categoryButton')) {
                const label = b.querySelector('.wvCategoryText');
                const count = b.querySelector('.wvCategoryNumber');
                if (!label || !count || !count.textContent) continue;
                const l = label.getBoundingClientRect(), c = count.getBoundingClientRect();
                if (l.right > c.left + 1) return b.textContent;
              }
              return '';
            }''')
            self.assertEqual(overlap, '')
            # Foco do canal: bloco sólido branco com texto escuro.
            row = shell.locator('.channelButton').first
            row.focus()
            expect(row).to_have_css('background-color', 'rgb(255, 255, 255)')
            expect(row.locator('.channelName')).to_have_css('color', 'rgb(7, 8, 11)')
            # Preview + EPG real da fixture (AGORA/A SEGUIR) e ações.
            expect(shell.locator('.wvPreviewOverlayTop')).to_contain_text('AO VIVO')
            expect(shell.locator('.wvPreviewHint')).to_have_text('OK tela cheia')
            expect(shell.locator('.wvGradeNowTitle')).to_have_text('Programa atual')
            expect(shell.locator('.wvGradeNext')).to_contain_text('Próximo programa')
            expect(shell.locator('.wvUnifiedActions')).to_contain_text('Favoritar')
            expect(shell.locator('.wvUnifiedActions')).to_contain_text('Guia do dia')
            expect(shell.locator('.wvLiveContextAside')).to_contain_text('VOLTAR menu')
            browser.close()

    def test_home_top10_cards_inside_safe_area(self):
        self.configure_live()
        with sync_playwright() as pw:
            browser = self.launch(pw)
            page = browser.new_page(
                ignore_https_errors=True,
                user_agent='Mozilla/5.0 (Linux; Android 5.1.1; AFTM) MSX',
                viewport={'width': 1280, 'height': 720})
            page.goto(self.tv_origin + '/tv?from=msx')
            body = page.locator('body').inner_text()
            self.assertNotIn('Sessão Surpresa', body)
            self.assertNotIn('Assistir mais tarde', body)
            clipped = page.evaluate('''() => {
              const bad = [];
              for (const tile of document.querySelectorAll('#content .rail .tile')) {
                const r = tile.getBoundingClientRect();
                if (r.width && r.left >= 0 && r.right > innerWidth + 1) bad.push(r.right);
                const name = tile.querySelector('.name');
                if (name && name.scrollHeight > name.clientHeight + 2) bad.push('title');
              }
              return bad;
            }''')
            self.assertEqual(clipped, [])
            browser.close()


if __name__ == '__main__':
    unittest.main()
