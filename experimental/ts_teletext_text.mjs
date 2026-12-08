/** Level 1 Latin G0 subtitle cells. ETSI EN 300 706 tables 32, 36.
 * nationalOption is the raw header nibble shifted right one (C12 is bit 0).
 * No G2, X/26 enhancements, mosaic glyphs or secondary character sets. */
const positions=[0x23,0x24,0x40,0x5b,0x5c,0x5d,0x5e,0x5f,0x60,0x7b,0x7c,0x7d,0x7e];
const subsets=['£$@←½→↑#─¼‖¾÷','#$§ÄÖÜ^_°äöüß','#¤ÉÄÖÅÜ_éäöåü','£$é°ç→↑#ùàòèì','éïàëêùî#èâôûç','ç$¡áéíóú¿üñèà','#ůčťžýířéáěúš'];
export function latinG0(code,option){
 if(!Number.isInteger(code)||code<32||code>127||!Number.isInteger(option)||option<0||option>7)throw Error('Invalid G0 character');
 // Header C12,C13,C14 order is reversed relative to numeric subset index.
 const index=((option&1)<<2)|(option&2)|((option&4)>>2),set=subsets[index];
 if(!set)throw Error('Unsupported national subset');
 const p=positions.indexOf(code);
 return p>=0?Array.from(set)[p]:code===127?'■':String.fromCharCode(code);
}
export function decodeTeletextRow(codes,option){
 if(!(codes instanceof Uint8Array)||codes.length!==40||codes.some(n=>n>127))throw Error('Invalid Teletext row');
 latinG0(32,option);
 let boxed=false,fg=7,bg=0,height=1,conceal=false,mosaic=false,secondary=false,width=1;
 const cells=[];
 for(let col=0;col<40;col++){
  const n=codes[col],prev=codes[col-1],next=codes[col+1];
  // Start/end box require a repeated control, action between the pair.
  if(n===0x0b&&prev===0x0b)boxed=true;
  if(n===0x0a&&prev===0x0a)boxed=false;
  if(n===0x0c){height=1;width=1;}
  if(n===0x18)conceal=true;
  if(n===0x1c)bg=0;
  if(n===0x1d)bg=fg;
  if(boxed){
   if(n>=32&&(mosaic||secondary||width!==1))throw Error('Unsupported boxed Teletext display mode');
   cells.push({col,text:n<32||conceal?' ':latinG0(n,option),fg,bg,height});
  }
  if(n<=7){fg=n;conceal=false;mosaic=false;}
  else if(n>=0x10&&n<=0x17){fg=n-0x10;conceal=false;mosaic=true;}
  else if(n===0x0d){height=2;width=1;}
  else if(n===0x0e){height=1;width=2;}
  else if(n===0x0f){height=2;width=2;}
  else if(n===0x1b)secondary=!secondary;
 }
 return cells;
}
export function decodeTeletextTextPage(page){
 if(!Array.isArray(page?.rows)||page.rows.length>25)throw Error('Invalid Teletext page');
 const rows=[];let last=0,skip=0;
 for(const r of page.rows){
  if(!Number.isInteger(r.row)||r.row<=last||r.row>25)throw Error('Invalid Teletext row order');
  last=r.row;
  if(r.row===skip)continue;
  const cells=decodeTeletextRow(r.codes,page.nationalOption);
  if(cells.some(c=>c.height===2)){if(r.row>=24)throw Error('Double height outside display');skip=r.row+1;}
  if(cells.some(c=>c.text!==' '))rows.push({row:r.row,cells});
 }
 return {pts90k:page.pts90k,rows};
}
