'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {runInNewContext}=require('node:vm');
const root='android/app/src/main/java/online/whovision/tv/';
const read=n=>readFileSync(root+n+'.java','utf8');

test('live immersive contract sends only boolean commands by origin-bound message',()=>{
 const plugin=read('PlaybackPlugin');
 const script=plugin.match(/static final String LIVE_WINDOW_SCRIPT = """([\s\S]*?)""";/)?.[1];
 assert.ok(script,'expected document-start bridge');
 const messages=[],api={},window={wvLiveWindow:{postMessage:x=>messages.push(x)}};
 runInNewContext(script,{api,window});
 assert.equal(api.setLiveFullscreen(true),true);
 assert.equal(api.setLiveFullscreen(false),true);
 assert.equal(api.setLiveFullscreen('anything'),false);
 assert.deepEqual(messages,['exit','enter','exit']);
 assert.match(plugin,/addWebMessageListener\(web, "wvLiveWindow", origins/);
 assert.match(plugin,/!mainFrame[\s\S]*?MainActivity.allowedTvPage\(view.getUrl\(\)\)/);
 assert.match(plugin,/MainActivity.isTelevision\(getContext\(\)\)/);
});

test('mobile Activity owns real Android bars and restores portrait',()=>{
 const src=read('MainActivity');
 assert.match(src,/setLiveFullscreen\(boolean enabled\)/);
 assert.match(src,/SCREEN_ORIENTATION_SENSOR_LANDSCAPE/);
 assert.match(src,/SCREEN_ORIENTATION_PORTRAIT/);
 assert.match(src,/\.hide\(WindowInsetsCompat.Type.systemBars\(\)\)/);
 assert.match(src,/\.show\(WindowInsetsCompat.Type.systemBars\(\)\)/);
 assert.match(src,/onWindowFocusChanged/);
 assert.match(src,/BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE/);
 assert.match(src,/isTelevision\(this\)/);
});
