"""Home visual and remote-control regressions through the real /tv entry point."""
import contextlib
import io
import json
import os
import tempfile
import threading
import time
from tv_browser_test_setup import browser_artwork_namespace
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright
from tv_browser_test_setup import expect_home_focus

from tv_browser_test_setup import select_startup_profile

import server
from catalog_jobs import CatalogJobs


@contextlib.contextmanager
def provider(url):
    query = parse_qs(urlsplit(url).query)
    action = query.get('action', [''])[0]
    image = 'https://art.example.org/fixtures/'
    if not action:
        result = {'user_info': {'auth': 1, 'status': 'Active'}}
    elif action.endswith('_categories'):
        result = [{'category_id': '1', 'category_name': 'Lançamentos' if 'vod' in action else 'Geral'}]
    elif action == 'get_vod_streams':
        movies=[(1,'[Lançamento] Aurora [DUB] FHD','portrait.jpg',10),
                (2,'Aurora [4K] [LEG]','portrait.jpg',9), (3,'Aurora 2 [HD]','broken.jpg',9.9),
                (4,'O Viajante','portrait.jpg',9.7)]
        movies.extend((n,'Filme '+str(n),'portrait.jpg',5) for n in range(20,34))
        result = [{'stream_id': n, 'category_id': '1', 'name': name, 'stream_icon': image+art,'rating':score}
                  for n,name,art,score in movies]
    elif action == 'get_series':
        result = [{'series_id': n, 'category_id': '1', 'name': 'Horizonte [L]' if n==8 else 'Série '+str(n),
                   'cover': image+'portrait.jpg','rating':10 if n==8 else 5} for n in range(8,21)]
    elif action == 'get_live_streams':
        result = [{'stream_id': n, 'category_id': '1', 'name': name, 'stream_icon': image+'white.jpg'}
                  for n, name in [(11, 'COMBATE FHD'), (12, 'Combate [HD]'), (13, 'COMBATE 2 HD')]]
    elif action == 'get_vod_info':
        result = {'info': {'releasedate': '2025-09-05', 'duration': '01:42:00',
                           'plot': 'Uma viagem sob o céu do norte.',
                           'backdrop_path': [image+'test/fake/white.jpg', image+'white.jpg?signature=secret',
                                             image+('landscape.jpg' if query['vod_id'][0]=='1' else 'portrait.jpg')]}}
    elif action == 'get_series_info':
        result = {'info': {'year': '2025-09-05', 'duration': '00:16:00'}}
    else:
        raise AssertionError('Unexpected provider action '+action)
    yield io.BytesIO(json.dumps(result).encode())


def fixture_artwork():
    """Server-side validation sees real fixture image bytes, never the internet."""
    from artwork_thumbs import ArtworkThumbs, ArtworkFailure
    from PIL import Image

    def fetch(target):
        name=target.path.rsplit('/',1)[-1]
        if name.startswith('broken'):
            raise ArtworkFailure(404)
        if target.hostname not in ('art.example.org','image.tmdb.org'):
            raise ArtworkFailure(404)
        dims=(1280,720) if name.startswith('landscape') else (340,500)
        out=io.BytesIO()
        Image.new('RGB',dims,'#5868a7').save(out,'JPEG')
        return out.getvalue(),'image/jpeg'

    return ArtworkThumbs(fetch=fetch)


class HomeTvTests(unittest.TestCase):
    def test_home_art_metadata_dedup_and_remote_in_both_viewports(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
            stack.enter_context(browser_artwork_namespace())
            folder = Path(directory)
            jobs = CatalogJobs(folder/'catalog.db', opener=provider)
            stack.callback(jobs.close)
            stack.enter_context(patch.multiple(server, DB=folder/'db.sqlite3', CATALOG_V3=jobs,
                             PUBLIC='', RAILWAY=False, SESSIONS={}, ATTEMPTS={}, ARTWORK_THUMBS=fixture_artwork()))
            server.init()
            http = stack.enter_context(ThreadingHTTPServer(('127.0.0.1',0),server.Handler))
            threading.Thread(target=http.serve_forever,daemon=True).start()
            stack.callback(http.shutdown)
            origin = f'http://127.0.0.1:{http.server_port}'
            pw = stack.enter_context(sync_playwright())
            browser = pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None)
            stack.callback(browser.close)
            api = browser.new_context().request
            device = api.post(origin+'/api/device/register',data={}).json()
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+30*86400,device['code']))
            jobs.enqueue(device['code'],'http://example.invalid/get.php?username=test&password=fake&type=m3u_plus')
            self.assertTrue(jobs.process_one())

            def artwork(route):
                name=urlsplit(route.request.url).path.rsplit('/',1)[-1]
                if name=='broken.jpg':
                    route.fulfill(status=404,body='Not found');return
                width,height={'landscape.jpg':(1280,720),'portrait.jpg':(340,500),'white.jpg':(340,180)}[name]
                fill='#ffffff' if name=='white.jpg' else '#5868a7'
                route.fulfill(content_type='image/svg+xml',body=f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"><rect width="100%" height="100%" fill="{fill}"/></svg>')

            for width,height,ua in ((1280,720,'SMART-TV Tizen MSX'),(1920,1080,'webOS SmartTV')):
                with self.subTest(width=width):
                    page = browser.new_page(viewport={'width':width,'height':height},user_agent=ua)
                    select_startup_profile(page)
                    errors=[]
                    home_requests=[]
                    page.on('pageerror',lambda e:errors.append(str(e)))
                    page.on('request',lambda r:home_requests.append(r.post_data_json) if r.url.endswith(('/xtream/categories','/xtream/page','/catalog/home')) else None)
                    page.route('https://art.example.org/fixtures/**',artwork)
                    page.add_init_script('localStorage.setItem("wv_native_token",'+json.dumps(device['token'])+');')
                    page.goto(origin+'/tv?from=msx')
                    hero=page.locator('.homeHero')
                    expect(hero.locator('h1')).to_have_text('Aurora')
                    expect(hero.locator('.heroMeta')).to_contain_text('2025')
                    expect(hero.locator('.heroMeta')).to_contain_text('1h 42min')
                    expect(hero.locator('.wvHeroBackdrop')).to_be_visible()
                    expect(hero.locator('.wvHeroBackdrop')).to_have_attribute('src','https://art.example.org/fixtures/landscape.jpg')
                    self.assertIn('linear-gradient',page.locator('.top').evaluate('e=>getComputedStyle(e).backgroundImage'))
                    self.assertEqual(hero.bounding_box()['x'],0)
                    self.assertEqual(hero.bounding_box()['width'],width)
                    self.assertEqual(hero.evaluate('e=>getComputedStyle(e).borderRadius'),'0px')
                    self.assertLess(hero.bounding_box()['height'],height*.60)
                    self.assertLessEqual(hero.bounding_box()['y'],page.locator('.top').bounding_box()['y']+2)
                    backdrop = page.locator('body').evaluate(
                        "e=>[getComputedStyle(e).backgroundColor,getComputedStyle(e).backgroundImage,getComputedStyle(e,'::before').position]")
                    self.assertEqual(backdrop[0], 'rgb(7, 9, 16)')
                    self.assertEqual(backdrop[1], 'none')
                    self.assertNotEqual(backdrop[2],'fixed')
                    # The premium palette deliberately moves the vignette from
                    # the document to the Hero overlay, leaving a solid dark body.
                    vignette = hero.evaluate("e=>getComputedStyle(e,'::after').backgroundImage")
                    self.assertIn('linear-gradient(90deg',vignette)
                    self.assertIn('linear-gradient(0deg',vignette)
                    self.assertIn('rgb(7, 9, 16)',vignette)
                    self.assertIn('rgba(7, 9, 16, 0.97)',vignette)
                    expect(hero.locator('.wvHeroBackdrop')).to_have_js_property('complete', True)
                    self.assertGreater(hero.locator('.wvHeroBackdrop').evaluate('img=>img.naturalWidth'), 0)
                    rank=page.locator('.homeRankings .rankRail')
                    expect(rank).to_have_count(2)
                    expect(rank.first.locator('.tile')).to_have_count(10)
                    expect(rank.nth(1).locator('.tile')).to_have_count(10)
                    expect(page.locator('#entryChecking')).to_be_hidden()
                    expect(page.locator('.wvGranted')).to_have_count(0)
                    if os.environ.get('WV_HOME_SCREENSHOTS'):
                        page.screenshot(path=str(Path(os.environ['WV_HOME_SCREENSHOTS'])/f'home-{width}.png'))
                    visible=rank.first.evaluate("""rail=>{const edge=rail.getBoundingClientRect();
                      return [...rail.querySelectorAll('.tile')].filter(b=>{const r=b.getBoundingClientRect();return r.left>=edge.left&&r.right<=edge.right}).length}""")
                    self.assertIn(visible,(7,8))
                    expect(rank.first.locator('.rank')).to_have_text([str(i) for i in range(1,11)])
                    expect(page.locator('#content .homeSection h2').nth(2)).to_have_text('Lançamentos')
                    expect(page.locator('.continueSection')).to_have_count(0)
                    expect(rank.first.get_by_role('button',name='Aurora',exact=True)).to_have_count(1)
                    expect(page.locator('.homeCategories .homeSection').first.locator('.tile')).to_have_count(15)
                    second=rank.first.get_by_role('button',name='O Viajante',exact=True)
                    first=rank.first.get_by_role('button',name='Aurora',exact=True)
                    page.locator('#topNav [data-nav=home]').focus()
                    page.keyboard.press('ArrowDown')
                    expect_home_focus(hero.locator('.heroActions .primary'))
                    page.keyboard.press('ArrowDown')
                    expect_home_focus(first)
                    page.keyboard.press('ArrowUp')
                    expect_home_focus(hero.locator('.heroActions .primary'))
                    first.focus()
                    page.keyboard.press('ArrowRight')
                    expect_home_focus(second)
                    expect(hero.locator('h1')).to_have_text('O Viajante')
                    expect(hero.locator('.wvHeroBackdrop')).to_have_count(0)
                    page.keyboard.press('ArrowLeft')
                    expect_home_focus(first)
                    page.keyboard.press('Enter')
                    expect(page.locator('#detailTitle')).to_have_text('Aurora')
                    expect(page.locator('#detailFacts')).to_contain_text('1h 42min')
                    expect(page.locator('#detailFacts')).to_contain_text('2025')
                    page.keyboard.press('Escape')
                    expect(first).to_be_focused()
                    expect(page.locator('#content')).not_to_contain_text('COMBATE')
                    expect(page.locator('#content')).not_to_contain_text('TV ao vivo')
                    expect(hero.locator('.wvHeroEmblem')).to_have_count(0)
                    self.assertFalse(any(r.get('kind')=='live' for r in home_requests))
                    series=rank.last.get_by_role('button',name='Horizonte',exact=True)
                    series.focus()
                    page.keyboard.press('Enter')
                    expect(page.locator('#detailFacts')).to_contain_text('16 min')
                    page.keyboard.press('Escape')
                    expect(series).to_be_focused()
                    # Series is framed by the camera, never by native document scroll.
                    self.assertEqual(page.evaluate('document.scrollingElement.scrollTop'),0)
                    page.keyboard.press('ArrowUp')
                    expect_home_focus(rank.first.locator('.tile').first)
                    page.wait_for_function("!document.querySelector('.wvHomeView').getAnimations().some(a=>a.playState==='running')",timeout=1500)
                    before=rank.first.locator('.tile').first.element_handle()
                    burst=page.evaluate("""async () => {
                      const rect=Element.prototype.getBoundingClientRect;
                      let reads=0,changes=0;
                      const observer=new MutationObserver(records=>changes+=records.length);
                      observer.observe(document.querySelector('.stage'),{attributeFilter:['aria-activedescendant']});
                      Element.prototype.getBoundingClientRect=function(){reads++;return rect.apply(this,arguments)};
                      const start=document.activeElement;
                      for(let n=0;n<15;n++)start.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',repeat:false,bubbles:true,cancelable:true}));
                      await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
                      Element.prototype.getBoundingClientRect=rect;observer.disconnect();
                      return {reads,changes}
                    }""")
                    expect_home_focus(rank.first.locator('.tile').nth(1))
                    self.assertLessEqual(burst['changes'],1)
                    self.assertLessEqual(burst['reads'],2)
                    self.assertTrue(rank.first.locator('.tile').first.evaluate('(item,previous)=>item===previous',before))
                    page.keyboard.press('ArrowUp')
                    expect_home_focus(hero.locator('.heroActions .primary'))
                    page.wait_for_function("new DOMMatrix(getComputedStyle(document.querySelector('.wvHomeView')).transform).m42===0",timeout=1500)
                    self.assertEqual(page.evaluate('document.scrollingElement.scrollTop'),0)
                    page.locator('#topNav [data-nav=live]').click()
                    expect(page.locator('.liveCinema .channelButton').first).to_be_visible()
                    expect(page.locator('.liveCinema')).to_contain_text('COMBATE')
                    self.assertEqual(errors,[])
                    page.close()

    def test_m3u_home_candidates_are_scoped_unique_and_not_live(self):
        m3u = ['#EXTM3U']
        for n,group,name,logo in [
            (1,'Filmes','[4K] Duna','https://art.example.org/fixtures/portrait.jpg'),
            (2,'Filmes','Duna HD','https://art.example.org/fixtures/portrait.jpg'),
            (3,'Filmes','Duna 2','https://art.example.org/fixtures/portrait.jpg'),
            (4,'Séries','Horizonte [L]','https://art.example.org/fixtures/portrait.jpg'),
            (5,'Filmes','Sem arte',''),
            (6,'Ao vivo','Canal 1','https://art.example.org/fixtures/white.jpg')]:
            uri=f'https://media.example.invalid/{"live" if n==6 else "series" if n==4 else "movie"}/file{n}.{"ts" if n==6 else "mp4"}'
            m3u.extend((f'#EXTINF:-1 group-title="{group}" tvg-logo="{logo}",{name}',uri))

        @contextlib.contextmanager
        def playlist(url):
            yield io.BytesIO(('\n'.join(m3u)+'\n').encode())

        import urllib.request
        with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
            folder=Path(directory)
            jobs=CatalogJobs(folder/'catalog.db',opener=playlist)
            stack.callback(jobs.close)
            stack.enter_context(patch.multiple(server,DB=folder/'db.sqlite3',CATALOG_V3=jobs,
                                PUBLIC='',RAILWAY=False,SESSIONS={},ATTEMPTS={}))
            server.init()
            http=stack.enter_context(ThreadingHTTPServer(('127.0.0.1',0),server.Handler))
            threading.Thread(target=http.serve_forever,daemon=True).start()
            stack.callback(http.shutdown)
            origin=f'http://127.0.0.1:{http.server_port}'
            def post(path,body):
                req=urllib.request.Request(origin+'/api/device/'+path,data=json.dumps(body).encode(),
                                           headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(req,timeout=4) as reply:
                    return json.loads(reply.read())
            device=post('register',{})
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+30*86400,device['code']))
            jobs.enqueue(device['code'],'https://fixture.example.invalid/list.m3u')
            self.assertTrue(jobs.process_one())
            auth={'token':device['token'],'version':post('catalog/summary',{'token':device['token']})['version']}
            movies=post('catalog/home',dict(auth,kind='movie'))['items']
            series=post('catalog/home',dict(auth,kind='series'))['items']
            self.assertEqual({r['seq'] for r in movies},{1,3})
            self.assertEqual([r['seq'] for r in series],[4])
            with self.assertRaises(urllib.error.HTTPError) as rejected:
                post('catalog/home',dict(auth,kind='live'))
            self.assertEqual(rejected.exception.code,400)
            with self.assertRaises(urllib.error.HTTPError) as stale:
                post('catalog/home',dict(auth,kind='movie',version='wrong'))
            self.assertEqual(stale.exception.code,409)
