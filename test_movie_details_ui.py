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
          for(const name of ['play','favorite','related','actor','category','back'])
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

    def test_sparse_html_safe_touch_and_performance_mode(self):
        page=self.open(390,844,touch=True)
        self.show(page,{'title':'<img onerror=throw 1>','backdrop':'javascript:throw 1'})
        expect(page.get_by_role('heading',name='<img onerror=throw 1>')).to_be_visible()
        expect(page.get_by_text('Sem sinopse para este título.', exact=True)).to_be_visible()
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
