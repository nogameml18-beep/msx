/* Same-origin native bridge authorization and single-consumption checks. */
const {execFileSync}=require('node:child_process');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const html=JSON.parse(execFileSync(process.env.PYTHON||'python',['-c',
 'import json,server;print(json.dumps([server.ASSETS["msx-tv.html"],server.ASSETS["plugin.html"]]))'],
 {encoding:'utf8',maxBuffer:6*1024*1024}));
function block(asset,start,end) {
 const a=asset.indexOf(start),b=asset.indexOf(end,a);
 assert.ok(a>=0&&b>a);return asset.slice(a,b);
}
const validate=block(html[0],'function wvNativeMediaUrl','/* BEGIN MSX NATIVE VOD */');
const plugin=block(html[1],'/* BEGIN MSX NATIVE VOD RECEIVER */','/* END MSX NATIVE VOD RECEIVER */');
const origin='https://fixture.invalid';
const location={protocol:'https:',host:'fixture.invalid'};
const path='/api/device/tv-media/native/'+'a'.repeat(43)+'/'+'1'.repeat(32)+'.mkv';
const launch='current-launch', intent='wv_msx_vod_intent_v1', ack='wv_msx_vod_receipt_v1';
const stash=new Map([['wv_native_token','auth-token'],['launch-key',launch]]);
const localStorage={getItem:k=>stash.get(k)??null,setItem:(k,v)=>stash.set(k,v),removeItem:k=>stash.delete(k)};
const events={};
const calls=[],actionData=[];
const context=vm.createContext({location,localStorage,token:'auth-token',tvLaunchId:launch,tvExitIssued:false,
 nativeLaunchKey:'launch-key',nativeWindows:()=>false,setTimeout:()=>0,
 window:{addEventListener:(type,fn)=>{events[type]=fn}},
 TVXInteractionPlugin:{executeAction:(action,data)=>{calls.push([action,data.playerLabel]);actionData.push(data)}}});
vm.runInContext(validate+block(html[1],'function nativeStoredToken()','function storeNativeToken(')+plugin,context);
for(const url of ['/api/device/tv-media/native/', 'http://fixture.invalid'+path,
 origin+'.other.invalid'+path, 'https://fixture.invalid@other.invalid'+path, origin+path+'?x=y',
 origin+path+'#t=1', origin+path.replace('.mkv','.html'), origin+path.replace('/native/','/')]){
 assert.equal(context.wvNativeMediaUrl(url,location),'');
}
assert.equal(context.wvNativeMediaUrl(origin+path,location),origin+path);
function signal(fields={},eventFields={}){
 const value=JSON.stringify({launch,id:'play-id-123',title:'Um filme\n4K',at:Date.now(),url:origin+path,...fields});
 stash.set(intent,value);
 const event={key:intent,newValue:value,storageArea:localStorage,url:origin+'/tv?from=msx#wv-msx-launch='+launch,...eventFields};
 events.storage(event);return event;
}
signal({launch:'some-other-launch'});
signal({at:Date.now()-5000});
signal({url:'https://untrusted.invalid'+path});
signal({}, {url:'https://untrusted.invalid/tv?from=msx'});
signal({}, {storageArea:{}});
signal({}, {url:origin+'/tv?from=msx&mac=invalid#wv-msx-launch='+launch});
assert.equal(calls.length,0);
const accepted=signal({}, {url:origin+'/tv?from=msx&mac=02%3A00%3A00%3A00%3A00%3A01#wv-msx-launch='+launch});
assert.deepEqual(calls,[['video:'+origin+path,'Um filme 4K']]);
assert.equal(stash.has(intent),false);
assert.equal(stash.get(ack),'current-launch:play-id-123');
events.storage(accepted);assert.equal(calls.length,1,'replayed event after consumption');
stash.set('wv_native_token','rotated');signal();
assert.equal(calls.length,1,'token changed');
// Browser opt-in is restricted to MSX and never routes LIVE or Windows.
const switches=vm.createContext({wvMsxHost:true,navigator:{platform:'Linux',userAgent:'Tizen TV'}});
vm.runInContext(block(html[0],'function wvNativeVodSupported','function wvNativeVodRemember'),switches);
assert.equal(switches.wvNativeVodSupported({kind:'movie'}),true);
assert.equal(switches.wvNativeVodSupported({kind:'episode'}),true);
assert.equal(switches.wvNativeVodSupported({kind:'series',seq:1,version:'m3u-revision'}),true);
assert.equal(switches.wvNativeVodSupported({kind:'series',direct:true,seq:1,version:'xtream'}),false);
assert.equal(switches.wvNativeVodSupported({kind:'live'}),false);
switches.navigator.platform='Win32';
assert.equal(switches.wvNativeVodSupported({kind:'movie'}),false);
switches.navigator.platform='Linux';switches.wvMsxHost=false;
assert.equal(switches.wvNativeVodSupported({kind:'movie'}),false);
const bookmarks=vm.createContext({
 profileDevice:'ABCDEF0123',profileId:'principal',rev:'r1',v3:{version:'r1'},
 resumeKey:i=>i.version===undefined?'':'m|'+i.version+'|'+i.seq,
});
vm.runInContext(block(html[0],'function wvNativeVodResume','function wvNativeVodCapture'),bookmarks);
const movie={kind:'movie',version:'r1',seq:10,position:42.8};
const main=bookmarks.wvNativeVodResume(movie,null);
assert.ok(main.key.startsWith('wvhtml-vod:'));
assert.equal(main.seconds,42);
assert.equal(bookmarks.wvNativeVodResume({...movie,url:origin+path+'different-ticket'},null).key,main.key);
bookmarks.profileId='outro';
assert.notEqual(bookmarks.wvNativeVodResume(movie,null).key,main.key);
assert.equal(bookmarks.wvNativeVodResume(movie,{currentTime:65.9,duration:100}).seconds,65);
assert.equal(bookmarks.wvNativeVodResume(movie,{currentTime:98,duration:100}).seconds,0);
const safe=context.wvNativePlayerData('Filme',main.key,42);
assert.equal(safe.properties['resume:key'],main.key);
assert.equal(safe.properties['resume:position'],'42');
assert.equal(context.wvNativePlayerData('Filme','https://untrusted.invalid',500).properties,undefined);
assert.equal(context.wvNativePlayerData('Filme',main.key,'10:bad').properties['resume:position'],undefined);
stash.set('wv_native_token','auth-token');
signal({id:'resume-id-123',resumeKey:main.key,resumePosition:72,properties:{'trigger:start':'exit'}});
assert.equal(actionData[1].properties['resume:key'],main.key);
assert.equal(actionData[1].properties['resume:position'],'72');
assert.equal(actionData[1].properties['trigger:start'],undefined);
signal({id:'invalid-key-123',resumeKey:'https://untrusted.invalid',resumePosition:80});
assert.equal(actionData[2].properties,undefined);
console.log('MSX native VOD: capability scope, one-shot relay, replay and platform checks passed.');
