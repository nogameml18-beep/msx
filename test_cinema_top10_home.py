"""Etapa 1: Top 10 Filmes/Séries reais, Home sem blocos genéricos e
prioridade de capa da lista sobre TMDB (sem navegador)."""
import os
import unittest

os.environ.setdefault('WV_DB', '/tmp/wv-cinema-top10-test.sqlite3')

from artwork_thumbs import ArtworkThumbs, playlist_candidates, select_playlist_art
from home_curator import home_layout, top10


def rows(kind, count, **extra):
    return [dict(id=str(i + 1), kind=kind, name=f'Título {kind} {i + 1}',
                 category='Drama',
                 logo=f'https://images.example.org/{kind}/{i + 1}.jpg',
                 **extra) for i in range(count)]


class Top10BackendTests(unittest.TestCase):
    def test_top10_movies_and_series_are_real_distinct_and_capped(self):
        movies = rows('movie', 14)
        series = rows('series', 12)
        live = [dict(id='live-1', kind='live', name='Canal ao vivo',
                     category='Futebol', logo='https://images.example.org/live.jpg')]
        for kind, source in (('movie', movies), ('series', series)):
            result = top10(source + live, kind, now=1_800_000_000)
            self.assertEqual(len(result), 10)
            self.assertTrue(all(r['kind'] == kind for r in result))
            self.assertEqual(len({r['id'] for r in result}), 10)
            self.assertNotIn('live-1', [r['id'] for r in result])

    def test_top10_uses_real_rating_then_catalog_order_without_inventing(self):
        items = rows('movie', 12)
        items[7]['rating'] = 9.4
        items[3]['rating'] = 8.1
        result = top10(items, 'movie', now=1_800_000_000)
        self.assertEqual([r['id'] for r in result[:2]], ['8', '4'])
        # Sem nota real, nenhum campo é inventado e a ordem da lista vale.
        plain = top10(rows('series', 12), 'series', now=1_800_000_000)
        self.assertEqual([r['id'] for r in plain],
                         [str(i + 1) for i in range(10)])
        self.assertTrue(all('rating' not in r for r in plain))

    def test_home_layout_top_is_the_top10_ranking(self):
        items = rows('movie', 15)
        items[10]['rating'] = 9.9
        layout = home_layout(items, 'movie', now=1_800_000_000)
        self.assertEqual(layout['top'],
                         [r['id'] for r in top10(items, 'movie',
                                                  now=1_800_000_000)])
        self.assertEqual(layout['top'][0], '11')


class PlaylistArtworkPriorityTests(unittest.TestCase):
    def test_playlist_cover_wins_and_tmdb_only_when_definitively_missing(self):
        cache = ArtworkThumbs()
        scope = ('device', 'owner', 'revision')
        item = {'logo': 'http://cdn.example.org:8080/capas/filme.webp',
                'tmdb_poster': 'https://image.tmdb.org/t/p/w185/filme.jpg'}
        candidates = playlist_candidates(item)
        self.assertEqual(candidates, ['http://cdn.example.org:8080/capas/filme.webp'])
        ref, status = select_playlist_art(cache, candidates, scope)
        self.assertEqual(status, 'playlist')
        self.assertTrue(ref)
        self.assertNotIn('image.tmdb.org', ref)
        # Sem capa da lista: estado 'none' é o único que libera o TMDB.
        ref, status = select_playlist_art(cache, playlist_candidates({}), scope)
        self.assertEqual((ref, status), ('', 'none'))


class Etapa1BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.tv = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']
        cls.legacy = server.ASSETS['tv-layout-legacy.html']

    def test_entry_loading_and_shelves_copy(self):
        for html in (self.tv, self.cinema):
            self.assertIn('SEJA BEM-VINDO DE VOLTA', html)
            self.assertIn('ENTRAR AGORA', html)
            self.assertIn('Carregando Ao vivo, filmes e séries...', html)
            self.assertIn('wvEtapa1Spinner', html)
            self.assertIn('#07080B', html)
            self.assertIn("'Top 10 Filmes'", html)
            self.assertIn("'Top 10 Séries'", html)
            self.assertIn("el('span','rank',String(rank))", html)
            self.assertIn('TOP 1 DA SEMANA', html)
            self.assertIn('☆ Favoritar', html)

    def test_home_has_no_surprise_or_watch_later_blocks(self):
        # Os blocos genéricos utilitários não são mais montados na Home.
        # A prateleira pessoal "Minha Lista" (itens reais salvos, como
        # Continuar assistindo) e as telas próprias fora da Home ficam.
        for html in (self.tv, self.cinema):
            self.assertNotIn("homeOpenShortcut('surprise'", html)
            self.assertNotIn('laterShortcut(utilities)', html)
            self.assertNotIn("el('div','homeUtilities')", html)
            self.assertNotIn("el('h2','','Sessão Surpresa')", html)

    def test_legacy_snapshot_untouched(self):
        self.assertNotIn('SEJA BEM-VINDO DE VOLTA', self.legacy)
        self.assertNotIn("'Top 10 Filmes'", self.legacy)

    def test_no_backdrop_filter_blur_in_etapa1_style(self):
        from cinema_top10_home import STYLE
        self.assertNotIn('backdrop-filter:blur', STYLE.replace(' ', ''))
        self.assertIn('radial-gradient', STYLE)


if __name__ == '__main__':
    unittest.main()
