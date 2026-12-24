"""Frente C: DNS/anti-queda/failover com provedores falsos.

Cobre resolve_account (429 para, classificação honesta), DNS digitada
com failover na mesma revenda, refiltro do worker e refresh após queda.
"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from catalog_jobs import CatalogJobs, TemporaryCatalogError
from provider_registry import ProviderLoginError, resolve_account
from test_xtream_sync import Fixture

FIRST = 'http://first.example'
SECOND = 'http://second.example'
AUTH = {'username': 'fixture', 'password': 'segredo-fixture'}
OK = {'user_info': {'auth': 1, 'status': 'Active', 'max_connections': '2'}}
DENIED = {'user_info': {'auth': 0}}
INACTIVE = {'user_info': {'auth': 1, 'status': 'Expired'}}


class HttpError(Exception):
    def __init__(self, status, retry_after=None, profiles_tried=None):
        super().__init__('http %d' % status)
        self.status = status
        self.retry_after = retry_after
        if profiles_tried:
            self.profiles_tried = profiles_tried


def opener_for(behaviors, calls):
    @contextlib.contextmanager
    def opener(url):
        host = urlsplit(url).hostname
        calls.append(host)
        behavior = behaviors[host]
        if isinstance(behavior, Exception):
            raise behavior
        yield io.BytesIO(json.dumps(behavior).encode())
    return opener


def resolve(behaviors, urls=(FIRST, SECOND)):
    calls = []
    request = {'auth': dict(AUTH), 'urls': list(urls), 'output': 'm3u8'}
    return calls, lambda: resolve_account(request, opener_for(behaviors, calls))


class ResolveAccountTests(unittest.TestCase):
    def test_primary_down_variants_fail_over_to_secondary(self):
        for failure in (TimeoutError('t'), HttpError(503), HttpError(406),
                        HttpError(403, profiles_tried=['a', 'b', 'c']),
                        ConnectionError('c')):
            with self.subTest(failure=type(failure).__name__):
                calls, run = resolve({'first.example': failure,
                                      'second.example': OK})
                _url, base, account = run()
                self.assertEqual(base, SECOND)
                self.assertEqual(account['max_connections'], 2)
                self.assertEqual(calls, ['first.example', 'second.example'])

    def test_429_stops_immediately_with_retry_after(self):
        calls, run = resolve({'first.example': HttpError(429, retry_after='45'),
                              'second.example': OK})
        with self.assertRaises(ProviderLoginError) as ctx:
            run()
        self.assertEqual(ctx.exception.code, 'rate_limited')
        self.assertEqual(ctx.exception.status, 429)
        self.assertEqual(ctx.exception.retry_after, 45)
        self.assertEqual(calls, ['first.example'])  # nunca cascata

    def test_wrong_password_everywhere_is_unauthorized(self):
        calls, run = resolve({'first.example': DENIED, 'second.example': DENIED})
        with self.assertRaises(ProviderLoginError) as ctx:
            run()
        self.assertEqual(ctx.exception.code, 'unauthorized')
        self.assertEqual(calls, ['first.example', 'second.example'])
        self.assertNotIn('segredo-fixture', str(ctx.exception))
        self.assertNotIn('first.example', str(ctx.exception))

    def test_rejected_plus_unavailable_is_honest_unavailable(self):
        _calls, run = resolve({'first.example': HttpError(401),
                               'second.example': HttpError(503)})
        with self.assertRaises(ProviderLoginError) as ctx:
            run()
        self.assertEqual(ctx.exception.code, 'provider_unavailable')
        self.assertEqual(ctx.exception.status, 503)  # não o 401 vizinho

    def test_inactive_not_masked_by_unavailable(self):
        _calls, run = resolve({'first.example': INACTIVE,
                               'second.example': TimeoutError('t')})
        with self.assertRaises(ProviderLoginError) as ctx:
            run()
        self.assertEqual(ctx.exception.code, 'provider_unavailable')

    def test_inactive_plus_rejected_is_inactive(self):
        _calls, run = resolve({'first.example': INACTIVE,
                               'second.example': DENIED})
        with self.assertRaises(ProviderLoginError) as ctx:
            run()
        self.assertEqual(ctx.exception.code, 'account_inactive')

    def test_403_without_profile_cascade_is_rejected(self):
        _calls, run = resolve({'first.example': HttpError(403),
                               'second.example': HttpError(403)})
        with self.assertRaises(ProviderLoginError) as ctx:
            run()
        self.assertEqual(ctx.exception.code, 'unauthorized')
        self.assertEqual(ctx.exception.status, 403)


class CatalogFailoverTests(unittest.TestCase):
    def make_jobs(self, tmp, behaviors, calls, complete=False):
        fixture = Fixture()

        @contextlib.contextmanager
        def opener(url):
            u = urlsplit(url)
            calls.append((u.hostname, u.path,
                          parse_qs(u.query).get('action', [''])[0]))
            behavior = behaviors.get(u.hostname)
            if isinstance(behavior, Exception):
                raise behavior
            if u.path == '/get.php':
                yield io.BytesIO(b'#EXTM3U\n#EXTINF:-1 group-title="TV",Canal\n'
                                 b'https://example.invalid/live/1.m3u8\n')
                return
            action = parse_qs(u.query).get('action', [''])[0]
            if action:
                with fixture.open(url) as stream:
                    yield stream
                return
            yield io.BytesIO(json.dumps(behavior or OK).encode())

        jobs = CatalogJobs(Path(tmp) / 'catalog.sqlite3', opener=opener,
                           complete_xtream=complete)
        return jobs

    def test_typed_dns_first_but_failover_same_reseller(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls = []
            jobs = self.make_jobs(tmp, {'first.example': HttpError(503)}, calls)
            active = [FIRST, SECOND]
            jobs.scoped_provider_urls = lambda owner, group: list(active)
            job = jobs.enqueue_scoped_provider(
                'owner', 7, 'fixture', 'segredo-fixture', 'm3u8',
                origin_hint='first.example')
            self.assertTrue(jobs.process_one())
            state = jobs.status('owner', job['id'])
            self.assertEqual(state['state'], 'ready')
            self.assertEqual(jobs.direct_source('owner')[1]['base'], SECOND)
            auth_hosts = [h for h, p, a in calls if p == '/player_api.php' and not a]
            self.assertEqual(auth_hosts[0], 'first.example')  # digitada primeiro
            self.assertNotIn('second.example', state.get('message') or '')
            self.assertNotIn('segredo-fixture', json.dumps(state))

    def test_worker_refilters_disabled_dns_before_credential(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls = []
            jobs = self.make_jobs(tmp, {}, calls)
            active = [FIRST, SECOND]
            jobs.scoped_provider_urls = lambda owner, group: list(active)
            job = jobs.enqueue_scoped_provider(
                'owner', 7, 'fixture', 'segredo-fixture', 'm3u8',
                origin_hint='first.example')
            active[:] = [SECOND]  # digitada desativada após enfileirar
            self.assertTrue(jobs.process_one())
            self.assertEqual(jobs.status('owner', job['id'])['state'], 'ready')
            self.assertTrue(all(h == 'second.example' for h, _p, _a in calls))
            self.assertEqual(jobs.direct_source('owner')[1]['base'], SECOND)

    def _published_primary(self, tmp, behaviors, calls):
        jobs = self.make_jobs(tmp, behaviors, calls, complete=True)
        url = (FIRST + '/get.php?username=fixture&password=segredo-fixture'
               '&type=m3u_plus&output=m3u8')
        with patch('xtream_sync.sync_request_gap', return_value=0):
            job = jobs.enqueue('owner', url)
            self.assertTrue(jobs.process_one())
        self.assertEqual(jobs.status('owner', job['id'])['state'], 'ready')
        self.assertEqual(jobs.direct_source('owner')[1]['base'], FIRST)
        return jobs

    def test_refresh_after_primary_falls_uses_secondary_same_account(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls, behaviors = [], {}
            jobs = self._published_primary(tmp, behaviors, calls)
            revision_before = jobs.direct_source('owner')[0]
            behaviors['first.example'] = HttpError(503)
            jobs.refresh_provider_urls = lambda code, base: [FIRST, SECOND]
            calls.clear()
            with patch('xtream_sync.sync_request_gap', return_value=0):
                job = jobs.refresh_selected('owner')
                self.assertTrue(jobs.process_one())
            self.assertEqual(jobs.status('owner', job['id'])['state'], 'ready')
            revision, config = jobs.direct_source('owner')
            self.assertNotEqual(revision, revision_before)
            self.assertEqual(config['base'], SECOND)
            self.assertEqual(config['auth'], AUTH)  # mesma conta, só a DNS
            auth_hosts = [h for h, p, a in calls if p == '/player_api.php' and not a]
            self.assertEqual(auth_hosts, ['first.example', 'second.example'])

    def test_refresh_429_never_tries_secondary_and_keeps_primary(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls, behaviors = [], {}
            jobs = self._published_primary(tmp, behaviors, calls)
            behaviors['first.example'] = TemporaryCatalogError(
                'limitado', 429, '30')
            jobs.refresh_provider_urls = lambda code, base: [FIRST, SECOND]
            calls.clear()
            with patch('xtream_sync.sync_request_gap', return_value=0):
                job = jobs.refresh_selected('owner')
                self.assertTrue(jobs.process_one())
            state = jobs.status('owner', job['id'], progress_detail=True)
            self.assertEqual(state['state'], 'failed')
            self.assertEqual(state['error_code'], 'upstream_429')
            self.assertTrue(all(h == 'first.example' for h, _p, _a in calls))
            self.assertEqual(jobs.direct_source('owner')[1]['base'], FIRST)

    def test_refresh_disabled_primary_skipped_without_credential(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls, behaviors = [], {}
            jobs = self._published_primary(tmp, behaviors, calls)
            # Callback do servidor: atual desativada sai, ativa assume.
            jobs.refresh_provider_urls = lambda code, base: [SECOND]
            calls.clear()
            with patch('xtream_sync.sync_request_gap', return_value=0):
                job = jobs.refresh_selected('owner')
                self.assertTrue(jobs.process_one())
            self.assertEqual(jobs.status('owner', job['id'])['state'], 'ready')
            self.assertTrue(all(h == 'second.example' for h, _p, _a in calls))
            self.assertEqual(jobs.direct_source('owner')[1]['base'], SECOND)


if __name__ == '__main__':
    unittest.main()
