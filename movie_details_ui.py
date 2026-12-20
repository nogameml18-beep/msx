"""Static fragments for the cinematic movie details component."""

HTML = '<section id="wvMovieDetails" class="wvmd" hidden></section>'

STYLE = r'''
.wvmd[hidden]{display:none!important}
.wvmd{position:fixed;z-index:105;top:0;right:0;bottom:0;left:0;outline:none;
  color:#fff;background:#070913;text-align:left;overflow:hidden;overscroll-behavior:contain;
  font:normal 16px/1.45 system-ui,Arial,sans-serif;--wvmd-inset:5vw;--wvmd-panel:#17141e}
.wvmd *,.wvmd *:before,.wvmd *:after{box-sizing:border-box}
.wvmd button{font:inherit;color:inherit;cursor:pointer;touch-action:manipulation;border:0}
.wvmd p,.wvmd h1,.wvmd h2,.wvmd dd,.wvmd dt{margin:0}
.wvmd .wvmdTrack,.wvmd .wvmdRail{transform:translate3d(0,0,0)}
.wvmd .wvmdRail{transition:transform 130ms cubic-bezier(.2,.7,.3,1)}
.wvmd .wvmdTrack{position:relative}
.wvmd button.wvmdFocused,.wvmd button:focus-visible{outline:3px solid #fff;outline-offset:3px}
.wvmd button.wvmdBack{position:absolute;z-index:5;left:5vw;top:4vh;display:flex;align-items:center;
  justify-content:center;width:48px;height:48px;padding:0;background:#1e1a26;border:1px solid #51485d;border-radius:50%;
  color:#fff;font-size:29px;line-height:1;box-shadow:none}
.wvmd button.wvmdBack:before{content:'';display:block;width:11px;height:11px;border-bottom:3px solid currentColor;
  border-left:3px solid currentColor;transform:translateX(2px) rotate(45deg)}
.wvmd button.wvmdBack.wvmdFocused,.wvmd button.wvmdBack:focus-visible{background:#fff;color:#17111c}
.wvmd .wvmdHero{position:relative;display:flex;align-items:center;min-height:100vh;padding:92px 5vw 40px;
  background:#151020;overflow:hidden}
.wvmd .wvmdBackdrop,.wvmd .wvmdBackdrop:after,.wvmd .wvmdBackdrop img{position:absolute;top:0;right:0;bottom:0;left:0;width:100%;height:100%}
.wvmd .wvmdBackdrop{background:linear-gradient(120deg,#322143,#171323 62%,#100d18)}
.wvmd .wvmdBackdrop img{object-fit:cover;object-position:center 32%;visibility:hidden}
.wvmd img.wvmdLoaded{visibility:visible}
.wvmd .wvmdBackdrop:after{content:'';pointer-events:none;
  background:linear-gradient(90deg,rgba(9,7,13,.96),rgba(10,8,16,.86) 29%,rgba(10,8,16,.45) 65%,rgba(10,8,16,.08)),
  linear-gradient(0deg,#0b0a10 1%,rgba(11,10,16,.76) 20%,transparent 60%)}
.wvmd .wvmdEditorial{position:relative;z-index:1;width:68%;max-width:900px}
.wvmd .wvmdMetadata{display:flex;flex-wrap:wrap;align-items:center;font-size:18px;
  color:#ece6f2;margin-bottom:9px}
.wvmd .wvmdMetadata>*{margin:0 .72em .3em 0}
.wvmd .wvmdKind,.wvmd .wvmdCertificate{padding:.13em .55em;border-radius:5px;
  background:#372a49;border:1px solid #78648c;color:#fff;white-space:nowrap}
.wvmd .wvmdKind{font-size:.78em;font-weight:800;letter-spacing:.14em}
.wvmd .wvmdRating{color:#ffd66b;font-weight:700;white-space:nowrap}
.wvmd h1{font-size:68px;line-height:1.04;letter-spacing:-.028em;
  font-weight:800;overflow-wrap:break-word;max-width:100%}
.wvmd .wvmdTagline{margin-top:.35em;color:#eee7f4;font-style:italic;font-size:19px}
.wvmd .wvmdSynopsis[hidden]{display:none!important}
.wvmd .wvmdSynopsis{margin-top:.65em;color:#f5f1f8;font-size:20px;max-width:68ch}
.wvmd .wvmdCredits{margin-top:.65em;color:#e1d8eb;font-size:16px}
.wvmd .wvmdActions{display:flex;flex-wrap:nowrap;align-items:center;margin:18px 0 0}
.wvmd .wvmdAction{display:inline-flex;align-items:center;justify-content:center;min-height:46px;
  margin:5px 12px 5px 0;padding:.6em 1.15em;border:1px solid #665972;border-radius:8px;
  background:#2a2333;font-size:19px;font-weight:700;white-space:nowrap;box-shadow:none}
#wvMovieDetails #detailPlay{background:#e50914;border-color:#e50914}
.wvmd .wvmdProgress{height:4px;width:100%;max-width:180px;margin:8px 0 0;border-radius:4px;overflow:hidden;background:#746681}
.wvmd .wvmdProgress[hidden]{display:none}
.wvmd .wvmdProgressFill{height:100%;display:block;background:#ff5861}
.wvmd .wvmdStatus{margin-top:6px;color:#ffe5e5;min-height:1.35em;max-width:70ch;font-size:15px}
.wvmd .wvmdBelow{padding:8px 5vw 42px}
.wvmd .wvmdSection{position:relative;margin-bottom:28px;padding:0}
.wvmd h2{font-size:28px;margin-bottom:9px;font-weight:750}
.wvmd .wvmdRailViewport{overflow:hidden;padding:6px 4px 7px;position:relative;outline:none}
.wvmd .wvmdRail{display:flex;align-items:flex-start;width:-webkit-max-content;width:max-content;min-width:100%;position:relative}
.wvmd .wvmdCard{display:block;flex:0 0 auto;margin:3px 15px 4px 3px;padding:0;text-align:left;color:#fff;
  background:none;border:0;border-radius:8px;box-shadow:none;min-width:0}
.wvmd .wvmdCard:hover,.wvmd .wvmdCard:focus{background:none;box-shadow:none}
.wvmd .wvmdActor{width:120px}
.wvmd .wvmdRelated{width:160px}
.wvmd .wvmdPortrait,.wvmd .wvmdPoster{display:flex;align-items:center;justify-content:center;position:relative;
  overflow:hidden;background:#30233e;color:#fff}
.wvmd .wvmdPortrait{width:80px;height:80px;border-radius:50%;font-size:26px;font-weight:800}
.wvmd .wvmdPoster{width:100%;height:240px;border-radius:8px;font-size:32px;font-weight:800}
.wvmd .wvmdPortrait img,.wvmd .wvmdPoster img{position:absolute;top:0;left:0;width:100%;height:100%;object-fit:cover;visibility:hidden}
.wvmd .wvmdPortrait img{object-position:50% 20%}
.wvmd .wvmdPortrait img.wvmdLoaded,.wvmd .wvmdPoster img.wvmdLoaded{visibility:visible}
.wvmd .wvmdTone0{background:#3c2951}.wvmd .wvmdTone1{background:#47263e}.wvmd .wvmdTone2{background:#273e55}
.wvmd .wvmdTone3{background:#2d4247}.wvmd .wvmdTone4{background:#55402e}.wvmd .wvmdTone5{background:#4d3043}
.wvmd .wvmdCardName,.wvmd .wvmdCardDetail{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wvmd .wvmdCardName{margin-top:6px;font-weight:700;color:#fff}
.wvmd .wvmdCardDetail{color:#d8cedf;font-size:.9em}
.wvmd .wvmdAbout{background:#17141e;background:var(--wvmd-panel,#17141e);border:1px solid #3b3247;border-radius:12px;
  padding:20px 23px;margin-top:10px}
.wvmd .wvmdFactsGrid{display:flex;flex-wrap:wrap;margin:3px 0 0}
.wvmd .wvmdFact{width:25%;padding:7px 15px 9px 0;overflow-wrap:break-word}
.wvmd .wvmdFact dt{font-weight:700;color:#d9cee2;margin-bottom:3px}
.wvmd .wvmdFact dd{color:#fff}
.wvmd .wvmdCategory{min-height:40px;font-weight:bold;margin-top:12px;padding:6px 13px;border-radius:7px;background:#2e243a;
  border:1px solid #6a527c}
body.perf-lite .wvmd .wvmdTrack,body.perf-lite .wvmd .wvmdRail{transition:none!important}
@media (prefers-reduced-motion:reduce){.wvmd .wvmdTrack,.wvmd .wvmdRail{transition:none}}
@media(min-width:1450px) and (min-height:601px) and (orientation:landscape){
  .wvmd h1{font-size:90px}.wvmd h2{font-size:35px}
  .wvmd .wvmdMetadata,.wvmd .wvmdTagline,.wvmd .wvmdAction{font-size:23px}
  .wvmd .wvmdSynopsis{font-size:24px}.wvmd .wvmdCredits{font-size:19px}
  .wvmd .wvmdRelated{width:206px}.wvmd .wvmdPoster{height:309px}.wvmd .wvmdActor{width:146px}
}
@media(max-width:1050px){
  .wvmd h1{font-size:54px}.wvmd h2{font-size:22px}
  .wvmd .wvmdMetadata,.wvmd .wvmdCredits{font-size:14px}
  .wvmd .wvmdTagline,.wvmd .wvmdSynopsis,.wvmd .wvmdAction{font-size:16px}
  .wvmd .wvmdRelated{width:120px}.wvmd .wvmdPoster{height:180px}.wvmd .wvmdActor{width:94px}
}
@media(max-height:600px) and (orientation:landscape){
  .wvmd .wvmdHero{padding-top:74px;padding-bottom:26px}
  .wvmd .wvmdActions{margin-top:9px}.wvmd .wvmdBack{top:16px;width:44px;height:44px}
  .wvmd .wvmdEditorial{width:88%}.wvmd h1{font-size:50px}.wvmd h2{font-size:24px}
  .wvmd .wvmdAction,.wvmd .wvmdSynopsis,.wvmd .wvmdTagline{font-size:16px}
  .wvmd .wvmdActor{width:94px}.wvmd .wvmdRelated{width:120px}.wvmd .wvmdPoster{height:180px}
  .wvmd .wvmdAbout{padding:16px 20px}.wvmd .wvmdFact{padding-top:4px;padding-bottom:5px}
}
.wvmd.wvmdTouch{overflow-y:auto;-webkit-overflow-scrolling:touch}
.wvmd.wvmdTouch .wvmdTrack,.wvmd.wvmdTouch .wvmdRail{transform:none!important;transition:none!important}
.wvmd.wvmdTouch .wvmdRailViewport{overflow-x:auto;scrollbar-width:none;-webkit-overflow-scrolling:touch}
.wvmd.wvmdTouch .wvmdRailViewport::-webkit-scrollbar{display:none}
@media(max-width:900px) and (orientation:portrait){
  .wvmd.wvmdTouch .wvmdHero{min-height:auto;align-items:flex-end;padding:37vh 16px 28px}
  .wvmd.wvmdTouch .wvmdEditorial{width:100%}
  .wvmd.wvmdTouch h1{font-size:36px}.wvmd.wvmdTouch h2{font-size:20px}
  .wvmd.wvmdTouch .wvmdMetadata,.wvmd.wvmdTouch .wvmdSynopsis,.wvmd.wvmdTouch .wvmdTagline{font-size:16px}
  .wvmd.wvmdTouch .wvmdActions{flex-wrap:wrap}
  .wvmd.wvmdTouch .wvmdAction{font-size:16px}
  .wvmd.wvmdTouch .wvmdBackdrop img{object-position:63% top}
  .wvmd.wvmdTouch .wvmdBackdrop:after{background:linear-gradient(0deg,#0b0a10 1%,#0b0a10 22%,rgba(11,10,16,.90) 53%,transparent 98%)}
  .wvmd.wvmdTouch button.wvmdBack{position:fixed;left:14px;top:14px;top:calc(14px + env(safe-area-inset-top,0px));width:44px;height:44px}
  .wvmd.wvmdTouch .wvmdBelow{padding:0 16px calc(26px + env(safe-area-inset-bottom,0px))}
  .wvmd.wvmdTouch .wvmdAbout{padding:14px}.wvmd.wvmdTouch .wvmdFact{width:50%}
}
'''

SCRIPT = r'''
(function (global) {
'use strict';
var own = Object.prototype.hasOwnProperty;
function each(a, f) { for (var i=0; i<a.length; i++) f(a[i],i); }
function text(v) { return typeof v==='string' ? v.replace(/^\s+|\s+$/g,'') : ''; }
function words(v) {
  var arr=[];
  if (typeof v==='string') return text(v);
  if (Array.isArray(v)) each(v,function(s){if(text(s))arr.push(text(s));});
  return arr.join(', ');
}
function node(tag, cls, value) {
  var n=document.createElement(tag);
  if(cls)n.className=cls;
  if(value)n.textContent=value;
  return n;
}
function add(p, n) { p.appendChild(n); return n; }
function empty(n) { while(n.firstChild)n.removeChild(n.firstChild); }
function assign(target, source) {
  if(source)for(var k in source)if(own.call(source,k))target[k]=source[k];
  return target;
}
function runtime(value) {
  var n=Math.floor(Number(value));
  if(!isFinite(n)||n<1||n>1440)return '';
  var h=Math.floor(n/60), m=n%60;
  return (h?h+'h':'')+(h&&m?' ':'')+(m?m+(h?'min':' min'):'');
}
function knownRuntime(d, item) {
  var established=runtime(d.runtime_minutes||item.runtime_minutes), raw=text(d.duration||item.duration);
  if(established||!raw)return established;
  if(raw==='<1 min')return raw;
  var hms=/^(\d{1,2}):(\d{2}):\d{2}$/.exec(raw);
  if(hms)return runtime(+hms[1]*60 + +hms[2]);
  var min=/^(\d{1,4})(?:\s*min)?$/i.exec(raw);
  if(min)return runtime(+min[1]);
  return /^(?:\d{1,2}:\d{2}|\d{1,2}h(?:\s*\d{1,2}min)?)$/.test(raw)?raw:'';
}
function rating(value) {
  if(value===null||value===undefined||value==='')return '';
  var n=Number(value);
  return isFinite(n)&&n>0&&n<=10?n.toFixed(1).replace('.',','):'';
}
function certificate(value, detail) {
  var v=text(value);
  if(!v&&typeof value==='number')v=String(value);
  if(/^(L|Livre)$/i.test(v))return 'Livre';
  var m=/^(10|12|14|16|18)(?:\+| anos)?$/.exec(v);
  return m ? m[1]+(detail?' anos':'+') : v;
}
function date(value) {
  var m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(text(value));
  var months=['janeiro','fevereiro','março','abril','maio','junho','julho','agosto','setembro','outubro','novembro','dezembro'];
  return m && months[+m[2]-1] && +m[3]>0 && +m[3]<32 ?
    +m[3]+' de '+months[+m[2]-1]+' de '+m[1] : '';
}
function initials(value) {
  var clean=text(value).replace(/\([^)]*\)|\[[^\]]*\]/g,' '),
      p=clean.match(/[0-9a-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u3041-\u3096\u30a1-\u30fa\u3400-\u9fff\uac00-\ud7af]+/ig)||[];
  if(!p.length)return '';
  return (p[0].slice(0,p.length>1?1:2)+(p.length>1?p[p.length-1].charAt(0):'')).toUpperCase().slice(0,2);
}
function filmTitle(title,year) {
  return year?title.replace(new RegExp('\\s*\\('+year+'\\)\\s*$'),'')||title:title;
}
var countriesPt={
  'united states':'Estados Unidos','united states of america':'Estados Unidos','usa':'Estados Unidos',
  'united kingdom':'Reino Unido','uk':'Reino Unido','england':'Inglaterra','scotland':'Escócia',
  'wales':'País de Gales','northern ireland':'Irlanda do Norte','france':'França','germany':'Alemanha',
  'spain':'Espanha','italy':'Itália','japan':'Japão','south korea':'Coreia do Sul',
  'republic of korea':'Coreia do Sul','canada':'Canadá','brazil':'Brasil','mexico':'México',
  'australia':'Austrália','ireland':'Irlanda','india':'Índia','china':'China','hong kong':'Hong Kong',
  'argentina':'Argentina','portugal':'Portugal','sweden':'Suécia','denmark':'Dinamarca',
  'norway':'Noruega','finland':'Finlândia','poland':'Polônia','belgium':'Bélgica',
  'netherlands':'Países Baixos','switzerland':'Suíça','austria':'Áustria','greece':'Grécia',
  'new zealand':'Nova Zelândia','south africa':'África do Sul','czech republic':'República Tcheca',
  'czechia':'Tchéquia','russia':'Rússia','russian federation':'Rússia','turkey':'Turquia',
  'taiwan':'Taiwan','thailand':'Tailândia','philippines':'Filipinas','indonesia':'Indonésia',
  'vietnam':'Vietnã','united arab emirates':'Emirados Árabes Unidos','egypt':'Egito',
  'romania':'Romênia','colombia':'Colômbia','peru':'Peru','ukraine':'Ucrânia','israel':'Israel'
};
function localCountries(value) {
  var out=[];
  each(Array.isArray(value)?value:text(value).split(/\s*[,;]\s*/),function(entry){
    var name=text(entry), key=name.toLowerCase();
    if(name)out.push(own.call(countriesPt,key)?countriesPt[key]:name);
  });
  return out.join(', ');
}
function tone(value) {
  var n=0;
  for(var i=0;i<value.length;i++)n=(n+value.charCodeAt(i))%6;
  return ' wvmdTone'+n;
}
function safe(url) {
  if(typeof url!=='string'||/[\u0000-\u0020\\]/.test(url))return '';
  // Only same-site absolute paths or HTTPS references without userinfo.
  if(/^\/(?!\/)[A-Za-z0-9_-]/.test(url)||/^https:\/\/[^/?#@]+(?:[/?#]|$)/i.test(url))return url;
  return '';
}
function fraction(value) {
  var n=typeof value==='object'&&value ? Number(value.position)/Number(value.duration) : Number(value);
  return isFinite(n)&&n>0?Math.min(n,1):0;
}
function frame(f) { return global.requestAnimationFrame?global.requestAnimationFrame(f):global.setTimeout(f,16); }
function cancelFrame(n) { if(global.cancelAnimationFrame)global.cancelAnimationFrame(n);else global.clearTimeout(n); }
function create(root, cb) {
  cb=cb||{};
  var item=null,details={},opt={},rows=[],active=null,track=null,statusNode=null,playButton=null,favButton=null,laterButton=null,progress=null,fill=null;
  var visible=false,touch=false,measureFrame=0,paintFrame=0,loaded=false,limitY=0,lastArrow=0,lastKey='';
  var images=[],imageJobs=[];
  root.setAttribute('role','application');
  root.setAttribute('aria-label','Detalhes do filme');
  root.tabIndex=-1;

  function callback(name,args) {
    if(typeof cb[name]==='function')return cb[name].apply(null,args||[]);
  }
  function mobile() {
    var custom=callback('isTouch');
    return typeof custom==='boolean'?custom:!!(document.body.classList.contains('wv-mobile-portrait') ||
      global.matchMedia&&global.matchMedia('(max-width:900px) and (orientation:portrait) and (pointer:coarse)').matches);
  }
  function cancelImages() {
    images=[];
    each(imageJobs,function(job){clearTimeout(job.timer);job.img.onload=job.img.onerror=null;});
    imageJobs=[];
  }
  function pumpImages(preferred) {
    while(visible&&images.length&&imageJobs.length<3){
      var index=0;
      if(preferred)for(var n=0;n<images.length;n++)if(images[n].row===preferred){index=n;break;}
      startImage(images.splice(index,1)[0]);
    }
  }
  function startImage(job) {
    var img=job.img;
    imageJobs.push(job);
    function finish(ok){
      var pos=imageJobs.indexOf(job);
      if(pos<0)return;
      if(!ok&&job.at+1<job.src.length){
        clearTimeout(job.timer);job.timer=setTimeout(function(){finish(false);},4000);
        img.src=job.src[++job.at];return;
      }
      imageJobs.splice(pos,1);clearTimeout(job.timer);img.onload=img.onerror=null;
      if(ok)img.classList.add('wvmdLoaded');
      else if(img.parentNode)img.parentNode.removeChild(img);
      pumpImages(active&&active.row);
    }
    img.onload=function(){finish(true);};img.onerror=function(){finish(false);};
    job.timer=setTimeout(function(){finish(false);},4000);
    img.src=job.src[0];
  }
  function image(p, url, kind, row) {
    var prepared=Array.isArray(url),urls=prepared?url:[url], result=[];
    each(urls,function(value){
      if(!text(value))return;
      var mapped=!prepared&&typeof cb.image==='function'?callback('image',[value,kind]):value,src=safe(mapped);
      if(src&&result.indexOf(src)<0)result.push(src);
    });
    if(!result.length)return;
    var img=node('img');img.alt='';img.setAttribute('decoding','async');
    img.setAttribute('loading','eager');img.setAttribute('referrerpolicy','no-referrer');
    add(p,img);images.push({img:img,src:result,at:0,row:row||null,timer:0});
  }
  function row(key, anchor, rail, viewport) {
    var r={key:key,anchor:anchor,rail:rail||null,viewport:viewport||null,items:[],y:0,w:0,max:0,last:0};
    rows.push(r);return r;
  }
  function button(parent, r, label, cls, fn, id) {
    var b=node('button',cls,label);
    b.type='button';b.id=id||('wvmd-'+r.key+'-'+r.items.length);
    b.tabIndex=touch?0:-1;
    var o={button:b,row:r,index:r.items.length,key:b.id,fn:fn,x:0,right:0};
    r.items.push(o);
    b.onclick=function(){set(o);fn();};
    b.addEventListener('focus',function(){set(o);});
    return add(parent,b);
  }
  function labelActions() {
    var part=fraction(opt.progress);
    var resume=part>0&&part<.985;
    playButton.textContent=resume?'▶ Continuar':'▶ Assistir';
    favButton.textContent=opt.favorite?'★ Favoritado':'☆ Favoritar';
    favButton.setAttribute('aria-pressed',String(!!opt.favorite));
    if(laterButton){
      laterButton.textContent=opt.later?'Remover de Assistir mais tarde':'Assistir mais tarde';
      laterButton.setAttribute('aria-pressed',String(!!opt.later));
    }
    progress.hidden=!resume;
    if(resume){
      var pct=Math.max(1,Math.round(part*100));
      progress.setAttribute('aria-valuenow',String(pct));fill.style.width=pct+'%';
    }
  }
  function addRail(parent,key,title,data,actor) {
    if(!Array.isArray(data)||!data.length||!title)return;
    var good=[];
    each(data,function(entry){
      if(entry&&text(entry.name||entry.title))good.push(entry);
    });
    if(!good.length)return;
    var section=add(parent,node('section','wvmdSection'));
    add(section,node('h2','',title));
    var viewport=add(section,node('div','wvmdRailViewport'));
    var rail=add(viewport,node('div','wvmdRail'));
    var r=row(key,section,rail,viewport);
    each(good.slice(0,20),function(entry){
      var title=text(entry.name||entry.title);
      var card=button(rail,r,'','wvmdCard '+(actor?'wvmdActor':'wvmdRelated'),function(){callback(actor?'actor':'related',[entry]);});
      var visual=add(card,node('span',(actor?'wvmdPortrait':'wvmdPoster')+tone(title),initials(title)));
      visual.setAttribute('aria-hidden','true');
      var posters=actor?entry.photo:callback('posters',[entry])||
          [entry.thumb,entry.poster,entry.cover,entry.logo,entry.stream_icon,entry.backdrop];
      image(visual,posters,actor?'portrait':'poster',r);
      add(card,node('strong','wvmdCardName',title));
      if(actor&&text(entry.character))add(card,node('span','wvmdCardDetail',text(entry.character)));
    });
  }
  function fact(grid,name,val) {
    if(!val)return;
    var pair=add(grid,node('div','wvmdFact detailFact'));
    add(pair,node('dt','',name));add(pair,node('dd','',val));
  }
  function meta(parent,value,cls) { if(value)add(parent,node('span',cls||'',value)); }
  function voteString(v) {
    var n=Math.floor(Number(v));
    return n>0&&isFinite(n)?String(n).replace(/\B(?=(\d{3})+(?!\d))/g,'.'):'';
  }
  function draw(focusKey, keepTouch) {
    var scroll=keepTouch&&touch?root.scrollTop:0, prior=statusNode?statusNode.textContent:'',
        position=keepTouch&&!touch&&track?track.style.transform:'translate3d(0,0,0)';
    cancelImages();empty(root);rows=[];active=null;loaded=false;limitY=0;
    track=add(root,node('div','wvmdTrack'));
    track.style.transform=position;
    var bRow=row('back',null);
    var back=button(root,bRow,'','wvmdBack',function(){callback('back');},'detailClose');
    back.setAttribute('aria-label','Voltar');
    var hero=add(track,node('header','wvmdHero'));
    var backdrop=add(hero,node('div','wvmdBackdrop'));backdrop.setAttribute('aria-hidden','true');
    image(backdrop,text(details.backdrop)||text(item.backdrop),'backdrop');
    var editorial=add(hero,node('div','wvmdEditorial'));
    var m=add(editorial,node('div','wvmdMetadata'));
    var year=text(String(details.year||item.year||'')), genres=words(details.genres||item.genre);
    if(!/^(18|19|20|21)\d\d$/.test(year))year='';
    var run=knownRuntime(details,item), cert=certificate(details.certification,false), rate=rating(details.rating);
    var title=text(details.title)||text(item.name||item.title)||'Filme', category=text(details.category_name)||text(item.category_name||item.group)||text(details.category);
    title=filmTitle(title,year);
    var overview=text(details.overview)||text(item.synopsis||item.plot);
    if(!overview&&opt.synopsisState!=='loading'&&opt.synopsisState!=='failed')overview='Sem sinopse para este título.';
    meta(m,'FILME','wvmdKind');meta(m,year);meta(m,genres);meta(m,run);
    meta(m,cert,'wvmdCertificate');meta(m,rate&&'★ '+rate,'wvmdRating');
    var h=add(editorial,node('h1','',title));h.id='detailTitle';
    if(text(details.tagline))add(editorial,node('p','wvmdTagline',text(details.tagline)));
    var syn=add(editorial,node('p','wvmdSynopsis',overview));syn.id='detailSynopsis';syn.hidden=!overview;
    var credits=[],dir=words(details.directors),writers=words(details.writers);
    if(dir)credits.push('Direção: '+dir);if(writers)credits.push('Roteiro: '+writers);
    if(credits.length)add(editorial,node('p','wvmdCredits',credits.join(' • ')));
    var actions=add(editorial,node('div','wvmdActions')), aRow=row('play',hero);
    playButton=button(actions,aRow,'','wvmdAction wvmdPlay',function(){callback('play',[item]);},'detailPlay');
    favButton=button(actions,aRow,'','wvmdAction',function(){callback('favorite',[item,!opt.favorite]);},'detailFav');
    laterButton=opt.canLater?button(actions,aRow,'','wvmdAction',function(){callback('later',[item,!opt.later]);},'detailLater'):null;
    progress=add(editorial,node('div','wvmdProgress'));progress.setAttribute('role','progressbar');
    progress.setAttribute('aria-label','Progresso do filme');
    progress.setAttribute('aria-valuemin','0');progress.setAttribute('aria-valuemax','100');
    fill=add(progress,node('span','wvmdProgressFill'));
    labelActions();
    statusNode=add(editorial,node('p','wvmdStatus',prior));statusNode.id='wvMoviePlaybackStatus';
    statusNode.setAttribute('role','status');statusNode.setAttribute('aria-live','polite');

    var below=add(track,node('div','wvmdBelow'));
    addRail(below,'actor','Elenco',details.cast,true);
    addRail(below,'related-category',category&&'Mais em '+category,details.related_category,false);
    addRail(below,'related-year',year&&'Lançados em '+year,details.related_year,false);
    var original=text(details.original_title), d=date(details.release_date)||year, c=certificate(details.certification,true);
    var countries=localCountries(details.countries),studios=words(details.studios),v=votingText(rate,details.vote_count);
    if(original||d||run||genres||v||c||countries||studios||category){
      var about=add(below,node('section','wvmdSection wvmdAbout'));
      add(about,node('h2','','Sobre o filme'));
      var grid=add(about,node('dl','wvmdFactsGrid'));grid.id='detailFacts';
      fact(grid,'Título original',original);fact(grid,'Lançamento',d);fact(grid,'Duração',run);
      fact(grid,'Gêneros',genres);fact(grid,'Nota',v);fact(grid,'Classificação',c);
      fact(grid,'País',countries);fact(grid,'Produção',studios);
      if(category){
        var categoryRow=row('category',about);
        button(about,categoryRow,'Na sua lista: '+category,'wvmdCategory',function(){callback('category',[item,category]);},'wvMovieCategory');
      }
    }
    if(details.metadata_source==='tmdb')add(below,node('p','wvmdCredits',
      'Metadados complementares: TMDB. O WhoVision não é endossado nem certificado pelo TMDB.'));
    if(touch)root.scrollTop=scroll;
    focusControl(focusKey||'detailPlay');
    scheduleMeasure();pumpImages(active&&active.row);
  }
  function votingText(rate,votes) {
    var v=voteString(votes);
    return (rate?rate+' de 10':'')+(v?(rate?' • ':'')+v+' '+(Number(votes)===1?'voto':'votos'):'');
  }
  function scheduleMeasure() {
    if(measureFrame||!visible)return;
    measureFrame=frame(function(){
      measureFrame=0;if(!visible||!track||touch)return;
      var rootHeight=root.clientHeight;
      limitY=Math.max(0,track.offsetHeight-rootHeight);
      var reserve=Math.min(Math.round(rootHeight*.17),105);
      each(rows,function(r){
        // Measure untransformed positions; offsetTop is relative to the
        // positioned document track for anchors and each individual rail for cards.
        var y=0,n=r.anchor;
        while(n&&n!==track){y+=n.offsetTop;n=n.offsetParent;}
        var room=r.anchor?rootHeight-r.anchor.offsetHeight-16:rootHeight;
        r.y=Math.max(0,Math.min(limitY,y-Math.min(reserve,Math.max(16,room))));
        if(r.rail){
          r.w=r.viewport.clientWidth;
          each(r.items,function(o){o.x=o.button.offsetLeft;o.right=o.x+o.button.offsetWidth;});
          r.max=Math.max(0,r.items.length?r.items[r.items.length-1].right-r.w+20:0);
        }
      });
      loaded=true;paint();
    });
  }
  function paint() {
    if(!visible||!loaded||touch||!active)return;
    var r=active.row;
    if(r.key!=='back')track.style.transform='translate3d(0,'+(-r.y)+'px,0)';
    pumpImages(r);
    if(r.rail){
      // Retain the current window when the focused card already fits.
      var left=r.last;
      if(active.x<left+5)left=active.x-5;
      else if(active.right>left+r.w-18)left=active.right-r.w+18;
      left=Math.max(0,Math.min(r.max,left));r.last=left;
      r.rail.style.transform='translate3d('+(-left)+'px,0,0)';
    }
  }
  function set(o) {
    if(!o||active===o)return false;
    if(active)active.button.classList.remove('wvmdFocused');
    active=o;active.row.lastIndex=o.index;
    o.button.classList.add('wvmdFocused');root.setAttribute('aria-activedescendant',o.button.id);
    if(!paintFrame&&!touch)paintFrame=frame(function(){paintFrame=0;paint();});
    return true;
  }
  function focusControl(key) {
    if(typeof key==='string')key=key.replace(/^#/,'');
    var match=null;
    each(rows,function(r){each(r.items,function(o){if(o.key===key)match=o;});});
    if(!match)each(rows,function(r){if(r.key==='play')match=r.items[0];});
    if(!match)return false;
    set(match);
    return true;
  }
  function handleKey(ev) {
    if(!visible||!active||!ev||ev.altKey||ev.ctrlKey||ev.metaKey||ev.shiftKey&&ev.key!=='Tab')return false;
    var code=ev.keyCode||ev.which, key=ev.key;
    var keys={8:'Back',13:'Enter',27:'Back',37:'ArrowLeft',38:'ArrowUp',39:'ArrowRight',40:'ArrowDown',461:'Back',10009:'Back',166:'Back',4:'Back'};
    if(key==='Escape'||key==='BrowserBack'||key==='Backspace'||key==='GoBack')key='Back';
    if(key==='Left'||key==='Right'||key==='Up'||key==='Down')key='Arrow'+key;
    if(!key||key==='Unidentified')key=keys[code];
    if(key==='Back'){if(!ev.repeat)callback('back');return true;}
    if(touch)return false;
    if(key==='Tab'){
      var controls=[];
      each(rows,function(r){each(r.items,function(o){controls.push(o);});});
      if(controls.length){var index=controls.indexOf(active);
        set(controls[(index+(ev.shiftKey?-1:1)+controls.length)%controls.length]);}
      return true
    }
    if(key==='Enter'||key==='Accept'||key==='OK'){if(!ev.repeat)active.fn();return true;}
    if(key!=='ArrowLeft'&&key!=='ArrowRight'&&key!=='ArrowUp'&&key!=='ArrowDown')return false;
    var t=Date.now();
    if(ev.repeat&&key===lastKey&&t-lastArrow<85)return true;
    lastKey=key;lastArrow=t;
    var r=active.row;
    if(key==='ArrowLeft'||key==='ArrowRight'){
      var x=active.index+(key==='ArrowLeft'?-1:1);
      if(r.items[x])set(r.items[x]);
    }else{
      var next=rows.indexOf(r)+(key==='ArrowUp'?-1:1);
      if(rows[next]&&rows[next].items.length)set(rows[next].items[rows[next].lastIndex||0]||rows[next].items[0]);
    }
    return true;
  }
  function onResize() {
    if(!visible)return;
    var now=mobile();
    if(now!==touch){
      var current=active&&active.key;
      touch=now;
      root.classList.toggle('wvmdTouch',touch);
      draw(current,false);
    }else scheduleMeasure();
  }
  function show(next,data,options) {
    item=next||{};details=assign({},data);opt=assign({},options);
    visible=true;root.hidden=false;touch=mobile();root.classList.toggle('wvmdTouch',touch);
    statusNode=null;draw(opt.focusTarget,false);
    if(!touch){try{root.focus({preventScroll:true});}catch(ignore){root.focus();}}
  }
  function patch(data,options) {
    if(!visible)return;
    var wasLater=!!opt.canLater;assign(opt,options);
    if(data||wasLater!==!!opt.canLater){if(data)assign(details,data);draw(active&&active.key,true);}
    else labelActions();
  }
  function hide() {
    if(measureFrame)cancelFrame(measureFrame);
    if(paintFrame)cancelFrame(paintFrame);
    measureFrame=0;paintFrame=0;lastArrow=0;lastKey='';visible=false;loaded=false;root.hidden=true;cancelImages();
    root.removeAttribute('aria-activedescendant');empty(root);active=null;rows=[];track=null;statusNode=null;
    playButton=null;favButton=null;laterButton=null;progress=null;fill=null;
    item=null;details={};opt={};
  }
  function status(message) {if(statusNode)statusNode.textContent=text(message);}
  global.addEventListener('resize',onResize);
  return {show:show, patch:patch, hide:hide, isVisible:function(){return visible;}, handleKey:handleKey,
    focusControl:focusControl,captureFocus:function(){return active&&active.key;},status:status,
    destroy:function(){hide();global.removeEventListener('resize',onResize);}};
}
global.WvMovieDetails={create:create};
})(window);
'''
