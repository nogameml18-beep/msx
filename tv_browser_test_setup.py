"""Enter the focused profile in browser suites that exercise later screens.

The dedicated entry/preload suites keep this opt-in disabled and drive OK,
focus, artwork failure, and the reveal themselves.
"""



BROWSER_ART_ORIGIN = 'https://art.example.org/fixtures/'


def browser_artwork_namespace():
    """Explicit synthetic CDN namespace; Playwright supplies every image."""
    import os
    from unittest.mock import patch
    return patch.dict(os.environ, {'WV_DIRECT_ARTWORK_ORIGINS': BROWSER_ART_ORIGIN})


def select_startup_profile(page):
    page.add_init_script("""
    sessionStorage.setItem('wv_opening_animation_20261224','1');
    (() => {
      document.addEventListener('DOMContentLoaded', () => {
        const choose = () => {
          const profiles = document.getElementById('wvEntryProfiles');
          const button = document.activeElement;
          if (profiles && profiles.contains(button)
              && button.classList.contains('wvEntryProfileChoice')) button.click();
        };
        new MutationObserver(choose).observe(document.body, {childList:true});
        choose();
      }, {once:true});
    })()
    """)


def expect_catalog_focus(locator):
    """The remote anchor may own focus; its painted descendant remains the target."""
    from playwright.sync_api import expect

    expect(locator).to_have_attribute('data-tv-focus', 'true')
    assert locator.evaluate("""node=>{
      const owner=document.activeElement;
      return owner===node || (owner===node.closest('.wvVodCatalog') &&
        node.id && owner.getAttribute('aria-activedescendant')===node.id);
    }""")


def expect_home_focus(locator):
    """Require the painted Home target and its native or virtual owner."""
    from playwright.sync_api import expect

    expect(locator).to_have_attribute('data-tv-focus', 'true')
    assert locator.evaluate("""node=>{
      const owner=document.activeElement;
      return owner===node || (owner===node.closest('.stage') &&
        node.id && owner.getAttribute('aria-activedescendant')===node.id);
    }""")
