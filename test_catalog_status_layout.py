"""Measure the generated Cinema HTML in Chromium without an external provider."""
import re
import unittest

from playwright.sync_api import sync_playwright
import server


class CatalogStatusLayoutTests(unittest.TestCase):
    def test_count_column_and_status_band_do_not_overlap(self):
        asset=server.ASSETS['msx-tv.html']
        self.assertIn("el('span','wvCategoryText',name)",asset)
        self.assertIn('main.appendChild(status);main.appendChild(viewport)',asset)
        css=''.join(re.findall(r'<style[^>]*>.*?</style>',asset,re.S))
        fixture=css+'''<body class="wvUnifiedLive wvUnifiedSkin">
<section class="wvUnifiedShell"><aside class="liveCategories" style="width:165px;height:auto">
<button id="long" class="categoryButton"><span class="wvCategoryLabel"><span class="wvCategoryText">Uma categoria extraordinariamente extensa com vários títulos</span></span><small class="wvCategoryNumber">2.000.000</small></button>
<button id="short" class="categoryButton"><span class="wvCategoryLabel"><span class="wvCategoryText">Curta</span></span><small class="wvCategoryNumber">12</small></button>
</aside></section>
<section class="wvVodCatalog" style="position:relative;height:460px"><section class="wvVodMain"><header class="wvVodEditorial"></header>
<p class="wvVodStatus" role="status">Catálogo indisponível no momento.</p><div class="wvVodViewport"><div class="wvVodTrack"><article class="wvVodRow">Primeiro título</article></div></div>
</section></section></body>'''
        with sync_playwright() as pw:
            browser=pw.chromium.launch(args=['--no-sandbox'])
            try:
                for width,height in ((960,540),(1280,720),(1920,1080)):
                    with self.subTest(width=width,height=height):
                        page=browser.new_page(viewport={'width':width,'height':height})
                        page.set_content(fixture)
                        model=page.evaluate("""() => {
                          const q = s => document.querySelector(s);
                          const r = s => q(s).getBoundingClientRect();
                          const t=q('#long .wvCategoryText');
                          return {textRight:r('#long .wvCategoryText').right,
                            longLeft:r('#long .wvCategoryNumber').left,longRight:r('#long .wvCategoryNumber').right,
                            numberOuterWidth:r('#long .wvCategoryNumber').width,
                            numberTextWidth:q('#long .wvCategoryNumber').scrollWidth,
                            shortRight:r('#short .wvCategoryNumber').right,
                            truncates:t.scrollWidth>t.clientWidth,
                            statusBottom:r('.wvVodStatus').bottom,editorEnd:r('.wvVodEditorial').bottom,
                            statusTop:r('.wvVodStatus').top,gradeStart:r('.wvVodViewport').top,
                            statusPos:getComputedStyle(q('.wvVodStatus')).position};
                        }""")
                        self.assertTrue(model['truncates'],model)
                        self.assertLess(model['textRight'],model['longLeft'],model)
                        self.assertLessEqual(model['numberTextWidth'],model['numberOuterWidth']+1,model)
                        self.assertAlmostEqual(model['longRight'],model['shortRight'],delta=1)
                        self.assertEqual(model['statusPos'],'static')
                        self.assertGreaterEqual(model['statusTop']+1,model['editorEnd'])
                        self.assertGreaterEqual(model['gradeStart']+1,model['statusBottom'])
                        page.locator('.wvVodStatus').evaluate('(el)=>el.hidden=true')
                        self.assertAlmostEqual(page.locator('.wvVodViewport').bounding_box()['y'],
                                               page.locator('.wvVodEditorial').bounding_box()['y']+page.locator('.wvVodEditorial').bounding_box()['height'],
                                               delta=1)
                        page.close()
            finally:
                browser.close()
