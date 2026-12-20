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
function runtime({meta=base,can=()=>'',mse=()=>false,pending=false,reply=null,ticket=native}={}){
 const requests=[],messages=[],starts=[],stops=[],v={currentTime:0,duration:50,canPlayType:can,
  seekable:{length:0},classList:{add(){}}};
 const grant={url:ticket};
 let release; const result={url:origin+'/api/device/vod/remux/'+id+'/index.m3u8',duration:meta.duration,offset:130,session:id};
 const ctx={window:{MediaSource:{isTypeSupported:mse}},navigator:{platform:'Linux',userAgent:'SMART-TV Tizen'},
  location:{protocol:'https:',host:'who.example'},wvMsxHost:true,token:'A'.repeat(43),playSerial:1,chosen:item,playing:false,
  resumeReady:false,retryPosition:0,show(){},wvNativeVodFor:()=>grant,
  $:x=>x==='video'?v:{classList:{contains:()=>false},focus(){},querySelector:()=>({})},details(){},
  detailPlaybackStatus:m=>messages.push(m),beginFullLoading(){},mediaLoadingState(){},clearPlaybackRetry(){},
  detachMedia:(video)=>ctx.wvWebVodDetach(video),saveResume(){},wakeCinema(){},play:(arg)=>starts.push(arg),
  startFullMedia:(...args)=>starts.push(args),
  fetch:(url,opts)=>{stops.push([url,JSON.parse(opts.body)]);return Promise.resolve({})},
  boundedCheck:(url,data)=>{requests.push([url,data]);
   if(url.endsWith('probe'))return Promise.resolve(meta);
   if(pending)return new Promise(resolve=>{release=resolve});
   return Promise.resolve(reply||result);
  }
 };
 vm.createContext(ctx);vm.runInContext(source[1],ctx);
 return {ctx,requests,starts,stops,messages,v,result,release:x=>release(x)};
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
 assert.equal(r.starts[0]._wvWebVod.forceLibrary,false);
 assert.equal(r.starts[0]._wvWebVod.offset,130);

 r=runtime({mse:type=>type.includes('hvc1.2.')||type.includes('mp4a.40.2')});
 r.ctx.wvWebVodLaunch(item,false);
 await delay();
 assert.equal(r.starts[0]._wvWebVod.forceLibrary,true);
 r.v._wvWebVod=r.starts[0]._wvWebVod;r.v.currentTime=18;
 assert.equal(r.ctx.wvWebVodPosition(r.v),148);
 assert.equal(r.ctx.wvWebVodDuration(r.v),1500);
 r.v.seekable={length:1,start:()=>10,end:()=>40};r.ctx.playing=true;
 assert.equal(r.ctx.wvWebVodSeek(r.v,151),true);
 assert.equal(r.v.currentTime,21);
 r.ctx.wvWebVodSeek(r.v,300);
 await delay();
 assert.equal(r.requests.at(-1)[1].offset,300);
 r.ctx.wvWebVodDetach(r.v);
 assert.equal(r.stops[0][1].session,id);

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
 assert.equal(r.starts.length,0);
 assert.equal(r.stops[0][1].session,other);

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
