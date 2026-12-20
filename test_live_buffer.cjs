const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const src=fs.readFileSync('server.py','utf8'),a=src.indexOf('/* BEGIN LIVE BUFFER */'),b=src.indexOf('/* END LIVE BUFFER */');
assert.ok(a>=0&&b>a);
let stored=null,now=100000;
const runtime={Date:{now:()=>now},navigator:{connection:{downlink:28,rtt:40}},localStorage:{getItem:()=>stored,setItem:(_k,v)=>{stored=v}}};
function start(){vm.runInNewContext(src.slice(a,b),runtime)}
start();
assert.equal(runtime.liveBufferProfile().id,'rapido');
runtime.navigator.connection={downlink:9,rtt:80};
assert.equal(runtime.liveBufferProfile().id,'equilibrado');
runtime.navigator.connection={downlink:4,rtt:240};
assert.equal(runtime.liveBufferProfile().id,'estavel');
now+=22000;runtime.navigator.connection={downlink:28,rtt:45};
assert.equal(runtime.liveBufferProfile().id,'rapido');
runtime.liveBufferFault();runtime.liveBufferFault();
assert.equal(runtime.liveBufferProfile().id,'estavel');
for(const [id,max,maxMax,back,timeout,bytes,stall,chase] of [
 ['rapido',10,20,8,6000,65536,2500,true],['equilibrado',20,35,12,8000,196608,3200,true],['estavel',35,60,15,12000,393216,4500,false]]){
  runtime.liveBufferSet('manual',id);
  start();const p=runtime.liveBufferProfile(),hls=runtime.liveBufferHlsOptions(p),ts=runtime.liveBufferTsOptions(p);
  assert.equal(JSON.parse(stored).mode,'manual');assert.equal(p.id,id);
  assert.deepEqual([hls.maxBufferLength,hls.maxMaxBufferLength,hls.backBufferLength,hls.fragLoadPolicy.default.maxLoadTimeMs,
    ts.stashInitialSize,p.stallMs,ts.liveBufferLatencyChasing],[max,maxMax,back,timeout,bytes,stall,chase]);
  assert.equal(hls.lowLatencyMode,false);assert.equal(hls.startFragPrefetch,true);assert.equal(ts.enableStashBuffer,true)
}
// Bootstrap's default balanced must not replace the adaptive Live logic.
// An explicit low/high default is honored until the TV saves its own choice.
stored=null;runtime.navigator.connection={downlink:28,rtt:45};runtime.bootConfig={buffer_mode:'balanced'};
start();assert.equal(runtime.liveBufferProfile().id,'rapido');
runtime.bootConfig={buffer_mode:'high'};assert.equal(runtime.liveBufferProfile().id,'estavel');
runtime.liveBufferSet('manual','equilibrado');
runtime.bootConfig={buffer_mode:'low'};
start();assert.equal(runtime.liveBufferProfile().id,'equilibrado');
runtime.liveBufferSet('auto','equilibrado');
start();assert.equal(runtime.liveBufferProfile().id,'rapido');
console.log('Automatic inference, recent faults, manual persistence and exact player options passed');
