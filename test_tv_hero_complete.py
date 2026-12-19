"""Opening Hero prefers an actual landscape image and synopsis on cold and warm Home."""
import json
import time
import unittest

from playwright.sync_api import expect

import test_tv_home_profile_cache as home_fixture


class TvHeroCompletenessTests(unittest.TestCase):
    setUp = home_fixture.HomeTvProfileCacheTests.setUp
    open_page = home_fixture.HomeTvProfileCacheTests.open_page

    def test_prefers_complete_slide_to_art_only_and_previously_saved_incomplete_slide(self):
        for width, height, warm in ((960, 540, False), (1280, 720, True), (1920, 1080, True)):
            with self.subTest(width=width, warm=warm):
                page = self.open_page()
                page.set_viewport_size({'width': width, 'height': height})
                art = 'https://image.tmdb.org/t/p/w780/landscape.jpg'
                titles = [
                    dict(kind='movie', id='1', category='1', name='Sem sinopse',
                         logo='https://image.tmdb.org/t/p/w185/first.jpg', backdrop=art),
                    dict(kind='movie', id='2', category='1', name='Destaque completo',
                         logo='https://image.tmdb.org/t/p/w185/second.jpg', backdrop=art),
                ]
                storage = {'wv_native_token': self.device['token']}
                if warm:
                    storage[self.snapshot_key] = json.dumps(dict(
                        schema=1, at=int(time.time()*1000), movie=titles, series=[],
                        hero=dict(key=f'xtream|{self.revision}|movie|1|1', backdrop=art)))
                page.add_init_script(
                    f'Object.entries({json.dumps(storage)}).forEach(([k,v])=>localStorage.setItem(k,v));'
                )
                page.add_init_script("""window.renderedHeroes=[];
                new MutationObserver(()=>{const hero=document.querySelector('.homeHero h1');
                    if(hero)window.renderedHeroes.push(hero.textContent);
                }).observe(document,{subtree:true,childList:true,characterData:true})""")

                def catalog(route):
                    kind = route.request.post_data_json['kind']
                    route.fulfill(json={'version': self.revision, 'items': titles if kind == 'movie' else []})

                def details(route):
                    synopsis = ('Uma aventura com começo, meio e fim.' if
                                str(route.request.post_data_json['id']) == '2' else 'Sinopse não disponível')
                    route.fulfill(json={'backdrop': art, 'plot': synopsis})

                page.route('**/api/device/catalog/home', catalog)
                page.route('**/api/device/xtream/details', details)
                page.goto(self.origin+'/tv?from=msx')
                hero = page.locator('.homeHero')
                expect(hero.locator('h1')).to_have_text('Destaque completo')
                expect(hero.locator('.heroSynopsis')).to_have_text('Uma aventura com começo, meio e fim.')
                expect(hero.locator('.wvHeroBackdrop.wvHeroOn')).to_have_attribute('src', art)
                self.assertNotIn('Sem sinopse', page.evaluate('window.renderedHeroes'))
                hero.locator('.dots button').nth(1).click()
                expect(hero.locator('h1')).to_have_text('Sem sinopse')
                expect(hero.locator('.heroSynopsis')).to_be_hidden()
                expect(hero.locator('.heroSynopsis')).to_have_text('')
                page.close()
