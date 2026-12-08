/** Experimental bounded DVB pixel decoder, 2/4/8-bit strings and upward maps. Implemented from ETSI EN 300 743 v1.4.1 sections 7.2.5.2, 10 and 11. No region compositor or timeline. */
export function decodeDvbField(bytes,width,maxLines,depth,{nonModifying=false}={}){
 if(!(bytes instanceof Uint8Array)||![2,4,8].includes(depth)||!Number.isInteger(width)||!Number.isInteger(maxLines)||width<1||maxLines<1||width>4096||maxLines>2160||width*maxLines>4194304)throw Error('Invalid DVB field bounds');
 const pixels=new Uint8Array(width*maxLines),coverage=new Uint8Array(pixels.length);
 let bit=0,x=0,y=0,m24=[0,7,8,15],m28=[0,119,136,255],m48=Array.from({length:16},(_,i)=>i*17);
 const read=n=>{if(bit+n>bytes.length*8)throw Error('Truncated DVB pixel data');let v=0;while(n--){v=v*2+((bytes[bit>>3]>>(7-(bit&7)))&1);bit++;}return v;};
 const draw=(c,n,sourceDepth)=>{
  if(y>=maxLines||x+n>width)throw Error('DVB pixel overflow');
  const mapped=sourceDepth===depth?c:sourceDepth===2?(depth===4?m24[c]:m28[c]):m48[c];
  if(!(nonModifying&&c===1)){pixels.fill(mapped,y*width+x,y*width+x+n);coverage.fill(1,y*width+x,y*width+x+n);}
  x+=n;
 };
 while(bit<bytes.length*8){
  const cmd=read(8);
  if(cmd===240){if(y>=maxLines)throw Error('DVB line overflow');y++;x=0;continue;}
  if(cmd===32){m24=Array.from({length:4},()=>read(4));continue;}
  if(cmd===33){m28=Array.from({length:4},()=>read(8));continue;}
  if(cmd===34){m48=Array.from({length:16},()=>read(8));continue;}
  const sourceDepth=cmd===16?2:cmd===17?4:cmd===18?8:0;
  if(!sourceDepth||sourceDepth>depth||y>=maxLines)throw Error('Unsupported DVB pixel block');
  for(;;){
   let c=read(sourceDepth),n=1;
   if(!c){
    if(sourceDepth===2){
     if(read(1)){n=3+read(3);c=read(2);}
     else if(read(1))n=1;
     else {const mode=read(2);if(mode===0)break;if(mode===1)n=2;else{n=(mode===2?12:29)+read(mode===2?4:8);c=read(2);}}
    }else if(sourceDepth===4){
     if(!read(1)){const v=read(3);if(!v)break;n=2+v;}
     else if(!read(1)){n=4+read(2);c=read(4);}
     else {const mode=read(2);if(mode<2)n=mode+1;else{n=(mode===2?9:25)+read(mode===2?4:8);c=read(4);}}
    }else{
     const flags=read(8);n=flags&127;
     if(flags&128){if(n<3)throw Error('Invalid DVB colored run');c=read(8);}
     else if(!n)break;
    }
   }
   draw(c,n,sourceDepth);
  }
  const padding=(8-(bit&7))&7;if(padding&&read(padding)!==0)throw Error('Invalid DVB stuffing');
 }
 return {pixels,coverage,lines:y+(x?1:0)};
}
