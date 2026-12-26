"""EPG urgente: fetch robusto da fonte da lista (sintetico, sem rede real).

Cobre a classe do log Railway feeds=1 rank=0 rows=0 reason=fetch_error
cached_only=True: causa enumerada sem URL/credencial, busy/timeout nao
perpetuam, ultimo guia real preservado, redirect http->https do mesmo
host, DNS misto/fallback sem furar SSRF, latin-1 sem declaracao,
gzip, 403 de UA, 429 e JSON latin-1 do get_short_epg.
"""
import contextlib
import gzip
import io
import socket
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

import catalog_jobs as cj
from xmltv_guide import XmltvGuide, parse_stream
from xtream_direct import XtreamDirect
from xtream_sync import SyncHostBusy, SyncRateLimit

URL = 'http://guia.example/xmltv.php?username=u&password=p'


def _stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime(
        '%Y%m%d%H%M%S +0000')


def feed(now, title='Jornal'):
    return ('<?xml version="1.0"?><tv>'
            '<channel id="band"><display-name>Band</display-name></channel>'
            '<programme start="%s" stop="%s" channel="band">'
            '<title>%s</title></programme></tv>'
            % (_stamp(now - 600), _stamp(now + 3600), title)).encode()


class CauseEnumerada(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.window = dict(start=self.now - 86400, end=self.now + 86400)

    def trial(self, exc):
        @contextlib.contextmanager
        def opener(url):
            raise exc
            yield  # pragma: no cover
        guide = XmltvGuide(opener)
        self.addCleanup(guide.close)
        diag = {}
        rows = guide.get('o', 'r', [URL], '', ('Band',),
                         diagnostics=diag, **self.window)
        self.assertEqual(rows, [])
        # Log/diagnostico nunca carrega URL nem credencial.
        self.assertNotIn('guia.example', repr(diag))
        self.assertNotIn('password', repr(diag))
        return diag

    def test_causas(self):
        cases = [
            (SyncHostBusy(), 'fetch_error', 'busy'),
            (TimeoutError(), 'fetch_error', 'timeout'),
            (cj.CatalogFetchError('dns'), 'fetch_error', 'dns'),
            (cj.CatalogFetchError('ssl'), 'fetch_error', 'tls'),
            (cj.CatalogHTTPStatus(403), 'fetch_error', 'http_status'),
            (cj.CatalogHTTPStatus(404), 'fetch_error', 'http_status'),
            (cj.TemporaryCatalogError('x', 503), 'fetch_error',
             'http_status'),
            (cj.TemporaryCatalogError('x', 429, '5'), 'fetch_cooldown',
             '429'),
            (cj.CatalogFetchError('redirect_blocked', 302), 'fetch_error',
             'ssrf'),
            (cj.CatalogFetchError('invalid_source'), 'fetch_error', 'ssrf'),
            (cj.CatalogFetchError('connection'), 'fetch_error',
             'connection'),
        ]
        for exc, reason, cause in cases:
            with self.subTest(cause=cause, exc=type(exc).__name__):
                diag = self.trial(exc)
                self.assertEqual(diag['reason'], reason)
                self.assertEqual(diag['cause'], cause)
        self.assertEqual(self.trial(cj.CatalogHTTPStatus(403))['status'],
                         403)

    def test_parse_e_too_large(self):
        @contextlib.contextmanager
        def html(url):
            yield io.BytesIO(b'<html><body>login</body></html>')
        guide = XmltvGuide(html)
        self.addCleanup(guide.close)
        diag = {}
        guide.get('o', 'r', [URL], '', ('Band',), diagnostics=diag,
                  **self.window)
        self.assertEqual((diag['reason'], diag['cause']),
                         ('fetch_error', 'parse'))

        @contextlib.contextmanager
        def huge(url):
            yield io.BytesIO(b'<?xml version="1.0"?><tv>' + b'x' * 200)
        guide2 = XmltvGuide(huge)
        self.addCleanup(guide2.close)
        with mock.patch('xmltv_guide.MAX_XML_BYTES', 64):
            diag = {}
            guide2.get('o', 'r', [URL], '', ('Band',), diagnostics=diag,
                       **self.window)
        self.assertEqual(diag['cause'], 'too_large')

    def test_busy_nao_bloqueia_retry(self):
        calls = []

        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            if len(calls) == 1:
                raise SyncHostBusy()
            yield io.BytesIO(feed(self.now))
        guide = XmltvGuide(opener)
        self.addCleanup(guide.close)
        diag = {}
        self.assertEqual(guide.get('o', 'r', [URL], '', ('Band',),
                                   diagnostics=diag, **self.window), [])
        self.assertEqual(diag['cause'], 'busy')
        # cached_only logo apos busy: causa visivel, sem perpetuar.
        diag = {}
        self.assertEqual(guide.get('o', 'r', [URL], '', ('Band',),
                                   cached_only=True, diagnostics=diag,
                                   **self.window), [])
        self.assertEqual(diag['cause'], 'busy')
        rows = guide.get('o', 'r', [URL], '', ('Band',), **self.window)
        self.assertEqual([r['title'] for r in rows], ['Jornal'])
        self.assertEqual(len(calls), 2)

    def test_timeout_backoff_curto_e_cached_only_com_causa(self):
        calls = []

        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            raise TimeoutError()
            yield  # pragma: no cover
        guide = XmltvGuide(opener)
        self.addCleanup(guide.close)
        diag = {}
        guide.get('o', 'r', [URL], '', ('Band',), diagnostics=diag,
                  **self.window)
        self.assertEqual(diag['cause'], 'timeout')
        # Anti-martelada imediata, mas o bloqueio e curto (nao 30s).
        guide.get('o', 'r', [URL], '', ('Band',), **self.window)
        self.assertEqual(len(calls), 1)
        failure = next(iter(guide.failures.values()))
        self.assertLessEqual(failure[2] - time.monotonic(), 5)
        diag = {}
        guide.get('o', 'r', [URL], '', ('Band',), cached_only=True,
                  diagnostics=diag, **self.window)
        self.assertEqual((diag['reason'], diag['cause']),
                         ('fetch_error', 'timeout'))

    def test_ultimo_guia_real_preservado_apos_falha_e_janela(self):
        calls = [0]

        @contextlib.contextmanager
        def opener(url):
            calls[0] += 1
            if calls[0] > 1:
                raise TimeoutError()
            yield io.BytesIO(feed(self.now))
        guide = XmltvGuide(opener)
        self.addCleanup(guide.close)
        rows = guide.get('o', 'r', [URL], '', ('Band',), **self.window)
        self.assertEqual([r['title'] for r in rows], ['Jornal'])
        # Frescor vencido ha 1h (restart/janela): grade ainda le o
        # ultimo guia real e o refresh que falha nao apaga o indice.
        for key in list(guide.feeds):
            guide.feeds[key] = (time.monotonic() - 3600,
                                guide.feeds[key][1])
        rows = guide.get('o', 'r', [URL], '', ('Band',),
                         cached_only=True, **self.window)
        self.assertEqual([r['title'] for r in rows], ['Jornal'])
        diag = {}
        rows = guide.get('o', 'r', [URL], '', ('Band',),
                         diagnostics=diag, **self.window)
        # Nao-refresh serve o indice real; prefetch (refresh) falhando
        # tambem preserva.
        self.assertEqual([r['title'] for r in rows], ['Jornal'])
        self.assertFalse(guide.prefetch('o', 'r', [URL],
                                        self.window['start'],
                                        self.window['end']))
        rows = guide.get('o', 'r', [URL], '', ('Band',),
                         cached_only=True, **self.window)
        self.assertEqual([r['title'] for r in rows], ['Jornal'])

    def test_prefetch_usa_opener_background(self):
        seen = []

        @contextlib.contextmanager
        def foreground(url):
            seen.append('fg')
            yield io.BytesIO(feed(self.now))

        @contextlib.contextmanager
        def background(url):
            seen.append('bg')
            yield io.BytesIO(feed(self.now))
        guide = XmltvGuide(foreground, background_opener=background)
        self.addCleanup(guide.close)
        self.assertTrue(guide.prefetch('o', 'r', [URL],
                                       self.window['start'],
                                       self.window['end']))
        self.assertEqual(seen, ['bg'])


class ParseRobusto(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.window = dict(start=self.now - 86400, end=self.now + 86400)

    def test_latin1_cp1252_sem_declaracao(self):
        raw = feed(self.now).replace(
            b'Jornal', 'Programação “ao vivo”'.encode('cp1252'))
        rows = parse_stream(io.BytesIO(raw), '', ('Band',), **self.window)
        self.assertEqual(rows[0]['title'], 'Programação “ao vivo”')

    def test_latin1_declarado_e_gzip(self):
        raw = feed(self.now).replace(
            b'Jornal', 'Programação'.encode('latin-1')).replace(
            b'<?xml version="1.0"?>',
            b'<?xml version="1.0" encoding="ISO-8859-1"?>')
        rows = parse_stream(io.BytesIO(gzip.compress(raw)), '',
                            ('Band',), **self.window)
        self.assertEqual(rows[0]['title'], 'Programação')

    def test_utf8_continua_exato(self):
        raw = feed(self.now).replace(
            b'Jornal', 'Programação'.encode('utf-8'))
        rows = parse_stream(io.BytesIO(raw), '', ('Band',), **self.window)
        self.assertEqual(rows[0]['title'], 'Programação')


class _Resp:
    def __init__(self, status, headers=None, body=b'{}'):
        self.status = status
        self._h = headers or {}
        self._b = io.BytesIO(body)
        self.length = len(body)

    def getheader(self, key, default=None):
        return self._h.get(key, default)

    def readline(self, limit=-1):
        return self._b.readline(limit)

    def read(self, limit=-1):
        return self._b.read(limit)


class _Conn:
    plan = []
    seen = []
    dialed = []

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port = host, port

    def connect(self):
        self.sock = self._create_connection((self.host, self.port))

    def request(self, method, path, headers=None):
        _Conn.seen.append((self.host, self.port, path, headers or {}))

    def getresponse(self):
        return _Conn.plan.pop(0)

    def close(self):
        pass


def _addr(ip, port):
    fam = socket.AF_INET6 if ':' in ip else socket.AF_INET
    sockaddr = (ip, port, 0, 0) if fam == socket.AF_INET6 else (ip, port)
    return (fam, socket.SOCK_STREAM, 6, '', sockaddr)


class OpenCatalogEpg(unittest.TestCase):
    def setUp(self):
        _Conn.plan = []
        _Conn.seen = []
        _Conn.dialed = []
        self.now = int(time.time())
        patchers = [
            mock.patch.object(cj.http.client, 'HTTPConnection', _Conn),
            mock.patch.object(cj.http.client, 'HTTPSConnection', _Conn),
            mock.patch.object(
                cj.ssl, 'create_default_context',
                lambda: mock.Mock(wrap_socket=lambda sock, server_hostname=None: sock)),
            mock.patch.object(
                cj.socket, 'create_connection',
                lambda address, timeout=None, source_address=None:
                _Conn.dialed.append(address) or mock.Mock(
                    settimeout=lambda *_: None)),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        # http.client chama _create_connection com a tupla do host;
        # o dial pinado e exercitado via create_connection acima.

    def dns(self, ips):
        return mock.patch.object(
            cj.socket, 'getaddrinfo',
            lambda host, port, type=None: [_addr(ip, port) for ip in ips])

    def test_redirect_http_https_mesmo_host_sem_public(self):
        # get_short_epg (allow_public_redirects=False): upgrade do
        # proprio host da lista nao pode virar redirect_blocked.
        _Conn.plan = [
            _Resp(302, {'Location':
                        'https://guia.example/player_api.php'
                        '?username=u&password=p&action=get_short_epg'}),
            _Resp(200, body=b'{"epg_listings":[]}')]
        with self.dns(['93.184.216.34']):
            with cj.open_catalog(
                    'http://guia.example/player_api.php'
                    '?username=u&password=p&action=get_short_epg',
                    follow_m3u_redirects=True,
                    allow_public_redirects=False) as stream:
                self.assertIn(b'epg_listings', stream.readline(1000))
        self.assertEqual([s[1] for s in _Conn.seen], [80, 443])

    def test_redirect_downgrade_e_cross_host_bloqueados(self):
        for start, location in [
                ('https://guia.example/xmltv.php?username=u&password=p',
                 'http://guia.example/xmltv.php?username=u&password=p'),
                ('http://guia.example/xmltv.php?username=u&password=p',
                 'https://outro.example/epg.xml')]:
            _Conn.plan = [_Resp(302, {'Location': location})]
            with self.dns(['93.184.216.34']):
                with self.assertRaises(cj.CatalogFetchError) as caught:
                    with cj.open_catalog(
                            start, follow_m3u_redirects=True,
                            allow_public_redirects=False):
                        pass
            self.assertEqual(caught.exception.code, 'redirect_blocked')

    def test_dns_misto_usa_publico_e_nunca_disca_privado(self):
        _Conn.plan = [_Resp(200, body=feed(self.now))]
        with self.dns(['fd00::1', '10.0.0.5', '93.184.216.34']):
            with cj.open_catalog(URL, follow_m3u_redirects=True,
                                 allow_public_redirects=True) as stream:
                self.assertIn(b'<tv>', stream.readline(100000))
        dialed = [a[0] for a in _Conn.dialed]
        self.assertEqual(dialed, ['93.184.216.34'])

    def test_dns_so_privado_continua_ssrf(self):
        with self.dns(['10.0.0.5', '127.0.0.1']):
            with self.assertRaises(cj.CatalogFetchError):
                with cj.open_catalog(URL, follow_m3u_redirects=True,
                                     allow_public_redirects=True):
                    pass
        self.assertEqual(_Conn.dialed, [])

    def test_primeiro_endereco_morto_tenta_segundo(self):
        attempts = []

        def flaky(address, timeout=None, source_address=None):
            attempts.append(address[0])
            if len(attempts) == 1:
                raise ConnectionRefusedError()
            return mock.Mock(settimeout=lambda *_: None)
        _Conn.plan = [_Resp(200, body=feed(self.now))]
        with self.dns(['93.184.216.34', '93.184.216.35']), \
                mock.patch.object(cj.socket, 'create_connection', flaky):
            with cj.open_catalog(URL, follow_m3u_redirects=True,
                                 allow_public_redirects=True) as stream:
                self.assertIn(b'<tv>', stream.readline(100000))
        self.assertEqual(attempts, ['93.184.216.34', '93.184.216.35'])

    def test_redirect_guard_habilitado(self):
        self.assertTrue(
            getattr(cj.open_catalog, 'supports_redirect_guard', False))


class OpenXmltv(unittest.TestCase):
    """_open_xmltv: timeouts de guia, warm em background, retry UA."""

    def jobs(self):
        jobs = object.__new__(cj.CatalogJobs)
        jobs.opener = cj.open_catalog
        jobs.store = mock.Mock()
        jobs.store.connect = lambda: None
        return jobs

    def test_warm_background_e_timeouts(self):
        seen = {}

        class FakeTransport:
            def __init__(self, connect, opener, max_wait=None):
                seen['max_wait'] = max_wait

            @contextlib.contextmanager
            def open(self, url, **kwargs):
                seen.update(kwargs)
                yield io.BytesIO(b'<tv/>')
        jobs = self.jobs()
        with mock.patch.object(cj, 'SyncTransport', FakeTransport):
            with jobs._open_xmltv(URL, background=True) as stream:
                stream.read()
        self.assertTrue(seen['background'])
        self.assertGreaterEqual(seen['timeout'], 15)
        self.assertGreaterEqual(seen['seconds'], 60)
        self.assertGreaterEqual(seen['max_wait'], 20)

    def test_403_cascata_fica_no_open_catalog(self):
        # A cascata de perfis (406/403-WAF) roda dentro de open_catalog,
        # com o mesmo cache do catálogo/login; _open_xmltv não repete a
        # cascata inteira nem força UA próprio.
        seen = []

        class FakeTransport:
            def __init__(self, connect, opener, max_wait=None):
                pass

            @contextlib.contextmanager
            def open(self, url, **kwargs):
                seen.append(kwargs)
                raise cj.CatalogHTTPStatus(403)
                yield
        jobs = self.jobs()
        with mock.patch.object(cj, 'SyncTransport', FakeTransport):
            with self.assertRaises(cj.CatalogHTTPStatus):
                with jobs._open_xmltv(URL) as stream:
                    stream.read()
        self.assertEqual(len(seen), 1)
        self.assertNotIn('user_agent', seen[0])

    def test_encoding_nao_suportada_retry_identity(self):
        seen = []

        class FakeTransport:
            def __init__(self, connect, opener, max_wait=None):
                pass

            @contextlib.contextmanager
            def open(self, url, **kwargs):
                seen.append(kwargs.get('accept_compression'))
                if len(seen) == 1:
                    error = ValueError('Codificação não suportada')
                    error.code = 'unsupported_encoding'
                    raise error
                yield io.BytesIO(b'<tv/>')
        jobs = self.jobs()
        with mock.patch.object(cj, 'SyncTransport', FakeTransport):
            with jobs._open_xmltv(URL) as stream:
                stream.read()
        self.assertEqual(seen, [True, False])


class ShortEpgLatin1(unittest.TestCase):
    def test_json_latin1_get_short_epg(self):
        body = ('{"epg_listings":[{"title":"Programação",'
                '"start_timestamp":1,"stop_timestamp":2}]}'
                ).encode('latin-1')

        @contextlib.contextmanager
        def opener(url):
            yield io.BytesIO(body)
        direct = XtreamDirect(opener)
        raw, parsed = direct._request(
            {'base': 'http://guia.example',
             'auth': {'username': 'u', 'password': 'p'}},
            'get_short_epg', stream_id=1)
        self.assertEqual(parsed['epg_listings'][0]['title'],
                         'Programação')


class GradeClienteNaoPerpetua(unittest.TestCase):
    def test_grade_vazia_revalida_e_cap_reagenda(self):
        from pathlib import Path
        html = Path('server.py').read_text(encoding='utf-8')
        # Entrada vazia da grade expira em 12s (camada OSD) e o teto
        # de 22/min reagenda em vez de parar ate o usuario mexer.
        osd = Path('cinema_fullscreen_osd.py').read_text(
            encoding='utf-8')
        self.assertTrue('entry.rows.length?60000:12000' in osd)
        self.assertTrue('gradeCount>=22){gradeTimer=setTimeout' in html)


FIRST='https://fixture.invalid/one.xml'
SECOND='https://fixture.invalid/two.xml'
def fixture(cid,name,title):
    return ('<tv><channel id="%s"><display-name>%s</display-name></channel>'
            '<programme channel="%s" start="20270101000000 +0000" stop="20270101010000 +0000"><title>%s</title></programme></tv>'
            %(cid,name,cid,title)).encode()
WINDOW=(1798761600,1798772400)

class MultiFeedCoverageTests(unittest.TestCase):
    def test_weak_cross_feed_conflict_and_later_exact_id(self):
        @contextlib.contextmanager
        def opener(url):
            yield io.BytesIO(fixture('id1' if url==FIRST else 'id2','Canal Local','Primeiro' if url==FIRST else 'Segundo'))
        with contextlib.closing(XmltvGuide(opener)) as g:
            self.assertEqual(g.get('a','r',[FIRST,SECOND],'',('Canal Local',),*WINDOW),[])
            self.assertEqual(g.get('a','r',[FIRST,SECOND],'id2',('Canal Local',),*WINDOW)[0]['title'],'Segundo')
            self.assertEqual(g.get('other','r',[FIRST,SECOND],'id2',('Canal Local',),*WINDOW,cached_only=True),[])
    def test_overlong_ambiguous_candidate_set_never_guesses(self):
        declarations=''.join('<channel id="c%d"><display-name>Canal Local</display-name></channel>'%i
                             for i in range(1025))
        rows=('<programme channel="c0" start="20270101000000 +0000" stop="20270101010000 +0000"><title>Primeiro</title></programme>'
              '<programme channel="c1024" start="20270101000000 +0000" stop="20270101010000 +0000"><title>Último</title></programme>')
        raw=('<tv>'+declarations+rows+'</tv>').encode()
        with self.assertRaises(ValueError):
            parse_stream(io.BytesIO(raw),'',('Canal Local',),start=WINDOW[0],end=WINDOW[1])
        @contextlib.contextmanager
        def opener(url):yield io.BytesIO(raw)
        with contextlib.closing(XmltvGuide(opener)) as g:
            self.assertEqual(g.get('a','r',[FIRST],'',('Canal Local',),*WINDOW),[])
            self.assertEqual(g.get('a','r',[FIRST],'c1024',('Canal Local',),*WINDOW)[0]['title'],'Último')

    def test_429_respects_retry_after_even_when_background_refresh_requested(self):
        calls=[]
        @contextlib.contextmanager
        def opener(url):
            calls.append(url)
            raise cj.TemporaryCatalogError('fixture',429,'120')
            yield
        with contextlib.closing(XmltvGuide(opener)) as g:
            clock=[100.]
            with mock.patch('xmltv_guide.time.monotonic',side_effect=lambda:clock[0]):
                for i in range(2):
                    g.prefetch('a','r',[FIRST],*WINDOW)
                    self.assertEqual(g.get('a','r',[FIRST],'id',('Canal',),*WINDOW),[])
                    clock[0]+=20
                self.assertEqual(len(calls),1)
                clock[0]+=121
                g.prefetch('a','r',[FIRST],*WINDOW)
                self.assertEqual(len(calls),2)
    def test_eight_explicit_feeds_do_not_displace_authorized_account_xmltv(self):
        from catalog_store import m3u_epg_sources
        explicit=['https://fixture.invalid/feed%d.xml'%n for n in range(8)]
        feeds=m3u_epg_sources('#EXTM3U x-tvg-url="'+','.join(explicit)+'"',
                              'https://fixture.invalid/get.php?username=demo&password=private')
        self.assertEqual(feeds[:8],explicit)
        self.assertEqual(len(feeds),9)
        self.assertIn('/xmltv.php?',feeds[-1])

    def test_m3u_alias_ids_only_affect_guide_not_stream_identity(self):
        data=b'#EXTM3U x-tvg-url="guide.xml"\n#EXTINF:-1 epg-id="Band.SP" group-title="TV",Band SP\nhttps://fixture.invalid/live/1.ts\n'
        from catalog_store import iter_m3u
        rows=list(iter_m3u(io.BytesIO(data),source_url='https://fixture.invalid/list.m3u'))
        self.assertEqual(rows[0][1],'live')
        self.assertEqual(rows[0][6],'Band.SP')
        self.assertEqual(rows[0][7],'https://fixture.invalid/live/1.ts')

    def test_xtream_full_is_real_last_fallback_not_channel_probe_on_429(self):
        from xtream_direct import XtreamDirect
        now=1798762000
        source={'base':'https://fixture.invalid','auth':{'username':'fixture','password':'fixture'}}
        x=XtreamDirect(lambda url:None)
        item={'id':'17','name':'Band SP','category_name':'TV','_provider_metadata':{'epg_channel_id':'band.sp'}}
        data={'epg_listings':[{'title':'Jornal real','start_timestamp':now-60,'stop_timestamp':now+1800}]}
        with mock.patch.object(x,'resolve_item',return_value=item),mock.patch.object(x,'_xmltv_programs',return_value=[]),mock.patch.object(x,'_cached',side_effect=[{'epg_listings':[]},data]) as q:
            self.assertEqual(x.epg('o','r',source,'2','17',now=now)[0]['title'],'Jornal real')
            self.assertEqual([c.args[3] for c in q.call_args_list],['get_short_epg','get_simple_data_table'])
            self.assertTrue(all(c.kwargs['stream_id']=='17' for c in q.call_args_list))
        with mock.patch.object(x,'resolve_item',return_value=item),mock.patch.object(x,'_xmltv_programs',return_value=[]),mock.patch.object(x,'_cached',side_effect=cj.TemporaryCatalogError('fixture',429,'120')) as q:
            self.assertEqual(x.epg('o','r',source,'2','17',now=now),[])
            self.assertEqual(q.call_count,1)
        x.xmltv.close()


if __name__ == '__main__':
    unittest.main()
