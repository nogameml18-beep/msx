/**
 * Experimental recovery boundary for direct TS. Caller must reauthorize
 * the same title in the current device/list/profile scope.
 * No source substitutions; no URL logging or persisted credentials.
 */
export class TsRecovery {
    constructor({engine,authorize,isCurrent,delays=[1500,3000]}){
        this.engine=engine;this.authorize=authorize;this.isCurrent=isCurrent;
        this.delays=delays.slice(0,2);this.generation=0;this.controller=null;
        this.pending=null;this.closed=false;
    }
    cancel(){
        this.generation++;
        if(this.controller)this.controller.abort();
        this.controller=null;
    }
    close(){
        this.closed=true;this.cancel();
        return this.engine.close();
    }
    recover({position,track,autoplay=true}){
        if(this.closed||!this.isCurrent())return Promise.reject(Error('TS session expired'));
        if(this.pending)return this.pending;
        if(!Number.isFinite(position)||position<0||!Number.isInteger(track)||track<0)return Promise.reject(Error('Invalid checkpoint'));
        const generation=++this.generation,controller=new AbortController();
        this.controller=controller;
        const valid=()=>!this.closed&&!controller.signal.aborted&&generation===this.generation&&this.isCurrent();
        const check=()=>{if(!valid())throw Error('TS recovery canceled')};
        const sleep=ms=>new Promise((resolve,reject)=>{
            if(controller.signal.aborted){reject(Error('TS recovery canceled'));return}
            let timer;
            const aborted=()=>{clearTimeout(timer);reject(Error('TS recovery canceled'))};
            controller.signal.addEventListener('abort',aborted,{once:true});
            timer=setTimeout(()=>{controller.signal.removeEventListener('abort',aborted);resolve()},ms);
        });
        const job=(async()=>{
            let lastError=Error('TS recovery unavailable');
            for(const delay of this.delays){
                check();await sleep(delay);check();
                try{
                    const result=await this.authorize({signal:controller.signal});
                    check();
                    if(!result||typeof result.url!=='string')throw Object.assign(Error('TS authorization refused'),{permanent:true});
                    const parsed=new URL(result.url);
                    if(!['http:','https:'].includes(parsed.protocol)||!/\.ts$/i.test(parsed.pathname))
                        throw Object.assign(Error('Original TS format not authorized'),{permanent:true});
                    await this.engine.open(parsed.href);check();
                    if(position>=this.engine.duration)throw Object.assign(Error('Saved position exceeds media duration'),{permanent:true});
                    if(track>=this.engine.trackCount)throw Object.assign(Error('Saved audio track unavailable'),{permanent:true});
                    this.engine.track=track;
                    await this.engine.seek(position);check();
                    if(autoplay){await this.engine.play();check()}
                    return {position:this.engine.currentTime,track:this.engine.track};
                }catch(e){
                    check();lastError=e;
                    if(e.permanent||[401,403,409].includes(e.status||e.code))throw e;
                    // Authorization may explicitly classify a terminal failure.
                    // Unsupported engine errors consume the bounded budget only.
                }
            }
            throw lastError;
        })().catch(async e=>{
            // A stale scope must never leave a newly authorized decoder running.
            if(!valid()||e.permanent||[401,403,409].includes(e.status||e.code))await this.engine.close();
            throw e;
        });
        this.pending=job;
        const clear=()=>{if(this.pending===job)this.pending=null;if(this.controller===controller)this.controller=null};
        job.then(clear,clear);
        return job;
    }
}
