"""Cross-surface regression: M3U >40 categories, actual navigation and details.
All records, imagery and HTTP requests are synthetic; no real provider use.
"""
import io, json, os, re, time, unittest
import server
from playwright.sync_api import expect, sync_playwright
import test_catalog_api as fixture_api
from test_tv_home import fixture_artwork
from unittest.mock import patch

def run():
 fixture=fixture_api.ApiTests();fixture.setUp()
 try:
  _, device, _=fixture.post('/api/device/register',{})
  with server.connect() as db:db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+30*86400,device['code']))
  raw=['#EXTM3U']
  for kind,label in [('movie','Filmes'),('series','Séries')]:
   for n in range(1,56):
    title=f'Obra {label} {n:02d}'
    poster=f'https://image.tmdb.org/t/p/w500/{kind}-{n}.jpg'
    if kind=='series':
     for ep in range(1,5):
      raw.extend([f'#EXTINF:-1 group-title="{label} | Coleção {n:02d}" series-poster="{poster}",{title} S01E{ep:02d}',f'https://example.invalid/series/{n}/{ep}.mp4'])
    else:raw.extend([f'#EXTINF:-1 group-title="{label} | Coleção {n:02d}" tvg-logo="{poster}",{title}',f'https://example.invalid/movie/{n}.mp4'])
  rev=server.CATALOG_V3.store.import_stream(device['code'],io.BytesIO(('\n'.join(raw)+'\n').encode()))['version']
  with patch.object(server,'ARTWORK_THUMBS',fixture_artwork()),sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None,args=['--no-proxy-server'])
   origin=f'http://127.0.0.1:{fixture.http.server_port}'
   cases=[('/tv',320,568,True),('/tv',390,844,True),('/tv',844,390,True),('/tv',768,1024,True),('/tv',1024,768,True),('/tv',1280,720,False),('/msx/cinema',960,540,False),('/msx/cinema',1920,1080,False)]
   for route,w,h,touch in cases:
    with browser.new_context(viewport={'width':w,'height':h},has_touch=touch,is_mobile=touch,device_scale_factor=1,
       user_agent=('Mozilla/5.0 (Linux; Android 14; Pixel) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36' if touch else 'SMART-TV Tizen MSX')) as ctx:
     page=ctx.new_page();page.set_default_timeout(9000)
     tok=json.dumps(device['token'])
     page.add_init_script(f"localStorage.setItem('wv_device_token',{tok});localStorage.setItem('wv_native_token',{tok});")
     if touch: page.add_init_script("window.WhoVisionNative={getPlatform:function(){return 'android_mobile'}}")
     def artwork(r):
      r.fulfill(content_type='image/svg+xml',body='<svg xmlns="http://www.w3.org/2000/svg" width="340" height="510"><rect width="340" height="510" fill="#56388d"/><circle cx="170" cy="255" r="80" fill="#b58beb"/></svg>')
     page.route('https://image.tmdb.org/**',artwork)
     page.route('**/api/device/movie/details',lambda r:r.fulfill(json={'title':'Obra Filmes 55','overview':'Sinopse de teste. Conteúdo fictício para verificar o layout.','year':'2026','genres':['Drama'],'runtime_minutes':97,'related_category':[],'related_year':[]}))
     page.goto(origin+route)
     # Avoid profile selection, if shown by a given entry.
     try:
      dlg=page.get_by_role('dialog',name='Quem está assistindo?')
      if dlg.is_visible():dlg.get_by_role('button',name='Principal',exact=True).click()
     except Exception:pass
     for kind,label in [('movie','Filmes'),('series','Séries')]:
      nav=page.locator('#mobileNav [data-nav='+kind+']:visible,#topNav [data-nav='+kind+']:visible')
      if not nav.count():
       menu=page.get_by_role('button',name=re.compile('VOLTAR menu|Voltar ao menu',re.I)).first
       if menu.count() and menu.is_visible():menu.click()
       else:page.keyboard.press('Escape')
      expect(nav.first).to_be_visible();nav.first.click()
      if touch:
       trigger=page.locator('.wvCompactCategoryTrigger');expect(trigger).to_have_attribute('aria-expanded','false');trigger.click()
      cat=page.get_by_role('button',name=re.compile(r'Coleção 55(?:\D|$)',re.I)).first
      # A category panel may scroll automatically; click returns to the selected content.
      expect(cat).to_be_attached()
      cat.scroll_into_view_if_needed();cat.click()
      if touch:expect(trigger).to_have_attribute('aria-expanded','false')
      chosen=page.get_by_role('button',name=f'Obra {label} 55',exact=True).first
      expect(chosen).to_be_visible()
      assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(route,w,h,kind,'overflow catalog')
      assert page.locator('select[aria-label="Categoria"]:visible').count()==0
      assert page.get_by_text('Mais categorias →',exact=True).count()==0
      if os.getenv('WV_PREMIUM_SCREENSHOTS') and w==390 and kind=='movie':page.screenshot(path='/tmp/wv-premium-categories-proof.png')
      chosen.click()
      detail=page.locator('#detail');expect(detail).to_be_visible();expect(detail.locator('#detailTitle')).to_contain_text(f'Obra {label} 55')
      expect(detail.locator('#detailPlay')).to_be_visible()
      assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),(route,w,h,kind,'overflow detail')
      if os.getenv('WV_PREMIUM_SCREENSHOTS') and w==390:page.screenshot(path=f'/tmp/wv-premium-{kind}-proof.png')
      if kind=='series':
       # A click on the main action must reveal actual episodes, not a blank panel.
       seasons=detail.get_by_role('button',name=re.compile('Ver temporadas|Temporadas e episódios|Temporadas',re.I)).first
       if seasons.count() and seasons.is_visible():seasons.click()
       else:
        expect(detail.locator('#detailPlay')).to_contain_text(re.compile('temporada',re.I));detail.locator('#detailPlay').click()
       ep=page.get_by_text(re.compile(r'E04|Episódio 4|S01E04')).last
       expect(ep).to_be_attached();ep.scroll_into_view_if_needed()
       if os.getenv('WV_PREMIUM_SCREENSHOTS') and w==390:page.screenshot(path='/tmp/wv-premium-episodes-proof.png')
       back=page.get_by_role('button',name=re.compile('Voltar à ficha|Voltar ao catálogo|Voltar')).last
       if back.count() and back.is_visible():back.click()
      if detail.is_visible():detail.locator('#detailClose').first.click();expect(detail).to_be_hidden()
     print(f'PASS {route} {w}x{h}',flush=True)
   browser.close()
 finally:fixture.tearDown()

class PremiumResponsiveM3uTests(unittest.TestCase):
 def test_all_categories_and_details_across_touch_and_tv(self):
  run()

if __name__=='__main__':unittest.main()
