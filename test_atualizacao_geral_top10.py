"""Atualização geral visual: Top 10 referência + identidade em todo o app.

Confere HTML e Chromium real: bundle servido (/tv e /msx/cinema derivam dele),
a geometria do número outline ao lado do pôster nas larguras alvo e que
nenhuma regra/fluxo mudou (Home só Top 10, sem marca de terceiro)."""
import os
import unittest

os.environ.setdefault('WV_DB', '/tmp/wv-atualizacao-geral-test.sqlite3')


class AtualizacaoGeralTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.tv = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']
        cls.legacy = server.ASSETS['tv-layout-legacy.html']

    def test_applied_last_to_shared_bundle_only(self):
        from cinema_atualizacao_geral import STYLE
        self.assertIn('Atualização geral: identidade WhoVision', self.tv)
        self.assertIn('Atualização geral: identidade WhoVision', self.cinema)
        self.assertNotIn('Atualização geral: identidade WhoVision', self.legacy)
        # Por último: depois do refino de detalhes, para vencer no cascata.
        self.assertGreater(self.tv.index('Atualização geral'),
                           self.tv.index('wvmdTouch'))
        self.assertIn(STYLE.strip()[:60], self.tv)

    def test_top10_reference_layout_no_third_party_brand(self):
        from cinema_atualizacao_geral import STYLE
        for needle in ("'Top 10 Filmes'", "'Top 10 Séries'",
                       "el('span','rank',String(rank))", "b.appendChild(rankLabel)"):
            self.assertIn(needle, self.tv)
            self.assertIn(needle, self.cinema)
        self.assertNotIn('Netflix', self.tv)
        self.assertIn('width:64%!important;margin:0 0 0 36%', STYLE)
        self.assertIn('tile:nth-child(10)>.rank', STYLE)
        self.assertIn('font-size:calc(var(--wvRankCardW)*.45)', STYLE)
        self.assertIn('display:block!important;position:absolute!important', STYLE)
        self.assertIn('left:0!important', STYLE)
        self.assertNotIn('left:-', STYLE)
        self.assertIn('background:transparent!important;border:0!important', STYLE)

    def test_general_identity_all_screens(self):
        for needle in ('--wvAccent:#8b5cf6', '.wvUnifiedLive .channelButton.selected',
                       '.wvSeriesDetail .poster', 'input[type=search]',
                       '.wvHomePreload,.wvEntryProfiles,.wvCatalogSync',
                       'body.perf-lite', 'prefers-reduced-motion'):
            self.assertIn(needle, self.tv)

    def test_rules_unchanged(self):
        # Home só Top 10 (sem categorias/pessoais) e sem canais na Home:
        # O rank é movido visualmente sem alterar a ordem ou função dos tiles.
        self.assertIn('.homeCategories', self.tv)  # regra de ocultar segue
        self.assertIn('display:none!important', self.tv)
        from cinema_atualizacao_geral import STYLE
        self.assertNotIn('<script', STYLE)
        self.assertNotIn('Ao vivo', STYLE)


class Top10BrowserTests(unittest.TestCase):
    def setUp(self):
        from test_tv_home_profile_cache import HomeTvProfileCacheTests
        HomeTvProfileCacheTests.setUp(self)

    def open_page(self, **kwargs):
        from test_tv_home_profile_cache import HomeTvProfileCacheTests
        return HomeTvProfileCacheTests.open_page(self, **kwargs)

    def phone(self, size):
        from test_tv_mobile_portrait import MobilePortraitTests
        return MobilePortraitTests.phone(self, size)

    def test_real_home_ranks_and_full_posters_touch_and_remote(self):
        import json
        from playwright.sync_api import expect
        from tv_browser_test_setup import expect_home_focus, select_startup_profile
        cases=[('/tv',320,640,True),('/tv',390,844,True),('/tv',844,390,True),
               ('/tv',768,1024,True),('/tv',1280,720,False),
               ('/msx/cinema?from=msx',960,540,False),
               ('/msx/cinema?from=msx',1920,1080,False)]
        for path,width,height,touch in cases:
            with self.subTest(path=path,width=width,height=height):
                page=self.phone((390,844) if touch and width>height else (width,height)) if touch else self.open_page(user_agent='Mozilla/5.0 Android TV Chrome/120.0' if path=='/tv' else 'SMART-TV Tizen MSX')
                if not touch:
                    page.set_viewport_size({'width':width,'height':height})
                    page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(self.device['token'])+');localStorage.setItem("wv_device_token",'+json.dumps(self.device['token'])+');')
                else:
                    select_startup_profile(page)
                page.goto(self.origin+path)
                rails=page.locator('.homeRankings .rankRail')
                expect(rails).to_have_count(2)
                expect(page.locator('#wvHomePreload')).to_have_count(0,timeout=10000)
                if touch and width>height:
                    page.set_viewport_size({'width':width,'height':height})
                frame=page.locator('.homeRankings')
                expect(frame).to_have_css('background-color','rgba(0, 0, 0, 0)')
                expect(frame).to_have_css('border-top-width','0px')
                for rail in rails.all():
                    tiles=rail.locator('.tile')
                    expect(tiles).to_have_count(10)
                    self.assertEqual(tiles.locator('>.rank').all_text_contents(),[str(i) for i in range(1,11)])
                    # Fresh entry starts with the first ranks fully visible.
                    initial=rail.evaluate("""rail=>{
                      const v=rail.getBoundingClientRect(),tiles=rail.querySelectorAll('.tile');
                      return Array.prototype.slice.call(tiles,0,2).map(t=>{
                        const a=t.querySelector('.rank').getBoundingClientRect(),p=t.querySelector('.poster').getBoundingClientRect();
                        return a.left>=Math.max(0,v.left)-1&&p.right<=Math.min(innerWidth,v.right)+1
                      })
                    }""")
                    self.assertEqual(initial,[True,True],(width,initial))
                    for ordinal in range(10):
                        target=tiles.nth(ordinal)
                        if touch:
                            target.evaluate("e=>e.scrollIntoView({block:'nearest',inline:'start',behavior:'instant'})")
                        else:
                            if ordinal:page.keyboard.press('ArrowRight')
                            else:target.focus()
                            # Virtual remote focus is the source of truth for TV.
                            expect_home_focus(target)
                        page.wait_for_timeout(160)
                        dims=target.evaluate("""tile=>{
                         const rank=tile.querySelector('.rank'),poster=tile.querySelector('.poster'),
                           rail=tile.closest('.rankRail'),s=getComputedStyle(rank),rect=e=>e.getBoundingClientRect(),
                           t=rect(tile),r=rect(rank),p=rect(poster),v=rect(rail);
                         const text=document.createRange();text.selectNodeContents(rank);const glyph=text.getBoundingClientRect();
                         return {rank:rank.textContent,display:s.display,rankW:r.width,rankH:r.height,
                           glyphLeft:glyph.left,glyphRight:glyph.right,tileLeft:t.left,tileRight:t.right,
                           rankLeft:r.left,rankRight:r.right,posterLeft:p.left,ratio:p.width/p.height,
                           posterRight:p.right,railL:v.left,railR:v.right,viewport:innerWidth,
                           name:tile.getAttribute('aria-label'),rankDescription:tile.getAttribute('aria-description')}
                        }""")
                        if ordinal in (0,9):print('TOP10_GEOMETRY',width,height,dims,flush=True)
                        if not touch:expect(target.locator('.poster')).to_have_css('outline-color','rgb(255, 255, 255)')
                        self.assertNotEqual(dims['display'],'none',dims)
                        self.assertGreater(dims['rankW'],25,dims)
                        self.assertAlmostEqual(dims['ratio'],2/3,delta=.025,msg=str(dims))
                        self.assertGreaterEqual(dims['rankLeft'],max(dims['railL'],0)-2,dims)
                        self.assertGreaterEqual(dims['glyphLeft'],dims['railL']-1,dims)
                        self.assertLessEqual(dims['glyphRight'],dims['posterLeft']+3,dims)
                        self.assertLessEqual(dims['posterRight'],min(dims['railR'],dims['viewport'])+2,dims)
                        self.assertTrue(dims['name'],dims)
                        self.assertEqual(dims['rankDescription'],'Posição '+dims['rank']+' no Top 10',dims)
                if os.environ.get('WV_TOP10_SCREENSHOTS') and (width==390 or width==960):
                    rails.evaluate_all("rr=>rr.forEach(r=>{r.scrollLeft=0;var t=r.querySelector('.wvPivotTrack');if(t)t.style.transform='translate3d(0,0,0)'})")
                    first=rails.first.locator('.tile').first
                    if touch:first.scroll_into_view_if_needed()
                    else:first.focus()
                    page.wait_for_timeout(200)
                    page.screenshot(path=f'/tmp/wv-top10-{width}x{height}.png')
                page.close()


if __name__ == '__main__':
    unittest.main()
