"""Urgente2: causa enumerada+etapa+HTTP, fallback por etapa, shrink com
confirmação, readd após excluir e progresso (fixtures 100% sintéticas)."""
import contextlib
import errno
import http.client
import io
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

from catalog_jobs import CatalogJobs, PANEL_FAILURE_MESSAGES, open_catalog
from provider_registry import resolve
from test_xtream_sync import Fixture
from xtream_sync import ProviderCatalogHTTP

URL = 'http://provedor.example.invalid/get.php?username=fixture&password=fixturepass&type=m3u_plus&output=mpegts'
PLAIN = 'http://provedor.example.invalid/lista.m3u'


def m3u(count, kind='movie'):
    rows = ['#EXTM3U']
    for i in range(1, count + 1):
        rows.append(f'#EXTINF:-1 group-title="Cinema",Titulo {i}')
        rows.append(f'http://provedor.example.invalid/{kind}/fixture/fixturepass/{i}.mp4')
    return ('\n'.join(rows) + '\n').encode()


def jobs_with(opener, tmp):
    return CatalogJobs(tmp + '/db.sqlite', opener=opener, complete_xtream=True)


def process(jobs):
    jobs.xtream_preparer.sleep = lambda delay: None
    with patch('xtream_sync.sync_request_gap', return_value=0), \
            patch('catalog_jobs.sync_request_gap', return_value=0), \
            patch('time.sleep', return_value=None):
        return jobs.process_one()


def panel(jobs, owner='owner'):
    with jobs.store.connect() as db:
        return jobs._panel_failure(db, owner)


def action_of(url):
    return parse_qs(urlsplit(url).query).get('action', [''])[0]


class Urgente2Tests(unittest.TestCase):
    def test_auth_403_e_m3u_403_causa_etapa_http_sem_credencial(self):
        calls = []

        @contextlib.contextmanager
        def opener(url):
            calls.append(urlsplit(url).path)
            raise ProviderCatalogHTTP(403)
            yield

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            jobs.enqueue('owner', URL)
            process(jobs)
            state = panel(jobs)
            self.assertEqual(calls, ['/player_api.php', '/get.php'])
            self.assertEqual(state['failure_code'], 'upstream_403')
            self.assertEqual(state['failure_stage'], 'm3u_download')
            self.assertEqual(state['failure_http_status'], 403)
            self.assertEqual(state['failure_attempts'][0]['stage'], 'xtream_auth')
            self.assertEqual(state['failure_attempts'][0]['http_status'], 403)
            self.assertIn('autenticação', state['failure_reason'])
            self.assertIn('403', state['failure_reason'])
            blob = json.dumps(state)
            self.assertNotIn('fixturepass', blob)
            self.assertNotIn('provedor.example', blob)
            self.assertNotIn('catálogo anterior preservado, use Reimportar',
                             state['failure_reason'])

    def test_categorias_series_404_cai_para_m3u(self):
        fixture = Fixture()
        fixture.answers[('get_series_categories', '')] = ProviderCatalogHTTP(404)

        @contextlib.contextmanager
        def opener(url):
            if urlsplit(url).path == '/get.php':
                yield io.BytesIO(m3u(3))
            else:
                with fixture.open(url) as stream:
                    yield stream

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            job = jobs.enqueue('owner', URL)
            process(jobs)
            self.assertTrue(jobs.status('owner', job['id'], progress_detail=True)['ready'])

    def test_auth_e_itens_publica_parcial_quando_m3u_falha(self):
        fixture = Fixture()
        fixture.answers[('get_series_categories', '')] = ProviderCatalogHTTP(404)

        @contextlib.contextmanager
        def opener(url):
            if urlsplit(url).path == '/get.php':
                raise ProviderCatalogHTTP(500)
            with fixture.open(url) as stream:
                yield stream

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            job = jobs.enqueue('owner', URL)
            process(jobs)
            state = jobs.status('owner', job['id'], progress_detail=True)
            self.assertTrue(state['ready'], state)
            self.assertEqual(state['counts']['live'], 3)
            self.assertEqual(state['counts']['movies'], 3)
            self.assertEqual(state['counts']['series'], 0)

    def test_itens_vod_403_publica_live_e_series(self):
        fixture = Fixture()
        for cat in ('', '1', '2'):
            fixture.answers[('get_vod_streams', cat)] = ProviderCatalogHTTP(403)

        @contextlib.contextmanager
        def opener(url):
            if urlsplit(url).path == '/get.php':
                yield io.BytesIO(b'#EXTM3U\n')
            else:
                with fixture.open(url) as stream:
                    yield stream

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            job = jobs.enqueue('owner', URL)
            process(jobs)
            state = jobs.status('owner', job['id'], progress_detail=True)
            self.assertTrue(state['ready'], state)
            self.assertEqual((state['counts']['live'], state['counts']['series']), (3, 3))
            self.assertEqual(state['counts']['movies'], 0)

    def test_429_categorias_cooldown_e_m3u_429_com_etapa(self):
        fixture = Fixture()
        fixture.answers[('get_live_categories', '')] = ProviderCatalogHTTP(429, '1')
        calls = []

        @contextlib.contextmanager
        def opener(url):
            calls.append(urlsplit(url).path)
            if urlsplit(url).path == '/get.php':
                raise ProviderCatalogHTTP(503)
            with fixture.open(url) as stream:
                yield stream

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            # previous catalog => live is the first kind
            first = Fixture()

            @contextlib.contextmanager
            def ok(url):
                with first.open(url) as stream:
                    yield stream
            jobs.opener = ok
            jobs.direct.opener = ok
            jobs.enqueue('owner', URL)
            process(jobs)
            jobs.opener = opener
            jobs.direct.opener = opener
            jobs.enqueue('owner', URL)
            process(jobs)
            state = panel(jobs)
            self.assertEqual(state['failure_code'], 'upstream_5xx')
            self.assertEqual(state['failure_stage'], 'm3u_download')
            self.assertEqual(state['failure_http_status'], 503)
            # M3U só depois do cooldown do provedor, nunca imediato em cascata
            self.assertEqual(calls.count('/get.php'), 1)
            self.assertEqual(state['failure_attempts'][0]['stage'],
                             'xtream_live_categories')
            self.assertEqual(state['failure_attempts'][0]['http_status'], 429)

    def test_timeout_e_dns_no_auth_caem_para_m3u(self):
        from catalog_jobs import CatalogFetchError
        for error in (TimeoutError('x'), CatalogFetchError('dns'),
                      CatalogFetchError('ssl'), CatalogFetchError('connection')):
            @contextlib.contextmanager
            def opener(url, error=error):
                if urlsplit(url).path == '/get.php':
                    yield io.BytesIO(m3u(2))
                else:
                    raise error
            with tempfile.TemporaryDirectory() as tmp:
                jobs = jobs_with(opener, tmp)
                job = jobs.enqueue('owner', URL)
                process(jobs)
                self.assertTrue(
                    jobs.status('owner', job['id'], progress_detail=True)['ready'], error)

    def test_categorias_500_retry_e_m3u(self):
        fixture = Fixture()
        fixture.answers[('get_vod_categories', '')] = ProviderCatalogHTTP(503)

        @contextlib.contextmanager
        def opener(url):
            if urlsplit(url).path == '/get.php':
                yield io.BytesIO(m3u(2))
            else:
                with fixture.open(url) as stream:
                    yield stream

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            job = jobs.enqueue('owner', URL)
            process(jobs)
            self.assertTrue(jobs.status('owner', job['id'], progress_detail=True)['ready'])

    def test_xtream_vazio_cai_para_m3u_e_ambos_vazios_enumerado(self):
        fixture = Fixture()
        for action in ('get_live_categories', 'get_vod_categories', 'get_series_categories',
                       'get_live_streams', 'get_vod_streams', 'get_series'):
            fixture.answers[(action, '')] = []
        mode = {'m3u': m3u(2)}

        @contextlib.contextmanager
        def opener(url):
            if urlsplit(url).path == '/get.php':
                yield io.BytesIO(mode['m3u'])
            else:
                with fixture.open(url) as stream:
                    yield stream

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            job = jobs.enqueue('owner', URL)
            process(jobs)
            self.assertTrue(jobs.status('owner', job['id'], progress_detail=True)['ready'])
        mode['m3u'] = b'#EXTM3U\n'
        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            jobs.enqueue('owner', URL)
            process(jobs)
            state = panel(jobs)
            self.assertEqual(state['failure_code'], 'empty_catalog')
            self.assertEqual(state['received_counts'], {'live': 0, 'movie': 0, 'series': 0})
            self.assertFalse(state.get('can_confirm_shrink'))

    def test_shrink_m3u_contagens_e_importar_mesmo_assim(self):
        mode = {'body': m3u(120)}

        @contextlib.contextmanager
        def opener(url):
            yield io.BytesIO(mode['body'])

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            jobs.enqueue('owner', PLAIN)
            process(jobs)
            mode['body'] = m3u(10)
            jobs.enqueue('owner', PLAIN)
            process(jobs)
            state = panel(jobs)
            self.assertEqual(state['failure_code'], 'catalog_shrink', state)
            self.assertEqual(state['received_counts']['movie'], 10)
            self.assertEqual(state['previous_counts']['movie'], 120)
            self.assertTrue(state['can_confirm_shrink'])
            self.assertIn('10', state['failure_reason'])
            self.assertIn('120', state['failure_reason'])
            with jobs.store.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                result, delay = jobs.retry_panel_import(
                    db, 'owner', 'owner', state['retry_job_id'],
                    authorize_source=lambda url: None, confirm_shrink=True)
            self.assertEqual(delay, 0)
            process(jobs)
            done = jobs.status('owner', result['id'], progress_detail=True)
            self.assertTrue(done['ready'], done)
            self.assertEqual(done['counts']['movies'], 10)

    def test_readicionar_do_zero_apos_excluir_principal(self):
        fixture = Fixture()

        @contextlib.contextmanager
        def opener(url):
            with fixture.open(url) as stream:
                yield stream

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            jobs.enqueue('owner', URL)
            process(jobs)
            self.assertTrue(jobs.direct_source('owner'))
            jobs.remove_playlist('owner', 'owner')
            self.assertIsNone(jobs.direct_source('owner'))
            job = jobs.enqueue('owner', URL)
            rows = jobs.playlist_rows('owner', include_pending_primary=True)
            self.assertTrue(any(r['id'] == 'owner' and r['state'] == 'queued' for r in rows), rows)
            process(jobs)
            self.assertTrue(jobs.status('owner', job['id'], progress_detail=True)['ready'])
            rows = jobs.playlist_rows('owner', include_pending_primary=True)
            self.assertTrue(any(r['id'] == 'owner' and r['ready'] and r['selected'] for r in rows), rows)

    def test_progresso_etapa_visivel_durante_validando(self):
        fixture = Fixture()
        seen = {}
        holder = {}

        @contextlib.contextmanager
        def opener(url):
            if 'rows' not in seen and holder.get('jobs'):
                seen['rows'] = holder['jobs'].playlist_rows(
                    'owner', include_pending_primary=True)
            with fixture.open(url) as stream:
                yield stream

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            holder['jobs'] = jobs
            jobs.enqueue('owner', URL)
            process(jobs)
            row = next(r for r in seen['rows'] if r['id'] == 'owner')
            self.assertIn(row.get('import_phase'),
                          ('connecting', 'xtream_auth', 'indexing_live',
                           'indexing_movies', 'indexing_series'))
            self.assertIn('import_counts', row)

    def test_br_forcado_repete_identity(self):
        first, second = MagicMock(), MagicMock()
        first.getresponse.return_value.status = 200
        first.getresponse.return_value.getheader.side_effect = \
            lambda name, default=None: 'br' if name == 'Content-Encoding' else default
        first.getresponse.return_value.length = 4
        second.getresponse.return_value.status = 200
        second.getresponse.return_value.getheader.return_value = 'identity'
        second.getresponse.return_value.length = 2
        second.getresponse.return_value.readline.side_effect = io.BytesIO(b'[]').readline
        conns = iter([first, second])
        # Exercise the missing decoder fallback even when Brotli is installed.
        with patch('catalog_stream_encoding._brotli', None), \
                patch('catalog_jobs.socket.getaddrinfo',
                   return_value=[(None, None, None, None, ('198.50.100.1', 80))]), \
                patch('catalog_jobs.http.client.HTTPConnection',
                      side_effect=lambda *a, **k: next(conns)):
            with open_catalog('http://provedor.example.invalid/get.php?x=1',
                              follow_m3u_redirects=True) as stream:
                self.assertEqual(stream.readline(10), b'[]')
        headers = second.request.call_args.kwargs['headers']
        self.assertEqual(headers['Accept-Encoding'], 'identity')

    def test_codigos_transporte_e_interno_enumerados(self):
        cases = {
            http.client.IncompleteRead(b'x'): 'incomplete',
            OSError(errno.ECONNRESET, 'reset'): 'connection',
            sqlite3.OperationalError('disk I/O'): 'import_failed',
        }
        for error, code in cases.items():
            self.assertEqual(CatalogJobs._import_error_code(error), code, error)
            self.assertIn(code, PANEL_FAILURE_MESSAGES)

    def test_resolve_provedor_latin1_auth_true_sem_status(self):
        @contextlib.contextmanager
        def opener(url):
            yield io.BytesIO('{"user_info":{"auth":true,'
                             '"message":"Conexão liberada"}}'.encode('latin-1'))

        request = {'auth': {'username': 'fixture', 'password': 'fixturepass'},
                   'output': 'mpegts', 'urls': ['http://provedor.example.invalid']}
        source, matched = resolve(request, opener)
        self.assertEqual(matched, 'http://provedor.example.invalid')
        self.assertIn('/get.php?', source)

    def test_redirect_bloqueado_auth_cai_para_m3u(self):
        from catalog_jobs import CatalogFetchError

        @contextlib.contextmanager
        def opener(url):
            if urlsplit(url).path == '/get.php':
                yield io.BytesIO(m3u(2))
            else:
                raise CatalogFetchError('redirect_blocked', 302)

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            job = jobs.enqueue('owner', URL)
            process(jobs)
            self.assertTrue(jobs.status('owner', job['id'], progress_detail=True)['ready'])

    def test_capacidade_m3u_enumerada(self):
        @contextlib.contextmanager
        def opener(url):
            yield io.BytesIO(m3u(10))

        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(os.environ, WV_CATALOG_MAX_ITEMS='5'):
            jobs = jobs_with(opener, tmp)
            jobs.enqueue('owner', PLAIN)
            process(jobs)
            state = panel(jobs)
            self.assertEqual(state['failure_code'], 'catalog_capacity', state)
            self.assertTrue(state['failure_stage'])

    def test_provedor_registrado_categorias_403_cai_para_get_php(self):
        @contextlib.contextmanager
        def opener(url):
            path = urlsplit(url).path
            if path == '/get.php':
                yield io.BytesIO(m3u(2))
            elif 'action=' in url:
                raise ProviderCatalogHTTP(403)
            else:
                yield io.BytesIO(b'{"user_info":{"auth":1,"status":"Active"}}')

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            jobs.scoped_provider_urls = lambda owner, group: ['http://provedor.example.invalid']
            job = jobs.enqueue_scoped_provider('owner', 0, 'fixture', 'fixturepass', 'mpegts')
            process(jobs)
            self.assertTrue(jobs.status('owner', job['id'], progress_detail=True)['ready'])


if __name__ == '__main__':
    unittest.main()
