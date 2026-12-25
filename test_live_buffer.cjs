const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
for(const file of ['server.py','msx_classic.html']){
 const src=fs.readFileSync(file,'utf8'),a=src.indexOf('/* BEGIN LIVE BUFFER */'),b=src.indexOf('/* END LIVE BUFFER */');
 assert.ok(a>=0&&b>a,file);
 let store={},now=100000;
 const runtime={Date:{now:()=>now},navigator:{connection:{downlink:28,rtt:40}},
  localStorage:{getItem:k=>store[k]||null,setItem:(k,v)=>{store[k]=v}}};
 function start(){vm.runInNewContext(src.slice(a,b),runtime)}
 start();
 // Automático nunca persegue a borda: mesmo com conexão excelente começa
 // Equilibrado sem latency chasing e com reserva segura.
 let p=runtime.liveBufferProfile();
 assert.equal(p.id,'equilibrado');assert.equal(p.auto,true);
 assert.equal(runtime.liveBufferTsOptions(p).liveBufferLatencyChasing,false);
 assert.equal(runtime.liveBufferTsOptions(p).liveBufferLatencyMinRemain,4);assert.equal(p.reserve,3,'auto equilibrado reserva 3s');
 assert.equal(runtime.liveBufferHlsOptions(p).liveSyncDurationCount,4);
 runtime.navigator.connection={downlink:9,rtt:80};
 assert.equal(runtime.liveBufferProfile().id,'equilibrado');
 runtime.navigator.connection={downlink:4,rtt:240};
 assert.equal(runtime.liveBufferProfile().id,'estavel');
 // Histerese: conexão boa logo depois não derruba o perfil estável.
 now+=22000;runtime.navigator.connection={downlink:28,rtt:45};
 assert.equal(runtime.liveBufferProfile().id,'estavel');
 // Primeiro stall/falha já escala para Estável e aprende por 30 min.
 runtime.liveBufferFault();
 assert.equal(runtime.liveBufferProfile().id,'estavel');
 assert.equal(JSON.parse(store.whovision_buffer_auto_learn).profile,'estavel');
 now+=10*60000;start();
 assert.equal(runtime.liveBufferProfile().id,'estavel','aprendizado persiste entre aberturas');
 now+=21*60000;start();
 assert.equal(runtime.liveBufferProfile().id,'equilibrado','após expirar volta ao Equilibrado seguro');
 // Adaptação em reprodução sem recarregar: MPEG-TS desliga chasing e
 // amplia a reserva; HLS amplia alvo e limita variantes a 1080p.
 const metric={mode:'equilibrado'},video={playbackRate:1.08,_wvTsOptions:{liveBufferLatencyChasing:true,liveBufferLatencyMinRemain:2,liveBufferLatencyMaxLatency:7}};
 assert.equal(runtime.liveBufferAdapt(video,metric),true);
 assert.equal(video.playbackRate,1);
 assert.deepEqual([video._wvTsOptions.liveBufferLatencyChasing,video._wvTsOptions.liveBufferLatencyMinRemain,video._wvTsOptions.liveBufferLatencyMaxLatency],[false,6,18]);
 assert.deepEqual([metric.mode,metric.bufferAdapted,metric.bufferTarget],['estavel',true,35]);
 const hlsMetric={mode:'equilibrado'},hlsVideo={playbackRate:1.05,_wvMediaEngine:{config:{maxBufferLength:20},levels:[{height:720},{height:1080},{height:2160}],currentLevel:2}};
 assert.equal(runtime.liveBufferAdapt(hlsVideo,hlsMetric),true);
 assert.deepEqual([hlsVideo._wvMediaEngine.config.maxBufferLength,hlsVideo._wvMediaEngine.config.liveSyncDurationCount,
  hlsVideo._wvMediaEngine.autoLevelCapping,hlsVideo._wvMediaEngine.nextLevel,hlsMetric.bufferQualityCap],[35,6,1,1,1080]);
 // Manual preservado exatamente, inclusive Rápido com chasing.
 for(const [id,max,maxMax,back,timeout,bytes,stall,chase] of [
  ['rapido',10,20,8,6000,65536,2500,true],['equilibrado',20,35,12,8000,196608,2400,true],['estavel',35,60,15,12000,393216,3200,false]]){
   runtime.liveBufferSet('manual',id);
   start();const mp=runtime.liveBufferProfile(),hls=runtime.liveBufferHlsOptions(mp),ts=runtime.liveBufferTsOptions(mp);
   assert.equal(JSON.parse(store.whovision_buffer_config).mode,'manual');assert.equal(mp.id,id);
   assert.deepEqual([hls.maxBufferLength,hls.maxMaxBufferLength,hls.backBufferLength,hls.fragLoadPolicy.default.maxLoadTimeMs,
     ts.stashInitialSize,mp.stallMs,ts.liveBufferLatencyChasing],[max,maxMax,back,timeout,bytes,stall,chase]);
   assert.equal(hls.lowLatencyMode,false);assert.equal(hls.startFragPrefetch,true);assert.equal(ts.enableStashBuffer,true)
 }
 // Manual não é adaptado por stall.
 const manualMetric={mode:'rapido'},manualVideo={playbackRate:1.08};
 assert.equal(runtime.liveBufferAdapt(manualVideo,manualMetric),false);
 assert.equal(manualVideo.playbackRate,1.08);
 // Bootstrap balanced não substitui o automático; low/high explícitos valem
 // até o aparelho salvar a própria escolha.
 store={};runtime.navigator.connection={downlink:28,rtt:45};runtime.bootConfig={buffer_mode:'balanced'};
 start();assert.equal(runtime.liveBufferProfile().id,'equilibrado');
 runtime.bootConfig={buffer_mode:'high'};assert.equal(runtime.liveBufferProfile().id,'estavel');
 runtime.liveBufferSet('manual','equilibrado');
 runtime.bootConfig={buffer_mode:'low'};
 start();assert.equal(runtime.liveBufferProfile().id,'equilibrado');
 runtime.liveBufferSet('auto','equilibrado');
 start();assert.equal(runtime.liveBufferProfile().id,'equilibrado','escolha local automática vence o painel');
 delete runtime.bootConfig;
 start();assert.equal(runtime.liveBufferProfile().id,'equilibrado');
}
console.log('Buffer automático sem perseguição, stall escala em reprodução, histerese/aprendizado e manual preservado (web+MSX)');
