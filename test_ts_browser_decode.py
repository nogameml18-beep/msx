"""Experimental browser TS random-access capability test.

Only generated media, loopback HTTP, a pinned test-only library, and Chromium.
The original TS is read and decoded directly. This does not implement continuous
playback, A/V sync, the Cinema overlay, or a release approval.
"""
import json
import os
import re
import socket
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright


SCRIPT = """
async (config) => {
    const {bounded,blockSize=131072,prefetch='fileSystem',innerCache=1048576}=config;
    const {Input, MPEG_TS, BlobSource, UrlSource, CustomSource, VideoSampleSink} = await import('/mediabunny.mjs');
    const reference = await (await fetch('/reference.ts')).blob();
    const local = new Input({formats:[MPEG_TS],source:new BlobSource(reference)});
    const options={credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer'};
    const controller=new AbortController(), blockLimit=blockSize, cacheLimit=8*1024*1024-innerCache, received={bytes:0,calls:0,hits:0,peakCacheBytes:0,evictions:0};
    const blocks=new Map(),pending=new Map(),seen=new Set();let cachedBytes=0,queue=Promise.resolve();
    let total=null;
    async function range(start,end){
        const response=await fetch('/bounded.ts',{...options,signal:controller.signal,headers:{Range:'bytes='+start+'-'+(end-1)}});
        const match=/^bytes (\d+)-(\d+)\/(\d+)$/.exec(response.headers.get('Content-Range')||'');
        if(response.status!==206||!match||Number(match[1])!==start||Number(match[2])!==end-1||
           !Number.isSafeInteger(Number(match[3]))||Number(match[3])<end||
           (total!==null&&Number(match[3])!==total)||Number(response.headers.get('Content-Length'))!==end-start){
            if(response.body)await response.body.cancel();
            throw Error('Origin did not provide the exact bounded range');
        }
        total=Number(match[3]);
        const bytes=new Uint8Array(end-start);
        if(!response.body)throw Error('Missing range body');
        const reader=response.body.getReader();let offset=0;
        try{
            for(;;){
                const {done,value}=await reader.read();if(done)break;
                received.bytes+=value.byteLength;
                if(offset+value.byteLength>bytes.length)throw Error('Oversized range body');
                bytes.set(value,offset);offset+=value.byteLength;
            }
        }finally{await reader.cancel().catch(()=>{});reader.releaseLock()}
        if(offset!==bytes.length)throw Error('Truncated range');
        received.calls++;
        return bytes;
    }
    async function block(start){
        if(blocks.has(start)){
            const bytes=blocks.get(start);blocks.delete(start);blocks.set(start,bytes);received.hits++;return bytes;
        }
        if(pending.has(start)){received.hits++;return pending.get(start)}
        // Serialize network reads and coalesce overlapping requests.
        const job=queue.then(async()=>{
            if(controller.signal.aborted)throw Error('Source disposed');
            const bytes=await range(start,Math.min(total,start+blockLimit));
            if(seen.has(start)){received.repeatedBytes=(received.repeatedBytes||0)+bytes.length;(received.repeatedBlocks||(received.repeatedBlocks=[])).push(start/blockLimit);}
            else{seen.add(start);received.uniqueBytes=(received.uniqueBytes||0)+bytes.length;}
            if(controller.signal.aborted)throw Error('Source disposed');
            while(cachedBytes+bytes.length>cacheLimit&&blocks.size){
                // Protect the initial program/track metadata and the tail duration probe
                // from eviction by a sequential read, without increasing combined cache budget.
                let oldest;
                for(const key of blocks.keys()){
                    if(key>=512*1024&&key<total-512*1024){oldest=key;break}
                }
                if(oldest===undefined)oldest=blocks.keys().next().value;
                cachedBytes-=blocks.get(oldest).length;blocks.delete(oldest);received.evictions++;
            }
            blocks.set(start,bytes);cachedBytes+=bytes.length;
            received.peakCacheBytes=Math.max(received.peakCacheBytes,cachedBytes);
            return bytes;
        });
        pending.set(start,job);queue=job.catch(()=>{});
        try{return await job}finally{pending.delete(start)}
    }
    let sizeRequest=null;
    function size(){
        if(total!==null)return Promise.resolve(total);
        if(!sizeRequest)sizeRequest=range(0,1).then(()=>total);
        return sizeRequest;
    }
    const source=bounded?new CustomSource({
        maxCacheSize:innerCache,prefetchProfile:prefetch,
        getSize:size,
        read:async(start,end)=>{
            const length=await size();
            if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start<0||end<start||end>length||end-start>4*1024*1024)throw Error('Invalid or oversized read');
            const out=new Uint8Array(end-start);
            for(let offset=start;offset<end;){
                const aligned=Math.floor(offset/blockLimit)*blockLimit, bytes=await block(aligned);
                const begin=offset-aligned,count=Math.min(bytes.length-begin,end-offset);
                if(count<=0)throw Error('Empty block');
                out.set(bytes.subarray(begin,begin+count),offset-start);offset+=count;
            }
            return out
        },dispose:()=>{controller.abort();blocks.clear();cachedBytes=0}
    }):new UrlSource(location.origin+'/original.ts',{
        maxCacheSize:4*1024*1024,maxParallelRequests:2,requestInit:options,getRetryDelay:()=>null
    });
    const remote=new Input({formats:[MPEG_TS],source});
    const started=performance.now();
    try {
        const video=await remote.getPrimaryVideoTrack();
        const localVideo=await local.getPrimaryVideoTrack();
        if(!video||!localVideo||!(await video.canDecode()))throw Error('No supported video decoder');
        const first=await video.getFirstTimestamp(), localFirst=await localVideo.getFirstTimestamp();
        const duration=await video.computeDuration()-first;
        const tracks=await remote.getAudioTracks();
        const sink=new VideoSampleSink(video), localSink=new VideoSampleSink(localVideo);
        async function frame(reader,t,origin){
            const sample=await reader.getSample(origin+t);
            if(!sample)throw Error('No decoded frame');
            let f;
            try{
                f=sample.toVideoFrame();
                const canvas=document.createElement('canvas');
                canvas.width=160;canvas.height=90;
                const ctx=canvas.getContext('2d',{willReadFrequently:true});
                ctx.drawImage(f,0,0,160,90);
                const hash=await crypto.subtle.digest('SHA-256',ctx.getImageData(0,0,160,90).data);
                return {time:sample.timestamp-origin,hash:Array.from(new Uint8Array(hash)).map(x=>x.toString(16).padStart(2,'0')).join('')};
            }finally{if(f)f.close();sample.close()}
        }
        const results=[];
        for(const target of [65,15,45]){
            const before=performance.now(), actual=await frame(sink,target,first);
            const expected=await frame(localSink,target,localFirst);
            results.push({target,actual:actual.time,match:actual.hash===expected.hash,hash:actual.hash,
                         elapsedMs:Math.round(performance.now()-before)});
        }
        return {duration,first,tracks:tracks.length,metadataAndSeekMs:Math.round(performance.now()-started),results,received:bounded?received:null};
    }finally{remote.dispose();local.dispose()}
}
"""


AV_SCRIPT = """
async () => {
    const {Input,MPEG_TS,UrlSource,VideoSampleSink,AudioBufferSink} = await import('/mediabunny.mjs');
    const input=new Input({formats:[MPEG_TS],source:new UrlSource(location.origin+'/original.ts',{
        maxCacheSize:4*1024*1024,maxParallelRequests:2,
        requestInit:{credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer'},getRetryDelay:()=>null
    })});
    const audio=new AudioContext();
    const analyser=audio.createAnalyser(),mute=audio.createGain();
    mute.gain.value=0;analyser.connect(mute);mute.connect(audio.destination);
    const canvas=document.createElement('canvas');canvas.width=160;canvas.height=90;document.body.append(canvas);
    const ctx=canvas.getContext('2d'),wave=new Float32Array(analyser.fftSize);
    const sleep=ms=>new Promise(r=>setTimeout(r,ms));
    async function until(test,ms=5000){
        const end=performance.now()+ms;
        while(!test()){if(performance.now()>end)throw Error('Audio clock deadline');await sleep(12)}
    }
    async function windowAt(video,track,first,target,checkPause){
        const frames=[],buffers=[],nodes=[];let raf=0;
        try{
            const start=first+target,end=start+1.5;
            for await(const sample of new VideoSampleSink(video).samples(start,end)){
                try{
                    if(frames.length>=30)throw Error('Frame window exceeds budget');
                    frames.push({frame:sample.toVideoFrame(),t:sample.timestamp-start});
                }finally{sample.close()}
            }
            let sampleCount=0,crossings=0,previous=0;
            for await(const item of new AudioBufferSink(track).buffers(start,end)){
                if(buffers.length>=100)throw Error('Audio window exceeds budget');
                const pcm=item.buffer.getChannelData(0);
                for(const value of pcm){if(previous<=0&&value>0)crossings++;previous=value}
                sampleCount+=pcm.length;
                buffers.push({buffer:item.buffer,t:item.timestamp-start});
            }
            if(frames.length<10||buffers.length<20||!sampleCount)throw Error('Insufficient decoded media');
            await audio.resume();
            const clockStart=audio.currentTime+.12;
            for(const item of buffers){
                const node=audio.createBufferSource();node.buffer=item.buffer;node.connect(analyser);
                const skip=Math.max(0,-item.t);
                if(skip<item.buffer.duration){nodes.push(node);node.start(clockStart+Math.max(0,item.t),skip)}
                else node.disconnect();
            }
            let index=0,drawn=0,maxDrift=0,peakRms=0,last=-Infinity,drawError=null;
            function render(){
                try{
                    const now=audio.currentTime-clockStart;
                    if(now>=0){
                        let next=-1;
                        while(index<frames.length&&frames[index].t<=now+.015)next=index++;
                        if(next>=0){
                            const f=frames[next];ctx.drawImage(f.frame,0,0,canvas.width,canvas.height);
                            last=f.t;drawn++;maxDrift=Math.max(maxDrift,Math.abs(now-last));
                        }
                        analyser.getFloatTimeDomainData(wave);
                        peakRms=Math.max(peakRms,Math.sqrt(wave.reduce((a,b)=>a+b*b,0)/wave.length));
                    }
                    if(now<1.4)raf=requestAnimationFrame(render);
                }catch(e){drawError=e}
            }
            raf=requestAnimationFrame(render);
            let pausedDelta=null;
            if(checkPause){
                await until(()=>audio.currentTime-clockStart>.35);
                await audio.suspend();const stopped=audio.currentTime;
                await sleep(250);pausedDelta=Math.abs(audio.currentTime-stopped);
                await audio.resume();
            }
            await until(()=>audio.currentTime-clockStart>=1.25);
            if(drawError)throw drawError;
            return {target,decodedFrames:frames.length,decodedBuffers:buffers.length,drawn,
                lastMediaSeconds:target+last,maxDrift,peakRms,pausedDelta,
                estimatedHz:crossings/(sampleCount/buffers[0].buffer.sampleRate)};
        }finally{
            cancelAnimationFrame(raf);
            for(const node of nodes){try{node.stop()}catch(e){}node.disconnect()}
            for(const item of frames)item.frame.close();
        }
    }
    try{
        const video=await input.getPrimaryVideoTrack(),tracks=await input.getAudioTracks();
        if(!video||tracks.length!==2||!(await video.canDecode()))throw Error('Missing tracks or decoder');
        const first=await video.getFirstTimestamp();
        const a=await windowAt(video,tracks[0],first,15,true);
        const b=await windowAt(video,tracks[1],first,45,false);
        return {a,b};
    }finally{await audio.close();input.dispose();canvas.remove()}
}
"""


TRANSPORT_SCRIPT = """
async () => {
    const library=await import('/mediabunny.mjs');
    const {TsTransport}=await import('/ts_transport.mjs');
    const canvas=document.createElement('canvas');canvas.width=160;canvas.height=90;document.body.append(canvas);
    const audio=new AudioContext(),analyser=audio.createAnalyser(),mute=audio.createGain();
    mute.gain.value=0;analyser.connect(mute);mute.connect(audio.destination);
    const engine=new TsTransport(library,canvas,audio,analyser);
    const sleep=ms=>new Promise(r=>setTimeout(r,ms));
    async function until(test,ms=8000){
        const end=performance.now()+ms;
        while(!test()){
            if(engine.error)throw engine.error;
            if(performance.now()>end)throw Error('Continuous TS deadline at '+engine.currentTime);
            await sleep(20);
        }
    }
    function tone(){
        const bins=new Float32Array(analyser.frequencyBinCount);analyser.getFloatFrequencyData(bins);
        let peak=1;
        for(let i=2;i<bins.length;i++)if(bins[i]>bins[peak])peak=i;
        if(bins[peak]<-80)throw Error('No decoded signal');
        return peak*audio.sampleRate/analyser.fftSize;
    }
    try{
        await engine.open(location.origin+'/original.ts');
        if(engine.trackCount!==2)throw Error('Missing audio tracks');
        const sourceLease=engine.sourceLease;if(!sourceLease||sourceLease.freed)throw Error('Missing source lease');
        await engine.seek(15);await engine.play();
        await until(()=>engine.currentTime>=19&&engine.drawn>=32);
        const toneA=tone(),first=engine.currentTime,firstDrawn=engine.drawn,peakFrames=engine.session.peakFrames;
        await engine.pause();const paused=engine.currentTime;
        await sleep(350);const pausedDelta=Math.abs(engine.currentTime-paused);
        await engine.seek(paused+10);const forward=engine.currentTime;
        await engine.seek(forward-10);const backward=engine.currentTime;
        await engine.selectAudio(1);
        await engine.seek(45);
        const before=engine.drawn;
        await engine.play();
        await until(()=>engine.currentTime>=47&&engine.drawn-before>=15);
        const toneB=tone(),second=engine.currentTime,secondDrawn=engine.drawn-before;
        const mediaFrame=engine.session.lastFrame,peakNodes=engine.session.peakNodes;
        const checkpoint=engine.currentTime;
        const reusedSource=engine.sourceLease===sourceLease&&!sourceLease.freed;
        await engine.close();const releasedSource=sourceLease.freed&&engine.sourceLease===null;
        const reopenedAudio=new AudioContext(),silent=reopenedAudio.createGain();silent.gain.value=0;silent.connect(reopenedAudio.destination);
        const reopened=new TsTransport(library,canvas,reopenedAudio,silent);
        let resumed,resumedFrame,latestSeek,staleRejected,closedDuringSeek;
        try{
            await reopened.open(location.origin+'/original.ts');
            if(reopened.sourceLease===sourceLease||reopened.sourceLease.freed)throw Error('Source leaked across instances');
            await reopened.seek(checkpoint);await reopened.play();
            const untilTime=performance.now()+8000;
            while(reopened.currentTime<checkpoint+.5||reopened.drawn<5){
                if(reopened.error)throw reopened.error;
                if(performance.now()>untilTime)throw Error('Reopened TS resume deadline');
                await sleep(20);
            }
            resumed=reopened.currentTime;resumedFrame=reopened.session.lastFrame;
            await reopened.pause();
            const old=reopened.seek(20).then(()=>false,()=>true);
            const next=reopened.seek(60);
            await next;staleRejected=await old;latestSeek=reopened.currentTime;
            const outstanding=reopened.seek(30).then(()=>false,()=>true);
            await reopened.close();closedDuringSeek=await outstanding;
        }finally{await reopened.close()}
        return {first,firstDrawn,paused,pausedDelta,forward,backward,toneA,toneB,second,secondDrawn,
                mediaFrame,checkpoint,peakFrames,peakNodes,resumed,resumedFrame,latestSeek,staleRejected,closedDuringSeek,reusedSource,releasedSource,
                closed:engine.closed&&engine.session===null&&audio.state==='closed'&&reopened.session===null&&reopenedAudio.state==='closed'};
    }finally{await engine.close();canvas.remove()}
}
"""


RECOVERY_SCRIPT = """
async () => {
    const library=await import('/mediabunny.mjs');
    const {TsTransport}=await import('/ts_transport.mjs');
    const {TsRecovery}=await import('/ts_recovery.mjs');
    const canvas=document.createElement('canvas');canvas.width=160;canvas.height=90;document.body.append(canvas);
    const audio=new AudioContext(),silent=audio.createGain();silent.gain.value=0;silent.connect(audio.destination);
    const engine=new TsTransport(library,canvas,audio,silent);
    let active=true,attempts=0;
    const recovery=new TsRecovery({engine,isCurrent:()=>active,authorize:async({signal})=>{
        attempts++;const r=await fetch('/fixture-authorize',{signal,cache:'no-store'});
        if(!r.ok)throw Object.assign(Error('Authorization temporarily unavailable'),{status:r.status});
        return r.json();
    }});
    const sleep=ms=>new Promise(r=>setTimeout(r,ms));
    async function until(test){
        const end=performance.now()+10000;
        while(!test()){if(engine.error)throw engine.error;if(performance.now()>end)throw Error('Recovery deadline');await sleep(20)}
    }
    try{
        await engine.open(location.origin+'/recovery.ts');
        await engine.seek(15);await engine.play();await until(()=>engine.confirmedPosition>=17);
        await engine.pause();
        const checkpoint=engine.confirmedPosition;
        await fetch('/fixture-outage',{cache:'no-store'});
        // Seek outside the existing decoder window. The origin closes actual sockets.
        let failed=false;
        try{await engine.seek(70)}catch(e){failed=true}
        if(!failed)throw Error('Expected real transport failure while seeking');
        const preserved=engine.confirmedPosition;
        if(Math.abs(preserved-checkpoint)>.25)throw Error('Failed seek changed confirmed checkpoint');
        const start=performance.now();
        await recovery.recover({position:checkpoint,track:0,autoplay:true});
        await until(()=>engine.confirmedPosition>=checkpoint+.5);
        const resumed=engine.confirmedPosition,elapsedMs=Math.round(performance.now()-start);
        // A refused scope must never launch a new decoder.
        let deniedAttempts=0;
        const denied=new TsRecovery({engine,isCurrent:()=>active,delays:[0,0],authorize:async()=>{
            deniedAttempts++;throw Object.assign(Error('Forbidden'),{status:403});
        }});
        let deniedRejected=false;
        try{await denied.recover({position:resumed,track:0})}catch(e){deniedRejected=e.status===403}
        active=false;let scopeRejected=false;
        try{await recovery.recover({position:resumed,track:0})}catch(e){scopeRejected=true}
        return {checkpoint,preserved,resumed,elapsedMs,attempts,failed,deniedAttempts,deniedRejected,scopeRejected,deniedClosed:engine.closed};
    }finally{await recovery.close();canvas.remove()}
}
"""


CONTROLS_SCRIPT = """
async () => {
    const library=await import('/mediabunny.mjs');
    const {TsTransport}=await import('/ts_transport.mjs');
    const {bindTsControls}=await import('/ts_controls.mjs');
    const html=await (await fetch('/cinema-controls')).text();
    const host=document.createElement('div');host.innerHTML=html;document.body.append(host);
    const canvas=document.createElement('canvas');canvas.width=160;canvas.height=90;host.append(canvas);
    const audio=new AudioContext(),silent=audio.createGain();silent.gain.value=0;silent.connect(audio.destination);
    const engine=new TsTransport(library,canvas,audio,silent);
    const scope=Object.freeze({profile:'fixture-A',title:'fixture-movie'}),writes=[],errors=[];
    let current=scope,binding;
    const get=id=>host.querySelector('#'+id);
    const sleep=ms=>new Promise(r=>setTimeout(r,ms));
    async function until(test){
        const end=performance.now()+10000;
        while(!test()){
            if(errors.length)throw errors[0];
            if(performance.now()>end)throw Error('Control deadline');
            await sleep(20);
        }
    }
    try{
        await engine.open(location.origin+'/original.ts');
        await engine.seek(15);
        binding=bindTsControls({engine,root:host,scope,isCurrent:s=>s===current,
            onCheckpoint:(s,row)=>writes.push({profile:s.profile,title:s.title,...row}),onError:e=>errors.push(e)});
        const ids=['mediaSeek','mediaBack10','mediaForward10','mediaToggle'];
        if(ids.some(id=>get(id).disabled))throw Error('Original controls not enabled');
        get('mediaToggle').click();
        await until(()=>!engine.paused&&engine.confirmedPosition>=17);
        get('mediaToggle').click();await until(()=>engine.paused&&!get('mediaToggle').disabled);
        const paused=engine.currentTime;await sleep(200);const pauseDelta=engine.currentTime-paused;
        get('mediaForward10').click();await until(()=>!get('mediaForward10').disabled&&Math.abs(engine.currentTime-paused-10)<.15);
        const forward=engine.currentTime;
        get('mediaBack10').click();await until(()=>!get('mediaBack10').disabled&&Math.abs(engine.currentTime-paused)<.15);
        const backward=engine.currentTime;
        get('mediaSeek').value='45';get('mediaSeek').dispatchEvent(new Event('change',{bubbles:true}));
        await until(()=>!get('mediaSeek').disabled&&Math.abs(engine.currentTime-45)<.1);
        const barSeek=engine.currentTime;
        await binding.selectAudio(1);
        get('mediaToggle').click();await until(()=>engine.confirmedPosition>=46);
        await until(()=>writes.some(row=>row.position>=45));
        binding.dispose(true);const saved=writes[writes.length-1].position;
        const count=writes.length;
        current={profile:'fixture-B',title:'fixture-movie'};
        // Old binding no longer handles commands or writes across profile scope.
        get('mediaForward10').click();await sleep(250);
        const isolated=writes.length===count&&writes.every(row=>row.profile==='fixture-A'&&row.title==='fixture-movie');
        const disabled=ids.every(id=>get(id).disabled);
        return {paused,pauseDelta,forward,backward,barSeek,saved,isolated,disabled,track:engine.track,
            durationLabel:get('mediaDuration').textContent,positionLabel:get('mediaElapsed').textContent,
            frames:engine.drawn,writes:writes.length};
    }finally{if(binding)binding.dispose(false);await engine.close();host.remove()}
}
"""


class BrowserTSRandomAccess(unittest.TestCase):
    def test_original_ts_random_access(self):
        bundle=Path(os.environ['WV_MEDIABUNNY_BUNDLE'])
        self.assertTrue(bundle.is_file())
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'original.ts'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=10',
              '-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
              '-f','lavfi','-i','sine=frequency=880:sample_rate=44100',
              '-map','0:v','-map','1:a','-map','2:a','-metadata:s:a:0','language=por',
              '-metadata:s:a:1','language=eng','-t','90','-c:v','libx264','-profile:v','baseline',
              '-preset','ultrafast','-g','20','-sc_threshold','0','-pix_fmt','yuv420p',
              '-c:a','aac','-muxrate','1200k','-f','mpegts',str(path)],check=True,timeout=45)
            data=path.read_bytes()
            requests=[]
            lock=threading.Lock()
            fault={'offline':False,'blocked':0,'authorizations':0}
            class Handler(BaseHTTPRequestHandler):
                protocol_version='HTTP/1.1'
                def log_message(self,*args):pass
                def do_HEAD(self):self.serve(False)
                def do_GET(self):self.serve(True)
                def serve(self,body):
                    route=urlsplit(self.path).path
                    if route=='/fixture-outage':
                        with lock:fault['offline']=True
                        content=b'{}';mime='application/json'
                    elif route=='/fixture-authorize':
                        with lock:
                            fault['authorizations']+=1
                            attempt=fault['authorizations']
                            if attempt>1:fault['offline']=False
                        if attempt==1:
                            self.send_response(503);self.send_header('Content-Length','0');self.end_headers();return
                        content=json.dumps({'url':f'http://127.0.0.1:{self.server.server_port}/recovery.ts'}).encode();mime='application/json'
                    elif route=='/':
                        content=b'<!doctype html><html><title>TS capability fixture</title></html>'
                        mime='text/html'
                    elif route=='/mediabunny.mjs':
                        content=bundle.read_bytes();mime='text/javascript'
                    elif route=='/ts_transport.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_transport.mjs').read_bytes();mime='text/javascript'
                    elif route=='/cinema-controls':
                        server_text=(Path(__file__).resolve().parent/'server.py').read_text()
                        prefix="ASSETS['tv.html'] = "
                        page=next(json.loads(line[len(prefix):]) for line in server_text.splitlines() if line.startswith(prefix))
                        start=page.index('<div id="premiumTransport"')
                        end=page.index('<p id="playMsg"',start)
                        content=page[start:end].encode();mime='text/html'
                    elif route=='/ts_controls.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_controls.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_recovery.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_recovery.mjs').read_bytes();mime='text/javascript'
                    elif route in ('/original.ts','/reference.ts','/bounded.ts','/recovery.ts'):
                        if route=='/recovery.ts':
                            with lock:
                                offline=fault['offline']
                                if offline:fault['blocked']+=1
                            if offline:
                                self.close_connection=True
                                try:self.connection.shutdown(socket.SHUT_RDWR)
                                except OSError:pass
                                return
                        content=data;mime='video/mp2t'
                    else:self.send_error(404);return
                    header=self.headers.get('Range')
                    match=re.fullmatch(r'bytes=(\d+)-(\d*)',header or '')
                    if header and not match:self.send_error(416);return
                    start=int(match[1]) if match else 0
                    end=min(len(content)-1,int(match[2])) if match and match[2] else len(content)-1
                    if start>end:
                        self.send_response(416);self.send_header('Content-Range',f'bytes */{len(content)}');self.send_header('Content-Length','0');self.end_headers();return
                    if body and route in ('/original.ts','/bounded.ts'):
                        with lock:requests.append((route,start,end))
                    self.send_response(206 if match else 200)
                    self.send_header('Content-Type',mime)
                    self.send_header('Accept-Ranges','bytes')
                    self.send_header('Cache-Control','no-store')
                    self.send_header('Content-Length',str(end-start+1))
                    if match:self.send_header('Content-Range',f'bytes {start}-{end}/{len(content)}')
                    self.end_headers()
                    if body:
                        try:self.wfile.write(content[start:end+1])
                        except (BrokenPipeError,ConnectionResetError):pass
            http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(channel='chromium')
                    page=browser.new_page()
                    page.goto(f'http://127.0.0.1:{http.server_port}/')
                    configurations=({'bounded':False},{'bounded':True,'blockSize':131072},
                                    {'bounded':True,'blockSize':131072,'prefetch':'none'},
                                    {'bounded':True,'blockSize':131072,'prefetch':'network'},
                                    {'bounded':True,'blockSize':131072,'prefetch':'fileSystem','innerCache':524288})
                    measurements=[]
                    for config in configurations:
                        bounded=config['bounded']
                        with self.subTest(config=config):
                            before=len(requests)
                            result=page.evaluate("(config)=>Promise.race([("+SCRIPT+")(config),new Promise((_,reject)=>setTimeout(()=>reject(Error('TS browser probe timeout')),60000))])",config)
                            self.assertAlmostEqual(result['duration'],90,delta=.5)
                            self.assertEqual(result['tracks'],2)
                            self.assertEqual(len(result['results']),3)
                            self.assertEqual(len({r['hash'] for r in result['results']}),3)
                            for row in result['results']:
                                self.assertTrue(row['match'])
                                self.assertLessEqual(abs(row['actual']-row['target']),.15)
                            selected=[(start,end) for route,start,end in requests[before:] if route==('/bounded.ts' if bounded else '/original.ts')]
                            self.assertTrue(any(start>0 for start,end in selected))
                            if bounded:
                                self.assertTrue(all(end-start+1<=config['blockSize'] for start,end in selected))
                                self.assertGreater(result['received']['hits'],0)
                                self.assertLessEqual(result['received']['peakCacheBytes'],8*1024*1024-config.get('innerCache',1048576))
                                self.assertEqual(result['received']['bytes'],sum(end-start+1 for start,end in selected))
                            result['mode']='bounded' if bounded else 'default'
                            result['blockSize']=config.get('blockSize')
                            result['prefetch']=config.get('prefetch','fileSystem')
                            result['innerCache']=config.get('innerCache',1048576)
                            result['nonzeroRangeRequests']=sum(start>0 for start,end in selected)
                            result['requestedBytes']=sum(end-start+1 for start,end in selected)
                            result['sourceBytes']=len(data)
                            for row in result['results']:del row['hash']
                            print('WV_TS_BROWSER_DECODE '+json.dumps(result),flush=True)
                            if bounded:
                                measurements.append({'blockSize':config['blockSize'],'prefetch':result['prefetch'],'innerCache':result['innerCache'],'bytes':result['received']['bytes'],'ms':result['metadataAndSeekMs']})
                    with self.subTest(mode='bandwidth-qualification'):
                        print('WV_TS_RANGE_COMPARISON '+json.dumps(measurements),flush=True)
                        self.assertEqual(len(measurements),4)
                        self.assertLessEqual(min(m['bytes'] for m in measurements),len(data))
                    with self.subTest(mode='audio-clock-rendering'):
                        result=page.evaluate("()=>Promise.race([("+AV_SCRIPT+")(),new Promise((_,reject)=>setTimeout(()=>reject(Error('TS audiovisual test timeout')),30000))])")
                        print('WV_TS_AV '+json.dumps(result),flush=True)
                        for row in (result['a'],result['b']):
                            self.assertGreaterEqual(row['drawn'],8)
                            self.assertGreater(row['peakRms'],.005)
                            self.assertLessEqual(row['maxDrift'],.2)
                            self.assertGreater(row['lastMediaSeconds'],row['target']+.8)
                        self.assertLessEqual(result['a']['pausedDelta'],.05)
                        tones=sorted([result['a']['estimatedHz'],result['b']['estimatedHz']])
                        self.assertAlmostEqual(tones[0],440,delta=35)
                        self.assertAlmostEqual(tones[1],880,delta=35)
                    with self.subTest(mode='continuous-transport'):
                        result=page.evaluate("()=>Promise.race([("+TRANSPORT_SCRIPT+")(),new Promise((_,reject)=>setTimeout(()=>reject(Error('Continuous TS test timeout')),45000))])")
                        print('WV_TS_TRANSPORT '+json.dumps(result),flush=True)
                        self.assertGreaterEqual(result['firstDrawn'],32)
                        self.assertGreaterEqual(result['secondDrawn'],15)
                        self.assertLessEqual(result['pausedDelta'],.05)
                        self.assertAlmostEqual(result['forward']-result['paused'],10,delta=.1)
                        self.assertAlmostEqual(result['backward'],result['paused'],delta=.1)
                        self.assertAlmostEqual(result['toneA'],440,delta=35)
                        self.assertAlmostEqual(result['toneB'],880,delta=35)
                        self.assertLessEqual(abs(result['second']-result['mediaFrame']),.25)
                        self.assertLessEqual(result['peakFrames'],8)
                        self.assertLessEqual(result['peakNodes'],96)
                        self.assertGreaterEqual(result['resumed'],result['checkpoint']+.5)
                        self.assertLessEqual(abs(result['resumed']-result['resumedFrame']),.25)
                        self.assertAlmostEqual(result['latestSeek'],60,delta=.1)
                        self.assertTrue(result['staleRejected'])
                        self.assertTrue(result['closedDuringSeek'])
                        self.assertTrue(result['reusedSource'])
                        self.assertTrue(result['releasedSource'])
                        self.assertTrue(result['closed'])
                    with self.subTest(mode='direct-ts-recovery'):
                        result=page.evaluate("()=>Promise.race([("+RECOVERY_SCRIPT+")(),new Promise((_,reject)=>setTimeout(()=>reject(Error('TS recovery test timeout')),45000))])")
                        print('WV_TS_RECOVERY '+json.dumps({**result,'blockedRequests':fault['blocked']}),flush=True)
                        self.assertGreater(fault['blocked'],0)
                        self.assertTrue(result['failed'])
                        self.assertEqual(result['attempts'],2)
                        self.assertGreaterEqual(result['resumed'],result['checkpoint']+.5)
                        self.assertLess(result['resumed'],result['checkpoint']+2)
                        self.assertEqual(result['deniedAttempts'],1)
                        self.assertTrue(result['deniedRejected'])
                        self.assertTrue(result['deniedClosed'])
                        self.assertTrue(result['scopeRejected'])
                    with self.subTest(mode='original-cinema-controls'):
                        result=page.evaluate("()=>Promise.race([("+CONTROLS_SCRIPT+")(),new Promise((_,reject)=>setTimeout(()=>reject(Error('Cinema controls timeout')),45000))])")
                        print('WV_TS_CONTROLS '+json.dumps(result),flush=True)
                        self.assertLessEqual(abs(result['pauseDelta']),.05)
                        self.assertAlmostEqual(result['forward']-result['paused'],10,delta=.15)
                        self.assertAlmostEqual(result['backward'],result['paused'],delta=.15)
                        self.assertAlmostEqual(result['barSeek'],45,delta=.1)
                        self.assertGreaterEqual(result['saved'],46)
                        self.assertTrue(result['isolated'])
                        self.assertTrue(result['disabled'])
                        self.assertEqual(result['track'],1)
                        self.assertEqual(result['durationLabel'],'1:30')
                        self.assertGreater(result['frames'],15)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()


if __name__=='__main__':unittest.main(verbosity=2)
