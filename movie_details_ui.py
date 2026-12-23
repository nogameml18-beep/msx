"""Static fragments for the cinematic movie details component."""

HTML = '<section id="wvMovieDetails" class="wvmd" hidden></section>'

STYLE = r'''
.wvmd[hidden]{display:none!important}
.wvmd{position:fixed;z-index:105;top:0;right:0;bottom:0;left:0;outline:none;
  color:#fff;background:#080a12;text-align:left;overflow:hidden;overscroll-behavior:contain;
  font:normal 16px/1.4 system-ui,Arial,sans-serif}
.wvmd *,.wvmd *:before,.wvmd *:after{box-sizing:border-box}
.wvmd button{font:inherit;color:inherit;cursor:pointer;touch-action:manipulation;border:0}
.wvmd p,.wvmd h1,.wvmd h2,.wvmd dd,.wvmd dt{margin:0}
.wvmd .wvmdTrack,.wvmd .wvmdRail{transform:translate3d(0,0,0);transition:transform 130ms cubic-bezier(.2,.7,.3,1)}
.wvmd .wvmdTrack{position:relative}
.wvmd .wvmdTop{position:absolute;z-index:5;top:0;left:0;right:0;height:64px;
  background:linear-gradient(180deg,#121120,#080a12);border-bottom:1px solid #211d30}
.wvmd .wvmdPort{position:absolute;top:64px;right:0;bottom:0;left:0;overflow:hidden}
.wvmd button.wvmdFocused{outline:3px solid #fff;outline-offset:3px}
.wvmd button:focus-visible{outline:3px solid #fff;outline-offset:3px}
.wvmd button.wvmdBack{position:absolute;left:5vw;top:50%;transform:translateY(-50%);display:flex;align-items:center;
  justify-content:center;width:40px;height:40px;padding:0;background:rgba(8,10,18,.78);border:1px solid #625e6f;border-radius:50%;
  color:#fff;font-size:26px;line-height:1;box-shadow:none}
.wvmd button.wvmdBack:before{content:'';display:block;width:11px;height:11px;border-bottom:3px solid currentColor;
  border-left:3px solid currentColor;transform:translateX(2px) rotate(45deg)}
.wvmd button.wvmdBack.wvmdFocused{background:#fff;color:#17111c}
.wvmd button.wvmdBack:focus-visible{background:#fff;color:#17111c}
.wvmd .wvmdHero{position:relative;display:flex;align-items:flex-end;min-height:calc(55.5vh - 64px);padding:4px 5vw 2.2vh}
.wvmd .wvmdBackdrop,.wvmd .wvmdBackdrop:after,.wvmd .wvmdBackdrop img{position:absolute;top:0;right:0;left:0;width:100%}
.wvmd .wvmdBackdrop{height:68vh;pointer-events:none;
  background:#07080B}
.wvmd .wvmdBackdrop img,.wvmd .wvmdBackdrop:after{height:100%;bottom:0}
.wvmd .wvmdBackdrop img{object-fit:cover;object-position:65% 25%;visibility:hidden}
.wvmd img.wvmdLoaded{visibility:visible}
.wvmd .wvmdBackdrop:after{content:'';pointer-events:none;
  background:linear-gradient(180deg,transparent 26%,rgba(7,8,11,.45) 58%,#07080B 100%),
    linear-gradient(90deg,rgba(7,8,11,.97) 0%,rgba(7,8,11,.82) 44%,rgba(7,8,11,.28) 74%,rgba(7,8,11,.05) 100%)}
.wvmd .wvmdEditorial{position:relative;z-index:1;width:66%}
.wvmd .wvmdMetadata{display:flex;flex-wrap:nowrap;align-items:center;color:#ece6f2;
  font-size:15px;margin-bottom:6px;white-space:nowrap}
.wvmd .wvmdMetadata>*{margin-right:10px;flex:0 0 auto}
.wvmd .wvmdMetadata>*:last-child{margin-right:0}
.wvmd .wvmdMetadata>*+*:not(.wvmdCertificate):not(.wvmdRating):before{content:'•';margin-right:8px;color:#aaa4b5}
.wvmd .wvmdGenres{flex:0 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis}
.wvmd .wvmdKind{padding:2px 7px;border-radius:4px;background:rgba(8,10,18,.7);border:1px solid #706979;
  color:#fff;font-size:.8em;font-weight:800;letter-spacing:.12em}
.wvmd .wvmdCertificate{display:inline-flex;align-items:center;justify-content:center;width:25px;height:25px;
  padding:0;border:1px solid rgba(255,255,255,.42);border-radius:4px;font-size:.85em;font-weight:800;color:#fff}
.wvmd .wvmdCertL{background:#167346}
.wvmd .wvmdCert10{background:#185996}
.wvmd .wvmdCert12{background:#f4ce43;color:#171207}
.wvmd .wvmdCert14{background:#f3913d;color:#211207}
.wvmd .wvmdCert16{background:#be1c2e}
.wvmd .wvmdCert18{background:#08080b}
.wvmd .wvmdRating{color:#ffd66b;font-weight:700}
.wvmd h1{font-family:'Arial Narrow','Liberation Sans Narrow',system-ui,Arial,sans-serif;
  font-size:63px;line-height:.98;letter-spacing:.01em;font-weight:800;text-transform:uppercase;
  overflow:hidden;overflow-wrap:break-word;max-height:1.96em;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2}
.wvmd h1.wvmdLongTitle{font-size:46px}
.wvmd .wvmdTagline{margin-top:.4em;color:#eee7f4;font-style:italic;font-size:16px}
.wvmd .wvmdTagline,.wvmd .wvmdCredits,.wvmd .wvmdCardName,.wvmd .wvmdCardDetail{
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wvmd .wvmdSynopsis[hidden]{display:none!important}
.wvmd .wvmdSynopsis{margin-top:.55em;color:#f5f1f8;font-size:17px;line-height:1.5;max-height:4.5em;text-shadow:0 1px 8px rgba(0,0,0,.7);
  overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3}
.wvmd .wvmdCredits{margin-top:.55em;color:#e1d8eb;font-size:14px}
.wvmd .wvmdActions{position:relative;display:flex;flex-wrap:nowrap;align-items:center;margin:10px 0 0;gap:10px}
.wvmd .wvmdAction{position:relative;display:inline-flex;align-items:center;justify-content:center;
  height:42px;margin-right:0;padding:0 20px;border-radius:999px;border:1px solid rgba(255,255,255,.28);border-radius:8px;
  background:rgba(255,255,255,.08);font-size:16px;font-weight:700;white-space:nowrap;box-shadow:none}
.wvmd .wvmdAction:last-child{margin-right:0}
#wvMovieDetails #detailPlay{background:#e50914;border-color:#e50914;color:#fff}
.wvmd .wvmdLater{width:42px;padding:0}
.wvmd .wvmdLater svg{width:18px;height:20px;display:block;pointer-events:none}
.wvmd .wvmdLater[aria-pressed=true]{background:#462562;border-color:#be8cf3;color:#eed8ff}
.wvmd .wvmdLater[aria-pressed=true] svg{fill:currentColor}
.wvmd .wvmdLater.wvmdFocused:after{content:attr(aria-label);position:absolute;left:calc(100% + 8px);top:4px;
  z-index:2;padding:3px 8px;border-radius:4px;background:#251a36;color:#fff;font-size:.8em;pointer-events:none}
.wvmd .wvmdProgress{position:absolute;left:0;bottom:-8px;height:4px;width:100%;max-width:150px;border-radius:4px;overflow:hidden;background:#746681}
.wvmd .wvmdProgress[hidden]{display:none}
.wvmd .wvmdProgressFill{height:100%;display:block;background:#ff5861}
.wvmd .wvmdStatus{color:#ffe5e5;max-width:65ch;font-size:14px}
.wvmd .wvmdStatus:not(:empty){margin-top:11px}
.wvmd .wvmdBelow{position:relative;z-index:1;padding:2px 5vw 32px}
.wvmd .wvmdSection{position:relative;margin-bottom:16px;padding:0}
.wvmd .wvmdCast{margin-bottom:12px}
.wvmd .wvmdCast .wvmdRailViewport.wvmdFocused{outline:3px solid #b87aff;outline-offset:-3px;border-radius:8px}
.wvmd .wvmdCast .wvmdActor{cursor:default}
.wvmd h2{font-size:24px;line-height:1.2;margin-bottom:6px;font-weight:750}
.wvmd .wvmdCategoryMarker{display:inline-block;margin:0 .2em;color:#d0a9ff;font-size:.65em;vertical-align:middle}
.wvmd .wvmdRailViewport{overflow:hidden;padding:5px 4px 7px;position:relative;outline:none}
.wvmd .wvmdRail{display:flex;align-items:flex-start;width:-webkit-max-content;width:max-content;min-width:100%;position:relative}
.wvmd .wvmdCard{display:block;flex:0 0 auto;margin:3px 13px 4px 3px;padding:0;text-align:left;color:#fff;
  background:none;border:0;border-radius:8px;box-shadow:none;min-width:0}
.wvmd .wvmdCard:hover,.wvmd .wvmdCard:focus{background:none;box-shadow:none}
.wvmd .wvmdActor{width:98px;text-align:center}
.wvmd .wvmdRelated{width:154px}
.wvmd .wvmdRelated.wvmdFocused{outline:none}
.wvmd .wvmdRelated:focus-visible{outline:none}
.wvmd .wvmdRelated.wvmdFocused .wvmdPoster{outline:4px solid #fff;outline-offset:0}
.wvmd .wvmdRelated:focus-visible .wvmdPoster{outline:4px solid #fff;outline-offset:0}
.wvmd .wvmdPortrait,.wvmd .wvmdPoster{display:flex;align-items:center;justify-content:center;position:relative;
  overflow:hidden;background:#30233e;color:#fff}
.wvmd .wvmdPortrait{width:76px;height:76px;margin:0 auto;border-radius:50%;font-size:24px;font-weight:800}
.wvmd .wvmdPoster{width:100%;height:231px;border-radius:8px;font-size:15px;font-weight:700;line-height:1.35;text-align:center;padding:14px;color:#cfd3e0;background:#14161f}
.wvmd .wvmdPortrait img,.wvmd .wvmdPoster img{position:absolute;top:0;left:0;width:100%;height:100%;object-fit:cover;visibility:hidden}
.wvmd .wvmdPortrait img{object-position:50% 20%}
.wvmd .wvmdPortrait img.wvmdLoaded,.wvmd .wvmdPoster img.wvmdLoaded{visibility:visible}
.wvmd .wvmdTone0{background:#3c2951}.wvmd .wvmdTone1{background:#47263e}.wvmd .wvmdTone2{background:#273e55}
.wvmd .wvmdTone3{background:#2d4247}.wvmd .wvmdTone4{background:#55402e}.wvmd .wvmdTone5{background:#4d3043}
.wvmd .wvmdCardName,.wvmd .wvmdCardDetail{display:block}
.wvmd .wvmdCardName{margin-top:5px;font-weight:700;color:#fff}
.wvmd .wvmdRelated .wvmdCardName{white-space:normal;display:-webkit-box;-webkit-box-orient:vertical;
 -webkit-line-clamp:2;overflow:hidden;text-overflow:ellipsis;overflow-wrap:break-word;
 height:calc(2*1.3em + 6px);line-height:1.3;padding-top:4px}
.wvmd .wvmdCardDetail{color:#dbd3e1;font-size:.86em}
.wvmd .wvmdActor .wvmdCardName,.wvmd .wvmdActor .wvmdCardDetail{white-space:normal;overflow-wrap:break-word;
  font-size:13px;line-height:1.16;max-height:2.32em;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2}
.wvmd .wvmdActor .wvmdCardDetail{font-size:12px;margin-top:2px}
.wvmd .wvmdAbout{background:#17141e;border:1px solid #3b3247;border-radius:12px;padding:14px 18px;margin-top:8px}
.wvmd .wvmdFactsGrid{display:flex;flex-wrap:wrap;margin:3px 0 0}
.wvmd .wvmdFact{width:25%;min-width:0;padding:4px 12px 5px 0;overflow-wrap:break-word;word-wrap:break-word}
.wvmd .wvmdFact dt{font-weight:700;color:#d9cee2;margin-bottom:3px}
.wvmd .wvmdFact dd{color:#fff}
.wvmd .wvmdCategory{min-height:40px;max-width:100%;white-space:normal;overflow-wrap:break-word;font-weight:bold;margin-top:12px;padding:6px 13px;border-radius:7px;background:#2e243a;
  border:1px solid #6a527c}
body.perf-lite .wvmd .wvmdTrack,body.perf-lite .wvmd .wvmdRail{transition:none!important}
@media (prefers-reduced-motion:reduce){.wvmd .wvmdTrack,.wvmd .wvmdRail{transition:none}}
@media(min-width:1450px) and (min-height:601px) and (orientation:landscape){
  .wvmd h1{font-size:84px}.wvmd h1.wvmdLongTitle{font-size:70px}.wvmd h2{font-size:32px}
  .wvmd .wvmdMetadata,.wvmd .wvmdTagline,.wvmd .wvmdAction{font-size:21px}
  .wvmd .wvmdMetadata>*{margin-right:15px}
  .wvmd .wvmdCertificate{width:31px;height:31px}
  .wvmd .wvmdAction{height:54px;padding:0 20px}.wvmd .wvmdLater{width:54px;padding:0}
  .wvmd button.wvmdBack{width:52px;height:52px}
  .wvmd .wvmdTop{height:82px}.wvmd .wvmdPort{top:82px}
  .wvmd .wvmdHero{min-height:calc(55.5vh - 82px)}
  .wvmd .wvmdSynopsis{font-size:23px}.wvmd .wvmdCredits{font-size:18px}
  .wvmd .wvmdRelated{width:232px}.wvmd .wvmdPoster{height:348px}
  .wvmd .wvmdActor{width:152px;margin-right:16px}.wvmd .wvmdPortrait{width:112px;height:112px;font-size:32px}
  .wvmd .wvmdActor .wvmdCardName{font-size:18px}.wvmd .wvmdActor .wvmdCardDetail{font-size:16px}
}
@media(max-width:1050px) and (orientation:landscape){
  .wvmd h1{font-size:44px}.wvmd h1.wvmdLongTitle{font-size:32px}.wvmd h2{font-size:20px}
  .wvmd .wvmdMetadata,.wvmd .wvmdCredits{font-size:12px}
  .wvmd .wvmdMetadata>*{margin-right:7px}
  .wvmd .wvmdCertificate{width:21px;height:21px}
  .wvmd .wvmdTagline,.wvmd .wvmdSynopsis,.wvmd .wvmdAction{font-size:14px}
  .wvmd .wvmdAction{height:36px}.wvmd .wvmdLater{width:36px}
  .wvmd .wvmdRelated{width:118px}.wvmd .wvmdPoster{height:177px}
  .wvmd .wvmdActor{width:84px;margin-right:10px}.wvmd .wvmdPortrait{width:58px;height:58px;font-size:20px}
  .wvmd .wvmdActor .wvmdCardName{font-size:11px}.wvmd .wvmdActor .wvmdCardDetail{font-size:10px}
  .wvmd button.wvmdBack{width:35px;height:35px}
  .wvmd .wvmdTop{height:55px}.wvmd .wvmdPort{top:55px}
  .wvmd .wvmdHero{min-height:calc(55.5vh - 55px);padding-bottom:1vh}
  .wvmd .wvmdCast{margin-bottom:5px}
  .wvmd .wvmdCredits{margin-top:.25em}
  .wvmd .wvmdActions{margin-top:5px}
  .wvmd .wvmdActions{margin-top:8px}
  .wvmd .wvmdAbout{padding:16px 20px}.wvmd .wvmdFact{padding-top:4px;padding-bottom:5px}
}
.wvmd.wvmdTouch .wvmdPort{overflow-y:auto;-webkit-overflow-scrolling:touch;overscroll-behavior:contain}
.wvmd.wvmdTouch .wvmdTrack,.wvmd.wvmdTouch .wvmdRail{transform:none!important;transition:none!important}
.wvmd.wvmdTouch .wvmdRailViewport{overflow-x:auto;scrollbar-width:none;-webkit-overflow-scrolling:touch}
.wvmd.wvmdTouch .wvmdRailViewport::-webkit-scrollbar{display:none}
.wvmd.wvmdTouch .wvmdLater.wvmdFocused:after{display:none}
@media(max-width:900px) and (orientation:portrait){
  .wvmd.wvmdTouch .wvmdHero{min-height:0;align-items:flex-end;padding:14vh 16px 16px}
  .wvmd.wvmdTouch .wvmdTop{height:58px;height:calc(58px + env(safe-area-inset-top,0px));padding-top:env(safe-area-inset-top,0px)}
  .wvmd.wvmdTouch .wvmdPort{top:58px;top:calc(58px + env(safe-area-inset-top,0px))}
  .wvmd.wvmdTouch .wvmdEditorial{width:100%}
  .wvmd.wvmdTouch h1,.wvmd.wvmdTouch h1.wvmdLongTitle{font-size:32px}.wvmd.wvmdTouch h2{font-size:20px}
  .wvmd.wvmdTouch .wvmdMetadata{font-size:13px;flex-wrap:wrap}
  .wvmd.wvmdTouch .wvmdMetadata>*{margin-bottom:4px}
  .wvmd.wvmdTouch .wvmdSynopsis{font-size:15px;display:block;max-height:none}
  .wvmd.wvmdTouch .wvmdCredits{white-space:normal}
  .wvmd.wvmdTouch .wvmdActions{flex-wrap:wrap;margin-top:8px}
  .wvmd.wvmdTouch .wvmdAction{font-size:15px;min-height:48px;margin-top:5px;padding:0 9px}
  .wvmd.wvmdTouch .wvmdLater{width:48px;padding:0}
  .wvmd.wvmdTouch .wvmdBackdrop{height:43vh}
  .wvmd.wvmdTouch .wvmdBackdrop img{object-position:65% 20%}
  .wvmd.wvmdTouch button.wvmdBack{position:absolute;left:16px;top:auto;bottom:7px;transform:none;width:44px;height:44px}
  .wvmd.wvmdTouch .wvmdBelow{padding:0 16px 28px;padding-bottom:calc(28px + env(safe-area-inset-bottom,0px))}
  .wvmd.wvmdTouch .wvmdCast{min-height:0;margin-bottom:18px}
  .wvmd.wvmdTouch .wvmdRelated{width:116px}.wvmd.wvmdTouch .wvmdPoster{height:174px}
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
function classInd(value) {
  var label=certificate(value,true);
  if(label==='Livre')return {rank:'L',label:'Classificação indicativa: Livre'};
  var age=/^(10|12|14|16|18) anos$/.exec(label);
  return age?{rank:age[1],label:'Classificação indicativa: '+label}:null;
}
function bookmark() {
  var ns='http://www.w3.org/2000/svg',icon=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
  icon.setAttribute('viewBox','0 0 20 24');icon.setAttribute('aria-hidden','true');
  icon.setAttribute('focusable','false');icon.setAttribute('fill','none');
  path.setAttribute('d','M4 2h12a1 1 0 0 1 1 1v19l-7-4-7 4V3a1 1 0 0 1 1-1z');
  path.setAttribute('stroke','currentColor');path.setAttribute('stroke-width','2');
  path.setAttribute('stroke-linejoin','round');add(icon,path);return icon;
}
function date(value) {
  var m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(text(value));
  var months=['janeiro','fevereiro','março','abril','maio','junho','julho','agosto','setembro','outubro','novembro','dezembro'];
  return m && months[+m[2]-1] && +m[3]>0 && +m[3]<32 ?
    +m[3]+' de '+months[+m[2]-1]+' de '+m[1] : '';
}
function initials(value,poster) {
  var clean=text(value).replace(/\([^)]*\)|\[[^\]]*\]/g,' ');
  if(poster){
    // Strip only explicitly delimited technical prefixes; keep numeric film titles.
    clean=clean.replace(/^\s*(?:(?:4K|UHD|2160P|FHD|FULL[ -]?HD|1080P|HD|720P|SD|480P|HDR(?:10\+?)?|DUB(?:LADO)?|LEG(?:ENDADO)?)\s*)+(?:[|:·–—-]+\s*)(?:(?:18|19|20|21)\d{2}\s*[|:·–—-]+\s*)?/i,'');
    var badge=/(?:^|[\s|:·-]+)(?:4K|UHD|2160P|FHD|FULL[ -]?HD|1080P|HD|720P|SD|480P|HDR(?:10\+?)?|DUB(?:LADO)?|LEG(?:ENDADO)?)[\s|:·-]*$/i,previous;
    do{previous=clean;clean=clean.replace(badge,'');}while(clean!==previous);
  }
  var p=clean.match(/[0-9a-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u3041-\u3096\u30a1-\u30fa\u3400-\u9fff\uac00-\ud7af]+/ig)||[];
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
  var item=null,details={},opt={},rows=[],active=null,track=null,port=null,statusNode=null,playButton=null,favButton=null,laterButton=null,progress=null,fill=null;
  var visible=false,touch=false,measureFrame=0,paintFrame=0,loaded=false,limitY=0,lastArrow=0,lastKey='';
  var backChrome=null,backRow=null;
  var images=[],imageJobs=[],portraits=Object.create(null),portraitKeys=[];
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
  function keepPortraits() {
    each(root.querySelectorAll('.wvmdPortrait img.wvmdLoaded'),function(img){
      var key=img._wvPortraitKey;
      if(!key||!img.complete||!img.naturalWidth)return;
      var index=portraitKeys.indexOf(key);
      if(index>=0)portraitKeys.splice(index,1);
      portraitKeys.push(key);portraits[key]=img;
      img.parentNode.removeChild(img);
    });
    // Keep only decoded thumbnails; don't retain hidden detail trees or backdrops.
    while(portraitKeys.length>48)delete portraits[portraitKeys.shift()];
  }
  function cancelImages() {
    images=[];
    each(imageJobs,function(job){
      if(typeof job.img._wvArtworkCancel==='function')job.img._wvArtworkCancel();
      clearTimeout(job.timer);job.img.onload=job.img.onerror=null;job.img.removeAttribute('src');
    });
    imageJobs=[];
  }
  function pumpImages(preferred) {
    while(visible&&images.length&&imageJobs.length<3){
      var index=-1,best=10;
      for(var n=0;n<images.length;n++){
        var job=images[n],r=job.row,onFocus=r&&active&&active.row===r;
        if(job.poster&&job.card>=(touch?6:12)&&
            !(touch?r.wantFirst<=job.card&&job.card<=r.wantLast:
                     onFocus&&job.card>=active.index-4&&job.card<=active.index+9))continue;
        var rank=r===preferred?0:job.near?1:2;
        if(rank<best){best=rank;index=n;if(!rank)break;}
      }
      if(index<0)return;
      startImage(images.splice(index,1)[0]);
    }
  }
  function startImage(job) {
    var img=job.img,owner=item,shared=global.WvArtworkQueue&&global.WvArtworkQueue.shared;
    imageJobs.push(job);
    function current(){
      return visible&&imageJobs.indexOf(job)>=0&&callback('artworkValid',[owner])!==false;
    }
    function load(src){
      if(!current())return;
      if(shared){
        shared.image(img,src,current,function(){
          return active&&active.row===job.row&&active.index===job.card?5:job.near?4:1;
        },4000).then(function(ok){finish(ok===true);});
      }else{
        img.onload=function(){finish(true);};img.onerror=function(){finish(false);};
        job.timer=setTimeout(function(){finish(false);},4000);
        img.src=src;
      }
    }
    function finish(ok){
      var pos=imageJobs.indexOf(job);
      if(pos<0)return;
      clearTimeout(job.timer);img.onload=img.onerror=null;
      if(!current())ok=false;
      else if(!ok&&job.at+1<job.src.length){load(job.src[++job.at]);return;}
      else if(!ok&&job.fallback){
        var resolve=job.fallback;job.fallback=null;
        img.removeAttribute('src');
        resolve(img).then(function(url){
          if(!current()){finish(false);return;}
          var src=safe(url);
          if(!src||job.src.indexOf(src)>=0){finish(false);return;}
          load(src);
        },function(){finish(false);});return;
      }
      imageJobs.splice(pos,1);
      if(ok)img.classList.add('wvmdLoaded');
      else if(img.parentNode)img.parentNode.removeChild(img);
      pumpImages(active&&active.row);
    }
    if(job.src.length)load(job.src[0]);else finish(false);
  }
  function image(p, url, kind, row, fallback, actorKey) {
    var prepared=Array.isArray(url),urls=prepared?url:[url], result=[];
    each(urls,function(value){
      if(!text(value))return;
      var mapped=!prepared&&typeof cb.image==='function'?callback('image',[value,kind]):value,src=safe(mapped);
      if(src&&result.indexOf(src)<0)result.push(src);
    });
    if(!result.length&&!fallback)return;
    // Cast entries sharing an image URL still own distinct decoded nodes.
    var key=kind==='portrait'?JSON.stringify([item.version,item.id,item.seq,item._wvLegacyIndex,actorKey,result[0]]):'';
    if(key&&portraits[key]){
      var cached=portraits[key];
      delete portraits[key];portraitKeys.splice(portraitKeys.indexOf(key),1);
      add(p,cached);return;
    }
    var img=node('img');img.alt='';img._wvPortraitKey=key;img.setAttribute('decoding','async');
    img.setAttribute('loading','eager');img.setAttribute('referrerpolicy','no-referrer');
    if(kind==='poster'){img.width=154;img.height=231;}
    var near=kind==='backdrop'||row&&row.items.length<=(kind==='poster'?6:3);
    add(p,img);images.push({img:img,src:result,at:0,row:row||null,near:near,poster:kind==='poster',card:row?row.items.length-1:0,timer:0,fallback:fallback});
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
      var laterLabel=opt.later?'Remover de Assistir mais tarde':'Assistir mais tarde';
      laterButton.setAttribute('aria-label',laterLabel);
      laterButton.setAttribute('title',laterLabel);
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
    var more=key==='related-category',
        section=add(parent,node('section','wvmdSection'+(actor?' wvmdCast':more?' wvmdMore':''))),
        heading=add(section,node('h2'));
    if(more){
      add(heading,document.createTextNode('Mais em '));
      var marker=add(heading,node('span','wvmdCategoryMarker','▶'));marker.setAttribute('aria-hidden','true');
      add(heading,document.createTextNode(title));
    }else heading.textContent=title;
    var viewport=add(section,node('div','wvmdRailViewport'));
    var rail=add(viewport,node('div','wvmdRail'));
    var r=row(key,section,rail,viewport);
    if(actor){
      // A single remote focus stop scrolls the informational cast list. No
      // person is an action, link or individual focus target on any device.
      r.cast=true;viewport.id='wvmdCastRail';viewport.setAttribute('role','region');
      viewport.setAttribute('aria-label','Elenco');viewport.tabIndex=touch?0:-1;
      rail.setAttribute('role','list');
      if(!touch){
        var control={button:viewport,row:r,index:0,key:viewport.id,fn:function(){},x:0,right:0};
        r.items.push(control);viewport.addEventListener('focus',function(){set(control)});
      }
    }
    if(touch&&!actor)viewport.addEventListener('scroll',function(){
      if(r.scrollFrame)return;
      r.scrollFrame=frame(function(){
        r.scrollFrame=0;if(!visible||!root.contains(viewport)||!r.items.length)return;
        // Read only the active touch rail in a scheduled frame.
        var step=r.items[0].button.offsetWidth+16;
        r.wantFirst=Math.max(0,Math.floor(viewport.scrollLeft/step)-1);
        r.wantLast=Math.ceil((viewport.scrollLeft+viewport.clientWidth)/step)+2;
        pumpImages(r);
      });
    });
    each(good.slice(0,20),function(entry){
      var title=text(entry.name||entry.title);
      var card=actor?add(rail,node('div','wvmdCard wvmdActor')):
        button(rail,r,'','wvmdCard wvmdRelated',function(){callback('related',[entry]);});
      if(actor){card.setAttribute('role','listitem');card.id='wvmd-cast-'+rail.children.length;card.setAttribute('title',title+(text(entry.character)?' — '+text(entry.character):''));}
      var visual=add(card,node('span',(actor?'wvmdPortrait':'wvmdPoster')+tone(title),initials(title,!actor)));
      visual.setAttribute('aria-hidden','true');
      var posters=actor?entry.photo:callback('posters',[entry])||
          [entry.thumb,entry.poster,entry.cover,entry.logo,entry.stream_icon,entry.tmdb_poster];
      image(visual,posters,actor?'portrait':'poster',r,!actor&&typeof cb.posterFallback==='function'?
        function(img){return callback('posterFallback',[entry,img]);}:null,
        actor?[entry.tmdb_person_id||entry.id,title,entry.character,card.id]:null);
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
    var scroll=keepTouch&&touch&&port?port.scrollTop:0, prior=statusNode?statusNode.textContent:'',
        position=keepTouch&&!touch&&track?track.style.transform:'translate3d(0,0,0)',
        oldCast=root.querySelector('.wvmdCast .wvmdRailViewport'),castPos=0;
    if(keepTouch&&oldCast){
      if(touch)castPos=oldCast.scrollLeft;else each(rows,function(r){if(r.cast)castPos=r.last});
    }
    keepPortraits();cancelImages();
    if(active)active.button.classList.remove('wvmdFocused');
    rows=[];active=null;loaded=false;limitY=0;
    // The close affordance belongs to the screen, not its asynchronous
    // metadata. Keep the same attached DOM node and row when replacing content
    // so an ongoing touch, keyboard focus or accessibility action still works.
    if(backChrome&&backChrome.parentNode===root){
      while(root.lastChild!==backChrome)root.removeChild(root.lastChild);
      rows.push(backRow);
      backRow.items[0].button.tabIndex=touch?0:-1;
    }else{
      empty(root);
      backChrome=add(root,node('div','wvmdTop'));
      backRow=row('back',null);
      var back=button(backChrome,backRow,'','wvmdBack',function(){callback('back');},'detailClose');
      back.setAttribute('aria-label','Voltar');
    }
    port=add(root,node('div','wvmdPort'));
    track=add(port,node('div','wvmdTrack'));
    track.style.transform=position;
    var hero=add(track,node('header','wvmdHero'));
    var backdrop=add(hero,node('div','wvmdBackdrop'));backdrop.setAttribute('aria-hidden','true');
    image(backdrop,[text(details.backdrop),text(item.backdrop),text(details.tmdb_backdrop)].map(function(url){return callback('image',[url,'backdrop'])||url;}),'backdrop');
    var editorial=add(hero,node('div','wvmdEditorial'));
    var m=add(editorial,node('div','wvmdMetadata'));
    var year=text(String(details.year||item.year||'')), genres=words(details.genres||item.genre);
    if(!/^(18|19|20|21)\d\d$/.test(year))year='';
    var run=knownRuntime(details,item), cert=classInd(details.certification||item.certification), rate=rating(details.rating);
    var title=text(details.title)||text(item.name||item.title), category=text(details.category_name)||text(item.category_name||item.group)||text(details.category);
    title=filmTitle(title,year);
    var overview=text(details.overview)||text(item.synopsis||item.plot);
    meta(m,'FILME','wvmdKind');meta(m,year);meta(m,genres,'wvmdGenres');meta(m,run);
    if(cert){
      var badge=add(m,node('span','wvmdCertificate wvmdCert'+cert.rank,cert.rank));
      badge.setAttribute('title',cert.label);
      badge.setAttribute('aria-label',cert.label);
    }
    meta(m,rate&&'★ '+rate,'wvmdRating');
    var h=add(editorial,node('h1',title.length>24?'wvmdLongTitle':'',title));h.id='detailTitle';h.setAttribute('title',title);
    if(text(details.tagline))add(editorial,node('p','wvmdTagline',text(details.tagline)));
    var syn=add(editorial,node('p','wvmdSynopsis',overview));syn.id='detailSynopsis';syn.hidden=!overview;if(overview)syn.setAttribute('title',overview);
    var credits=[],dir=words(details.directors),writers=words(details.writers);
    if(dir)credits.push('Direção: '+dir);if(writers)credits.push('Roteiro: '+writers);
    if(credits.length)add(editorial,node('p','wvmdCredits',credits.join(' · ')));
    var actions=add(editorial,node('div','wvmdActions')), aRow=row('play',hero);
    playButton=button(actions,aRow,'','wvmdAction wvmdPlay',function(){callback('play',[item]);},'detailPlay');
    favButton=button(actions,aRow,'','wvmdAction',function(){callback('favorite',[item,!opt.favorite]);},'detailFav');
    laterButton=opt.canLater?button(actions,aRow,'','wvmdAction wvmdLater',function(){callback('later',[item,!opt.later]);},'detailLater'):null;
    if(laterButton)add(laterButton,bookmark());
    progress=add(actions,node('div','wvmdProgress'));progress.setAttribute('role','progressbar');
    progress.setAttribute('aria-label','Progresso do filme');
    progress.setAttribute('aria-valuemin','0');progress.setAttribute('aria-valuemax','100');
    fill=add(progress,node('span','wvmdProgressFill'));
    labelActions();
    statusNode=add(editorial,node('p','wvmdStatus',prior));statusNode.id='wvMoviePlaybackStatus';
    statusNode.setAttribute('role','status');statusNode.setAttribute('aria-live','polite');

    var below=add(track,node('div','wvmdBelow'));
    addRail(below,'actor','Elenco',details.cast,true);
    addRail(below,'related-category',category,details.related_category,false);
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
    if(touch)port.scrollTop=scroll;
    if(keepTouch&&castPos)each(rows,function(r){if(r.cast){if(touch)r.viewport.scrollLeft=castPos;else{r.last=castPos;r.rail.style.transform='translate3d('+(-castPos)+'px,0,0)'}}});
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
      var rootHeight=port.clientHeight;
      limitY=Math.max(0,track.offsetHeight-rootHeight);
      var reserve=Math.min(Math.round(rootHeight*.12),72);
      each(rows,function(r){
        // Measure untransformed positions; offsetTop is relative to the
        // positioned document track for anchors and each individual rail for cards.
        var y=0,n=r.anchor;
        while(n&&n!==track){y+=n.offsetTop;n=n.offsetParent;}
        var room=r.anchor?rootHeight-r.anchor.offsetHeight-16:rootHeight;
        r.y=r.key==='actor'&&y+r.anchor.offsetHeight<=rootHeight?0:
          Math.max(0,Math.min(limitY,y-Math.min(reserve,Math.max(16,room))));
        if(r.rail){
          r.w=r.viewport.clientWidth;
          if(r.cast){
            var tail=r.rail.lastElementChild;
            r.max=tail?Math.max(0,tail.offsetLeft+tail.offsetWidth-r.w+16):0;
            r.last=Math.min(r.last,r.max);return;
          }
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
      if(r.cast){r.rail.style.transform='translate3d('+(-r.last)+'px,0,0)';return;}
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
      if(r.cast){
        r.last=Math.max(0,Math.min(r.max,r.last+(key==='ArrowRight'?1:-1)*Math.max(1,Math.floor(r.w*.7))));
        if(!paintFrame)paintFrame=frame(function(){paintFrame=0;paint()});
        return true;
      }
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
  function hide(keep) {
    if(measureFrame)cancelFrame(measureFrame);
    if(paintFrame)cancelFrame(paintFrame);
    measureFrame=0;paintFrame=0;lastArrow=0;lastKey='';visible=false;loaded=false;root.hidden=true;cancelImages();
    if(keep)keepPortraits();else{portraits=Object.create(null);portraitKeys=[];}
    root.removeAttribute('aria-activedescendant');empty(root);active=null;rows=[];track=null;port=null;statusNode=null;
    backChrome=null;backRow=null;
    playButton=null;favButton=null;laterButton=null;progress=null;fill=null;
    item=null;details={};opt={};
  }
  function status(message) {if(statusNode)statusNode.textContent=text(message);}
  global.addEventListener('resize',onResize);
  return {show:show, patch:patch, hide:hide, initials:initials, isVisible:function(){return visible;}, handleKey:handleKey,
    focusControl:focusControl,captureFocus:function(){return active&&active.key;},status:status,
    destroy:function(){hide();global.removeEventListener('resize',onResize);}};
}
global.WvMovieDetails={create:create};
})(window);
'''
