const vm=require('node:vm'), fs=require('node:fs'), assert=require('node:assert/strict');
const source=fs.readFileSync('server.py','utf8');
let at=source.indexOf('function wvTargetsProtectedClient('), end=source.indexOf('function detachMedia(',at);
assert(at>=0&&end>at,'missing bounded live remux client');
const calls=[],stops=[];
const session='a'.repeat(32), attempt='b'.repeat(32);
const root='https://tv.example.invalid';
const relay=root+'/api/device/tv-media/'+'x'.repeat(43)+'/'+'2'.repeat(32)+'.ts';
const hls=root+'/api/device/vod/remux/'+session+'/index.m3u8';
const env=vm.createContext({URL,Date,Promise,setTimeout,clearTimeout,wvMsxHost:false,wvMsxHtmlOnly:false,
 navigator:{userAgent:'Android TV'},location:new URL(root),token:'selected-token',
 tvRelayTicket: input=>input===relay?'owned-ticket':null,
 wvWebVodAttempt:()=>attempt,wvWebVodManifest:url=>url===hls?url:'',
 wvWebVodStop:args=>{stops.push(args);return Promise.resolve(true)},
 wvWebVodRateInfo:()=>null,mediaLoadingState:()=>{},
 boundedCheck:(path,body)=>{calls.push([path,body]);return Promise.resolve(path.endsWith('/live')?
  {url:hls,session,transport:'mpegts'}:{state:'ready'})}});
vm.runInContext(source.slice(at,end),env);
(async()=>{
 assert.equal(env.wvTargetsProtectedClient(),true);
 env.navigator.userAgent='Roku';
 assert.equal(env.wvTargetsProtectedClient(),false);
 env.navigator.userAgent='Android TV';
 const v={canPlayType:()=> 'probably'};
 assert.equal(env.wvLiveRemuxDetach(v,relay),false);
 const result=await new Promise((ready,fail)=>assert.equal(env.wvTryLiveTsRemux(v,relay,()=>true,ready,fail),true));
 assert.equal(result,hls);
 assert.equal(calls[0][0],'vod/remux/live');
 assert.equal(calls[0][1].relay_url,relay);
 assert.equal(calls[0][1].attempt,attempt);
 assert.equal(calls[1][1].session,session);
 assert.equal(env.wvLiveRemuxDetach(v,hls),true,'manifest attach must retain original TS ticket');
 assert.equal(stops.length,0);
 assert.equal(env.wvLiveRemuxDetach(v),false);
 assert.equal(stops[0].session,session);
 assert.equal(env.wvTryLiveTsRemux(v,'https://other.invalid/stream.ts',()=>true,()=>{},()=>{}),false);
 let resolve;
 env.boundedCheck=()=>new Promise(done=>{resolve=done});
 const abandoned={canPlayType:()=> 'probably'};
 assert.equal(env.wvTryLiveTsRemux(abandoned,relay,()=>true,()=>assert.fail('closed player started'),()=>{}),true);
 env.wvLiveRemuxDetach(abandoned);
 assert.equal(stops[1].attempt,attempt);
 resolve({url:hls,session,transport:'mpegts'});
 await new Promise(done=>setImmediate(done));
 assert.equal(stops[2].session,session);
 console.log('Live TS remux is session-owned and cancels pending and active streams');
})().catch(e=>{console.error(e);process.exitCode=1});
