import unittest

from playlist_sync_http import status_payload


class PlaylistSyncStatusTests(unittest.TestCase):
    def test_unmanaged_has_fast_path_without_fictitious_counts(self):
        result = status_payload(None)
        self.assertFalse(result['managed'])
        self.assertEqual(result['state'], 'idle')
        self.assertIsNone(result['progress'])
        self.assertEqual(result['counts'], {})

    def test_running_new_list_never_exposes_old_list_counts(self):
        result = status_payload({'id': 'new', 'state': 'running', 'phase': 'indexing_live',
                                 'progress_percent': 100, 'counts': {'live': 12, 'movies': 0},
                                 'active_revision': 'old'})
        self.assertEqual(result['state'], 'indexing_live')
        self.assertEqual(result['sync_revision'], 'new')
        self.assertEqual(result['counts'], {'live': 12, 'movies': 0})
        self.assertEqual(result['progress'], 99)

    def test_ready_uses_actual_revision_and_progress(self):
        result = status_payload({'id': 'new', 'state': 'ready', 'active_revision': 'published',
                                 'counts': {'series': 192, 'categories': 7}})
        self.assertEqual(result['sync_revision'], 'published')
        self.assertEqual(result['progress'], 100)

    def test_stale_or_incoherent_ready_never_releases_gate(self):
        result = status_payload({'id': 'new', 'state': 'ready', 'ready': False,
                                 'active_revision': 'old'})
        self.assertEqual(result['state'], 'finalizing')
        self.assertNotEqual(result['progress'], 100)

    def test_raw_errors_and_non_counts_never_leave_the_server(self):
        result = status_payload({'id': 'new', 'state': 'failed', 'error_code': 'http_401',
                                 'message': 'http://user:password@private.invalid/',
                                 'counts': {'live': -2, 'categories': True, 'movie': '4',
                                            'debug': 'private'}})
        self.assertEqual(result['state'], 'error')
        self.assertEqual(result['counts'], {})
        self.assertIn('401', result['error_message'])
        self.assertNotIn('password', str(result))


class PlaylistSyncRouteTests(unittest.TestCase):
    def setUp(self):
        import test_catalog_api
        harness = test_catalog_api.ApiTests()
        harness.setUp()
        self.addCleanup(harness.tearDown)
        self.post = harness.post

    def device(self):
        import time
        import server
        status, row, _ = self.post('/api/device/register', {})
        self.assertEqual(status, 200)
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',
                       (int(time.time()) + 3600, row['code']))
        return row

    def test_access_control_and_no_source_override(self):
        import server
        d = self.device()
        self.assertEqual(self.post('/api/sync/status', {})[0], 401)
        self.assertEqual(self.post('/api/sync/start', {'token': d['token'], 'url': 'invalid'})[0], 400)
        self.assertEqual(self.post('/api/sync/status', {'token': d['token']})[1]['state'], 'idle')
        with server.connect() as db:
            db.execute('UPDATE devices SET blocked=1 WHERE code=?', (d['code'],))
        self.assertEqual(self.post('/api/sync/status', {'token': d['token']})[0], 403)

    def test_panel_job_joins_and_fast_path_follows_atomic_revision(self):
        import server
        d = self.device()
        catalog = server.CATALOG_V3
        first = catalog.enqueue(d['code'], 'https://example.invalid/a.m3u')
        self.assertTrue(catalog.process_one())
        code, a, _ = self.post('/api/sync/start', {'token': d['token']})
        self.assertEqual((code, a['state'], a['counts']['movies']), (200, 'ready', 1))
        second = catalog.enqueue(d['code'], 'https://example.invalid/b.m3u')
        for _ in range(2):
            code, pending, _ = self.post('/api/sync/start', {'token': d['token']})
            self.assertEqual((code, pending['state'], pending['sync_id']), (200, 'connecting', second['id']))
            self.assertNotIn('movies', pending['counts'])
        with catalog.store.connect() as db:
            self.assertEqual(catalog._active(db, d['code'])['id'], a['sync_revision'])
        self.assertTrue(catalog.process_one())
        code, b, _ = self.post('/api/sync/status', {'token': d['token']})
        self.assertEqual((code, b['state'], b['counts']['live']), (200, 'ready', 1))
        self.assertNotEqual(a['sync_revision'], b['sync_revision'])
        self.assertNotEqual(first['id'], second['id'])


    def test_ready_publication_between_status_reads_reconciles_selection(self):
        from unittest.mock import patch
        import server
        d = self.device()
        catalog = server.CATALOG_V3
        catalog.enqueue(d['code'], 'https://example.invalid/old.m3u')
        self.assertTrue(catalog.process_one())
        old = self.post('/api/sync/start', {'token':d['token'],'cache_first':True})[1]
        for named in (False, True):
            pending = (catalog.add_playlist(d['code'],'Lista nova','https://example.invalid/named.m3u',apply=True)
                       if named else catalog.enqueue(d['code'],'https://example.invalid/new.m3u'))
            warm = self.post('/api/sync/start', {'token':d['token'],'cache_first':True})[1]
            self.assertEqual(warm['sync_revision'],old['sync_revision'])
            self.assertTrue(warm['previous_catalog_in_use'])
            original = catalog.status
            complete = []
            def finish_before_status(*args,**kwargs):
                if not complete:
                    complete.append(catalog.process_one())
                return original(*args,**kwargs)
            with patch.object(catalog,'status',side_effect=finish_before_status):
                status, published, _ = self.post('/api/sync/status', {'token':d['token']})
            self.assertEqual(complete,[True])
            self.assertEqual((status,published['state']),(200,'ready'))
            self.assertNotEqual(published['sync_revision'], old['sync_revision'])
            self.assertEqual(published['sync_id'],pending['id'])
            self.assertFalse(published.get('previous_catalog_in_use',False))
            current = self.post('/api/sync/start',{'token':d['token'],'cache_first':True})[1]
            self.assertEqual(current['sync_revision'],published['sync_revision'])
            self.assertFalse(current.get('previous_catalog_in_use',False))
            old = current

    def test_activation_and_sync_track_first_named_list_without_apply_job(self):
        import time
        import server
        catalog=server.CATALOG_V3
        client=self.device()
        other=self.device()
        code, token=client['code'],client['token']
        catalog.enqueue(other['code'],'https://example.invalid/unrelated.m3u')
        job=catalog.add_playlist(code,'Lista nova','https://example.invalid/new.m3u',apply=False)
        with catalog.store.connect() as db:
            db.execute("UPDATE import_jobs SET state='running' WHERE id=?",(job['id'],))
            db.execute('INSERT INTO catalog_import_wait VALUES (?,?)',(job['id'],time.time()+23))
        license=self.post('/api/device/status',{'token':token,'entry_diagnostics':True})[1]
        self.assertEqual((license['status'],license['catalog_state'],license['sync_supported']),
                         ('active','loading',True))
        for path in ('/api/sync/start','/api/sync/status'):
            data=self.post(path,{'token':token,'cache_first':True})[1]
            self.assertEqual((data['state'],data['sync_id']),('waiting_rate_limit',job['id']))
            self.assertGreater(data['retry_after_seconds'],0)
            self.assertNotIn('example.invalid',str(data))
        catalog.remove_playlist(code,job['playlist'])
        self.assertEqual(self.post('/api/sync/status',{'token':token})[1]['state'],'idle')

    def test_legacy_xtream_category_miss_respects_shared_host_cooldown(self):
        import contextlib
        from urllib.parse import parse_qs, urlsplit
        import server
        from test_xtream_sync import Fixture
        from xtream_sync import ProviderCatalogHTTP, queued_refresh_source
        d = self.device()
        catalog = server.CATALOG_V3
        provider = Fixture()
        catalog.complete_xtream = False
        catalog.opener = catalog.direct.opener = provider.open
        catalog.enqueue(d['code'], queued_refresh_source(provider.source))
        self.assertTrue(catalog.process_one())
        revision = catalog.direct_source(d['code'])[0]
        catalog.complete_xtream = True
        catalog.direct.catalog_opener = catalog._open_xtream_catalog_page
        catalog.direct.invalidate(d['code'])
        hits = []

        @contextlib.contextmanager
        def throttled(url):
            hits.append(parse_qs(urlsplit(url).query).get('action',[None])[0])
            raise ProviderCatalogHTTP(429)
            yield

        catalog.direct.opener = throttled
        fields = {'token':d['token'], 'version':revision, 'kind':'live'}
        code, body, _ = self.post('/api/device/xtream/categories', fields)
        self.assertEqual(code,429)
        self.assertGreaterEqual(body['retry_after_ms'],5000)
        code, body, _ = self.post('/api/device/xtream/page', dict(fields,category='1'))
        self.assertEqual(code,429)
        self.assertGreaterEqual(body['retry_after_ms'],4000)
        self.assertEqual(hits,['get_live_categories'])

    def test_managed_xtream_is_queued_and_served_from_published_snapshot(self):
        import server
        from xtream_sync import queued_refresh_source
        from test_xtream_sync import Fixture
        d = self.device()
        catalog = server.CATALOG_V3
        provider = Fixture()
        catalog.complete_xtream = True
        catalog.direct.opener = provider.open
        catalog.direct.account_opener = provider.open
        provider.answers[('get_live_categories','')][1]['category_name'] = '✨ UFC/COMBATE [DUB.]'
        job = catalog.enqueue(d['code'], queued_refresh_source(provider.source))
        session = {'token': d['token']}
        self.assertEqual(self.post('/api/sync/start', session)[1]['sync_id'], job['id'])
        self.assertFalse(provider.calls)
        self.assertTrue(catalog.process_one())
        code, ready, _ = self.post('/api/sync/status', session)
        self.assertEqual((code, ready['state'], ready['counts']), (200, 'ready',
                         {'live': 3, 'movies': 3, 'series': 3, 'categories': 6}))
        before = list(provider.calls)
        query = dict(session, version=ready['sync_revision'], kind='live', category_keys=True)
        code, entries, _ = self.post('/api/device/xtream/categories', query)
        self.assertEqual(code, 200)
        key = next(row['cat_key'] for row in entries if row['display_name'] == '✨ UFC/COMBATE [DUB.]')
        code, page, _ = self.post('/api/device/xtream/page', dict(query,cat_key=key))
        self.assertEqual((code,[row['id'] for row in page['items']]), (200,['3']))
        self.assertEqual(self.post('/api/device/xtream/page',dict(query,cat_key=key,category='1'))[0],400)
        self.assertEqual(provider.calls, before)
        self.assertEqual(self.post('/api/sync/start',dict(session,refresh=True))[1]['state'],'connecting')
        self.assertEqual(provider.calls, before)
        self.assertTrue(catalog.process_one())
        refreshed=self.post('/api/sync/status',session)[1]
        self.assertEqual(refreshed['state'],'ready')
        self.assertNotEqual(refreshed['sync_revision'],ready['sync_revision'])
        self.assertEqual(self.post('/api/device/xtream/page',dict(query,version=refreshed['sync_revision'],cat_key=key))[0],400)


if __name__ == '__main__':
    unittest.main()
