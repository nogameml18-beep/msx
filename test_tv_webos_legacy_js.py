"""Historical LG /tv bundle syntax and browser capability fallback."""
import contextlib
import json
import subprocess
import unittest
from html.parser import HTMLParser
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect

import server
import test_tv_home_profile_cache as fixture


class InlineScripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.inside = False

    def handle_starttag(self, tag, attrs):
        if tag == 'script':
            self.inside = True
            self.scripts.append('')

    def handle_endtag(self, tag):
        if tag == 'script':
            self.inside = False

    def handle_data(self, value):
        if self.inside:
            self.scripts[-1] += value


class WebOsBundleSyntaxTests(unittest.TestCase):
    def test_served_tv_scripts_parse_as_es2016_and_es2017(self):
        html = InlineScripts()
        html.feed(server.ASSETS['msx-tv.html'])
        self.assertGreaterEqual(len(html.scripts), 4)
        # Node ships Acorn; no network package or transpiler required. Check a
        # deliberate ES2018 negative control before trusting the chosen parser.
        result = subprocess.run(['node', '--expose-internals', '-e', r"""
          const {parse}=require('internal/deps/acorn/acorn/dist/acorn');
          const scripts=JSON.parse(require('fs').readFileSync(0,'utf8'));
          for(const version of [2016,2017]){
            let rejected=false;
            try{parse('/\p{L}/u',{ecmaVersion:version})}catch(e){rejected=true}
            if(!rejected)throw Error('Parser accepted ES2018 property escape');
            scripts.forEach((source,index)=>{
              try{parse(source,{ecmaVersion:version})}
              catch(error){throw Error('ES'+version+' script '+(index+1)+': '+error.message)}
            });
          }
        """], input=json.dumps(html.scripts), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)


ORIGINAL_ART_PROVIDER = fixture.public_art_provider

@contextlib.contextmanager
def webp_art_provider(url):
    with ORIGINAL_ART_PROVIDER(url) as response:
        import io
        yield io.BytesIO(response.read().replace(b'.jpg', b'.webp'))


class WebOsBrowserFallbackTests(unittest.TestCase):
    setUp_fixture = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def setUp(self):
        with patch.object(fixture, 'public_art_provider', webp_art_provider):
            # Retain the test's provider wrapper as the catalog opener after
            # startup; stop the mock at the module boundary rather than I/O.
            self.setUp_fixture()

    def test_legacy_uses_jpeg_and_eager_src_without_optional_browser_apis(self):
        self.check_host(53, legacy=True, path='/tv?from=msx')
        self.check_host(87, legacy=True, path='/tv')

    def test_modern_webos_retains_the_standard_pipeline(self):
        self.check_host(120, legacy=False, path='/tv')

    def test_a_secondary_clock_failure_does_not_block_home(self):
        page=self.open_page(user_agent='Mozilla/5.0 (Web0S; Linux; SmartTV) Chrome/53.0')
        auth=json.dumps(self.device['token'])
        page.add_init_script(f"""
          localStorage.setItem('wv_native_token',{auth});
          const find=document.getElementById.bind(document);
          window.clockExceptionInjected=false;
          document.getElementById=function(id){{
            if(id==='entryClock'&&!window.clockExceptionInjected){{
              window.clockExceptionInjected=true;throw new Error('fixture-clock');
            }}
            return find(id);
          }};
        """)
        page.goto(self.origin+'/tv?from=msx')
        self.home(page)
        self.assertTrue(page.evaluate('window.clockExceptionInjected'))
        expect(page.locator('body')).to_have_attribute('data-wv-runtime-issue','clock')
        page.evaluate("setTimeout(function(){throw new Error('fixture-do-not-copy-raw-event')},0)")
        expect(page.locator('body')).to_have_attribute('data-wv-runtime-issue','runtime')
        expect(page.locator('.homeHero h1')).to_have_text('Aurora')
        page.close()

    def check_host(self, version, *, legacy, path):
        page = self.open_page(user_agent=f'Mozilla/5.0 (Web0S; Linux; SmartTV) Chrome/{version}.0 Safari/537.36')
        self.addCleanup(page.close)
        auth = json.dumps(self.device['token'])
        page.add_init_script(f"""
          localStorage.setItem('wv_native_token',{auth});
          localStorage.setItem('wv_device_token',{auth});
        """)
        if legacy:
            page.add_init_script(r"""
              ['IntersectionObserver','ResizeObserver','requestIdleCallback','cancelIdleCallback','AbortController']
                 .forEach(name=>window[name]=undefined);
              delete HTMLImageElement.prototype.loading;
              delete HTMLImageElement.prototype.decode;
              delete String.prototype.padStart;
              delete Object.entries;
              const Standard=RegExp;
              function V1(pattern,flags) {
                if(typeof pattern==='string' && /\[pP]{/.test(pattern))throw new SyntaxError('Unsupported property escape');
                return new Standard(pattern,flags);
              }
              V1.prototype=Standard.prototype;
              window.RegExp=V1;
            """)
        def artwork(route):
            name = urlsplit(route.request.url).path.rsplit('/',1)[-1]
            if name.startswith('broken.'):
                route.fulfill(status=404)
                return
            width,height=(1280,720) if name.startswith('landscape.') else (340,500)
            route.fulfill(content_type='image/svg+xml', body=(
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">'
                '<rect width="100%" height="100%" fill="#5868a7"/></svg>'))
        page.route('https://image.tmdb.org/**', artwork)
        arts, errors = [], []
        page.on('request', lambda request: arts.append(request.url) if 'image.tmdb.org/' in request.url else None)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(self.origin+path)
        self.home(page)
        legacy_class = page.locator('body').evaluate("node=>node.classList.contains('wv-tv-legacy')")
        self.assertEqual(legacy_class, legacy)
        page.wait_for_function("""()=>[...document.querySelectorAll('.homeRankings .tile .poster img')]
           .some(img=>img.complete&&img.naturalWidth>0)""")
        if legacy:
            self.assertTrue(any('/w185/' in url and url.endswith('.jpg') for url in arts), arts)
            self.assertEqual(page.evaluate("Object.entries({x: 2})"),[['x',2]])
            self.assertEqual(page.evaluate("'5'.padStart(2,'0')"),'05')

            covers=page.locator('.homeRankings .tile .poster img').evaluate_all("""nodes=>nodes.filter(img=>{
                let r=img.getBoundingClientRect();return r.width>0&&r.height>0&&r.top<innerHeight&&r.bottom>0&&r.left<innerWidth&&r.right>0
            }).map(img=>[img.getAttribute('src'),img.getAttribute('loading')||img.loading])""")
            self.assertGreaterEqual(len(covers), 2, covers)
            self.assertTrue(all(src and mode=='eager' for src,mode in covers),covers)
            self.assertTrue(page.locator('body').evaluate("b=>b.classList.contains('wvHomeTrack')"))
            rail=page.locator('.homeRankings .rankRail').first
            expect(rail.locator('.wvPivotTrack')).to_have_count(1)
            rail.locator('.tile').first.focus()
            page.keyboard.press('ArrowRight')
            expect(rail.locator('.tile').nth(1)).to_have_attribute('data-tv-focus','true')

        else:
            self.assertTrue(any(url.endswith('.webp') for url in arts), arts)
        tab=page.locator('#topNav [data-nav=movie]')
        tab.focus()
        page.keyboard.press('Enter')
        catalog=page.locator('.wvVodCatalog[data-kind=movie]')
        expect(catalog).to_be_visible()
        page.keyboard.press('ArrowRight')
        first=catalog.locator('.wvVodCard[data-vod-index="0"]')
        expect(first).to_have_attribute('data-tv-focus','true')
        page.keyboard.press('ArrowRight')
        expect(catalog.locator('.wvVodCard[data-vod-index="1"]')).to_have_attribute('data-tv-focus','true')
        if legacy:
            page.wait_for_function("""()=>[...document.querySelectorAll('.wvVodCard img')].filter(n=>{
                let r=n.getBoundingClientRect();return r.width>0&&r.height>0&&r.top<innerHeight&&r.bottom>0
            }).some(node=>!!node.getAttribute('src')&&node.complete&&node.naturalWidth>0)""")
            failed=catalog.locator('.wvVodCard').filter(has_text='Aurora 2').first
            # A failed slot keeps its geometry but must not paint a broken
            # image or invent a title/label when neither source has artwork.
            expect(failed).to_be_visible()
            expect(failed.locator('img[src]')).to_have_count(0)
            expect(failed.locator('img')).to_have_css('visibility','hidden')
            expect(failed.locator('.wvVodCardTitle')).to_contain_text('Aurora 2')

        self.assertEqual(errors, [])
