"""Exercise the rendered interaction iframe without injecting a TVX API."""
import os
import unittest
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

import server


PARENT = """<!doctype html><script>
window.actions = [];
window.addEventListener('message', function(event) {
  var message = event.data;
  if (message.type !== 'interactionPlugin' || message.sender !== 'plugin' ||
      message.target !== 'app') return;
  actions.push(message);
  if (message.action === 'interaction:init') {
    var init = {type:'interactionPlugin', sender:'app', target:'plugin', init:1,
                data:[{requestId:'rq1_123456', dataId:'launch', data:null}]};
    event.source.postMessage(init, event.origin);
    event.source.postMessage(init, event.origin);
  }
});
</script><iframe src="https://tv.whovision.online/msx/plugin.html"></iframe>"""


class InteractionBoot(unittest.TestCase):
    def test_fire_tv_start_without_external_script(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv('WV_CHROMIUM_PATH') or None)
            page = browser.new_page(user_agent='Mozilla/5.0 (Linux; Android 9; AFTSS; wv) Chrome/138.0')
            page.set_default_timeout(3500)
            errors, held, unexpected = [], [], []
            page.on('pageerror', lambda e: errors.append(str(e)))

            def serve(route):
                url = urlsplit(route.request.url)
                if url.path == '/':
                    return route.fulfill(content_type='text/html', body=PARENT)
                if url.path == '/msx/plugin.html':
                    return route.fulfill(content_type='text/html', body=server.ASSETS['plugin.html'])
                if url.path == '/api/device/register':
                    held.append(route)
                    return
                if url.path == '/api/device/status':
                    return route.fulfill(json=dict(status='pending', code='fixture',
                                                   revision='', mac='02:00:00:00:00:01'))
                if url.path == '/api/device/msx/native-handoff/consume':
                    return route.fulfill(json={'pending': False})
                if url.path == '/msx/cinema':
                    return route.fulfill(content_type='text/html', body=server.ASSETS['msx-cinema.html'])
                unexpected.append(url.path)
                route.abort()

            page.route('**/*', serve)
            with page.expect_request('**/api/device/register?*'):
                page.goto('https://msx.benzac.de/')
            # No response from the device server yet. MSX must already have content.
            page.wait_for_function("actions.some(m => m.action==='response:rq1_123456')")
            self.assertEqual(len(held), 1)
            held[0].fulfill(json={'token': 'fixture-secret'})
            page.wait_for_function("actions.some(m => m.action.startsWith('link:'))")
            actions = page.evaluate('actions')
            self.assertEqual(len(actions), 3)
            self.assertEqual(actions[1]['data']['items'][0]['title'], 'Abrir WhoVision')
            self.assertIn(server.MSX_CINEMA_ENTRY, actions[2]['action'])
            self.assertNotIn('fixture-secret', str(actions))
            # After init the host sends individual requests, not another array.
            page.evaluate("""document.querySelector('iframe').contentWindow.postMessage({
              type:'interactionPlugin', data:{requestId:'rq2',dataId:'home'}
            }, 'https://tv.whovision.online')""")
            page.wait_for_function("actions.some(m => m.action==='response:rq2')")
            self.assertEqual(unexpected, [])
            self.assertEqual(errors, [])
            browser.close()

    def test_no_interaction_handler_on_cinema_or_android(self):
        for key in ('msx-cinema.html', 'msx-tv.html'):
            self.assertNotIn('window.TVXInteractionPlugin={', server.ASSETS[key])
