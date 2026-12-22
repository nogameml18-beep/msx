const assert = require('node:assert/strict');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');
const html=execFileSync('python',['-c','import server;print(server.ASSETS["msx-tv.html"])'],{maxBuffer:16*1024*1024}).toString();
const source=/\/\* BEGIN MSX WEB VOD \*\/([\s\S]*?)\/\* END MSX WEB VOD \*\//.exec(html);
assert.ok(source,'the shipped MSX page must contain the in-page VOD path');
const origin='https://who.example', id='ABCD'.repeat(8), other='x'.repeat(30);
const native=origin+'/api/device/tv-media/native/'+'A'.repeat(43)+'/'+'b'.repeat(32)+'.mkv';
const base={video_codec:'hevc',video_codec_string:'hvc1.2.4.L153.B0',remux_video_codec_string:'hvc1.2.4.L153.B0',
 audio_codec:'eac3',needs_remux:true,duration:1500};
const item={kind:'movie',name:'Teste',resumeAt:130};
const delay=()=>new Promise(resolve=>setImmediate(resolve));
function runtime({bundle=source[1],meta=base,can=()=>'',mse=()=>false,pending=false,reply=null,ticket=native,status={state:'ready',package:'validated'},probeError=null,startError=null,providerError=null,ua='SMART-TV Tizen',timeoutNow=false,busyFirst=false}={}){
 const playMsg={textContent:''};
 const requests=[],messages=[],starts=[],stops=[],warm=[],v={currentTime:0,duration:50,canPlayType:can,
  seekable:{length:0},classList:{add(){}}};
 const grant={url:ticket};
 let release; const result={url:origin+'/api/device/vod/remux/'+id+'/index.m3u8',duration:meta.duration,offset:130,session:id};
 const ctx={window:{MediaSource:{isTypeSupported:mse}},navigator:{platform:'Linux',userAgent:ua},
  location:{protocol:'https:',host:'who.example'},wvMsxHost:true,token:'A'.repeat(43),playSerial:1,chosen:item,playing:false,
  resumeReady:false,retryPosition:0,show(){},wvNativeVodFor:()=>grant,wvNativeMediaUrl:(url)=>url.startsWith(origin)?url:'',
  legacyFireStick:ua=>/\bAFTM\b/i.test(ua),itemKey:i=>String(i.name),profileDevice:'tv',profileId:'default',rev:2,
  Date,setTimeout:(fn,ms)=>setTimeout(fn,timeoutNow&&[16000,11000,12000].includes(ms)?4:ms===350?2:ms===4200?4:ms),clearTimeout,
  $:x=>x==='video'?v:x==='playMsg'?playMsg:{classList:{contains:()=>false},focus(){},querySelector:()=>({})},details(){},
  detailPlaybackStatus:m=>messages.push(m),beginFullLoading(){},mediaLoadingState(){},clearPlaybackRetry(){},
  detachMedia:(video)=>ctx.wvWebVodDetach(video),saveResume(){},wakeCinema(){},play:(arg)=>starts.push(arg),
  startFullMedia:(...args)=>starts.push(args),
  fetch:(url,opts)=>{stops.push([url,JSON.parse(opts.body)]);return Promise.resolve({})},
  loadMediaLibrary:name=>{warm.push(name);return Promise.resolve()},
  boundedCheck:(url,data)=>{requests.push([url,data]);
   if(url.endsWith('probe')&&busyFirst){busyFirst=false;return Promise.reject({code:429,diagnostic:'busy'})}
   if(url.endsWith('probe'))return probeError?Promise.reject(probeError):Promise.resolve(meta);
   if(url.endsWith('provider-status'))return providerError?Promise.reject(providerError):Promise.resolve({state:'available'});
   if(url.endsWith('/status'))return Promise.resolve(typeof status==='function'?status():status);
   if(url.endsWith('/start')&&startError)return Promise.reject(startError);
   if(pending)return new Promise(resolve=>{release=resolve});
   return Promise.resolve(reply||result);
  }
 };
 vm.createContext(ctx);vm.runInContext(bundle,ctx);
 return {ctx,requests,starts,stops,messages,warm,v,result,release:x=>release(x)};
}
(async()=>{
 let r=runtime();
 assert.equal(r.ctx.wvWebVodLaunch(item,false),true);
 await delay();
 assert.equal(r.requests.length,1);
 assert.match(r.messages.at(-1),/HEVC.*H\.264\/SDR/);
 assert.equal(r.starts.length,0);

 r=runtime({can:type=>type.includes('mpegurl')||type.includes('hvc1.2.')?'probably':''});
 r.ctx.wvWebVodLaunch(item,false);
 await delay();
 assert.equal(r.requests[1][0],'vod/remux/start');
 assert.equal(r.requests[1][1].offset,130);
 assert.equal(r.requests[2][0],'vod/remux/status');
 assert.equal(r.starts[0]._wvWebVod.forceLibrary,false);
 assert.equal(r.starts[0]._wvWebVod.offset,130);

 r=runtime({mse:type=>type.includes('hvc1.2.')||type.includes('mp4a.40.2')});
 r.ctx.wvWebVodLaunch(item,false);
 await delay();
 assert.equal(r.starts[0]._wvWebVod.forceLibrary,true);
 assert.deepEqual(r.warm,['hls'],'warm only first selected compatible VOD');
 r.v._wvWebVod=r.starts[0]._wvWebVod;r.v.currentTime=18;
 assert.equal(r.ctx.wvWebVodPosition(r.v),148);
 assert.equal(r.ctx.wvWebVodDuration(r.v),1500);
 r.v.seekable={length:1,start:()=>10,end:()=>40};r.ctx.playing=true;
 assert.equal(r.ctx.wvWebVodSeek(r.v,151),true);
 assert.equal(r.v.currentTime,21);
 r.ctx.wvWebVodSeek(r.v,300);
 await delay();
 assert.equal(r.requests.filter(x=>x[0].endsWith('/start')).at(-1)[1].offset,300);
 assert.equal(r.requests.filter(x=>x[0].endsWith('/probe')).length,1,'recent same-item seek should avoid a redundant probe HTTP roundtrip');
 r.ctx.wvWebVodDetach(r.v);
 assert.equal(r.stops[0][1].session,id);

 r=runtime({mse:()=>true,reply:{url:origin+'/api/device/vod/remux/'+id+'/index.m3u8',session:id,offset:130,duration:1500,state:'ready',package:'validated'}});
 r.ctx.wvWebVodLaunch(item,false);await delay();
 assert.equal(r.starts.length,1);assert.ok(!r.requests.some(x=>x[0].endsWith('/status')),'validated ready response skips redundant status request');

 r=runtime({meta:{video_codec:'h264',video_codec_string:'avc1.640028',audio_codec:'aac',needs_remux:false},
  ticket:native.replace(/mkv$/,'mp4'),can:type=>type.includes('avc1')?'probably':''});
 r.ctx.wvWebVodLaunch(item,false);
 await delay();
 assert.equal(r.requests.length,1);
 assert.ok(r.starts[0].url.endsWith('.mp4'));
 assert.equal(r.starts[0].resumeAt,130);

 r=runtime({ticket:native.replace(/mkv$/,'m3u8')});
 r.ctx.wvWebVodLaunch(item,false);
 assert.equal(r.requests.length,0);
 assert.ok(r.starts[0].url.endsWith('.m3u8'));

 r=runtime({pending:true,mse:()=>true});
 r.ctx.wvWebVodLaunch(item,false);
 await delay();
 r.ctx.playSerial++;
 r.release(r.result);
 await delay();
 assert.equal(r.starts.length,0);
 assert.equal(r.stops[0][1].session,id);

 r=runtime({mse:()=>true,reply:{url:'https://evil.example/api/device/vod/remux/'+other+'/index.m3u8',session:other,offset:0,duration:60}});
 r.ctx.wvWebVodLaunch(item,false);
 await delay();
 assert.ok(r.starts.every(x=>x.url!==other));
 assert.equal(r.stops[0][1].session,other);

 r=runtime({ticket:native.replace(/mkv$/,'mp4'),
  can:type=>type.includes('mpegurl')||type.includes('hvc1.2.')?'probably':'',
  status:{state:'failed',diagnostic:'first_segment_empty'}});
 r.ctx.wvWebVodLaunch(item,false);
 await delay();
 assert.equal(r.stops[0][1].session,id);
 assert.equal(r.starts[0].url,native.replace(/mkv$/,'mp4'));
 assert.equal(r.starts[0]._wvWebVodRoute,'Original');
 assert.match(r.ctx.wvWebVodDiagnosticText(r.ctx.wvWebVodContext),/first_segment_empty/);
 assert.doesNotMatch(r.ctx.wvWebVodDiagnosticText(r.ctx.wvWebVodContext),/who\.example|A{43}/);

 r=runtime({ticket:native.replace(/mkv$/,'mp4'),pending:true,timeoutNow:true,
  can:type=>type.includes('mpegurl')||type.includes('hvc1.2.')?'probably':''});
 r.ctx.wvWebVodLaunch(item,false);
 await new Promise(resolve=>setTimeout(resolve,25));
 assert.equal(r.starts[0]._wvWebVodRoute,'Original');
 r.release(r.result); await delay();
 assert.equal(r.stops.at(-1)[1].session,id);
 assert.match(r.ctx.wvWebVodDiagnosticText(r.ctx.wvWebVodContext),/remux_startup_timeout/);
 assert.match(r.ctx.wvWebVodHlsError({details:'manifestLoadError',response:{code:502,url:'https://do-not-copy.invalid'}}),/^manifestLoadError.*HTTP 502/);
 assert.equal(r.ctx.wvWebVodHlsError({details:'https://provider.invalid/secret'}),'Erro fatal do motor HLS');
 assert.equal(r.ctx.wvWebVodNativeMessage({code:4,message:'https://provider.invalid/secret'}),'MEDIA_ERR_SRC_NOT_SUPPORTED');


 r=runtime({pending:true,mse:()=>true});
 r.ctx.wvWebVodLaunch(item,false);
 assert.equal(r.ctx.wvWebVodHasOpening(Object.assign({},item)),true);
 assert.equal(r.ctx.wvWebVodHasOpening({kind:'movie',name:'Outra obra'}),false);
 r.ctx.wvWebVodLaunch(Object.assign({},item),false);
 await delay();
 assert.equal(r.requests.filter(x=>x[0].endsWith('/probe')).length,1);
 assert.equal(r.requests.filter(x=>x[0].endsWith('/start')).length,1);
 r.release(r.result);await delay();
 assert.equal(r.starts.length,1);

 const m={mediaErrorCode:3,mediaErrorMessage:'PIPELINE_ERROR_DECODE',width:3824,height:1584,bufferAhead:0};
 assert.match(r.ctx.wvWebVodUhdDecode(m),/4K.*descodificador.*1080p/i);
 assert.equal(r.ctx.wvWebVodUhdDecode({...m,width:1920,height:1080}),'');
 assert.match(r.ctx.wvWebVodUhdDecode({...m,bufferAhead:1.3}),/4K.*descodificador/);
 assert.equal(r.ctx.wvWebVodUhdDecode({...m,firstFrameMs:10}),'');
 assert.equal(r.ctx.wvWebVodUhdDecode({...m,mediaErrorCode:2}),'');
 r=runtime({busyFirst:true,meta:{...base,audio_codec:'aac',needs_remux:false},ticket:native.replace(/mkv$/,'mp4'),
  can:type=>type.includes('hvc1.2.')?'probably':''});
 r.ctx.wvWebVodLaunch(item,false);
 await new Promise(resolve=>setTimeout(resolve,25));
 assert.equal(r.requests.filter(x=>x[0].endsWith('/probe')).length,2);
 assert.equal(r.requests.filter(x=>x[0].endsWith('/start')).length,0);
 assert.equal(r.starts[0]._wvWebVodRoute,'Direto');

 r=runtime({meta:{...base,width:3824,height:1584},reply:{alternative_url:native.replace(/mkv$/,'mp4'),quality:'Full HD'}});
 r.ctx.wvWebVodLaunch(item,false);
 await delay();
 assert.ok(r.requests.some(([url,data])=>url.endsWith('/compat')&&data.preflight===true));
 assert.equal(r.starts[0]._wvWebVodRoute,'Versão do catálogo');
 assert.doesNotMatch(r.ctx.$('playMsg').textContent,/Reproduzindo versão/,'catalog notice cannot precede a decoded frame');
 r.v._wvMetric={wvVod:'2_catalog_fhd_fallback'};
 r.ctx.wvWebVodCatalogFrame(r.v,r.v._wvMetric,r.starts[0]);
 assert.match(r.ctx.$('playMsg').textContent,/Reproduzindo versão Full HD/);
 r.ctx.$('playMsg').textContent='Aviso mais recente';
 await new Promise(resolve=>setTimeout(resolve,20));
 assert.equal(r.ctx.$('playMsg').textContent,'Aviso mais recente','stale notice cannot clear newer status');

 r=runtime({reply:{alternative_url:native},meta:{...base,width:3824,height:1584}});
 r.ctx.wvWebVodLaunch(item,false);await delay();
 assert.ok(!r.starts.some(x=>x._wvWebVodRoute==='Versão do catálogo'),'the exact original source cannot be reported as a distinct equivalent');
 assert.match(r.ctx.wvWebVodDiagnosticText(r.ctx.wvWebVodContext),/invalid_response/);

 r=runtime({meta:{...base,width:3824,height:1584},can:()=> 'probably'});
 r.ctx.wvWebVodLaunch(item,false);await delay();
 r.ctx.chosen=r.starts[0];r.ctx.playing=true;r.v._wvWebVod=r.starts[0]._wvWebVod;
 r.v._wvMetric={wvVodSegment:true};
 const requestsBefore=r.requests.length;
 assert.equal(r.ctx.wvWebVodLaunch(r.ctx.chosen,true),true);
 await delay();assert.equal(r.requests.length,requestsBefore);
 assert.equal(r.stops.length,0,'duplicate/late startup cannot tear down a delivering HLS session');


 const alternate=native.replace(/mkv$/,'mp4');
 r=runtime({reply:{alternative_url:alternate,quality:'Full HD'},meta:{...base,width:3824,height:1584},
  can:type=>type.includes('mpegurl')||type.includes('hvc1.2.')?'probably':''});
 r.ctx.wvWebVodLaunch(item,false);await delay();
 r.ctx.chosen={...item,_wvWebVodRoute:'Original'};r.ctx.playing=true;
 r.v._wvMetric={...m,bufferAhead:1.3,failure:'DECODE'};
 assert.equal(r.ctx.wvWebVodOnFault(r.v,r.ctx.chosen),true);
 await delay();
 assert.equal(r.requests.filter(x=>x[0].endsWith('/compat')).length,1);
 assert.equal(r.ctx.chosen._wvWebVodRoute,'Versão do catálogo');
 assert.match(r.ctx.wvWebVodDiagnosticText(r.ctx.wvWebVodContext),/2_catalog_fhd_fallback[\s\S]*WV-4K-DECODER/);
 r=runtime();
 assert.equal(r.ctx.wvWebVodEligible(),true);
 r.ctx.window.WhoVisionNative={playVideo(){}};
 assert.equal(r.ctx.wvWebVodEligible(),false,'APK keeps its native bridge');
 delete r.ctx.window.WhoVisionNative;r.ctx.navigator.userAgent='MSX Windows NT';
 assert.equal(r.ctx.wvWebVodEligible(),false);
 r.ctx.navigator.userAgent='Roku';
 assert.equal(r.ctx.wvWebVodEligible(),false);
 console.log('MSX web VOD: codec paths, offset/restart, cleanup and device scope');
})().catch(e=>{console.error(e);process.exitCode=1});

// Progress clocks reject repeats (retries of one fragment cannot extend the wait).
const progressRuntime=runtime();
const clock={started:0,last:0,bytes:0,segments:0,limit:45,idle:12};
assert.equal(progressRuntime.ctx.wvWebVodWait(clock,10),2);
progressRuntime.ctx.wvWebVodProgress(clock,100,1,10);
assert.equal(progressRuntime.ctx.wvWebVodWait(clock,11),11);
progressRuntime.ctx.wvWebVodProgress(clock,100,1,17);
assert.equal(clock.last,10);
assert.equal(progressRuntime.ctx.wvWebVodWait(clock,22),0);
progressRuntime.ctx.wvWebVodProgress(clock,200,2,44);
assert.equal(progressRuntime.ctx.wvWebVodWait(clock,44),1);


(async()=>{
 const cinema=execFileSync('python',['-c','import server;print(server.ASSETS["msx-cinema.html"])'],{maxBuffer:16*1024*1024}).toString();
 const section=/\/\* BEGIN MSX WEB VOD \*\/([\s\S]*?)\/\* END MSX WEB VOD \*\//.exec(cinema)[1];
 let confirmed=false,checks=0;
 const r=runtime({bundle:section,meta:{...base,width:3824,height:1584},mse:()=>true,
  status:()=>{checks++;return confirmed?{state:'ready',package:'validated'}:{state:'ready'}}});
 r.ctx.wvWebVodLaunch(item,false,130,'compat');
 await delay();
 assert.equal(checks,1);
 assert.equal(r.starts.length,0,'an unvalidated response must not open HLS.js');
 confirmed=true;
 await new Promise(resolve=>setTimeout(resolve,480));
 assert.equal(r.starts.length,1);
 assert.equal(r.starts[0]._wvWebVodRoute,'Compatível / H.264');
 r.ctx.chosen=r.starts[0];r.ctx.playing=true;
 r.v._wvWebVod=r.ctx.chosen._wvWebVod;
 r.v._wvMetric={format:'HLS.js',failure:'DECODE',mediaErrorCode:3,mediaErrorMessage:'PIPELINE_ERROR_DECODE'};
 assert.equal(r.ctx.wvWebVodOnFault(r.v,r.ctx.chosen),true);
 assert.equal(r.ctx.wvWebVodOnFault(r.v,r.ctx.chosen),true);
 await delay();
 assert.equal(r.starts.length,1,'a fatal HLS.js decode must not reopen the same manifest');
 assert.equal(r.stops.length,1,'the terminal error stops the compatibility job once');
 assert.equal(r.requests.filter(x=>x[0].endsWith('/compat')).length,1);
 assert.match(r.v._wvMetric.wvVod,/PIPELINE_ERROR_DECODE/);
 const trace=/function wvMsxTrace\(event,status\)\{[\s\S]*?\n\}(?=\nif\(wvMsxHost)/.exec(cinema)[0];
 let called=0, reports=[];
 r.ctx.window.top=r.ctx.window;r.ctx.document={referrer:''};
 r.ctx.wvMsxBridge=()=>{called++;throw Error('No parent window access')};
 r.ctx.post=(_,d)=>{reports.push(d);return Promise.resolve()};
 vm.runInContext(trace+"\nwvMsxTrace('watch');",r.ctx);
 assert.equal(called,0);
 assert.equal(reports[0].handoff_mode,'web_remux');
 assert.equal(reports[0].msx_bridge_status,'not_required');
 assert.equal(reports[0].window_is_top,true);
 r.ctx.wvMsxHost=false;
 r.ctx.wvWebVodEligible=()=>false;
 r.ctx.window.WhoVisionNative={playVideo(){}};
 r.ctx.wvMsxTrace('open');
 assert.equal(called,0,'Android must not probe the MSX parent');
 assert.equal(reports[1].handoff_mode,'android_native_bridge');
 assert.equal(reports[1].msx_bridge_status,'not_required');
 assert.equal(reports[1].window_is_top,true);
 r.ctx.wvMsxHost=true;
 delete r.ctx.window.WhoVisionNative;
 r.ctx.wvMsxBridge=()=>({status:'missing_parent'});
 r.ctx.wvMsxTrace('dispatch');
 assert.equal(reports[2].handoff_mode,'backend_msx_return');
 assert.equal(reports[2].msx_bridge_status,'missing_parent','real TVX absence keeps the backend return');
 console.log('MSX Cinema: validated package, one terminal HLS fault and parent-free telemetry');
})().catch(e=>{console.error(e);process.exitCode=1});


(async()=>{
 const rated={code:429,diagnostic:'upstream_rate_limited',upstream_status:429,retry_after_ms:100};
 const can=type=>type.includes('mpegurl')||type.includes('hvc1.2.')?'probably':'';
 const hevc={...base,width:3824,height:1584};
 let r=runtime({meta:hevc,probeError:rated,can});
 r.ctx.wvWebVodLaunch(item,false);
 await delay();
 assert.equal(r.requests.length,1);
 assert.match(r.messages.at(-1),/provedor limitou.*429/i);
 assert.equal(r.ctx.wvWebVodRetryLocked(item),true);
 await new Promise(resolve=>setTimeout(resolve,520));
 assert.equal(r.requests.filter(([url])=>url.endsWith('/probe')).length,2,'only one automatic retry');
 assert.equal(r.requests.filter(([url])=>url.endsWith('/compat')||url.endsWith('/start')).length,0);
 assert.match(r.ctx.lastMedia.wvVod,/HTTP 429/);
 assert.doesNotMatch(r.ctx.lastMedia.wvVod,/WV-4K-DECODER|who\.example/);

 r=runtime({meta:hevc,can,startError:rated});
 r.ctx.wvWebVodLaunch(item,false);
 await new Promise(resolve=>setTimeout(resolve,550));
 assert.equal(r.requests.filter(([url])=>url.endsWith('/start')).length,2);
 assert.equal(r.starts.length,1);
 assert.ok(r.starts[0]._wvWebVodIssue.includes('HTTP 429'));

 r=runtime({meta:hevc,can,startError:{...rated,retry_after_ms:12000}});
 r.ctx.wvWebVodLaunch(item,false);await delay();
 assert.equal(r.ctx.wvWebVodRetryLocked(item),true);
 assert.equal(r.starts.length,1,'shows diagnostic without opening the original route');
 assert.ok(r.starts[0]._wvWebVodIssue.includes('HTTP 429'));
 assert.equal(r.requests.filter(([url])=>url.endsWith('/compat')).length,0);
 assert.equal(r.ctx.wvWebVodOriginal(item,false,r.ctx.wvWebVodContext,0,true),false);

 r=runtime({meta:hevc,can,providerError:{...rated,retry_after_ms:12000}});
 r.ctx.wvWebVodLaunch(item,false);await delay();
 r.ctx.chosen={...item,_wvWebVodRoute:'Original'};r.ctx.playing=true;
 r.v._wvMetric={failure:'FORMAT',mediaErrorCode:4,mediaErrorMessage:'MEDIA_ERR_SRC_NOT_SUPPORTED'};
 assert.equal(r.ctx.wvWebVodOnFault(r.v,r.ctx.chosen),true);
 await delay();
 assert.match(r.v._wvMetric.wvVod,/HTTP 429/);
 assert.doesNotMatch(r.v._wvMetric.wvVod,/WV-4K-DECODER/);
 assert.equal(r.requests.filter(([url])=>url.endsWith('/compat')).length,0);

 const alternative={alternative_url:native.replace(/mkv$/,'mp4'),quality:'Full HD'};
 r=runtime({meta:hevc,can,reply:alternative,ua:'Linux AFTM',startError:{diagnostic:'ffmpeg_failed'}});
 r.ctx.wvWebVodLaunch(item,false);await delay();
 assert.ok(r.requests.some(([url,data])=>url.endsWith('/compat')&&data.preflight));
 assert.equal(r.starts[0]._wvWebVodRoute,'Versão do catálogo');
 r=runtime({meta:hevc,can,reply:alternative,ua:'SMART-TV Tizen',startError:{diagnostic:'ffmpeg_failed'}});
 r.ctx.wvWebVodLaunch(item,false);await delay();
 assert.equal(r.requests.filter(([url])=>url.endsWith('/compat')).length,0,'FFmpeg failure alone is not a hardware test on a 4K TV');

 r=runtime({meta:hevc,can,reply:alternative});
 r.ctx.wvWebVodLaunch(item,false);await delay();
 r.ctx.chosen={...item,_wvWebVodRoute:'Original'};r.ctx.playing=true;
 r.v._wvMetric={failure:'FORMAT',mediaErrorCode:4,mediaErrorMessage:'MEDIA_ERR_SRC_NOT_SUPPORTED',bufferAhead:1.3};
 assert.equal(r.ctx.wvWebVodOnFault(r.v,r.ctx.chosen),true);
 await delay();
 assert.match(r.v._wvMetric.wvVod,/WV-4K-DECODER/);
 assert.equal(r.ctx.chosen._wvWebVodRoute,'Versão do catálogo');
 assert.equal(r.ctx.wvWebVodUhdDecode({...r.v._wvMetric,firstFrameMs:0},hevc,item),'');
 console.log('MSX upstream cooldown: bounded retry, code 4 and preserved 4K on capable TVs');
})().catch(e=>{console.error(e);process.exitCode=1});
