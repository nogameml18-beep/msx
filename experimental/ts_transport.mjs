/**
 * Experimental TS transport; not wired into the shipped player.
 * Uses original TS bytes, WebCodecs decoding and Web Audio clock.
 * No source substitution. Exposes real position, seek, pause and audio selection.
 * A stalled decoder fails closed; network recovery is not implemented here.
 */
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
export class TsCapabilityError extends Error {
    constructor(code){super('Unsupported TS capability');this.name='TsCapabilityError';this.code=code;}
}
export class TsTransport {
    constructor(library,canvas,audio,destination=audio.destination,sourceFactory=null,configureTrack=null,subtitleObserver=null){
        this.lib=library;this.canvas=canvas;this.ctx=canvas.getContext('2d');
        this.audio=audio;this.destination=destination;this.sourceFactory=sourceFactory;this.configureTrack=configureTrack;this.rangeMetrics=null;this.readPrefix=null;this.readCached=null;this.cachedRanges=null;this.subtitleObserver=subtitleObserver;this.subtitleErrors=0;this.epoch=0;this.session=null;
        this.duration=0;this.position=0;this.confirmedPosition=0;this.paused=true;this.closed=false;
        this.track=0;this.trackCount=0;this.audioTracks=[];this.subtitleTracks=[];this.error=null;this.drawn=0;this.intent=0;this.ready=false;this.sourceLease=null;this.sourceGeneration=0;this.backgroundErrors=0;
    }
    // Optional lab-only observer. Subtitle failures must not interrupt video or audio.
    notifySubtitle(event,payload,s){
        if(!this.subtitleObserver||s?.subtitleFailed&&event!=='stop')return;
        try{this.subtitleObserver[event]?.(payload);}
        catch(e){this.subtitleErrors++;if(s)s.subtitleFailed=true;
            if(event!=='stop')try{this.subtitleObserver.stop?.({epoch:s?.epoch,reason:'subtitle-error'})}catch{}
        }
    }
    get currentTime(){
        const s=this.session;
        if(!s||!s.started)return this.position;
        return Math.min(this.duration,Math.max(s.target,s.target+this.audio.currentTime-s.base));
    }
    async open(url){
        const parsed=new URL(url,location.href);
        if(!['http:','https:'].includes(parsed.protocol)||!/\.ts$/i.test(parsed.pathname)||
           (location.protocol==='https:'&&parsed.protocol!=='https:'))throw Error('Unsupported original TS URL');
        if(this.closed)throw Error('Transport closed');
        this.intent++;this.stopSession();this.releaseSource();this.ready=false;this.url=parsed.href;this.position=0;this.confirmedPosition=0;this.track=0;this.trackCount=0;this.audioTracks=[];this.subtitleTracks=[];this.duration=0;this.error=null;this.paused=true;
        const openingEpoch=this.epoch;await this.audio.suspend();
        if(this.closed||openingEpoch!==this.epoch)throw Error('TS open canceled');
        const input=this.makeInput(),epoch=this.epoch;this.probe=input;
        try{
            const video=await input.getPrimaryVideoTrack(),tracks=await input.getAudioTracks();
            if(this.closed||epoch!==this.epoch)throw Error('TS open canceled');
            if(!video)throw new TsCapabilityError('NO_VIDEO');
            if(!(await video.canDecode()))throw new TsCapabilityError('VIDEO_CODEC');
            if(this.closed||epoch!==this.epoch)throw Error('TS open canceled');
            if(!tracks.length)throw new TsCapabilityError('NO_AUDIO');
            if(this.configureTrack)this.configureTrack(video);
            const first=await video.getFirstTimestamp();
            if(this.closed||epoch!==this.epoch)throw Error('TS open canceled');
            const duration=await video.computeDuration()-first;
            if(this.closed||epoch!==this.epoch)throw Error('TS open canceled');
            if(!Number.isFinite(duration)||duration<=0)throw new TsCapabilityError('UNKNOWN_DURATION');
            this.duration=duration;
            let metadata={languages:new Map(),subtitles:[]};
            if(this.readPrefix){
                const {parseTsMetadata}=await import('./ts_languages.mjs');
                metadata=parseTsMetadata(await this.readPrefix());
            }
            if(this.closed||epoch!==this.epoch)throw Error('TS open canceled');
            const languages=metadata.languages;
            this.subtitleTracks=metadata.subtitles;
            const audioTracks=await Promise.all(tracks.map(async (track,index)=>{
                const native=await track.getLanguageCode();
                // Guarded private PID access for this pinned laboratory version.
                // The public track.id is an ordinal, not a transport PID.
                const stream=track._backing?.elementaryStream;
                const pid=stream?.info?.type==='audio'&&Number.isInteger(stream.pid)&&stream.pid>0&&stream.pid<8191?stream.pid:null;
                return {index,pid,language:native&&native!=='und'?native:languages.get(pid)||'und',supported:await track.canDecode()};
            }));
            if(this.closed||epoch!==this.epoch)throw Error('TS open canceled');
            const preferred=audioTracks.find(t=>t.supported);if(!preferred)throw new TsCapabilityError('AUDIO_CODEC');
            this.audioTracks=audioTracks;this.track=preferred.index;this.trackCount=tracks.length;this.ready=true;
        }finally{if(this.probe===input){this.probe=null;input.dispose();if(!this.ready)this.releaseSource()}}
    }
    makeInput(){
        const {Input,MPEG_TS,UrlSource}=this.lib;
        // Keep a single source reference for this open title. Disposing an Input
        // closes its decoders; the source cache survives only within this title.
        if(!this.sourceLease){
            const generation=++this.sourceGeneration;
            const onSourceError=error=>{
                if(this.closed||generation!==this.sourceGeneration)return;
                this.backgroundErrors++;
                this.failSource(error);
            };
            const custom=this.sourceFactory?this.sourceFactory(this.lib,this.url,{onSourceError}):null;
            this.rangeMetrics=custom?custom.received:null;
            this.readPrefix=custom?.readPrefix||null;this.readCached=custom?.readCached||null;this.cachedRanges=custom?.cachedRanges||null;
            const source=custom?custom.source:new UrlSource(this.url,{
                maxCacheSize:4*1024*1024,maxParallelRequests:2,
                requestInit:{credentials:'omit',redirect:'error',cache:'no-store',referrerPolicy:'no-referrer'},
                getRetryDelay:()=>null,handleUnhandledError:onSourceError
            });
            this.sourceLease=source.ref();
        }
        return new Input({formats:[MPEG_TS],source:this.sourceLease.source});
    }
    releaseSource(){
        this.sourceGeneration++;
        const lease=this.sourceLease;this.sourceLease=null;this.readPrefix=null;this.readCached=null;this.cachedRanges=null;
        if(lease&&!lease.freed)lease.free();
    }
    failSource(e){
        if(this.closed||this.error)return;
        this.error=e instanceof Error?e:Error('TS source failed');
        const confirmed=this.confirmedPosition;
        this.intent++;this.paused=true;this.stopSession();this.position=confirmed;this.releaseSource();this.audio.suspend().catch(()=>{});
    }
    // Each queue has one producer. Wait for consumption rather than polling
    // a full queue every 12ms, especially while the audio clock is paused.
    waitQueue(s,kind){
        return new Promise(resolve=>{s.queueWaits[kind]++;s.waiters[kind]=resolve});
    }
    wakeQueue(s,kind){
        const resolve=s.waiters[kind];if(resolve){s.waiters[kind]=null;resolve()}
    }
    audioQueueFull(s){return s.nodes.size>=96||s.audioUntil>this.currentTime+1.25}
    stopSession(){
        this.position=this.currentTime;this.epoch++;
        if(this.probe){const input=this.probe;this.probe=null;input.dispose()}
        const s=this.session;this.session=null;
        if(!s)return;
        // Release suspended iterators on cancellation; their validity checks
        // close any held sample instead of creating another frame/node.
        this.wakeQueue(s,'video');this.wakeQueue(s,'audio');
        this.notifySubtitle('stop',{epoch:s.epoch,reason:'session-end'},s);
        cancelAnimationFrame(s.raf);
        for(const frame of s.frames)frame.frame.close();
        s.frames.length=0;
        for(const node of s.nodes){node.onended=null;try{node.stop()}catch{}node.disconnect();}
        s.nodes.clear();s.input.dispose();
    }
    async startAt(target,strictSeek=false){
        this.stopSession();this.position=target;this.error=null;
        const epoch=this.epoch;
        await this.audio.suspend();
        if(this.closed||epoch!==this.epoch)throw Error('TS start canceled');
        const s={epoch:this.epoch,target,input:this.makeInput(),frames:[],nodes:new Set(),
            base:this.audio.currentTime+.1,audioUntil:target,lastFrame:target,videoDone:false,
            audioDone:false,started:false,firstDrawn:false,raf:0,peakFrames:0,peakNodes:0,
            waiters:{video:null,audio:null},queueWaits:{video:0,audio:0}};
        this.session=s;
        const valid=()=>!this.closed&&this.session===s&&s.epoch===this.epoch;
        const fail=e=>{
            if(!valid())return;
            this.failSource(e);
        };
        try{
            const video=await s.input.getPrimaryVideoTrack(),tracks=await s.input.getAudioTracks();
            if(!valid())throw Error('TS start canceled');
            const track=tracks[this.track];
            if(!video||!track||!(await track.canDecode()))throw new TsCapabilityError('AUDIO_CODEC');
            if(!valid())throw Error('TS start canceled');
            if(this.configureTrack)this.configureTrack(video);
            const first=await video.getFirstTimestamp();
            if(!valid())throw Error('TS start canceled');
            const start=first+target;
            const stream=video?._backing?.elementaryStream;
            this.notifySubtitle('start',{epoch:s.epoch,target,first,videoPid:stream?.pid??null,packetStride:stream?.demuxer?.packetStride??null,readCached:this.readCached,cachedRanges:this.cachedRanges,tracks:this.subtitleTracks.slice()},s);
            const {VideoSampleSink,AudioBufferSink}=this.lib;
            // Continuous iterators: no per-window seeking. Backpressure bounds retained samples.
            const videoTask=(async()=>{
                for await(const sample of new VideoSampleSink(video).samples(start)){
                    try{
                        if(!valid())return;
                        while(valid()&&s.frames.length>=8)await this.waitQueue(s,'video');
                        if(!valid())return;
                        s.frames.push({frame:sample.toVideoFrame(),t:sample.timestamp-first});
                        s.peakFrames=Math.max(s.peakFrames,s.frames.length);
                    }finally{sample.close()}
                }
                s.videoDone=true;
            })().catch(fail);
            const audioTask=(async()=>{
                for await(const item of new AudioBufferSink(track).buffers(start)){
                    if(!valid())return;
                    const t=item.timestamp-first,skip=Math.max(0,target-t);
                    if(skip>=item.buffer.duration)continue;
                    while(valid()&&this.audioQueueFull(s))await this.waitQueue(s,'audio');
                    if(!valid())return;
                    const when=s.base+Math.max(0,t-target);
                    if(s.started&&when<this.audio.currentTime-.08)throw Error('TS audio buffer underrun');
                    const node=this.audio.createBufferSource();node.buffer=item.buffer;node.connect(this.destination);
                    s.nodes.add(node);node.onended=()=>{s.nodes.delete(node);node.disconnect();if(valid()&&!this.audioQueueFull(s))this.wakeQueue(s,'audio')};
                    try{node.start(when,skip)}catch(e){s.nodes.delete(node);node.disconnect();throw e}
                    s.audioUntil=Math.max(s.audioUntil,t+item.buffer.duration);
                    s.peakNodes=Math.max(s.peakNodes,s.nodes.size);
                }
                s.audioDone=true;
            })().catch(fail);
            s.tasks=[videoTask,audioTask];
            const deadline=performance.now()+8000;
            while(valid()&&(!s.frames.length||s.audioUntil<Math.min(this.duration,target+.25))){
                if(performance.now()>deadline)throw Error('TS startup timeout');
                await wait(12);
            }
            if(!valid())throw this.error||Error('TS start canceled');
            s.started=true;
            const render=()=>{
                if(!valid())return;
                try{
                    const now=this.currentTime;
                    let last=null;
                    while(s.frames.length&&s.frames[0].t<=now+.015){
                        if(last)last.frame.close();last=s.frames.shift();
                    }
                    // A paused seek may land between sample timestamps. Present the
                    // first actual sample rather than wait for a suspended audio clock.
                    if(!last&&this.paused&&!s.firstDrawn&&s.frames.length)last=s.frames.shift();
                    if(last){
                        try{
                            // A discontinuity or bad index can yield a real frame
                            // far from the requested timestamp. Never publish it
                            // as a successful seek or overwrite the last checkpoint.
                            // One second accommodates low frame rates and rounding.
                            if(strictSeek&&!s.firstDrawn&&(!Number.isFinite(last.t)||Math.abs(last.t-target)>1)){
                                fail(Error('TS seek frame outside requested position'));return;
                            }
                            this.ctx.drawImage(last.frame,0,0,this.canvas.width,this.canvas.height);
                            this.drawn++;s.firstDrawn=true;s.lastFrame=last.t;this.confirmedPosition=Math.max(0,Math.min(this.duration,last.t));
                            this.notifySubtitle('frame',{epoch:s.epoch,mediaSeconds:this.confirmedPosition,videoTimestamp:first+last.t,sourceWidth:last.frame.displayWidth,sourceHeight:last.frame.displayHeight},s);
                        }finally{last.frame.close()}
                    }
                    if(s.frames.length<8)this.wakeQueue(s,'video');
                    if(!this.audioQueueFull(s))this.wakeQueue(s,'audio');
                    this.notifySubtitle('clock',{epoch:s.epoch,mediaSeconds:now,paused:this.paused},s);
                    if(!this.paused&&now>target+.25&&(
                        (!s.audioDone&&now>s.audioUntil+.1)||
                        (!s.videoDone&&!s.frames.length&&now>s.lastFrame+.35))){
                        fail(Error('TS buffer underrun'));return;
                    }
                    if(now>=this.duration-.03){this.paused=true;this.stopSession();this.position=this.duration;this.audio.suspend().catch(()=>{});return}
                    s.raf=requestAnimationFrame(render);
                }catch(e){fail(e)}
            };
            s.raf=requestAnimationFrame(render);return s;
        }catch(e){fail(e);throw e}
    }
    async play(){
        if(this.closed||!this.ready)throw Error('Transport unavailable');
        const intent=++this.intent;
        if(this.position>=this.duration)this.position=0;
        const s=this.session||await this.startAt(this.position);
        if(intent!==this.intent||this.session!==s||this.error)throw this.error||Error('TS play canceled');
        this.paused=false;await this.audio.resume();
    }
    async pause(){this.intent++;this.paused=true;await this.audio.suspend();this.position=this.currentTime}
    async seek(seconds){
        if(!Number.isFinite(seconds)||!this.ready||this.closed)throw Error('Invalid seek');
        const intent=++this.intent,wasPaused=this.paused;
        this.paused=true;const s=await this.startAt(Math.max(0,Math.min(this.duration-.1,seconds)),true);
        const valid=()=>!this.closed&&intent===this.intent&&this.session===s&&!this.error;
        const deadline=performance.now()+8000;
        // Do not release the control queue or persist a target until a real
        // frame from this exact decoder session has been presented.
        while(valid()&&!s.firstDrawn){
            if(performance.now()>=deadline){const e=Error('TS seek first frame timeout');this.failSource(e);throw e}
            await wait(12);
        }
        if(!valid())throw this.error||Error('TS seek canceled');
        if(!wasPaused){this.paused=false;await this.audio.resume()}
    }
    async selectAudio(index){
        if(!Number.isInteger(index)||index<0||index>=this.trackCount||!this.audioTracks[index]?.supported)throw Error('Invalid or unsupported audio track');
        const position=this.currentTime;this.track=index;await this.seek(position);
    }
    close(){
        if(this.closed)return;
        this.closed=true;this.ready=false;this.paused=true;this.intent++;this.stopSession();this.releaseSource();
        return this.audio.close();
    }
}
