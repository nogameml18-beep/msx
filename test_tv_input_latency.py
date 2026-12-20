"""Measure delivered remote events against the first focus-bearing Chromium frame."""
import json
import os
import statistics
import unittest

from playwright.sync_api import expect
from tv_browser_test_setup import expect_home_focus
from tv_browser_test_setup import expect_catalog_focus

import test_tv_home_profile_cache as fixture


class TvInputLatencyTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def open_tv(self, path):
        ua = ('SMART-TV Tizen MSX' if 'from=msx' in path else
              'Mozilla/5.0 (Linux; Android 12; Android TV) Chrome/120.0.0.0')
        page = self.open_page(user_agent=ua)
        token = json.dumps(self.device['token'])
        page.add_init_script(
            f'localStorage.setItem("wv_native_token",{token});'
            f'localStorage.setItem("wv_device_token",{token});')
        page.goto(self.origin + path)
        self.home(page)
        session = page.context.new_cdp_session(page)
        session.send('Emulation.setCPUThrottlingRate', {'rate': 4})
        return page

    def measure(self, page, control, count=8, direction='ArrowRight', editorial='.homeHero h1'):
        control.focus()
        page.evaluate("""(editorial)=> {
            window.probe={samples:[],titles:[],backdrops:[]};
            const title=document.querySelector(editorial);
            if(title){
              const hero=title.closest('.homeHero,.wvVodEditorial'), read=()=>title.textContent;
              new MutationObserver(()=>probe.titles.push(read())).observe(title,
                {childList:true,subtree:true,characterData:true});
              new MutationObserver(records=>{
                for(const record of records)for(const n of record.addedNodes)
                  if(n.nodeType===1&&n.matches('.wvHeroBackdrop,.wvVodBackdrop'))probe.backdrops.push(n.src);
              }).observe(hero,{childList:true});
            }
            const anchor=(title&&title.closest('.wvVodCatalog'))||document.querySelector('.stage');
            const effective=()=>anchor&&document.activeElement===anchor?
                document.getElementById(anchor.getAttribute('aria-activedescendant')):document.activeElement;
            let input=null;
            window.addEventListener('keydown',e=>{
                if(/^Arrow/.test(e.key))input={at:e.timeStamp,node:effective()};
            },{capture:true});
            const mark=node=>{
                if(!node||!input||input.node===node)return;
                const {at}=input;
                input=null;
                const focus=performance.now()-at;
                requestAnimationFrame(()=>{
                    const white=getComputedStyle(node,'::after').borderTopColor==='rgb(255, 255, 255)' ||
                        getComputedStyle(node).outlineColor==='rgb(255, 255, 255)' ||
                        node.classList.contains('tv-focused');
                    probe.samples.push({focus,ms:performance.now()-at,
                        moved:effective()===node,white});
                });
            };
            document.addEventListener('focusin',e=>{if(e.target!==anchor)mark(e.target)});
            if(anchor)new MutationObserver(()=>mark(effective())).observe(anchor,
                {attributeFilter:['aria-activedescendant']});
        }""", editorial)
        for _ in range(count):
            page.keyboard.press(direction)
            page.wait_for_function('(n)=>probe.samples.length>=n', arg=_+1)
        return page.evaluate('probe')

    def test_hero_preview_coalesces_on_both_throttled_tv_routes(self):
        for path in ('/tv?from=msx', '/tv'):
            with self.subTest(path=path):
                page = self.open_tv(path)
                hero = page.locator('.homeHero')
                dots = hero.locator('.dots button')
                count = min(6, dots.count()-1)
                self.assertGreaterEqual(count, 3)
                result = self.measure(page, dots.first, count)
                baseline = bool(os.getenv('WV_LAG_RECORD_BASELINE'))
                if not baseline:
                    self.assertEqual(result['titles'], [], 'Intermediate positions must not change the Hero')
                expect_home_focus(dots.nth(count))
                expect(dots.nth(count)).to_have_attribute('aria-pressed', 'true')
                final = page.evaluate('probe')
                ms = [r['ms'] for r in final['samples']]
                focus = [r['focus'] for r in final['samples']]
                print(f'4x {path}: focus median={statistics.median(focus):.1f}ms; frame median={statistics.median(ms):.1f}ms; '
                      f'max={max(ms):.1f}ms; intermediate={len(result["titles"])}', flush=True)
                if not baseline:
                    self.assertLess(statistics.median(ms), 55, final)
                    self.assertTrue(all(s['moved'] and s['white'] for s in final['samples']), final)
                    self.assertFalse(result['backdrops'], result)
                    self.assertLessEqual(len(final['titles']), 1, final)
                page.close()

    def test_vod_focus_precedes_editorial_and_release_does_not_queue_repeats(self):
        page = self.open_tv('/tv')
        page.locator('#topNav [data-nav=movie]').click()
        vod = page.locator('.wvVodCatalog')
        vod.locator('.wvVodCategory[data-vod-category=all]').focus()
        page.keyboard.press('ArrowRight')
        cards = vod.locator('.wvVodCard')
        expect_catalog_focus(cards.first)
        page.wait_for_timeout(350)
        burst = self.measure(page, cards.first, 4, editorial='.wvVodTitle')
        baseline = bool(os.getenv('WV_LAG_RECORD_BASELINE'))
        print(f'4x /tv Filmes: focus median={statistics.median(x["focus"] for x in burst["samples"]):.1f}ms; '
              f'frame median={statistics.median(x["ms"] for x in burst["samples"]):.1f}ms; '
              f'intermediate={len(burst["titles"])}', flush=True)
        if not baseline:
            self.assertEqual(burst['titles'], [])
            self.assertTrue(all(s['white'] and s['moved'] for s in burst['samples']))
        card = vod.locator('.wvVodCard[data-vod-index="4"]')
        expect_catalog_focus(card)
        expect(vod.locator('.wvVodTitle')).to_have_text(card.locator('strong').text_content())
        resume = page.locator('.wvVodCard[data-vod-index="0"]')
        resume.focus()
        page.keyboard.down('ArrowRight')
        expect_catalog_focus(vod.locator('.wvVodCard[data-vod-index="1"]'))
        for _ in range(18):
            page.keyboard.down('ArrowRight')
        page.keyboard.up('ArrowRight')
        page.wait_for_timeout(110)
        stopped = page.evaluate("document.querySelector('.wvVodCard[data-tv-focus]').dataset.vodIndex")
        self.assertIn(int(stopped), range(1, 6))
        page.wait_for_timeout(350)
        self.assertEqual(page.evaluate("document.querySelector('.wvVodCard[data-tv-focus]').dataset.vodIndex"), stopped)
        page.close()
