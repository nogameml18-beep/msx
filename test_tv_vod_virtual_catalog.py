"""Smart TV Filmes/Séries: real provider paging and Chromium D-pad virtualization."""
import contextlib
import io
import json
import os
import re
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

from tv_browser_test_setup import expect_catalog_focus, select_startup_profile

import server
from catalog_jobs import CatalogJobs


TOTAL = 2140
SPLIT = 1200
ORIGIN = 'https://art.example.org/fixtures/'


def fixture_rows(kind, now):
    word = 'Filme' if kind == 'movie' else 'Série'
    id_key = 'stream_id' if kind == 'movie' else 'series_id'
    art_key = 'stream_icon' if kind == 'movie' else 'cover'
    rows = []
    for i in range(TOTAL):
        # Descending provider order makes A–Z and release order distinguishable.
        n = TOTAL-i
        name = f'{word} {n:04d}'
        rows.append({id_key:n,'name':name,'category_id':'11' if i<SPLIT else '12',
                     art_key:ORIGIN+'poster.svg','year':'2024','genre':'Aventura',
                     'rating':'7.8','duration':'01:08:00','plot':f'Sinopse local de {name}.',
                     'added':str(now-n*3600),'container_extension':'mp4'})
    return rows


class VodVirtualCatalogTests(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(browser_artwork_namespace())
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        now = int(time.time())
        rows = {k:fixture_rows(k,now) for k in ('movie','series')}

        @contextlib.contextmanager
        def provider(url):
            q = parse_qs(urlsplit(url).query)
            action = q.get('action',[''])[0]
            if action in ('get_vod_streams','get_series'):
                raw = rows['movie' if action=='get_vod_streams' else 'series']
                category = q.get('category_id',[None])[0]
                output = [x for x in raw if not category or x['category_id']==category]
            elif action in ('get_vod_categories','get_series_categories'):
                output = [{'category_id':'11','category_name':'Aventura'},
                          {'category_id':'12','category_name':'Arquivo'}]
            elif action in ('get_vod_info','get_series_info'):
                ident = q.get('vod_id',q.get('series_id',['0']))[0]
                output = {'info':{'plot':'Narrativa enriquecida '+ident,'year':'2023',
                                  'duration':'01:33:00','backdrop_path':[ORIGIN+'backdrop.svg']},
                          'episodes':{'1':[{'id':'7001','title':'Piloto','episode_num':1,
                                            'container_extension':'mp4'}]}}
            elif action:
                output = []
            else:
                output = {'user_info':{'auth':1,'status':'Active'}}
            yield io.BytesIO(json.dumps(output).encode())

        jobs = CatalogJobs(folder/'catalog.db',opener=provider)
        stack.callback(jobs.close)
        stack.enter_context(patch.multiple(server,DB=folder/'db.sqlite3',CATALOG_V3=jobs,
                                           PUBLIC='',RAILWAY=False,SESSIONS={},ATTEMPTS={}))
        server.init()
        http = stack.enter_context(ThreadingHTTPServer(('127.0.0.1',0),server.Handler))
        threading.Thread(target=http.serve_forever,daemon=True).start()
        stack.callback(http.shutdown)
        self.origin = f'http://127.0.0.1:{http.server_port}'
        pw = stack.enter_context(sync_playwright())
        self.browser = pw.chromium.launch(executable_path=os.environ.get('WV_CHROMIUM_PATH') or None,
                                         args=['--no-proxy-server'])
        stack.callback(self.browser.close)
        api = self.browser.new_context()
        device = api.request.post(self.origin+'/api/device/register',data={}).json()
        api.close()
        with server.connect() as db:
            db.execute('UPDATE devices SET expires=? WHERE code=?',(now+30*86400,device['code']))
        jobs.enqueue(device['code'],'http://example.invalid/get.php?username=test&password=fake&type=m3u_plus')
        self.assertTrue(jobs.process_one())
        self.token = device['token']

    def page_at(self,width,height,kind,path='/tv?from=msx'):
        ua = ('SMART-TV Tizen MSX' if 'from=msx' in path or path.startswith('/msx/cinema') else
              'Mozilla/5.0 (Linux; Android 11; Android TV) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36')
        page = self.browser.new_page(viewport={'width':width,'height':height}, user_agent=ua)
        select_startup_profile(page)
        self.addCleanup(page.close)
        page.set_default_timeout(7500)
        token = json.dumps(self.token)
        page.add_init_script(
            f'localStorage.setItem("wv_native_token",{token});'
            f'localStorage.setItem("wv_device_token",{token});')
        page.add_init_script("""window.vodDetailsCalls=[];
          const fetch0=window.fetch;
          window.fetch=function(input,init){
            const url=typeof input==='string'?input:(input&&input.url)||'';
            if(url.includes('/xtream/details')&&document.querySelector('.wvVodCatalog')){
              const call={at:performance.now(),aborted:false,args:JSON.parse(init.body||'{}')};
              window.vodDetailsCalls.push(call);
              if(init.signal)init.signal.addEventListener('abort',()=>{call.aborted=true},{once:true});
            }
            return fetch0.apply(this,arguments);
          };""")
        def art(route):
            portrait = route.request.url.endswith('/poster.svg')
            width,height = (340,500) if portrait else (1280,720)
            route.fulfill(content_type='image/svg+xml',body=f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"><rect width="100%" height="100%" fill="#8261b3"/></svg>')
        page.route(ORIGIN+'**',art)
        errors = []
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(self.origin+path)
        tab = page.locator(f'#topNav [data-nav={kind}]')
        expect(tab).to_be_visible()
        expect(page.locator('#wvHomePreload')).to_have_count(0, timeout=5500)
        self.remote(page,tab)
        root = page.locator(f'.wvVodCatalog[data-kind={kind}]')
        expect(root).to_be_visible()
        return page,root,tab,errors

    @staticmethod
    def remote(page,target):
        target.focus()
        page.keyboard.press('Enter')

    def test_categories_keep_provider_order_on_msx_and_android(self):
        # The provider declares Aventura before Arquivo (reverse alphabetical).
        for path in ('/tv?from=msx','/tv'):
            for kind in ('movie','series'):
                with self.subTest(path=path,kind=kind):
                    page,root,_,errors=self.page_at(1280,720,kind,path)
                    groups=root.locator('.wvVodCategory[data-vod-category^="group:"]')
                    expect(groups).to_have_count(2)
                    self.assertEqual(groups.evaluate_all("(rows)=>rows.map(row=>row.dataset.vodCategory)"),['group:11','group:12'])
                    # Selecting another category fetches another indexed window.
                    self.remote(page,groups.last)
                    expect(groups.last).to_have_attribute('aria-current','true')
                    self.assertEqual(groups.evaluate_all("(rows)=>rows.map(row=>row.dataset.vodCategory)"),['group:11','group:12'])
                    self.assertEqual(errors,[])
                    page.close()

    def test_premium_remote_category_rows_and_dpad(self):
        for path,width,height in (('/msx/cinema',960,540),('/msx/cinema',1920,1080),('/tv',1280,720)):
            for kind in ('movie','series'):
                with self.subTest(path=path,size=(width,height),kind=kind):
                    page,root,_,errors=self.page_at(width,height,kind,path)
                    categories=root.locator('.wvVodCategories')
                    groups=categories.locator('[data-vod-category^="group:"]')
                    expect(groups).to_have_count(2)
                    first=groups.first;last=groups.last
                    self.remote(page,first)
                    expect(first).to_have_attribute('aria-current','true')
                    expect(root.locator('.wvVodCard').first).to_be_visible()
                    expect(first.locator('.wvVodCategoryCount')).to_have_text(re.compile(r'1[.,\s]?200'))
                    self.assertEqual(first.evaluate("e=>getComputedStyle(e,'::after').content"),'"✓"')
                    self.assertLessEqual(categories.evaluate('e=>e.scrollWidth-e.clientWidth'),1)
                    first.focus();page.keyboard.press('ArrowDown')
                    expect_catalog_focus(last)
                    page.keyboard.press('Enter')
                    expect(last).to_have_attribute('aria-current','true')
                    expect(first).to_have_attribute('aria-current','false')
                    expect(root.locator('.wvVodCard').first.locator('.wvVodCardTitle')).to_have_text(('Filme' if kind=='movie' else 'Série')+' 0001')
                    self.assertNotEqual(last.locator('.wvVodCategoryCount').inner_text(),'')
                    last.locator('.wvVodCategoryName').evaluate("e=>e.textContent='Categoria longa '+('SemEspaços'.repeat(30))")
                    self.assertLessEqual(categories.evaluate('e=>e.scrollWidth-e.clientWidth'),1)
                    self.assertLessEqual(last.locator('.wvVodCategoryName').evaluate('e=>e.clientHeight'),45)
                    expect(page.locator('select[aria-label=Categoria]:visible')).to_have_count(0)
                    expect(page.get_by_text('Mais categorias →',exact=True)).to_have_count(0)
                    self.assertEqual(errors,[])
                    page.close()

    def test_geometry_paging_sidebar_and_back_both_catalogs(self):
        for kind in ('movie','series'):
            for width,height in ((1280,720),(1920,1080)):
                with self.subTest(kind=kind,viewport=(width,height)):
                    page,root,tab,errors = self.page_at(width,height,kind)
                    cards = root.locator('.wvVodCard[data-vod-index]')
                    viewport = root.locator('.wvVodViewport')
                    sidebar = root.locator('.wvVodSidebar')
                    catalogue = root.locator('.wvVodCategory[data-vod-category="group:11"]')
                    self.remote(page,catalogue)
                    expect(catalogue).to_have_attribute('aria-current','true')
                    expect(cards.nth(11)).to_be_visible()
                    count = root.locator('.wvVodCategoryCount',has_text=re.compile(r'1[.,\s]?200'))
                    expect(count.first).to_be_visible()
                    geometry = viewport.evaluate("""p=>{
                      const box=p.getBoundingClientRect();
                      const rects=[...p.querySelectorAll('.wvVodCard')].map(e=>e.getBoundingClientRect());
                      const full=rects.filter(r=>r.y>=box.y-2&&r.bottom<=box.bottom+2&&r.left>=box.left-2&&r.right<=box.right+2);
                      const rows={};full.forEach(r=>{let k=Math.round(r.y);rows[k]=(rows[k]||0)+1});
                      return {rows:Object.values(rows),count:rects.length,footer:box.bottom,innerHeight,body:document.body.scrollHeight};
                    }""")
                    self.assertEqual(geometry['rows'],[6,6],geometry)
                    self.assertLessEqual(geometry['count'],48)
                    self.assertLessEqual(geometry['footer'],height+2)
                    self.assertLessEqual(geometry['body'],height+2)

                    # Direct DOM focus only establishes the starting point. All
                    # subsequent navigation, paging and returns are D-pad actions.
                    def card(i):
                        return root.locator(f'.wvVodCard[data-vod-index="{i}"]')
                    card(0).focus()
                    page.keyboard.press('ArrowLeft')
                    expect_catalog_focus(catalogue)
                    page.keyboard.press('ArrowRight')
                    expect_catalog_focus(card(0))
                    page.keyboard.press('ArrowRight')
                    expect_catalog_focus(card(1))
                    page.keyboard.press('ArrowDown')
                    expect_catalog_focus(card(7))
                    page.keyboard.press('ArrowUp')
                    expect_catalog_focus(card(1))
                    page.keyboard.press('ArrowUp')
                    expect_catalog_focus(root.locator('#wvVodOrder'))
                    page.keyboard.press('ArrowDown')
                    expect_catalog_focus(card(1))

                    for logical in range(7,116,6):
                        page.keyboard.press('ArrowDown')
                        expect_catalog_focus(card(logical))
                        self.assertLessEqual(cards.count(),48)
                    # More than the first network page loaded; early rows left DOM.
                    expect(card(0)).to_have_count(0)
                    page.wait_for_function("""()=>{
                      const e=document.querySelector('.wvVodCard[data-vod-index="115"]');
                      if(!e)return false;
                      const r=e.getBoundingClientRect(),v=e.closest('.wvVodViewport').getBoundingClientRect();
                      return r.y>=v.y-2&&r.bottom<=v.bottom+2
                    }""",timeout=600)
                    page.keyboard.press('Escape')
                    expect(tab).to_be_focused()
                    page.keyboard.press('ArrowDown')
                    expect_catalog_focus(card(115))
                    page.keyboard.press('Escape')
                    expect(tab).to_be_focused()
                    page.keyboard.press('Escape')
                    expect(page.locator('#topNav [data-nav=home]')).to_have_attribute('aria-current','page')
                    self.assertEqual(errors,[])
                    page.close()

    def test_weak_cpu_dpad_never_replays_catalog_moves(self):
        for path, kind in (('/tv?from=msx','movie'), ('/tv','series')):
            for width,height in ((960,540),(1280,720),(1920,1080)):
                with self.subTest(path=path,viewport=(width,height)):
                    page,root,_,errors = self.page_at(width,height,kind,path)
                    session = page.context.new_cdp_session(page)
                    session.send('Emulation.setCPUThrottlingRate',{'rate':6})
                    first=root.locator('.wvVodCard[data-vod-index="0"]')
                    expect(first).to_be_visible()
                    first.focus()
                    result=page.evaluate("""async()=>{
                      const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
                      const anchor=document.querySelector('.wvVodCatalog');
                      const focusNode=()=>document.activeElement===anchor?
                        document.getElementById(anchor.getAttribute('aria-activedescendant')):document.activeElement;
                      const index=()=>Number(focusNode().dataset.vodIndex);
                      const key=(key,repeat=false)=>document.activeElement.dispatchEvent(
                        new KeyboardEvent('keydown',{key,repeat,bubbles:true,cancelable:true}));
                      const reads=[];
                      const record=label=>{
                        if(/msxVodRemoteKey|msxVodScheduleKey/.test(new Error().stack))reads.push(label);
                      };
                      const patch=(obj,name)=>{
                        const descriptor=Object.getOwnPropertyDescriptor(obj,name);
                        if(!descriptor||!descriptor.configurable)return;
                        if(descriptor.get){
                          const get=descriptor.get;
                          Object.defineProperty(obj,name,{...descriptor,get(){
                            record(name);return get.call(this);
                          }});
                        }else if(typeof descriptor.value==='function'){
                          const value=descriptor.value;
                          Object.defineProperty(obj,name,{...descriptor,value:function(...args){
                            record(name);return value.apply(this,args);
                          }});
                        }
                      };
                      for(const name of ['getBoundingClientRect','getClientRects','scrollHeight','clientWidth'])
                        patch(Element.prototype,name);
                      for(const name of ['offsetTop','offsetLeft','offsetWidth','offsetHeight'])
                        patch(HTMLElement.prototype,name);
                      patch(window,'getComputedStyle');
                      let nativeFocusCalls=0;
                      const originalFocus=HTMLElement.prototype.focus;
                      HTMLElement.prototype.focus=function(...args){
                        nativeFocusCalls++;return originalFocus.apply(this,args);
                      };
                      const before=[];
                      for(let cycle=0;cycle<6;cycle++){
                        for(const step of ['ArrowRight','ArrowDown','ArrowRight','ArrowUp','ArrowLeft','ArrowLeft']){
                          const from=index();
                          key(step);await frame();await frame();
                          before.push([step,index()-from]);
                        }
                      }
                      const start=index();
                      for(let i=0;i<30;i++)key('ArrowRight',i!==0);
                      await frame();await frame();
                      const repeatBurst=index()-start;
                      key('ArrowLeft');await frame();await frame();
                      for(let i=0;i<30;i++)key('ArrowRight');
                      await frame();await frame();
                      const clickBurst=index()-start,card=index();
                      for(let reset=0;reset<6&&index()>0;reset++){
                        key('ArrowLeft');await frame();await frame();
                      }
                      for(const step of ['ArrowLeft','ArrowUp','ArrowDown','ArrowRight']){
                        key(step);await frame();await frame();
                      }
                      const viewport=document.querySelector('.wvVodViewport');
                      return {before,clickBurst,repeatBurst,card,final:index(),reads,nativeFocusCalls,anchorActive:document.activeElement===anchor,anchorRole:anchor.getAttribute('role'),scroll:viewport.scrollTop,
                        scrollX:viewport.scrollLeft,pageScroll:document.scrollingElement.scrollTop};
                    }""")
                    expected=[('ArrowRight',1),('ArrowDown',6),('ArrowRight',1),
                              ('ArrowUp',-6),('ArrowLeft',-1),('ArrowLeft',-1)]*6
                    self.assertEqual([tuple(step) for step in result['before']],expected,result)
                    self.assertEqual(result['repeatBurst'],1,result)
                    self.assertEqual(result['clickBurst'],1,result)
                    self.assertEqual(result['card'],1,result)
                    self.assertEqual(result['final'],0,result)
                    self.assertEqual(result['reads'],[],result)
                    self.assertEqual(result['nativeFocusCalls'],1,result)
                    self.assertTrue(result['anchorActive'],result)
                    self.assertEqual(result['anchorRole'],'application',result)
                    self.assertEqual([result['scroll'],result['scrollX'],result['pageScroll']],[0,0,0],result)
                    self.assertEqual(errors,[])
                    page.close()

    def test_metadata_debounce_cancellation_sort_and_details_return(self):
        for kind,width,height in (('movie',1280,720),('series',1920,1080)):
            with self.subTest(kind=kind):
                page,root,tab,errors = self.page_at(width,height,kind)
                word = 'Filme' if kind=='movie' else 'Série'
                def card(i):
                    return root.locator(f'.wvVodCard[data-vod-index="{i}"]')
                expect(card(4)).to_be_visible()
                held = {}
                target = {}
                def detail_route(route):
                    ident = str(route.request.post_data_json['id'])
                    if ident == target.get('release'):
                        route.continue_()
                    else:
                        held[ident]=route
                page.route('**/api/device/xtream/details',detail_route)
                # Keep details held so settled editorial text must come from the index.
                card(1).focus()
                page.evaluate('window.vodDetailsCalls.length=0')
                page.evaluate("""()=>window.addEventListener('keydown', e=>{
                  if(e.key==='ArrowRight')window.vodLastFocus=performance.now();
                },true)""")
                page.keyboard.press('ArrowRight')
                # A second deliberate step follows the first paint-frame commit,
                # rather than queuing hidden movement inside the same frame.
                expect_catalog_focus(card(2))
                page.keyboard.press('ArrowRight')
                expect_catalog_focus(card(3))
                first_title = card(3).locator('.wvVodCardTitle').text_content().strip()
                expect(root.locator('.wvVodTitle')).to_have_text(first_title,timeout=1000)
                expect(root.locator('.wvVodFacts')).to_contain_text('2024',timeout=180)
                expect(root.locator('.wvVodSynopsis')).to_contain_text('Sinopse local',timeout=180)
                page.wait_for_function('window.vodDetailsCalls.length===1',timeout=1100)
                first = page.evaluate('window.vodDetailsCalls[0].at-window.vodLastFocus')
                # The network stays quiet for the hardware budget (450 ms)
                # measured from the last key, not from setup before the burst.
                self.assertGreaterEqual(first,425)
                self.assertLess(first,750)
                desired_title = card(4).locator('.wvVodCardTitle').text_content().strip()
                target['release'] = str(int(desired_title.split()[-1]))
                with page.expect_response(lambda response:response.url.endswith('/xtream/details') and
                                          str(response.request.post_data_json.get('id'))==target['release'],
                                          timeout=2500) as enriched:
                    page.keyboard.press('ArrowRight')
                    expect_catalog_focus(card(4))
                    expect(root.locator('.wvVodTitle')).to_have_text(desired_title,timeout=1000)
                self.assertEqual(enriched.value.status,200)
                final_title = desired_title
                page.wait_for_function('window.vodDetailsCalls[0].aborted',timeout=700)
                page.wait_for_function('window.vodDetailsCalls.length===2',timeout=1100)
                # Real provider resolves the final details; no stale response
                # from the aborted 2137 request may replace the focused title.
                expect(root.locator('.wvVodSynopsis')).to_contain_text('Narrativa enriquecida '+str(int(final_title.split()[-1])))
                expect(root.locator('.wvVodTitle')).to_have_text(final_title)
                page.unroute('**/api/device/xtream/details',detail_route)

                order = root.locator('#wvVodOrder')
                card(4).focus()
                page.keyboard.press('ArrowUp')
                expect_catalog_focus(order)
                page.keyboard.press('Enter')
                expect(order).to_have_accessible_name(re.compile(r'Ordenação:\s*Z[–-]A'))
                expect(card(0).locator('.wvVodCardTitle')).to_have_text(f'{word} 2140')
                # Verify ordering isn't lexical Z–A by cycling to latest added.
                page.keyboard.press('Enter')
                expect(order).to_have_accessible_name(re.compile('mais recentes|recém|adicionados',re.I))
                expect(card(0).locator('.wvVodCardTitle')).to_have_text(f'{word} 0001')
                self.remote(page,card(4))
                detail = page.locator('#detail')
                expect(detail).to_be_visible()
                page.keyboard.press('Escape')
                expect(detail).to_be_hidden()
                expect_catalog_focus(card(4))

                # Pointer engines need not move native focus on a click.
                # Clicking a different result must restore that exact card,
                # not the old aria-activedescendant when the dialog closes.
                page.keyboard.press('ArrowLeft')
                expect_catalog_focus(card(3))
                clicked=card(1)
                card_title=clicked.locator('.wvVodCardTitle').text_content()
                clicked.dispatch_event('click')
                expect(page.locator('#detailTitle')).to_have_text(card_title)
                expect(root).not_to_have_attribute('aria-activedescendant',re.compile('.+'))
                page.keyboard.press('Escape')
                expect_catalog_focus(clicked)
                self.assertEqual(errors,[])
                page.close()
