import re
import unittest

from unittest.mock import patch
from playwright.sync_api import expect

import server
import test_tv_home_profile_cache as fixture
import tv_parity_home


class TvParityHomeTests(unittest.TestCase):
    setUp = fixture.HomeTvProfileCacheTests.setUp
    open_page = fixture.HomeTvProfileCacheTests.open_page
    home = fixture.HomeTvProfileCacheTests.home

    def test_profile_management_and_viewport_matrix(self):
        source=server.ASSETS['msx-tv.html']
        applied=source if "function wvParityProfileActions" in source else tv_parity_home.with_tv_parity_home(source)
        with patch.dict(server.ASSETS, {'msx-tv.html':applied}):
            for w,h in ((360,800),(390,844),(1280,720),(1920,1080)):
                ua='Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/138.0 Mobile' if w<500 else 'Mozilla/5.0 Tizen MSX'
                context=self.browser.new_context(viewport={'width':w,'height':h},user_agent=ua,has_touch=w<500,is_mobile=w<500)
                page=context.new_page()
                try:
                    from tv_browser_test_setup import select_startup_profile
                    select_startup_profile(page)
                    page.add_init_script("localStorage.setItem('wv_device_token','"+self.device['token']+"');localStorage.setItem('wv_native_token','"+self.device['token']+"')")
                    page.goto(self.origin+'/tv'+('?from=msx' if w>=500 else ''))
                    expect(page.locator('.homeHero')).to_be_visible()
                    page.locator('#profileShortcut').click()
                    profiles=page.locator('.wvParityProfiles')
                    expect(profiles.get_by_role('heading',name='Quem vai assistir?')).to_be_visible()
                    expect(profiles.locator('.wvProfileTelemetry')).to_have_text(re.compile(r'perfil'))
                    edit=profiles.get_by_role('button',name='Editar',exact=True)
                    expect(edit).to_have_count(0)
                    manage=profiles.get_by_role('button',name='Gerenciar perfis',exact=True)
                    manage.click()
                    expect(manage).to_have_count(0)
                    expect(edit.first).to_be_visible()
                    edit.first.click()
                    expect(page.locator('.profileForm')).to_be_visible()
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                finally:
                    context.close()


    def test_first_tv_profile_choice_can_open_management_by_remote(self):
        self.auto_profile=False
        page=self.open_page(user_agent='SMART-TV Tizen MSX')
        page.add_init_script("localStorage.setItem('wv_native_token','"+self.device['token']+"')")
        page.goto(self.origin+'/tv?from=msx')
        picker=page.locator('#wvEntryProfiles')
        expect(picker).to_be_visible()
        expect(picker.get_by_role('button',name='Adicionar',exact=True)).to_be_visible()
        page.keyboard.press('ArrowDown')
        page.keyboard.press('ArrowRight')
        expect(picker.get_by_role('button',name='Gerenciar perfis',exact=True)).to_be_focused()
        page.keyboard.press('Enter')
        expect(picker).not_to_be_visible()
        expect(page.locator('.wvParityProfiles.wvProfilesEditing')).to_be_visible()
        expect(page.get_by_role('button',name='Editar',exact=True).first).to_be_visible()
        page.close()


class WeeklyFilmRankingTests(unittest.TestCase):
    def test_real_view_dates_select_seven_calendar_days(self):
        import sqlite3
        from types import SimpleNamespace
        from catalog_jobs import CatalogJobs

        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.row_factory=sqlite3.Row
        db.execute('CREATE TABLE direct_views(owner, revision, kind, category, item, day, views)')
        db.executemany('INSERT INTO direct_views VALUES (?,?,?,?,?,?,?)', [
            ('owner','revision','movie','cat','recent',19994,4),
            ('owner','revision','movie','cat','old',19993,99),
            ('other','revision','movie','cat','leak',19995,999),
        ])
        jobs=SimpleNamespace(store=SimpleNamespace(connect=lambda: db),
                             direct=SimpleNamespace(resolve_item=lambda *args: {'id':args[-1]}))
        with patch('catalog_jobs.time.time',return_value=20000*86400):
            result=CatalogJobs.top_views(jobs,'owner','revision',{},'movie',days=7)
            self.assertEqual(result,[{'id':'recent','views':4}])
            self.assertEqual([r['id'] for r in CatalogJobs.top_views(jobs,'owner','revision',{},'movie')],['old','recent'])
            with self.assertRaises(ValueError):
                CatalogJobs.top_views(jobs,'owner','revision',{},'movie',days=True)
