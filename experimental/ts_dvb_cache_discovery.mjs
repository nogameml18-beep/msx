import {scanVideoPts,matchVideoAnchor} from './ts_video_pts.mjs';
import {locateCachedDvbStart} from './ts_dvb_seek_locator.mjs';

/** Experimental discovery across the actual cache snapshot. Does not fetch,
 * guess byte offsets from bitrate, or assume that a DVB acquisition exists.
 * Work is bounded by the range source's 8 MiB cache budget. */
export function discoverCachedDvbStart(readCached,cachedRanges,{videoPid,videoTimestamp,mediaSeconds,track}){
 if(typeof readCached!=='function'||typeof cachedRanges!=='function')throw Error('Invalid cache access');
 const ranges=cachedRanges();
 if(!Array.isArray(ranges)||ranges.length>256)throw Error('Invalid cache snapshot');
 const candidates=new Map(),aligned=[];
 let total=0,previousEnd=0;
 const stride=188,chunk=2048*stride,overlap=32*stride,limit=Math.floor(1048576/stride)*stride;
 for(const r of ranges){
  if(!Number.isSafeInteger(r.start)||!Number.isSafeInteger(r.end)||r.start<previousEnd||r.end<=r.start)throw Error('Invalid cached range');
  previousEnd=r.end;total+=r.end-r.start;
  if(total>8388608)throw Error('Cache discovery budget exceeded');
  const start=Math.ceil(r.start/stride)*stride,end=Math.floor(r.end/stride)*stride;
  if(end<=start)continue;
  aligned.push({start,end});
  for(let a=start;a<end;){
   const b=Math.min(end,a+chunk),bytes=readCached(a,b);
   if(bytes===null)return {status:'cache-miss'};
   if(!(bytes instanceof Uint8Array)||bytes.length!==b-a)throw Error('Invalid cached range bytes');
   for(const m of scanVideoPts(bytes,a,videoPid)){
    if(matchVideoAnchor([m],videoTimestamp,mediaSeconds))candidates.set(m.offset,m);
   }
   if(b===end)break;
   a=b-overlap;
  }
 }
 if(candidates.size!==1)return {status:candidates.size?'ambiguous-clock':'unverified-clock'};
 const match=[...candidates.values()][0],range=aligned.find(r=>r.start<=match.offset&&r.end>match.offset);
 const start=Math.max(range.start,match.offset-Math.floor(limit*.75/stride)*stride);
 const end=Math.min(range.end,start+limit);
 const located=locateCachedDvbStart(readCached,{start,end,videoPid,videoTimestamp,mediaSeconds,track});
 return {...located,windowStart:start,windowEnd:end,videoOffset:match.offset};
}
