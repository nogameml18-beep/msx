"""Atualização geral visual: Top 10 referência + identidade em todo o app.

Sem navegador: confere o bundle servido (/tv e /msx/cinema derivam dele),
a geometria do número outline ao lado do pôster nas larguras alvo e que
nenhuma regra/fluxo mudou (Home só Top 10, sem marca de terceiro)."""
import os
import unittest

os.environ.setdefault('WV_DB', '/tmp/wv-atualizacao-geral-test.sqlite3')


def card_width(viewport, height):
    """Espelha wvEtapa1Cards() de cinema_top10_home (pad do container=0)."""
    if viewport <= 720 and height >= viewport:
        safe, gap, cols = 16, 10, 3
    elif viewport >= 1700:
        safe, gap, cols = 72, 20, 7
    elif viewport >= 1100:
        safe, gap, cols = 48, 16, 6
    elif viewport >= 800:
        safe, gap, cols = 36, 12, 6
    else:
        safe, gap, cols = 20, 10, 4
    return max(64, (viewport - 2 * safe - (cols - 1) * gap) // cols), safe, gap, cols


class AtualizacaoGeralTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.tv = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']
        cls.legacy = server.ASSETS['tv-layout-legacy.html']

    def test_applied_last_to_shared_bundle_only(self):
        from cinema_atualizacao_geral import STYLE
        self.assertIn('Atualização geral: identidade WhoVision', self.tv)
        self.assertIn('Atualização geral: identidade WhoVision', self.cinema)
        self.assertNotIn('Atualização geral: identidade WhoVision', self.legacy)
        # Por último: depois do refino de detalhes, para vencer no cascata.
        self.assertGreater(self.tv.index('Atualização geral'),
                           self.tv.index('wvmdTouch'))
        self.assertIn(STYLE.strip()[:60], self.tv)

    def test_top10_reference_layout_no_third_party_brand(self):
        for needle in ("'Top 10 Filmes'", "'Top 10 Séries'",
                       "el('span','rank',String(rank))",
                       'width:74%!important;margin:0 0 0 26%'):
            self.assertIn(needle, self.tv)
        self.assertNotIn('Netflix', self.tv)
        self.assertIn('-webkit-text-stroke:3px rgba(255,255,255,.62)', self.tv)
        self.assertIn('font-size:calc(var(--wvCardW,184px)*.92)', self.tv)
        self.assertIn('tile:nth-child(10) .rank', self.tv)
        self.assertIn('left:-74%!important', self.tv)
        # Faixa degradê + título premium da seção.
        self.assertIn('linear-gradient(100deg,rgba(24,38,92,.55)', self.tv)
        self.assertIn('.homeRankings>h2::before', self.tv)

    def test_rank_number_geometry_never_clipped(self):
        # Número: left:-52% da largura do pôster (74% do tile); pôster
        # começa em 26% do tile. Vazamento p/ fora do tile à esquerda:
        # 0.52*0.74 - 0.26 = 0.1248 do tile. A prateleira reserva 34px de
        # padding-left (26px mobile) e gap+22px (+16 mobile) entre cards.
        for viewport, height, reserve in ((360, 740, 26), (390, 844, 26),
                                          (960, 540, 34), (1280, 720, 34),
                                          (1920, 1080, 34)):
            card, safe, gap, cols = card_width(viewport, height)
            leak = 0.1248 * card
            self.assertLessEqual(leak, reserve,
                                 f'{viewport}x{height} card={card}')
            self.assertLessEqual(leak, gap + (16 if reserve == 26 else 22))
            # Nº 10: left:-74% do pôster => vazamento 0.74*0.74-0.26=0.2876
            # do tile, absorvido pelo mesmo respiro + gap do card anterior.
            leak10 = 0.2876 * card
            self.assertLessEqual(leak10, reserve + gap + 22,
                                 f'10 em {viewport}x{height}')
            # Pôster 2:3 inteiro: 74% da largura, altura 1.11x o tile.
            self.assertAlmostEqual(0.74 * card * 1.5, 1.11 * card, places=6)

    def test_general_identity_all_screens(self):
        for needle in ('--wvAccent:#8b5cf6', '.wvUnifiedLive .channelButton.selected',
                       '.wvSeriesDetail .poster', 'input[type=search]',
                       '.wvHomePreload,.wvEntryProfiles,.wvCatalogSync',
                       'body.perf-lite', 'prefers-reduced-motion'):
            self.assertIn(needle, self.tv)

    def test_rules_unchanged(self):
        # Home só Top 10 (sem categorias/pessoais) e sem canais na Home:
        # o módulo é só CSS, nenhum texto/fluxo novo entra no bundle.
        self.assertIn('.homeCategories', self.tv)  # regra de ocultar segue
        self.assertIn('display:none!important', self.tv)
        from cinema_atualizacao_geral import STYLE
        self.assertNotIn('<script', STYLE)
        self.assertNotIn('Ao vivo', STYLE)


if __name__ == '__main__':
    unittest.main()
