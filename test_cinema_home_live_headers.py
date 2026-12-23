"""Home sem travar + Ao Vivo mobile premium (videos 2026-12-22).

Prova: retry longo/revalidacao da Home, lane vazia com estado de
carregamento, snapshot vazio nunca warm, capa de serie agrupada com
logo real do grupo, placeholder limpo, fullscreen mobile web sem
PiP, icones no lugar dos botoes textuais, header que sobe no Ao
Vivo mobile e headers de aba estilo referencia.
"""
import unittest

import cinema_home_live_headers
import server
from home_snapshot import HomeCache


class BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tv = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']
        cls.legacy = server.ASSETS['tv-layout-legacy.html']

    def test_module_only_in_tv_and_cinema(self):
        self.assertIn('wvHomeLaneLoading', self.tv)
        self.assertIn('wvHomeLaneLoading', self.cinema)
        self.assertNotIn('wvHomeLaneLoading', self.legacy)
        self.assertNotIn('backdrop-filter', cinema_home_live_headers.STYLE)

    def test_home_retry_long_and_revalidates(self):
        self.assertIn('[600,1100,1800,2800,5000,8000,12000,15000]', self.tv)
        # Esgotado o backoff, lane vazia revalida sem sair da Home.
        self.assertIn('if(currentRequest()&&!displayed[kind].length)shelf(kind,0)',
                      self.tv)
        # Resposta vazia sem refreshing nao encerra a lane.
        self.assertIn('else if(!displayed[kind].length){openingReady[kind]=true;'
                      'pickOpening();retry()}', self.tv)
        # pending resetado mesmo se a epoca mudou no meio do voo.
        self.assertIn('pending[kind]=false;if(!currentRequest())return;', self.tv)

    def test_home_empty_lane_shows_loading_not_hidden(self):
        self.assertIn("lane.hidden=false;", self.tv)
        self.assertIn("'Carregando '+(title||'conteúdos')+'…'", self.tv)
        self.assertNotIn('if(premium&&!rows.length){lane.hidden=true', self.tv)

    def test_covers_fast_and_placeholder_clean(self):
        style = cinema_home_live_headers.STYLE
        self.assertIn('#catalog .wvCoverPlaceholder', style)
        self.assertIn('font-size:13px', style)
        self.assertIn("img.decoding='async'", self.tv)
        self.assertIn('eager:state.priority&&n<6', self.tv)

    def test_mobile_fullscreen_web_no_pip(self):
        # Expandir no mobile usa o player web (mesmo #video, sem
        # rebuffer do handoff nativo); TV mantem promote() normal.
        self.assertIn("promote(typeof wvIsMobile==='function'&&wvIsMobile())",
                      self.tv)
        # Sem botao flutuante Tela cheia: expandir e o icone do preview.
        self.assertNotIn('wvMobileLiveFull', self.tv.split(
            'actions.hidden=true')[1][:200])
        self.assertIn('disablepictureinpicture', self.tv)
        runtime = cinema_home_live_headers.RUNTIME
        self.assertIn('requestFullscreen', runtime)
        self.assertIn("orientation.lock('landscape')", runtime)
        self.assertIn('wvMobileEnterFull', self.tv)
        self.assertIn('wvMobileExitFull', self.tv)
        # EPG dentro do elemento fullscreen.
        self.assertIn("(playing?$('play'):document.body).appendChild(panel)",
                      self.tv)

    def test_text_buttons_become_icons(self):
        runtime = cinema_home_live_headers.RUNTIME
        # So Buscar vira icone: Favoritar/Guia/Tela cheia flutuantes
        # sairam do layout principal de canais.
        self.assertIn('Pesquisar canais', runtime)
        for label in ('Favoritar canal', 'Guia do dia'):
            self.assertNotIn(label, runtime)
        self.assertIn('wvIconBtn', runtime)
        # VOLTAR menu some no mobile; retorno por gesto/botao/nav.
        self.assertIn("b.style.display='none'", runtime)
        self.assertIn('wvLiveHeaderPeek', runtime)
        style = cinema_home_live_headers.STYLE
        self.assertIn('translateY(-110%)', style)
        self.assertIn('.wvLiveControlLabel{display:none}', style)

    def test_tab_headers_reference_style(self):
        style = cinema_home_live_headers.STYLE
        self.assertIn('.wvLivePhoneFilters button:first-child', style)
        self.assertIn('.vodHeader h1{font-size:26px', style)
        self.assertIn('wvTabSearchIcon', cinema_home_live_headers.RUNTIME)
        # Contagem real existente continua sendo a fonte.
        self.assertIn('categoryTrigger.textContent=catTitle.textContent', self.tv)


class HomeCacheEmptyTests(unittest.TestCase):
    def test_empty_result_never_warm(self):
        cache = HomeCache()
        key = ('owner', 'rev1', 'm3u', 'series')
        rows, state, refreshing = cache.request(key, lambda: ([], None), wait=2)
        self.assertEqual(rows, [])
        self.assertNotEqual(state, 'warm')
        # Proximo pedido recalcula (nao serve vazio por 20 min).
        good = [{'kind': 'series', 'name': 'Serie Real', 'id': 1,
                 'logo': 'https://image.tmdb.org/t/p/w500/a.jpg'}]
        cache.failed.clear()
        rows, state, refreshing = cache.request(key, lambda: (good, None), wait=2)
        self.assertEqual([r['name'] for r in rows], ['Serie Real'])


class SeriesPosterFallbackTests(unittest.TestCase):
    def test_grouped_series_episode_still_is_not_poster(self):
        # Pedido posterior do usuario (capas diferentes/stills): logo
        # distinto por episodio e still de episodio, nao capa do grupo.
        # Sem capa real repetida/explicita, o poster nasce vazio para o
        # complemento TMDB/placeholder limpo, nunca still cortado.
        import io
        import tempfile
        from pathlib import Path
        from catalog_store import CatalogStore
        with tempfile.TemporaryDirectory() as tmp:
            store = CatalogStore(Path(tmp) / 'cat.sqlite')
            text = ('#EXTM3U\n'
                    '#EXTINF:-1 group-title="Series" '
                    'tvg-logo="https://art.example.org/ep1.jpg",Show S01E01\n'
                    'https://example.invalid/series/show/1.mp4\n'
                    '#EXTINF:-1 group-title="Series" '
                    'tvg-logo="https://art.example.org/ep2.jpg",Show S01E02\n'
                    'https://example.invalid/series/show/2.mp4\n')
            result = store.import_stream('device', io.BytesIO(text.encode()))
            page = store.page('device', kind='series', group_series=True,
                              include_relay_art=True,
                              version=result['version'])
            self.assertEqual(len(page['items']), 1)
            self.assertEqual(page['items'][0].get('_relay_logo'), '')


if __name__ == '__main__':
    unittest.main()
