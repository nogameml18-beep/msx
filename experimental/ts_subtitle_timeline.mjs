/** Experimental bounded subtitle scheduler. Requires explicit raw video PTS/media time anchor; reset on seek, discontinuity or track change. No player wiring. */
export class SubtitleTimeline {
 constructor({maxBytes=24*1024*1024,maxFrames=64,horizon=120,maxTimeout=255}={}){
  if(!Number.isSafeInteger(maxBytes)||maxBytes<1||maxBytes>64*1024*1024||!Number.isInteger(maxFrames)||maxFrames<1||maxFrames>256||!Number.isFinite(horizon)||horizon<=0||horizon>3600||!Number.isFinite(maxTimeout)||maxTimeout<=0||maxTimeout>255)throw Error('Invalid subtitle timeline policy');
  Object.assign(this,{maxBytes,maxFrames,horizon,maxTimeout});this.epoch=0;this.reset();
 }
 reset(){
  this.epoch++;this.anchor=null;this.queue=[];this.active=null;this.bytes=0;this.now=null;return this.epoch;
 }
 setAnchor(rawVideoPts,mediaSeconds,epoch){
  if(epoch!==this.epoch)return false;
  if(!Number.isSafeInteger(rawVideoPts)||rawVideoPts<0||rawVideoPts>=8589934592||!Number.isFinite(mediaSeconds)||mediaSeconds<0)throw Error('Invalid video timestamp anchor');
  if(this.anchor)throw Error('Reset before changing timestamp anchor');
  this.anchor={pts:rawVideoPts,time:mediaSeconds};this.now=mediaSeconds;return true;
 }
 push(frame,epoch){
  if(epoch!==this.epoch||!this.anchor)return false;
  if(!frame?.acquired)return false;
  const {pts90k,timeout,regions}=frame;
  if(!Number.isSafeInteger(pts90k)||pts90k<0||pts90k>=8589934592||!Number.isInteger(timeout)||timeout<0||timeout>255||!Array.isArray(regions)||regions.length>64)throw Error('Invalid subtitle frame');
  const period=8589934592,expected=this.anchor.pts+(this.now-this.anchor.time)*90000;
  const unwrapped=pts90k+Math.round((expected-pts90k)/period)*period;
  const start=this.anchor.time+(unwrapped-this.anchor.pts)/90000;
  if(Math.abs(start-this.now)>this.horizon)return false;
  // Zero timeout is intentionally bounded by the configurable safety ceiling.
  const end=start+(timeout===0?this.maxTimeout:Math.min(timeout,this.maxTimeout));
  let bytes=0;
  for(const r of regions){
   if(!Number.isInteger(r.width)||!Number.isInteger(r.height)||r.width<1||r.height<1||!(r.rgba instanceof Uint8ClampedArray)||r.rgba.length!==r.width*r.height*4)throw Error('Invalid subtitle bitmap');
   bytes+=r.rgba.byteLength;
  }
  if(this.active&&start<=this.active.start)return false;
  const existing=this.queue.findIndex(f=>f.start===start),replaced=existing>=0?this.queue[existing].bytes:0;
  if(this.bytes-replaced+bytes>this.maxBytes||this.queue.length+(existing<0?1:0)>this.maxFrames)return false;
  const cue={start,end,bytes,frame};
  if(existing>=0)this.queue.splice(existing,1);
  this.queue.push(cue);this.queue.sort((a,b)=>a.start-b.start);
  this.bytes+=bytes-replaced;return true;
 }
 tick(mediaSeconds,epoch){
  if(epoch!==this.epoch||!this.anchor)return null;
  if(!Number.isFinite(mediaSeconds)||mediaSeconds<0)throw Error('Invalid media clock');
  if(mediaSeconds<this.now-0.001)throw Error('Reset subtitle timeline on backward seek');
  this.now=Math.max(this.now,mediaSeconds);
  while(this.queue.length&&this.queue[0].start<=this.now){
   if(this.active)this.bytes-=this.active.bytes;
   this.active=this.queue.shift();
  }
  if(!this.active)return null;
  if(this.now>=this.active.end||!this.active.frame.regions.length){
   // Keep only the ordering watermark so expired cues cannot reappear.
   this.bytes-=this.active.bytes;this.active={start:this.active.start,end:this.active.end,bytes:0,frame:{regions:[]}};
   return null;
  }
  return this.active.frame;
 }
}
