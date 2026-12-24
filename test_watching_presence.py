"""Contrato do heartbeat de reprodução (Monitoramento) nos bundles."""
import os
import unittest

os.environ.setdefault('WV_DB', '/tmp/wv-watching-presence-test.sqlite3')

import cinema_watching_presence as presence


class WatchingPresenceApplyTests(unittest.TestCase):
    def test_apply_injects_once_before_presence_anchor(self):
        html = '<script>function wvPresenceRequest(s,action){}</script>'
        out = presence.apply(html)
        self.assertEqual(out.count(presence.MARKER), 1)
        self.assertLess(out.index(presence.MARKER),
                        out.index('function wvPresenceRequest'))
        self.assertEqual(presence.apply(out), out)

    def test_apply_fails_loudly_when_anchor_changes(self):
        with self.assertRaises(ValueError):
            presence.apply('<script></script>')

    def test_script_never_sends_credentials_or_urls(self):
        script = presence.SCRIPT
        self.assertIn("fetch('/api/presence/watching'", script)
        self.assertIn("Authorization:'Bearer '+auth", script)
        for forbidden in ('item.url', 'chosen.url', 'password', 'username',
                          'parental_grant', 'item.token'):
            self.assertNotIn(forbidden, script)

    def test_script_reports_preview_fullscreen_and_vod_surfaces(self):
        script = presence.SCRIPT
        for surface in ("surface:'preview'", "'fullscreen'", "'vod'",
                        'selectedRaw'):
            self.assertIn(surface, script)


class WatchingPresenceBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.assets = server.ASSETS

    def test_cinema_bundles_carry_heartbeat(self):
        # /tv (web + Android WebView), /msx/cinema e MSX classic.
        for name in ('msx-tv.html', 'msx-cinema.html', 'msx-classic.html'):
            with self.subTest(asset=name):
                self.assertEqual(
                    self.assets[name].count(presence.MARKER), 1)

    def test_legacy_windows_roku_snapshot_untouched(self):
        self.assertNotIn(presence.MARKER,
                         self.assets['tv-layout-legacy.html'])


if __name__ == '__main__':
    unittest.main()
