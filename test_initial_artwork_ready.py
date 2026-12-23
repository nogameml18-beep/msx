"""Opening art ranking, mobile/TV first-page warming and repeat cache use."""
import json
import time
import unittest
from playwright.sync_api import expect
from home_curator import top10
from tv_browser_test_setup import select_startup_profile
from test_tv_home import provider
import test_tv_home_profile_cache as fixture
import server


class TopTenArtworkParity(unittest.TestCase):
    def test_rank_before_grants_and_after_grants_keeps_same_real_title_ids(self):
        # Synthetic HTTP, HTTPS and artless titles. The warm stage sees
        # originals; the actual browser must see only opaque scoped grants.
        rows = [
            dict(id=i,kind='movie',name='Fixture %02d'%i,rating=4+(i%4),
                 logo=('http' if i%2 else 'https')+'://covers.example/art/%s.jpg'%i)
            for i in range(1,15)
        ]
        rows.extend(dict(id=i,kind='movie',name='No poster %02d'%i,rating=10)
                    for i in range(15,28))
        granted=[]
        for row in rows:
            copy=dict(row)
            if copy.pop('logo',None):
                copy['thumb']='/api/device/artwork-thumb/'+str(copy['id']).zfill(32)
                copy['poster_url']=copy['thumb'];copy['poster_source']='playlist'
            else:copy['poster_source']='none'
            granted.append(copy)
        wanted=[r['id'] for r in top10(rows,'movie',now=1_800_000_000)]
        self.assertEqual(wanted,[r['id'] for r in top10(granted,'movie',now=1_800_000_000)])
        self.assertTrue(all(i<15 for i in wanted))


class OpeningArtworkBrowser(unittest.TestCase):
    setUp=fixture.HomeTvProfileCacheTests.setUp
    open_page=fixture.HomeTvProfileCacheTests.open_page

    def prepare(self, page, path):
        select_startup_profile(page)
        page.add_init_script("localStorage.setItem('wv_device_token',"+json.dumps(self.device['token'])+");localStorage.setItem('wv_native_token',"+json.dumps(self.device['token'])+");")
        direct=server.CATALOG_V3.direct
        direct.opener=provider
        direct.snapshot_lookup=None
        direct.invalidate(self.device['code'])
        pages={}
        def record(response):
            if '/api/device/catalog/vod-browse' not in response.url:return
            args=response.request.post_data_json
            if not args or args.get('category') or args.get('offset',0):return
            if response.ok:pages[args.get('kind')]=(args,response.json())
        page.on('response',record)
        page.goto(self.origin+path,wait_until='domcontentloaded')
        expect(page.locator('.homeRankings .rankRail')).to_have_count(2)
        expect(page.locator('#wvHomePreload')).to_have_count(0,timeout=7000)
        deadline=time.monotonic()+10
        while not all(k in pages for k in ('movie','series')) and time.monotonic()<deadline:
            page.wait_for_timeout(100)
        self.assertTrue(all(k in pages for k in ('movie','series')),pages.keys())
        refs={}
        for kind,(args,data) in pages.items():
            self.assertTrue(args.get('category_keys'))
            self.assertEqual(data['version'],self.revision)
            self.assertTrue(data['categories'])
            self.assertGreater(data['total'],0)
            refs[kind]=[r.get('thumb') or r.get('poster_url') for r in data['items'][:10]]
        cached=page.wait_for_function(r"""async(refs)=>{
          const names=(await caches.keys()).filter(n=>n.startsWith('wv-home-art-v1-'));
          const stores=await Promise.all(names.map(n=>caches.open(n)));
          const hits={};
          for(const kind of ['movie','series']){
            for(const ref of refs[kind].filter(src=>src&&src.startsWith('/api/device/artwork-thumb/'))){for(const cache of stores){
              if(await cache.match(ref)){hits[kind]=ref;break;}
            }if(hits[kind])break;}
            if(!hits[kind])return false;
          }
          return hits
        }""",arg=refs,timeout=10000).json_value()
        self.assertTrue(cached['movie'].startswith('/api/device/artwork-thumb/'))
        self.assertTrue(cached['series'].startswith('/api/device/artwork-thumb/'))
        return cached

    def test_tv_primes_both_families_and_persists_opaque_art(self):
        page=self.page
        self.prepare(page,'/msx/cinema')


    def test_android_touch_consumes_primed_default_page(self):
        context=self.browser.new_context(viewport={'width':390,'height':844},is_mobile=True,
                 has_touch=True, user_agent='Mozilla/5.0 (Linux; Android 13; Pixel 6) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Mobile Safari/537.36')
        self.addCleanup(context.close)
        page=context.new_page();page.set_default_timeout(8000)
        cached=self.prepare(page,'/tv')
        # A valid warm first page is consumed without repeating the request.
        seen=[]
        page.route('**/api/device/catalog/vod-browse',lambda r:(seen.append(r.request.post_data_json),r.continue_()))
        page.locator('#mobileNav [data-nav=movie]').tap()
        expect(page.locator('.wvCompactGrid .tile').first).to_be_visible()
        expect(page.locator('.wvCompactTotal')).not_to_have_text('')
        self.assertFalse(any(x.get('kind')=='movie' and not x.get('category') and x.get('offset',0)==0 for x in seen))
        page.wait_for_function(r"""src=>Array.from(document.querySelectorAll('.wvCompactGrid .tile img')).some(
            image=>image._wvOriginalArtworkSrc===src&&image.naturalWidth>0&&image.getAttribute('src').startsWith('blob:'))
            """,arg=cached['movie'],timeout=5000)
