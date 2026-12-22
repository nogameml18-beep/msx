const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('server.py','utf8');
const start=source.indexOf(' function recover(raw,gen,reason,rateDelay){'),end=source.indexOf(' function restore(){',start);
assert(start>=0&&end>start);
const raw={id:'A',direct:false},other={id:'B',direct:false};
let nextTimer=1,timers=new Map(),attempts=[],messages=[],failures=[],now=100000;
const v={_wvMetric:{format:'HLS.js'}};
const ctx=vm.createContext({
 valid:()=>true,managed:true,playbackGeneration:1,playing:false,selected:{variants:[raw,other]},
 recentHealthy:0,failureCount:0,faultStreak:{},forceAttempt:{},formatOverride:null,
 externalPending:false,reconnectTimer:null,healthTimer:null,healthText:'',
 Date:{now:()=>now},itemKey:i=>i.id,$:()=>v,livePlayerFormat:()=>'auto',
 resetAttempt:()=>{ctx.playbackGeneration++;timers.clear();return Promise.resolve()},
 setTimeout:(fn,delay)=>{const id=nextTimer++;timers.set(id,{fn,delay});return id},
 clearTimeout:id=>timers.delete(id),attempt:i=>attempts.push(i.id),
 renderHealth:()=>messages.push(ctx.healthText),wvRelayRateMessage:n=>'rate '+n,liveRecoveryWaitMessage:(_r,n)=>'wait '+n,
 showLiveUnavailable:(reason,delay)=>failures.push([reason,delay]),
 clearLiveReconnect:()=>{},liveBufferFault:()=>{},beginFullLoading:()=>{},mediaLoadingState:()=>{},
});
vm.runInContext(source.slice(start,end),ctx);
async function runRetry(expectedDelay){
 const timer=timers.get(ctx.reconnectTimer);
 assert(timer,'retry scheduled');
 assert.equal(timer.delay,expectedDelay);
 timer.fn();
 await new Promise(r=>setImmediate(r));
}
(async()=>{
 for(let i=0;i<3;i++){ctx.recover(raw,ctx.playbackGeneration,'START');await runRetry([150,600,1000][i]);}
 assert.equal(attempts.length,3,'first opening failure allows exactly three reconnections');
 ctx.recover(raw,ctx.playbackGeneration,'START');
 assert.equal(failures.length,1,'fourth failure enters terminal unavailable state');
 assert(!timers.has(ctx.reconnectTimer),'must not retry forever');
 ctx.failureCount=0;ctx.faultStreak={};ctx.managed=true;
 ctx.recover(raw,ctx.playbackGeneration,'RATE_LIMITED',17000);
 await runRetry(17000);
 assert.equal(attempts.at(-1),'A','rate limit must not rotate sibling or violate cooldown');
 const old=ctx.playbackGeneration;ctx.playbackGeneration++;
 ctx.recover(raw,old,'START');
 assert.equal(ctx.failureCount,1,'stale callback cannot alter a newer selection');
 ctx.recentHealthy=now-16000;ctx.recover(raw,ctx.playbackGeneration,'STALL');
 assert.equal(ctx.failureCount,1,'sustained playback renews the retry budget');
 console.log('Live recovery budget, stable-play reset, generation fencing and Retry-After passed');
})().catch(e=>{console.error(e);process.exitCode=1});

// Warm one appropriate decoder early, but never load a redundant JS engine
// on legacy hardware with a working native transport.
const warmStart=source.indexOf('function warmLiveMediaEngine('),warmEnd=source.indexOf('function liveUnifiedAuthorize(',warmStart);
const warmed=[],native=new Set();
const warmEnv=vm.createContext({$:()=>({canPlayType:format=>native.has(format)?'probably':''}),
 loadMediaLibrary:name=>{warmed.push(name);return Promise.resolve()}});
vm.runInContext(source.slice(warmStart,warmEnd),warmEnv);
warmEnv.warmLiveMediaEngine({kind:'live',direct:true,media_format:'ts'},'auto',false);
warmEnv.warmLiveMediaEngine({kind:'live',direct:true,media_format:'ts'},'m3u8',false);
native.add('video/mp2t');
warmEnv.warmLiveMediaEngine({kind:'live',direct:true,media_format:'ts'},'auto',false);
warmEnv.warmLiveMediaEngine({kind:'live',direct:true,media_format:'ts'},'auto',true);
warmEnv.warmLiveMediaEngine({kind:'movie',media_format:'ts'},'auto',false);
assert.deepEqual(warmed,['mpegts','hls','mpegts']);
