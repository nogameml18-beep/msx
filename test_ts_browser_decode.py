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
import time
import unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright


SCRIPT = """
async (config) => {
    const {bounded,blockSize=131072,prefetch='fileSystem',innerCache=1048576}=config;
    const {Input, MPEG_TS, BlobSource, UrlSource, CustomSource, VideoSampleSink} = await import('/mediabunny.mjs');
    const reference = await (await fetch(config.reference||'/reference.ts')).blob();
    const local = new Input({formats:[MPEG_TS],source:new BlobSource(reference)});
    const options={credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer'};
    const {createTsRangeSource}=await import('/ts_range_source.mjs');
    const custom=bounded?createTsRangeSource({CustomSource},location.origin+(config.remote||'/bounded.ts'),{blockSize,innerCache,prefetch}):null;
    const received=custom?custom.received:null;
    const source=custom?custom.source:new UrlSource(location.origin+'/original.ts',{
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
        if(config.seekChunk){const {configureTsSeekChunk}=await import('/ts_seek_probe.mjs');configureTsSeekChunk(video,config.seekChunk)}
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
        for(const target of (config.targets||[65,15,45])){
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


ACTIVE_RECOVERY_SCRIPT = """
async () => {
    const library=await import('/mediabunny.mjs');
    const {TsTransport}=await import('/ts_transport.mjs');
    const {TsRecovery}=await import('/ts_recovery.mjs');
    const {createTsRangeSource}=await import('/ts_range_source.mjs');
    const canvas=document.createElement('canvas');canvas.width=160;canvas.height=90;document.body.append(canvas);
    const audio=new AudioContext(),silent=audio.createGain();silent.gain.value=0;silent.connect(audio.destination);
    const engine=new TsTransport(library,canvas,audio,silent,createTsRangeSource);
    let active=true,attempts=0;
    const recovery=new TsRecovery({engine,isCurrent:()=>active,authorize:async({signal})=>{
        attempts++;const r=await fetch('/active-authorize',{signal,cache:'no-store'});
        if(!r.ok)throw Object.assign(Error('Authorization failed'),{status:r.status});
        return r.json();
    }});
    const sleep=ms=>new Promise(r=>setTimeout(r,ms));
    async function until(test,ms){
        const end=performance.now()+ms;
        while(!test()){
            if(performance.now()>end)throw Error('Active TS deadline at '+engine.confirmedPosition);
            await sleep(25);
        }
    }
    try{
        await engine.open(location.origin+'/active.ts');
        await engine.play();
        await until(()=>engine.confirmedPosition>=12||engine.error,20000);
        if(engine.error)throw engine.error;
        const before=engine.confirmedPosition,drawn=engine.drawn;
        await fetch('/active-outage',{cache:'no-store'});
        // No seek, pause, or reopen: wait for actual playback to exhaust its buffer.
        await until(()=>!!engine.error,45000);
        const checkpoint=engine.confirmedPosition;
        if(checkpoint<before||!engine.paused)throw Error('Invalid failure checkpoint');
        const start=performance.now();
        await recovery.recover({position:checkpoint,track:0,autoplay:true});
        await until(()=>engine.confirmedPosition>=checkpoint+.5||engine.error,12000);
        if(engine.error)throw engine.error;
        return {before,checkpoint,resumed:engine.confirmedPosition,elapsedMs:Math.round(performance.now()-start),
            framesAfterOutage:engine.drawn-drawn,attempts,rangeBytes:engine.rangeMetrics.bytes};
    }finally{active=false;await recovery.close();canvas.remove()}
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
            from experimental.dvb_ts_fixture import make_dvb_fixture
            dvb_data,dvb_manifest=make_dvb_fixture(data)
            dvb_path=Path(tmp)/'dvb.ts'
            dvb_path.write_bytes(dvb_data)

            # Qualify a materially different stream: high bitrate, long GOP and reordered frames.
            stress_path=Path(tmp)/'stress.ts'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=480x270:rate=24',
              '-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
              '-f','lavfi','-i','sine=frequency=880:sample_rate=44100',
              '-map','0:v','-map','1:a','-map','2:a','-metadata:s:a:0','language=por',
              '-metadata:s:a:1','language=eng','-t','90','-c:v','libx264','-profile:v','main',
              '-preset','veryfast','-g','192','-keyint_min','192','-sc_threshold','0','-bf','2',
              '-pix_fmt','yuv420p','-c:a','aac','-muxrate','4000k','-f','mpegts',str(stress_path)],check=True,timeout=90)
            stress_data=stress_path.read_bytes()
            self.assertGreater(len(stress_data),8*1024*1024)
            requests=[]
            lock=threading.Lock()
            fault={'offline':False,'blocked':0,'authorizations':0,'activeOffline':False,'activeBlocked':0,'activeAuthorizations':0,'etagRequests':0}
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
                    elif route=='/active-outage':
                        with lock:fault['activeOffline']=True
                        content=b'{}';mime='application/json'
                    elif route=='/active-authorize':
                        with lock:
                            fault['activeAuthorizations']+=1
                            fault['activeOffline']=False
                        content=json.dumps({'url':f'http://127.0.0.1:{self.server.server_port}/active.ts'}).encode();mime='application/json'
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
                    elif route=='/ts_seek_probe.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_seek_probe.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_languages.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_languages.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_teletext_overlay.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_teletext_overlay.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_teletext_text.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_teletext_text.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_teletext_pages.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_teletext_pages.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_teletext_units.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_teletext_units.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_subtitle_menu.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_subtitle_menu.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_subtitle_preferences.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_subtitle_preferences.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_dvb_auto_observer.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_dvb_auto_observer.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_dvb_cache_discovery.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_dvb_cache_discovery.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_dvb_seek_locator.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_dvb_seek_locator.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_video_pts.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_video_pts.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_subtitle_cache_reader.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_subtitle_cache_reader.mjs').read_bytes();mime='text/javascript'
                    elif route=='/dvb_subtitle_pipeline.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'dvb_subtitle_pipeline.mjs').read_bytes();mime='text/javascript'
                    elif route=='/dvb_subtitle_overlay.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'dvb_subtitle_overlay.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_subtitle_timeline.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_subtitle_timeline.mjs').read_bytes();mime='text/javascript'
                    elif route=='/dvb_subtitle_page.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'dvb_subtitle_page.mjs').read_bytes();mime='text/javascript'
                    elif route=='/dvb_subtitle_region.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'dvb_subtitle_region.mjs').read_bytes();mime='text/javascript'
                    elif route=='/dvb_subtitle_pixels.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'dvb_subtitle_pixels.mjs').read_bytes();mime='text/javascript'
                    elif route=='/dvb_subtitle_clut.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'dvb_subtitle_clut.mjs').read_bytes();mime='text/javascript'
                    elif route=='/dvb_subtitle_segments.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'dvb_subtitle_segments.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_subtitle_pes.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_subtitle_pes.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_range_source.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_range_source.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_controls.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_controls.mjs').read_bytes();mime='text/javascript'
                    elif route=='/ts_recovery.mjs':
                        content=(Path(__file__).resolve().parent/'experimental'/'ts_recovery.mjs').read_bytes();mime='text/javascript'
                    elif route=='/dvb.ts':
                        content=dvb_data;mime='video/mp2t'
                    elif route in ('/stress.ts','/stress-reference.ts'):
                        content=stress_data;mime='video/mp2t'
                    elif route in ('/original.ts','/reference.ts','/bounded.ts','/recovery.ts','/active.ts','/etag.ts','/stalled.ts'):
                        if route=='/recovery.ts':
                            with lock:
                                offline=fault['offline']
                                if offline:fault['blocked']+=1
                            if offline:
                                self.close_connection=True
                                try:self.connection.shutdown(socket.SHUT_RDWR)
                                except OSError:pass
                                return
                        if route=='/active.ts':
                            with lock:
                                offline=fault['activeOffline']
                                if offline:fault['activeBlocked']+=1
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
                    if body and route in ('/original.ts','/bounded.ts','/stress.ts'):
                        with lock:requests.append((route,start,end))
                    self.send_response(206 if match else 200)
                    self.send_header('Content-Type',mime)
                    self.send_header('Accept-Ranges','bytes')
                    self.send_header('Cache-Control','no-store')
                    self.send_header('Content-Length',str(end-start+1))
                    if route=='/etag.ts':
                        with lock:
                            fault['etagRequests']+=1
                            tag='"version-one"' if fault['etagRequests']==1 else '"version-two"'
                        self.send_header('ETag',tag)
                    if match:self.send_header('Content-Range',f'bytes {start}-{end}/{len(content)}')
                    self.end_headers()
                    if body:
                        if route=='/stalled.ts':time.sleep(10)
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
                                    {'bounded':True,'blockSize':131072,'seekChunk':1048576},
                                    {'bounded':True,'blockSize':131072,'seekChunk':524288},
                                    {'bounded':True,'blockSize':131072,'seekChunk':262144})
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
                            result['seekChunk']=config.get('seekChunk',5242880)
                            result['nonzeroRangeRequests']=sum(start>0 for start,end in selected)
                            result['requestedBytes']=sum(end-start+1 for start,end in selected)
                            result['sourceBytes']=len(data)
                            for row in result['results']:del row['hash']
                            print('WV_TS_BROWSER_DECODE '+json.dumps(result),flush=True)
                            if bounded:
                                measurements.append({'blockSize':config['blockSize'],'prefetch':result['prefetch'],'innerCache':result['innerCache'],'seekChunk':result['seekChunk'],'bytes':result['received']['bytes'],'ms':result['metadataAndSeekMs']})
                    with self.subTest(mode='bandwidth-qualification'):
                        print('WV_TS_RANGE_COMPARISON '+json.dumps(measurements),flush=True)
                        self.assertEqual(len(measurements),4)
                        self.assertLessEqual(min(m['bytes'] for m in measurements),len(data))
                    with self.subTest(mode='long-gop-high-bitrate'):
                        measurements_stress=[]
                        for chunk in (None,524288):
                            config={'bounded':True,'blockSize':131072,'remote':'/stress.ts','reference':'/stress-reference.ts','targets':[81,4,47,18]}
                            if chunk:config['seekChunk']=chunk
                            before=len(requests)
                            result=page.evaluate("(config)=>Promise.race([("+SCRIPT+")(config),new Promise((_,reject)=>setTimeout(()=>reject(Error('Long GOP probe timeout')),90000))])",config)
                            self.assertAlmostEqual(result['duration'],90,delta=.5)
                            self.assertEqual(result['tracks'],2)
                            self.assertEqual(len(result['results']),4)
                            self.assertEqual(len({r['hash'] for r in result['results']}),4)
                            for row in result['results']:
                                self.assertTrue(row['match'],str(row['target']))
                                self.assertLessEqual(abs(row['actual']-row['target']),.15)
                            selected=[(start,end) for route,start,end in requests[before:] if route=='/stress.ts']
                            self.assertTrue(all(end-start+1<=131072 for start,end in selected))
                            self.assertLessEqual(result['received']['peakCacheBytes'],7*1024*1024)
                            self.assertEqual(result['received']['bytes'],sum(end-start+1 for start,end in selected))
                            measurements_stress.append({'seekChunk':chunk or 5242880,'bytes':result['received']['bytes'],'ms':result['metadataAndSeekMs'],'sourceBytes':len(stress_data),'framesMatched':4})
                        print('WV_TS_LONG_GOP '+json.dumps(measurements_stress),flush=True)
                        self.assertLessEqual(measurements_stress[1]['bytes'],len(stress_data))
                        self.assertLess(measurements_stress[1]['bytes'],measurements_stress[0]['bytes'])
                    with self.subTest(mode='range-policy-rejection'):
                        # The previously measured aggressive policy asks for
                        # >4 MiB reads. Reject it explicitly, not as an eligible option.
                        with self.assertRaisesRegex(Exception,'Invalid or oversized read'):
                            page.evaluate("(config)=>("+SCRIPT+")(config)",{'bounded':True,'blockSize':131072,'prefetch':'network'})
                    with self.subTest(mode='pmt-language-descriptors'):
                        result=page.evaluate("""async ()=>{
                            const {parseTsLanguages}=await import('/ts_languages.mjs');
                            const r=await fetch('/reference.ts',{headers:{Range:'bytes=0-131071'}});
                            const bytes=new Uint8Array(await r.arrayBuffer());
                            const languages=[...parseTsLanguages(bytes).values()].sort();
                            // Corrupt the CRC of every PMT section in the prefix.
                            const corrupted=bytes.slice();
                            for(let p=0;p+188<=corrupted.length;p+=188){
                                if(!(corrupted[p+1]&64))continue;
                                let i=p+4;
                                const afc=(corrupted[p+3]>>4)&3;
                                if(!(afc&1))continue;
                                if(afc&2)i+=1+corrupted[i];
                                if(i>=p+188)continue;
                                i+=1+corrupted[i];
                                if(i+3>=p+188||corrupted[i]!==2)continue;
                                const n=3+((corrupted[i+1]&15)<<8)+corrupted[i+2];
                                if(i+n<=p+188)corrupted[i+n-1]^=1;
                            }
                            return {languages,corruptRejected:parseTsLanguages(corrupted).size===0,
                                truncatedRejected:parseTsLanguages(bytes.subarray(0,100)).size===0};
                        }""")
                        print('WV_TS_PMT_LANGUAGES '+json.dumps(result),flush=True)
                        self.assertEqual(result['languages'],['eng','por'])
                        self.assertTrue(result['corruptRejected'])
                        self.assertTrue(result['truncatedRejected'])
                    with self.subTest(mode='pmt-subtitle-inventory'):
                        result=page.evaluate("""async ()=>{
                            const {parseTsMetadata}=await import('/ts_languages.mjs');
                            function section(id,body){
                                const length=body.length+4,b=[id,0xb0|(length>>8),length&255,...body];
                                let crc=0xffffffff;
                                for(const v of b){crc=(crc^(v<<24))>>>0;for(let i=0;i<8;i++)crc=((crc<<1)^((crc&0x80000000)?0x04c11db7:0))>>>0}
                                return [...b,crc>>>24,(crc>>>16)&255,(crc>>>8)&255,crc&255];
                            }
                            function packet(pid,data){
                                const p=new Uint8Array(188).fill(255);p.set([0x47,0x40|(pid>>8),pid&255,0x10,0,...data]);return p;
                            }
                            const pat=section(0,[0,1,0xc1,0,0,0,1,0xe0,0x64]);
                            const es=(pid,descriptors)=>[6,0xe0|(pid>>8),pid&255,0xf0,descriptors.length,...descriptors];
                            const pmt=section(2,[0,1,0xc1,0,0,0xe1,0,0xf0,0,
                                ...es(300,[0x59,8,112,111,114,0x10,0,1,0,2,0x59,8,112,111,114,0x10,0,1,0,2]),
                                ...es(301,[0x56,15,101,110,103,0x10,0x88,102,114,97,0x08,0x01,101,110,103,0x10,0x88])]);
                            const bytes=new Uint8Array(188*4);
                            bytes.set(packet(0,pat));bytes.set(packet(100,pmt),188);
                            bytes.set(packet(8191,[]),376);bytes.set(packet(8191,[]),564);
                            const actual=parseTsMetadata(bytes).subtitles;
                            const corrupted=bytes.slice();corrupted[188+5+pmt.length-1]^=1;
                            return {actual,corruptRejected:parseTsMetadata(corrupted).subtitles.length===0};
                        }""")
                        print('WV_TS_SUBTITLE_INVENTORY '+json.dumps(result),flush=True)
                        self.assertEqual(result['actual'],[
                            {'pid':300,'language':'por','kind':'dvb','type':16,'compositionPage':1,'ancillaryPage':2},
                            {'pid':301,'language':'eng','kind':'teletext','type':2,'magazine':8,'page':136}])
                        self.assertTrue(result['corruptRejected'])
                    with self.subTest(mode='subtitle-pes-reassembly'):
                        result=page.evaluate("""async ()=>{
                            const {TsSubtitlePes}=await import('/ts_subtitle_pes.mjs');
                            function subtitlePesSelfTest(TsSubtitlePes) {
  function assert(x,m){if(!x)throw Error(m);}
  function makePes(pts,data){
    const p=[0x21|((Math.floor(pts/1073741824)&7)<<1),Math.floor(pts/4194304)&255,((Math.floor(pts/32768)&127)<<1)|1,Math.floor(pts/128)&255,((pts&127)<<1)|1];
    const length=8+data.length;
    return Uint8Array.from([0,0,1,189,length>>8,length&255,128,128,5,...p,...data]);
  }
  function packet(bytes,cc,start,pid=300,discontinuity=false) {
    const p=new Uint8Array(188).fill(255),n=183-bytes.length;
    p.set([71,(start?64:0)|(pid>>8),pid&255,48|cc,n]);
    if(n)p[5]=discontinuity?128:0;
    p.set(bytes,5+n);return p;
  }
  const pts=8589934592-12345, data=Uint8Array.from({length:280},(_,i)=>i&255);
  const pes=makePes(pts,data),a=packet(pes.slice(0,170),15,true),b=packet(pes.slice(170),0,false);
  const d=new TsSubtitlePes(300);
  assert(d.push(a)===null,'partial'); assert(d.push(a)===null,'duplicate');assert(d.push(packet(Uint8Array.of(1),1,true,301))===null,'other PID');
  const r=d.push(b);assert(r&&r.pts90k===pts&&r.payload.every((v,i)=>v===data[i])&&r.payload.length===data.length,'reassembly or PTS');
  assert(d.push(b)===null,'duplicate completion');
  d.reset();d.push(a);assert(d.push(packet(pes.slice(170),1,false))===null,'continuity loss');
  d.reset();d.push(a);assert(d.push(packet(pes.slice(170),0,false,300,true))===null,'discontinuity');
  d.reset();d.push(a);d.reset();assert(d.push(b)===null,'seek reset');
  const short=makePes(90000,Uint8Array.of(32,0,255));short[11]&=254;
  assert(d.push(packet(short,2,true))===null,'invalid PTS marker');
  const good=makePes(90000,Uint8Array.of(32,0,255));
  assert(d.push(packet(good,3,true))?.pts90k===90000,'recovery');
  return {cases:9,pts90k:pts,payloadBytes:data.length};
}
                            return subtitlePesSelfTest(TsSubtitlePes);
                        }""")
                        print('WV_TS_SUBTITLE_PES '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],9)
                    with self.subTest(mode='dvb-subtitle-segments'):
                        result=page.evaluate("""async ()=>{
                            const {parseDvbPayload,decodeDvb8BitField}=await import('/dvb_subtitle_segments.mjs');
                            function dvbSelfTest(parse,decode){
  const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  let cases=0;function check(x){if(!x)throw Error('DVB assertion '+cases);cases++}
  function rejects(fn){try{fn()}catch{return true}return false}
  const seg=(type,page,b)=>[15,type,page>>8,page&255,b.length>>8,b.length&255,...b];
  const field=[0x12,7,0,0x83,9,0,2,0,0,0xf0];
  const payload=Uint8Array.from([32,0,...seg(16,1,[5,0x14,3,0,0,20,0,30]),...seg(19,2,[0,42,0,0,field.length,0,0,...field]),...seg(19,3,[0,1,4]),...seg(128,1,[]),255]);
  const r=parse(payload,1,2);
  check(r.length===3&&r[0].kind==='page'&&r[0].timeout===5&&eq(r[0].regions,[{id:3,x:20,y:30}]));
  check(r[1].kind==='bitmap'&&r[1].id===42&&eq([...r[1].top],field)&&r[2].kind==='end');
  const d=decode(r[1].top,8,2);
  check(eq([...d.pixels.slice(0,8)],[7,9,9,9,0,0,0,0]));
  check(eq([...d.coverage.slice(0,8)],[1,1,1,1,1,1,0,0])&&d.lines===1);
  check(rejects(()=>parse(payload.slice(0,-2),1,2)));
  check(rejects(()=>parse(payload.slice(0,-1),1,2)));
  check(rejects(()=>decode(Uint8Array.of(18,0,135,2,0,0),4,1)));
  check(rejects(()=>decode(Uint8Array.of(18,0,129),4,1)));
  check(rejects(()=>decode(Uint8Array.of(16,0),4,1)));
  check(rejects(()=>decode(Uint8Array.of(240,240),4,1)));
  check(rejects(()=>decode(Uint8Array.of(),4096,2160)));
  return {cases,decodedPixels:6};
}
                            return dvbSelfTest(parseDvbPayload,decodeDvb8BitField);
                        }""")
                        print('WV_DVB_SUBTITLE_SEGMENTS '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],11)
                    with self.subTest(mode='dvb-subtitle-clut'):
                        result=page.evaluate("""async ()=>{
                            const {parseDvbClut,composeDvb8BitObject}=await import('/dvb_subtitle_clut.mjs');
                            const {decodeDvb8BitField}=await import('/dvb_subtitle_segments.mjs');
                            function clutSelfTest(parse,compose,decode){
  let cases=0;function check(x){if(!x)throw Error('CLUT assertion '+cases);cases++}
  const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  function rejects(fn){try{fn()}catch{return true}return false}
  const clut=parse(Uint8Array.of(7,0x20,0,0x21,0,128,128,0,1,0x21,235,128,128,0,2,0x21,16,128,128,128,3,0x20,0xea,0x22,1,0x41,16,128,128,0));
  check(clut.id===7&&clut.version===2);
  check(eq(clut.entries.get('8:0'),[0,0,0,0]));
  check(eq(clut.entries.get('8:1'),[255,255,255,255]));
  check(eq(clut.entries.get('8:2'),[0,0,0,127]));
  check(eq(clut.entries.get('8:3'),[252,252,252,127]));
  check(eq(clut.entries.get('4:1'),[0,0,0,255])&&clut.entries.get('8:1')[0]===255);
  const o={kind:'bitmap',top:Uint8Array.of(18,1,2,0,0,240),bottom:Uint8Array.of(18,2,1,0,0,240),nonModifying:false};
  const d=compose(o,2,2,clut,decode);
  check(eq([...d.rgba],[255,255,255,255,0,0,0,127,0,0,0,127,255,255,255,255]));
  check(eq([...compose({...o,bottom:new Uint8Array()},2,2,clut,decode).rgba],[255,255,255,255,0,0,0,127,255,255,255,255,0,0,0,127]));
  check(eq([...compose({...o,nonModifying:true},2,2,clut,decode).coverage],[0,1,1,0]));
  check(rejects(()=>parse(Uint8Array.of(0,0,1,0x21,16))));
  check(rejects(()=>parse(Uint8Array.of(0,0,1,0x20,16))));
  check(rejects(()=>parse(Uint8Array.of(0,0,4,0x81,16,128,128,0))));
  check(rejects(()=>compose({...o,top:Uint8Array.of(18,9,0,0)},2,2,clut,decode)));
  check(rejects(()=>compose(o,2,1,clut,decode)));
  const red=parse(Uint8Array.of(0,0,1,0x21,81,240,90,0)).entries.get('8:1');
  check(red[0]>=253&&red[1]<=2&&red[2]<=2&&red[3]===255);
  return {cases};
}
                            return clutSelfTest(parseDvbClut,composeDvb8BitObject,decodeDvb8BitField);
                        }""")
                        print('WV_DVB_SUBTITLE_CLUT '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],15)
                    with self.subTest(mode='dvb-subtitle-pixels'):
                        result=page.evaluate("""async ()=>{
                            const {decodeDvbField}=await import('/dvb_subtitle_pixels.mjs');
                            function pixelSelfTest(decode){
 let cases=0;const check=x=>{if(!x)throw Error('Pixel case '+cases);cases++;};
 const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 const pack=s=>{s=s.replace(/ /g,'');s=s.padEnd(Math.ceil(s.length/8)*8,'0');return s.match(/.{8}/g).map(x=>parseInt(x,2));};
 const field=(cmd,s)=>Uint8Array.of(cmd,...pack(s),240);
 const f2=field(16,'01 10 11 0001 000001 00100010 000010000011 0000110000000001 000000');
 const r2=decode(f2,50,1,2);
 check(eq([...r2.pixels],[1,2,3,0,0,0,...Array(3).fill(2),...Array(12).fill(3),...Array(29).fill(1)]));
 check(r2.coverage.every(v=>v===1)&&r2.lines===1);
 const f4=field(17,'0001 1111 00001100 00001101 00000001 000010000010 0000111000000011 00001111000000000100 00000000');
 const r4=decode(f4,46,1,4);
 check(eq([...r4.pixels],[1,15,...Array(6).fill(0),...Array(4).fill(2),...Array(9).fill(3),...Array(25).fill(4)]));
 const short=field(16,'01 10 11 000000');
 check(eq([...decode(short,3,1,4).pixels],[7,8,15]));
 check(eq([...decode(short,3,1,8).pixels],[119,136,255]));
 check(eq([...decode(Uint8Array.of(32,0x12,0x34,...short),3,1,4).pixels],[2,3,4]));
 check(eq([...decode(Uint8Array.of(33,5,6,7,8,...short),3,1,8).pixels],[6,7,8]));
 const four=field(17,'0001 0010 00000000');
 check(eq([...decode(four,2,1,8).pixels],[17,34]));
 check(eq([...decode(Uint8Array.of(34,...Array.from({length:16},(_,i)=>i+100),...four),2,1,8).pixels],[101,102]));
 check(eq([...decode(short,3,1,8,{nonModifying:true}).coverage],[0,1,1]));
 check(eq([...decode(Uint8Array.of(18,7,0,131,9,0,0,240),4,1,8).pixels],[7,9,9,9]));
 check(eq([...decode(Uint8Array.of(...short,...short),3,2,2).pixels],[1,2,3,1,2,3]));
 const rejects=f=>{try{f();return false}catch{return true;}};
 check(rejects(()=>decode(short,2,1,2)));
 check(rejects(()=>decode(four,2,1,2)));
 check(rejects(()=>decode(Uint8Array.of(16,255),8,1,2)));
 check(rejects(()=>decode(Uint8Array.of(33,0,1),4,1,8)));
 check(rejects(()=>decode(Uint8Array.of(16,0x01),4,1,2)));
 check(rejects(()=>decode(Uint8Array.of(18,0,129,5,0,0),4,1,8)));
 return {cases};
}
                            return pixelSelfTest(decodeDvbField);
                        }""")
                        print('WV_DVB_SUBTITLE_PIXELS '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],18)
                    with self.subTest(mode='dvb-subtitle-region'):
                        result=page.evaluate("""async ()=>{
                            const {defaultDvbColor,parseDvbRegion,composeDvbRegion}=await import('/dvb_subtitle_region.mjs');
                            const {decodeDvbField}=await import('/dvb_subtitle_pixels.mjs');
                            function regionSelfTest(color,parse,compose,decode){
 let cases=0;const check=x=>{if(!x)throw Error('Region assertion '+cases);cases++;};const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 const reject=f=>{try{f();return false}catch{return true}};
 check(eq([0,1,2,3].map(i=>color(2,i)),[[0,0,0,0],[255,255,255,255],[0,0,0,255],[128,128,128,255]]));
 check(eq(color(4,7),[255,255,255,255])&&eq(color(4,9),[128,0,0,255]));
 check(eq(color(8,1),[255,0,0,64])&&eq(color(8,8),[0,0,0,128]));
 check(eq(color(8,0x77),[255,255,255,255])&&eq(color(8,0x80),[128,128,128,255]));
 check(eq(color(8,0x88),[0,0,0,255])&&eq(color(8,0xff),[128,128,128,255]));
 check(reject(()=>color(2,4)));
 const r=parse(Uint8Array.of(5,0x18,0,4,0,2,4,3,0,8,0,42,0,1,0,0));
 check(r.id===5&&r.width===4&&r.height===2&&r.depth===2&&r.fill&&r.background===2&&eq(r.objects,[{id:42,provider:0,x:1,y:0}]));
 const o={kind:'bitmap',top:Uint8Array.of(16,0x60,0,240),bottom:new Uint8Array(),nonModifying:false};
 const objs=new Map([[42,o]]);
 const pic=compose(r,objs,null,decode,color);
 const black=[0,0,0,255],white=[255,255,255,255];
 check(eq([...pic.rgba],[...black,...white,...black,...black,...black,...white,...black,...black]));
 const custom={entries:new Map([['2:1',[255,0,0,128]]])};
 check(eq([...compose(r,objs,custom,decode,color).rgba.slice(4,8)],[255,0,0,128]));
 check(eq([...compose({...r,fill:false,objects:[]},objs,null,decode,color,pic).rgba],[...pic.rgba]));
 check(eq([...compose({...r,fill:false},new Map([[42,{...o,nonModifying:true}]]),null,decode,color,pic).rgba],[...pic.rgba]));
 check(reject(()=>compose(r,new Map(),null,decode,color)));
 check(reject(()=>parse(Uint8Array.of(1,0,0,0,0,1,4,0,0,0))));
 check(reject(()=>parse(Uint8Array.of(1,0,0,1,0,1,4,0,0,0,0))));
 return {cases};
}
                            return regionSelfTest(defaultDvbColor,parseDvbRegion,composeDvbRegion,decodeDvbField);
                        }""")
                        print('WV_DVB_SUBTITLE_REGION '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],14)
                    with self.subTest(mode='dvb-subtitle-page'):
                        result=page.evaluate("""async ()=>{
                            const {DvbPageDecoder}=await import('/dvb_subtitle_page.mjs');
                            const {parseDvbPayload}=await import('/dvb_subtitle_segments.mjs');
                            const {parseDvbClut}=await import('/dvb_subtitle_clut.mjs');
                            const {decodeDvbField}=await import('/dvb_subtitle_pixels.mjs');
                            const {parseDvbRegion,composeDvbRegion,defaultDvbColor}=await import('/dvb_subtitle_region.mjs');
                            function pageSelfTest(Decoder,api){
 let cases=0;const check=x=>{if(!x)throw Error('DVB page assertion '+cases);cases++;};
 const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b),seg=(type,page,b)=>[15,type,page>>8,page&255,b.length>>8,b.length&255,...b];
 const payload=(...s)=>Uint8Array.of(32,0,...s.flat(),255);
 const page=(state=1,regions=[5,0,0,20,0,30])=>seg(16,1,[5,0x10|(state<<2),...regions]);
 const region=seg(17,1,[5,0x18,0,4,0,2,4,3,0,8,0,42,0,1,0,0]);
 const field=[16,0x60,0,240],object=seg(19,2,[0,42,0,0,field.length,0,0,...field]);
 const end=seg(128,1,[]),clut=seg(18,2,[3,0,1,0x81,81,240,90,0]),d=new Decoder(1,2,api);
 check(d.push(payload(page(),region),90000).length===0);
 const f=d.push(payload(object,end),90000)[0];
 check(f.acquired&&f.pts90k===90000&&f.timeout===5&&f.width===720&&f.height===576);
 check(f.regions.length===1&&f.regions[0].x===20&&f.regions[0].y===30);
 check(eq([...f.regions[0].rgba.slice(4,8)],[255,255,255,255]));
 const recolor=d.push(payload(clut,end),180000)[0].regions[0].rgba;
 check(recolor[4]>=253&&recolor[5]<=2&&recolor[6]<=2&&recolor[7]===255);
 check(eq([...f.regions[0].rgba.slice(4,8)],[255,255,255,255]));
 const moved=d.push(payload(page(0,[5,0,0,40,0,50]),end),270000)[0];
 check(moved.regions[0].x===40&&moved.regions[0].y===50);
 check(d.push(payload(page(0,[]),end),360000)[0].regions.length===0);
 d.reset();check(!d.push(payload(page(0),end),450000)[0].acquired);
 let rejected=false;try{d.push(payload(page(),region,end),540000)}catch{rejected=true}check(rejected);
 check(!d.push(payload(page(0),end),630000)[0].acquired);
 return {cases};
}
                            return pageSelfTest(DvbPageDecoder,{parse:parseDvbPayload,clut:parseDvbClut,decode:decodeDvbField,region:parseDvbRegion,compose:composeDvbRegion,defaultColor:defaultDvbColor});
                        }""")
                        print('WV_DVB_SUBTITLE_PAGE '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],11)
                    with self.subTest(mode='ts-subtitle-timeline'):
                        result=page.evaluate("""async ()=>{
                            const {SubtitleTimeline}=await import('/ts_subtitle_timeline.mjs');
                            function timelineSelfTest(Timeline){
 let cases=0;const check=x=>{if(!x)throw Error('Timeline case '+cases);cases++};
 const period=8589934592,clock=new Timeline({maxBytes:32,maxFrames:4,horizon:30,maxTimeout:10});
 const e=clock.epoch,make=(pts90k,timeout=2,empty=false)=>({pts90k,timeout,acquired:true,regions:empty?[]:[{width:1,height:1,rgba:new Uint8ClampedArray(4)}]});
 const first=make(45000),second=make(135000);
 check(clock.push(first,e)===false);
 check(clock.setAnchor(period-45000,10,e));
 check(clock.push(second,e)&&clock.push(first,e));
 check(clock.tick(10.99,e)===null);
 check(clock.tick(11,e)===first);
 check(clock.tick(11,e)===first);
 check(clock.tick(12,e)===second);
 check(clock.tick(14,e)===null&&clock.bytes===0);
 check(!clock.push(first,e));
 const third=make(405000,0);check(clock.push(third,e)&&clock.tick(15,e)===third);
 const clear=make(495000,0,true);check(clock.push(clear,e)&&clock.tick(16,e)===null);
 check(clock.tick(16,e)===null&&clock.bytes===0);
 check(!clock.push(make(9000000),e));
 let rejected=false;try{clock.tick(15,e)}catch{rejected=true}check(rejected);
 const next=clock.reset();check(next!==e&&clock.tick(16,e)===null&&!clock.push(third,e));
 check(clock.setAnchor(90000,4,next)&&clock.push(make(90000,0),next)&&clock.tick(4,next)!==null);
 check(clock.tick(14,next)===null);
 const bounded=new Timeline({maxBytes:4,maxFrames:1});const be=bounded.epoch;bounded.setAnchor(0,0,be);
 check(bounded.push(make(90000),be)&&!bounded.push(make(180000),be)&&bounded.bytes===4);
 check(bounded.push(make(90000),be)&&bounded.bytes===4);
 check(bounded.tick(1,be)!==null&&bounded.tick(3,be)===null&&bounded.bytes===0);
 return {cases};
}
                            return timelineSelfTest(SubtitleTimeline);
                        }""")
                        print('WV_TS_SUBTITLE_TIMELINE '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],20)
                    with self.subTest(mode='dvb-subtitle-overlay'):
                        result=page.evaluate("""async ()=>{
                            const {drawDvbOverlay,videoViewport}=await import('/dvb_subtitle_overlay.mjs');
                            function overlayTest(draw,viewport){
 let cases=0;const check=x=>{if(!x)throw Error('Overlay assertion '+cases);cases++};
 const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 const c=document.createElement('canvas');c.width=8;c.height=8;
 const ctx=c.getContext('2d'),pixel=(x,y)=>[...ctx.getImageData(x,y,1,1).data];
 const f={width:4,height:2,regions:[{x:1,y:0,width:2,height:1,rgba:new Uint8ClampedArray([255,0,0,255,0,0,0,0])}]};
 const v=viewport(8,8,4,2);
 check(eq(v,{x:0,y:2,width:8,height:4}));
 check(eq(viewport(8,8,4,2,'cover'),{x:-4,y:0,width:16,height:8}));
 check(eq(viewport(8,8,4,2,'fill'),{x:0,y:0,width:8,height:8}));
 draw(c,f,v);check(eq(pixel(2,2),[255,0,0,255]));
 check(eq(pixel(3,3),[255,0,0,255]));
 check(pixel(4,2)[3]===0&&pixel(2,1)[3]===0);
 draw(c,{...f,regions:[{...f.regions[0],x:0}]},v);check(pixel(0,2)[0]===255&&pixel(2,2)[3]===0);
 draw(c,null);check(pixel(0,2)[3]===0);
 let bad=false;try{draw(c,{...f,regions:[{...f.regions[0],x:4}]})}catch{bad=true}check(bad);
 return {cases};
}
                            return overlayTest(drawDvbOverlay,videoViewport);
                        }""")
                        print('WV_DVB_SUBTITLE_OVERLAY '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],9)
                    with self.subTest(mode='dvb-subtitle-pipeline'):
                        result=page.evaluate("""async ()=>{
                            const {DvbSubtitlePipeline}=await import('/dvb_subtitle_pipeline.mjs');
                            let cases=0;const check=x=>{if(!x)throw Error('Pipeline assertion '+cases);cases++};
                            const seg=(type,page,b)=>[15,type,page>>8,page&255,b.length>>8,b.length&255,...b];
                            const payload=(...s)=>[32,0,...s.flat(),255];
                            const page=(state,regions)=>seg(16,1,[3,0x10|(state<<2),...regions]);
                            const region=seg(17,1,[5,0x18,0,4,0,2,4,3,0,8,0,42,0,1,0,0]);
                            const field=[16,0x60,0,240],object=seg(19,2,[0,42,0,0,field.length,0,0,...field]),end=seg(128,1,[]);
                            function packet(data,pts,cc){
                                const stamp=[0x21|((Math.floor(pts/1073741824)&7)<<1),Math.floor(pts/4194304)&255,((Math.floor(pts/32768)&127)<<1)|1,Math.floor(pts/128)&255,((pts&127)<<1)|1];
                                const len=8+data.length,pes=[0,0,1,189,len>>8,len&255,128,128,5,...stamp,...data];
                                const p=new Uint8Array(188).fill(255),n=183-pes.length;
                                p.set([71,65,44,48|cc,n]);if(n)p[5]=0;p.set(pes,5+n);return p;
                            }
                            const canvas=document.createElement('canvas');canvas.width=720;canvas.height=576;
                            const ctx=canvas.getContext('2d'),alpha=()=>ctx.getImageData(21,30,1,1).data[3];
                            const pipe=new DvbSubtitlePipeline(canvas,{kind:'dvb',pid:300,compositionPage:1,ancillaryPage:2});
                            const epoch=pipe.start(90000,0);
                            const first=packet(payload(page(1,[5,0,0,20,0,30]),region,object,end),180000,0);
                            const clear=packet(payload(page(0,[]),end),270000,1);
                            check(pipe.feed(first,0,epoch).frames===1);
                            check(!pipe.render(.9,epoch)&&alpha()===0);
                            check(pipe.render(1,epoch)&&alpha()===255);
                            check(pipe.render(1,epoch)&&alpha()===255);
                            check(pipe.feed(clear,188,epoch).frames===1);
                            check(!pipe.render(2,epoch)&&alpha()===0);
                            const next=pipe.start(90000,0);
                            check(!pipe.feed(first,0,epoch).accepted);
                            check(pipe.feed(first,0,next).frames===1&&pipe.render(1,next));
                            let failed=false;try{pipe.feed(clear,376,next)}catch{failed=true}
                            check(failed&&pipe.failed&&alpha()===0);
                            check(!pipe.render(1,next));
                            const third=pipe.start(90000,0);
                            check(pipe.feed(first,0,third).frames===1);
                            failed=false;try{pipe.feed(packet(payload(page(0,[]),end),270000,3),188,third)}catch{failed=true}
                            check(failed&&pipe.failed&&alpha()===0);
                            return {cases};
                        }""")
                        print('WV_DVB_SUBTITLE_PIPELINE '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],12)
                    with self.subTest(mode='subtitle-video-pts'):
                        result=page.evaluate("""async ()=>{
                            const {scanVideoPts,matchVideoAnchor}=await import('/ts_video_pts.mjs');
                            function probeSelfTest(scan,match){
 let cases=0;const check=x=>{if(!x)throw Error('PTS probe '+cases);cases++};const period=8589934592;
 const stamp=(pts,prefix)=>[prefix*16|1|((Math.floor(pts/1073741824)&7)<<1),Math.floor(pts/4194304)&255,((Math.floor(pts/32768)&127)<<1)|1,Math.floor(pts/128)&255,((pts&127)<<1)|1];
 const pes=(pts,dts=null)=>[0,0,1,224,0,0,128,dts===null?128:192,dts===null?5:10,...stamp(pts,dts===null?2:3),...(dts===null?[]:stamp(dts,1))];
 function packet(data,cc,start=true,pid=256){
  const p=new Uint8Array(188).fill(255),n=183-data.length;
  p.set([71,(start?64:0)|(pid>>8),pid&255,48|cc,n]);if(n)p[5]=0;p.set(data,5+n);return p;
 }
 const concat=(...ps)=>Uint8Array.from(ps.flatMap(p=>[...p]));
 const first=packet(pes(period-45000,period-90000),15),second=packet(pes(45000),0);
 const result=scan(concat(first,second),188,256);
 check(result.length===2&&result[0].pts90k===period-45000&&result[0].offset===188&&result[1].offset===376);
 check(match(result,(period+45000)/90000,10).rawVideoPts===45000);
 check(match(result,12,10)===null);
 check(match([...result,result[1]],.5,10)===null);
 const bytes=pes(90000);check(scan(concat(packet(bytes.slice(0,7),4),packet(bytes.slice(7),5,false)),0,256)[0].pts90k===90000);
 check(scan(concat(first,first,second),0,256).length===2);
 check(scan(packet(pes(123),0,true,300),0,256).length===0);
 const bad=pes(90000);bad[11]&=254;check(scan(packet(bad,0),0,256).length===0);
 let rejected=false;try{scan(concat(first,packet(pes(45000),1)),0,256)}catch{rejected=true}check(rejected);
 rejected=false;try{scan(first,1,256)}catch{rejected=true}check(rejected);
 return {cases};
}
                            return probeSelfTest(scanVideoPts,matchVideoAnchor);
                        }""")
                        self.assertEqual(result['cases'],10)
                        reference=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-read_intervals','%+#20','-show_packets','-show_entries','packet=pts,pos','-of','json',str(path)],timeout=15))['packets']
                        actual=page.evaluate("""async ()=>{
                            const {scanVideoPts,matchVideoAnchor}=await import('/ts_video_pts.mjs');
                            const r=await fetch('/reference.ts',{headers:{Range:'bytes=0-131071'}});
                            const b=new Uint8Array(await r.arrayBuffer()),a=b.subarray(0,Math.floor(b.length/188)*188);
                            const matches=scanVideoPts(a,0,256);
                            return {matches,anchor:matches.length?matchVideoAnchor(matches,matches[0].pts90k/90000,0):null};
                        }""")
                        self.assertGreater(len(actual['matches']),0)
                        self.assertEqual(actual['matches'][0],{'offset':int(reference[0]['pos']),'pts90k':int(reference[0]['pts'])})
                        self.assertEqual(actual['anchor']['rawVideoPts'],int(reference[0]['pts']))
                        print('WV_TS_VIDEO_PTS '+json.dumps({'synthetic':result,'first':actual['matches'][0]}),flush=True)
                    with self.subTest(mode='subtitle-decoder-clock-correlation'):
                        # Independently indexed original streams, including reordered B-frames.
                        for fixture,route,targets in [(path,'/reference.ts',[0,15,65,4]),(stress_path,'/stress-reference.ts',[0,47,81,4])]:
                            packets=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_packets','-show_entries','packet=pts,pos','-of','json',str(fixture)],timeout=25))['packets']
                            index=[{'pts90k':int(p['pts']),'offset':int(p['pos'])} for p in packets if 'pts' in p and 'pos' in p]
                            result=page.evaluate("""async ({route,targets,index})=>{
                                const {Input,MPEG_TS,BlobSource,VideoSampleSink}=await import('/mediabunny.mjs');
                                const {scanVideoPts,matchVideoAnchor}=await import('/ts_video_pts.mjs');
                                const blob=await (await fetch(route)).blob();
                                const input=new Input({formats:[MPEG_TS],source:new BlobSource(blob)});
                                try{
                                    const video=await input.getPrimaryVideoTrack(),first=await video.getFirstTimestamp();
                                    const stream=video?._backing?.elementaryStream;
                                    if(!stream||stream.pid!==256||stream.demuxer?.packetStride!==188)throw Error('Unexpected video PID or TS layout');
                                    const sink=new VideoSampleSink(video),rows=[];
                                    for(const target of targets){
                                        const sample=await sink.getSample(first+target);
                                        if(!sample)throw Error('No decoded video sample');
                                        try{
                                            const stamp=Math.round(sample.timestamp*90000);
                                            const candidates=index.filter(p=>Math.abs(p.pts90k-stamp)<=2);
                                            if(candidates.length!==1)throw Error('Decoded sample does not match a unique reference PTS');
                                            const expected=candidates[0],start=Math.max(0,expected.offset-188*16);
                                            const end=Math.min(Math.floor(blob.size/188)*188,expected.offset+188*64);
                                            const bytes=new Uint8Array(await blob.slice(start,end).arrayBuffer());
                                            const raw=scanVideoPts(bytes,start,stream.pid);
                                            const anchor=matchVideoAnchor(raw,sample.timestamp,sample.timestamp-first);
                                            if(!anchor||anchor.offset!==expected.offset||anchor.rawVideoPts!==expected.pts90k)throw Error('Raw PTS/offset and decoded frame mismatch');
                                            const frame=sample.toVideoFrame();
                                            try{if(!frame.displayWidth||!frame.displayHeight)throw Error('Invalid decoded frame');}
                                            finally{frame.close();}
                                            rows.push({target,decodedTime:sample.timestamp-first,rawPts:anchor.rawVideoPts,offset:anchor.offset,errorTicks:Math.abs(anchor.rawVideoPts-stamp)});
                                        }finally{sample.close();}
                                    }
                                    return {rows};
                                }finally{input.dispose();}
                            }""",arg={'route':route,'targets':targets,'index':index})
                            self.assertEqual(len(result['rows']),len(targets))
                            for row in result['rows']:
                                self.assertLessEqual(row['errorTicks'],2)
                                self.assertLessEqual(abs(row['decodedTime']-row['target']),.25)
                            print('WV_TS_SUBTITLE_CLOCK '+json.dumps({'fixture':fixture.name,**result}),flush=True)
                    with self.subTest(mode='multiplexed-dvb-subtitles'):
                        streams=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(dvb_path)],timeout=20))['streams']
                        subtitles=[s for s in streams if s.get('codec_type')=='subtitle']
                        self.assertEqual(len(subtitles),1)
                        self.assertEqual(subtitles[0]['codec_name'],'dvb_subtitle')
                        self.assertEqual(subtitles[0]['tags']['language'],'por')
                        result=page.evaluate("""async manifest=>{
                            const {Input,MPEG_TS,BlobSource,VideoSampleSink}=await import('/mediabunny.mjs');
                            const {parseTsMetadata}=await import('/ts_languages.mjs');
                            const {scanVideoPts,matchVideoAnchor}=await import('/ts_video_pts.mjs');
                            const {DvbSubtitlePipeline}=await import('/dvb_subtitle_pipeline.mjs');
                            const {CachedSubtitleReader}=await import('/ts_subtitle_cache_reader.mjs');
                            const {createTsRangeSource}=await import('/ts_range_source.mjs');
                            class Contract{constructor(options){this.options=options}}
                            const source=createTsRangeSource({CustomSource:Contract},location.origin+'/dvb.ts');
                            const blob=await (await fetch('/dvb.ts')).blob();
                            const input=new Input({formats:[MPEG_TS],source:new BlobSource(blob)});
                            try{
                                const video=await input.getPrimaryVideoTrack(),first=await video.getFirstTimestamp(),sink=new VideoSampleSink(video);
                                const prefix=await source.source.options.read(0,131072),meta=parseTsMetadata(prefix);
                                const track=meta.subtitles.find(t=>t.kind==='dvb'&&t.pid===300&&t.language==='por');
                                if(!track)throw Error('DVB track absent in PMT');
                                const canvas=document.createElement('canvas');canvas.width=720;canvas.height=576;
                                const ctx=canvas.getContext('2d'),alpha=()=>ctx.getImageData(21,30,1,1).data[3];
                                const pipe=new DvbSubtitlePipeline(canvas,track),reader=new CachedSubtitleReader(source.readCached,pipe);
                                const raw=scanVideoPts(prefix.subarray(0,Math.floor(prefix.length/188)*188),0,256);
                                const anchor=matchVideoAnchor(raw,first,0);
                                if(!anchor||anchor.rawVideoPts!==manifest.firstPts)throw Error('Video anchor mismatch');
                                const rows=[];let totalFrames=0;
                                for(const [start,end,times] of [[0,manifest.cues[1].offset+188,[.5,1.5,3.5]],[manifest.cues[2].offset-188*8,manifest.cues[3].offset+188,[15.5,17.5]]]){
                                    await source.source.options.read(start,end);
                                    const calls=source.received.calls,bytes=source.received.bytes;
                                    const epoch=reader.start({...anchor,offset:start});
                                    let p;
                                    do{p=reader.pump(end,epoch);totalFrames+=p.frames;}while(p.status==='budget');
                                    if(p.status!=='caught-up')throw Error('Cache gap in DVB fixture');
                                    for(const target of times){
                                        const sample=await sink.getSample(first+target);
                                        if(!sample)throw Error('Missing decoded frame');
                                        try{
                                            const seconds=sample.timestamp-first,visible=reader.render(seconds,epoch);
                                            rows.push({target,seconds,visible,alpha:alpha()});
                                        }finally{sample.close()}
                                    }
                                    if(source.received.calls!==calls||source.received.bytes!==bytes)throw Error('Subtitle cache caused network I/O');
                                    reader.stop();if(alpha()!==0)throw Error('Overlay not cleared');
                                }
                                return {rows,totalFrames,track};
                            }finally{input.dispose();source.source.options.dispose();}
                        }""",arg=dvb_manifest)
                        self.assertEqual(result['totalFrames'],4)
                        self.assertEqual([r['visible'] for r in result['rows']],[False,True,False,True,False])
                        self.assertEqual([r['alpha'] for r in result['rows']],[0,255,0,255,0])
                        print('WV_TS_DVB_MULTIPLEX '+json.dumps(result),flush=True)
                    with self.subTest(mode='dvb-seek-locator'):
                        index=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_packets','-show_entries','packet=pts,pos','-of','json',str(dvb_path)],timeout=20))['packets']
                        result=page.evaluate("""async ({index,manifest})=>{
                            const {Input,MPEG_TS,BlobSource,VideoSampleSink}=await import('/mediabunny.mjs');
                            const {createTsRangeSource}=await import('/ts_range_source.mjs');
                            const {parseTsMetadata}=await import('/ts_languages.mjs');
                            const {locateCachedDvbStart}=await import('/ts_dvb_seek_locator.mjs');
                            const {DvbSubtitlePipeline}=await import('/dvb_subtitle_pipeline.mjs');
                            const {CachedSubtitleReader}=await import('/ts_subtitle_cache_reader.mjs');
                            class Contract{constructor(options){this.options=options}}
                            const source=createTsRangeSource({CustomSource:Contract},location.origin+'/dvb.ts');
                            const blob=await (await fetch('/dvb.ts')).blob();
                            const input=new Input({formats:[MPEG_TS],source:new BlobSource(blob)});
                            const canvas=document.createElement('canvas');canvas.width=720;canvas.height=576;
                            const alpha=()=>canvas.getContext('2d').getImageData(21,30,1,1).data[3];
                            try{
                                const video=await input.getPrimaryVideoTrack(),first=await video.getFirstTimestamp(),sink=new VideoSampleSink(video);
                                const track=parseTsMetadata(await source.source.options.read(0,131072)).subtitles.find(t=>t.kind==='dvb');
                                const rows=[];
                                for(const target of [15.5,17.5,1.5,3.5,.5]){
                                    const sample=await sink.getSample(first+target);
                                    try{
                                        const stamp=Math.round(sample.timestamp*90000);
                                        const reference=index.find(p=>Math.abs(Number(p.pts)-stamp)<=2);
                                        if(!reference)throw Error('Missing independent video packet reference');
                                        const offset=Number(reference.pos),start=Math.max(0,offset-188*3000),end=Math.min(Math.floor(blob.size/188)*188,offset+188*500);
                                        await source.source.options.read(start,end);
                                        const calls=source.received.calls,bytes=source.received.bytes;
                                        const args={start,end,videoPid:256,videoTimestamp:sample.timestamp,mediaSeconds:sample.timestamp-first,track};
                                        const located=locateCachedDvbStart(source.readCached,args);
                                        let visible=false;
                                        if(located.status==='candidate'){
                                            const reader=new CachedSubtitleReader(source.readCached,new DvbSubtitlePipeline(canvas,track));
                                            const epoch=reader.start(located.anchor);
                                            let p;do{p=reader.pump(located.end,epoch)}while(p.status==='budget');
                                            if(p.status!=='caught-up')throw Error('Unexpected cached range gap');
                                            visible=reader.render(args.mediaSeconds,epoch);
                                            if(located.videoOffset!==offset)throw Error('Wrong decoded video offset');
                                        }else if(located.status!=='no-acquisition')throw Error('Unexpected locator status '+located.status);
                                        rows.push({target,status:located.status,visible,alpha:visible?alpha():0,acquisitionTime:located.acquisitionTime??null});
                                        canvas.getContext('2d').clearRect(0,0,720,576);
                                        if(source.received.calls!==calls||source.received.bytes!==bytes)throw Error('Locator downloaded additional bytes');
                                        if(locateCachedDvbStart(()=>null,args).status!=='cache-miss')throw Error('Missing cache not detected');
                                    }finally{sample.close()}
                                }
                                return {rows};
                            }finally{input.dispose();source.source.options.dispose()}
                        }""",arg={'index':index,'manifest':dvb_manifest})
                        self.assertEqual([r['visible'] for r in result['rows']],[True,False,True,False,False])
                        self.assertEqual([r['alpha'] for r in result['rows']],[255,0,255,0,0])
                        self.assertEqual([r['status'] for r in result['rows']],['candidate','candidate','candidate','candidate','no-acquisition'])
                        print('WV_TS_DVB_SEEK_LOCATOR '+json.dumps(result),flush=True)
                    with self.subTest(mode='dvb-cache-discovery'):
                        result=page.evaluate("""async ()=>{
                            const lib=await import('/mediabunny.mjs');
                            const {createTsRangeSource}=await import('/ts_range_source.mjs');
                            const {parseTsMetadata}=await import('/ts_languages.mjs');
                            const {discoverCachedDvbStart}=await import('/ts_dvb_cache_discovery.mjs');
                            const {DvbSubtitlePipeline}=await import('/dvb_subtitle_pipeline.mjs');
                            const {CachedSubtitleReader}=await import('/ts_subtitle_cache_reader.mjs');
                            class Contract{constructor(options){this.options=options}}
                            const source=createTsRangeSource({CustomSource:Contract},location.origin+'/dvb.ts');
                            const blob=await (await fetch('/dvb.ts')).blob(),input=new lib.Input({formats:[lib.MPEG_TS],source:new lib.BlobSource(blob)});
                            const canvas=document.createElement('canvas');canvas.width=720;canvas.height=576;
                            try{
                                if(source.cachedRanges().length)throw Error('Unexpected initial cache');
                                const prefix=await source.source.options.read(0,131072);
                                const track=parseTsMetadata(prefix).subtitles.find(t=>t.kind==='dvb');
                                const video=await input.getPrimaryVideoTrack(),first=await video.getFirstTimestamp(),sink=new lib.VideoSampleSink(video);
                                const videoPid=video._backing?.elementaryStream?.pid;
                                // Deterministic cache population, independent of subtitle and video byte positions.
                                await source.source.options.read(131072,3*1024*1024);
                                await source.source.options.read(5*1024*1024,5*1024*1024+131072);
                                const ranges=source.cachedRanges();
                                if(ranges.length!==2||ranges[0].start!==0||ranges[0].end!==3*1024*1024||ranges[1].start!==5*1024*1024)throw Error('Cache range merge failed');
                                const calls=source.received.calls,bytes=source.received.bytes,hits=source.received.hits;
                                const rows=[];
                                for(const target of [15.5,17.5,1.5,3.5,.5]){
                                    const sample=await sink.getSample(first+target);
                                    try{
                                        const args={videoPid,videoTimestamp:sample.timestamp,mediaSeconds:sample.timestamp-first,track};
                                        const located=discoverCachedDvbStart(source.readCached,source.cachedRanges,args);
                                        let visible=false;
                                        if(located.status==='candidate'){
                                            const reader=new CachedSubtitleReader(source.readCached,new DvbSubtitlePipeline(canvas,track));
                                            const epoch=reader.start(located.anchor);let p;
                                            do{p=reader.pump(located.end,epoch)}while(p.status==='budget');
                                            if(p.status!=='caught-up')throw Error('Cache gap');
                                            visible=reader.render(args.mediaSeconds,epoch);
                                            reader.stop();
                                        }else if(located.status!=='no-acquisition')throw Error('Unexpected discovery status '+located.status);
                                        rows.push({target,status:located.status,visible});
                                    }finally{sample.close()}
                                }
                                if(source.received.calls!==calls||source.received.bytes!==bytes||source.received.hits!==hits)throw Error('Discovery changed network or cache access metrics');
                                return {rows,ranges};
                            }finally{input.dispose();source.source.options.dispose();if(source.cachedRanges().length)throw Error('Disposed cache retained ranges')}
                        }""")
                        self.assertEqual([r['visible'] for r in result['rows']],[True,False,True,False,False])
                        print('WV_TS_DVB_CACHE_DISCOVERY '+json.dumps(result),flush=True)
                    with self.subTest(mode='teletext-overlay'):
                        result=page.evaluate("""async ()=>{
                            const {drawTeletextOverlay}=await import('/ts_teletext_overlay.mjs');
                            const {decodeTeletextTextPage}=await import('/ts_teletext_text.mjs');
                            const canvas=document.createElement('canvas');canvas.width=800;canvas.height=500;
                            const ctx=canvas.getContext('2d'),pixel=(x,y)=>Array.from(ctx.getImageData(x,y,1,1).data);
                            const codes=Uint8Array.from([3,0x0b,0x0b,65,0x5b,0x0a,0x0a,...Array(33).fill(32)]);
                            const page=decodeTeletextTextPage({pts90k:90000,nationalOption:5,rows:[{row:22,codes}]});
                            let cases=0;const check=x=>{if(!x)throw Error('Teletext overlay '+cases);cases++};
                            drawTeletextOverlay(canvas,page);
                            check(pixel(0,0)[3]===0);
                            check(pixel(60,420).join(',')==='0,0,0,255');
                            const data=ctx.getImageData(60,420,40,20).data;
                            check(Array.from({length:data.length/4},(_,i)=>i*4).some(i=>data[i]>150&&data[i+1]>150&&data[i+2]<50&&data[i+3]>0));
                            drawTeletextOverlay(canvas,page,{x:100,y:50,width:600,height:400});
                            check(pixel(60,420)[3]===0&&pixel(146,386)[3]===255);
                            const cell={col:10,text:'A',fg:7,bg:1,height:2};
                            drawTeletextOverlay(canvas,{rows:[{row:10,cells:[cell]}]});
                            check(pixel(200,180).join(',')==='255,0,0,255'&&pixel(200,219).join(',')==='255,0,0,255');
                            drawTeletextOverlay(canvas,null);check(pixel(200,180)[3]===0);
                            drawTeletextOverlay(canvas,page);let rejected=false;
                            try{drawTeletextOverlay(canvas,{rows:[{row:22,cells:[{...cell,col:40}]}]})}catch{rejected=true}
                            check(rejected&&pixel(60,420)[3]===0);
                            return {cases};
                        }""")
                        self.assertEqual(result['cases'],7)
                        print('WV_TS_TELETEXT_OVERLAY '+json.dumps(result),flush=True)
                    with self.subTest(mode='teletext-text-cells'):
                        result=page.evaluate("""async ()=>{
                            const {latinG0,decodeTeletextRow,decodeTeletextTextPage}=await import('/ts_teletext_text.mjs');
                            let cases=0;const check=x=>{if(!x)throw Error('Text case '+cases);cases++};
                            const row=(...codes)=>Uint8Array.from([...codes,...Array(40-codes.length).fill(32)]);
                            check(latinG0(0x23,5)==='ç'&&latinG0(0x5b,5)==='á'&&latinG0(0x5c,5)==='é');
                            check(latinG0(0x5c,4)==='Ö'&&latinG0(0x23,1)==='é');
                            check(latinG0(0x24,0)==='
                        result=page.evaluate("""async ()=>{
                            const {TeletextPageAssembler}=await import('/ts_teletext_pages.mjs');
                            const {reverseTeletextByte}=await import('/ts_teletext_units.mjs');
                            const ham=[0x15,0x02,0x49,0x5e,0x64,0x73,0x38,0x2f,0xd0,0xc7,0x8c,0x9b,0xa1,0xb6,0xfd,0xea];
                            const parity=n=>{let bits=0;for(let i=0;i<7;i++)bits+=(n>>i)&1;return n|(bits%2?0:128)};
                            const unit=(mag,row,data,id=3)=>{const addr=(mag%8)|(row<<3);return [id,44,0xe7,0xe4,...[ham[addr&15],ham[addr>>4],...data].map(reverseTeletextByte)]};
                            const header=(mag,page,{erase=true,subtitle=true,serial=false,inhibit=false,national=0,subcode=0}={})=>unit(mag,0,[page&15,page>>4,subcode&15,(subcode>>4&7)|(erase?8:0),subcode>>7&15,(subcode>>11&3)|(subtitle?8:0),inhibit?8:0,national*2+(serial?1:0)].map(n=>ham[n]).concat(Array(32).fill(0x20)));
                            const row=(mag,num,str,damage=false)=>{const data=Array.from(str.padEnd(40,' '),x=>parity(x.charCodeAt(0)));if(damage)data[0]^=128;return unit(mag,num,data)};
                            const service={kind:'teletext',magazine:8,page:0x88},a=new TeletextPageAssembler(service);
                            const push=(pts,...units)=>a.push(Uint8Array.from([0x10,...units.flat()]),pts);
                            let cases=0;const check=x=>{if(!x)throw Error('Page case '+cases);cases++};
                            check(push(90000,header(8,0x88),row(8,22,'OLA')).length===0);
                            check(push(100000,header(1,0x00),row(1,22,'WRONG')).length===0);
                            let out=push(180000,header(8,0x88,{erase:false}),row(8,23,'MUNDO'));
                            check(out.length===1&&out[0].pts90k===90000&&out[0].rows[0].row===22);
                            check(String.fromCharCode(...out[0].rows[0].codes).trim()==='OLA');
                            let previous=out[0];
                            out=push(270000,header(8,0x88));
                            check(out.length===1&&out[0].rows.length===2&&previous.rows.length===1);
                            out=push(360000,header(8,0x99,{subtitle:false}));
                            check(out.length===1&&out[0].rows.length===0);
                            check(push(400000,row(8,22,'WRONG'),header(8,0x88,{erase:false}),row(8,22,'NO')).length===0&&a.finish()===null);
                            push(450000,header(8,0x88,{serial:true,national:4,subcode:123}),row(8,22,'SERIAL'));
                            out=push(500000,header(1,0x00));
                            check(out.length===1&&out[0].nationalOption===4&&out[0].subcode===123);
                            push(550000,header(8,0x88),row(8,22,'DAMAGED',true));
                            check(a.finish()===null);
                            push(600000,header(8,0x88,{inhibit:true}),row(8,22,'HIDDEN'));
                            check(a.finish()===null);
                            push(650000,header(8,0x88),row(8,22,'RESET'));a.reset();
                            check(a.finish()===null);
                            return {cases};
                        }""")
                        self.assertEqual(result['cases'],11)
                        print('WV_TS_TELETEXT_PAGES '+json.dumps(result),flush=True)
                    with self.subTest(mode='teletext-units'):
                        result=page.evaluate("""async ()=>{
                            const {parseTeletextUnits,decodeHamming84,reverseTeletextByte,decodeTeletextParity}=await import('/ts_teletext_units.mjs');
                            let cases=0;const check=x=>{if(!x)throw Error('Teletext case '+cases);cases++};
                            const codes=[0x15,0x02,0x49,0x5e,0x64,0x73,0x38,0x2f,0xd0,0xc7,0x8c,0x9b,0xa1,0xb6,0xfd,0xea];
                            for(let i=0;i<16;i++){
                                check(decodeHamming84(codes[i]).value===i&&!decodeHamming84(codes[i]).corrected);
                                for(let bit=0;bit<8;bit++)check(decodeHamming84(codes[i]^(1<<bit)).value===i&&decodeHamming84(codes[i]^(1<<bit)).corrected);
                                for(let x=0;x<8;x++)for(let y=x+1;y<8;y++)check(decodeHamming84(codes[i]^(1<<x)^(1<<y))===null);
                            }
                            for(let i=0;i<256;i++)check(reverseTeletextByte(reverseTeletextByte(i))===i);
                            check(decodeTeletextParity(0xc1)===65);check(decodeTeletextParity(0x41)===null);
                            const unit=(id,mag,row,damage=0)=>{const address=(mag%8)|(row<<3),data=[codes[address&15]^damage,codes[address>>4],...Array(40).fill(0x20)];return [id,44,0xe7,0xe4,...data.map(reverseTeletextByte)]};
                            let r=parseTeletextUnits(Uint8Array.from([0x10,...unit(3,8,23),...unit(2,1,0,1),255,2,255,255,...unit(3,2,1,3)]));
                            check(r.packets.length===2&&r.rejected===1);
                            check(r.packets[0].magazine===8&&r.packets[0].row===23&&r.packets[0].subtitle&&r.packets[0].line===7&&r.packets[0].firstField);
                            check(r.packets[1].magazine===1&&r.packets[1].row===0&&!r.packets[1].subtitle&&r.packets[1].correctedAddress);
                            check(r.packets[0].data.length===40&&r.packets[0].data[0]===0x20);
                            const malformed=unit(3,1,0);malformed[3]=0;check(parseTeletextUnits(Uint8Array.from([0x10,...malformed])).rejected===1);
                            for(const input of [[0x20],[0x10,3],[0x10,3,44,0]]){let rejected=false;try{parseTeletextUnits(Uint8Array.from(input))}catch{rejected=true}check(rejected)}
                            return {cases};
                        }""")
                        self.assertEqual(result['cases'],858)
                        print('WV_TS_TELETEXT_UNITS '+json.dumps(result),flush=True)
                    with self.subTest(mode='subtitle-menu-binding'):
                        result=page.evaluate("""async ()=>{
                            const {bindSubtitleMenu}=await import('/ts_subtitle_menu.mjs');
                            const {SubtitlePreferences}=await import('/ts_subtitle_preferences.mjs');
                            const {AutomaticDvbObserver}=await import('/ts_dvb_auto_observer.mjs');
                            const canvas=document.createElement('canvas');canvas.width=16;canvas.height=16;
                            const tracks=[{kind:'dvb',pid:300,compositionPage:1,ancillaryPage:1,language:'por'},{kind:'teletext',pid:301,language:'eng'}];
                            const map=new Map(),storage={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};
                            const a={device:'tv',profile:'principal'},b={device:'tv',profile:'outro'};
                            let active=a,cases=0;const check=x=>{if(!x)throw Error('Menu assertion '+cases);cases++};
                            const pref=new SubtitlePreferences(storage,s=>s===active),observer=new AutomaticDvbObserver(canvas,t=>pref.choose(active,t));
                            const start=epoch=>observer.start({epoch,tracks,videoPid:256,packetStride:188,readCached:()=>null,cachedRanges:()=>[]});
                            start(1);
                            const menu=bindSubtitleMenu({observer,preferences:pref,scope:a,isCurrent:()=>active===a});
                            check(menu.rows(tracks)[0].selected);
                            check(!menu.rows(tracks)[1].disabled&&menu.rows(tracks)[2].disabled);
                            check(menu.select(0,1).saved&&observer.selected===0);
                            check(menu.rows(tracks)[1].selected&&!menu.rows(tracks)[0].selected);
                            check(!menu.select(1,1).accepted&&observer.selected===0);
                            check(!menu.select(null,0).accepted);
                            check(menu.select(null,1).saved&&observer.selected===null);
                            check(menu.select(0,1).accepted);
                            active=b;start(2);
                            check(observer.selected===null&&menu.rows(tracks).length===0&&!menu.select(0,2).accepted);
                            const other=bindSubtitleMenu({observer,preferences:pref,scope:b,isCurrent:()=>active===b});
                            check(other.select(null,2).saved);
                            active=a;start(3);check(observer.selected===0);
                            active=b;start(4);check(observer.selected===null);
                            observer.stop();check(other.rows(tracks).length===0);
                            return {cases};
                        }""")
                        self.assertEqual(result['cases'],13)
                        print('WV_TS_SUBTITLE_MENU '+json.dumps(result),flush=True)
                    with self.subTest(mode='subtitle-profile-preferences'):
                        result=page.evaluate("""async ()=>{
                            const {SubtitlePreferences}=await import('/ts_subtitle_preferences.mjs');
                            function prefsTest(Prefs){
 const map=new Map(),storage={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};
 const a={device:'dev:1',profile:'principal',serial:1},b={device:'dev:1',profile:'outro',serial:2},c={device:'dev:2',profile:'principal',serial:3};
 let active=a,cases=0;const check=x=>{if(!x)throw Error('Preference '+cases);cases++};
 const p=new Prefs(storage,s=>s===active),por={kind:'dvb',language:'por',pid:300},eng={kind:'dvb',language:'eng',pid:301};
 check(p.read(a)===null);
 check(p.write(a,por)&&p.choose(a,[por,eng])===por);
 check(p.choose(a,[eng])===null);
 check(p.choose(a,[por,{...por,pid:500}])===null);
 check(!p.write(b,eng));
 active=b;check(p.read(b)===null&&p.write(b,eng)&&p.choose(b,[por,eng])===eng);
 active=c;check(p.read(c)===null&&p.write(c,null)&&p.read(c).mode==='off');
 active=a;check(p.choose(a,[{...por,pid:999}]).pid===999);
 check(p.write(a,null)&&p.choose(a,[por])===null);
 check(!p.write(a,{kind:'teletext',language:'por'}));
 check(!p.write(a,{kind:'dvb',language:'und'}));
 active=b;check(p.choose(b,[eng])===eng);
 map.set(p.key(b),'{bad');check(p.read(b)===null);
 const broken=new Prefs({getItem(){throw Error()},setItem(){throw Error()}},()=>true);check(broken.read(b)===null&&!broken.write(b,eng));
 return {cases};
}
                            return prefsTest(SubtitlePreferences);
                        }""")
                        print('WV_TS_SUBTITLE_PREFS '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],14)
                    with self.subTest(mode='dvb-paused-clock-rounding'):
                        result=page.evaluate("""async ()=>{
                            const {AutomaticDvbObserver}=await import('/ts_dvb_auto_observer.mjs');
                            const canvas=document.createElement('canvas');canvas.width=16;canvas.height=16;
                            const observer=new AutomaticDvbObserver(canvas,()=>null);
                            const track={kind:'dvb',pid:300,language:'por'};
                            observer.start({epoch:1,tracks:[track],packetStride:188,videoPid:256,readCached:()=>null,cachedRanges:()=>[]});
                            observer.select(0,1);observer.frame({epoch:1,mediaSeconds:1.5000000000000002,videoTimestamp:3});
                            const s=observer.session;s.anchorTime=1.5000000000000002;s.end=188*200;s.readerEpoch=7;s.lastProbe=performance.now();
                            const rendered=[];
                            observer.reader={session:{offset:0},pump:()=>({status:'caught-up',frames:0}),render:(t,e)=>rendered.push([t,e]),stop:()=>{}};
                            observer.clock({epoch:1,mediaSeconds:1.499,paused:true});
                            const rejectedEarly=rendered.length===0;
                            observer.clock({epoch:1,mediaSeconds:1.5,paused:true});
                            const acceptedEqual=rendered.length===1&&rendered[0][0]===s.anchorTime&&rendered[0][1]===7;
                            observer.stop();
                            return {rejectedEarly,acceptedEqual};
                        }""")
                        self.assertTrue(result['rejectedEarly'] and result['acceptedEqual'])
                        print('WV_TS_DVB_CLOCK_ROUNDING '+json.dumps(result),flush=True)
                    with self.subTest(mode='dvb-initial-replay-atomic'):
                        result=page.evaluate("""async ()=>{
                            const {AutomaticDvbObserver}=await import('/ts_dvb_auto_observer.mjs');
                            const canvas=document.createElement('canvas');canvas.width=16;canvas.height=16;
                            const observer=new AutomaticDvbObserver(canvas,()=>null);
                            observer.start({epoch:1,tracks:[{kind:'dvb',pid:300,language:'por'}],packetStride:188,videoPid:256,readCached:()=>null,cachedRanges:()=>[]});
                            observer.select(0,1);observer.frame({epoch:1,mediaSeconds:3.5,videoTimestamp:5});
                            const s=observer.session;s.anchorTime=3.5;s.end=188*200;s.readerEpoch=7;s.lastProbe=performance.now();s.initializing=true;
                            observer.status='reconstructing';
                            let calls=0,renders=0;
                            observer.reader={session:{offset:0},pump:()=>({status:++calls===1?'budget':'caught-up',frames:1}),render:()=>{renders++},stop:()=>{}};
                            observer.clock({epoch:1,mediaSeconds:3.5,paused:true});
                            const intermediateHidden=renders===0&&observer.status==='reconstructing';
                            observer.clock({epoch:1,mediaSeconds:3.5,paused:true});
                            const readyAfterReplay=renders===1&&observer.status==='ready'&&!s.initializing;
                            observer.stop();
                            return {intermediateHidden,readyAfterReplay};
                        }""")
                        self.assertTrue(result['intermediateHidden'] and result['readyAfterReplay'])
                        print('WV_TS_DVB_ATOMIC_REPLAY '+json.dumps(result),flush=True)
                    with self.subTest(mode='automatic-continuous-dvb'):
                        result=page.evaluate("""async ()=>{
                            const lib=await import('/mediabunny.mjs');
                            const {TsTransport}=await import('/ts_transport.mjs');
                            const {createTsRangeSource}=await import('/ts_range_source.mjs');
                            const {AutomaticDvbObserver}=await import('/ts_dvb_auto_observer.mjs');
                            const video=document.createElement('canvas'),overlay=document.createElement('canvas');
                            video.width=160;video.height=90;overlay.width=720;overlay.height=576;
                            const alpha=()=>overlay.getContext('2d').getImageData(21,30,1,1).data[3];
                            const audio=new AudioContext(),mute=audio.createGain();mute.gain.value=0;mute.connect(audio.destination);
                            let source=null;
                            const observer=new AutomaticDvbObserver(overlay,tracks=>tracks.find(t=>t.kind==='dvb'&&t.language==='por'));
                            const clock=observer.clock.bind(observer);
                            observer.clock=c=>{
                                const calls=source.received.calls,bytes=source.received.bytes;
                                clock(c);
                                if(calls!==source.received.calls||bytes!==source.received.bytes)throw Error('Subtitle generated network I/O');
                            };
                            const engine=new TsTransport(lib,video,audio,mute,(lib,url,opts)=>(source=createTsRangeSource(lib,url,opts)),null,observer);
                            const sleep=ms=>new Promise(r=>setTimeout(r,ms));
                            async function until(fn){const deadline=performance.now()+12000;while(!fn()){if(engine.error||engine.subtitleErrors||performance.now()>deadline)throw Error('Automatic DVB deadline: '+JSON.stringify({status:observer.status,time:engine.currentTime,confirmed:engine.confirmedPosition,anchor:observer.session?.anchorTime,latest:observer.session?.latest?.mediaSeconds,alpha:alpha(),metrics:observer.metrics,subtitleErrors:engine.subtitleErrors}));await sleep(20)}}
                            try{
                                await engine.open(location.origin+'/dvb.ts');await engine.play();
                                await until(()=>engine.confirmedPosition>=1.4&&alpha()===255);
                                await engine.pause();const paused=engine.currentTime;await sleep(300);
                                const held=alpha()===255&&Math.abs(engine.currentTime-paused)<.05;
                                const originalSession=engine.session,originalEpoch=originalSession.epoch;
                                const index=observer.selected;
                                const rejected=!observer.select(-1,originalEpoch)&&!observer.select(index,originalEpoch-1);
                                const off=observer.select(null,originalEpoch)&&observer.selected===null&&alpha()===0;
                                await sleep(200);
                                const stayedOff=alpha()===0;
                                const reenabled=observer.select(index,originalEpoch);
                                await until(()=>alpha()===255);
                                const sameSession=engine.session===originalSession&&Math.abs(engine.currentTime-paused)<.05;
                                await engine.seek(15.5);
                                await until(()=>engine.confirmedPosition>=15.4&&alpha()===255);
                                const forward=alpha()===255;
                                await engine.seek(3.5);
                                await until(()=>engine.confirmedPosition>=3.4&&observer.status==='ready');
                                const cleared=alpha()===0;
                                await engine.seek(1.5);
                                await until(()=>engine.confirmedPosition>=1.4&&alpha()===255);
                                const backward=alpha()===255;
                                const errors=engine.subtitleErrors,metrics={...observer.metrics};
                                await engine.close();
                                return {held,forward,cleared,backward,closed:alpha()===0,errors,metrics,rejected,off,stayedOff,reenabled,sameSession};
                            }finally{await engine.close()}
                        }""")
                        print('WV_TS_DVB_AUTO_CONTINUOUS '+json.dumps(result),flush=True)
                        for key in ('held','forward','cleared','backward','closed','rejected','off','stayedOff','reenabled','sameSession'):
                            self.assertTrue(result[key],f'Automatic DVB failed: {key}; {result}')
                        self.assertEqual(result['errors'],0)
                        self.assertGreaterEqual(result['metrics']['acquisitions'],4)
                    with self.subTest(mode='continuous-dvb-observer'):
                        result=page.evaluate("""async manifest=>{
                            const library=await import('/mediabunny.mjs');
                            const {TsTransport}=await import('/ts_transport.mjs');
                            const {createTsRangeSource}=await import('/ts_range_source.mjs');
                            const {scanVideoPts,matchVideoAnchor}=await import('/ts_video_pts.mjs');
                            const {DvbSubtitlePipeline}=await import('/dvb_subtitle_pipeline.mjs');
                            const {CachedSubtitleReader}=await import('/ts_subtitle_cache_reader.mjs');
                            const video=document.createElement('canvas'),overlay=document.createElement('canvas');
                            video.width=160;video.height=90;overlay.width=720;overlay.height=576;
                            const alpha=()=>overlay.getContext('2d').getImageData(21,30,1,1).data[3];
                            const audio=new AudioContext(),mute=audio.createGain();mute.gain.value=0;mute.connect(audio.destination);
                            let reader=null,epoch=null,boundary=0,sessionEpoch=null,starts=0,stops=0,frames=0,source=null;
                            const observer={
                                start(s){
                                    starts++;sessionEpoch=s.epoch;
                                    const track=s.tracks.find(t=>t.kind==='dvb'&&t.pid===300);
                                    if(!track||s.videoPid!==256||s.packetStride!==188||!s.readCached)throw Error('Missing observer metadata');
                                    const prefix=s.readCached(0,188*600);
                                    if(!prefix)throw Error('Missing verified prefix');
                                    const raw=scanVideoPts(prefix,0,s.videoPid),anchor=matchVideoAnchor(raw,s.first,0);
                                    if(!anchor||anchor.rawVideoPts!==manifest.firstPts)throw Error('Invalid observer anchor');
                                    reader=new CachedSubtitleReader(s.readCached,new DvbSubtitlePipeline(overlay,track));
                                    // Fixture-known restart offsets only: no production seek locator is implied.
                                    const later=s.target>=14;
                                    const offset=later?manifest.cues[2].offset-188*8:0;
                                    boundary=manifest.cues[later?3:1].offset+188;
                                    epoch=reader.start({...anchor,offset});
                                },
                                frame(f){if(f.epoch!==sessionEpoch||!Number.isFinite(f.videoTimestamp))throw Error('Stale video frame');frames++;},
                                clock(c){
                                    if(c.epoch!==sessionEpoch||!reader)return;
                                    const calls=source.received.calls,bytes=source.received.bytes;
                                    reader.pump(boundary,epoch);
                                    reader.render(c.mediaSeconds,epoch);
                                    if(calls!==source.received.calls||bytes!==source.received.bytes)throw Error('Observer initiated extra network reads');
                                },
                                stop(){stops++;if(reader)reader.stop();reader=null;epoch=null;}
                            };
                            const engine=new TsTransport(library,video,audio,mute,(lib,url,opts)=>(source=createTsRangeSource(lib,url,opts)),null,observer);
                            const sleep=ms=>new Promise(r=>setTimeout(r,ms));
                            async function until(fn){const deadline=performance.now()+10000;while(!fn()){if(engine.error||engine.subtitleErrors||performance.now()>deadline)throw Error('Continuous subtitle deadline');await sleep(20)}}
                            try{
                                await engine.open(location.origin+'/dvb.ts');await engine.play();
                                await until(()=>engine.confirmedPosition>=1.4&&alpha()===255);
                                await engine.pause();const paused=engine.currentTime;
                                await sleep(250);
                                const held=alpha()===255&&Math.abs(engine.currentTime-paused)<.05;
                                await engine.play();await until(()=>engine.confirmedPosition>=3.2&&alpha()===0);
                                await engine.pause();await engine.seek(15.5);
                                await until(()=>engine.confirmedPosition>=15.4&&alpha()===255);
                                const afterSeek=alpha()===255;
                                await engine.play();await until(()=>engine.confirmedPosition>=17.2&&alpha()===0);
                                const errors=engine.subtitleErrors;
                                await engine.close();
                                return {held,afterSeek,cleared:alpha()===0,starts,stops,frames,errors};
                            }finally{await engine.close();}
                        }""",arg=dvb_manifest)
                        self.assertTrue(result['held'] and result['afterSeek'] and result['cleared'])
                        self.assertEqual(result['errors'],0)
                        self.assertGreaterEqual(result['starts'],2)
                        self.assertGreaterEqual(result['stops'],2)
                        self.assertGreater(result['frames'],20)
                        print('WV_TS_DVB_CONTINUOUS '+json.dumps(result),flush=True)
                    with self.subTest(mode='subtitle-cache-cursor'):
                        result=page.evaluate("""async ()=>{
                            const {CachedSubtitleReader}=await import('/ts_subtitle_cache_reader.mjs');
                            function readerSelfTest(Reader){
 let cases=0;const check=x=>{if(!x)throw Error('Cache cursor '+cases);cases++;};
 let generation=0,available=3*188,feeds=[],clears=0;
 const p={start(){return ++generation},reset(){generation++;clears++},feed(bytes,offset,epoch){feeds.push(offset);return {accepted:epoch===generation,frames:bytes.length/188}},render(t,e){return e===generation}};
 const reader=new Reader((a,b)=>b<=available?new Uint8Array(b-a):null,p,{packetsPerRead:4,maxPacketsPerPump:2});
 let e=reader.start({offset:0,rawVideoPts:0,mediaSeconds:0});
 let r=reader.pump(5*188,e);check(r.status==='budget'&&r.packets===2&&r.offset===376);
 r=reader.pump(5*188,e);check(r.status==='cache-miss'&&r.packets===1&&r.offset===564);
 r=reader.pump(5*188,e);check(r.status==='cache-miss'&&r.packets===0&&r.offset===564);
 available=5*188;r=reader.pump(5*188,e);check(r.status==='caught-up'&&r.packets===2&&r.offset===940);
 check(JSON.stringify(feeds)===JSON.stringify([0,376,564]));
 check(reader.render(1,e));
 const e2=reader.start({offset:188,rawVideoPts:90000,mediaSeconds:1});
 check(reader.pump(940,e).status==='stale'&&!reader.render(1,e));
 check(reader.pump(188,e2).status==='caught-up');
 reader.stop();check(clears===1&&reader.pump(940,e2).status==='stale');
 let bad=false;try{reader.start({offset:1,rawVideoPts:0,mediaSeconds:0})}catch{bad=true}check(bad);
 return {cases};
}
                            return readerSelfTest(CachedSubtitleReader);
                        }""")
                        print('WV_TS_SUBTITLE_CURSOR '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],10)
                    with self.subTest(mode='subtitle-cache-only'):
                        result=page.evaluate("""async ()=>{
                            const {createTsRangeSource}=await import('/ts_range_source.mjs');
                            class Contract {constructor(options){this.options=options}}
                            const c=createTsRangeSource({CustomSource:Contract},location.origin+'/bounded.ts',{blockSize:32768});
                            let cases=0;const check=x=>{if(!x)throw Error('Cache assertion '+cases);cases++};
                            try{
                                check(c.readCached(0,188)===null&&c.received.calls===0);
                                await c.source.options.getSize();
                                const original=await c.source.options.read(32700,33000);
                                const calls=c.received.calls,bytes=c.received.bytes,hits=c.received.hits;
                                const actual=c.readCached(32700,33000);
                                check(actual.length===300&&actual.every((v,i)=>v===original[i]));
                                actual.fill(0);
                                check(c.readCached(32700,33000).every((v,i)=>v===original[i]));
                                check(c.readCached(65500,65700)===null);
                                check(c.received.calls===calls&&c.received.bytes===bytes&&c.received.hits===hits);
                                let rejected=false;try{c.readCached(1,1048578)}catch{rejected=true}check(rejected);
                                rejected=false;try{c.readCached(-1,188)}catch{rejected=true}check(rejected);
                            }finally{c.source.options.dispose()}
                            check(c.readCached(32700,33000)===null);
                            return {cases};
                        }""")
                        print('WV_TS_SUBTITLE_CACHE '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],8)
                    with self.subTest(mode='range-source-integrity'):
                        result=page.evaluate("""async ()=>{
                            const {createTsRangeSource}=await import('/ts_range_source.mjs');
                            // Exercise the exact source callbacks over real HTTP;
                            // the wrapper only exposes the library's source contract.
                            class Contract {constructor(options){this.options=options}}
                            const changed=createTsRangeSource({CustomSource:Contract},location.origin+'/etag.ts');
                            let changedRejected=false;
                            try{await changed.source.options.getSize();await changed.source.options.read(0,128)}
                            catch(e){changedRejected=String(e.message).includes('source changed')}
                            finally{changed.source.options.dispose()}
                            const stalled=createTsRangeSource({CustomSource:Contract},location.origin+'/stalled.ts');
                            const start=performance.now();let timedOut=false;
                            try{await stalled.source.options.getSize()}catch(e){timedOut=e.name==='AbortError'}
                            finally{stalled.source.options.dispose()}
                            return {changedRejected,timedOut,elapsedMs:Math.round(performance.now()-start)};
                        }""")
                        print('WV_TS_RANGE_INTEGRITY '+json.dumps(result),flush=True)
                        self.assertTrue(result['changedRejected'])
                        self.assertTrue(result['timedOut'])
                        self.assertGreaterEqual(result['elapsedMs'],7500)
                        self.assertLess(result['elapsedMs'],10000)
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
                    with self.subTest(mode='active-playback-transport-loss'):
                        result=page.evaluate("()=>Promise.race([("+ACTIVE_RECOVERY_SCRIPT+")(),new Promise((_,reject)=>setTimeout(()=>reject(Error('Active TS recovery test timeout')),100000))])")
                        print('WV_TS_ACTIVE_RECOVERY '+json.dumps({**result,'blockedRequests':fault['activeBlocked']}),flush=True)
                        self.assertGreater(fault['activeBlocked'],0)
                        self.assertGreaterEqual(result['checkpoint'],result['before'])
                        self.assertGreaterEqual(result['resumed'],result['checkpoint']+.5)
                        self.assertLess(result['resumed'],result['checkpoint']+2)
                        self.assertGreater(result['framesAfterOutage'],0)
                        self.assertEqual(result['attempts'],1)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()


if __name__=='__main__':unittest.main(verbosity=2)
&&latinG0(127,0)==='■');
                            const r=decodeTeletextRow(row(65,3,0x0b,0x0b,79,0x5b,0x0a,0x0a,90),5);
                            check(r.filter(c=>c.text!==' ').map(c=>c.text).join('')==='Oá');
                            check(r.filter(c=>c.text!==' ').every(c=>c.fg===3&&c.bg===0));
                            check(decodeTeletextRow(row(0x0b,65),0).length===0);
                            const c=decodeTeletextRow(row(0x0b,0x0b,0x18,65,2,66,0x1d,67),0);
                            check(c.find(x=>x.col===3).text===' '&&c.find(x=>x.col===5).text==='B'&&c.find(x=>x.col===7).bg===2);
                            const d=decodeTeletextRow(row(0x0d,0x0b,0x0b,65,0x0c,66),0);
                            check(d.find(x=>x.text==='A').height===2&&d.find(x=>x.text==='B').height===1);
                            const p=decodeTeletextTextPage({pts90k:90000,nationalOption:0,rows:[{row:20,codes:row(0x0d,0x0b,0x0b,65)},{row:21,codes:row(0x0b,0x0b,66)},{row:22,codes:row(0x0b,0x0b,67)}]});
                            check(p.pts90k===90000&&p.rows.map(x=>x.row).join(',')==='20,22');
                            check(decodeTeletextTextPage({pts90k:0,nationalOption:0,rows:[]}).rows.length===0);
                            for(const bad of [row(0x0b,0x0b,0x11,65),row(0x0b,0x0b,0x1b,65),row(0x0b,0x0b,0x0e,65)]){let rejected=false;try{decodeTeletextRow(bad,0)}catch{rejected=true}check(rejected)}
                            let reserved=false;try{latinG0(65,7)}catch{reserved=true}check(reserved);
                            return {cases};
                        }""")
                        self.assertEqual(result['cases'],14)
                        print('WV_TS_TELETEXT_TEXT '+json.dumps(result),flush=True)
                    with self.subTest(mode='teletext-page-assembly'):
                        result=page.evaluate("""async ()=>{
                            const {TeletextPageAssembler}=await import('/ts_teletext_pages.mjs');
                            const {reverseTeletextByte}=await import('/ts_teletext_units.mjs');
                            const ham=[0x15,0x02,0x49,0x5e,0x64,0x73,0x38,0x2f,0xd0,0xc7,0x8c,0x9b,0xa1,0xb6,0xfd,0xea];
                            const parity=n=>{let bits=0;for(let i=0;i<7;i++)bits+=(n>>i)&1;return n|(bits%2?0:128)};
                            const unit=(mag,row,data,id=3)=>{const addr=(mag%8)|(row<<3);return [id,44,0xe7,0xe4,...[ham[addr&15],ham[addr>>4],...data].map(reverseTeletextByte)]};
                            const header=(mag,page,{erase=true,subtitle=true,serial=false,inhibit=false,national=0,subcode=0}={})=>unit(mag,0,[page&15,page>>4,subcode&15,(subcode>>4&7)|(erase?8:0),subcode>>7&15,(subcode>>11&3)|(subtitle?8:0),inhibit?8:0,national*2+(serial?1:0)].map(n=>ham[n]).concat(Array(32).fill(0x20)));
                            const row=(mag,num,str,damage=false)=>{const data=Array.from(str.padEnd(40,' '),x=>parity(x.charCodeAt(0)));if(damage)data[0]^=128;return unit(mag,num,data)};
                            const service={kind:'teletext',magazine:8,page:0x88},a=new TeletextPageAssembler(service);
                            const push=(pts,...units)=>a.push(Uint8Array.from([0x10,...units.flat()]),pts);
                            let cases=0;const check=x=>{if(!x)throw Error('Page case '+cases);cases++};
                            check(push(90000,header(8,0x88),row(8,22,'OLA')).length===0);
                            check(push(100000,header(1,0x00),row(1,22,'WRONG')).length===0);
                            let out=push(180000,header(8,0x88,{erase:false}),row(8,23,'MUNDO'));
                            check(out.length===1&&out[0].pts90k===90000&&out[0].rows[0].row===22);
                            check(String.fromCharCode(...out[0].rows[0].codes).trim()==='OLA');
                            let previous=out[0];
                            out=push(270000,header(8,0x88));
                            check(out.length===1&&out[0].rows.length===2&&previous.rows.length===1);
                            out=push(360000,header(8,0x99,{subtitle:false}));
                            check(out.length===1&&out[0].rows.length===0);
                            check(push(400000,row(8,22,'WRONG'),header(8,0x88,{erase:false}),row(8,22,'NO')).length===0&&a.finish()===null);
                            push(450000,header(8,0x88,{serial:true,national:4,subcode:123}),row(8,22,'SERIAL'));
                            out=push(500000,header(1,0x00));
                            check(out.length===1&&out[0].nationalOption===4&&out[0].subcode===123);
                            push(550000,header(8,0x88),row(8,22,'DAMAGED',true));
                            check(a.finish()===null);
                            push(600000,header(8,0x88,{inhibit:true}),row(8,22,'HIDDEN'));
                            check(a.finish()===null);
                            push(650000,header(8,0x88),row(8,22,'RESET'));a.reset();
                            check(a.finish()===null);
                            return {cases};
                        }""")
                        self.assertEqual(result['cases'],11)
                        print('WV_TS_TELETEXT_PAGES '+json.dumps(result),flush=True)
                    with self.subTest(mode='teletext-units'):
                        result=page.evaluate("""async ()=>{
                            const {parseTeletextUnits,decodeHamming84,reverseTeletextByte,decodeTeletextParity}=await import('/ts_teletext_units.mjs');
                            let cases=0;const check=x=>{if(!x)throw Error('Teletext case '+cases);cases++};
                            const codes=[0x15,0x02,0x49,0x5e,0x64,0x73,0x38,0x2f,0xd0,0xc7,0x8c,0x9b,0xa1,0xb6,0xfd,0xea];
                            for(let i=0;i<16;i++){
                                check(decodeHamming84(codes[i]).value===i&&!decodeHamming84(codes[i]).corrected);
                                for(let bit=0;bit<8;bit++)check(decodeHamming84(codes[i]^(1<<bit)).value===i&&decodeHamming84(codes[i]^(1<<bit)).corrected);
                                for(let x=0;x<8;x++)for(let y=x+1;y<8;y++)check(decodeHamming84(codes[i]^(1<<x)^(1<<y))===null);
                            }
                            for(let i=0;i<256;i++)check(reverseTeletextByte(reverseTeletextByte(i))===i);
                            check(decodeTeletextParity(0xc1)===65);check(decodeTeletextParity(0x41)===null);
                            const unit=(id,mag,row,damage=0)=>{const address=(mag%8)|(row<<3),data=[codes[address&15]^damage,codes[address>>4],...Array(40).fill(0x20)];return [id,44,0xe7,0xe4,...data.map(reverseTeletextByte)]};
                            let r=parseTeletextUnits(Uint8Array.from([0x10,...unit(3,8,23),...unit(2,1,0,1),255,2,255,255,...unit(3,2,1,3)]));
                            check(r.packets.length===2&&r.rejected===1);
                            check(r.packets[0].magazine===8&&r.packets[0].row===23&&r.packets[0].subtitle&&r.packets[0].line===7&&r.packets[0].firstField);
                            check(r.packets[1].magazine===1&&r.packets[1].row===0&&!r.packets[1].subtitle&&r.packets[1].correctedAddress);
                            check(r.packets[0].data.length===40&&r.packets[0].data[0]===0x20);
                            const malformed=unit(3,1,0);malformed[3]=0;check(parseTeletextUnits(Uint8Array.from([0x10,...malformed])).rejected===1);
                            for(const input of [[0x20],[0x10,3],[0x10,3,44,0]]){let rejected=false;try{parseTeletextUnits(Uint8Array.from(input))}catch{rejected=true}check(rejected)}
                            return {cases};
                        }""")
                        self.assertEqual(result['cases'],858)
                        print('WV_TS_TELETEXT_UNITS '+json.dumps(result),flush=True)
                    with self.subTest(mode='subtitle-menu-binding'):
                        result=page.evaluate("""async ()=>{
                            const {bindSubtitleMenu}=await import('/ts_subtitle_menu.mjs');
                            const {SubtitlePreferences}=await import('/ts_subtitle_preferences.mjs');
                            const {AutomaticDvbObserver}=await import('/ts_dvb_auto_observer.mjs');
                            const canvas=document.createElement('canvas');canvas.width=16;canvas.height=16;
                            const tracks=[{kind:'dvb',pid:300,compositionPage:1,ancillaryPage:1,language:'por'},{kind:'teletext',pid:301,language:'eng'}];
                            const map=new Map(),storage={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};
                            const a={device:'tv',profile:'principal'},b={device:'tv',profile:'outro'};
                            let active=a,cases=0;const check=x=>{if(!x)throw Error('Menu assertion '+cases);cases++};
                            const pref=new SubtitlePreferences(storage,s=>s===active),observer=new AutomaticDvbObserver(canvas,t=>pref.choose(active,t));
                            const start=epoch=>observer.start({epoch,tracks,videoPid:256,packetStride:188,readCached:()=>null,cachedRanges:()=>[]});
                            start(1);
                            const menu=bindSubtitleMenu({observer,preferences:pref,scope:a,isCurrent:()=>active===a});
                            check(menu.rows(tracks)[0].selected);
                            check(!menu.rows(tracks)[1].disabled&&menu.rows(tracks)[2].disabled);
                            check(menu.select(0,1).saved&&observer.selected===0);
                            check(menu.rows(tracks)[1].selected&&!menu.rows(tracks)[0].selected);
                            check(!menu.select(1,1).accepted&&observer.selected===0);
                            check(!menu.select(null,0).accepted);
                            check(menu.select(null,1).saved&&observer.selected===null);
                            check(menu.select(0,1).accepted);
                            active=b;start(2);
                            check(observer.selected===null&&menu.rows(tracks).length===0&&!menu.select(0,2).accepted);
                            const other=bindSubtitleMenu({observer,preferences:pref,scope:b,isCurrent:()=>active===b});
                            check(other.select(null,2).saved);
                            active=a;start(3);check(observer.selected===0);
                            active=b;start(4);check(observer.selected===null);
                            observer.stop();check(other.rows(tracks).length===0);
                            return {cases};
                        }""")
                        self.assertEqual(result['cases'],13)
                        print('WV_TS_SUBTITLE_MENU '+json.dumps(result),flush=True)
                    with self.subTest(mode='subtitle-profile-preferences'):
                        result=page.evaluate("""async ()=>{
                            const {SubtitlePreferences}=await import('/ts_subtitle_preferences.mjs');
                            function prefsTest(Prefs){
 const map=new Map(),storage={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};
 const a={device:'dev:1',profile:'principal',serial:1},b={device:'dev:1',profile:'outro',serial:2},c={device:'dev:2',profile:'principal',serial:3};
 let active=a,cases=0;const check=x=>{if(!x)throw Error('Preference '+cases);cases++};
 const p=new Prefs(storage,s=>s===active),por={kind:'dvb',language:'por',pid:300},eng={kind:'dvb',language:'eng',pid:301};
 check(p.read(a)===null);
 check(p.write(a,por)&&p.choose(a,[por,eng])===por);
 check(p.choose(a,[eng])===null);
 check(p.choose(a,[por,{...por,pid:500}])===null);
 check(!p.write(b,eng));
 active=b;check(p.read(b)===null&&p.write(b,eng)&&p.choose(b,[por,eng])===eng);
 active=c;check(p.read(c)===null&&p.write(c,null)&&p.read(c).mode==='off');
 active=a;check(p.choose(a,[{...por,pid:999}]).pid===999);
 check(p.write(a,null)&&p.choose(a,[por])===null);
 check(!p.write(a,{kind:'teletext',language:'por'}));
 check(!p.write(a,{kind:'dvb',language:'und'}));
 active=b;check(p.choose(b,[eng])===eng);
 map.set(p.key(b),'{bad');check(p.read(b)===null);
 const broken=new Prefs({getItem(){throw Error()},setItem(){throw Error()}},()=>true);check(broken.read(b)===null&&!broken.write(b,eng));
 return {cases};
}
                            return prefsTest(SubtitlePreferences);
                        }""")
                        print('WV_TS_SUBTITLE_PREFS '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],14)
                    with self.subTest(mode='dvb-paused-clock-rounding'):
                        result=page.evaluate("""async ()=>{
                            const {AutomaticDvbObserver}=await import('/ts_dvb_auto_observer.mjs');
                            const canvas=document.createElement('canvas');canvas.width=16;canvas.height=16;
                            const observer=new AutomaticDvbObserver(canvas,()=>null);
                            const track={kind:'dvb',pid:300,language:'por'};
                            observer.start({epoch:1,tracks:[track],packetStride:188,videoPid:256,readCached:()=>null,cachedRanges:()=>[]});
                            observer.select(0,1);observer.frame({epoch:1,mediaSeconds:1.5000000000000002,videoTimestamp:3});
                            const s=observer.session;s.anchorTime=1.5000000000000002;s.end=188*200;s.readerEpoch=7;s.lastProbe=performance.now();
                            const rendered=[];
                            observer.reader={session:{offset:0},pump:()=>({status:'caught-up',frames:0}),render:(t,e)=>rendered.push([t,e]),stop:()=>{}};
                            observer.clock({epoch:1,mediaSeconds:1.499,paused:true});
                            const rejectedEarly=rendered.length===0;
                            observer.clock({epoch:1,mediaSeconds:1.5,paused:true});
                            const acceptedEqual=rendered.length===1&&rendered[0][0]===s.anchorTime&&rendered[0][1]===7;
                            observer.stop();
                            return {rejectedEarly,acceptedEqual};
                        }""")
                        self.assertTrue(result['rejectedEarly'] and result['acceptedEqual'])
                        print('WV_TS_DVB_CLOCK_ROUNDING '+json.dumps(result),flush=True)
                    with self.subTest(mode='dvb-initial-replay-atomic'):
                        result=page.evaluate("""async ()=>{
                            const {AutomaticDvbObserver}=await import('/ts_dvb_auto_observer.mjs');
                            const canvas=document.createElement('canvas');canvas.width=16;canvas.height=16;
                            const observer=new AutomaticDvbObserver(canvas,()=>null);
                            observer.start({epoch:1,tracks:[{kind:'dvb',pid:300,language:'por'}],packetStride:188,videoPid:256,readCached:()=>null,cachedRanges:()=>[]});
                            observer.select(0,1);observer.frame({epoch:1,mediaSeconds:3.5,videoTimestamp:5});
                            const s=observer.session;s.anchorTime=3.5;s.end=188*200;s.readerEpoch=7;s.lastProbe=performance.now();s.initializing=true;
                            observer.status='reconstructing';
                            let calls=0,renders=0;
                            observer.reader={session:{offset:0},pump:()=>({status:++calls===1?'budget':'caught-up',frames:1}),render:()=>{renders++},stop:()=>{}};
                            observer.clock({epoch:1,mediaSeconds:3.5,paused:true});
                            const intermediateHidden=renders===0&&observer.status==='reconstructing';
                            observer.clock({epoch:1,mediaSeconds:3.5,paused:true});
                            const readyAfterReplay=renders===1&&observer.status==='ready'&&!s.initializing;
                            observer.stop();
                            return {intermediateHidden,readyAfterReplay};
                        }""")
                        self.assertTrue(result['intermediateHidden'] and result['readyAfterReplay'])
                        print('WV_TS_DVB_ATOMIC_REPLAY '+json.dumps(result),flush=True)
                    with self.subTest(mode='automatic-continuous-dvb'):
                        result=page.evaluate("""async ()=>{
                            const lib=await import('/mediabunny.mjs');
                            const {TsTransport}=await import('/ts_transport.mjs');
                            const {createTsRangeSource}=await import('/ts_range_source.mjs');
                            const {AutomaticDvbObserver}=await import('/ts_dvb_auto_observer.mjs');
                            const video=document.createElement('canvas'),overlay=document.createElement('canvas');
                            video.width=160;video.height=90;overlay.width=720;overlay.height=576;
                            const alpha=()=>overlay.getContext('2d').getImageData(21,30,1,1).data[3];
                            const audio=new AudioContext(),mute=audio.createGain();mute.gain.value=0;mute.connect(audio.destination);
                            let source=null;
                            const observer=new AutomaticDvbObserver(overlay,tracks=>tracks.find(t=>t.kind==='dvb'&&t.language==='por'));
                            const clock=observer.clock.bind(observer);
                            observer.clock=c=>{
                                const calls=source.received.calls,bytes=source.received.bytes;
                                clock(c);
                                if(calls!==source.received.calls||bytes!==source.received.bytes)throw Error('Subtitle generated network I/O');
                            };
                            const engine=new TsTransport(lib,video,audio,mute,(lib,url,opts)=>(source=createTsRangeSource(lib,url,opts)),null,observer);
                            const sleep=ms=>new Promise(r=>setTimeout(r,ms));
                            async function until(fn){const deadline=performance.now()+12000;while(!fn()){if(engine.error||engine.subtitleErrors||performance.now()>deadline)throw Error('Automatic DVB deadline: '+JSON.stringify({status:observer.status,time:engine.currentTime,confirmed:engine.confirmedPosition,anchor:observer.session?.anchorTime,latest:observer.session?.latest?.mediaSeconds,alpha:alpha(),metrics:observer.metrics,subtitleErrors:engine.subtitleErrors}));await sleep(20)}}
                            try{
                                await engine.open(location.origin+'/dvb.ts');await engine.play();
                                await until(()=>engine.confirmedPosition>=1.4&&alpha()===255);
                                await engine.pause();const paused=engine.currentTime;await sleep(300);
                                const held=alpha()===255&&Math.abs(engine.currentTime-paused)<.05;
                                const originalSession=engine.session,originalEpoch=originalSession.epoch;
                                const index=observer.selected;
                                const rejected=!observer.select(-1,originalEpoch)&&!observer.select(index,originalEpoch-1);
                                const off=observer.select(null,originalEpoch)&&observer.selected===null&&alpha()===0;
                                await sleep(200);
                                const stayedOff=alpha()===0;
                                const reenabled=observer.select(index,originalEpoch);
                                await until(()=>alpha()===255);
                                const sameSession=engine.session===originalSession&&Math.abs(engine.currentTime-paused)<.05;
                                await engine.seek(15.5);
                                await until(()=>engine.confirmedPosition>=15.4&&alpha()===255);
                                const forward=alpha()===255;
                                await engine.seek(3.5);
                                await until(()=>engine.confirmedPosition>=3.4&&observer.status==='ready');
                                const cleared=alpha()===0;
                                await engine.seek(1.5);
                                await until(()=>engine.confirmedPosition>=1.4&&alpha()===255);
                                const backward=alpha()===255;
                                const errors=engine.subtitleErrors,metrics={...observer.metrics};
                                await engine.close();
                                return {held,forward,cleared,backward,closed:alpha()===0,errors,metrics,rejected,off,stayedOff,reenabled,sameSession};
                            }finally{await engine.close()}
                        }""")
                        print('WV_TS_DVB_AUTO_CONTINUOUS '+json.dumps(result),flush=True)
                        for key in ('held','forward','cleared','backward','closed','rejected','off','stayedOff','reenabled','sameSession'):
                            self.assertTrue(result[key],f'Automatic DVB failed: {key}; {result}')
                        self.assertEqual(result['errors'],0)
                        self.assertGreaterEqual(result['metrics']['acquisitions'],4)
                    with self.subTest(mode='continuous-dvb-observer'):
                        result=page.evaluate("""async manifest=>{
                            const library=await import('/mediabunny.mjs');
                            const {TsTransport}=await import('/ts_transport.mjs');
                            const {createTsRangeSource}=await import('/ts_range_source.mjs');
                            const {scanVideoPts,matchVideoAnchor}=await import('/ts_video_pts.mjs');
                            const {DvbSubtitlePipeline}=await import('/dvb_subtitle_pipeline.mjs');
                            const {CachedSubtitleReader}=await import('/ts_subtitle_cache_reader.mjs');
                            const video=document.createElement('canvas'),overlay=document.createElement('canvas');
                            video.width=160;video.height=90;overlay.width=720;overlay.height=576;
                            const alpha=()=>overlay.getContext('2d').getImageData(21,30,1,1).data[3];
                            const audio=new AudioContext(),mute=audio.createGain();mute.gain.value=0;mute.connect(audio.destination);
                            let reader=null,epoch=null,boundary=0,sessionEpoch=null,starts=0,stops=0,frames=0,source=null;
                            const observer={
                                start(s){
                                    starts++;sessionEpoch=s.epoch;
                                    const track=s.tracks.find(t=>t.kind==='dvb'&&t.pid===300);
                                    if(!track||s.videoPid!==256||s.packetStride!==188||!s.readCached)throw Error('Missing observer metadata');
                                    const prefix=s.readCached(0,188*600);
                                    if(!prefix)throw Error('Missing verified prefix');
                                    const raw=scanVideoPts(prefix,0,s.videoPid),anchor=matchVideoAnchor(raw,s.first,0);
                                    if(!anchor||anchor.rawVideoPts!==manifest.firstPts)throw Error('Invalid observer anchor');
                                    reader=new CachedSubtitleReader(s.readCached,new DvbSubtitlePipeline(overlay,track));
                                    // Fixture-known restart offsets only: no production seek locator is implied.
                                    const later=s.target>=14;
                                    const offset=later?manifest.cues[2].offset-188*8:0;
                                    boundary=manifest.cues[later?3:1].offset+188;
                                    epoch=reader.start({...anchor,offset});
                                },
                                frame(f){if(f.epoch!==sessionEpoch||!Number.isFinite(f.videoTimestamp))throw Error('Stale video frame');frames++;},
                                clock(c){
                                    if(c.epoch!==sessionEpoch||!reader)return;
                                    const calls=source.received.calls,bytes=source.received.bytes;
                                    reader.pump(boundary,epoch);
                                    reader.render(c.mediaSeconds,epoch);
                                    if(calls!==source.received.calls||bytes!==source.received.bytes)throw Error('Observer initiated extra network reads');
                                },
                                stop(){stops++;if(reader)reader.stop();reader=null;epoch=null;}
                            };
                            const engine=new TsTransport(library,video,audio,mute,(lib,url,opts)=>(source=createTsRangeSource(lib,url,opts)),null,observer);
                            const sleep=ms=>new Promise(r=>setTimeout(r,ms));
                            async function until(fn){const deadline=performance.now()+10000;while(!fn()){if(engine.error||engine.subtitleErrors||performance.now()>deadline)throw Error('Continuous subtitle deadline');await sleep(20)}}
                            try{
                                await engine.open(location.origin+'/dvb.ts');await engine.play();
                                await until(()=>engine.confirmedPosition>=1.4&&alpha()===255);
                                await engine.pause();const paused=engine.currentTime;
                                await sleep(250);
                                const held=alpha()===255&&Math.abs(engine.currentTime-paused)<.05;
                                await engine.play();await until(()=>engine.confirmedPosition>=3.2&&alpha()===0);
                                await engine.pause();await engine.seek(15.5);
                                await until(()=>engine.confirmedPosition>=15.4&&alpha()===255);
                                const afterSeek=alpha()===255;
                                await engine.play();await until(()=>engine.confirmedPosition>=17.2&&alpha()===0);
                                const errors=engine.subtitleErrors;
                                await engine.close();
                                return {held,afterSeek,cleared:alpha()===0,starts,stops,frames,errors};
                            }finally{await engine.close();}
                        }""",arg=dvb_manifest)
                        self.assertTrue(result['held'] and result['afterSeek'] and result['cleared'])
                        self.assertEqual(result['errors'],0)
                        self.assertGreaterEqual(result['starts'],2)
                        self.assertGreaterEqual(result['stops'],2)
                        self.assertGreater(result['frames'],20)
                        print('WV_TS_DVB_CONTINUOUS '+json.dumps(result),flush=True)
                    with self.subTest(mode='subtitle-cache-cursor'):
                        result=page.evaluate("""async ()=>{
                            const {CachedSubtitleReader}=await import('/ts_subtitle_cache_reader.mjs');
                            function readerSelfTest(Reader){
 let cases=0;const check=x=>{if(!x)throw Error('Cache cursor '+cases);cases++;};
 let generation=0,available=3*188,feeds=[],clears=0;
 const p={start(){return ++generation},reset(){generation++;clears++},feed(bytes,offset,epoch){feeds.push(offset);return {accepted:epoch===generation,frames:bytes.length/188}},render(t,e){return e===generation}};
 const reader=new Reader((a,b)=>b<=available?new Uint8Array(b-a):null,p,{packetsPerRead:4,maxPacketsPerPump:2});
 let e=reader.start({offset:0,rawVideoPts:0,mediaSeconds:0});
 let r=reader.pump(5*188,e);check(r.status==='budget'&&r.packets===2&&r.offset===376);
 r=reader.pump(5*188,e);check(r.status==='cache-miss'&&r.packets===1&&r.offset===564);
 r=reader.pump(5*188,e);check(r.status==='cache-miss'&&r.packets===0&&r.offset===564);
 available=5*188;r=reader.pump(5*188,e);check(r.status==='caught-up'&&r.packets===2&&r.offset===940);
 check(JSON.stringify(feeds)===JSON.stringify([0,376,564]));
 check(reader.render(1,e));
 const e2=reader.start({offset:188,rawVideoPts:90000,mediaSeconds:1});
 check(reader.pump(940,e).status==='stale'&&!reader.render(1,e));
 check(reader.pump(188,e2).status==='caught-up');
 reader.stop();check(clears===1&&reader.pump(940,e2).status==='stale');
 let bad=false;try{reader.start({offset:1,rawVideoPts:0,mediaSeconds:0})}catch{bad=true}check(bad);
 return {cases};
}
                            return readerSelfTest(CachedSubtitleReader);
                        }""")
                        print('WV_TS_SUBTITLE_CURSOR '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],10)
                    with self.subTest(mode='subtitle-cache-only'):
                        result=page.evaluate("""async ()=>{
                            const {createTsRangeSource}=await import('/ts_range_source.mjs');
                            class Contract {constructor(options){this.options=options}}
                            const c=createTsRangeSource({CustomSource:Contract},location.origin+'/bounded.ts',{blockSize:32768});
                            let cases=0;const check=x=>{if(!x)throw Error('Cache assertion '+cases);cases++};
                            try{
                                check(c.readCached(0,188)===null&&c.received.calls===0);
                                await c.source.options.getSize();
                                const original=await c.source.options.read(32700,33000);
                                const calls=c.received.calls,bytes=c.received.bytes,hits=c.received.hits;
                                const actual=c.readCached(32700,33000);
                                check(actual.length===300&&actual.every((v,i)=>v===original[i]));
                                actual.fill(0);
                                check(c.readCached(32700,33000).every((v,i)=>v===original[i]));
                                check(c.readCached(65500,65700)===null);
                                check(c.received.calls===calls&&c.received.bytes===bytes&&c.received.hits===hits);
                                let rejected=false;try{c.readCached(1,1048578)}catch{rejected=true}check(rejected);
                                rejected=false;try{c.readCached(-1,188)}catch{rejected=true}check(rejected);
                            }finally{c.source.options.dispose()}
                            check(c.readCached(32700,33000)===null);
                            return {cases};
                        }""")
                        print('WV_TS_SUBTITLE_CACHE '+json.dumps(result),flush=True)
                        self.assertEqual(result['cases'],8)
                    with self.subTest(mode='range-source-integrity'):
                        result=page.evaluate("""async ()=>{
                            const {createTsRangeSource}=await import('/ts_range_source.mjs');
                            // Exercise the exact source callbacks over real HTTP;
                            // the wrapper only exposes the library's source contract.
                            class Contract {constructor(options){this.options=options}}
                            const changed=createTsRangeSource({CustomSource:Contract},location.origin+'/etag.ts');
                            let changedRejected=false;
                            try{await changed.source.options.getSize();await changed.source.options.read(0,128)}
                            catch(e){changedRejected=String(e.message).includes('source changed')}
                            finally{changed.source.options.dispose()}
                            const stalled=createTsRangeSource({CustomSource:Contract},location.origin+'/stalled.ts');
                            const start=performance.now();let timedOut=false;
                            try{await stalled.source.options.getSize()}catch(e){timedOut=e.name==='AbortError'}
                            finally{stalled.source.options.dispose()}
                            return {changedRejected,timedOut,elapsedMs:Math.round(performance.now()-start)};
                        }""")
                        print('WV_TS_RANGE_INTEGRITY '+json.dumps(result),flush=True)
                        self.assertTrue(result['changedRejected'])
                        self.assertTrue(result['timedOut'])
                        self.assertGreaterEqual(result['elapsedMs'],7500)
                        self.assertLess(result['elapsedMs'],10000)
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
                    with self.subTest(mode='active-playback-transport-loss'):
                        result=page.evaluate("()=>Promise.race([("+ACTIVE_RECOVERY_SCRIPT+")(),new Promise((_,reject)=>setTimeout(()=>reject(Error('Active TS recovery test timeout')),100000))])")
                        print('WV_TS_ACTIVE_RECOVERY '+json.dumps({**result,'blockedRequests':fault['activeBlocked']}),flush=True)
                        self.assertGreater(fault['activeBlocked'],0)
                        self.assertGreaterEqual(result['checkpoint'],result['before'])
                        self.assertGreaterEqual(result['resumed'],result['checkpoint']+.5)
                        self.assertLess(result['resumed'],result['checkpoint']+2)
                        self.assertGreater(result['framesAfterOutage'],0)
                        self.assertEqual(result['attempts'],1)
                    browser.close()
            finally:
                http.shutdown();http.server_close();thread.join()


if __name__=='__main__':unittest.main(verbosity=2)
