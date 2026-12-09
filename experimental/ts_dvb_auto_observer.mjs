import {discoverCachedDvbStart} from './ts_dvb_cache_discovery.mjs';
import {DvbSubtitlePipeline} from './dvb_subtitle_pipeline.mjs';
import {CachedSubtitleReader} from './ts_subtitle_cache_reader.mjs';
import {drawDvbOverlay} from './dvb_subtitle_overlay.mjs';

/** Opt-in laboratory observer for a selected DVB service. No network reads.
 * Discovery is throttled and rendering uses only the verified media clock.
 * Cache gaps clear the overlay and permit later reacquisition. */
export class AutomaticDvbObserver {
 constructor(canvas,selectTrack,viewport=()=>null){
  if(typeof selectTrack!=='function'||typeof viewport!=='function')throw Error('Invalid DVB observer');
  Object.assign(this,{canvas,selectTrack,viewport});this.session=null;this.reader=null;
  this.metrics={discoveries:0,acquisitions:0,frames:0,cacheGaps:0};this.status='off';
 }
 start(s){
  this.stop();
  this.session={...s,tracks:s.tracks.slice(),track:null,selected:null,lastProbe:-Infinity,latest:null,end:0};
  const track=this.selectTrack(this.session.tracks);
  if(track){
   const index=this.session.tracks.indexOf(track);
   if(index<0||!this.supports(index)){this.status='unsupported';return;}
   this.select(index,s.epoch);
  }
 }
 supports(index){
  const s=this.session;
  return !!(s&&Number.isInteger(index)&&s.tracks[index]?.kind==='dvb'&&s.packetStride===188&&Number.isInteger(s.videoPid)&&typeof s.readCached==='function'&&typeof s.cachedRanges==='function');
 }
 select(index,epoch){
  const s=this.session;
  if(!s||s.epoch!==epoch)return false;
  if(index!==null&&!this.supports(index))return false;
  if(s.selected===index)return true;
  this.drop(index===null?'off':'waiting');
  s.selected=index;s.track=index===null?null:s.tracks[index];
  s.lastProbe=-Infinity;s.end=0;s.readerEpoch=null;s.anchorTime=null;
  return true;
 }
 get selected(){return this.session?.selected??null;}
 frame(f){
  const s=this.session;if(!s||f.epoch!==s.epoch)return;
  s.latest=f;
 }
 clock(c){
  const s=this.session;if(!s||c.epoch!==s.epoch||!s.latest||!s.track)return;
  const f=s.latest,now=performance.now();
  if(now-s.lastProbe>=500&&(!this.reader||this.reader.session.offset>=s.end-188*64)){
   s.lastProbe=now;this.metrics.discoveries++;
   const r=discoverCachedDvbStart(s.readCached,s.cachedRanges,{videoPid:s.videoPid,videoTimestamp:f.videoTimestamp,mediaSeconds:f.mediaSeconds,track:s.track});
   if(r.status==='candidate'||r.status==='no-acquisition'){
    if(this.reader&&this.reader.session.offset<r.windowStart){this.drop('cache-gap');this.metrics.cacheGaps++;}
    if(!this.reader){
     this.reader=new CachedSubtitleReader(s.readCached,new DvbSubtitlePipeline(this.canvas,s.track));
     s.readerEpoch=this.reader.start(r.status==='candidate'?r.anchor:{...r.anchor,offset:r.windowStart});
     s.anchorTime=f.mediaSeconds;s.initializing=true;this.status='reconstructing';this.metrics.acquisitions++;
    }
    s.end=Math.max(this.reader.session.offset,r.windowEnd);
   }else if(!this.reader)this.status=r.status;
  }
  if(!this.reader)return;
  const p=this.reader.pump(s.end,s.readerEpoch);this.metrics.frames+=p.frames;
  if(p.status==='cache-miss'||p.status==='stale'){this.drop('cache-gap');this.metrics.cacheGaps++;return;}
  // The transport presents a decoded frame up to 15 ms before its PTS
  // (render eligibility: frame.t <= audio clock + .015). When paused, that
  // clock never catches up. Use the same presentation tolerance, plus a
  // rounding margin, and keep the timeline monotonic at the visible anchor.
  const presentationLead=.015001;
  // Do not publish intermediate historical pages before initial replay completes.
  if(s.initializing&&p.status!=='caught-up')return;
  if(c.mediaSeconds+presentationLead>=s.anchorTime){
   this.reader.render(Math.max(c.mediaSeconds,s.anchorTime),s.readerEpoch,this.viewport());
   s.initializing=false;this.status='ready';
  }
 }
 drop(status){
  if(this.reader)this.reader.stop();
  this.reader=null;this.status=status;
 }
 stop(){
  this.drop('off');this.session=null;drawDvbOverlay(this.canvas,null);
 }
}
