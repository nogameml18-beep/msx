/** Laboratory EBU Teletext data-unit parser. EN 300 472 framing.
 * Output is validated packet data, not yet a page or subtitle renderer. */
const codes=[0x15,0x02,0x49,0x5e,0x64,0x73,0x38,0x2f,0xd0,0xc7,0x8c,0x9b,0xa1,0xb6,0xfd,0xea];
function popcount(n){let c=0;for(;n;n&=n-1)c++;return c}
export function reverseTeletextByte(n){
 if(!Number.isInteger(n)||n<0||n>255)throw Error('Invalid byte');
 n=((n&0x55)<<1)|((n>>1)&0x55);n=((n&0x33)<<2)|((n>>2)&0x33);return ((n&15)<<4)|(n>>4);
}
export function decodeHamming84(n){
 if(!Number.isInteger(n)||n<0||n>255)throw Error('Invalid Hamming byte');
 const matches=[];
 for(let i=0;i<16;i++){const distance=popcount(n^codes[i]);if(distance<=1)matches.push({value:i,corrected:distance===1})}
 return matches.length===1?matches[0]:null;
}
export function decodeTeletextParity(n){
 if(!Number.isInteger(n)||n<0||n>255)throw Error('Invalid parity byte');
 return popcount(n)%2===1?n&127:null;
}
export function parseTeletextUnits(bytes){
 if(!(bytes instanceof Uint8Array)||!bytes.length||bytes.length>65535||bytes[0]<0x10||bytes[0]>0x1f)throw Error('Invalid Teletext data identifier');
 const packets=[];let at=1,units=0,rejected=0;
 while(at<bytes.length){
  if(at+2>bytes.length||++units>1425)throw Error('Invalid Teletext unit header');
  const id=bytes[at++],length=bytes[at++],end=at+length;
  if(end>bytes.length)throw Error('Truncated Teletext unit');
  if(id===2||id===3){
   if(length!==44||bytes[at+1]!==0xe4){rejected++;at=end;continue;}
   const data=Uint8Array.from(bytes.subarray(at+2,end),reverseTeletextByte);
   const low=decodeHamming84(data[0]),high=decodeHamming84(data[1]);
   if(!low||!high){rejected++;at=end;continue;}
   const address=low.value|(high.value<<4);
   packets.push({magazine:(address&7)||8,row:address>>3,subtitle:id===3,
    line:bytes[at]&31,firstField:!!(bytes[at]&32),correctedAddress:low.corrected||high.corrected,data:data.slice(2)});
  }else if(id!==255)rejected++;
  at=end;
 }
 return {packets,rejected};
}
