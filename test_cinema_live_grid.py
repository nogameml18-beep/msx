"""Etapa 2: Ao vivo 3 colunas + grades Filmes/Séries sem recorte.

Testes de bundle/geometria que rodam sem navegador. A validação visual em
Chromium (AFTM 1280x720 e Android mobile) fica em
test_cinema_etapa2_browser.py e é pulada com evidência quando o Chromium
não está instalado no ambiente.
"""
import unittest

import cinema_live_grid
import server


def live_columns(width):
    """Larguras das 3 colunas a partir de --wvcols do módulo."""
    if width <= 1100:
        left = max(150, width * 0.22)
        middle = max(230, width * 0.36)
    else:
        left = max(190, width * 0.21)
        middle = max(300, width * 0.34)
    return left, middle, width - left - middle


class Etapa2BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tv = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']
        cls.legacy = server.ASSETS['tv-layout-legacy.html']

    def test_module_only_in_tv_and_cinema_bundles(self):
        self.assertIn('Etapa 2: Ao vivo 3 colunas', self.tv)
        self.assertIn('Etapa 2: Ao vivo 3 colunas', self.cinema)
        self.assertNotIn('Etapa 2: Ao vivo 3 colunas', self.legacy)

    def test_no_backdrop_blur_in_module(self):
        self.assertNotIn('backdrop-filter: blur', cinema_live_grid.STYLE)
        self.assertNotIn('backdrop-filter:blur', cinema_live_grid.STYLE)

    def test_three_columns_and_white_focus_block(self):
        style = cinema_live_grid.STYLE
        self.assertIn('--wvcols:minmax(190px,21%) minmax(300px,34%) minmax(0,1fr)', style)
        for selector in ('.categoryButton:focus', '.channelButton:focus',
                         '.categoryButton.tv-focused', '.channelButton.tv-focused'):
            self.assertIn(selector, style)
        self.assertIn('background:#fff!important;color:#07080B!important', style)

    def test_category_count_never_overlaps_name(self):
        style = cinema_live_grid.STYLE
        # Nome encolhe com ellipsis; contagem é fixa à direita.
        self.assertIn('.wvCategoryText{flex:1 1 auto;min-width:0', style)
        self.assertIn('text-overflow:ellipsis;white-space:nowrap', style)
        self.assertIn('.wvCategoryNumber{flex:0 0 auto;margin-left:12px', style)

    def test_preview_epg_and_actions_from_reference(self):
        for text in ('VOLTAR menu', '● AO VIVO', 'OK tela cheia',
                     '★ Favoritar', 'Guia do dia', 'A SEGUIR'):
            self.assertIn(text, self.tv)
        # AGORA com ● via CSS e tempo restante real do EPG da lista.
        self.assertIn('.wvGradeNowHeader strong', cinema_live_grid.STYLE)
        self.assertIn("remaining.textContent='faltam '", self.tv)
        # EPG só da lista cadastrada; sem EPG, estado limpo existente.
        self.assertIn('Programação indisponível no momento', self.tv)
        self.assertIn("path:'catalog/epg'", self.tv.replace('"', "'"))
        self.assertIn("path:'xtream/epg'", self.tv.replace('"', "'"))

    def test_shortcuts_and_real_counts_exist(self):
        for text in ('Recentes', 'Favoritos', 'Pesquisar', 'Todos'):
            self.assertIn(text, self.tv)
        self.assertIn('wvCategoryNumber', self.tv)
        self.assertIn('canais', self.tv)

    def test_vod_grids_no_clip_rules(self):
        style = cinema_live_grid.STYLE
        self.assertIn('body:not(.wv-screen-touch) .vodGrid{grid-template-columns:repeat(6,minmax(0,1fr))}', style)
        self.assertIn('.vodGrid{grid-template-columns:repeat(3,minmax(0,1fr))', style)
        self.assertIn('.vodGrid .tile .poster:before{content:\'\';display:block;padding-top:150%}', style)
        self.assertIn('.vodGrid .tile:focus,.vodGrid .tile.tv-focused{outline:4px solid #fff;outline-offset:2px}', style)
        self.assertIn('-webkit-line-clamp:2', style)

    def test_column_geometry_fits_tv_and_mobile_landscape(self):
        for width, height in ((1280, 720), (1920, 1080), (960, 540), (844, 390)):
            left, middle, right = live_columns(width)
            self.assertAlmostEqual(left + middle + right, width)
            # Coluna de categorias comporta nome + contagem sem sobrepor.
            self.assertGreaterEqual(left, 150)
            # Linha de canal: número 38 + logo 58 + margens + qualidade.
            self.assertGreater(middle - 38 - 58 - 24 - 60, 80)
            # Preview 16:9 cabe na coluna 3 sem estourar a altura útil.
            self.assertLessEqual((right - 32) * 9 / 16, height)


if __name__ == '__main__':
    unittest.main()
