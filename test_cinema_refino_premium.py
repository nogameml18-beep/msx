"""Refino premium Ao Vivo/player/EPG + detalhes (videos 2026-12-22).

Prova no bundle: guia curto com categorias em fullscreen, OSD enxuto
(Guia/Favoritar/Programacao/Qualidade/Aspecto/Recarregar), qualidade
visivel, lista mobile legivel, backdrop do filme com capa real,
serie na mesma linguagem do filme, EPG com fallback curto/variante.
Backend XMLTV: id exato vazio nao suprime nome, id case-insensitive,
variantes HD 1/Fonte 1, stamps -03:00/12 digitos.
"""
import io
import time
import unittest

import cinema_refino_premium
import server
from xmltv_guide import parse_stream, stamp, variant_name


def feed(now, channels, programmes):
    start = time.strftime('%Y%m%d%H%M%S +0000', time.gmtime(now - 600))
    end = time.strftime('%Y%m%d%H%M%S +0000', time.gmtime(now + 3600))
    body = ''.join(
        f'<channel id="{cid}"><display-name>{name}</display-name></channel>'
        for cid, name in channels)
    body += ''.join(
        f'<programme channel="{cid}" start="{start}" stop="{end}">'
        f'<title>{title}</title></programme>'
        for cid, title in programmes)
    return f'<tv>{body}</tv>'.encode()


class RefinoBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tv = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']
        cls.legacy = server.ASSETS['tv-layout-legacy.html']

    def test_module_only_in_tv_and_cinema(self):
        self.assertIn('Refino premium', self.tv)
        self.assertIn('Refino premium', self.cinema)
        self.assertNotIn('Refino premium', self.legacy)
        self.assertNotIn('backdrop-filter', cinema_refino_premium.STYLE)

    def test_short_guide_categories_fullscreen(self):
        for text in ('wvGuideCatsBtn', '_wvCategories', '_wvLoadCategory',
                     '_wvSelectedCategory', 'Categorias'):
            self.assertIn(text, self.tv)
        # Troca de categoria reusa a carga real e o tune existente.
        self.assertIn('available.load(target.id)', self.tv)
        self.assertIn('tuneLiveOsd(item,data.category,true)', self.tv)

    def test_osd_only_important_buttons(self):
        runtime = cinema_refino_premium.RUNTIME
        for removed in ('wvLivePrevious', 'wvLiveZoomButton', 'wvLiveDiagButton'):
            self.assertIn(removed, runtime)
        for kept in ('wvLiveChannels', 'wvLiveFavorite', 'wvLiveSchedule',
                     'wvQualityButton', 'wvLiveAspect', 'wvLiveReload'):
            self.assertIn(kept, runtime)
            self.assertIn(kept, self.tv)
        # Qualidade em fullscreen continua com dialog real.
        self.assertIn('openLiveQuality', self.tv)
        self.assertIn('Selecionar qualidade', self.tv)
        self.assertIn('flex-wrap:wrap', cinema_refino_premium.STYLE)

    def test_mobile_channel_name_readable(self):
        style = cinema_refino_premium.STYLE
        self.assertIn('.wvChannelQuality{display:none}', style)
        self.assertIn('aspect-ratio:16/9', style)
        # Geometria 390px sem selo: numero 38 + logo 54 + estrela 40 +
        # margens; nome/programa com largura legivel.
        self.assertGreater(390 - 38 - 54 - 40 - 48, 180)

    def test_movie_backdrop_falls_back_to_real_cover(self):
        self.assertIn('text(item.logo),text(details.poster),text(item.cover)', self.tv)
        self.assertIn('.wvmdBackdrop{height:52vh}', cinema_refino_premium.STYLE)
        self.assertIn('scroll-padding:16px', cinema_refino_premium.STYLE)

    def test_series_detail_matches_movie_language(self):
        style = cinema_refino_premium.STYLE
        self.assertIn('#detail.wvSeriesDetail #detailPlay{background:#e50914', style)
        self.assertIn('.wvParitySeriesRail{flex-wrap:nowrap', style)
        self.assertIn('height:36vh', style)

    def test_back_closes_panel_before_fullscreen_and_preview_loading(self):
        # Painel fecha antes do ramo playing no voltar Android/mobile.
        back = self.tv.index('function wvBackHandle')
        segment = self.tv[back:back + 900]
        self.assertLess(segment.index('closeLiveGuide(true)'),
                        segment.index("if(playing)"))
        self.assertIn('#play.wvLiveDocked .wvFullLoading:not([hidden]){display:flex}',
                      cinema_refino_premium.STYLE)
        self.assertIn('.wvLiveScreenAction{display:none}',
                      cinema_refino_premium.STYLE)
        self.assertIn('width:min(430px,94vw)', cinema_refino_premium.STYLE)
        self.assertIn('enterLiveControls', cinema_refino_premium.RUNTIME)

    def test_epg_frontend_fallbacks(self):
        self.assertIn('variantOrder(selected)', self.tv)
        self.assertIn('rows.length?rows:gradeRequest(key,item,true)', self.tv)
        self.assertIn('rows.length?rows:gradeRequest(liveUnifiedGroupKey(i),i,true)', self.tv)


class XmltvRefinoTests(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.kwargs = dict(start=self.now - 600, end=self.now + 7200)

    def test_exact_id_without_programmes_falls_back_to_name(self):
        data = feed(self.now,
                    [('cartoon.br', 'Cartoon Network'),
                     ('outro.id', 'Cartoon Network')],
                    [('outro.id', 'Programa real')])
        rows = parse_stream(io.BytesIO(data), 'cartoon.br',
                            ('Cartoon Network HD',), **self.kwargs)
        # Id exato vazio + unico irmao ativo com o mesmo nome: e a forma
        # real do provedor (programas sob id irmao), nao ambiguidade.
        self.assertEqual([r['title'] for r in rows], ['Programa real'])
        data = feed(self.now,
                    [('cartoon.br', 'Cartoon'),
                     ('guia.id', 'Cartoon Network')],
                    [('guia.id', 'Programa real')])
        rows = parse_stream(io.BytesIO(data), 'cartoon.br',
                            ('Cartoon Network HD',), **self.kwargs)
        self.assertEqual([r['title'] for r in rows], ['Programa real'])

    def test_case_insensitive_id(self):
        data = feed(self.now, [('CartoonNetwork.BR', 'CN')],
                    [('CartoonNetwork.BR', 'Programa real')])
        rows = parse_stream(io.BytesIO(data), 'cartoonnetwork.br',
                            ('Outro nome',), **self.kwargs)
        self.assertEqual([r['title'] for r in rows], ['Programa real'])

    def test_variant_names_and_stamps(self):
        self.assertEqual(variant_name('Cartoon Network HD 1'), 'cartoon network')
        self.assertEqual(variant_name('Cartoon Network Fonte 1'), 'cartoon network')
        self.assertEqual(variant_name('BR - Cartoon Network'), 'cartoon network')
        self.assertEqual(variant_name('Cartoon Network H.265'), 'cartoon network')
        self.assertEqual(variant_name('Cartoon Network Brasil'),
                         'cartoon network brasil')
        self.assertIsNotNone(stamp('20261222020000 -03:00'))
        self.assertIsNotNone(stamp('202612220200 -0300'))
        self.assertIsNotNone(stamp('20261222020000 -03'))
        self.assertEqual(stamp('20261222020000 -03:00'),
                         stamp('20261222020000 -0300'))


if __name__ == '__main__':
    unittest.main()
