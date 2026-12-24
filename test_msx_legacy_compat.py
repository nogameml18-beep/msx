import unittest
from msx_legacy_compat import with_legacy_compat, POLYFILL, FALLBACK

class Legacy(unittest.TestCase):
    def test_polyfill_before_external(self):
        h=with_legacy_compat('<html><head><script src="https://msx.benzac.de/js/tvx-plugin.min.js"></script></head><body></body></html>')
        self.assertLess(h.index('Object.assign'), h.index('tvx-plugin'))
        self.assertIn('Array.prototype.includes', h)
        self.assertIn('TVXPluginTools={onReady', h)
    def test_idempotent(self):
        h=with_legacy_compat('<head></head>'); self.assertEqual(h, with_legacy_compat(h))
    def test_no_head(self):
        self.assertIn('Object.assign', with_legacy_compat('<body>x</body>'))
if __name__=='__main__': unittest.main()
