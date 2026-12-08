/** Lab-only text cue scheduling. Explicit 12s safety expiry is policy, not a broadcast duration. */
export class TeletextTimeline {
 constructor({timeout=12,maxPages=64,horizon=120}={}){
  if(!Number.isFinite(timeout)||timeout<=0||timeout>60||!Number.isInteger(maxPages)||maxPages<1||maxPages>128||!Number.isFinite(horizon)||horizon<=0||horizon>300)throw Error('Invalid Teletext timeline policy');
  Object.assign(this,{timeout,maxPages,horizon});this.epoch=0;this.reset();
 }
 reset(){this.epoch++;this.anchor=null;this.now=null;this.pending=[];this.active=null;return this.epoch;}
 start(pts,time){
  if(!Number.isSafeInteger(pts)||pts<0||pts>=8589934592||!Number.isFinite(time)||time<0)throw Error('Invalid video anchor');
  const epoch=this.reset();this.anchor={pts,time};this.now=time;return epoch;
 }
 push(page,epoch){
  if(epoch!==this.epoch||!this.anchor)return false;
  if(!Number.isSafeInteger(page?.pts90k)||page.pts90k<0||page.pts90k>=8589934592||!Array.isArray(page.rows)||page.rows.length>25)throw Error('Invalid Teletext cue');
  const period=8589934592,expected=this.anchor.pts+(this.now-this.anchor.time)*90000;
  const pts=page.pts90k+Math.round((expected-page.pts90k)/period)*period;
  const start=this.anchor.time+(pts-this.anchor.pts)/90000;
  if(Math.abs(start-this.now)>this.horizon||(this.active&&start<=this.active.start))return false;
  let lastRow=0;
  const rows=page.rows.map(r=>{
   if(!Number.isInteger(r.row)||r.row<=lastRow||r.row>25||!Array.isArray(r.cells)||r.cells.length>40)throw Error('Invalid cue row');
   lastRow=r.row;let col=-1;
   return {row:r.row,cells:r.cells.map(c=>{
    if(!Number.isInteger(c.col)||c.col<=col||c.col>=40||typeof c.text!=='string'||Array.from(c.text).length!==1||!Number.isInteger(c.fg)||c.fg<0||c.fg>7||!Number.isInteger(c.bg)||c.bg<0||c.bg>7||![1,2].includes(c.height)||r.row+c.height-1>25)throw Error('Invalid cue cell');
    col=c.col;return {col:c.col,text:c.text,fg:c.fg,bg:c.bg,height:c.height};
   })};
  });
  const i=this.pending.findIndex(c=>c.start===start);
  if(i<0&&this.pending.length>=this.maxPages)return false;
  if(i>=0)this.pending.splice(i,1);
  this.pending.push({start,end:start+this.timeout,page:{pts90k:page.pts90k,rows}});this.pending.sort((a,b)=>a.start-b.start);
  return true;
 }
 tick(time,epoch){
  if(epoch!==this.epoch||!this.anchor)return null;
  if(!Number.isFinite(time)||time<0||time<this.now-.001)throw Error('Reset Teletext timeline on backward seek');
  this.now=Math.max(this.now,time);
  while(this.pending.length&&this.pending[0].start<=this.now)this.active=this.pending.shift();
  return this.active&&this.now<this.active.end&&this.active.page.rows.length?this.active.page:null;
 }
}
