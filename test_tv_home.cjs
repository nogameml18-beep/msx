const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('server.py','utf8');
const start=source.indexOf('/* BEGIN HOME PRESENTATION */'),end=source.indexOf('/* END HOME PRESENTATION */');
assert.ok(start>=0&&end>start,'Home needs one display-only presenter for the Hero, cards and Info');
const ctx={URL};vm.runInNewContext(source.slice(start,end),ctx);
const view=ctx.homeTitle;
assert.equal(view('[Lançamento] Aurora [DUB] FHD'),'Aurora');
assert.equal(view('[L] Clube dos Cinco | 4K [LEG]'),'Clube dos Cinco');
assert.equal(view('HBO 2 HD'),'HBO 2');
assert.equal(view('HD'),'HD');
assert.equal(view('Arquivo [S01] HD'),'Arquivo [S01]');
assert.equal(ctx.homeYear('2025-09-05'),'2025');
assert.equal(ctx.homeYear('sem data'),'');
assert.equal(ctx.homeDuration('00:16:00'),'16 min');
assert.equal(ctx.homeDuration('01:42:00'),'1h 42min');
assert.equal(ctx.homeDuration('01:42'),'1 min');
assert.equal(ctx.homeDuration('1h 45 min'),'1h 45min');
assert.equal(ctx.homeDuration('02:99:00'),'');
assert.equal(ctx.homeArtUrl('http://img.example/poster'),'');
assert.equal(ctx.homeArtUrl('https://user:pass@img.example/poster'),'');
assert.equal(ctx.homeArtUrl('https://img.example/poster'),'https://img.example/poster');
const rows=[
 {kind:'movie',name:'Aurora [DUB] FHD',id:1},
 {kind:'movie',name:'[4K] Aurora [LEG]',id:2,logo:'https://img.example/cover'},
 {kind:'movie',name:'Aurora 2 HD',id:3},
 {kind:'movie',name:'Aurora (1980) HD',id:4},
 {kind:'series',name:'Aurora [L]',id:5},
 {kind:'live',name:'HBO HD',id:6},
 {kind:'live',name:'HBO 2 HD',id:7},
 {kind:'live',name:'HBO [FHD]',id:8},
 {kind:'live',name:'HBO PLUS HD',id:9},
];
const unique=ctx.homeUnique(rows);
assert.equal(Array.from(unique,i=>i.id).join(','),'2,3,4,5,6,7,9');
assert.equal(unique[0],rows[1]); // The display layer never changes item identifiers or source data.
assert.equal(rows[1].name,'[4K] Aurora [LEG]');
console.log('Home title, runtime, artwork and duplicate fixtures passed');
