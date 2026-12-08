import {TsSubtitlePes} from './ts_subtitle_pes.mjs';
import {DvbPageDecoder} from './dvb_subtitle_page.mjs';
import {parseDvbPayload} from './dvb_subtitle_segments.mjs';
import {parseDvbClut} from './dvb_subtitle_clut.mjs';
import {parseDvbRegion,composeDvbRegion,defaultDvbColor} from './dvb_subtitle_region.mjs';
import {decodeDvbField} from './dvb_subtitle_pixels.mjs';
import {SubtitleTimeline} from './ts_subtitle_timeline.mjs';
import {drawDvbOverlay} from './dvb_subtitle_overlay.mjs';

/** Lab-only pipeline. Caller must supply sequential, packet-aligned source bytes
 * and a verified raw video PTS/media-time anchor after every seek. */
export class DvbSubtitlePipeline {
 constructor(canvas,track,policy={}){
  if(track?.kind!=='dvb')throw Error('Unsupported subtitle service');
  this.canvas=canvas;this.pid=track.pid;
  this.pes=new TsSubtitlePes(track.pid);
  this.page=new DvbPageDecoder(track.compositionPage,track.ancillaryPage,{parse:parseDvbPayload,clut:parseDvbClut,region:parseDvbRegion,compose:composeDvbRegion,defaultColor:defaultDvbColor,decode:decodeDvbField});
  this.timeline=new SubtitleTimeline(policy);
  this.reset();
 }
 reset(){
  this.pes.reset();this.page.reset();this.epoch=this.timeline.reset();this.offset=null;this.last=null;this.viewportKey=null;this.cc=null;this.packet=null;this.failed=false;
  drawDvbOverlay(this.canvas,null);return this.epoch;
 }
 start(rawVideoPts,mediaSeconds){
  const epoch=this.reset();this.timeline.setAnchor(rawVideoPts,mediaSeconds,epoch);return epoch;
 }
 feed(bytes,offset,epoch){
  if(epoch!==this.epoch||this.failed||!this.timeline.anchor)return {accepted:false,frames:0};
  try{
   if(!(bytes instanceof Uint8Array)||!bytes.length||bytes.length%188||bytes.length>1048576||!Number.isSafeInteger(offset)||offset<0||!Number.isSafeInteger(offset+bytes.length)||(this.offset!==null&&offset!==this.offset))throw Error('Noncontiguous aligned subtitle source required');
   let frames=0;
   for(let i=0;i<bytes.length;i+=188){
    const p=bytes.subarray(i,i+188);
    if(p[0]!==71)throw Error('TS alignment lost');
    if(((p[1]&31)*256+p[2])!==this.pid)continue;
    const afc=(p[3]>>4)&3,cc=p[3]&15,discontinuity=!!((afc&2)&&p[4]&&p[5]&128);
    if((p[1]&128)||(p[3]&192)||!afc||((afc&2)&&5+p[4]>188)||discontinuity)throw Error('Subtitle transport discontinuity');
    if(!(afc&1))continue;
    if(this.cc!==null&&cc===this.cc&&this.packet&&p.every((v,j)=>v===this.packet[j]))continue;
    if(this.cc!==null&&cc!==((this.cc+1)&15))throw Error('Subtitle packet loss');
    this.cc=cc;this.packet=p.slice();
    const pes=this.pes.push(p);
    if(!pes)continue;
    for(const frame of this.page.push(pes.payload,pes.pts90k)){
     if(!frame.acquired)continue;
     if(!this.timeline.push(frame,epoch))throw Error('Subtitle schedule rejected frame');
     frames++;
    }
   }
   this.offset=offset+bytes.length;return {accepted:true,frames};
  }catch(e){this.reset();this.failed=true;throw e;}
 }
 render(mediaSeconds,epoch,viewport=null){
  if(epoch!==this.epoch||this.failed)return false;
  try{
   const frame=this.timeline.tick(mediaSeconds,epoch),key=JSON.stringify([this.canvas.width,this.canvas.height,viewport]);
   if(frame!==this.last||key!==this.viewportKey){
    drawDvbOverlay(this.canvas,frame,viewport);this.last=frame;this.viewportKey=key;
   }
   return !!frame;
  }catch(e){this.reset();this.failed=true;throw e;}
 }
}
