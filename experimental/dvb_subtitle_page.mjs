/** Experimental classic DVB display-set accumulator; raw PTS only, no UI or network. */
export class DvbPageDecoder {
 constructor(compositionPage,ancillaryPage,api){
  if(![compositionPage,ancillaryPage].every(n=>Number.isInteger(n)&&n>=0&&n<=65535))throw Error('Invalid DVB page ID');
  this.pageId=compositionPage;this.ancillaryId=ancillaryPage;this.api=api;this.reset();
 }
 reset(){
  this.page=null;this.regions=new Map();this.objects=new Map();this.cluts=new Map();this.images=new Map();this.display={width:720,height:576};this.acquired=false;this.pending=[];this.pendingBytes=0;
 }
 push(payload,pts90k){
  try{
   if(!Number.isSafeInteger(pts90k)||pts90k<0||pts90k>=8589934592)throw Error('Invalid DVB PTS');
   const segments=this.api.parse(payload,this.pageId,this.ancillaryId),frames=[];
   for(const segment of segments){
    if(segment.kind==='end'){
     if(this.pending.length)frames.push(this.commit(pts90k));
     this.pending=[];this.pendingBytes=0;
    }else{
     this.pendingBytes+=(segment.data?.length||0)+(segment.top?.length||0)+(segment.bottom?.length||0)+64+6*(segment.regions?.length||0);
     if(this.pendingBytes>2097152||this.pending.length>=1024)throw Error('DVB display set limit');
     this.pending.push(segment);
    }
   }
   return frames;
  }catch(e){this.reset();throw e;}
 }
 commit(pts90k){
  const a=this.api,updated=new Set(),dirtyObjects=new Set(),dirtyCluts=new Set();
  for(const s of this.pending){
   if(s.kind==='page'){
    if(s.state===3)throw Error('Reserved DVB page state');
    if(s.state===1||s.state===2){this.regions.clear();this.objects.clear();this.cluts.clear();this.images.clear();this.acquired=true;}
    this.page=s;
   }else if(s.kind==='raw'&&s.type===0x14&&s.page===this.pageId){
    const b=s.data;
    if(b.length!==5||(b[0]&8))throw Error('Unsupported DVB display window');
    const width=1+b[1]*256+b[2],height=1+b[3]*256+b[4];
    if(width>4096||height>2160||width*height>4194304)throw Error('DVB display bounds');
    this.display={width,height};
   }else if(s.kind==='raw'&&s.type===0x11&&s.page===this.pageId){
    const r=a.region(s.data);
    if(r.objects.some(o=>o.provider!==0))throw Error('Unsupported DVB object provider');
    this.regions.set(r.id,r);updated.add(r.id);
   }else if(s.kind==='raw'&&s.type===0x12){
    const c=a.clut(s.data),key=s.page+':'+c.id,prev=this.cluts.get(key);
    this.cluts.set(key,{...c,entries:new Map([...(prev?.entries||[]),...c.entries])});dirtyCluts.add(key);
   }else if(s.kind==='bitmap'||s.kind==='unsupported-object'){
    const key=s.page+':'+s.id;this.objects.set(key,s);dirtyObjects.add(key);
   }
  }
  let bytes=0,paletteEntries=0;
  for(const o of this.objects.values())bytes+=(o.top?.length||0)+(o.bottom?.length||0);
  for(const c of this.cluts.values())paletteEntries+=c.entries.size;
  if(bytes>4194304||this.objects.size>512||this.cluts.size>128||paletteEntries>16384||this.regions.size>64)throw Error('DVB state limit');
  if(!this.acquired||!this.page)return {pts90k,timeout:0,...this.display,regions:[],acquired:false};
  const visible=[],ids=new Set();let area=0,work=0,retained=0;
  for(const pos of this.page.regions){
   if(ids.has(pos.id))throw Error('Duplicate DVB region');ids.add(pos.id);
   const r=this.regions.get(pos.id);
   if(!r||pos.x+r.width>this.display.width||pos.y+r.height>this.display.height)throw Error('Missing or out of bounds DVB region');
   area+=r.width*r.height;if(area>4194304)throw Error('DVB page area limit');
   const lookup=(m,id)=>m.has(this.pageId+':'+id)?this.pageId+':'+id:this.ancillaryId+':'+id;
   const clutKey=lookup(this.cluts,r.clutId),clut=this.cluts.get(clutKey);
   const objs=new Map(),objectChanged=r.objects.some(p=>dirtyObjects.has(lookup(this.objects,p.id)));
   for(const p of r.objects)objs.set(p.id,this.objects.get(lookup(this.objects,p.id)));
   let image=this.images.get(r.id);
   if(!image||updated.has(r.id)||objectChanged||dirtyCluts.has(clutKey)){
    const redraw=!image||updated.has(r.id)||objectChanged;
    if(redraw)for(const p of r.objects)work+=(r.width-p.x)*(r.height-p.y);
    if(work>8388608)throw Error('DVB page work limit');
    const previous=image&&image.width===r.width&&image.height===r.height&&image.depth===r.depth?image:null;
    const drawRegion=redraw?{...r,fill:(!image||updated.has(r.id))&&r.fill}:{...r,fill:false,objects:[]};
    image=a.compose(drawRegion,objs,clut,a.decode,a.defaultColor,previous);
    this.images.set(r.id,image);
   }
   visible.push({id:r.id,x:pos.x,y:pos.y,width:r.width,height:r.height,rgba:image.rgba.slice()});
  }
  for(const [id,image] of this.images){retained+=image.width*image.height;if(retained>4194304)throw Error('DVB retained area limit');}
  return {pts90k,timeout:this.page.timeout,...this.display,regions:visible,acquired:true};
 }
}
