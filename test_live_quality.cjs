const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('server.py','utf8');
const start=source.indexOf('/* BEGIN LIVE QUALITY LABELS */');
const end=source.indexOf('/* END LIVE QUALITY LABELS */',start);
assert.ok(start>=0&&end>start,'quality parser must be present in Smart TV asset');
const sandbox={};
vm.runInNewContext(source.slice(start,end),sandbox);
const q=sandbox.liveQualityName;
for(const title of ['PREMIERE 01 CLUBES FHD','Premiere 01 Clubes (FULL HD)','PREMIERE 01 CLUBES [1080P] | HEVC 60FPS','PREMIERE 01 CLUBES | HD','PREMIERE 01 CLUBES-SD','PREMIERE 01 CLUBES [4K/UHD]']){
  assert.equal(q(title).base,'PREMIERE 01 CLUBES',title);
}
assert.equal(q('PREMIERE 01 CLUBES [1080P] | HEVC 60FPS').label,'FHD · H265 · 60FPS');
assert.equal(q('PREMIERE 01 CLUBES UHD').rank>q('PREMIERE 01 CLUBES FHD').rank,true);
assert.equal(q('HBO (HEVC)').label,'H265');
for(const unique of ['PREMIERE 02 CLUBES HD','PREMIERE 1 HD','PREMIERE 01 SPORTS HD']){
  assert.notEqual(q(unique).base,q('PREMIERE 01 CLUBES HD').base);
}
for(const unique of ['HBO 2 HD','HBO PLUS HD','HBO 1080 FHD','HBO (PLUS HD)','HBO HD PLUS']){
  assert.notEqual(q(unique).base,q('HBO HD').base);
}
assert.equal(q('CULT FULL HD 60 FPS').base,'CULT');
assert.equal(q('HBO [SD] (H.265)').label,'SD · H265');
assert.equal(q('HD').base,'HD');
console.log('Conservative IPTV quality grouping and ordering passed');
const hlsStart=source.indexOf('function nativeLiveVariants(');
const hlsEnd=source.indexOf('function readNativeLiveVariants(',hlsStart);
assert.ok(hlsStart>=0&&hlsEnd>hlsStart);
sandbox.URL=URL;
vm.runInNewContext(source.slice(hlsStart,hlsEnd),sandbox);
const ticket='T'.repeat(43);
const master='https://tv.example/api/device/tv-media/'+ticket+'/main.m3u8';
const first='#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1234000,RESOLUTION=1280x720\n';
const second='#EXT-X-STREAM-INF:BANDWIDTH=999999,RESOLUTION=640x480\n';
const normal=sandbox.nativeLiveVariants(first+'hd.m3u8\n'+second+'sd.m3u8',master,ticket);
assert.equal(normal.length,2);
assert.equal(normal[0].rank,720);
assert.equal(normal[0].url,new URL('hd.m3u8',master).href);
assert.equal(sandbox.nativeLiveVariants(first+'https://other.example/hd.m3u8\n'+second+'http://tv.example/sd.m3u8',master,ticket).length,0);
assert.equal(sandbox.nativeLiveVariants(first.replace('RESOLUTION','AUDIO="alternate",RESOLUTION')+'hd.m3u8\n'+second+'sd.m3u8',master,ticket).length,0);
console.log('Native HLS parsing honors relay scope and preserves rendition groups');
const gStart=source.indexOf('/* BEGIN LIVE UNIFIED GROUPING */'),gEnd=source.indexOf('/* END LIVE UNIFIED GROUPING */',gStart);
assert.ok(gStart>=0&&gEnd>gStart);
vm.runInNewContext(source.slice(gStart,gEnd),sandbox);
const names=['PREMIERE 01 CLUBES HD','PREMIERE 01 CLUBES FHD','Premiere 01 H265','PREMIERE 01 CLUBES SD','Premiere 01 4K','PREMIERE 2 HD','HBO HD','HBO 02 FHD','HBO PLUS SD','HBO FAMILY HD','HBO SIGNATURE HD','ESPN HD','ESPN 02 FHD','SPORTV 01 HD','SPORTV 02 HD'];
const unifiedRows=names.map((name,i)=>({name,id:i+1,kind:'live',categoryName:i<=5?'PREMIERE CLUBES':'AO VIVO'}));
const groups=sandbox.liveUnifiedGroups(unifiedRows);
assert.equal(groups.length,names.length-4);
assert.equal(groups[0].key,'PREMIERE 1 CLUBES');
assert.equal(groups[0].variants.map(i=>i.id).join(','),'1,2,4,3,5');
assert.equal(groups[0].quality,'HD');
assert.equal(sandbox.liveUnifiedGroups(unifiedRows,()=>'id:3')[0].quality,'H265');
assert.equal(sandbox.liveUnifiedMeta('PREMIERE 01 [FULL HD | HEVC 60 FPS] (ALT)','PREMIERE CLUBES').label,'FHD · H265 · 60FPS · Backup');
assert.notEqual(sandbox.liveUnifiedKey('PREMIERE 01 H265','ESPORTE'),sandbox.liveUnifiedKey('PREMIERE 01 CLUBES HD','ESPORTE'));
assert.notEqual(sandbox.liveUnifiedKey('HBO (PLUS HD)','HBO PLUS'),sandbox.liveUnifiedKey('HBO HD','HBO PLUS'));
console.log('Unified channel precision, stable order and remembered variants passed');
assert.equal(sandbox.liveUnifiedKey('PREMIERE 01 CLUBES [HD]','PREMIERE CLUBES'),sandbox.liveUnifiedKey('Premiere 1 [H.265]','PREMIERE CLUBES'));

// Numbered source labels and decorative stars are common provider suffixes,
// not separate television stations. Preserve editorial channel numbers and
// regional labels, and keep numbered sources individually selectable.
const providerRows=['RedeTV SD *','RedeTV HD1 *','RedeTV HD2 *','RedeTV HD **','RedeTV FHD ★',
  'RedeTV SP HD1 *','RedeTV RJ HD2 *','HBO 2 HD1 *','HBO PLUS HD **','PREMIERE 2 HD1 *']
  .map((name,n)=>({name,id:n+1,kind:'live',categoryName:'AO VIVO'}));
assert.equal(q('RedeTV SD *').base,'REDETV');
assert.equal(q('RedeTV HD1 *').base,'REDETV');
assert.equal(q('RedeTV HD2 *').base,'REDETV');
assert.equal(q('RedeTV HD **').base,'REDETV');
assert.equal(q('RedeTV HD1 *').label,'HD · Fonte 1');
assert.equal(q('RedeTV HD2 *').label,'HD · Fonte 2');
assert.equal(q('RedeTV [HD2] **').base,'REDETV');
assert.equal(q('RedeTV HD1 HEVC *').base,'REDETV');
assert.equal(q('RedeTV Notícias *').base,'REDETV NOTÍCIAS *'); // No quality evidence.
assert.equal(q('HBO 2 HD1 *').base,'HBO 2');
assert.equal(q('RedeTV SP HD1 *').base,'REDETV SP');
const providerGroups=sandbox.liveUnifiedGroups(providerRows);
assert.deepEqual(Array.from(providerGroups,g=>g.key),['REDETV','REDETV SP','REDETV RJ','HBO 2','HBO PLUS','PREMIERE 2']);
assert.deepEqual(Array.from(providerGroups[0].variants,r=>r.id),[2,3,4,5,1]);
assert.equal(providerGroups[0].quality,'HD · Fonte 1');
assert.equal(sandbox.liveUnifiedGroups(providerRows,()=>'id:3')[0].quality,'HD · Fonte 2');
assert.equal(sandbox.liveUnifiedMeta('RedeTV HD2 *','AO VIVO').label,'HD · Fonte 2');
assert.equal(sandbox.liveUnifiedMeta('RedeTV [HD2] **','AO VIVO').label,'HD · Fonte 2');
assert.notEqual(sandbox.liveUnifiedKey('RedeTV SP HD1 *','AO VIVO'),sandbox.liveUnifiedKey('RedeTV RJ HD1 *','AO VIVO'));
console.log('Numbered IPTV quality suffixes and decorative stars retain regional channel identity');

assert.equal(q('Band SP HD¹').base,'BAND SP');
assert.equal(q('Band SP HD¹').label,'HD · Fonte 1');
assert.equal(sandbox.liveUnifiedKey('Band SP HD¹','AO VIVO'),sandbox.liveUnifiedKey('Band SP HD²','AO VIVO'));

// Exercise the exact option-building function used by the modal. All numbered
// variants remain individually addressable by their catalog identity.
sandbox.itemKey=row=>String(row.id);
sandbox.$=()=>({videoHeight:0});
const siblingStart=source.indexOf('function liveQualitySiblings('), siblingEnd=source.indexOf('function liveQualityLevels(',siblingStart);
const groupKeyStart=source.indexOf('function liveUnifiedGroupKey('),groupKeyEnd=source.indexOf('function liveUnifiedScoped(',groupKeyStart);
vm.runInNewContext(source.slice(groupKeyStart,groupKeyEnd)+source.slice(siblingStart,siblingEnd),sandbox);
const chosen=Object.assign({},providerGroups[0].primary,{_wvUnifiedKey:'REDETV',_wvUnifiedVariants:providerGroups[0].variants});
const choices=sandbox.liveQualitySiblings(chosen,providerRows);
assert.deepEqual(Object.fromEntries(Array.from(choices,o=>[o.label,o.item.id])),
 {'FHD':5,'HD':4,'HD · Fonte 1':2,'HD · Fonte 2':3,'SD':1});
assert.equal(choices.filter(o=>o.selected).length,1);
