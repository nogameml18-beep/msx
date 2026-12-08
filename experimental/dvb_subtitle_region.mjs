/** Experimental classic DVB region compositor and default palettes. ETSI EN 300 743 V1.6.1, tables 36–38. No page timeline, DDS or progressive/HDR objects. */
export function defaultDvbColor(depth,index){
 if(![2,4,8].includes(depth)||!Number.isInteger(index)||index<0||index>=2**depth)throw Error('Invalid DVB palette index');
 if(index===0)return [0,0,0,0];
 if(depth===2){const value=[0,255,0,128][index];return [value,value,value,255];}
 const bits=[0,1,2].map(b=>(index>>b)&1);
 if(depth===4)return [...bits.map(b=>b*(index&8?128:255)),255];
 if(index<8)return [...bits.map(b=>255*b),64];
 const high=[4,5,6].map(b=>(index>>b)&1), mode=index&136;
 const rgb=bits.map((b,i)=>Math.round(mode&128?(mode&8?0:127.5)+42.5*b+85*high[i]:85*b+170*high[i]));
 return [...rgb,mode===8?128:255];
}
export function parseDvbRegion(b){
 if(!(b instanceof Uint8Array)||b.length<10)throw Error('Truncated DVB region');
 const word=i=>b[i]*256+b[i+1],width=word(2),height=word(4),depth=[0,2,4,8][(b[6]>>2)&7];
 if(!depth||!width||!height||width>4096||height>2160||width*height>4194304)throw Error('Invalid DVB region bounds');
 const objects=[];
 for(let i=10;i<b.length;){
  if(i+6>b.length||objects.length>=256)throw Error('Invalid DVB region objects');
  const id=word(i),type=b[i+2]>>6,provider=(b[i+2]>>4)&3,x=word(i+2)&4095,y=word(i+4)&4095;i+=6;
  if(type===1||type===2){if(i+2>b.length)throw Error('Truncated character colors');i+=2;}
  if(type!==0||provider>1||x>=width||y>=height)throw Error('Unsupported DVB region object');
  objects.push({id,provider,x,y});
 }
 return {id:b[0],version:b[1]>>4,fill:!!(b[1]&8),width,height,depth,clutId:b[7],background:depth===8?b[8]:depth===4?b[9]>>4:(b[9]>>2)&3,objects};
}
export function composeDvbRegion(region,objects,clut,decode,defaultColor,previous=null){
 const {width:w,height:h,depth:d}=region;
 if(!Number.isInteger(w)||!Number.isInteger(h)||w<1||h<1||w>4096||h>2160||w*h>4194304||![2,4,8].includes(d)||!Array.isArray(region.objects)||region.objects.length>256||!(objects instanceof Map))throw Error('Invalid composition bounds');
 const color=i=>clut?.entries?.get(d+':'+i)||defaultColor(d,i);
 const rgba=new Uint8ClampedArray(w*h*4),indices=new Uint16Array(w*h).fill(256);
 if(region.fill)indices.fill(region.background);
 else if(previous){if(previous.width!==w||previous.height!==h||previous.depth!==d||!(previous.indices instanceof Uint16Array)||previous.indices.length!==indices.length)throw Error('Incompatible previous region');indices.set(previous.indices);}
 let work=0;
 for(const pos of region.objects){
  const o=objects.get(pos.id);
  if(!o||o.kind!=='bitmap')throw Error('Missing supported DVB object');
  if(!Number.isInteger(pos.x)||!Number.isInteger(pos.y)||pos.x<0||pos.y<0||pos.x>=w||pos.y>=h)throw Error('Invalid object position');
  const ow=w-pos.x,oh=h-pos.y;work+=ow*oh;
  if(work>8388608)throw Error('DVB composition work limit');
  if(oh===1&&o.bottom.length)throw Error('Unexpected bottom field');
  const opt={nonModifying:o.nonModifying};
  const even=decode(o.top,ow,Math.ceil(oh/2),d,opt);
  const odd=oh>1?(o.bottom.length?decode(o.bottom,ow,Math.floor(oh/2),d,opt):even):null;
  for(let y=0;y<oh;y++){
   const f=y%2?odd:even,base=Math.floor(y/2)*ow;
   for(let x=0;x<ow;x++)if(f.coverage[base+x])indices[(pos.y+y)*w+pos.x+x]=f.pixels[base+x];
  }
 }
 for(let i=0;i<indices.length;i++)if(indices[i]!==256)rgba.set(color(indices[i]),i*4);
 return {width:w,height:h,depth:d,indices,rgba};
}
