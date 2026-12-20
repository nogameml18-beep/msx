"""Geometry under a deliberate subset of Chromium 53, 68, 79 and 87 CSS.

Browser executable is modern Chromium. The document response drops legacy-
unsupported declarations before CSS parsing; no user-agent-only pass claims.
JavaScript APIs and device decoding/paint are not emulated by this test.
"""
import itertools
import json
import re
import unittest

from playwright.sync_api import expect

import test_tv_home_profile_cache as fixture


def emulate_legacy_css(html, chrome):
    def style(match):
        css = match[1].replace('@supports not (display:grid)', '@media all' if chrome < 57 else '@media not all')
        css = re.sub(r'[^{}]+:(?:is|where)\([^{}]+?\)[^{}]*\{[^{}]*\}', '', css)
        props = r'inset|aspect-ratio|scrollbar-width|content-visibility|backdrop-filter'
        values = [r'clip\b', r'[^;}]*\d(?:dvh|dvw)\b']
        if chrome < 79:
            props += r'|padding-inline(?:-start|-end)?|place-items|place-content'
            values.append(r'[^;}]*\b(?:clamp|min|max)\(')
        if chrome < 84:
            props += r'|gap|row-gap|column-gap'
        if chrome < 57:
            props += r'|grid-[\w-]+'
            values.append(r'grid\b|inline-grid\b|flow-root\b|max-content\b')
        css = re.sub(r'(^|[;{])(\s*)(?:'+props+r')\s*:[^;}]*', r'\1\2', css)
        css = re.sub(r'(^|[;{])(\s*)(?:[-\w]+)\s*:\s*(?:'+'|'.join(values)+r')[^;}]*', r'\1\2', css)
        return '<style>' + css + '</style>'
    return re.sub(r'<style>(.*?)</style>', style, html, flags=re.S)


class LegacyWebOsCssTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def test_legacy_cover_boxes_scrollports_and_tv_columns(self):
        matrix = itertools.product((53, 68, 79, 87), ((960, 540), (1280, 720), (1920, 1080)))
        for engine, (width, height) in matrix:
            with self.subTest(css_engine=engine, viewport=(width, height)):
                page = self.open_page(user_agent=f'Mozilla/5.0 (Web0S; Linux; SmartTV) Chrome/{engine}.0.0.0')
                try:
                    page.set_viewport_size({'width': width, 'height': height})
                    token = json.dumps(self.device['token'])
                    page.add_init_script(f'localStorage.setItem("wv_native_token",{token});')
                    def legacy(route):
                        response = route.fetch()
                        response_text = emulate_legacy_css(response.text(), engine)
                        route.fulfill(response=response, body=response_text)
                    page.route(self.origin + '/tv?from=msx', legacy)
                    page.goto(self.origin + '/tv?from=msx')
                    self.home(page)
                    self.check_home(page)
                    page.locator('#topNav [data-nav=movie]').click()
                    self.check_vod(page)
                finally:
                    page.close()

    def test_activation_controls_fit_legacy_540p(self):
        page = self.open_page(user_agent='Mozilla/5.0 (Web0S; Linux; SmartTV) Chrome/53.0.0.0')
        page.set_viewport_size({'width': 960, 'height': 540})
        pending = page.request.post(self.origin + '/api/device/register', data={}).json()
        token = json.dumps(pending['token'])
        page.add_init_script(f'localStorage.setItem("wv_native_token",{token});')
        def legacy(route):
            response = route.fetch()
            route.fulfill(response=response, body=emulate_legacy_css(response.text(), 53))
        page.route(self.origin + '/tv?from=msx', legacy)
        page.goto(self.origin + '/tv?from=msx')
        button = page.locator('#check')
        expect(button).to_be_visible()
        page.wait_for_function("document.getElementById('pairing').textContent.trim().length > 0")
        state = page.evaluate("""()=>{
          const rect=n=>n.getBoundingClientRect();
          const button=rect(document.querySelector('#check'));
          const host=rect(document.querySelector('.entryGrid'));
          const info=[...document.querySelectorAll('.entryRight .entryInfo .macPanel')].map(rect);
          return {button:[button.left,button.top,button.right,button.bottom],
            viewport:[innerWidth,innerHeight],host:[host.left,host.right],
            code:document.querySelector('#pairing').textContent,info:info.map(n=>n.left)};
        }""")
        self.assertNotIn(state['code'].strip(), ('', '-', '—'))
        self.assertEqual(len(set(state['info'])), 2, state)
        left, top, right, bottom = state['button']
        width, height = state['viewport']
        self.assertTrue(left>=0 and top>=0 and right<=width and bottom<=height, state)

    def check_home(self, page):
        result = page.evaluate("""() => {
          const rect = n=>n.getBoundingClientRect();
          const rail=document.querySelector('.homeRankings .rankRail');
          const posters=[...rail.querySelectorAll('.poster')];
          const [a,b]=posters.map(rect);
          const nav=document.querySelector('.stage>.top');
          const last=nav.querySelector('#profileShortcut');
          const catalog=document.querySelector('#catalog');
          const style=getComputedStyle(posters[0].parentElement.querySelector('.name'));
          return {a:[a.x,a.y,a.width,a.height],b:[b.x,b.y], header:[rect(nav).left,rect(nav).right],
                  viewport:[rect(catalog).left,rect(catalog).right,rect(catalog).height],
                  lastRight:rect(last).right, w:innerWidth,h:innerHeight,
                  truncation:[style.overflow,style.whiteSpace,style.textOverflow]};
        }""")
        self.assertGreater(result['a'][2], 48, result)
        self.assertAlmostEqual(result['a'][3] / result['a'][2], 1.5, delta=.14, msg=str(result))
        self.assertGreater(result['b'][0], result['a'][0] + result['a'][2], result)
        self.assertAlmostEqual(result['a'][1], result['b'][1], delta=1, msg=str(result))
        self.assertEqual(result['viewport'], [0, result['w'], result['h']], result)
        self.assertLessEqual(result['lastRight'], result['w'] + 1, result)
        self.assertEqual(result['truncation'], ['hidden','nowrap','ellipsis'])

    def check_vod(self, page):
        cards = page.locator('.wvVodRow').first.locator('.wvVodCard')
        expect(cards.nth(5)).to_be_visible()
        result = page.evaluate("""()=>{
          const rect=n=>n.getBoundingClientRect();
          const row=document.querySelector('.wvVodRow');
          const cards=[...row.querySelectorAll('.wvVodCard')].map(rect);
          const img=rect(row.querySelector('.wvVodPoster'));
          const side=rect(document.querySelector('.wvVodSidebar'));
          const main=rect(document.querySelector('.wvVodMain'));
          return {first:cards[0].left,last:cards[5].right,row:rect(row).right,
            poster:[img.width,img.height], side:side.right, main:main.left,
            tops:cards.map(x=>x.top),lefts:cards.map(x=>x.left)};
        }""")
        self.assertEqual(len(set(result['tops'])), 1, result)
        self.assertEqual(len(set(result['lefts'])), 6, result)
        self.assertGreater(result['main'], result['side'], result)
        self.assertLessEqual(result['last'], result['row'], result)
        self.assertGreater(result['poster'][0], 35, result)
        self.assertAlmostEqual(result['poster'][1] / result['poster'][0], 1.5, delta=.32, msg=str(result))
