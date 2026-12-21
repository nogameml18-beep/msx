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
