"""Player fatal audit: relay fairness, 429 scope, provider ports, LL-HLS."""
import sqlite3
import threading
import time
import unittest

from tv_media_relay import HlsSessions, rewrite_manifest, PREFIX


def parts(path):
    assert path.startswith(PREFIX)
    return path[len(PREFIX):].split('/')


class RelayFairnessTests(unittest.TestCase):
    def issue(self, media, device, owner, n=0):
        return parts(media.issue(device, 'digest-' + device, owner, 'rev', 'm3u',
                                 f'http://provider.example/live/{owner}/pass/{n}.m3u8'))

    def test_more_than_64_sessions_across_devices(self):
        media = HlsSessions()
        for n in range(80):
            self.issue(media, f'dev{n}', f'owner{n}')
        self.assertEqual(len(media.sessions), 80)

    def test_one_device_cannot_starve_another(self):
        media = HlsSessions(max_inflight=4, per_device_inflight=2,
                            per_owner_inflight=3, per_host_inflight=4,
                            queue_wait=0.2)
        ticket, root = self.issue(media, 'dev-a', 'owner-a')
        other, other_root = self.issue(media, 'dev-b', 'owner-b')
        with media.lease(ticket, root, lambda r: True):
            with media.lease(ticket, root, lambda r: True):
                # dev-a is at its own cap: a third lease queues and times out
                # honestly instead of taking the last global slots.
                with self.assertRaises(RuntimeError):
                    with media.lease(ticket, root, lambda r: True):
                        self.fail('per-device cap bypassed')
                # Another device still gets in immediately.
                with media.lease(other, other_root, lambda r: True):
                    pass

    def test_queued_lease_proceeds_when_slot_frees(self):
        media = HlsSessions(max_inflight=1, per_device_inflight=4,
                            per_owner_inflight=4, per_host_inflight=4,
                            queue_wait=5)
        ticket, root = self.issue(media, 'dev-a', 'owner-a')
        other, other_root = self.issue(media, 'dev-b', 'owner-b')
        entered = threading.Event()

        def waiter():
            with media.lease(other, other_root, lambda r: True):
                entered.set()

        with media.lease(ticket, root, lambda r: True):
            thread = threading.Thread(target=waiter)
            thread.start()
            time.sleep(0.15)
            self.assertFalse(entered.is_set(), 'queue jumped the global cap')
        thread.join(5)
        self.assertTrue(entered.is_set(), 'queued lease never proceeded')

    def test_global_session_cap_evicts_never_started_first(self):
        media = HlsSessions(max_sessions=3)
        first = self.issue(media, 'dev1', 'owner1')
        self.issue(media, 'dev2', 'owner2')
        self.issue(media, 'dev3', 'owner3')
        # Fourth issue evicts the oldest never-started grant, not a 429.
        self.issue(media, 'dev4', 'owner4')
        self.assertEqual(len(media.sessions), 3)
        with self.assertRaises(PermissionError):
            with media.lease(first[0], first[1], lambda r: True):
                self.fail('evicted grant still usable')


class CooldownScopeTests(unittest.TestCase):
    def test_playback_cooldown_key_is_owner_scoped(self):
        from types import SimpleNamespace
        from vod_remux_http import RelayAccess
        url = 'http://provider.example:8080/live/user/pass/1.ts'
        a = RelayAccess.playback_host_key(SimpleNamespace(owner='owner-a', device='dev-a'), url)
        b = RelayAccess.playback_host_key(SimpleNamespace(owner='owner-b', device='dev-b'), url)
        again = RelayAccess.playback_host_key(SimpleNamespace(owner='owner-a', device='dev-other'), url)
        self.assertNotEqual(a, b, 'one account 429 must not block another on same host')
        self.assertEqual(a, again, 'same account keeps one cooldown across devices')

    def test_persisted_media_cooldown_is_scope_scoped(self):
        from xtream_sync import media_host_retry_after, note_media_host_throttle
        db = sqlite3.connect(':memory:')
        connect = lambda: _Ctx(db)
        url = 'http://provider.example/live/user/pass/1.ts'
        note_media_host_throttle(connect, url, 60, scope='scope-a')
        self.assertGreater(media_host_retry_after(connect, url, scope='scope-a'), 0)
        self.assertEqual(media_host_retry_after(connect, url, scope='scope-b'), 0)

    def test_catalog_sync_scope_is_credential_scoped(self):
        from xtream_sync import SyncTransport
        a = SyncTransport._scope('http://provider.example:8080/get.php?username=alice&password=x&type=m3u_plus')
        b = SyncTransport._scope('http://provider.example:8080/get.php?username=bob&password=y&type=m3u_plus')
        same = SyncTransport._scope('http://provider.example:8080/player_api.php?username=alice&password=x&action=get_live_streams')
        self.assertNotEqual(a, b)
        self.assertEqual(a, same)
        self.assertNotIn('alice', a)
        self.assertNotIn('password', a)

    def test_artwork_cooldown_is_credential_scoped(self):
        from artwork_thumbs import ArtworkThumbs, ArtworkFailure
        calls = []

        def fetch(target):
            calls.append(target.hostname)
            raise ArtworkFailure(429, 30)

        thumbs = ArtworkThumbs(fetch=fetch)
        url = 'http://covers.example/poster.jpg'
        for _ in range(3):
            self.assertEqual(thumbs._convert(url, 320, ('alice', 'secret-a'))[0], 429)
        # Alice's host cooldown is armed; Bob's credentials must still try.
        before = len(calls)
        thumbs._convert(url, 320, ('bob', 'secret-b'))
        self.assertGreater(len(calls), before, 'artwork 429 leaked across credentials')


class _Ctx:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db

    def __exit__(self, *exc):
        self.db.commit()
        return False


class ProviderPortTests(unittest.TestCase):
    def test_typical_xtream_ports_accepted(self):
        from catalog_jobs import validate_url
        from provider_registry import base_url
        from artwork_thumbs import provider_url
        for port in (2052, 2053, 2082, 2083, 2086, 2087, 2095, 2096,
                     8001, 8081, 8082, 8880, 9000, 10000, 25461):
            validate_url(f'http://provider.example:{port}/get.php?username=u&password=p')
            self.assertIn(str(port), base_url(f'http://provider.example:{port}'))
            self.assertIsNotNone(provider_url(f'http://covers.example:{port}/p.jpg', ()))

    def test_dangerous_ports_still_rejected(self):
        from catalog_jobs import validate_url
        from provider_registry import base_url
        from artwork_thumbs import provider_url
        for port in (22, 25, 53, 2375, 3306, 5432, 6379, 11211, 27017):
            with self.assertRaises(ValueError):
                validate_url(f'http://provider.example:{port}/get.php')
            with self.assertRaises(ValueError):
                base_url(f'http://provider.example:{port}')
            self.assertIsNone(provider_url(f'http://covers.example:{port}/p.jpg', ()))

    def test_private_addresses_still_rejected(self):
        from tv_media_relay import public_addresses
        for host in ('127.0.0.1', '10.0.0.5', '192.168.1.1', '169.254.169.254', '::1'):
            with self.assertRaises(ValueError):
                public_addresses(host, 8880)


LL_HLS = b"""#EXTM3U
#EXT-X-VERSION:9
#EXT-X-TARGETDURATION:4
#EXT-X-SERVER-CONTROL:CAN-BLOCK-RELOAD=YES,PART-HOLD-BACK=1.0,CAN-SKIP-UNTIL=24.0
#EXT-X-PART-INF:PART-TARGET=1.0
#EXT-X-MEDIA-SEQUENCE:100
#EXT-X-MAP:URI="init.mp4"
#EXTINF:4.0,
seg100.m4s
#EXT-X-PART:DURATION=1.0,URI="seg101.1.m4s",INDEPENDENT=YES
#EXT-X-PART:DURATION=1.0,URI="seg101.2.m4s"
#EXT-X-PRELOAD-HINT:TYPE=PART,URI="seg101.3.m4s"
#EXT-X-RENDITION-REPORT:URI="720p.m3u8",LAST-MSN=101,LAST-PART=2
"""


class LowLatencyHlsTests(unittest.TestCase):
    def test_ll_hls_manifest_rewritten_not_rejected(self):
        registered = []

        def register(url, playlist):
            registered.append((url, playlist))
            return 'relay/' + url.rsplit('/', 1)[-1]

        out = rewrite_manifest(LL_HLS, 'http://provider.example/live/u/p/1080p.m3u8',
                               register).decode()
        self.assertIn('#EXT-X-PART:DURATION=1.0,URI="relay/seg101.1.m4s",INDEPENDENT=YES', out)
        self.assertIn('#EXT-X-PRELOAD-HINT:TYPE=PART,URI="relay/seg101.3.m4s"', out)
        self.assertIn('#EXT-X-RENDITION-REPORT:URI="relay/720p.m3u8",LAST-MSN=101,LAST-PART=2', out)
        self.assertIn('#EXT-X-SERVER-CONTROL:', out)
        self.assertIn('#EXT-X-PART-INF:PART-TARGET=1.0', out)
        self.assertNotIn('provider.example', out)
        # Rendition report target is a playlist; parts are segments.
        self.assertIn(('http://provider.example/live/u/p/720p.m3u8', True), registered)
        self.assertIn(('http://provider.example/live/u/p/seg101.1.m4s', False), registered)

    def test_delta_skip_tag_accepted(self):
        data = b'#EXTM3U\n#EXT-X-VERSION:9\n#EXT-X-TARGETDURATION:4\n#EXT-X-SKIP:SKIPPED-SEGMENTS=5\n#EXTINF:4,\nseg9.ts\n'
        out = rewrite_manifest(data, 'http://provider.example/x.m3u8',
                               lambda url, playlist: 'relay/seg9.ts').decode()
        self.assertIn('#EXT-X-SKIP:SKIPPED-SEGMENTS=5', out)

    def test_define_and_steering_still_rejected(self):
        for tag in ('#EXT-X-DEFINE:NAME="cdn",VALUE="https://x.example"',
                    '#EXT-X-CONTENT-STEERING:SERVER-URI="steer.json"'):
            data = f'#EXTM3U\n{tag}\n#EXTINF:4,\nseg.ts\n'.encode()
            with self.assertRaises(ValueError):
                rewrite_manifest(data, 'http://provider.example/x.m3u8',
                                 lambda url, playlist: 'relay/seg.ts')

    def test_blocking_reload_query_validated(self):
        from tv_media_relay import ll_hls_query
        self.assertEqual(ll_hls_query('_HLS_msn=101&_HLS_part=2'), '_HLS_msn=101&_HLS_part=2')
        self.assertEqual(ll_hls_query('_HLS_skip=YES'), '_HLS_skip=YES')
        self.assertEqual(ll_hls_query(''), '')
        for bad in ('_HLS_msn=-1', '_HLS_msn=1&_HLS_msn=2', 'evil=1',
                    '_HLS_skip=MAYBE', '_HLS_part=99999999999999999999'):
            with self.assertRaises(ValueError):
                ll_hls_query(bad)


class ClientContractTests(unittest.TestCase):
    """Static contracts for the embedded client (device proof stays manual)."""

    @classmethod
    def setUpClass(cls):
        cls.server = open('server.py', encoding='utf-8', errors='ignore').read()

    def slice(self, start, end):
        i = self.server.index(start)
        return self.server[i:self.server.index(end, i)]

    def test_panels_appended_inside_player_fullscreen(self):
        # TV fullscreen target is .player; panels on #play are invisible there.
        self.assertNotIn("$('play').appendChild(panel)", self.server)
        self.assertIn("querySelector('.player')", self.slice('function liveOsdPanel', 'function closeLiveOsdCard'))
        self.assertIn("querySelector('.player')", self.slice('function openLiveQuality', 'function switchLiveQuality'))

    def test_quality_switch_authorizes_before_detach(self):
        body = self.slice('function switchLiveQuality', 'function liveTime')
        self.assertNotIn('detachMedia(v);leaveLiveControls()', body)
        self.assertLess(body.index('opening.then'), body.index('play(next)'))

    def test_zap_authorizes_before_detach(self):
        body = self.slice('function commitLiveZap', 'function focusLiveList')
        self.assertNotIn('detachMedia(v);', body.split('opening.then')[0])

    def test_reload_renews_before_detach(self):
        body = self.slice('reloadFull:function()', 'health:function()')
        self.assertLess(body.index('renewLiveMedia'), body.index('detachMedia'))


if __name__ == '__main__':
    unittest.main()
