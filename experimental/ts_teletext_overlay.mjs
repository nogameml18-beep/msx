/** Experimental Teletext Level 1 overlay. No HTML injection or video mutation.
 * Draws decoded, boxed cells on a separate canvas using a local monospace font.
 * This is a readable approximation, not a pixel-perfect broadcast glyph ROM. */
const colors=['#000000','#ff0000','#00ff00','#ffff00','#0000ff','#ff00ff','#00ffff','#ffffff'];
export function drawTeletextOverlay(canvas,page,viewport=null){
 const ctx=canvas.getContext('2d');if(!ctx)throw Error('Teletext canvas unavailable');
 if(!Number.isInteger(canvas.width)||!Number.isInteger(canvas.height)||canvas.width<1||canvas.height<1||canvas.width*canvas.height>8294400)throw Error('Invalid overlay size');
 ctx.clearRect(0,0,canvas.width,canvas.height);
 if(!page)return;
 const v=viewport||{x:0,y:0,width:canvas.width,height:canvas.height};
 if(![v.x,v.y,v.width,v.height].every(Number.isFinite)||v.width<=0||v.height<=0||!Array.isArray(page.rows)||page.rows.length>25)throw Error('Invalid Teletext overlay');
 let last=0;
 for(const r of page.rows){
  if(!Number.isInteger(r.row)||r.row<=last||r.row>25||!Array.isArray(r.cells)||r.cells.length>40)throw Error('Invalid Teletext row');
  last=r.row;let col=-1;
  for(const c of r.cells){
   if(!Number.isInteger(c.col)||c.col<=col||c.col>=40||typeof c.text!=='string'||Array.from(c.text).length!==1||!Number.isInteger(c.fg)||c.fg<0||c.fg>7||!Number.isInteger(c.bg)||c.bg<0||c.bg>7||![1,2].includes(c.height)||r.row+c.height-1>25)throw Error('Invalid Teletext cell');
   col=c.col;
  }
 }
 const cw=v.width/40,ch=v.height/25;
 ctx.save();
 try{
  ctx.beginPath();ctx.rect(v.x,v.y,v.width,v.height);ctx.clip();
  ctx.textAlign='center';ctx.textBaseline='middle';
  for(const r of page.rows)for(const c of r.cells){
   const x=v.x+c.col*cw,y=v.y+(r.row-1)*ch,h=ch*c.height;
   ctx.fillStyle=colors[c.bg];ctx.fillRect(x,y,cw,h);
   if(c.text===' ')continue;
   ctx.save();
   try{
    ctx.beginPath();ctx.rect(x,y,cw,h);ctx.clip();
    ctx.translate(x+cw/2,y+h/2);ctx.scale(1,c.height);
    ctx.fillStyle=colors[c.fg];ctx.font='bold '+Math.min(ch*.84,cw*1.35)+'px monospace';
    ctx.fillText(c.text,0,0,cw*.96);
   }finally{ctx.restore();}
  }
 }catch(e){ctx.clearRect(0,0,canvas.width,canvas.height);throw e;}
 finally{ctx.restore();}
}
