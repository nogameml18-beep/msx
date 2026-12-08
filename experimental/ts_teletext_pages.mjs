import {decodeHamming84,decodeTeletextParity,parseTeletextUnits} from './ts_teletext_units.mjs';

/** Level 1 page assembly only. Keeps raw 7-bit character/control codes so
 * national character sets and boxed text can be decoded separately.
 * Conservative initial acquisition: requires a valid erase-page header. */
export function parseTeletextHeader(packet){
 if(packet?.row!==0||!(packet.data instanceof Uint8Array)||packet.data.length!==40)return null;
 const n=Array.from(packet.data.subarray(0,8),decodeHamming84);
 if(n.some(v=>!v))return null;
 const h=n.map(v=>v.value),page=h[0]|h[1]<<4;
 return {magazine:packet.magazine,page,subcode:h[2]|(h[3]&7)<<4|h[4]<<7|(h[5]&3)<<11,
  erase:!!(h[3]&8),subtitle:!!(h[5]&8),inhibit:!!(h[6]&8),serial:!!(h[7]&1),
  nationalOption:h[7]>>1,corrected:n.some(v=>v.corrected)};
}
export class TeletextPageAssembler{
 constructor(track){
  if(track?.kind!=='teletext'||!Number.isInteger(track.magazine)||track.magazine<1||track.magazine>8||!Number.isInteger(track.page)||track.page<0||track.page>0x99||(track.page&15)>9)throw Error('Invalid Teletext service');
  this.magazine=track.magazine;this.page=track.page;this.reset();
 }
 reset(){this.active=null;this.state=null;}
 push(payload,pts90k){
  if(!Number.isSafeInteger(pts90k)||pts90k<0||pts90k>=8589934592)throw Error('Invalid Teletext PTS');
  const {packets,rejected}=parseTeletextUnits(payload),pages=[];
  // Invalid units may hide an intervening header: never mix uncertain pages.
  if(rejected){this.reset();return [];}
  for(const p of packets){
   if(p.row===0){
    const h=parseTeletextHeader(p);
    if(!h){if(this.active?.serial||p.magazine===this.magazine)this.reset();continue;}
    if(this.active&&(this.active.serial||h.magazine===this.magazine)){
     const frame=this.finish();if(frame)pages.push(frame);
    }
    if(h.magazine!==this.magazine)continue;
    if(h.page!==this.page||!h.subtitle||h.inhibit){this.active=null;this.state=null;continue;}
    if(h.erase){this.state={subcode:h.subcode,nationalOption:h.nationalOption,rows:new Map()};}
    else if(!this.state||this.state.subcode!==h.subcode||this.state.nationalOption!==h.nationalOption){this.state=null;}
    this.active=this.state?{pts90k,serial:h.serial,dirty:h.erase}:null;
   }else if(this.active&&p.magazine===this.magazine&&p.subtitle&&p.row>=1&&p.row<=25){
    const row=Array.from(p.data,decodeTeletextParity);
    if(row.some(v=>v===null)){this.reset();continue;}
    this.state.rows.set(p.row,Uint8Array.from(row));this.active.dirty=true;
   }
  }
  return pages;
 }
 finish(){
  const a=this.active,s=this.state;this.active=null;
  if(!a||!s||!a.dirty)return null;
  return {pts90k:a.pts90k,magazine:this.magazine,page:this.page,subcode:s.subcode,nationalOption:s.nationalOption,rows:[...s.rows].sort((x,y)=>x[0]-y[0]).map(([row,codes])=>({row,codes:codes.slice()}))};
 }
}
