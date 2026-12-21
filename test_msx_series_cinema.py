"""Isolation and syntax checks on the delivered MSX-only bundle."""
import json
import subprocess
import unittest

import msx_series_cinema
import server
from test_tv_webos_legacy_js import InlineScripts


class MsxSeriesCinemaTests(unittest.TestCase):
    def test_series_titles_only_remove_confirmed_import_indexes(self):
        title = msx_series_cinema.catalog_series_title
        self.assertEqual(title('1 CONTRA TODOS S01E01', 'CONTRA TODOS'), 'CONTRA TODOS')
        self.assertEqual(title('#1 | Contra Todos S01E01'), 'Contra Todos')
        self.assertEqual(title('1 Contra Todos S01E01'), '1 Contra Todos')
        self.assertEqual(title('1 - 1 Contra Todos S01E01'), '1 Contra Todos')
        self.assertEqual(title('1 - Contra Todos S01E01', 'Contra Todos'), 'Contra Todos')
        self.assertEqual(title('24 Horas S02E01', '24 Horas'), '24 Horas')
        self.assertEqual(title('24 - Legacy S01E01'), '24 - Legacy')
        self.assertEqual(title('9-1-1 S01E01'), '9-1-1')
        self.assertEqual(title('001. Contra Todos S01E01'), 'Contra Todos')
        self.assertEqual(title('3% S01E01'), '3%')
        self.assertEqual(title('1 Contra Todos S01E01', 'Contra Todas'), '1 Contra Todos')

    def test_back_handlers_compose_without_consuming_tv_parity(self):
        # Run the actual generated handler, not a literal substring of its
        # first statements. Both parities must own Back only in their scope.
        routes = {}
        for route in ("msx-tv.html", "msx-cinema.html"):
            parser = InlineScripts()
            parser.feed(server.ASSETS[route])
            routes[route] = parser.scripts
        result = subprocess.run(["node", "--expose-internals", "-e", """
          const {parse}=require('internal/deps/acorn/acorn/dist/acorn');
          const assert=require('assert'), vm=require('vm');
          const routes=JSON.parse(require('fs').readFileSync(0,'utf8'));
          function find(node){
            if(!node || typeof node!=='object')return null;
            if(node.type==='AssignmentExpression'){
              const l=node.left, o=l.object;
              if(l.type==='MemberExpression'&&l.property.name==='onclick'&&o.type==='CallExpression'&&
                 o.callee.name==='$'&&o.arguments[0].value==='detailClose')return node.right;
            }
            for(const key of Object.keys(node)){
              const child=node[key];
              if(Array.isArray(child)){for(const item of child){const found=find(item);if(found)return found}}
              else {const found=find(child);if(found)return found}
            }
            return null;
          }
          function run(route, cinemaOwns, parityOwns, kind){
            const traces=[];
            for (const source of routes[route]){
              const fn=find(parse(source,{ecmaVersion:5}));
              if(!fn)continue;
              const ctx={chosen:{kind},playSerial:0,detailReturn:null,wvMsxSeriesTrail:['saved'],
                wvSeriesExit:()=>{traces.push('cinema');return cinemaOwns},
                wvParitySeriesBack:()=>{traces.push('parity');return parityOwns},
                show:(id,on)=>{assert.strictEqual(id,'detail');assert.strictEqual(on,false);traces.push('close')},
                msxVodRestoreDetail:()=>true};
              vm.runInNewContext('('+source.slice(fn.start,fn.end)+')()',ctx);
              assert.strictEqual(ctx.playSerial,traces.includes('close')?1:0);
              return traces;
            }
            assert.fail('No detail Back handler for '+route);
          }
          assert.deepStrictEqual(run('msx-tv.html',true,true,'series'),['parity']);
          assert.deepStrictEqual(run('msx-tv.html',false,false,'movie'),['close']);
          assert.deepStrictEqual(run('msx-cinema.html',true,true,'series'),['cinema']);
          assert.deepStrictEqual(run('msx-cinema.html',false,true,'series'),['cinema','parity']);
          assert.deepStrictEqual(run('msx-cinema.html',false,false,'series'),['cinema','parity','close']);
        """], input=json.dumps(routes), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_detail_open_selects_one_metadata_owner(self):
        ordinary = server.ASSETS["msx-tv.html"]
        cinema = server.ASSETS["msx-cinema.html"]
        # Exercise the actual opening prologue before its shared Xtream
        # branch, with Cinema both claiming and declining the same open.
        tail = "if(i.direct&&(i.kind==='movie'||i.kind==='series'))"
        start = "show('detail',true);"
        def block(html):
            body = html.split("function details(i)", 1)[1]
            return body.partition(start)[1] + body.partition(start)[2].split(tail,1)[0]
        script = """
            const assert=require('node:assert/strict'),vm=require('node:vm');
            const [ordinary,cinema]=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
            function calls(src, claimed){
                const events=[];
                vm.runInNewContext('(function(i){'+src+'events.push("provider")})({kind:"series",direct:true})',{
                    events, show(){}, detailCurrent:()=>true,
                    wvMsxSeriesStart:()=>{events.push("cinema");return claimed},
                    wvParitySeriesOpen:()=>events.push("parity"),
                    $:()=>({focus:()=>events.push("focus")})
                });
                return events;
            }
            assert.deepEqual(calls(ordinary,true),["focus","parity","provider"]);
            assert.deepEqual(calls(cinema,true),["cinema"]);
            assert.deepEqual(calls(cinema,false),["cinema","focus","parity","provider"]);
        """
        result = subprocess.run(["node","-e",script],input=json.dumps([block(ordinary),block(cinema)]),
                                text=True,capture_output=True)
        self.assertEqual(0,result.returncode,result.stderr)

    def test_isolated_presentation_and_es5(self):
        ordinary = server.ASSETS["msx-tv.html"]
        cinema = msx_series_cinema.apply(ordinary)
        self.assertNotIn("wvMsxSeriesStart", ordinary)
        self.assertIn("wvMsxHtmlOnly&&wvMovieEnabled()", cinema)
        self.assertIn("s.track.scrollHeight", cinema)
        self.assertIn("resumeItem(upcoming)", cinema)
        html = InlineScripts()
        html.feed(cinema)
        result = subprocess.run(["node", "--expose-internals", "-e", """
          const {parse}=require('internal/deps/acorn/acorn/dist/acorn');
          JSON.parse(require('fs').readFileSync(0,'utf8')).forEach(s=>parse(s,{ecmaVersion:5}));
        """], input=json.dumps(html.scripts), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class MsxSeriesBrowserTests(unittest.TestCase):
    from test_tv_vod_virtual_catalog import VodVirtualCatalogTests as fixture
    setUp = fixture.setUp
    page_at = fixture.page_at
    remote = staticmethod(fixture.remote)

    def test_fullscreen_series_cast_uses_authorized_filmography_and_restores_focus(self):
        from unittest.mock import patch
        from playwright.sync_api import expect
        tmdb = {"id": 55, "name": "Série 2140", "first_air_date": "2023-01-01",
                "credits": {"cast": [{"id": 37, "name": "Ada Exemplo", "character": "Ada", "profile_path": "/cast.jpg"}]}}
        films = {(server.movie_meta.actor_title("Filme 2140"), "2024"): ""}
        with patch.object(server.MOVIE_METADATA, "series", return_value=tmdb), \
                patch.object(server.MOVIE_METADATA, "actor", return_value=films):
            for width,height in ((1280,720),(1920,1080)):
                with self.subTest(width=width):
                    page, catalog, _, errors = self.page_at(width,height,"series","/msx/cinema?from=msx")
                    page.route("https://image.tmdb.org/**",lambda r:r.fulfill(
                        content_type="image/svg+xml",body='<svg xmlns="http://www.w3.org/2000/svg" width="185" height="185"/>'))
                    card=catalog.locator('.wvVodCard[data-vod-index="0"]')
                    key=card.get_attribute('data-item-key')
                    self.remote(page,card)
                    panel=page.locator('#detail.wvSeriesDetail')
                    expect(panel).to_have_attribute('aria-activedescendant','detailPlay')
                    page.keyboard.press('ArrowUp')
                    expect(panel).to_have_attribute('aria-activedescendant','detailClose')
                    expect(page.locator('#topNav')).to_be_hidden()
                    box=panel.bounding_box()
                    self.assertEqual((box['x'],box['y'],box['width'],box['height']),(0,0,width,height))
                    actor=panel.get_by_role('button',name='Ada Exemplo · Ada')
                    expect(actor).to_be_visible()
                    image=actor.locator("img")
                    expect(image).to_have_count(1)
                    image.evaluate("img=>window.originalActorPhoto=img")
                    actor.click()
                    expect(panel.get_by_role('heading',name='Ada Exemplo · Filmes na lista')).to_be_visible()
                    expect(panel.get_by_role('button',name='Filme 2140',exact=True)).to_be_visible()
                    result=panel.get_by_role('button',name='Filme 2140',exact=True)
                    result.evaluate("b=>b.click()")
                    expect(panel.locator('#wvMovieDetails')).to_be_visible()
                    page.keyboard.press('Escape')
                    expect(result).to_have_attribute('data-series-focus','true')
                    page.keyboard.press('Escape')
                    expect(actor).to_have_attribute('data-series-focus','true')
                    self.assertTrue(image.evaluate("img=>img===window.originalActorPhoto"))
                    page.keyboard.press('Escape')
                    expect(catalog.locator('[data-item-key="'+key+'"]')).to_have_attribute('data-tv-focus','true')
                    self.assertEqual(errors,[])
                    page.close()

    def test_m3u_series_canonical_rows_across_categories_and_restores_focus(self):
        import io
        from playwright.sync_api import expect
        api=self.browser.new_context()
        self.addCleanup(api.close)
        device=api.request.post(self.origin+'/api/device/register',data={}).json()
        with server.connect() as conn:
            conn.execute('UPDATE devices SET expires=unixepoch()+2592000 WHERE code=?',(device['code'],))
        entries = [
            ("Aventura", "Amelia S01E03 - Fuga [4K]", 13),
            ("Outra", "Amelia S01E03 - Fuga [FHD]", 113),
            ("Outra", "Amelia S01E03 - Fuga [FHD]", 113),
            ("Aventura", "Amelia T02E04", 24),
            ("Aventura", "Amelia 2 S01E07", 27),
            ("Outra", "Amelia S03E05 - Chegada", 35),
        ]+[("Outra",f"Amelia S03E{n:02d} - Parte {n}",100+n) for n in range(6,19)]
        rows = ['#EXTM3U']
        for group, title, seq in entries:
            rows.extend([f'#EXTINF:-1 group-title="{group}",{title}', f'https://example.invalid/series/{seq}.mp4'])
        server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(('\n'.join(rows)+'\n').encode()))
        self.token=device['token']
        import json
        import re
        from test_tv_vod_virtual_catalog import select_startup_profile
        for path,width,height in (('/msx/cinema?from=msx',1280,720),('/tv',360,800),('/tv',390,844),('/tv',1920,1080)):
            with self.subTest(path=path,width=width):
                msx='msx' in path
                ua=('Mozilla/5.0 (Linux; Android 5.1.1; AFTM Build/LVY48F) AppleWebKit/537.36 Chrome/53.0 Safari/537.36 MSX' if msx else
                    'Mozilla/5.0 (Linux; Android 11; '+('Pixel 6' if width<500 else 'Android TV')+') AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36')
                page=self.browser.new_page(viewport={'width':width,'height':height},user_agent=ua,has_touch=width<500,is_mobile=width<500)
                self.addCleanup(page.close)
                select_startup_profile(page)
                saved=json.dumps(self.token)
                page.add_init_script(f'localStorage.setItem("wv_native_token",{saved});localStorage.setItem("wv_device_token",{saved});')
                errors=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                if msx:
                    cdp=page.context.new_cdp_session(page)
                    cdp.send('Emulation.setCPUThrottlingRate',{'rate':6})
                page.goto(self.origin+path)
                nav=page.locator(('#mobileNav' if width<500 else '#topNav')+' [data-nav=series]')
                nav.tap() if width<500 else nav.click()
                card=page.get_by_role('button',name=re.compile(r'^Amelia S01E03 - Fuga')).first
                card.tap() if width<500 else self.remote(page,card)
                panel=page.locator("#detail")
                opener=panel.get_by_role('button',name='Ver temporadas')
                with page.expect_response('**/api/device/catalog/episodes') as fetch:
                    opener.tap() if width<500 else opener.click()
                self.assertEqual(fetch.value.status,200)
                section=panel.locator('.wvM3uSeriesSection,.wvParityEpisodeSection')
                expect(section.get_by_role('button',name='Temporada 1',exact=True)).to_be_visible()
                expect(section.get_by_role('button',name='Temporada 3',exact=True)).to_be_visible()
                expect(section.get_by_role('button',name='E03 · Fuga',exact=True)).to_have_count(1)
                expect(section.get_by_role('button',name='E07',exact=True)).to_have_count(0)
                back=section.get_by_role('button',name='‹ Voltar à ficha',exact=True)
                expect(back).to_be_visible()
                expect(panel.locator('#detailClose')).to_be_hidden()
                title=section.get_by_role('heading',name='Temporadas e episódios')
                self.assertGreaterEqual(title.bounding_box()['x'],0)
                self.assertGreaterEqual(back.bounding_box()['y'],0)
                self.assertLessEqual(back.bounding_box()['x']+back.bounding_box()['width'],width)
                section.get_by_role('button',name='Temporada 3',exact=True).click()
                final=section.get_by_role('button',name='E05 · Chegada',exact=True)
                expect(final).to_be_visible()
                self.assertLess(final.bounding_box()['y']+final.bounding_box()['height'],height-10)
                if 'msx' in path:
                    page.keyboard.press('ArrowDown')
                    expect(final).to_have_attribute('data-series-focus','true')
                    for _ in range(13):page.keyboard.press('ArrowDown')
                    last=section.get_by_role('button',name='E18 · Parte 18')
                    expect(last).to_have_attribute('data-series-focus','true')
                    rect=last.bounding_box()
                    geometry=panel.evaluate('''p=>{const track=p.querySelector('.wvMsxSeriesTrack'),port=track.parentNode;return {port:port.clientHeight,track:track.scrollHeight,tf:getComputedStyle(track).transform}}''')
                    self.assertLess(rect['y']+rect['height'],height-10,geometry)
                    port=panel.locator('.wvSeriesDetailPort')
                    self.assertEqual(port.evaluate('e=>e.scrollTop'),0)
                    page.evaluate("(keyCode)=>document.dispatchEvent(new KeyboardEvent('keydown',{keyCode,bubbles:true}))",166)
                    self.assertEqual(port.evaluate('e=>e.scrollTop'),0)
                    expect(opener).to_have_attribute('data-series-focus','true')
                else:
                    if width<500:back.tap()
                    else:
                        back.focus()
                        page.keyboard.press('ArrowDown')
                        expect(section.get_by_role('button',name='Temporada 1',exact=True)).to_be_focused()
                        page.keyboard.press('Escape')
                    expect(opener).to_be_focused()
                expect(section).to_have_count(0)
                self.assertEqual(errors,[])
                page.close()

    def test_series_cinema_geometry_posters_and_nested_back(self):
        from unittest.mock import patch
        from playwright.sync_api import expect
        cast=[{"id":400+n,"name":"Ator %s"%n,"character":"Personagem", "profile_path":"/cast.jpg"}
              for n in range(12)]
        meta={"id":55,"name":"Série 2140 (2024)","first_air_date":"2024-01-01",
              "number_of_seasons":1,"vote_average":7.8,"overview":"Sinopse confirmada",
              "genres":[{"name":"Aventura"}],"credits":{"cast":cast},
              "content_ratings":{"results":[{"iso_3166_1":"BR","rating":"16"}]}}
        # Match the provider's details year to its catalogue so the year rail
        # actually contains entries; TMDB deliberately disagrees.
        from contextlib import contextmanager
        import io
        from urllib.parse import parse_qs, urlsplit
        opener=server.CATALOG_V3.direct.opener
        @contextmanager
        def provider(url):
            with opener(url) as response:
                body=response.read()
            if parse_qs(urlsplit(url).query).get('action')==['get_series_info']:
                body=body.replace(b'"year": "2023"',b'"year": "2024"')
            yield io.BytesIO(body)
        meta['first_air_date']='2022-01-01'
        with patch.object(server.CATALOG_V3.direct,'opener',provider),patch.object(server.MOVIE_METADATA,"series",return_value=meta):
            for width,height,code in ((960,540,166),(1280,720,10009),(1920,1080,461)):
                with self.subTest(size=(width,height)):
                    page,catalog,_,errors=self.page_at(width,height,"series","/msx/cinema?from=msx")
                    cdp=page.context.new_cdp_session(page)
                    cdp.send("Emulation.setCPUThrottlingRate",{"rate":6})
                    page.route("https://image.tmdb.org/**",lambda r:r.fulfill(
                        content_type="image/svg+xml",body='<svg xmlns="http://www.w3.org/2000/svg" width="185" height="185"/>'))
                    card=catalog.locator('.wvVodCard[data-vod-index="0"]')
                    self.remote(page,card)
                    panel=page.locator("#detail")
                    expect(panel.locator(".wvSeriesCert")).to_have_text("16")
                    expect(panel.locator("#detailSynopsis")).to_have_text("Narrativa enriquecida 1")
                    expect(panel.locator("#detailTitle")).not_to_contain_text("(2024)")
                    season=panel.get_by_role("button",name="Ver temporadas")
                    season.click()
                    expect(panel.get_by_role("button",name="E01 · Piloto")).to_be_visible()
                    page.keyboard.press("Escape")
                    expect(season).to_have_attribute("data-series-focus","true")
                    rail=panel.locator('.wvSeriesRelated[data-rail="category"]')
                    year=panel.locator('.wvSeriesRelated[data-rail="year"]')
                    expect(year.get_by_role("heading")).to_have_text("Lançados em 2024")
                    img=rail.locator("img").first
                    expect(img).to_be_visible()
                    page.wait_for_function("document.querySelector('.wvSeriesCover img').naturalWidth > 0")
                    geometry=panel.evaluate("""p=>{
                      const rect=e=>e.getBoundingClientRect();
                      const port=p.querySelector('.wvSeriesDetailPort');
                      const cast=p.querySelector('.wvSeriesCast');
                      const poster=p.querySelector('.wvSeriesCover');
                      const tip=rect(p.querySelector('#detailClose'));
                      const img=cast.querySelector('img');
                      const cards=[...cast.querySelectorAll('button')].filter(b=>rect(b).right<=innerWidth*.95);
                      return {actors:cards.length,castBottom:rect(cast).bottom,fh:innerHeight,
                              castTop:rect(cast).top,backBottom:tip.bottom,ratio:rect(poster).width/rect(poster).height,
                              scroll:port.scrollTop,bg:getComputedStyle(p).backgroundColor,
                              align:getComputedStyle(img).objectPosition};
                    }""")
                    self.assertGreaterEqual(geometry["actors"],8,geometry)
                    self.assertLess(geometry["castBottom"],height)
                    self.assertGreater(geometry["castTop"],geometry["backBottom"])
                    self.assertAlmostEqual(geometry["ratio"],2/3,places=2)
                    self.assertEqual((geometry["scroll"],geometry["bg"],geometry["align"]),(0,"rgb(8, 10, 18)","50% 20%"))
                    original=rail.locator("button").first.get_attribute("id")
                    rail.locator("button").first.evaluate("b=>b.click()")
                    expect(panel).to_have_attribute("aria-activedescendant","detailPlay")
                    page.evaluate("(keyCode)=>document.dispatchEvent(new KeyboardEvent('keydown',{keyCode,bubbles:true}))",code)
                    expect(panel).to_have_attribute("aria-activedescendant",original)
                    self.assertEqual(errors,[])
                    page.close()
