'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');
const source = execFileSync('python',['-c','from msx_series_cinema import JS; print(JS)'],{encoding:'utf8'});
let resume={}, recent={};
const ctx={window:{addEventListener(){}},homeTitle:s=>s.trim(),readResume:()=>resume,
  readRecent:()=>recent,resumeKey:e=>String(e.id||e.seq)};
vm.createContext(ctx);
vm.runInContext(source,ctx);
const parse = ctx.wvMsxM3uSeriesTitle;
for (const [title, show, season, episode] of [
  ['Amélia S01E03 - HD','amelia',1,3],['Amelia T02E04','amelia',2,4],['Amélia 3x12','amelia',3,12],
]) {
  const row = parse(title);
  assert.equal(row.key,show);
  assert.equal(row.season,season);
  assert.equal(row.episode,episode);
}
assert.equal(parse('Amélia 4K (2024)'),null);
assert.equal(parse('Amélia S00E00'),null);
assert.notEqual(parse('Amélia 2 S01E03').key,parse('Amélia S01E03').key);
assert.equal(ctx.wvSeriesInitials('[4K] Luz (2024)'), 'L');
assert.equal(ctx.wvSeriesInitials('Jornada 4K [HDR] Infinita'), 'JI');
const a={id:'101',version:'v',category:'7',series_id:'22',kind:'episode',position:120,duration:900,updated:20};
const b={...a,id:'102',position:0,updated:0};
const s={item:{id:'22',version:'v',category:'7',direct:true},rows:{'1':[a,b]}};
resume={a,foreign:{...a,id:'701',series_id:'44',updated:100}};
assert.equal(ctx.wvSeriesBest(s),a);
recent={a:{...a,completed:true,updated:21}};
assert.equal(ctx.wvSeriesBest(s),b);
resume={two:{seq:99,kind:'series',name:'Amélia 2 S01E03',position:30,duration:200,category:'Drama',version:'v'}};
assert.equal(ctx.wvSeriesBest({item:{seq:12,name:'Amélia S01E03',category:'Drama',version:'v'}}),null);

assert.equal(parse('#1 | Contra Todos S01E01 - A Justiça é Cega').title, 'Contra Todos');
assert.equal(parse('1 Contra Todos S01E01 - A Justiça é Cega').title, '1 Contra Todos');
assert.equal(parse('24 Horas S01E01').title, '24 Horas');
assert.equal(parse('3% S01E01').title, '3%');
const label = ctx.wvSeriesEpisodeLabel;
for (const [name, expected] of [
  ['1 Contra Todos - S01E01 - A Justiça é Cega', 'E01 · A Justiça é Cega'],
  ['1 Contra Todos - S01E01 - S01E01 - A Justiça é Cega', 'E01 · A Justiça é Cega'],
  ['Episódio 1 · E01 · A Justiça é Cega', 'E01 · A Justiça é Cega'],
  ['Episódio 1 · 1 Contra Todos - S01E01 - A Justiça é Cega', 'E01 · A Justiça é Cega'],
  ['S01E01', 'E01'],
  ['Episódio', 'E01'],
  ['1 Contra Todos S01E01 - [4K]', 'E01'],
]) {
  const raw={name, episode:'1', season:'1', direct:true, seriesName:'1 Contra Todos'};
  assert.equal(label(raw, 12), expected);
  assert.equal(raw.name,name,'must not modify stream/history payload');
}
assert.equal(label({name:'24 horas para viver', episode:'12', season:'2', direct:true}, 1),
  'E12 · 24 horas para viver');
assert.equal(parse('1 - 1 Contra Todos S01E01').title, '1 Contra Todos');
assert.equal(parse('001. Contra Todos S01E01').title, 'Contra Todos');
assert.equal(parse('24 - Legacy S01E01').title, '24 - Legacy');
assert.equal(parse('9-1-1 S01E01').title, '9-1-1');
assert.equal(parse('#02 | Contra Todos S01E02').key, parse('#01 | Contra Todos S01E01').key);
assert.equal(parse('002. Contra Todos S01E02').title, parse('001. Contra Todos S01E01').title);

(async function(){
  const parity=execFileSync('python',['-c','from tv_parity_series import JS; print(JS)'],{encoding:'utf8'});
  vm.runInContext(parity,ctx);
  ctx.token='device';
  ctx.homeApplySavedArt=()=>{};
  const i={seq:1,version:'next',name:'Amelia',category:'Original'};
  const row={seq:42,version:'next',kind:'series',season:'0',episode:'2',category:'Outra',
             name:'A Fuga',episode_title:'A Fuga',series_title:'Amelia'};
  const requests=[];
  ctx.boundedCheck=(route,args)=>{requests.push([route,args]);return Promise.resolve({version:'next',items:[row,{...row,seq:43},{...row,version:'old'}]})};
  const results=await ctx.wvIndexedSeriesEpisodes(i);
  assert.equal(requests.length,1);
  assert.equal(requests[0][0],'catalog/episodes');
  assert.equal(requests[0][1].seq,1);
  assert.equal(results.length,1);
  assert.equal(results[0].seq,42,'keep the exact canonical playback id');
  assert.equal(results[0].group,'Outra','keep actual selected stream membership');
  assert.equal(results[0].seriesName,'Amelia');
  assert.equal(ctx.wvIndexedSeriesLabel(results[0]),'E02 · A Fuga');
  ctx.boundedCheck=()=>Promise.reject(Object.assign(new Error('Sessão expirada'),{code:403}));
  await assert.rejects(ctx.wvIndexedSeriesEpisodes(i),e=>e.code===403);
  assert.equal(ctx.wvIndexedSeries({_wvLegacyIndex:1,version:'legacy'}),false);
})().catch(error=>{console.error(error);process.exitCode=1});
