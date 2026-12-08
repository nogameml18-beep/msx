/** Experimental DVB subtitle segment parser and 8-bit field decoder. Subset only; no compositor or timeline. Syntax reference: ETSI EN 300 743. */
export function parseDvbPayload(bytes, compositionPage, ancillaryPage=compositionPage) {
  if(!(bytes instanceof Uint8Array)||bytes.length<3||bytes.length>65535||bytes[0]!==0x20||bytes[1]!==0)throw Error('Invalid DVB payload');
  const u16=(b,i)=>b[i]*256+b[i+1], segments=[];
  let p=2;
  while(p<bytes.length){
    if(bytes[p]===255){if(!bytes.subarray(p).every(v=>v===255))throw Error('Invalid DVB stuffing');return segments;}
    if(bytes[p]!==15||p+6>bytes.length)throw Error('Invalid DVB segment header');
    const type=bytes[p+1],page=u16(bytes,p+2),n=u16(bytes,p+4);
    p+=6;if(p+n>bytes.length)throw Error('Truncated DVB segment');
    const b=bytes.subarray(p,p+n);p+=n;
    if(page!==compositionPage&&page!==ancillaryPage)continue;
    if(type===0x10&&page===compositionPage){
      if(n<2||(n-2)%6)throw Error('Invalid page composition');
      const regions=[];
      for(let i=2;i<n;i+=6)regions.push({id:b[i],x:u16(b,i+2),y:u16(b,i+4)});
      segments.push({kind:'page',page,timeout:b[0],version:b[1]>>4,state:(b[1]>>2)&3,regions});
    }else if(type===0x13){
      if(n<3)throw Error('Invalid object header');
      const id=u16(b,0),version=b[2]>>4,coding=(b[2]>>2)&3,nonModifying=!!(b[2]&2);
      if(coding!==0){segments.push({kind:'unsupported-object',page,id,coding});continue;}
      if(n<7)throw Error('Invalid bitmap object');
      const topLength=u16(b,3),bottomLength=u16(b,5);
      if(7+topLength+bottomLength>n)throw Error('Truncated bitmap object');
      segments.push({kind:'bitmap',page,id,version,nonModifying,top:b.slice(7,7+topLength),bottom:b.slice(7+topLength,7+topLength+bottomLength)});
    }else if(type===0x80&&page===compositionPage){
      if(n!==0)throw Error('Invalid end of display set');
      segments.push({kind:'end',page});
    }else segments.push({kind:'raw',page,type,data:b.slice()});
  }
  throw Error('Missing DVB end marker');
}
export function decodeDvb8BitField(bytes,width,maxLines) {
  if(!(bytes instanceof Uint8Array)||!Number.isInteger(width)||!Number.isInteger(maxLines)||width<1||maxLines<1||width>4096||maxLines>2160||width*maxLines>4194304)throw Error('Invalid field bounds');
  const pixels=new Uint8Array(width*maxLines),coverage=new Uint8Array(pixels.length);
  let i=0,x=0,y=0;
  function read(){if(i>=bytes.length)throw Error('Truncated pixel string');return bytes[i++];}
  while(i<bytes.length){
    const command=read();
    if(command===0xf0){if(y>=maxLines)throw Error('Too many DVB lines');y++;x=0;continue;}
    if(command!==0x12)throw Error('Unsupported pixel coding');
    if(y>=maxLines)throw Error('Too many DVB lines');
    for(;;){
      let color=read(),run=1;
      if(color===0){const flags=read();run=flags&127;if(flags&128){if(!run)throw Error('Invalid colored run');color=read();}else if(!run)break;}
      if(x+run>width)throw Error('Pixel run exceeds region');
      const start=y*width+x;pixels.fill(color,start,start+run);coverage.fill(1,start,start+run);x+=run;
    }
  }
  return {pixels,coverage,lines:y+(x>0?1:0)};
}
