const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const source=fs.readFileSync('server.py','utf8');
const part=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
const storage={},calls=[];
let focused=0;
const ctx=vm.createContext({
 window:{},URL,location:{href:'https://tv.whovision.online/tv'},wvMsxHost:false,
 document:{activeElement:{isConnected:true,focus(){focused++}}},
 profileDevice:'device',profileId:'user',token:'session',rev:1,v3:{version:1},active:true,
 lastResumeWrite:0,profileKey:k=>k,wvWebVodEligible:()=>false,homeApplySavedArt(){},
 localStorage:{getItem:k=>storage[k],setItem:(k,v)=>storage[k]=v},liveUnifiedRelease(){}
});
vm.runInContext(part('function resumeKey(i){if(wvWebVodEligible','function captureVodCheckpointScope')+
 part('var androidPlayback=null','function play(i,openStarted)'),ctx);
const movie={version:1,kind:'movie',seq:7,resumeAt:35.25,headers:{Referer:'https://example.org/',Cookie:'private'}};
const open=(item=movie)=>ctx.nativeTvPlayback('/stream','Título',item);
assert.equal(open(),false);
const bridge=ctx.window.WhoVisionNative={hasNativePlayer:()=>false,playVideo(){throw Error('legacy')},
 openNativePlayer(json){calls.push(JSON.parse(json));return true}};
assert.equal(open(),false);
bridge.hasNativePlayer=()=>true;
ctx.wvMsxHost=true;
assert.equal(open(),false);
ctx.wvMsxHost=false;
assert.equal(open({kind:'live',resumeAt:10}),true);
assert.equal(calls[0].type,'live');
assert.equal(calls[0].startPositionMs,0);
const result={positionMs:79300,durationMs:100000,ended:false};
ctx.window.__wvOnNativePlayerClosed(result);
assert.deepEqual(storage,{});
assert.equal(open(),true);
assert.deepEqual(calls[1],{title:'Título',subtitle:'',url:'https://tv.whovision.online/stream',
 type:'vod',startPositionMs:35250,headers:{Referer:'https://example.org/'}});
ctx.window.__wvOnNativePlayerClosed(JSON.stringify(result));
assert.equal(JSON.parse(storage.wv_resume_v1)['m|1|7'].position,79.3);
assert.equal(focused,2);
open();
ctx.profileId='other';
ctx.window.__wvOnNativePlayerClosed({...result,ended:true});
assert.equal(JSON.parse(storage.wv_resume_v1)['m|1|7'].duration,100);
ctx.profileId='user';
open();
ctx.window.__wvOnNativePlayerClosed({...result,ended:true});
assert.deepEqual(JSON.parse(storage.wv_resume_v1),{});
assert.equal(JSON.parse(storage.wv_recent_v1)['m|1|7'].completed,true);
bridge.openNativePlayer=()=>false;
assert.equal(open(),false);
bridge.openNativePlayer=()=>{throw Error('unavailable')};
assert.equal(open(),false);
// Optional checkpoint bridge: a previous player's event, foreign ID or
// changed profile may never report progress to this playback scope.
ctx.wvWebVodAttempt=()=> 'a'.repeat(32);
bridge.openNativePlayer=json=>{calls.push(JSON.parse(json));return true};
assert.equal(open(),true);
assert.equal(calls.at(-1).checkpointSession,'a'.repeat(32));
const report=ctx.window.__wvOnNativePlayerCheckpoint;
assert.equal(typeof report,'function');
report({sessionId:'b'.repeat(32),positionMs:50000,durationMs:100000,ended:false});
assert.deepEqual(JSON.parse(storage.wv_resume_v1),{});
report({sessionId:'a'.repeat(32),positionMs:50000,durationMs:100000,ended:false});
assert.equal(JSON.parse(storage.wv_resume_v1)['m|1|7'].position,50);
ctx.profileId='other';
report({sessionId:'a'.repeat(32),positionMs:68000,durationMs:100000,ended:false});
assert.equal(JSON.parse(storage.wv_resume_v1)['m|1|7'].position,50);
ctx.profileId='user';ctx.window.__wvOnNativePlayerClosed(result);
assert.equal(ctx.window.__wvOnNativePlayerCheckpoint,null);
report({sessionId:'a'.repeat(32),positionMs:92000,durationMs:100000,ended:false});
assert.equal(JSON.parse(storage.wv_resume_v1)['m|1|7'].position,79.3);
// Older sessions cannot publish their checkpoint into a re-linked account.
ctx.wvProfileCloudEpoch=2;
assert.equal(open(),true);
ctx.wvProfileCloudEpoch=3;
ctx.window.__wvOnNativePlayerCheckpoint({sessionId:'a'.repeat(32),positionMs:21000,durationMs:100000,ended:false});
ctx.window.__wvOnNativePlayerClosed({positionMs:21000,durationMs:100000,ended:false});
assert.equal(JSON.parse(storage.wv_resume_v1)['m|1|7'].position,79.3);
