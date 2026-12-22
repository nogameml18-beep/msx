"""Dedicated MSX compact density: no scaling of video or remote coordinates."""
import unittest
from msx_cinema_shell import cinema_movie_polish

class CompactDensityTests(unittest.TestCase):
    def test_shell_adds_isolated_density_without_zooming_viewport(self):
        # The true generated asset has these transformation anchors.
        fixture = '<html><head><title>WhoVision</title></head><body>profile:profileId,native_video_url:url,\n  title:title,\n  if(!p.length)return \'\';\n  return (p[0].slice</body></html>'
        html = cinema_movie_polish(fixture)
        import re
        css = re.search(r'<style id="wvMsxCompactDensity">([\s\S]+?)</style>', html)
        self.assertIsNotNone(css)
        styles = css.group(1)
        self.assertNotRegex(styles, r'\b(?:zoom|transform|scale)\s*:')
        for name in ('.wvVodCardTitle', '.wvmd h1', '.homeHero h1', '.wvUnifiedShell .channelName', '.wvSeriesDetail'):
            self.assertIn(name, styles)
        self.assertIn('orientation:landscape', styles)

    def test_real_bundle_uses_compact_density_only_for_msx(self):
        import server
        self.assertIn('wvMsxCompactDensity',server.ASSETS['msx-cinema.html'])
        self.assertNotIn('wvMsxCompactDensity',server.ASSETS['msx-tv.html'])
        self.assertNotIn('wvMsxCompactDensity',server.ASSETS['tv-layout-legacy.html'])

if __name__ == '__main__':
    unittest.main()
