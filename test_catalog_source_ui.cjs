'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('server.py','utf8');
const finish = [];
const jobs = [];
const ctx = {active:true, rev:'r1', v3:{version:'r1'}, profileDevice:'t1', profileId:'p1', token:'session',
    homeCoverQueue: jobs, homeArtSize: v=>v||'', wvNativeVodLegacy:()=>false,
    pumpHomeCovers(){}, homeCoverFetch(path,payload){finish.push([path,payload]);return Promise.resolve({poster:'https://image.tmdb.org/t/p/w185/real.jpg'});}};
vm.createContext(ctx);
function section(a,b) {
    const start=source.indexOf(a), end=source.indexOf(b,start);
    assert.ok(start>=0&&end>start,a);
    return source.slice(start,end);
}
vm.runInContext(section('/* BEGIN CATALOG POSTER FALLBACK */','/* END CATALOG POSTER FALLBACK */'),ctx);

(async function(){
    const film={kind:'movie',direct:true,version:'r1',id:'42',category:'1'};
    const tv={isConnected:true};
    const a=ctx.wvCatalogPosterFallback(film,tv), duplicate=ctx.wvCatalogPosterFallback(film,tv);
    assert.equal(jobs.length,1);
    assert.equal(await ctx.wvCatalogPosterFallback({kind:'live',version:'r1',id:'1'},tv),'');
    const first=jobs.shift();
    first.finish(await first.load());
    assert.equal(await a,'https://image.tmdb.org/t/p/w185/real.jpg');
    assert.equal(await duplicate,await a);
    assert.equal(finish[0][0],'movie/details');
    assert.equal(finish[0][1].artwork_only,true);
    assert.equal(finish[0][1].parental_filter,true);
    const b=ctx.wvCatalogPosterFallback({...film,id:'43'},tv);
    const second=jobs.shift(),oldResponse=await second.load();
    ctx.rev='r2';ctx.v3.version='r2';
    assert.equal(second.valid(),false);
    second.finish(oldResponse);
    assert.equal(await b,'');
    assert.equal(finish.length,2);
    assert.equal(await ctx.wvCatalogPosterFallback(film,tv),'');
    const fresh=ctx.wvCatalogPosterFallback({...film,version:'r2',id:'43'},tv);
    const newSameTitle=jobs.shift();
    newSameTitle.finish({poster:'https://image.tmdb.org/t/p/w185/new-revision.jpg'});
    assert.equal(await fresh,'https://image.tmdb.org/t/p/w185/new-revision.jpg');
    const s=ctx.wvCatalogPosterFallback({kind:'series',version:'r2',seq:4},tv);
    const third=jobs.shift();
    third.finish(await third.load());
    assert.equal(await s,await a);
    assert.equal(finish[2][0],'msx/series/details');

    const status={hidden:false,textContent:'Aviso antigo',removeAttribute(){},setAttribute(){}};
    const pane={status,selected:'group:em-alta',partialAll:true,count:0,last:0,rowFirst:0,
                byCategory:{},track:{removeAttribute(){}},viewport:{removeAttribute(){}},
                rowAt(){},renderWindow(){},showMemory(){},setBackdrop(){},pendingFocus:false,
                focusCategoryResult(){},positioned:false,staging:false};
    vm.createContext(pane);
    vm.runInContext(section(' function firstResult(total){',' function pageParams('),pane);
    pane.firstResult(31);
    assert.equal(status.hidden,true);
    assert.equal(status.textContent,'');
    pane.selected='all';pane.firstResult(0);
    assert.equal(status.hidden,false);
    assert.match(status.textContent,/Escolha uma categoria/);
    console.log('OK: catálogo ativo, fila única de capas e aviso restrito à lista geral vazia');
})().catch(error=>{console.error(error);process.exitCode=1;});
