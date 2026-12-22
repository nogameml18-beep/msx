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
        # Home só Top 10: sem Lançamentos/categorias/Minha Lista.
        expect(page.locator('.homeCategories')).to_have_count(0)
        expect(page.locator('.homeRankings')).not_to_contain_text('Lançamentos')
        expect(page.locator('.homeUtilities')).to_have_count(0)
        expect(page.locator('#wvSurpriseShortcut')).to_have_count(0)
        expect(page.locator('[data-personal=later]')).to_have_count(0)
        expect(page.locator('#content')).not_to_contain_text('COMBATE')
        self.assertEqual(self.errors,[])

if __name__=='__main__':
    unittest.main()
