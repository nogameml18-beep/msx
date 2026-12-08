/** Experimental explicit DVB CLUT and interlaced 8-bit object compositor. Missing/default palettes and other coding depths are not supported yet. */
export function parseDvbClut(data){
  if(!(data instanceof Uint8Array)||data.length<2||data.length>65535)throw Error('Invalid CLUT');
  const entries=new Map(), clamp=x=>Math.max(0,Math.min(255,Math.round(x)));
  let p=2;
  while(p<data.length){
    if(p+2>data.length)throw Error('Truncated CLUT header');
    const index=data[p++],flags=data[p++],depths=flags&224;
    if(!depths)throw Error('Missing CLUT depth');
    let y,cr,cb,t;
    if(flags&1){
      if(p+4>data.length)throw Error('Truncated full CLUT entry');
      [y,cr,cb,t]=data.subarray(p,p+4);p+=4;
    }else{
      if(p+2>data.length)throw Error('Truncated reduced CLUT entry');
      const v=data[p]*256+data[p+1];p+=2;
      y=((v>>10)&63)*4;cr=((v>>6)&15)*16;cb=((v>>2)&15)*16;t=(v&3)*64;
    }
    const l=1.164383*(y-16),r=cr-128,b=cb-128;
    const rgba=y===0?[0,0,0,0]:[clamp(l+1.596027*r),clamp(l-0.391762*b-0.812968*r),clamp(l+2.017232*b),255-t];
    for(const [depth,mask,max] of [[2,128,3],[4,64,15],[8,32,255]]){
      if(!(depths&mask))continue;
      if(index>max)throw Error('CLUT index outside depth');
      entries.set(depth+':'+index,rgba);
    }
  }
  return {id:data[0],version:data[1]>>4,entries};
}
export function composeDvb8BitObject(object,width,height,clut,decode){
  if(object?.kind!=='bitmap'||!(object.top instanceof Uint8Array)||!(object.bottom instanceof Uint8Array)||!Number.isInteger(width)||!Number.isInteger(height)||width<1||height<1||width>4096||height>2160||width*height>4194304||!(clut?.entries instanceof Map))throw Error('Invalid bitmap composition');
  if(height===1&&object.bottom.length)throw Error('Unexpected bottom field');
  const even=decode(object.top,width,Math.ceil(height/2));
  const odd=height>1?(object.bottom.length?decode(object.bottom,width,Math.floor(height/2)):even):null;
  const rgba=new Uint8ClampedArray(width*height*4),coverage=new Uint8Array(width*height);
  for(let y=0;y<height;y++){
    const f=y%2?odd:even;
    for(let x=0;x<width;x++){
      const src=Math.floor(y/2)*width+x,dst=y*width+x;
      if(!f.coverage[src]||(object.nonModifying&&f.pixels[src]===1))continue;
      const color=clut.entries.get('8:'+f.pixels[src]);
      if(!color)throw Error('Missing explicit palette entry');
      rgba.set(color,dst*4);coverage[dst]=1;
    }
  }
  return {width,height,rgba,coverage};
}
