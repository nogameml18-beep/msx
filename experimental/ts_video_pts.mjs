/** Bounded 188-byte TS video PES probe. Matches raw PTS to an independently observed decoder timestamp; refuses ambiguous matches. No I/O. */
export function scanVideoPts(bytes,absoluteOffset,videoPid){
 if(!(bytes instanceof Uint8Array)||!bytes.length||bytes.length%188||bytes.length>1048576||!Number.isSafeInteger(absoluteOffset)||absoluteOffset<0||absoluteOffset%188||!Number.isSafeInteger(absoluteOffset+bytes.length)||!Number.isInteger(videoPid)||videoPid<32||videoPid>=8191)throw Error('Invalid TS video probe');
 const matches=[];let pending=null,last=null,lastPacket=null;
 for(let i=0;i<bytes.length;i+=188){
  const p=bytes.subarray(i,i+188);
  if(p[0]!==71)throw Error('TS sync lost');
  if(((p[1]&31)*256+p[2])!==videoPid)continue;
  const afc=(p[3]>>4)&3,cc=p[3]&15,start=!!(p[1]&64);
  if((p[1]&128)||(p[3]&192)||!afc)throw Error('Invalid video TS packet');
  let off=4;
  if(afc&2){off=5+p[4];if(off>188||((afc&1)&&off===188))throw Error('Invalid adaptation field');if(p[4]&&(p[5]&128))throw Error('Video clock discontinuity');}
  if(!(afc&1))continue;
  if(last!==null){
   if(cc===last&&lastPacket&&p.every((v,j)=>v===lastPacket[j]))continue;
   if(cc!==((last+1)&15))throw Error('Video packet continuity lost');
  }
  last=cc;lastPacket=p;
  if(start)pending={offset:absoluteOffset+i,header:[]};
  if(!pending)continue;
  for(let j=off;j<188&&pending.header.length<19;j++)pending.header.push(p[j]);
  const h=pending.header;
  if(h.length>=9){
   const flags=h[7]>>6,needed=flags===3?19:14;
   if(h[0]!==0||h[1]!==0||h[2]!==1||(h[3]&240)!==224||(h[6]&192)!==128||![2,3].includes(flags)||h[8]<needed-9){pending=null;continue;}
   if(h.length<needed)continue;
   const validStamp=(i,prefix)=>(h[i]>>4)===prefix&&(h[i]&1)&&(h[i+2]&1)&&(h[i+4]&1);
   if(!validStamp(9,flags)||(flags===3&&!validStamp(14,1))){pending=null;continue;}
   const pts90k=(h[9]&14)*536870912+h[10]*4194304+(h[11]&254)*16384+h[12]*128+(h[13]>>1);
   matches.push({offset:pending.offset,pts90k});pending=null;
   if(matches.length>=4096)throw Error('Too many video timestamps');
  }
 }
 return matches;
}
export function matchVideoAnchor(matches,videoTimestamp,mediaSeconds,toleranceTicks=2){
 if(!Array.isArray(matches)||matches.length>4096||!Number.isFinite(videoTimestamp)||!Number.isFinite(mediaSeconds)||mediaSeconds<0||!Number.isInteger(toleranceTicks)||toleranceTicks<0||toleranceTicks>90)throw Error('Invalid video anchor input');
 const period=8589934592,ticks=Math.round(videoTimestamp*90000);
 if(!Number.isSafeInteger(ticks))throw Error('Invalid video timestamp');
 const raw=((ticks%period)+period)%period;
 const candidates=matches.filter(m=>Number.isSafeInteger(m.offset)&&m.offset>=0&&m.offset%188===0&&Number.isSafeInteger(m.pts90k)&&m.pts90k>=0&&m.pts90k<period&&Math.min(Math.abs(m.pts90k-raw),period-Math.abs(m.pts90k-raw))<=toleranceTicks);
 return candidates.length===1?{offset:candidates[0].offset,rawVideoPts:candidates[0].pts90k,mediaSeconds}:null;
}
