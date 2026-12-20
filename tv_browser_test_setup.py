"""Enter the focused profile in browser suites that exercise later screens.

The dedicated entry/preload suites keep this opt-in disabled and drive OK,
focus, artwork failure, and the reveal themselves.
"""


def select_startup_profile(page):
    page.add_init_script("""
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
