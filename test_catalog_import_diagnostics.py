import contextlib
import io
import json
import os
import socket
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import urlsplit

from catalog_jobs import CatalogJobs, open_catalog
from xtream_sync import ProviderCatalogHTTP
from test_xtream_sync import Fixture

M3U=b'#EXTM3U\n#EXTINF:-1 group-title="Cinema",Filme A\nhttp://media.example.invalid/movie/demo/key/1.mp4\n'
URL='http://example.invalid/get.php?username=fixture&password=secret&type=m3u_plus&output=mpegts'

class ImportDiagnosticsTests(unittest.TestCase):
    def test_explicit_public_redirect_does_not_copy_credentials(self):
        old=MagicMock(); new=MagicMock()
        old.getresponse.return_value.status=302
        old.getresponse.return_value.getheader.return_value='https://cdn.example.invalid/snapshot?ticket=issued'
        new.getresponse.return_value.status=200
        new.getresponse.return_value.getheader.return_value='identity'
        with patch('catalog_jobs.socket.getaddrinfo',return_value=[(None,None,None,None,('198.50.100.1',80))]), patch('catalog_jobs.http.client.HTTPConnection',return_value=old), patch('catalog_jobs.http.client.HTTPSConnection',return_value=new), patch.dict(os.environ,WV_CATALOG_USER_AGENT='Test IPTV Player'):
            with open_catalog(URL,follow_m3u_redirects=True,allow_public_redirects=True) as stream:
                self.assertEqual(stream.source_url,'https://cdn.example.invalid/snapshot?ticket=issued')
            self.assertEqual(new.request.call_args.args[1],'/snapshot?ticket=issued')
            self.assertEqual(new.request.call_args.kwargs['headers']['User-Agent'],'Test IPTV Player')

    def test_dns_reason_logged_without_credentials(self):
        buffer=io.StringIO()
        with patch('catalog_jobs.socket.getaddrinfo',side_effect=socket.gaierror(-2,'secret fixture')), contextlib.redirect_stderr(buffer):
            with self.assertRaises(ValueError) as e:
                with open_catalog(URL): pass
        self.assertEqual(e.exception.code,'dns')
        self.assertNotIn('secret',buffer.getvalue())
        log=json.loads(buffer.getvalue().splitlines()[-1]); self.assertEqual((log['stage'],log['code']),('fetch','dns'))

    def test_m3u_only_provider_404_api_uses_original_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            @contextlib.contextmanager
            def opener(url):
                calls.append(urlsplit(url).path)
                if urlsplit(url).path=='/player_api.php':raise ProviderCatalogHTTP(404)
                yield io.BytesIO(M3U)
            jobs=CatalogJobs(tmp+'/db.sqlite',opener=opener,complete_xtream=True)
            job=jobs.enqueue('owner',URL)
            with patch('xtream_sync.sync_request_gap',return_value=0): self.assertTrue(jobs.process_one())
            state=jobs.status('owner',job['id'],progress_detail=True)
            self.assertEqual(state['state'],'ready',state)
            self.assertEqual(calls,['/player_api.php','/get.php'])

    def test_auth_403_fallback_m3u_and_specific_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            @contextlib.contextmanager
            def opener(url):
                calls.append(urlsplit(url).path)
                raise ProviderCatalogHTTP(403)
                yield
            jobs=CatalogJobs(tmp+'/db.sqlite',opener=opener,complete_xtream=True)
            job=jobs.enqueue('owner',URL)
            with patch('xtream_sync.sync_request_gap',return_value=0): jobs.process_one()
            with jobs.store.connect() as db: state=jobs._panel_failure(db,'owner')
            self.assertEqual(state['failure_code'],'upstream_403')
            self.assertIn('autenticação Xtream',state['failure_reason'])
            self.assertIn('HTTP 403',state['failure_reason'])
            self.assertEqual(calls,['/player_api.php','/get.php'])

    def test_two_new_origins_independent_of_initial_catalog(self):
        fixture=Fixture()
        with tempfile.TemporaryDirectory() as tmp:
            @contextlib.contextmanager
            def opener(url):
                parsed=urlsplit(url)
                if parsed.hostname=='example.invalid':
                    with fixture.open(url) as stream:yield stream
                elif parsed.path=='/player_api.php':raise ProviderCatalogHTTP(404)
                else:yield io.BytesIO(M3U.replace(b'Filme A', ('Filme '+parsed.hostname).encode()))
            jobs=CatalogJobs(tmp+'/db.sqlite',opener=opener,complete_xtream=True)
            first=jobs.enqueue('owner',URL)
            with patch('xtream_sync.sync_request_gap',return_value=0):
                jobs.process_one()
                self.assertTrue(jobs.status('owner',first['id'],progress_detail=True)['ready'])
                for host in ('second.example.invalid','third.example.invalid'):
                    added=jobs.add_playlist('owner',host,URL.replace('example.invalid',host))
                    jobs.process_one()
                    self.assertTrue(jobs.status(added['playlist'],added['id'],progress_detail=True)['ready'])
            self.assertTrue(jobs.status('owner',first['id'],progress_detail=True)['ready'])
            self.assertEqual(len(jobs.playlist_rows('owner')),3)

    def test_public_redirect_still_blocks_private_and_tls_downgrade(self):
        for target,private in [('http://internal.example.invalid/list',True),('http://cdn.example.invalid/list',False)]:
            old=MagicMock(); old.getresponse.return_value.status=307
            old.getresponse.return_value.getheader.return_value=target
            src=URL if private else URL.replace('http:', 'https:')
            addresses=[[(None,None,None,None,('198.50.100.1',80))]]
            if private:addresses.append([(None,None,None,None,('127.0.0.1',80))])
            with patch('catalog_jobs.socket.getaddrinfo',side_effect=addresses),patch('catalog_jobs.http.client.HTTPConnection',return_value=old) as http,patch('catalog_jobs.http.client.HTTPSConnection',return_value=old) as https:
                with self.assertRaises(ValueError) as error:
                    with open_catalog(src,follow_m3u_redirects=True,allow_public_redirects=True):self.fail('unsafe redirect')
                self.assertEqual(error.exception.code,'redirect_blocked')
                self.assertEqual(http.call_count+https.call_count,1)

    def test_ttfb_timeout_is_configurable_and_bounded(self):
        conn=MagicMock(); conn.getresponse.side_effect=TimeoutError('contains secret')
        with patch('catalog_jobs.socket.getaddrinfo',return_value=[(None,None,None,None,('198.50.100.1',80))]),patch('catalog_jobs.http.client.HTTPConnection',return_value=conn) as request,patch.dict(os.environ,WV_CATALOG_CONNECT_TIMEOUT_SECONDS='45'):
            with self.assertRaises(ValueError):
                with open_catalog(URL):pass
            self.assertEqual(request.call_args.kwargs['timeout'],45)

    def test_redirected_host_429_is_persisted_for_both_hosts_without_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            jobs=CatalogJobs(tmp+'/db.sqlite',complete_xtream=True)
            first=MagicMock(); first.getresponse.return_value.status=302
            first.getresponse.return_value.getheader.return_value='https://cdn.example.invalid/player_api.php?ticket=issued'
            dest=MagicMock(); dest.getresponse.return_value.status=429
            dest.getresponse.return_value.getheader.return_value='900'
            job=jobs.enqueue('owner',URL)
            with patch('catalog_jobs.socket.getaddrinfo',return_value=[(None,None,None,None,('198.50.100.1',80))]),patch('catalog_jobs.http.client.HTTPConnection',return_value=first) as origin,patch('catalog_jobs.http.client.HTTPSConnection',return_value=dest) as redirected,patch('catalog_jobs.sync_request_gap',return_value=0),patch('xtream_sync.sync_request_gap',return_value=0):
                jobs.process_one()
                self.assertEqual((origin.call_count,redirected.call_count),(1,1))
            with jobs.store.connect() as db:
                hosts={r[0] for r in db.execute('SELECT host FROM catalog_host_cooldown')}
            self.assertEqual({h.split('#')[0] for h in hosts},
                             {'example.invalid:80','cdn.example.invalid:443'})
            self.assertEqual(jobs.status('owner',job['id'],progress_detail=True)['error_code'],'upstream_429')
