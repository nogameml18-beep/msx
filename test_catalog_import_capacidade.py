"""Capacidade máxima da importação: streaming, metadados, atomicidade,
delta por playlist_rev, etapa real e cache de organização.

Fixtures 100% sintéticas; nenhum provedor real é contatado.
"""
import contextlib
import io
import json
import sqlite3
import time
import unittest

from catalog_store import parse_extinf
from playlist_sync_http import status_payload
from xtream_direct import XtreamDirect
from xtream_index import Stage, pack
from xtream_sync import CatalogSyncError, ProviderCatalogHTTP, XtreamPreparer, _normalized


def _names():
    return {'1': {'category_id': '1', 'category_name': 'Um'},
            '2': {'category_id': '2', 'category_name': 'Dois'}}


class MetadataSemPerda(unittest.TestCase):
    def test_xtream_preserva_metadados_reais(self):
        row = {'stream_id': 7, 'name': 'Canal', 'category_id': '1',
               'tv_archive': 1, 'tv_archive_duration': 72, 'catchup_days': 7,
               'epg_channel_id': 'canal.br', 'youtube_trailer': 'abc123',
               'country': 'BR', 'language': 'pt', 'age_rating': '12',
               'tmdb_id': 42, 'imdb_id': 'tt0000042', 'status': 'Returning Series',
               'number_of_seasons': 3, 'number_of_episodes': 30,
               'info': {'plot': 'Sinopse real', 'genre': 'Drama',
                        'certification': '12', 'backdrop_path': ['https://img.example.org/b.jpg']}}
        [(key, ident, core)] = list(_normalized('live', row, _names(), frozenset(), None))
        for field in ('tv_archive', 'tv_archive_duration', 'catchup_days',
                      'epg_channel_id', 'youtube_trailer', 'country', 'language',
                      'age_rating', 'tmdb_id', 'imdb_id', 'status',
                      'number_of_seasons', 'number_of_episodes'):
            self.assertIn(field, core, field)
        self.assertEqual(core['tv_archive_duration'], 72)

    def test_xtream_info_aninhada_preservada(self):
        row = {'stream_id': 8, 'name': 'Filme', 'category_id': '1',
               'container_extension': 'mp4',
               'info': {'plot': 'Sinopse', 'genre': 'Ação', 'cast': 'Atriz',
                        'youtube_trailer': 'xyz', 'width': 1920, 'height': 1080}}
        [(key, ident, core)] = list(_normalized('movie', row, _names(), frozenset(), None))
        self.assertEqual(core['info']['plot'], 'Sinopse')
        self.assertEqual(core['info']['youtube_trailer'], 'xyz')
        self.assertEqual(core['info']['width'], 1920)

    def test_m3u_preserva_metadados_e_capas(self):
        line = ('#EXTINF:-1 tvg-id="ch1" group-title="Canais" catchup="default" '
                'catchup-days="7" tvg-shift="-3" youtube-trailer="abc" tmdb-id="42" '
                'language="pt" tvg-logo="https://img.example.org/1.jpg" '
                'poster="https://img.example.org/2.jpg" cover="https://img.example.org/3.jpg" '
                'logo="https://img.example.org/4.jpg" stream-icon="https://img.example.org/5.jpg",Canal')
        name, group, logo, tvg, fields = parse_extinf(line, 'http://example.invalid/get.php')
        self.assertEqual(fields['catchup'], 'default')
        self.assertEqual(fields['catchup_days'], '7')
        self.assertEqual(fields['tvg_shift'], '-3')
        self.assertEqual(fields['youtube_trailer'], 'abc')
        self.assertEqual(fields['tmdb_id'], '42')
        self.assertEqual(fields['language'], 'pt')
        self.assertEqual(logo, 'https://img.example.org/1.jpg')
        self.assertEqual(len(fields['_provider_posters']), 4)


class StageEmLote(unittest.TestCase):
    def test_duplicados_e_multicategoria(self):
        stage = Stage(None, 'o', 'r' * 32, None, 1000)
        counts = {'1': 0, '2': 0}
        sort = ('filme', 0, 2020, 7.5)
        batch = [('1', '10', sort, 1, pack({'name': 'A'})),
                 ('2', '10', sort, 1, pack({'name': 'A'})),          # outra categoria: mantém
                 ('1', '10', sort, 1, pack({'name': 'A'})),          # duplicado igual: ignora
                 ('1', '10', sort, 1, pack({'name': 'Divergente'})),  # divergente: descarta/conta
                 ('1', '11', sort, 1, pack({'name': 'B'}))]
        skipped = stage.write('movie', counts, batch)
        self.assertEqual(skipped, 1)
        self.assertEqual(stage.total, 2)          # conta uma vez por tipo
        self.assertEqual(counts, {'1': 2, '2': 1})
        # Segundo lote enxerga o que já foi gravado.
        skipped = stage.write('movie', counts,
                              [('2', '11', sort, 1, pack({'name': 'B'})),
                               ('1', '11', sort, 1, pack({'name': 'Outro'}))])
        self.assertEqual(skipped, 1)
        self.assertEqual(stage.total, 2)
        self.assertEqual(counts, {'1': 2, '2': 2})

    def test_fixture_grande_streaming(self):
        stage = Stage(None, 'o', 'r' * 32, None, 3000000)
        counts = {str(i): 0 for i in range(50)}
        sort = ('filme', 1700000000, 2020, 7.5)
        total = 30000
        started = time.monotonic()
        for offset in range(0, total, 2000):
            batch = [(str(i % 50), str(i), sort, 1,
                      pack({'name': 'Filme %d' % i, 'stream_id': str(i)}))
                     for i in range(offset, min(offset + 2000, total))]
            stage.write('movie', counts, batch)
        elapsed = time.monotonic() - started
        self.assertEqual(stage.total, total)
        self.assertEqual(sum(counts.values()), total)
        self.assertLess(elapsed, 30)  # teto generoso; métrica fina no relatório


class _Fixture:
    def __init__(self, fail_series=False):
        self.source = {'base': 'http://example.invalid',
                       'auth': {'username': 'fixture', 'password': 'secret'}, 'output': 'm3u8'}
        self.answers = {}
        self.adapter = XtreamDirect(self.open)
        self.preparer = XtreamPreparer(clock=lambda: 10, sleep=lambda delay: None)
        for cat, items, key in [('get_live_categories', 'get_live_streams', 'stream_id'),
                                ('get_vod_categories', 'get_vod_streams', 'stream_id'),
                                ('get_series_categories', 'get_series', 'series_id')]:
            self.answers[(cat, '')] = [{'category_id': '1', 'category_name': 'One', 'stream_count': 2}]
            rows = [{key: i, 'category_id': '1', 'name': 'Title ' + str(i)} for i in (1, 2)]
            self.answers[(items, '')] = rows
            self.answers[(items, '1')] = rows
        self.answers[('', '')] = {'user_info': {'auth': 1, 'status': 'Active'}}
        if fail_series:
            self.answers[('get_series_categories', '')] = ProviderCatalogHTTP(500)

    @contextlib.contextmanager
    def open(self, url):
        from urllib.parse import parse_qs, urlsplit
        params = parse_qs(urlsplit(url).query)
        key = (params.get('action', [''])[0], params.get('category_id', [''])[0])
        value = self.answers[key]
        if isinstance(value, Exception):
            raise value
        yield io.BytesIO(json.dumps(value).encode())


class AtomicidadeEEtapa(unittest.TestCase):
    def test_parcial_sem_anterior_publica_com_erro_registrado(self):
        f = _Fixture(fail_series=True)
        prepared = f.preparer.prepare(f.adapter, f.source, partial_ok=True)
        self.assertEqual(prepared.counts['series'], 0)
        self.assertEqual(len(prepared.partial_errors), 1)

    def test_sem_partial_ok_falha_com_causa_e_etapa(self):
        # Com revisão anterior completa o job usa partial_ok=False: a
        # falha de um tipo aborta com causa/etapa, sem trocar o snapshot.
        f = _Fixture(fail_series=True)
        with self.assertRaises(CatalogSyncError) as failure:
            f.preparer.prepare(f.adapter, f.source, partial_ok=False)
        self.assertEqual(failure.exception.status, 500)
        self.assertEqual(failure.exception.stage, 'xtream_series_categories')

    def test_etapa_real_por_tipo(self):
        f = _Fixture()
        stages = []
        f.preparer.prepare(f.adapter, f.source, stage_progress=stages.append)
        self.assertEqual(stages[0], 'xtream_auth')
        for expected in ('xtream_live_categories', 'xtream_live',
                         'xtream_movie_categories', 'xtream_movie',
                         'xtream_series_categories', 'xtream_series'):
            self.assertIn(expected, stages)


class DeltaPlaylistRev(unittest.TestCase):
    def test_unchanged_e_changed(self):
        job = {'id': 'j1', 'state': 'ready', 'ready': True,
               'active_revision': 'rev1', 'counts': {'live': 1, 'movies': 2, 'series': 3, 'categories': 4}}
        same = status_payload(job, known_revision='rev1')
        self.assertEqual(same['playlist_rev'], 'rev1')
        self.assertEqual(same['delta'], 'unchanged')
        other = status_payload(job, known_revision='rev0')
        self.assertEqual(other['delta'], 'changed')
        unknown = status_payload(job)
        self.assertEqual(unknown['delta'], 'changed')


class CacheOrganizacao(unittest.TestCase):
    def test_agrupamento_persistente_reusado(self):
        from xtream_index import IndexedRows, migrate_index
        from xtream_sync import migrate_snapshot, save_snapshot
        f = _Fixture()
        # Séries com variantes do mesmo título agrupam em 1 card.
        f.answers[('get_series', '')] = [
            {'series_id': 1, 'category_id': '1', 'name': 'Série Azul S01E01', 'year': '2020'},
            {'series_id': 2, 'category_id': '1', 'name': 'Série Azul S01E02', 'year': '2020'}]
        f.answers[('get_series_categories', '')] = [
            {'category_id': '1', 'category_name': 'Séries', 'stream_count': 2}]
        staged = f.preparer.prepare(f.adapter, f.source)
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        db.execute('CREATE TABLE direct_playlists(owner,revision,source)')
        migrate_snapshot(db)
        # save_snapshot grava na coleção do stage; liga a revisão publicada.
        save_snapshot(db, 'a', 'r1', staged)
        db.execute("INSERT INTO direct_playlists VALUES ('a','r1','protected')")
        db.commit()
        collection = db.execute('SELECT id FROM xtream_collections WHERE owner=? AND revision=?',
                                ('a', 'r1')).fetchone()[0]

        @contextlib.contextmanager
        def connect():
            try:
                yield db
            finally:
                db.commit()

        rows = IndexedRows(connect, 'a', 'r1', collection, 'series', None, {'1': 2})
        names = {'1': 'Séries'}
        make_row = lambda raw, names, group: {'name': raw['name'], 'category': group}
        first = rows.browse(names, make_row, None, 'az', (), 0, 10, False,
                            False, False, None, False, int(time.time()), set())
        self.assertEqual(first['catalog_total'], 1)
        self.assertEqual(first['total'], 1)
        meta = db.execute('SELECT groups_count FROM xtream_organization_meta').fetchone()
        self.assertIsNotNone(meta)
        self.assertEqual(meta[0], 1)
        # Segunda abertura lê o cache (mesmo resultado, sem reconstruir).
        built_at = db.execute('SELECT built_at FROM xtream_organization_meta').fetchone()[0]
        second = rows.browse(names, make_row, None, 'az', (), 0, 10, False,
                             False, False, None, False, int(time.time()), set())
        self.assertEqual(second['total'], 1)
        self.assertEqual(db.execute('SELECT built_at FROM xtream_organization_meta').fetchone()[0],
                         built_at)
        # Filtro por ano de qualquer variante casa.
        by_year = rows.browse(names, make_row, None, 'az', (), 0, 10, False,
                              False, False, '2020', False, int(time.time()), set())
        self.assertEqual(by_year['total'], 1)


if __name__ == '__main__':
    unittest.main()
