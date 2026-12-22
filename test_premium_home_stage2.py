"""Premium Home consumes real ordered server shelves without giant utilities."""
import unittest
from playwright.sync_api import expect
import test_tv_home_controls as fixtures


class PremiumHomeStage2Tests(unittest.TestCase):
    setUp=fixtures.HomeTvControlsTests.setUp

    def test_real_home_shelves_and_compact_saved_list(self):
        page=self.page
        ranked=page.locator('.homeRankings .rankRail')
        expect(ranked).to_have_count(2)
        expect(ranked.first.locator('.tile')).to_have_count(10)
        expect(ranked.last.locator('.tile')).to_have_count(10)
        expect(page.locator('.homeHero .wvHeroBackdrop')).to_be_visible(timeout=15000)
        expect(page.locator('.homeCategories .homeSection').first).to_be_attached()
        expect(page.locator('.homeRankings')).to_contain_text('Lançamentos')
        expect(page.locator('.homeUtilities')).to_have_count(0)
        expect(page.locator('#wvSurpriseShortcut')).to_have_count(0)
        expect(page.locator('[data-personal=later]')).to_contain_text('Minha Lista')
        expect(page.locator('#content')).not_to_contain_text('COMBATE')
        page.locator('#wvLaterShortcut').focus()
        page.keyboard.press('Enter')
        expect(page.get_by_role('heading',name='Assistir mais tarde',exact=True)).to_be_visible()
        self.assertEqual(self.errors,[])

if __name__=='__main__':
    unittest.main()
