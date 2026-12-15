/**
 * Experimental adapter for the existing WhoVision Cinema transport controls.
 * Host provides the authorized engine and an opaque profile/title scope.
 * No URL is persisted. Not yet loaded by the distributed Cinema page.
 */
export function bindTsControls({engine,root=document,scope,isCurrent,onCheckpoint=()=>{},onEnded=()=>{},onError=()=>{},onCommand=()=>{},onCommandComplete=()=>{}}){
    const get=id=>{const n=root.querySelector('#'+id);if(!n)throw Error('Missing Cinema control '+id);return n};
    const bar=get('mediaSeek'),back=get('mediaBack10'),forward=get('mediaForward10'),toggle=get('mediaToggle'),
        elapsed=get('mediaElapsed'),duration=get('mediaDuration');
    let pendingRelative=0,pendingAbsolute=null,pendingRepeat=0,disposed=false,busy=false,editingBar=false,serial=0,lastSaved=null,lastSavedDrawn=-1,ended=false,endedAtDrawn=-1,raf=0,lastUpdate=0;
    const valid=()=>!disposed&&isCurrent(scope);
    const clock=n=>Number.isFinite(n)?Math.floor(n/60)+':'+String(Math.floor(n%60)).padStart(2,'0'):'—';
    function checkpoint(force=false){
        if(!valid()||!engine.ready||!Number.isFinite(engine.confirmedPosition)||(!force&&!ended&&engine.confirmedPosition<10)||!engine.drawn)return;
        if(!ended&&lastSavedDrawn===engine.drawn)return;
        const position=engine.confirmedPosition;
        if(force||lastSaved===null||Math.abs(lastSaved-position)>=5){
            lastSaved=position;lastSavedDrawn=engine.drawn;onCheckpoint(scope,{position,duration:engine.duration,completed:ended});
        }
    }
    // Avoid repeated DOM mutations on resource-constrained TV WebViews.
    function put(node,property,value){if(node[property]!==value)node[property]=value}
    function refresh(){
        const ready=valid()&&engine.ready&&!engine.closed&&!engine.error&&Number.isFinite(engine.duration)&&engine.duration>0;
        const usable=ready&&!busy;
        put(bar,'disabled',!ready);for(const button of [back,forward,toggle])put(button,'disabled',!usable);
        put(bar,'max',String(ready?Math.floor(engine.duration):0));
        // The decoder clock can move to a requested target before a frame exists.
        // Keep the visible position on the last actually presented frame while seeking.
        const displayed=busy?engine.confirmedPosition:engine.currentTime;
        // Focus alone is not editing: remote users can leave focus on the bar
        // while the movie plays. Preserve only an actual uncommitted range edit.
        if(!ready)editingBar=false;
        if(!editingBar)put(bar,'value',String(ready?Math.floor(displayed):0));
        put(elapsed,'textContent',clock(displayed));
        put(duration,'textContent',ready?clock(engine.duration):'—');
        const label=engine.paused?'Reproduzir':'Pausar';
        if(toggle.getAttribute('aria-label')!==label)toggle.setAttribute('aria-label',label);
        put(toggle.firstElementChild,'textContent',engine.paused?'▶':'Ⅱ');
        put(toggle.lastElementChild,'textContent',label);
    }
    function loop(now){
        if(!valid()){dispose(false);return}
        if(now-lastUpdate>=150){
            lastUpdate=now;
            if(engine.error){checkpoint(true);const error=engine.error;dispose(false);onError(error);return}
            if(ended&&engine.drawn>endedAtDrawn&&engine.confirmedPosition<engine.duration-.5)ended=false;
            if(!busy&&engine.ready&&engine.currentTime>=engine.duration-.03&&engine.paused&&engine.confirmedPosition>=engine.duration-.5&&!ended){
                ended=true;endedAtDrawn=engine.drawn;checkpoint(true);onEnded(scope);
                if(!valid())return;
            }else if(!busy)checkpoint();
            refresh();
        }
        raf=requestAnimationFrame(loop);
    }
    async function command(fn){
        if(!valid()||busy||!engine.ready||engine.closed||engine.error)return;
        busy=true;const id=++serial;refresh();
        try{
            onCommand(scope);await fn();
            if(valid()&&id===serial){if(ended&&engine.drawn>endedAtDrawn&&engine.confirmedPosition<engine.duration-.5)ended=false;checkpoint(true)}
        }catch(e){
            // An unconfirmed seek must not launch the queued relative or absolute seek.
            if(valid()&&id===serial){pendingAbsolute=null;pendingRelative=0;pendingRepeat=0;onError(e)}
        }finally{
            if(valid()&&id===serial){busy=false;refresh();onCommandComplete(scope);if(pendingAbsolute!==null||pendingRelative||pendingRepeat){const target=(pendingAbsolute===null?engine.currentTime:pendingAbsolute)+pendingRelative+pendingRepeat;pendingAbsolute=null;pendingRelative=0;pendingRepeat=0;seek(target)}}
        }
    }
    function seek(seconds){if(!valid()||!engine.ready||engine.closed||engine.error||!Number.isFinite(seconds))return;if(busy){pendingAbsolute=seconds;pendingRelative=0;pendingRepeat=0;return}return command(()=>engine.seek(Math.max(0,Math.min(engine.duration-.1,seconds))))}
    function releaseRemoteSeek(){pendingRepeat=0}
    function seekRelative(delta,repeat=false){if(!valid()||!engine.ready||engine.closed||engine.error||!Number.isFinite(delta))return;if(busy){if(repeat)pendingRepeat=Math.max(-10,Math.min(10,delta));else{pendingRepeat=0;pendingRelative=Math.max(-3600,Math.min(3600,pendingRelative+delta))}return}return seek(engine.currentTime+delta)}
    const handlers=[
        [back,'click',()=>seekRelative(-10)],
        [forward,'click',()=>seekRelative(10)],
        [bar,'input',()=>{if(valid()&&!bar.disabled)editingBar=true}],
        [bar,'change',()=>{const target=Number(bar.value);editingBar=false;seek(target);refresh()}],
        [bar,'blur',()=>{editingBar=false;refresh()}],
        [bar,'pointercancel',()=>{editingBar=false;refresh()}],
        [toggle,'click',()=>command(()=>engine.paused?engine.play():engine.pause())]
    ];
    function dispose(save=true){
        if(disposed)return;
        if(save)checkpoint(true);
        disposed=true;serial++;cancelAnimationFrame(raf);
        for(const [node,event,fn] of handlers)node.removeEventListener(event,fn);
        bar.disabled=back.disabled=forward.disabled=toggle.disabled=true;
        // The host owns and closes the engine, so it can decide whether a
        // recoverable transport error should reopen the same authorized title.
    }
    for(const [node,event,fn] of handlers)node.addEventListener(event,fn);
    refresh();raf=requestAnimationFrame(loop);
    return {dispose,refresh,seek,seekRelative,releaseRemoteSeek,selectAudio:index=>command(()=>engine.selectAudio(index))};
}
