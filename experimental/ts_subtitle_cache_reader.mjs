/** Lab adapter for aligned 188-byte packets. Caller supplies a verified start offset, raw video PTS and safe upper read boundary. Cache misses never skip bytes or cause network I/O. */
export class CachedSubtitleReader {
 constructor(readCached,pipeline,{packetsPerRead=64,maxPacketsPerPump=512}={}){
  if(typeof readCached!=='function'||!pipeline||!Number.isInteger(packetsPerRead)||packetsPerRead<1||packetsPerRead>1024||!Number.isInteger(maxPacketsPerPump)||maxPacketsPerPump<1||maxPacketsPerPump>4096)throw Error('Invalid subtitle cache reader');
  Object.assign(this,{readCached,pipeline,packetsPerRead,maxPacketsPerPump});this.session=null;
 }
 start({offset,rawVideoPts,mediaSeconds}){
  if(!Number.isSafeInteger(offset)||offset<0||offset%188!==0)throw Error('Unaligned MPEG-TS start');
  const epoch=this.pipeline.start(rawVideoPts,mediaSeconds);
  this.session={epoch,offset};return epoch;
 }
 stop(){
  this.session=null;this.pipeline.reset();
 }
 pump(end,epoch){
  const s=this.session;
  if(!s||s.epoch!==epoch)return {status:'stale',packets:0,frames:0};
  if(!Number.isSafeInteger(end)||end<s.offset)throw Error('Invalid subtitle read boundary');
  let packets=0,frames=0;
  try{
   while(s.offset+188<=end&&packets<this.maxPacketsPerPump){
    let count=Math.min(this.packetsPerRead,this.maxPacketsPerPump-packets,Math.floor((end-s.offset)/188)),bytes=null;
    // A missing following block must not prevent consuming earlier available packets.
    while(count>0){
     bytes=this.readCached(s.offset,s.offset+count*188);
     if(bytes!==null)break;
     count=Math.floor(count/2);
    }
    if(!count)return {status:'cache-miss',packets,frames,offset:s.offset};
    if(!(bytes instanceof Uint8Array)||bytes.length!==count*188)throw Error('Invalid cached subtitle bytes');
    const r=this.pipeline.feed(bytes,s.offset,epoch);
    if(!r.accepted){this.stop();return {status:'stale',packets,frames};}
    s.offset+=bytes.length;packets+=count;frames+=r.frames;
   }
   return {status:s.offset+188<=end?'budget':'caught-up',packets,frames,offset:s.offset};
  }catch(e){this.stop();throw e;}
 }
 render(mediaSeconds,epoch,viewport=null){
  return this.session?.epoch===epoch?this.pipeline.render(mediaSeconds,epoch,viewport):false;
 }
}
