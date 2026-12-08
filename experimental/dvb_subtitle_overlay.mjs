/** Isolated canvas overlay for decoded DVB pages. Does not modify the video canvas or playback state. */
export function drawDvbOverlay(canvas,frame,viewport=null){
 const ctx=canvas.getContext('2d');if(!ctx)throw Error('Subtitle canvas unavailable');
 if(!Number.isInteger(canvas.width)||!Number.isInteger(canvas.height)||canvas.width<1||canvas.height<1||canvas.width*canvas.height>8294400)throw Error('Invalid overlay dimensions');
 const v=viewport||{x:0,y:0,width:canvas.width,height:canvas.height};
 if(![v.x,v.y,v.width,v.height].every(Number.isFinite)||v.width<=0||v.height<=0)throw Error('Invalid video viewport');
 ctx.clearRect(0,0,canvas.width,canvas.height);
 if(!frame)return;
 if(!Number.isInteger(frame.width)||!Number.isInteger(frame.height)||frame.width<1||frame.height<1||frame.width*frame.height>4194304||!Array.isArray(frame.regions)||frame.regions.length>64)throw Error('Invalid DVB frame');
 let area=0;
 for(const r of frame.regions){
  if(![r.x,r.y,r.width,r.height].every(Number.isInteger)||r.x<0||r.y<0||r.width<1||r.height<1||r.x+r.width>frame.width||r.y+r.height>frame.height||!(r.rgba instanceof Uint8ClampedArray)||r.rgba.length!==r.width*r.height*4)throw Error('Invalid DVB region');
  area+=r.width*r.height;if(area>4194304)throw Error('Subtitle overlay area limit');
 }
 const scratch=canvas.ownerDocument.createElement('canvas');
 ctx.save();
 try{
  ctx.imageSmoothingEnabled=false;
  for(const r of frame.regions){
   scratch.width=r.width;scratch.height=r.height;
   const sc=scratch.getContext('2d');sc.putImageData(new ImageData(r.rgba,r.width,r.height),0,0);
   ctx.drawImage(scratch,v.x+r.x*v.width/frame.width,v.y+r.y*v.height/frame.height,r.width*v.width/frame.width,r.height*v.height/frame.height);
  }
 }catch(e){ctx.clearRect(0,0,canvas.width,canvas.height);throw e}
 finally{ctx.restore();scratch.width=1;scratch.height=1;}
}
export function videoViewport(w,h,sourceWidth,sourceHeight,fit='contain'){
 if(![w,h,sourceWidth,sourceHeight].every(n=>Number.isFinite(n)&&n>0)||!['contain','cover','fill'].includes(fit))throw Error('Invalid video geometry');
 if(fit==='fill')return {x:0,y:0,width:w,height:h};
 const scale=(fit==='contain'?Math.min:Math.max)(w/sourceWidth,h/sourceHeight);
 return {x:(w-sourceWidth*scale)/2,y:(h-sourceHeight*scale)/2,width:sourceWidth*scale,height:sourceHeight*scale};
}
