"""Real /tv + MSX Home must retain the displayed item until its new art decodes."""
import io
import unittest
from playwright.sync_api import expect
from PIL import Image
import test_tv_home_profile_cache as fixture


class HeroArtworkTransitionBrowserTests(unittest.TestCase):
    setUp=fixture.HomeTvProfileCacheTests.setUp
    open_page=fixture.HomeTvProfileCacheTests.open_page
    seed=fixture.HomeTvProfileCacheTests.seed
    checkpoint=fixture.HomeTvProfileCacheTests.checkpoint
    home=fixture.HomeTvProfileCacheTests.home

    def test_manual_hero_selection_waits_for_real_decoded_art(self):
        self.seed()
        picture=io.BytesIO()
        Image.new('RGB',(1280,720),'#78346d').save(picture,'JPEG')
        for path,width,height,ua in [
                ('/tv?from=msx',1280,720,'Mozilla/5.0 (Linux; Android 5.1.1; AFTM) Chrome/53.0 MSX'),
                ('/tv',390,844,'Mozilla/5.0 (Linux; Android 13) Chrome/120.0 Mobile Safari/537.36')]:
            with self.subTest(path=path):
                page=self.page if path.endswith('msx') else self.open_page(user_agent=ua,has_touch=True)
                page.set_viewport_size({'width':width,'height':height})
                if page is not self.page:
                    page.add_init_script('localStorage.setItem("wv_device_token",'+repr(self.device['token'])+');')
                page.goto(self.origin+path)
                hero=page.locator('.homeHero')
                expect(hero.locator('h1')).to_be_visible(timeout=10000)
                page.wait_for_function("""() => {
                   const h=document.querySelector('.homeHero');
                   return h&&h._wvHeroImage&&h._wvHeroImage.naturalWidth>0&&h._wvSlides.length>1
                }""",timeout=10000)
                old=hero.evaluate("h=>({title:h.querySelector('h1').textContent,key:h._wvShown,src:h._wvHeroImage.getAttribute('src')})")
                held=[]
                page.route('https://image.tmdb.org/**/wv-held-art.jpg',lambda route:held.append(route))
                new=hero.evaluate("""h=>{
                   const index=h._wvSlides.findIndex(row=>row!==h._wvHeroItem&&row.name!==h._wvHeroItem.name);
                   if(index<0)throw new Error('No second authorized catalogue title');
                   const row=h._wvSlides[index];
                   row.backdrop_url='https://image.tmdb.org/t/p/w780/wv-held-art.jpg';
                   h.querySelector('.dots').children[index].click();
                   return row.name;
                }""")
                # The second item's network response is held. The old picture,
                # title, selected identity and action must still match.
                for _ in range(30):
                    if held:break
                    page.wait_for_timeout(30)
                self.assertTrue(held)
                self.assertEqual(hero.evaluate("h=>({title:h.querySelector('h1').textContent,key:h._wvShown,src:h._wvHeroImage.getAttribute('src')})"),old)
                held[0].fulfill(content_type='image/jpeg',body=picture.getvalue())
                page.wait_for_function("""() => {
                   const h=document.querySelector('.homeHero');
                   return h&&h._wvHeroImage&&h._wvHeroImage.naturalWidth===1280&&
                      h._wvHeroImage.getAttribute('src').includes('wv-held-art.jpg')
                }""",timeout=5000)
                self.assertEqual(hero.evaluate('h=>h._wvHeroItem.name'),new)
                self.assertNotEqual(hero.locator('h1').text_content(),old['title'])
                if width>1000:
                    portrait=io.BytesIO()
                    Image.new('RGB',(340,500),'#28596e').save(portrait,'JPEG')
                    page.route('https://image.tmdb.org/**/wv-portrait-art.jpg',
                               lambda route:route.fulfill(content_type='image/jpeg',body=portrait.getvalue()))
                    hero.evaluate('''h=>{
                      const index=h._wvSlides.findIndex(row=>row!==h._wvHeroItem&&String(row.id)!=='1');
                      const row=h._wvSlides[index];
                      row.backdrop_url=row.backdrop_thumb=row.backdrop='';
                      row.poster_url=row.logo='https://image.tmdb.org/t/p/w185/wv-portrait-art.jpg';
                      row.thumb='';row.poster_source='playlist';
                      h.querySelector('.dots').children[index].click();
                    }''')
                    page.wait_for_function('''()=>{
                      const h=document.querySelector('.homeHero'),i=h._wvHeroImage;
                      return i&&i._wvHeroPoster&&i.naturalWidth>0
                    }''',timeout=8000)
                    self.assertEqual(hero.evaluate("h=>getComputedStyle(h._wvHeroImage).objectFit"),'contain')
                    self.assertLess(hero.evaluate("h=>h._wvHeroImage.getBoundingClientRect().width"),width*0.6)
                if page is not self.page:page.close()
