import {scanVideoPts,matchVideoAnchor} from './ts_video_pts.mjs';
import {TsSubtitlePes} from './ts_subtitle_pes.mjs';
import {parseDvbPayload} from './dvb_subtitle_segments.mjs';

/** Lab-only locator within a contiguous cached 188-byte TS window.
 * Returns a candidate acquisition offset, not proof of complete page rendering.
 * Caller must replay from that offset and validate the resulting display set. */
export function locateCachedDvbStart(readCached,{start,end,videoPid,videoTimestamp,mediaSeconds,track}){
 if(typeof readCached!=='function'||!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start<0||start%188||end%188||end<=start||end-start>1048576||track?.kind!=='dvb'||!Number.isInteger(track.compositionPage)||!Number.isInteger(track.ancillaryPage))throw Error('Invalid DVB cache window');
 const bytes=readCached(start,end);
 if(bytes===null)return {status:'cache-miss'};
 if(!(bytes instanceof Uint8Array)||bytes.length!==end-start)throw Error('Invalid cached TS window');
 const anchor=matchVideoAnchor(scanVideoPts(bytes,start,videoPid),videoTimestamp,mediaSeconds);
 if(!anchor)return {status:'unverified-clock'};
 const pes=new TsSubtitlePes(track.pid),period=8589934592;
 let pesOffset=null,acquisition=null,best=null,cc=null,lastPacket=null;
 for(let i=0;i<bytes.length;i+=188){
  const p=bytes.subarray(i,i+188);
  if(p[0]!==71)throw Error('TS sync lost');
  if(((p[1]&31)*256+p[2])!==track.pid)continue;
  const afc=(p[3]>>4)&3,n=p[3]&15;
  if(!afc||(p[1]&128)||(p[3]&192)||((afc&2)&&(5+p[4]>188||(p[4]&&(p[5]&128)))))return {status:'discontinuity'};
  if(!(afc&1))continue;
  if(cc===n&&lastPacket&&p.every((v,j)=>v===lastPacket[j]))continue;
  if(cc!==null&&n!==((cc+1)&15))return {status:'discontinuity'};
  cc=n;lastPacket=p;
  if(p[1]&64)pesOffset=start+i;
  const item=pes.push(p);
  if(!item||pesOffset===null)continue;
  const delta=((item.pts90k-anchor.rawVideoPts+period*1.5)%period)-period/2;
  const time=mediaSeconds+delta/90000;
  for(const seg of parseDvbPayload(item.payload,track.compositionPage,track.ancillaryPage)){
   if(seg.kind==='page'){
    if(seg.state===3)return {status:'unsupported-page'};
    if(seg.state===1||seg.state===2)acquisition={offset:pesOffset,time};
   }else if(seg.kind==='end'&&acquisition){
    if(acquisition.time<=mediaSeconds+.000023&&(!best||acquisition.time>best.time))best=acquisition;
    acquisition=null;
   }
  }
 }
 return best?{status:'candidate',anchor:{...anchor,offset:best.offset},acquisitionTime:best.time,videoOffset:anchor.offset,end}:{status:'no-acquisition',anchor};
}
