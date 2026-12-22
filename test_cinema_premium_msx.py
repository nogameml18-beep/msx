"""Premium MSX/TV: Top 10 número vazado, detalhes sem sobreposição/flash,
placeholder premium com título real preservado (sem navegador)."""
import os
import unittest

os.environ.setdefault('WV_DB', '/tmp/wv-cinema-premium-test.sqlite3')


class PremiumBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.tv = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']
        cls.legacy = server.ASSETS['tv-layout-legacy.html']

    def test_top10_outline_number_beside_poster(self):
        from cinema_top10_home import STYLE
        # Número grande vazado à esquerda, pôster 74% à direita: o tile
        # mantém --wvCardW, então a geometria inteira não muda.
        self.assertIn('-webkit-text-stroke:3px rgba(255,255,255,.55)', STYLE)
        self.assertIn('width:74%!important;margin:0 0 0 26%', STYLE)
        self.assertIn("el('span','rank',String(rank))", self.tv)
        self.assertNotIn("'TOP '+rank", self.tv)
        # Home continua só Top 10, sem canais ao vivo nem categorias.
        self.assertIn("'Top 10 Filmes'", self.tv)
        self.assertIn("'Top 10 Séries'", self.tv)

    def test_series_details_no_overlap_no_flash(self):
        # Sinopse em área reservada, ações com gap e backdrop pré-carregado
        # (só troca ao carregar: sem flash azul/cinza nem texto residual).
        self.assertIn('.wvMsxSeriesTrack #detailSynopsis{width:54vw', self.cinema)
        self.assertIn('line-height:1.5;max-height:4.5em', self.cinema)
        self.assertIn('preload.onload=function()', self.cinema)
        self.assertIn('s._wvBackdrop===backdrop', self.cinema)
        self.assertIn('background-color:#07080B', self.cinema)

    def test_placeholder_uses_brand_without_losing_real_title(self):
        # Cartaz vazio usa marca, não iniciais falsas; o título permanece no card.
        self.assertIn('wvSeriesCoverTitle', self.cinema)
        self.assertIn("wvSeriesTitle(row.name)", self.cinema)
        self.assertIn("function wvMarkMissingCover(placeholder)", self.tv)
        self.assertIn("el('span','wvMissingBrand','Who')", self.tv)
        self.assertIn("el('b','','Vision')", self.tv)

    def test_related_and_cast_legible_white_focus(self):
        self.assertIn('.wvSeriesRelated .wvSeriesName{box-sizing:border-box', self.cinema)
        self.assertIn('-webkit-line-clamp:2', self.cinema)
        self.assertIn('outline:4px solid #fff!important', self.cinema)
        # Paridade Android /tv: Mais em com foco branco e título 2 linhas.
        self.assertIn('.wvParitySeriesPick:focus{outline:4px solid #fff', self.tv)

    def test_movie_details_dark_backdrop_and_actions(self):
        self.assertIn('.wvmd .wvmdBackdrop{height:68vh;pointer-events:none;\n  background:#07080B}',
                      self.tv)
        self.assertIn('flex-wrap:nowrap;align-items:center;margin:10px 0 0;gap:10px',
                      self.tv)
        self.assertIn('.wvmd.wvmdTouch .wvmdActions{flex-wrap:wrap;margin-top:8px}',self.tv)

    def test_legacy_snapshot_untouched(self):
        self.assertNotIn('número grande vazado', self.legacy)
        self.assertNotIn('wvSeriesCoverTitle', self.legacy)

    def test_no_backdrop_filter_blur(self):
        from cinema_top10_home import STYLE
        self.assertNotIn('backdrop-filter:blur', STYLE.replace(' ', ''))


if __name__ == '__main__':
    unittest.main()
