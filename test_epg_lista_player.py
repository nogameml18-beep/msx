"""EPG da lista do painel importada no app (frente EPG, 2026-12-23).

Fonte unica real: url-tvg/x-tvg-url do cabecalho M3U, xmltv.php derivado
das credenciais Xtream da lista e get_short_epg. Nada externo/inventado;
lista sem EPG = estado limpo + reason= no log.
"""
import contextlib
import io
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from xmltv_guide import XmltvGuide, parse_stream


def _stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime(
        '%Y%m%d%H%M%S +0000')


def feed(now, channels, programmes):
    xml = ['<?xml version="1.0"?><tv>']
    for cid, names in channels:
        xml.append('<channel id="%s">%s</channel>' % (
            cid, ''.join('<display-name>%s</display-name>' % n
                         for n in names)))
    for cid, title, start, stop in programmes:
        xml.append('<programme start="%s" stop="%s" channel="%s">'
                   '<title>%s</title></programme>'
                   % (_stamp(start), _stamp(stop), cid, title))
    xml.append('</tv>')
    return ''.join(xml).encode()


def band_feed(now):
    return feed(now,
                [('band-sp', ['Band']), ('band-rj', ['Band']),
                 ('band', ['Band']), ('band-news', ['Band News']),
                 ('sbt-sp', ['SBT']), ('sbt-rj', ['SBT']),
                 ('sbt', ['SBT']), ('record-news', ['Record News']),
                 ('record', ['Record'])],
                [(cid, title, now - 600, now + 3600) for cid, title in
                 [('band-sp', 'Jornal SP'), ('band-rj', 'Jornal RJ'),
                  ('band', 'Jornal Nacional Band'),
                  ('band-news', 'Noticias 24h'),
                  ('sbt-sp', 'SBT SP prog'), ('sbt-rj', 'SBT RJ prog'),
                  ('sbt', 'SBT Nacional'),
                  ('record-news', 'Record News prog'),
                  ('record', 'Record Nacional')]])


class CooldownNaoEnvenena(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.window = dict(start=self.now - 86400, end=self.now + 86400)

    def test_cooldown_vira_reason_e_retry_funciona(self):
        # Host em cooldown (429 do transporte): a falha transitoria nao
        # pode virar no_match nem envenenar o feed por 45s.
        calls = []

        class Cooldown(ValueError):
            code = 'rate_limited'
            status = 429

        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            if len(calls) == 1:
                raise Cooldown('cooldown')
            yield io.BytesIO(band_feed(self.now))

        guide = XmltvGuide(opener)
        self.addCleanup(guide.close)
        diag = {}
        rows = guide.get('o', 'r', ['https://guia.example/epg.xml'], '',
                         ('Band SP',), diagnostics=diag, **self.window)
        self.assertEqual(rows, [])
        self.assertEqual(diag['reason'], 'fetch_cooldown')
        # Cooldown passou: o proximo pedido busca de verdade (sem
        # esperar 45s de cache vazio) e a grade encontra o programa.
        rows = guide.get('o', 'r', ['https://guia.example/epg.xml'], '',
                         ('Band SP',), diagnostics=diag, **self.window)
        self.assertEqual([r['title'] for r in rows], ['Jornal SP'])
        self.assertEqual(diag['reason'], 'ok')
        self.assertEqual(len(calls), 2)

    def test_fetch_error_distinto_de_no_match_e_sem_fonte(self):
        @contextlib.contextmanager
        def broken(url):
            raise OSError('conexao caiu')
            yield  # pragma: no cover

        guide = XmltvGuide(broken)
        self.addCleanup(guide.close)
        diag = {}
        self.assertEqual(guide.get('o', 'r', ['https://g.example/e.xml'],
                                   '', ('Band',), diagnostics=diag,
                                   **self.window), [])
        self.assertEqual(diag['reason'], 'fetch_error')
        diag = {}
        self.assertEqual(guide.get('o', 'r', [], '', ('Band',),
                                   diagnostics=diag, **self.window), [])
        self.assertEqual(diag['reason'], 'no_source')
        # Feed real sem o canal: no_match (nao e falha de fetch).
        @contextlib.contextmanager
        def ok(url):
            yield io.BytesIO(band_feed(self.now))
        guide2 = XmltvGuide(ok)
        self.addCleanup(guide2.close)
        diag = {}
        self.assertEqual(guide2.get('o', 'r', ['https://g.example/e.xml'],
                                    '', ('Canal Inexistente',),
                                    diagnostics=diag, **self.window), [])
        self.assertEqual(diag['reason'], 'no_match')
        # So-cache frio: cached_only_empty, sem download.
        diag = {}
        self.assertEqual(guide2.get('o', 'r2', ['https://g.example/e.xml'],
                                    '', ('Band',), cached_only=True,
                                    diagnostics=diag, **self.window), [])
        self.assertEqual(diag['reason'], 'cached_only_empty')

    def test_grade_cached_only_espera_voo_do_preview(self):
        # Grade dispara cached_only enquanto o preview baixa o feed:
        # um perde e ficava 'indisponivel'. Single-flight: a grade
        # espera o mesmo voo e le o indice, sem segundo download.
        entered = threading.Event()
        release = threading.Event()
        calls = []

        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            entered.set()
            release.wait(5)
            yield io.BytesIO(band_feed(self.now))

        guide = XmltvGuide(opener)
        self.addCleanup(guide.close)
        result = {}
        worker = threading.Thread(target=lambda: result.setdefault(
            'preview', guide.get('o', 'r', ['https://g.example/e.xml'],
                                 '', ('Band SP',), **self.window)))
        worker.start()
        self.assertTrue(entered.wait(2))
        grade = {}
        waiter = threading.Thread(target=lambda: grade.setdefault(
            'rows', guide.get('o', 'r', ['https://g.example/e.xml'], '',
                              ('SBT SP',), cached_only=True,
                              **self.window)))
        waiter.start()
        time.sleep(0.2)
        release.set()
        worker.join(5)
        waiter.join(5)
        self.assertEqual([r['title'] for r in result['preview']],
                         ['Jornal SP'])
        self.assertEqual([r['title'] for r in grade['rows']],
                         ['SBT SP prog'])
        self.assertEqual(len(calls), 1)


class GradeWarm(unittest.TestCase):
    def _jobs(self, m3u, xml, calls):
        from catalog_jobs import CatalogJobs
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            yield io.BytesIO(xml if 'guia.example' in url else m3u)

        jobs = CatalogJobs(Path(tmp.name) / 'catalog.db', opener=opener)
        self.addCleanup(jobs.close)
        return jobs

    def test_grade_cached_only_aquece_apos_restart(self):
        now = int(time.time())
        m3u = (b'#EXTM3U url-tvg="https://guia.example/epg.xml"\n'
               b'#EXTINF:-1 tvg-id="band-sp" group-title="Abertos",'
               b'Band SP HD\nhttps://provedor.example/live/1.ts\n')
        calls = []
        jobs = self._jobs(m3u, band_feed(now), calls)
        jobs.enqueue('device', 'https://provedor.example/list.m3u')
        self.assertTrue(jobs.process_one())
        rev = jobs.store.summary('device')['version']
        # Restart: indice em memoria vazio. A grade (cached_only) nao
        # pode ficar vazia para sempre: ela dispara o warm da fonte
        # da lista e a proxima leitura encontra o programa real.
        jobs.xmltv.close()
        from xmltv_guide import XmltvGuide as Guide
        jobs.xmltv = Guide(jobs._open_xmltv)
        jobs.direct.xmltv = jobs.xmltv
        rows = []
        deadline = time.time() + 8
        while time.time() < deadline:
            rows = jobs.m3u_epg('device', rev, 1, now=now,
                                cached_only=True)
            if rows:
                break
            time.sleep(0.2)
        self.assertEqual([r['title'] for r in rows], ['Jornal SP'])
        self.assertEqual(calls.count('https://guia.example/epg.xml'), 1)

    def test_virada_de_janela_reaquece(self):
        # Janela UTC vira as 21h Bahia: o indice da janela anterior
        # nao serve e a grade precisa reaquecer a nova janela.
        now = int(time.time())
        later = now + 2 * 86400
        xml = feed(now, [('band-sp', ['Band SP'])],
                   [('band-sp', 'Hoje', now - 600, now + 3600),
                    ('band-sp', 'Depois da virada', later - 600,
                     later + 3600)])
        m3u = (b'#EXTM3U url-tvg="https://guia.example/epg.xml"\n'
               b'#EXTINF:-1 tvg-id="band-sp" group-title="Abertos",'
               b'Band SP HD\nhttps://provedor.example/live/1.ts\n')
        calls = []
        jobs = self._jobs(m3u, xml, calls)
        jobs.enqueue('device', 'https://provedor.example/list.m3u')
        self.assertTrue(jobs.process_one())
        rev = jobs.store.summary('device')['version']
        rows = []
        deadline = time.time() + 8
        while time.time() < deadline and not rows:
            rows = jobs.m3u_epg('device', rev, 1, now=now,
                                cached_only=True)
            time.sleep(0.2)
        self.assertEqual(rows[0]['title'], 'Hoje')
        rows = []
        deadline = time.time() + 8
        while time.time() < deadline and not rows:
            rows = jobs.m3u_epg('device', rev, 1, now=later,
                                cached_only=True)
            time.sleep(0.2)
        self.assertEqual(rows[0]['title'], 'Depois da virada')

    def test_lista_sem_epg_estado_limpo(self):
        now = int(time.time())
        m3u = (b'#EXTM3U\n#EXTINF:-1 group-title="Abertos",Band SP HD\n'
               b'https://provedor.example/live/1.ts\n')
        calls = []
        jobs = self._jobs(m3u, b'', calls)
        jobs.enqueue('device', 'https://provedor.example/list.m3u')
        self.assertTrue(jobs.process_one())
        rev = jobs.store.summary('device')['version']
        with self.assertLogs('catalog_jobs', level='WARNING') as logs:
            self.assertEqual(jobs.m3u_epg('device', rev, 1, now=now), [])
        self.assertTrue(any('reason=no_source' in line
                            for line in logs.output), logs.output)


class SnapshotXtream(unittest.TestCase):
    def test_snapshot_preserva_epg_channel_id_e_tvg_name(self):
        from xtream_sync import _normalized
        names = {'1': 'Abertos'}
        row = {'stream_id': 7, 'category_id': '1', 'name': 'Canal X HD',
               'epg_channel_id': 'band-sp', 'tvg_name': 'Band SP',
               'stream_icon': 'https://img.example/band.png'}
        rows = list(_normalized('live', row, names, frozenset(), None))
        self.assertEqual(len(rows), 1)
        core = rows[0][2]
        self.assertEqual(core.get('epg_channel_id'), 'band-sp')
        self.assertEqual(core.get('tvg_name'), 'Band SP')

    def test_fallback_xmltv_usa_epg_channel_id_do_snapshot(self):
        # get_short_epg vazio; o fallback XMLTV so casa pelo
        # epg_channel_id preservado (nome da lista nao casa).
        from xtream_direct import XtreamDirect, source_from_m3u
        now = int(time.time())
        xml = band_feed(now)

        @contextlib.contextmanager
        def opener(url):
            p = urlsplit(url)
            q = parse_qs(p.query)
            if p.path == '/xmltv.php':
                yield io.BytesIO(xml)
                return
            action = q.get('action', [None])[0]
            if action == 'get_live_categories':
                payload = [{'category_id': '1', 'category_name': 'TV'}]
            elif action == 'get_live_streams':
                payload = [{'stream_id': 7, 'category_id': '1',
                            'name': 'Canal X HD',
                            'epg_channel_id': 'band-sp',
                            'tvg_name': 'Band SP'}]
            else:
                payload = {'epg_listings': []}
            yield io.BytesIO(json.dumps(payload).encode())

        x = XtreamDirect(opener)
        # Snapshot publicado: a linha servida vem do indice, nao da API.
        x.snapshot_lookup = lambda owner, revision, action, params: None
        source = source_from_m3u(
            'https://provedor.example/get.php?username=u1&password=p1'
            '&type=m3u_plus')
        rows = x.epg('o', 'r', source, '1', '7', now=now)
        self.assertEqual([r['title'] for r in rows], ['Jornal SP'])


class MatchGenerico(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.window = dict(start=self.now - 86400, end=self.now + 86400)

    def titles(self, names, data=None):
        rows = parse_stream(io.BytesIO(data or band_feed(self.now)), '',
                            names, **self.window)
        return [r['title'] for r in rows]

    def test_nome_generico_casa_rede_nacional(self):
        # 'Band HD'/'SBT HD' sem praca: a rede nacional vence as
        # afiliadas de display generico em vez de empatar e zerar.
        self.assertEqual(self.titles(('Band HD',)),
                         ['Jornal Nacional Band'])
        self.assertEqual(self.titles(('SBT HD',)), ['SBT Nacional'])

    def test_praca_explicita_vence_cidade_uf(self):
        self.assertEqual(self.titles(('Band São Paulo HD',)),
                         ['Jornal SP'])
        self.assertEqual(self.titles(('Band SP',)), ['Jornal SP'])
        self.assertEqual(self.titles(('Band Rio de Janeiro',)),
                         ['Jornal RJ'])
        self.assertEqual(self.titles(('SBT SP',)), ['SBT SP prog'])
        self.assertEqual(self.titles(('SBT RJ',)), ['SBT RJ prog'])

    def test_id_concatenado_com_uf_resolve_praca(self):
        data = feed(self.now,
                    [('BandSP.br', ['Band']), ('BandRJ.br', ['Band'])],
                    [('BandSP.br', 'Prog SP', self.now - 600,
                      self.now + 3600),
                     ('BandRJ.br', 'Prog RJ', self.now - 600,
                      self.now + 3600)])
        self.assertEqual(self.titles(('Band SP',), data), ['Prog SP'])
        self.assertEqual(self.titles(('Band RJ',), data), ['Prog RJ'])

    def test_submarca_nao_colapsa(self):
        self.assertEqual(self.titles(('Band News HD',)),
                         ['Noticias 24h'])
        self.assertEqual(self.titles(('Record News',)),
                         ['Record News prog'])
        self.assertEqual(self.titles(('Record HD',)),
                         ['Record Nacional'])

    def test_afiliada_sem_praca_segue_rede(self):
        self.assertEqual(self.titles(('Band Campinas HD',)),
                         ['Jornal Nacional Band'])


class DrawerXtreamLog(unittest.TestCase):
    def test_day_epg_loga_reason_sem_credencial(self):
        from xtream_direct import XtreamDirect, source_from_m3u
        now = int(time.time())

        @contextlib.contextmanager
        def opener(url):
            p = urlsplit(url)
            q = parse_qs(p.query)
            if p.path == '/xmltv.php':
                yield io.BytesIO(b'<tv></tv>')
                return
            action = q.get('action', [None])[0]
            if action == 'get_live_categories':
                payload = [{'category_id': '1', 'category_name': 'TV'}]
            elif action == 'get_live_streams':
                payload = [{'stream_id': 7, 'category_id': '1',
                            'name': 'Canal Sem Guia'}]
            else:
                payload = {'epg_listings': []}
            yield io.BytesIO(json.dumps(payload).encode())

        x = XtreamDirect(opener)
        source = source_from_m3u(
            'https://provedor.example/get.php?username=u1&password=segredo'
            '&type=m3u_plus')
        with self.assertLogs('xtream_direct', level='WARNING') as logs:
            day = x.day_epg('o', 'r', source, '1', '7', now=now,
                            day_count=2)
        self.assertEqual(day['programs'], [])
        joined = '\n'.join(logs.output)
        self.assertIn('reason=', joined)
        self.assertNotIn('segredo', joined)
        self.assertNotIn('provedor.example', joined)


class AtivacaoSincrona(unittest.TestCase):
    def test_publish_activation_captura_fontes_epg(self):
        from catalog_jobs import CatalogJobs
        now = int(time.time())
        m3u = (b'#EXTM3U url-tvg="https://guia.example/epg.xml"\n'
               b'#EXTINF:-1 tvg-id="band-sp" group-title="Abertos",'
               b'Band SP HD\nhttps://provedor.example/live/1.ts\n')
        calls = []

        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            yield io.BytesIO(band_feed(now) if 'guia.example' in url
                             else m3u)

        with tempfile.TemporaryDirectory() as tmp:
            jobs = CatalogJobs(Path(tmp) / 'catalog.db', opener=opener)
            try:
                guide_sources = []
                staged = jobs.store.import_stream(
                    'device', io.BytesIO(m3u), stage_only=True,
                    source_url='https://provedor.example/list.m3u',
                    epg_sources=guide_sources.extend)
                self.assertEqual(guide_sources,
                                 ['https://guia.example/epg.xml'])
                license_db = sqlite3.connect(str(Path(tmp) / 'lic.db'))
                license_db.row_factory = sqlite3.Row
                license_db.execute('ATTACH DATABASE ? AS media',
                                   (str(Path(tmp) / 'catalog.db'),))
                license_db.execute('BEGIN IMMEDIATE')
                jobs.publish_activation(
                    license_db, 'device', staged,
                    'https://provedor.example/list.m3u',
                    epg_sources=guide_sources)
                license_db.commit()
                license_db.close()
                rev = jobs.store.summary('device')['version']
                with jobs.store.connect() as db:
                    row = db.execute(
                        'SELECT source FROM catalog_epg_sources').fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(
                    json.loads(jobs.vault.open(
                        row[0], 'epg:device:' + rev)),
                    ['https://guia.example/epg.xml'])
                # Aquecimento na publicacao: grade cached_only encontra
                # o programa sem preview antes.
                jobs.warm_playlist_guide('device', rev)
                rows = []
                deadline = time.time() + 8
                while time.time() < deadline and not rows:
                    rows = jobs.m3u_epg('device', rev, 1, now=now,
                                        cached_only=True)
                    time.sleep(0.2)
                self.assertEqual([r['title'] for r in rows],
                                 ['Jornal SP'])
            finally:
                jobs.close()


class ClienteGradeMsx(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.assets = {name: server.ASSETS[name] for name in
                      ('msx-tv.html', 'msx-cinema.html')}

    def test_grade_m3u_nao_depende_de_preview(self):
        # Paridade Android/MSX: a grade pede EPG (cached_only) mesmo
        # sem preview ter aquecido; o servidor aquece a fonte.
        for name, html in self.assets.items():
            with self.subTest(asset=name):
                self.assertNotIn('!m3uGuideWarmed)return', html)
                self.assertNotIn('!row.direct&&!m3uGuideWarmed', html)
                self.assertIn("path:'catalog/epg'", html.replace('"', "'"))
                self.assertIn('cached_only:true', html)

    def test_grade_vazia_revalida_sem_esperar_60s(self):
        for name, html in self.assets.items():
            with self.subTest(asset=name):
                self.assertIn('entry.rows.length?60000:12000', html)


if __name__ == '__main__':
    unittest.main()


class AtivacaoSincronaPainel(unittest.TestCase):
    def test_painel_sincrono_captura_e_aquece_epg(self):
        import server
        import test_catalog_api as fixture
        fixture.ApiTests.setUp(self)
        try:
            now = int(time.time())
            m3u = (b'#EXTM3U url-tvg="https://guia.example/epg.xml"\n'
                   b'#EXTINF:-1 tvg-id="band-sp" group-title="Abertos",'
                   b'Band SP HD\nhttps://provedor.example/live/1.ts\n')
            calls = []

            @contextlib.contextmanager
            def opener(url):
                calls.append(url)
                yield io.BytesIO(band_feed(now) if 'guia.example' in url
                                 else m3u)

            jobs = server.CATALOG_V3
            jobs.opener = opener
            _, _, cookie = self.post(
                '/api/admin/login',
                {'email': 'admin@example.invalid',
                 'password': server.PASSWORD})
            _, device, _ = self.post('/api/device/register', {})
            status, body, _ = self.post(
                '/api/admin/monthly',
                {'action': 'activate', 'code': device['code'],
                 'request_id': 'epg-sync-activation-1',
                 'm3u_url': 'https://provedor.example/list.m3u'},
                cookie)
            self.assertEqual(status, 200, body)
            rev = jobs.store.summary(device['code'])['version']
            with jobs.store.connect() as db:
                row = db.execute(
                    'SELECT source FROM catalog_epg_sources').fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(
                json.loads(jobs.vault.open(
                    row[0], 'epg:' + device['code'] + ':' + rev)),
                ['https://guia.example/epg.xml'])
            # Warm disparado na publicacao: grade cached_only acha o
            # programa sem preview e sem novo download da lista.
            rows = []
            deadline = time.time() + 8
            while time.time() < deadline and not rows:
                rows = jobs.m3u_epg(device['code'], rev, 1, now=now,
                                    cached_only=True)
                time.sleep(0.2)
            self.assertEqual([r['title'] for r in rows], ['Jornal SP'])
            self.assertEqual(
                calls.count('https://provedor.example/list.m3u'), 1)
        finally:
            fixture.ApiTests.tearDown(self)

    post = None  # preenchido abaixo a partir do fixture


import test_catalog_api as _fixture
AtivacaoSincronaPainel.post = _fixture.ApiTests.post
