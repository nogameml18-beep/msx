"""Browser integration of /tv native VOD routing; the TVX host is simulated."""
import io
import json
import re
import time
import unittest
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect

import test_android_cloud_ui as tls
import test_tv_bootstrap as bootstrap
import test_catalog_api as fixtures
import server


class MsxNativeVodUiTests(unittest.TestCase):
    setUp=bootstrap.TvBootstrapTests.setUp
    tearDown=bootstrap.TvBootstrapTests.tearDown
    https=tls.AndroidCloudUiTests.https

    def check_launch(self, preferred, separated=False, legacy=False, series=False, xtream=False):
        if xtream:
            server.CATALOG_V3.enqueue(self.code,'http://example.invalid/get.php?username=test&password=fake&type=m3u_plus')
            self.assertTrue(server.CATALOG_V3.process_one())
            self.assertTrue(server.CATALOG_V3.direct_source(self.code))
        if series:
            server.CATALOG_V3.store.import_stream(self.code,io.BytesIO(
                b'#EXTM3U\n#EXTINF:-1 group-title="Series",Example episode S01E01\n'
                b'https://example.invalid/series/2.mkv\n'))
        if legacy:
            self.device=fixtures.ApiTests.post(self,'/api/device/register',{})[1]
            self.code=self.device['code']
            fixtures.ApiTests.legacy_playlist(self,self.device)
            with server.connect() as db:
                db.execute('UPDATE devices SET expires=? WHERE code=?',(int(time.time())+30*86400,self.code))
        self.https()
        agent='Mozilla/5.0 (SMART-TV; Linux; Tizen 6.0) AppleWebKit/537.36 Chrome/87.0 Safari/537.36'
        context=self.browser.new_context(user_agent=agent,viewport={'width':1280,'height':720},ignore_https_errors=True)
        self.addCleanup(context.close)
        page=context.new_page()
        host=page
        page.set_default_timeout(8500)
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.add_init_script("""
        localStorage.setItem('wv_native_token',%s);
        localStorage.setItem(%s,JSON.stringify({selected:'other',profiles:[
          {id:'principal',name:'Principal',avatar:0},{id:'other',name:'Outro',avatar:1}]}));
        """%(json.dumps(self.device['token']),json.dumps('wv_profiles_v1:'+self.code)))
        url=self.origin+'/tv?from=msx'
        if separated:
            context.route('https://msx.benzac.de/js/tvx-plugin.min.js',lambda route:route.fulfill(
                content_type='application/javascript',body="""
                window.nativeActions=[];
                window.TVXPluginTools={onReady:function(f){f()}};
                window.TVXInteractionPlugin={setupHandler:function(h){window.hostHandler=h},init:function(){
                  hostHandler.ready();
                  hostHandler.handleRequest('launch',{},function(page){window.entryPage=page})
                },
                  executeAction:function(action,data){nativeActions.push({action:action,data:data})}};
                """))
            entry=page.request.get(self.origin+'/msx/start.json').json()['parameter']
            self.assertEqual(entry,'content:request:interaction:launch@'+self.origin+'/msx/plugin.html?v='+server.TV_BUILD)
            host.goto(entry.split('@')[1])
            host.wait_for_function("nativeActions.some(x=>x.action.indexOf('link:')===0)")
            url=host.evaluate("nativeActions.find(x=>x.action.indexOf('link:')===0).action.slice(5)")
        else:
            page.add_init_script("""
              window.nativeActions=[];
              window.TVXInteractionPlugin={isReady:function(){return true},
                executeAction:function(action,data){nativeActions.push({action:action,data:data})}};
              """)
        media=[];stops=[];authorizations=[]
        native=self.origin+'/api/device/tv-media/native/'+'A'*43+'/'+'f'*32+('.mkv' if preferred else '.mp4')
        web_ticket='B'*43
        web=self.origin+'/api/device/tv-media/'+web_ticket+'/fixture-web-stream.mp4'
        page.route(web,
            lambda route:(media.append(route.request.url),route.fulfill(status=200,content_type='video/mp4',body=b'broken media')))
        page.route('**/api/device/tv-media/stop',
            lambda route:(stops.append(route.request.post_data_json),route.fulfill(status=200,json={'ok':True})))
        def play(route):
            authorizations.append(route.request.post_data_json)
            route.fulfill(status=200,json=dict(url='' if preferred else web, prefer_native_player=preferred,
                native_video_url=native,container_extension='mkv' if preferred else 'mp4'))
        endpoint='xtream' if xtream else 'catalog'
        if separated:
            # Rebuild the interaction document after a real full-page navigation.
            server.CATALOG_V3.store.import_stream(self.code,io.BytesIO(
                b'#EXTM3U\n#EXTINF:-1 group-title="Filmes",Example film\nhttps://example.invalid/movie/1.mkv\n'))
            page.on('request',lambda req: authorizations.append(req.post_data_json) if '/catalog/play' in req.url else None)
        else:page.route(re.compile(r'/api/device/'+endpoint+r'/play(?:\?|$)'),play)
        outer=page
        if separated:
            self.assertFalse(host.evaluate("entryPage.restore"))
            self.assertEqual(parse_qs(urlsplit(url).query),{'from':['msx'],'mac':[self.device['mac']],'v':[server.TV_BUILD]})
            page.goto(url)
            self.assertTrue(page.evaluate('window===top && !window.TVXInteractionPlugin'))
        else:
            # Direct dispatch is only eligible in an embedded, ready window.
            outer.goto(self.origin+'/health')
            outer.set_content('<iframe width="1250" height="680" src="'+url+'"></iframe>')
            page=host=outer.frames[1]
        page.locator('#wvEntryProfiles').get_by_text('Outro',exact=True).click()
        expect(page.locator('#profileShortcut')).to_have_attribute('aria-label','Trocar perfil: Outro')
        category='series' if series else 'movie'
        title='Item 1' if xtream else 'Example episode S01E01' if series else 'Example film'
        page.locator(f'#topNav [data-nav={category}]').click()
        page.locator('#content .wvVodCard, #content .tile').get_by_text(title,exact=True).first.click()
        expect(page.locator('#detailTitle')).to_have_text(title)
        if preferred:page.locator('#detailPlay').click()
        else:
            with outer.expect_response('**/api/device/tv-media/stop'):
                page.locator('#detailPlay').click()
        if separated:
            page.wait_for_url(self.origin+'/msx/plugin.html?v='+server.TV_BUILD)
        host.wait_for_function("window.nativeActions.some(x=>x.action.indexOf('video:')===0)")
        actions=host.evaluate("nativeActions.filter(x=>x.action.indexOf('video:')===0)")
        self.assertEqual(len(actions),1)
        if separated:
            self.assertRegex(actions[0]['action'],r'^video:https://.*/api/device/tv-media/native/.+\.mkv$')
            back=actions[0]['data']['properties']['trigger:back']
            self.assertTrue(back.startswith('link:'))
            page.goto(back[5:])
        else:self.assertEqual(actions[0]['action'],'video:'+native)
        data=actions[0]['data']
        self.assertEqual(data['playerLabel'],title)
        self.assertEqual(set(data['properties']),{'resume:key','trigger:back','trigger:stop','trigger:end'} if separated else {'resume:key'})
        from urllib.parse import unquote
        key=data['properties']['resume:key']
        self.assertTrue(key.startswith('wvhtml-vod:'))
        scope=json.loads(unquote(key.split(':',1)[1]))
        self.assertEqual(scope[:2],[self.code,'other'])
        self.assertNotIn('A'*43,key)
        self.assertNotIn('https:',scope[2])
        self.assertTrue(authorizations[0]['msx_native'])
        if xtream:self.assertTrue(authorizations[0]['item_token'])
        if legacy:
            self.assertEqual(authorizations[0]['legacy_index'],0)
            self.assertNotIn('url',authorizations[0])
            self.assertNotIn('seq',authorizations[0])
        self.assertEqual(len(authorizations),1)
        if preferred:
            self.assertFalse(media)
            self.assertFalse(stops)
        else:
            self.assertTrue(media)
            self.assertEqual([row['ticket'] for row in stops],[web_ticket])
            self.assertNotIn('A'*43,json.dumps(stops))
        expect(page.locator('#detail')).to_be_visible()
        if series:
            expect(page.locator('#detailPlay')).to_be_focused()
        else:
            expect(page.locator('#wvMovieDetails')).to_be_focused()
            expect(page.locator('#wvMovieDetails')).to_have_attribute('aria-activedescendant','detailPlay')
        expect(page.locator('#play')).to_be_hidden()
        expected_query={'from':['msx']}
        if separated:expected_query['v']=[server.TV_BUILD]
        self.assertEqual(parse_qs(urlsplit(page.url).query),expected_query)
        self.assertFalse(errors)

    def test_preferred_mkv_uses_native_without_a_web_url_or_principal_profile(self):
        self.check_launch(True)

    def test_media_src_unsupported_switches_to_native_automatically_and_restores_details(self):
        self.check_launch(False)

    def test_same_tab_returns_to_rebuilt_plugin_and_dispatches_once(self):
        self.check_launch(True,separated=True)

    def test_legacy_inline_playlist_authorizes_canonical_ordinal_not_raw_url(self):
        self.check_launch(True,legacy=True)

    def test_flat_series_m3u_is_a_playable_episode_not_an_xtream_folder(self):
        self.check_launch(True,series=True)

    def test_xtream_movie_uses_existing_authorized_item_token_then_native(self):
        self.check_launch(True,xtream=True)
