"""Regressões urgentes de importação (fixtures 100% sintéticas).

Reproduz a cadeia do painel 'Falha interna na importação': provedor Xtream
HTTP sem porta explícita, auth latin-1 caindo para M3U vazio e o erro
genérico import_failed, além de campos com tipo errado derrubando tudo.
"""
import contextlib
import gzip
import io
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

from catalog_jobs import CatalogJobs, PANEL_FAILURE_MESSAGES, log_import_failure, open_catalog
from catalog_store import CatalogStore, iter_m3u
from test_xtream_sync import Fixture
from xtream_index import iter_objects
from xtream_sync import CatalogSyncError

URL = 'http://provedor.example.invalid/get.php?username=fixture&password=fixturepass&type=m3u_plus&output=mpegts'
AUTH_OK = b'{"user_info":{"auth":1,"status":"Active"}}'


def jobs_with(opener, tmp):
    return CatalogJobs(tmp + '/db.sqlite', opener=opener, complete_xtream=True)


def process(jobs):
    with patch('xtream_sync.sync_request_gap', return_value=0), \
            patch('catalog_jobs.sync_request_gap', return_value=0):
        return jobs.process_one()


class UrgenteImportTests(unittest.TestCase):
    def test_auth_latin1_nao_cai_para_m3u(self):
        fixture = Fixture()
        calls = []

        @contextlib.contextmanager
        def opener(url):
            calls.append(urlsplit(url).path)
            if 'action=' not in url:
                yield io.BytesIO(
                    '{"user_info":{"auth":1,"status":"Active",'
                    '"message":"Conexão liberada"}}'.encode('latin-1'))
            else:
                with fixture.open(url) as stream:
                    yield stream

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            job = jobs.enqueue('owner', URL)
            self.assertTrue(process(jobs))
            state = jobs.status('owner', job['id'], progress_detail=True)
            self.assertTrue(state['ready'], state)
            self.assertNotIn('/get.php', calls)

    def test_auth_bool_e_status_ausente(self):
        for auth in (b'{"user_info":{"auth":true,"status":"Active"}}',
                     b'{"user_info":{"auth":1}}',
                     b'{"user_info":{"auth":"1","status":" active "}}'):
            fixture = Fixture()

            @contextlib.contextmanager
            def opener(url, auth=auth):
                if 'action=' not in url:
                    yield io.BytesIO(auth)
                else:
                    with fixture.open(url) as stream:
                        yield stream

            with tempfile.TemporaryDirectory() as tmp:
                jobs = jobs_with(opener, tmp)
                job = jobs.enqueue('owner', URL)
                process(jobs)
                self.assertTrue(
                    jobs.status('owner', job['id'], progress_detail=True)['ready'], auth)

    def test_campos_tipo_errado_nao_derrubam_e_capa_epg_preservados(self):
        fixture = Fixture()
        for action in ('get_live_categories', 'get_vod_categories', 'get_series_categories'):
            fixture.answers[(action, '')][0]['category_name'] = 123
            fixture.answers[(action, '')][0]['channel_count'] = 999  # conflito advisory
            fixture.answers[(action, '')].append(
                {'category_id': '1', 'category_name': 'Duplicada', 'stream_count': 7})
        for action, key in (('get_live_streams', 'stream_id'),
                            ('get_vod_streams', 'stream_id'),
                            ('get_series', 'series_id')):
            for cat in ('', '1', '2'):
                rows = fixture.answers[(action, cat)]
                for row in rows:
                    row.update(cover=['http://capas.example.invalid/a.jpg'],
                               stream_icon={'url': 'http://capas.example.invalid/b.jpg'},
                               rating={'v': 8}, rating_5based=[4], added={'t': 1},
                               year={'y': 2020}, plot=['sinopse'], cast={'a': 1},
                               backdrop_path=['http://capas.example.invalid/bg.jpg', 5],
                               container_extension=['mp4'], epg_channel_id=777,
                               name='Título \ud800Real')
                rows[0][key] = float(rows[0][key])  # id 1.0
                rows[0]['name'] = 2024  # nome numérico
            # duplicado com payload diferente na mesma categoria: mantém o 1º
            fixture.answers[(action, '')].append(
                {key: 1, 'category_id': '1', 'name': 'Duplicado divergente'})
            fixture.answers[(action, '1')].append(
                {key: 1, 'category_id': '1', 'name': 'Duplicado divergente'})
        prepared = fixture.run(preview_progress=lambda *a: (_ for _ in ()).throw(RuntimeError('preview')))
        self.assertEqual(prepared.counts, {'live': 3, 'movie': 3, 'series': 3})
        rows = [json.loads(r[0]) for r in prepared.stage.db.execute(
            "SELECT payload FROM xtream_entries WHERE kind='live' ORDER BY category,pos")]
        self.assertEqual(rows[0]['epg_channel_id'], '777')
        self.assertEqual(rows[0]['cover'], 'http://capas.example.invalid/a.jpg')
        self.assertNotIn('rating', rows[0])
        self.assertNotIn('plot', rows[0])
        self.assertEqual(rows[0]['backdrop_path'], ['http://capas.example.invalid/bg.jpg'])
        self.assertNotIn('\ud800', json.dumps(rows, ensure_ascii=False))

    def test_categoria_sem_nome_nao_derruba(self):
        fixture = Fixture()
        for action in ('get_live_categories', 'get_vod_categories', 'get_series_categories'):
            fixture.answers[(action, '')][0]['category_name'] = None
            fixture.answers[(action, '')][1]['category_name'] = ['Cinema']
        prepared = fixture.run()
        self.assertEqual(prepared.total, 9)
        names = [c['category_name'] for c in
                 json.loads(prepared.pages[('get_live_categories', ())])]
        self.assertEqual(names, ['Sem categoria', 'Cinema'])

    def test_iter_objects_dict_escalar_e_registro_gigante(self):
        big = {'stream_id': 9, 'name': 'Grande', 'plot': 'x' * 5000}
        payload = json.dumps([{'stream_id': 1, 'name': 'Um'}, None, 'lixo', 42,
                              big, {'stream_id': 2, 'name': 'Dois'}]).encode()
        rows = list(iter_objects(io.BytesIO(payload), 10 ** 6, 1000))
        self.assertEqual([r.get('stream_id') if isinstance(r, dict) else r for r in rows],
                         [1, None, None, None, None, 2])
        # leitura fatiada de 1 byte, registro gigante com chaves em string
        class Slow:
            def __init__(self, data): self.data = io.BytesIO(data)
            def readline(self, limit): return self.data.read(1)
        tricky = json.dumps([{'stream_id': 1, 'name': 'a}b"c\\d', 'plot': 'y' * 3000},
                             {'stream_id': 2, 'name': 'Dois'}]).encode()
        rows = list(iter_objects(Slow(tricky), 10 ** 6, 1000))
        self.assertEqual([r.get('stream_id') if isinstance(r, dict) else r for r in rows],
                         [None, 2])
        shaped = b'{"1":{"category_id":"1","category_name":"Cinema"},' \
                 b'"2":{"category_id":"2","category_name":"Series"}}'
        self.assertEqual([r['category_id'] for r in iter_objects(io.BytesIO(shaped), 10 ** 6, 1000)],
                         ['1', '2'])
        with self.assertRaises(Exception):
            list(iter_objects(io.BytesIO(b'{"error":"sem acesso"}'), 10 ** 6, 1000))

    def test_m3u_vazio_motivo_real_reimportar_e_preserva_anterior(self):
        fixture = Fixture()
        state = {'mode': 'ok'}

        @contextlib.contextmanager
        def opener(url):
            if state['mode'] == 'ok':
                with fixture.open(url) as stream:
                    yield stream
            elif urlsplit(url).path == '/player_api.php':
                yield io.BytesIO('{"user_info":{"auth":1,"status":"Active",'
                                 '"message":"Conexão"}}'.encode('latin-1'))
            else:
                yield io.BytesIO(b'#EXTM3U\n')

        with tempfile.TemporaryDirectory() as tmp:
            jobs = jobs_with(opener, tmp)
            job = jobs.enqueue('owner', URL)
            process(jobs)
            good = jobs.direct_source('owner')[0]
            state['mode'] = 'empty'
            # auth latin-1 agora passa; categorias do fixture continuam válidas,
            # então força a rota M3U vazia via API indisponível:
            fixture.answers[('', '')] = {'user_info': {'auth': 1, 'status': 'Active'}}
            with patch.object(jobs.xtream_preparer, 'prepare',
                              side_effect=CatalogSyncError('incomplete', diagnostic='api_unsupported')):
                job2 = jobs.enqueue('owner', URL)
                process(jobs)
            with jobs.store.connect() as db:
                panel = jobs._panel_failure(db, 'owner')
            self.assertEqual(panel['failure_code'], 'empty_catalog')
            self.assertIn('vazia', panel['failure_reason'].lower())
            self.assertNotIn('consulte os logs', panel['failure_reason'])
            self.assertTrue(panel['retry_job_id'])
            self.assertEqual(jobs.direct_source('owner')[0], good)
            # Reimportar funciona quando o provedor volta
            state['mode'] = 'ok'
            with jobs.store.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                result, delay = jobs.retry_panel_import(
                    db, 'owner', 'owner', panel['retry_job_id'],
                    authorize_source=lambda url: None)
            self.assertEqual(delay, 0)
            process(jobs)
            self.assertTrue(jobs.status('owner', result['id'], progress_detail=True)['ready'])

    def test_codigos_enumerados_e_log_seguro(self):
        cases = {
            ValueError('Catálogo vazio ou inválido'): 'empty_catalog',
            ValueError('Codificação de catálogo não suportada'): 'unsupported_encoding',
            ValueError('Colisão de metadados'): 'incomplete',
            UnicodeDecodeError('utf-8', b'\xe3', 0, 1, 'x'): 'incomplete',
            TypeError('x'): 'incomplete',
            CatalogSyncError('incomplete', diagnostic='catalog_shrink'): 'catalog_shrink',
        }
        for error, code in cases.items():
            self.assertEqual(CatalogJobs._import_error_code(error), code, error)
            self.assertIn(code, PANEL_FAILURE_MESSAGES)
        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            log_import_failure('parse', ValueError('http://x/?password=fixturepass'),
                               'empty_catalog')
        log = json.loads(buffer.getvalue())
        self.assertEqual(log['code'], 'empty_catalog')
        self.assertNotIn('fixturepass', buffer.getvalue())
        self.assertNotIn('http://', buffer.getvalue())

    def test_m3u_minusculo_branco_linha_gigante_epg_e_capa(self):
        entries = []
        for i in range(1, 31):
            entries.append(
                f'#EXTINF:-1 tvg-id="canal{i}" tvg-logo="http://capas.example.invalid/{i}.jpg" '
                f'group-title="Cinema",Filme {i}\n'
                f'http://provedor.example.invalid/movie/fixture/fixturepass/{i}.mp4\n')
        raw = ('\n\n#extm3u x-tvg-url="http://provedor.example.invalid/xmltv.php'
               '?username=fixture&password=fixturepass"\n'
               + ''.join(entries)
               + '#EXTINF:-1 group-title="Cinema",' + 'X' * 300000 + '\n'
               + 'http://provedor.example.invalid/movie/fixture/fixturepass/99.mp4\n'
               ).encode()
        with tempfile.TemporaryDirectory() as tmp:
            store = CatalogStore(tmp + '/db.sqlite')
            guides = []
            result = store.import_stream(
                'owner', io.BytesIO(raw), source_url=URL, epg_sources=guides.extend)
            self.assertEqual(result['count'], 30)
            self.assertTrue(any('xmltv.php' in g for g in guides))
            items = store.page('owner')['items']
            self.assertTrue(any(i.get('logo') for i in items))

    def test_open_catalog_x_gzip_e_redirect_http_https_mesmo_host(self):
        body = gzip.compress(b'[{"category_id":"1"}]')
        conn = MagicMock()
        conn.getresponse.return_value.status = 200
        conn.getresponse.return_value.getheader.side_effect = \
            lambda name, default=None: 'x-gzip' if name == 'Content-Encoding' else default
        conn.getresponse.return_value.length = len(body)
        conn.getresponse.return_value.readline.side_effect = \
            io.BytesIO(body).readline
        conn.getresponse.return_value.read.side_effect = io.BytesIO(body).read
        with patch('catalog_jobs.socket.getaddrinfo',
                   return_value=[(None, None, None, None, ('198.50.100.1', 80))]), \
                patch('catalog_jobs.http.client.HTTPConnection', return_value=conn):
            with open_catalog('http://provedor.example.invalid/player_api.php?x=1',
                              accept_compression=True) as stream:
                self.assertIn(b'category_id', stream.readline(65536))
        # redirect http -> https no mesmo host (sem porta explícita)
        first, second = MagicMock(), MagicMock()
        first.getresponse.return_value.status = 301
        first.getresponse.return_value.getheader.return_value = \
            'https://provedor.example.invalid/player_api.php?x=1'
        second.getresponse.return_value.status = 200
        second.getresponse.return_value.getheader.return_value = 'identity'
        second.getresponse.return_value.length = 2
        second.getresponse.return_value.readline.side_effect = io.BytesIO(b'[]').readline
        with patch('catalog_jobs.socket.getaddrinfo',
                   return_value=[(None, None, None, None, ('198.50.100.1', 80))]), \
                patch('catalog_jobs.http.client.HTTPConnection', return_value=first), \
                patch('catalog_jobs.http.client.HTTPSConnection', return_value=second):
            with open_catalog('http://provedor.example.invalid/player_api.php?x=1',
                              follow_m3u_redirects=True) as stream:
                self.assertEqual(stream.readline(10), b'[]')

    def test_endpoint_xtream_pede_gzip_e_redirect(self):
        from xtream_sync import XtreamPreparer
        captured = {}

        @contextlib.contextmanager
        def fake_open(url, **kwargs):
            captured.update(kwargs)
            yield io.BytesIO(b'[]')

        adapter = MagicMock()
        adapter.opener = fake_open
        with patch('catalog_jobs.open_catalog', fake_open):
            source = XtreamPreparer()._endpoint(adapter, 10 ** 9)
            with source('http://provedor.example.invalid/player_api.php?x=1'):
                pass
        self.assertTrue(captured.get('accept_compression'))
        self.assertTrue(captured.get('follow_m3u_redirects'))

    def test_resposta_xtream_grande_cai_para_m3u(self):
        fixture = Fixture()
        for action in ('get_live_streams', 'get_vod_streams', 'get_series'):
            fixture.answers[(action, '')] = [
                {'stream_id': i, 'series_id': i, 'category_id': '1',
                 'name': 'Titulo ' + 'x' * 200} for i in range(1, 30)]
            fixture.answers[(action, '1')] = fixture.answers[(action, '')]
            fixture.answers[(action, '2')] = []
        m3u = (b'#EXTM3U\n#EXTINF:-1 group-title="Cinema",Filme A\n'
               b'http://provedor.example.invalid/movie/fixture/fixturepass/1.mp4\n')

        @contextlib.contextmanager
        def opener(url):
            if urlsplit(url).path == '/get.php':
                yield io.BytesIO(m3u)
            else:
                with fixture.open(url) as stream:
                    yield stream

        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(os.environ, WV_CATALOG_XTREAM_MAX_RESPONSE_BYTES='4000'):
            jobs = jobs_with(opener, tmp)
            job = jobs.enqueue('owner', URL)
            process(jobs)
            state = jobs.status('owner', job['id'], progress_detail=True)
            self.assertTrue(state['ready'], state)


if __name__ == '__main__':
    unittest.main()
