"""Correção pós-teste real: Home só Top 10, layout sem vazamentos e
séries agrupadas no MSX igual ao Android (1 card por série)."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('WV_DB', '/tmp/wv-home-top10-msx-test.sqlite3')

import cinema_live_grid
import cinema_top10_home
from catalog_store import CatalogStore
from home_curator import home_layout
from movie_details import episode_metadata, series_group_identity
from xtream_direct import XtreamDirect, source_from_m3u
from urllib.parse import parse_qs, urlsplit


def rows(kind, count):
    return [dict(id=str(i + 1), kind=kind, name=f'Título {kind} {i + 1}',
                 category='Lançamentos' if i % 2 else 'Drama',
                 logo=f'https://images.example.org/{kind}/{i + 1}.jpg')
            for i in range(count)]


class HomeSoTop10Tests(unittest.TestCase):
    def test_home_layout_has_only_hero_and_top10(self):
        for kind in ('movie', 'series'):
            layout = home_layout(rows(kind, 20), kind, now=1_800_000_000)
            self.assertEqual(len(layout['top']), 10)
            self.assertEqual(layout['releases'], [])
            self.assertEqual(layout['recently_added'], [])
            self.assertEqual(layout['categories'], [])

    @classmethod
    def setUpClass(cls):
        import server
        cls.tv = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']
        cls.legacy = server.ASSETS['tv-layout-legacy.html']

    def test_bundle_home_mounts_no_extra_shelves(self):
        for html in (self.tv, self.cinema):
            # Não monta terceira prateleira/categorias/pessoais na Home.
            self.assertNotIn('top.appendChild(third)', html)
            self.assertNotIn('c.appendChild(categoryRoot)', html)
            self.assertNotIn('thirdRows();categoryRows()', html)
            self.assertIn("if(homeView()){if(parent&&parent.classList", html)
            self.assertIn("'Top 10 Filmes'", html)
            self.assertIn("'Top 10 Séries'", html)
            # Continue assistindo continua (só com itens reais).
            self.assertIn('continueRow(c)', html)
        self.assertNotIn('Home só Top 10', self.legacy)

    def test_layout_css_contracts(self):
        style = cinema_top10_home.STYLE
        # Badge discreto vence o número gigante antigo, inclusive TOP 10.
        self.assertIn('.tile:nth-child(10) .rank', style)
        self.assertIn('font-size:12px!important', style)
        self.assertIn('padding:0!important;width:var(--wvCardW,184px)!important', style)
        # Placeholder limpo com título, header opaco, hero proporcional.
        self.assertIn('.wvCoverPlaceholder', style)
        self.assertIn("background:#07080B!important", style)
        self.assertIn('height:54vh!important', style)
        # Ações sem sobreposição e pontinhos em linha própria no mobile.
        self.assertIn('.heroActions>.primary', style)
        self.assertIn('min-width:118px!important', style)
        self.assertIn('flex:0 0 44px!important', style)
        self.assertIn('order:2!important;flex:1 1 100%!important', style)
        # Safe-area/snap e título em 2 linhas.
        self.assertIn('scroll-snap-type:x proximity!important', style)
        self.assertIn('-webkit-line-clamp:2!important', style)
        self.assertNotIn('backdrop-filter:blur', style.replace(' ', ''))

    def test_placeholder_uses_real_title_and_hero_accepts_real_cover(self):
        for html in (self.tv, self.cinema):
            self.assertIn("el('span','wvCoverPlaceholder',homeTitle(i&&i.name||''))", html)
            self.assertIn('img.naturalWidth<60||img.naturalHeight<60', html)
            # Hero sem candidatos verificados cai para o Top 10 real e
            # nunca fica blocão vazio; capas 9/10 também são eager.
            self.assertIn('plan.hero.length?plan.hero:plan.top', html)
            self.assertIn('return showOpening(slides[0],null);', html)
            self.assertIn('eager:state.priority&&n<10', html)

    def test_msx_series_white_focus_and_two_line_titles(self):
        style = cinema_live_grid.STYLE
        self.assertIn('.wvVodCatalog .wvVodSidebar button:focus', style)
        self.assertIn('background:#fff!important;color:#07080B!important', style)
        self.assertIn('.wvVodCatalog .wvVodCardTitle', style)
        self.assertIn('-webkit-line-clamp:2!important', style)


class EpisodePatternTests(unittest.TestCase):
    def test_real_episode_spellings_group(self):
        cases = [
            ('(AB) O Guia S01E01', 1, 1),
            ('(AB) O Guia [S01E03]', 1, 3),
            ('(AB) O Guia (S01 EP03)', 1, 3),
            ('(AB) O Guia - Episódio 3', None, 3),
            ('(AB) O Guia Ep 03', None, 3),
            ('(AB) O Guia E03', None, 3),
            ('(AB) O Guia 1x03', 1, 3),
        ]
        keys = set()
        for name, season, episode in cases:
            title, got_season, got_episode, _ = episode_metadata(name)
            self.assertEqual(title, '(AB) O Guia', name)
            self.assertEqual((got_season, got_episode), (season, episode), name)
            keys.add(series_group_identity(name)[0])
        self.assertEqual(len(keys), 1)

    def test_audio_variants_are_same_series(self):
        keys = {series_group_identity(name)[0] for name in (
            '(AB) O Guia S01E01', '(LEG) O Guia S01E01',
            'O Guia [LEG] Episódio 2')}
        self.assertEqual(len(keys), 1)

    def test_no_episode_no_grouping_guess(self):
        self.assertIsNone(series_group_identity('The Office'))
        self.assertIsNone(series_group_identity('Dark'))


class MsxSeriesGroupingTests(unittest.TestCase):
    """Fixture do cenário da foto: vários episódios -> 1 card no MSX."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = CatalogStore(Path(self.tmp.name) / 'cat.sqlite')
        entries = []
        for n in range(1, 7):
            entries.append(
                f'#EXTINF:-1 group-title="Séries Netflix" '
                f'tvg-logo="https://art.example.org/guia.jpg",'
                f'(AB) O Guia - Episódio {n}\n'
                f'https://example.invalid/series/guia/{n}.mp4')
        for n in range(1, 4):
            entries.append(
                f'#EXTINF:-1 group-title="Séries Netflix" '
                f'tvg-logo="https://art.example.org/outra.jpg",'
                f'Outra Série S01E0{n}\n'
                f'https://example.invalid/series/outra/{n}.mp4')
        entries.append(
            '#EXTINF:-1 group-title="Filmes",Um Filme\n'
            'https://example.invalid/movie/1.mp4')
        text = '#EXTM3U\n' + '\n'.join(entries) + '\n'
        result = self.store.import_stream('device', io.BytesIO(text.encode()))
        self.version = result['version']

    def test_vod_browse_msx_one_card_per_series(self):
        browse = self.store.vod_browse(
            'device', self.version, 'series',
            parental_filter=True, relay_art=True, category_keys=True)
        self.assertEqual(browse['total'], 2)
        self.assertEqual(browse['catalog_total'], 2)
        names = [item['name'] for item in browse['items']]
        self.assertEqual(sorted(names), ['(AB) O Guia', 'Outra Série'])
        counts = {c['name']: c['count'] for c in browse['categories']}
        self.assertEqual(counts['Séries Netflix'], 2)

    def test_episodes_ordered_without_duplicates(self):
        browse = self.store.vod_browse('device', self.version, 'series',
                                       parental_filter=True)
        guia = next(i for i in browse['items'] if i['name'] == '(AB) O Guia')
        episodes = self.store.series_episodes('device', self.version, guia['seq'])
        self.assertEqual([e['episode'] for e in episodes],
                         ['1', '2', '3', '4', '5', '6'])
        self.assertEqual(len({e['seq'] for e in episodes}), 6)


class XtreamSeriesGroupingTests(unittest.TestCase):
    def test_vod_browse_groups_episode_rows(self):
        @contextlib.contextmanager
        def opener(url):
            q = parse_qs(urlsplit(url).query)
            action = q.get('action', ['auth'])[0]
            if action.endswith('_categories'):
                result = [{'category_id': '1', 'category_name': 'Séries Netflix'}]
            elif action == 'get_series':
                result = [
                    {'series_id': 100 + n, 'category_id': '1',
                     'name': f'(AB) O Guia - Episódio {n}',
                     'cover': 'https://art.example.org/guia.jpg'}
                    for n in range(1, 7)
                ] + [{'series_id': 200, 'category_id': '1', 'name': 'Outra Série',
                      'cover': 'https://art.example.org/outra.jpg'}]
            else:
                result = []
            yield io.BytesIO(json.dumps(result).encode())
        direct = XtreamDirect(opener)
        source = source_from_m3u(
            'http://origin.example/get.php?username=alice&password=<redacted>&type=m3u_plus')
        browse = direct.vod_browse('a', 'v1', source, 'series', parental_filter=True)
        self.assertEqual(browse['total'], 2)
        self.assertEqual(browse['catalog_total'], 2)
        self.assertEqual(sorted(i['name'] for i in browse['items']),
                         ['(AB) O Guia', 'Outra Série'])
        self.assertEqual(browse['categories'][0]['count'], 2)
        self.assertTrue(all('_series_group' not in i for i in browse['items']))


if __name__ == '__main__':
    unittest.main()
