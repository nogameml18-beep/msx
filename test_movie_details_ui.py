"""Movie details rendering and remote geometry with real Chromium."""
import os
import unittest

from playwright.sync_api import expect, sync_playwright
from movie_details_ui import HTML, STYLE, SCRIPT


class MovieDetailsUITests(unittest.TestCase):
    def setUp(self):
        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        self.browser = pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
        self.addCleanup(self.browser.close)

    def open(self, width, height, *, touch=False, lite=False):
        page = self.browser.new_page(viewport={'width': width, 'height': height}, has_touch=touch,
                                reduced_motion='no-preference')
        self.addCleanup(page.close)
        page.set_content('<!doctype html><style>' + STYLE + '</style><body class="' +
                         ('perf-lite' if lite else '') + '">' + HTML + '</body><script>' + SCRIPT + '</script>')
        page.evaluate("""touch=>{window.actions=[];let cb={isTouch:()=>touch};
          for(const name of ['play','favorite','later','related','actor','category','back'])
             cb[name]=(...v)=>actions.push([name,...v]);
          window.film=WvMovieDetails.create(document.querySelector('#wvMovieDetails'), cb);
          document.addEventListener('keydown',e=>{if(film.handleKey(e))e.preventDefault()});
        }""", touch)
        return page

    def data(self):
        return dict(title='Cinema 4K (2020)', original_title='Cinema', release_date='2020-06-24',
                    year=2020, genres=['Drama','Ação'], runtime_minutes=124,
                    certification='16', rating=7.2, vote_count=2450, countries=['Brasil'],
                    studios=['WhoVision'], tagline='Uma história', overview='Uma sinopse.',
                    directors=['Diretora'], writers=['Roteirista'], category='Filmes 4K',
                    cast=[dict(name='Ana Clara', character='Principal')] * 12,
                    related_category=[dict(id=str(i), name='Próximo '+str(i)) for i in range(25)],
                    related_year=[dict(id='9', name='Do mesmo ano')])

    def show(self,page,details,opts=None):
        page.evaluate('args=>film.show(...args)',
                      [dict(id='77', name='Nome local'), details, opts or {}])

    def test_async_metadata_keeps_the_existing_back_control_attached(self):
        for touch,width,height in ((True,360,800),(True,390,844),(False,1280,720)):
            with self.subTest(touch=touch,width=width):
                page=self.open(width,height,touch=touch)
                self.show(page,{'title':'Cinema'})
                back=page.locator('#detailClose')
                back.evaluate("button=>window.initialBack=button")
                if touch:
                    back.focus()
                else:
                    page.keyboard.press('ArrowUp')
                page.evaluate("film.patch({overview:'Sinopse carregada',cast:[{name:'Ada'}]})")
                expect(page.locator('#detailSynopsis')).to_have_text('Sinopse carregada')
                self.assertTrue(back.evaluate("button=>button===window.initialBack && button.isConnected"))
                if touch:
                    expect(back).to_be_focused()
                    back.tap()
                else:
                    expect(back).to_have_class('wvmdBack wvmdFocused')
                    page.keyboard.press('Enter')
                self.assertEqual(page.evaluate("actions.map(a=>a[0])"),['back'])

    def test_complete_screen_and_real_actions(self):
        for size in [(960,540),(1280,720),(1920,1080)]:
            with self.subTest(size=size):
                page=self.open(*size)
                self.show(page,self.data(),{'progress':.45,'favorite':False,'canLater':True})
                expect(page.locator('#wvMovieDetails')).to_be_visible()
                expect(page.locator('#detailPlay')).to_have_css('background-color','rgb(229, 9, 20)')
                expect(page.get_by_role('heading',name='Cinema 4K',exact=True)).to_be_visible()
                buttons=[page.locator('#'+name).bounding_box() for name in ('detailPlay','detailFav','detailLater')]
                self.assertEqual(len({b['y'] for b in buttons}),1)
                self.assertTrue(all(a['x']+a['width']<b['x'] for a,b in zip(buttons,buttons[1:])))
                expect(page.get_by_text('★ 7,2',exact=True)).to_be_visible()
                expect(page.get_by_text('24 de junho de 2020',exact=True)).to_be_attached()
                expect(page.get_by_text('16 anos',exact=True)).to_be_attached()
                expect(page.get_by_text('AC',exact=True)).to_have_count(12)
                expect(page.get_by_role('heading',name='Mais em Filmes 4K')).to_be_attached()
                self.assertLessEqual(page.locator('.wvmdRelated').count(),21)
                expect(page.locator('.wvmdFocused')).to_have_text('▶ Continuar')
                page.keyboard.press('Enter')
                self.assertEqual(page.evaluate('actions[0][0]'),'play')
                page.keyboard.press('ArrowRight')
                page.keyboard.press('Enter')
                self.assertEqual(page.evaluate('actions[1][2]'),True)
                page.evaluate('film.patch(null,{favorite:true})')
                expect(page.locator('.wvmdFocused')).to_have_text('★ Favoritado')
                for _ in range(4):
                    page.keyboard.press('ArrowDown')
                expect(page.locator('.wvmdFocused')).to_have_attribute('id','wvMovieCategory')
                page.wait_for_function('''()=> {
                  const about=document.querySelector('.wvmdAbout').getBoundingClientRect();
                  return about.top>=0 && about.bottom<=innerHeight && document.querySelector('#wvMovieDetails').scrollTop===0;
                }''')
                page.keyboard.press('Escape')
                self.assertEqual(page.evaluate('actions[2][0]'),'back')

    def test_cinema_v2_first_fold_and_compact_save(self):
        for width,height in [(960,540),(1280,720),(1920,1080)]:
            with self.subTest(size=(width,height)):
                page=self.open(width,height)
                if width==960:
                    session=page.context.new_cdp_session(page)
                    session.send('Emulation.setCPUThrottlingRate',{'rate':6})
                data=dict(self.data(),title='Uma aventura espacial e a última história da capitã (2020)',overview=' '.join(['Uma aventura do cinema com uma sinopse longa.']*30))
                self.show(page,data,{'canLater':True,'progress':.42})
                page.wait_for_function("""()=>document.querySelector('.wvmdTrack').style.transform==='translate3d(0px, 0px, 0px)'""")
                result=page.evaluate("""()=> {
                  const rect=s=>document.querySelector(s).getBoundingClientRect();
                  const style=s=>getComputedStyle(document.querySelector(s));
                  const rail=rect('.wvmdCast .wvmdRailViewport');
                  const inset=rect('.wvmdEditorial');
                  const heading=rect('.wvmdMore h2'), poster=rect('.wvmdMore .wvmdPoster');
                  const actors=[...document.querySelectorAll('.wvmdActor')].filter(b=>{
                    const r=b.getBoundingClientRect();
                    return r.right<=rail.right+.1&&r.bottom<=innerHeight&&r.left>=rail.left;
                  }).length;
                  return {actors, heading:heading.top, peek:innerHeight-poster.top,
                    cut:poster.bottom>innerHeight, actorBottom:rail.bottom, editorial:inset.width,
                    back:rect('#detailClose').width, play:rect('#detailPlay').height,
                    later:rect('#detailLater').width, uppercase:style('#detailTitle').textTransform,
                    posterHeight:poster.height, backdrop:rect('.wvmdBackdrop').height,
                    gradients:getComputedStyle(document.querySelector('.wvmdBackdrop'),'::after').backgroundImage,
                    synopsis:rect('#detailSynopsis').height, synopsisLine:parseFloat(style('#detailSynopsis').lineHeight)};
                }""")
                print(f'CINEMA_V2 {width}x{height} {result}',flush=True)
                self.assertGreaterEqual(result['actors'],8,result)
                self.assertLessEqual(result['actors'],10,result)
                self.assertGreaterEqual(result['heading'],result['actorBottom'],result)
                self.assertTrue(.65*height<=result['heading']<=.86*height,result)
                self.assertGreater(result['peek'],24,result)
                self.assertTrue(result['cut'],result)
                self.assertTrue(.64*height<=result['backdrop']<=.71*height,result)
                self.assertTrue(.58*width<=result['editorial']<=.61*width,result)
                self.assertEqual(result['uppercase'],'uppercase')
                self.assertEqual(result['gradients'].count('linear-gradient'),2)
                self.assertTrue(result['synopsisLine']*2.8<=result['synopsis']<=3*result['synopsisLine']+.1,result)
                if width==1280:
                    self.assertTrue(38<=result['back']<=42,result)
                    self.assertTrue(40<=result['play']<=44,result)
                expect(page.locator('.wvmdCertificate')).to_have_text('16')
                expect(page.locator('.wvmdCertificate')).to_have_css('background-color','rgb(190, 28, 46)')
                later=page.get_by_role('button',name='Assistir mais tarde',exact=True)
                expect(later).to_have_attribute('aria-pressed','false')
                page.keyboard.press('ArrowRight');page.keyboard.press('ArrowRight');page.keyboard.press('Enter')
                self.assertEqual(page.evaluate('actions[0][0]'),'later')
                page.evaluate('film.patch(null,{later:true})')
                expect(page.get_by_role('button',name='Remover de Assistir mais tarde')).to_have_attribute('aria-pressed','true')
                self.assertEqual(page.locator('#wvMovieDetails').evaluate('r=>r.scrollTop'),0)

    def test_sparse_html_safe_touch_and_performance_mode(self):
        page=self.open(390,844,touch=True)
        self.show(page,{'title':'<img onerror=throw 1>','backdrop':'javascript:throw 1'})
        expect(page.get_by_role('heading',name='<img onerror=throw 1>')).to_be_visible()
        expect(page.locator('#detailSynopsis')).to_be_hidden()
        expect(page.locator('#detailSynopsis')).to_have_text('')
        expect(page.locator('.wvmdBackdrop img')).to_have_count(0)
        expect(page.get_by_role('heading',name='Elenco')).to_have_count(0)
        expect(page.get_by_role('button',name='⚙ Configurações')).to_have_count(0)
        page.get_by_role('button',name='▶ Assistir',exact=True).tap()
        self.assertEqual(page.evaluate('actions.at(-1)[0]'),'play')

        page=self.open(960,540,lite=True)
        self.show(page,self.data())
        page.wait_for_function("""()=>getComputedStyle(document.querySelector('.wvmdTrack')).transitionDuration==='0s'""")
        page.evaluate("""()=>{window.layoutReads=0;
           for(const k of ['offsetLeft','offsetTop','offsetWidth','offsetHeight','clientWidth','clientHeight']){
              const d=Object.getOwnPropertyDescriptor(HTMLElement.prototype,k) ||
                Object.getOwnPropertyDescriptor(Element.prototype,k);
              Object.defineProperty(HTMLElement.prototype,k,{configurable:true,get(){
                 if(window.sendingKey)layoutReads++;return d.get.call(this);
              }});
           }
           const saved=Element.prototype.getBoundingClientRect;
           Element.prototype.getBoundingClientRect=function(){if(window.sendingKey)layoutReads++;return saved.call(this)};
        }""")
        page.evaluate("""()=>{sendingKey=true;
           for(const key of ['ArrowDown','ArrowRight','ArrowRight','ArrowDown','ArrowRight','ArrowDown'])
              document.dispatchEvent(new KeyboardEvent('keydown',{key}));
           sendingKey=false;
        }""")
        self.assertEqual(page.evaluate('layoutReads'),0)
        self.assertEqual(page.locator('#wvMovieDetails').evaluate('r=>r.scrollTop'),0)
        self.assertIn('translate3d', page.locator('.wvmdTrack').evaluate('t=>t.style.transform'))
        self.assertEqual(page.locator('.wvmdFocused').count(),1)


    def test_back_and_scrolling_content_have_disjoint_viewports(self):
        for width,height,touch in [(1280,720,False),(1920,1080,False),(360,800,True),(390,844,True)]:
            with self.subTest(size=(width,height)):
                page=self.open(width,height,touch=touch)
                self.show(page,self.data(),{'canLater':True})
                port=page.locator('.wvmdPort')
                expect(port).to_be_visible()
                expected=port.evaluate("""el=>{
                  const back=document.querySelector('#detailClose').getBoundingClientRect();
                  const clip=el.getBoundingClientRect();
                  return clip.top>=back.bottom+4 && clip.bottom<=innerHeight;
                }""")
                self.assertTrue(expected)
                if touch:
                    port.evaluate("el=>{el.scrollTop=el.scrollHeight}")
                else:
                    for i in range(4):page.keyboard.press('ArrowDown')
                    expect(page.locator('.wvmdFocused')).to_have_attribute('id','wvMovieCategory')
                page.wait_for_function("""()=>{
                  const about=document.querySelector('.wvmdAbout').getBoundingClientRect();
                  const back=document.querySelector('#detailClose').getBoundingClientRect();
                  return about.top>back.bottom && about.bottom<=innerHeight;
                }""")
                page.locator('#detailClose').click()
                self.assertEqual(page.evaluate('actions[0][0]'),'back')

    def test_poster_prewarm_stays_near_the_active_viewport(self):
        for touch,size in ((False,(1280,720)),(True,(390,844))):
            with self.subTest(touch=touch):
                page=self.open(*size,touch=touch)
                page.route('https://images.example.net/**',lambda r:r.fulfill(content_type='image/svg+xml',
                    body='<svg xmlns="http://www.w3.org/2000/svg" width="154" height="231"><rect width="154" height="231" fill="#8263aa"/></svg>'))
                data=self.data()
                for index,row in enumerate(data['related_category']):
                    row['poster']=f'https://images.example.net/cover-{index}.jpg'
                data['related_category'][0]['name']='Lenda de Vitória 4K HDR [DUB]'
                self.show(page,data)
                row=page.locator('.wvmdMore .wvmdRailViewport')
                self.assertIn('LV',row.locator('.wvmdPoster').first.inner_text())
                first=row.locator('img').first
                distant=row.locator('img').nth(15)
                expect(first).to_have_class('wvmdLoaded')
                self.assertIsNone(distant.get_attribute('src'))
                if touch:
                    row.evaluate('el=>{el.scrollLeft=15*132}')
                else:
                    page.keyboard.press('ArrowDown')
                    page.keyboard.press('ArrowDown')
                    for _ in range(15):page.keyboard.press('ArrowRight')
                expect(distant).to_have_class('wvmdLoaded')
                self.assertGreater(distant.evaluate('img=>img.naturalWidth'),0)
