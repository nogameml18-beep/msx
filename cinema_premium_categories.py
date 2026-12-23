"""Embedded, responsive VOD categories for the shared Cinema HTML only.

Leave native MSX JSON, legacy desktop snapshot and the specialized remote-TV
catalogue (including its constant-size poster viewport) unchanged.
"""
CSS = r"""<style>
/* The category rack is part of the page, not an Android select/dialog. */
#content .wvPremiumCategoryPanel{
 min-width:0;max-width:100%;padding:12px;border:1px solid #342746;
 border-radius:15px;background:#15111d;box-sizing:border-box;margin:0 0 14px
}
#content .wvPremiumCategoryHead{display:flex;align-items:center;justify-content:space-between;margin:0 0 9px;min-width:0}
#content .wvPremiumCategoryHead h2{font-size:16px;margin:0;letter-spacing:.02em;color:#f7f2ff}
#content .wvPremiumCategoryCount{font-size:12px;color:#c5a9e5;white-space:nowrap;margin-left:8px}
#content .wvPremiumCategoryFilter{display:flex;align-items:center;margin:0 0 8px;min-width:0}
#content .wvPremiumCategoryFilter .categoryFilter{
 flex:1;min-width:0;width:100%;min-height:42px;padding:9px 10px;margin:0;
 border:1px solid #49365f;background:#0d0a15;border-radius:9px;color:#fff;font-size:14px
}
#content .wvPremiumCategoryClear{
 width:44px;min-height:42px;margin-left:6px;padding:4px;border-radius:9px;
 background:#24182f;border:1px solid #49365f;color:#e3ccff;font-size:20px;line-height:1
}
#content .wvPremiumCategorySelected{margin:0 0 9px;font-size:12px;color:#b9aac9;line-height:1.35;overflow-wrap:break-word;word-break:break-word}
#content .wvPremiumCategorySelected strong{color:#e8d7ff;font-weight:700}
#content .wvPremiumCategoryPanel .wvPremiumCategoryRows{
 display:block;min-width:0;width:100%;height:auto;max-height:calc(100vh - 220px);
 overflow:auto;overflow-x:hidden;overscroll-behavior:contain;scrollbar-width:thin;
 scrollbar-color:#76539a #17101e;padding:3px 4px;margin:0;box-sizing:border-box
}
#content .wvPremiumCategoryPanel .wvPremiumCategoryRows::-webkit-scrollbar{display:block;width:5px;height:5px}
#content .wvPremiumCategoryPanel .wvPremiumCategoryRows::-webkit-scrollbar-thumb{background:#76539a;border-radius:4px}
#content .wvPremiumCategoryRows .wvPremiumCategoryButton{
 display:flex;align-items:center;justify-content:space-between;box-sizing:border-box;
 min-width:0;width:100%;min-height:44px;margin:0 0 6px;padding:8px 10px;text-align:left;
 color:#f0e8fa;background:#1d1728;border:1px solid #38294c;border-radius:9px;
 white-space:normal;line-height:1.3;font-size:13px;font-weight:600
}
#content .wvPremiumCategoryButton .wvPremiumCategoryName{
 flex:1 1 auto;min-width:0;overflow-wrap:break-word;word-break:break-word;white-space:normal
}
#content .wvPremiumCategoryButton .wvPremiumCategoryBadge{
 flex:0 0 auto;font-size:11px;font-weight:500;color:#c7b6de;margin-left:7px;
 background:#2d2140;border-radius:6px;padding:3px 5px;white-space:nowrap
}
#content .wvPremiumCategoryButton.selected,#content .wvPremiumCategoryButton[aria-pressed="true"]{
 background:#382252;border-color:#a777e6;color:#fff
}
#content .wvPremiumCategoryButton.selected .wvPremiumCategoryBadge{background:#5a377c;color:#f1e4ff}
#content .wvPremiumCategoryButton:focus,#content .wvPremiumCategoryFilter input:focus{
 outline:2px solid #e0c4ff;outline-offset:1px
}
#content .wvPremiumBrowse{display:grid;grid-template-columns:minmax(176px,23%) minmax(0,1fr);grid-gap:14px;align-items:start;width:100%;min-width:0}
#content .wvPremiumCatalogMain{min-width:0;max-width:100%;width:100%}
#content .wvPremiumCategoryPanel[hidden]{display:none!important}
#content .wvPremiumCategoryRows .wvPremiumCategoryEmpty{font-size:13px;padding:7px;line-height:1.4;color:#c5adce}
@media(max-width:900px) and (orientation:portrait){
 body #content .wvPremiumBrowse,body #content .vodCinema{grid-template-columns:minmax(0,1fr);grid-gap:10px}
 body #content .wvPremiumCategoryPanel,body.wv-mobile-portrait #content .wvPremiumCategoryPanel{padding:10px;margin:0 0 8px;background:#15111d;border:1px solid #342746}
 body #content .wvPremiumCategoryPanel .wvPremiumCategoryRows,body.wv-mobile-portrait #content .wvPremiumCategoryPanel .wvPremiumCategoryRows{
  display:grid;grid-template-columns:repeat(2,minmax(0,1fr));grid-gap:6px;max-height:228px;
  margin:0;width:100%;height:auto;min-height:0;overflow-y:auto;overflow-x:hidden;padding:3px 5px
 }
 body #content .wvPremiumCategoryPanel .wvPremiumCategoryRows > * + *,body.wv-mobile-portrait #content .wvPremiumCategoryPanel .wvPremiumCategoryRows > * + *{margin:0}
 body #content .wvPremiumCategoryRows .wvPremiumCategoryButton,body.wv-mobile-portrait #content .wvPremiumCategoryPanel .wvPremiumCategoryRows .wvPremiumCategoryButton{
  width:100%;min-width:0;min-height:46px;margin:0;padding:7px 8px;border-radius:10px;white-space:normal;font-size:13px
 }
 body #content .wvPremiumCategoryFilter .categoryFilter{font-size:16px;min-height:44px}
 body #content .wvPremiumCategoryFilter .wvPremiumCategoryClear{min-height:44px}
}
@media(max-width:359px) and (orientation:portrait){
 body #content .wvPremiumCategoryPanel .wvPremiumCategoryRows,body.wv-mobile-portrait #content .wvPremiumCategoryPanel .wvPremiumCategoryRows{grid-template-columns:minmax(0,1fr);max-height:198px}
}
@media(max-height:480px) and (orientation:landscape){
 #content .wvPremiumBrowse,#content .vodCinema{grid-template-columns:minmax(142px,27%) minmax(0,1fr);grid-gap:10px}
 #content .wvPremiumCategoryPanel{padding:8px}
 #content .wvPremiumCategoryPanel .wvPremiumCategoryRows{max-height:44vh}
}
</style>"""

REMOTE_CSS = r"""<style id="wv-premium-remote-categories">
/* MSX and Android TV keep their measured sidebar and constant-size poster
   viewport. Only catalogue rows receive the premium treatment. */
#content .wvVodCatalog .wvVodSidebar .wvVodCategories{
 padding-right:4px;scrollbar-width:thin;scrollbar-color:#675083 #15111d
}
#content .wvVodCatalog .wvVodCategories::-webkit-scrollbar{width:5px}
#content .wvVodCatalog .wvVodCategories::-webkit-scrollbar-thumb{background:#675083;border-radius:3px}
#content .wvVodCatalog .wvVodSidebar .wvVodCategories .wvVodCategory{
 box-sizing:border-box;min-width:0;max-width:100%;padding-left:7px;padding-right:7px;
 border:1px solid #362a48;border-radius:8px;background:#1d1828;color:#f0e9fa;
 text-align:left;box-shadow:none;white-space:normal;overflow:hidden
}
#content .wvVodCategories .wvVodCategory .wvVodCategoryName{
 min-width:0;flex:1 1 auto;white-space:normal;overflow:hidden;
 overflow-wrap:break-word;word-break:break-word;line-height:1.2;max-height:2.4em;
 display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2
}
#content .wvVodCategories .wvVodCategory .wvVodCategoryCount{
 flex:0 0 auto;margin-left:4px;padding:2px 4px;border-radius:5px;
 background:#30233f;color:#cfbce6;font-size:.8em;line-height:1.25;white-space:nowrap
}
#content .wvVodCategories .wvVodCategory .wvVodCategoryCount:empty{display:none}
#content .wvVodCategories .wvVodCategory:after{
 content:'';flex:0 0 13px;width:13px;height:13px;box-sizing:border-box;border:1px solid #6c5c82;
 border-radius:50%;margin-left:5px
}
#content .wvVodCatalog .wvVodSidebar .wvVodCategories .wvVodCategory[aria-current=true]{
 background:#382451!important;color:#fff!important;border:1px solid #a879e2!important;font-weight:700
}
#content .wvVodCategories .wvVodCategory[aria-current=true] .wvVodCategoryCount{background:#68429a;color:#fff}
#content .wvVodCategories .wvVodCategory[aria-current=true]:after{
 content:'\2713';font-size:10px;font-weight:700;line-height:11px;text-align:center;
 background:#b78cf1;border-color:#b78cf1;color:#1a0e2a
}
/* Keep the user's approved high-contrast physical-remote focus. Selection
   (purple check) and current D-pad focus (white row) are distinct states. */
#content .wvVodCatalog .wvVodSidebar .wvVodCategories .wvVodCategory:focus,
#content .wvVodCatalog .wvVodSidebar .wvVodCategories .wvVodCategory.tv-focused{
 background:#fff!important;color:#101019!important;border-color:#fff!important
}
#content .wvVodCategories .wvVodCategory:focus .wvVodCategoryCount,
#content .wvVodCategories .wvVodCategory.tv-focused .wvVodCategoryCount{background:#e8dff3;color:#100b18!important}
#content .wvVodCategories .wvVodCategory:focus:after,
#content .wvVodCategories .wvVodCategory.tv-focused:after{border-color:#857398}
#content .wvVodCategories .wvVodCategory[aria-current=true]:focus:after,
#content .wvVodCategories .wvVodCategory[aria-current=true].tv-focused:after{border-color:#6e3ba5;background:#a879e2}
@media(max-height:680px) and (orientation:landscape){
 #content .wvVodCatalog .wvVodSidebar .wvVodCategories .wvVodCategory{padding-left:5px;padding-right:5px}
 #content .wvVodCategories .wvVodCategory:after{flex-basis:12px;width:12px;height:12px;margin-left:3px}
 #content .wvVodCategories .wvVodCategory[aria-current=true]:after{line-height:10px;font-size:9px}
}
</style>"""

COMPACT_CSS = r"""<style id="wv-compact-mobile-vod">
/* A compact, touch-first catalogue; the remote-TV shell is untouched. */
#content .wvCompactCatalog{width:100%;min-width:0;box-sizing:border-box;color:#f5f2fb}
#content .wvCompactHead{display:flex;align-items:baseline;flex-wrap:wrap;margin:0 0 14px;min-width:0}
#content .wvCompactHead h1{font-size:26px;line-height:1.16;margin:0 10px 0 0;font-weight:800;letter-spacing:-.45px}
#content .wvCompactTotal{font-size:13px;font-weight:500;color:#b1a9bc;white-space:normal;line-height:1.4}
#content .wvCompactCategoryTrigger{display:flex;align-items:center;box-sizing:border-box;width:100%;min-width:0;
 min-height:61px;padding:10px 12px;border-radius:14px;background:#1b1723;border:1px solid #3a304b;text-align:left;color:#fff;margin:0 0 14px}
#content .wvCompactCategoryIcon{width:28px;height:28px;flex:0 0 28px;margin-right:12px;color:#c69aff}
#content .wvCompactCategoryIcon svg{display:block;width:100%;height:100%}
#content .wvCompactCategoryCopy{flex:1 1 auto;min-width:0;display:flex;flex-direction:column;justify-content:center}
#content .wvCompactCategoryLabel{font-size:11px;font-weight:700;letter-spacing:.085em;color:#b4a8c3;margin:0 0 3px}
#content .wvCompactCategoryName{font-size:16px;font-weight:750;white-space:normal;overflow-wrap:break-word;word-break:break-word;line-height:1.23}
#content .wvCompactCategoryQty{font-size:13px;font-weight:700;color:#bdb2cc;white-space:nowrap;margin-left:10px;flex-shrink:0}
#content .wvCompactChevron{font-size:20px;font-weight:bold;margin-left:10px;color:#d7b9ff;flex-shrink:0;line-height:1}
#content .wvCompactCategoryTrigger[aria-expanded=true]{border-color:#925edb}
#content .wvCompactCategoryTrigger[aria-expanded=true] .wvCompactChevron{transform:rotate(180deg)}
/* Modal is fixed to the viewport, never expands or displaces poster rows. */
#content .wvCompactCategoryPanelSlot{position:fixed;left:0;right:0;top:0;bottom:0;z-index:1000;
 display:flex;align-items:flex-end;justify-content:center;box-sizing:border-box;
 background:rgba(3,2,8,.74);padding-top:12px;overscroll-behavior:contain;-webkit-tap-highlight-color:transparent}
#content .wvCompactCategoryPanelSlot[hidden],#content .wvCompactSortMenu[hidden]{display:none!important}
body #content .wvCompactCategoryPanelSlot .wvPremiumCategoryPanel,
body.wv-mobile-portrait #content .wvCompactCategoryPanelSlot .wvPremiumCategoryPanel{
 display:flex;flex-direction:column;position:relative;margin:0;
 width:100%;max-width:620px;min-width:0;min-height:0;
 max-height:86vh;max-height:86dvh;padding:9px 15px 12px;
 padding-bottom:calc(12px + env(safe-area-inset-bottom,0px));
 padding-left:calc(15px + env(safe-area-inset-left,0px));
 padding-right:calc(15px + env(safe-area-inset-right,0px));
 background:#15111d;border:1px solid #413254;border-bottom:0;
 border-radius:24px 24px 0 0;box-shadow:0 -16px 64px rgba(0,0,0,.48);
 overflow:hidden;box-sizing:border-box;text-align:left}
#content .wvCompactCategoryPanelSlot .wvPremiumCategoryPanel:before{
 content:'';width:44px;height:4px;flex:0 0 4px;border-radius:3px;
 background:#675971;margin:0 auto 9px}
#content .wvCompactCategoryPanelSlot .wvPremiumCategoryHead{display:flex;flex:0 0 auto;align-items:center;margin:0 0 10px}
#content .wvCompactCategoryPanelSlot .wvPremiumCategoryHead h2{font-size:21px;letter-spacing:-.3px;margin:0}
#content .wvCompactCategoryPanelSlot .wvPremiumCategoryCount{margin-left:auto}
#content .wvCompactCategoryPanelSlot .wvCompactCategoryClose{flex:0 0 44px;width:44px;min-height:44px;
 background:#241b30;border:1px solid #48375e;border-radius:12px;font-size:24px;line-height:1;color:#ece3fb;margin-left:9px;padding:0}
#content .wvCompactCategoryPanelSlot .wvPremiumCategoryFilter{flex:0 0 auto}
#content .wvCompactCategoryPanelSlot .wvPremiumCategoryFilter .categoryFilter{width:100%;max-width:none;flex:1;font-size:16px;min-height:44px}
#content .wvCompactCategoryPanelSlot .wvPremiumCategorySelected{display:none}
body #content .wvCompactCategoryPanelSlot .wvPremiumCategoryPanel .wvPremiumCategoryRows,
body.wv-mobile-portrait #content .wvCompactCategoryPanelSlot .wvPremiumCategoryPanel .wvPremiumCategoryRows{
 display:block;flex:0 1 auto;min-height:0;max-height:none;height:auto;width:100%;margin:0;
 overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;
 scrollbar-width:thin;padding:3px 3px 5px;box-sizing:border-box}
body #content .wvCompactCategoryPanelSlot .wvPremiumCategoryRows .wvPremiumCategoryButton,
body.wv-mobile-portrait #content .wvCompactCategoryPanelSlot .wvPremiumCategoryRows .wvPremiumCategoryButton{
 display:flex;align-items:center;width:100%;min-width:0;min-height:52px;margin:0 0 5px;
 padding:10px 11px;border-radius:11px;background:#1d1828;border:1px solid #352b43;
 font-size:14px;font-weight:600;line-height:1.35;text-align:left;white-space:normal}
body #content .wvCompactCategoryPanelSlot .wvPremiumCategoryRows .wvPremiumCategoryButton[aria-pressed=true]{
 background:#382451;border-color:#a879e2;color:#fff}
#content .wvCompactCategoryPanelSlot .wvPremiumCategoryBadge{font-size:12px;min-width:0;padding:4px 7px}
#content .wvCompactCategoryPanelSlot .wvPremiumCategoryButton:after{content:'';display:block;box-sizing:border-box;
 flex:0 0 19px;height:19px;border:1px solid #645670;border-radius:50%;margin-left:8px}
#content .wvCompactCategoryPanelSlot .wvPremiumCategoryButton[aria-pressed=true]:after{
 content:'✓';background:#aa7be3;border-color:#aa7be3;color:#160b24;text-align:center;font-size:14px;font-weight:bold;line-height:17px}
#content .wvCompactCategoryPanelSlot .wvCompactCategoryLoading{padding:18px;color:#d9cdeb}
@media(max-height:480px) and (orientation:landscape){
 body #content .wvCompactCategoryPanelSlot .wvPremiumCategoryPanel{max-height:94vh;max-height:94dvh}
 #content .wvCompactCategoryPanelSlot .wvPremiumCategoryHead{margin-bottom:4px}
 #content .wvCompactCategoryPanelSlot .wvPremiumCategoryHead h2{font-size:18px}
 #content .wvCompactCategoryPanelSlot .wvPremiumCategoryPanel:before{margin-bottom:4px}
}
#content .wvCompactResults{display:flex;align-items:center;justify-content:space-between;min-width:0;flex-wrap:wrap;margin:2px 0 11px}
#content .wvCompactResultsCopy{display:flex;align-items:baseline;flex-wrap:wrap;flex:1 1 130px;min-width:0;margin-right:8px}
#content .wvCompactResultsName{font-size:15px;font-weight:750;overflow-wrap:break-word;word-break:break-word;margin-right:6px}
#content .wvCompactResultsCount{font-size:13px;color:#aca5b3;line-height:1.4}
#content .wvCompactSort{min-height:44px;flex:0 0 auto;border:0;border-radius:10px;background:#181420;color:#d8c4f0;
 display:flex;align-items:center;justify-content:center;padding:8px 10px;font-size:13px;font-weight:700}
#content .wvCompactSort svg{width:16px;height:16px;margin-right:6px;color:#bc9ce7}
#content .wvCompactSortMenu{display:flex;flex-wrap:wrap;margin:-1px -3px 10px}
#content .wvCompactSortMenu button{min-height:44px;margin:3px;background:#211b2d;border:1px solid #3d3153;border-radius:8px;padding:7px 10px;font-size:13px}
#content .wvCompactSortMenu button[aria-pressed=true]{background:#542591;border-color:#c497ff;color:#fff}
#content .wvCompactStatus{color:#bcb1ce;font-size:13px;margin:8px 0;line-height:1.4}
#content .wvCompactStatus[hidden]{display:none!important}
body #content .wvCompactCatalog .wvCompactGrid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-gap:11px;
 gap:11px;padding:0;margin:0;width:100%;min-width:0;max-width:100%;align-items:start}
body #content .wvCompactCatalog .wvCompactGrid .tile{display:block;position:relative;width:100%;height:auto;min-width:0;
 padding:0;margin:0;background:transparent;border:0;border-radius:12px;overflow:visible;color:#fff}
body #content .wvCompactCatalog .wvCompactGrid .tile .poster{position:relative;display:block;box-sizing:content-box;
 width:100%;height:0!important;min-height:0!important;max-height:none!important;padding:0 0 150%!important;
 background:#1e182b;border-radius:12px;overflow:hidden;aspect-ratio:auto}
body #content .wvCompactCatalog .wvCompactGrid .tile .poster img{position:absolute;top:0;left:0;width:100%;height:100%;object-fit:cover}
body #content .wvCompactCatalog .wvCompactGrid .tile .poster .wvCoverPlaceholder{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;padding:9px;font-size:12px;line-height:1.3}
body #content .wvCompactCatalog .wvCompactGrid .tile .poster .wvCoverPlaceholder[hidden]{display:none!important}
/* The compact touch grid uses the same true title as the card activation
   and keeps exactly two lines reserved even for single-line titles. */
body #content .wvCompactCatalog .wvCompactGrid .tile>.name{
 display:block!important;display:-webkit-box!important;-webkit-box-orient:vertical!important;
 -webkit-line-clamp:2!important;box-sizing:border-box!important;
 width:100%!important;min-width:0!important;max-width:100%!important;
 height:34px!important;min-height:34px!important;max-height:34px!important;
 margin:7px 0 3px!important;padding:0 1px!important;
 color:#f3eff9!important;font-size:13px!important;font-weight:650!important;
 line-height:17px!important;letter-spacing:0!important;text-align:left!important;
 white-space:normal!important;overflow-wrap:break-word!important;word-break:break-word;
 overflow:hidden!important;text-overflow:ellipsis!important
}
@media(max-width:350px){
 body #content .wvCompactCatalog .wvCompactGrid .tile>.name{
  font-size:12px!important;line-height:16px!important;height:32px!important;
  min-height:32px!important;max-height:32px!important
 }
}
#content .wvCompactGrid .wvCompactYear,#content .wvCompactGrid .wvCompactNew{position:absolute;z-index:2;
 top:7px;right:7px;border-radius:6px;background:rgba(12,12,18,.76);color:#fff;font-size:11px;
 line-height:1.15;font-weight:800;padding:4px 6px;pointer-events:none}
#content .wvCompactGrid .wvCompactNew{right:auto;left:7px;background:#773db8;font-size:10px}
body.wv-screen-touch #content .wvCompactGrid .tile:focus{outline:none}
body.wv-screen-touch #content .wvCompactGrid .tile:focus-visible{outline:2px solid #d4a7ff;outline-offset:-2px}
#content .wvCompactPager{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;margin:14px 0 8px}
#content .wvCompactPager button{min-height:45px;margin:3px;padding:10px 14px;background:#23192f;border:1px solid #493263;border-radius:10px;font-size:13px}
#content .wvCompactPager .wvCompactNext{background:#5d2a9a;color:white;border-color:#8650c9;font-weight:700}
@media (min-width:650px){body #content .wvCompactCatalog .wvCompactGrid{grid-template-columns:repeat(4,minmax(0,1fr));grid-gap:13px;gap:13px}}
@media (min-width:900px){body #content .wvCompactCatalog .wvCompactGrid{grid-template-columns:repeat(5,minmax(0,1fr));grid-gap:14px;gap:14px}}
@media (max-width:350px){body #content .wvCompactCatalog .wvCompactGrid{grid-gap:8px;gap:8px}#content .wvCompactHead h1{font-size:23px}}
</style>"""

HELPER = r"""
// All category data remains revision/profile bound. No pseudo-category for a
// manual page change; batches are rendered automatically for huge lists.
var wvPremiumCategoryMemory=Object.create(null);
function wvPremiumTouchCatalog(){
 return !wvMsxHost&&typeof matchMedia==='function'&&
 !/(?:Smart[ -]?TV|Android TV|Google TV|Tizen|Web0S|WebOS|NetCast|HbbTV|\bAFT\w*)/i.test(navigator.userAgent||'')&&
 matchMedia('(pointer: coarse)').matches
}
function wvPremiumCategoryName(raw,kind){
 var label=String(raw||'Sem categoria'),pattern=kind==='movie'?/^\s*FILMES?\s*[|:]\s*/i:kind==='series'?/^\s*S[ÉE]RIES?\s*[|:]\s*/i:null;
 return (pattern?label.replace(pattern,''):label)||label
}
function wvPremiumCategoryPanel(kind,rows,selected,pick,valid){
 var scope=[token,rev,profileDevice,profileId,current].join('|'),state=wvPremiumCategoryMemory[current];
 if(!state||state.scope!==scope)state=wvPremiumCategoryMemory[current]={scope:scope,term:'',scroll:0};
 var panel=el('aside','vodCategories wvPremiumCategoryPanel'),head=el('div','wvPremiumCategoryHead'),count=el('span','wvPremiumCategoryCount',''),
  filterBar=el('div','wvPremiumCategoryFilter'),field=el('input','search categoryFilter'),clear=btn('×',function(){field.value='';update();field.focus()},'wvPremiumCategoryClear'),
  chosen=el('p','wvPremiumCategorySelected'),list=el('div','liveScroll wvPremiumCategoryRows'),drawEpoch=0,restorePending=false,focusAfter=false;
 panel.setAttribute('aria-label','Categorias do catálogo');
 head.appendChild(el('h2','','Categorias'));head.appendChild(count);panel.appendChild(head);
 count.setAttribute('aria-live','polite');
 field.value=state.term;field.placeholder='Filtrar categorias';field.setAttribute('aria-label','Filtrar categorias');
 clear.setAttribute('aria-label','Limpar filtro de categorias');clear.hidden=!field.value;
 filterBar.appendChild(field);filterBar.appendChild(clear);panel.appendChild(filterBar);panel.appendChild(chosen);
 list.setAttribute('role','group');list.setAttribute('aria-label','Categorias disponíveis');panel.appendChild(list);
 list.addEventListener('scroll',function(){if(!restorePending)state.scroll=list.scrollTop});
 function marked(){for(var n=0;n<rows.length;n++)if(String(rows[n].id)===String(selected))return rows[n];return null}
 function draw(restore){
  var epoch=++drawEpoch,needle=field.value.trim(),matches=rows.filter(function(row){
   return !needle||titleMatches(row.name,needle)||titleMatches(wvPremiumCategoryName(row.name,kind),needle)
  }),activeRow=marked(),realTotal=rows.filter(function(row){return row.id!==''}).length,realVisible=matches.filter(function(row){return row.id!==''}).length;
  clear.hidden=!field.value;
  count.textContent=(realVisible===realTotal?realTotal.toLocaleString('pt-BR'):(realVisible.toLocaleString('pt-BR')+' de '+realTotal.toLocaleString('pt-BR')))+' '+(realTotal===1?'categoria':'categorias');
  chosen.textContent='Selecionada: ';chosen.appendChild(el('strong','',activeRow?wvPremiumCategoryName(activeRow.name,kind):'Todas as categorias'));
  list.textContent='';restorePending=restore;var position=0,previousScroll=restore?state.scroll:0;
  function batch(){
   if(epoch!==drawEpoch||!valid())return;
   var fragment=document.createDocumentFragment(),end=Math.min(position+100,matches.length);
   for(;position<end;position++){
    var row=matches[position];
    (function(row){
     var on=String(row.id)===String(selected),b=btn('',function(){
      if(!valid())return;state.scroll=list.scrollTop;pick(row)
     },'categoryButton wvPremiumCategoryButton'+(on?' selected':''));
     b.setAttribute('aria-pressed',String(on));b.dataset.category=String(row.id);
     if(row.cat_key)b.dataset.categoryKey=row.cat_key;
     b.appendChild(el('span','wvPremiumCategoryName',(row.adult?'🔒 ':'')+wvPremiumCategoryName(row.name,kind)));
     if(typeof row.count==='number'&&isFinite(row.count)&&row.count>=0)b.appendChild(el('small','wvPremiumCategoryBadge',row.count.toLocaleString('pt-BR')));
     fragment.appendChild(b);
    })(row)
   }
   list.appendChild(fragment);
   if(restorePending)list.scrollTop=previousScroll;
   if(focusAfter&&list.querySelector('.selected')){
    var target=list.querySelector('.selected');focusAfter=false;remoteFocus(target);
   }
   if(position<matches.length)setTimeout(batch,0);else if(restorePending)setTimeout(function(){if(epoch===drawEpoch&&valid()){list.scrollTop=previousScroll;restorePending=false}},0)
  }
  if(!matches.length){list.appendChild(el('p','wvPremiumCategoryEmpty','Nenhuma categoria encontrada.'));restorePending=false}
  else batch()
 }
 function update(){
  if(!valid()||state.term===field.value)return;
  state.term=field.value;state.scroll=0;draw(false);list.scrollTop=0
 }
 field.oninput=field.onchange=update;field.addEventListener('compositionend',update);
 field.addEventListener('keyup',function(e){if(!e.isComposing&&e.keyCode!==229)update()});
 field.addEventListener('keydown',function(e){
  if(e.isComposing||e.keyCode===229)return;
  var key=normalizedRemoteKey(e);if(key==='Enter'||key==='ArrowDown'){
   e.preventDefault();e.stopPropagation();if(!e.repeat&&valid()){update();var target=list.querySelector('.categoryButton');if(usableFocus(target))remoteFocus(target)}
  }
 });
 panel._wvSetCategories=function(next,value){rows=next||[];selected=value;draw(true)};
 panel._wvFocusCategory=function(){
  var target=list.querySelector('.selected')||list.querySelector('.categoryButton');
  if(target)remoteFocus(target);else focusAfter=true
 };
 draw(true);return panel
}
"""

COMPACT_JS = r"""
// Stable per-list/profile touch browse state. The existing TV virtual grid,
// generic search, native MSX JSON, and playback flows do not enter this view.
var wvCompactVodMemory=Object.create(null);
function wvCompactCategoryBack(){
 var sheet=$('wvCompactCategoryPanel');
 if(sheet&&!sheet.hidden&&typeof sheet._wvClose==='function'){sheet._wvClose(true);return true}
 return false
}
function wvCompactVodTouch(){
 return !wvMsxHost&&(wvPremiumTouchCatalog()||document.body.classList.contains('wv-mobile-portrait'))
}
function wvCompactCount(n){return typeof n==='number'&&isFinite(n)&&n>=0?n.toLocaleString('pt-BR'):''}
function wvCompactIcon(kind){
 var svg=document.createElementNS('http://www.w3.org/2000/svg','svg'),path=document.createElementNS('http://www.w3.org/2000/svg','path');
 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.9');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');svg.setAttribute('aria-hidden','true');
 path.setAttribute('d',kind==='sort'?'M3 6h18M6 12h12M10 18h4':'M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM7 8h10M7 12h10M7 16h6');svg.appendChild(path);return svg
}
function wvCompactVodCard(row,kind,direct,version,cats){
 var cat=cats.filter(function(x){return String(x.id)===String(row.category)})[0],item=Object.assign({},row,{
  kind:kind,direct:direct,version:version,category:String(row.category==null?'':row.category),
  adult:row.adult===true||!!(cat&&cat.adult),group:row.category_name||(cat&&cat.name)||row.group||''});
 var card=tile(item,0,{eager:false}),poster=card.querySelector('.poster'),y=String(row.year||''),caption=card.querySelector('.name');
 // Keep the shared .name node, full aria-label and original item identity.
 if(!/^(?:18|19|20|21)\d{2}$/.test(y)){
  var matched=String(row.name||'').match(/[[(]((?:19|20)\d{2})[)\]]/);y=matched?matched[1]:''
 }
 if(y&&Number(y)>=1888&&Number(y)<=new Date().getFullYear()+5){
  poster.appendChild(el('small','wvCompactYear',y));
  // Year appears in the actual badge, not a second time under the cover.
  // Remove only that matching, explicitly bracketed metadata year at the
  // end or before provider edition markers; leave literal years untouched.
  if(caption){
   var full=String(caption.textContent||''),labels='(?:4K|UHD|2160P|FHD|FULL[ -]?HD|1080P|HD|720P|SD|480P|DUB(?:LADO)?|LEG(?:ENDADO)?|L|HDR10?|HEVC|H[.]?26[45])',
    suffix=new RegExp('\\s*(?:\\('+y+'\\)|\\['+y+'\\])(?=\\s*(?:(?:\\[\\s*'+labels+'\\s*\\]|\\(\\s*'+labels+'\\s*\\)|'+labels+'\\b)\\s*)*$)','i'),
    shown=full.replace(suffix,' ').replace(/\s+/g,' ').trim();
   if(shown)caption.textContent=shown
  }
 }
 var added=Number(row.added_at),now=Date.now()/1000;
 if(added>0&&added<=now&&now-added<=30*86400){var badge=el('small','wvCompactNew','NOVO');badge.setAttribute('aria-label','Adicionado nos últimos 30 dias');poster.appendChild(badge)}
 return card
}
function wvCompactVod(c,valid,kind){
 var version=v3.version,direct=!!v3.direct,scope=msxVodScope(kind),state=wvCompactVodMemory[kind];
 if(!state||state.scope!==scope)state=wvCompactVodMemory[kind]={scope:scope,order:'az',cats:[],catalogTotal:null,partial:false};
 var selected=String(group||''),root=el('section','wvCompactCatalog'),head=el('div','wvCompactHead'),
 heading=el('h1','',kind==='movie'?'Filmes':'Séries'),headTotal=el('span','wvCompactTotal',''),
 trigger=btn('',toggleCategories,'wvCompactCategoryTrigger'),icon=el('span','wvCompactCategoryIcon'),copy=el('span','wvCompactCategoryCopy'),
 catLabel=el('span','wvCompactCategoryLabel','CATEGORIA'),catName=el('strong','wvCompactCategoryName','Todos'),
 catCount=el('span','wvCompactCategoryQty',''),chevron=el('span','wvCompactChevron','⌄'),slot=el('div','wvCompactCategoryPanelSlot'),
 results=el('div','wvCompactResults'),resultsCopy=el('div','wvCompactResultsCopy'),resultsName=el('strong','wvCompactResultsName','Todos'),
 resultsCount=el('span','wvCompactResultsCount',''),sortButton=btn('',toggleSort,'wvCompactSort'),
 sortMenu=el('div','wvCompactSortMenu'),status=el('p','wvCompactStatus','Carregando catálogo…'),
 grid=el('div','grid vodGrid wvCompactGrid'),pager=el('div','wvCompactPager'),listData=null,sortOpen=false,catPanel=null;
 var orderLabels={az:'A–Z',za:'Z–A',year:'Ano',recent:'Recentes'};
 c.textContent='';c.appendChild(root);root.dataset.kind=kind;head.appendChild(heading);head.appendChild(headTotal);root.appendChild(head);
 icon.appendChild(wvCompactIcon('category'));trigger.appendChild(icon);copy.appendChild(catLabel);copy.appendChild(catName);trigger.appendChild(copy);trigger.appendChild(catCount);
 chevron.setAttribute('aria-hidden','true');trigger.appendChild(chevron);trigger.setAttribute('aria-expanded','false');trigger.setAttribute('aria-controls','wvCompactCategoryPanel');trigger.setAttribute('aria-haspopup','dialog');
 root.appendChild(trigger);slot.id='wvCompactCategoryPanel';slot.hidden=true;root.appendChild(slot);
 slot.setAttribute('role','dialog');slot.setAttribute('aria-modal','true');slot.setAttribute('aria-label','Categorias do catálogo');
 slot._wvClose=closeCategories;
 slot.addEventListener('click',function(e){if(e.target===slot){e.stopPropagation();closeCategories(true)}});
 function preventSheetBleed(e){var port=slot.querySelector('.wvPremiumCategoryRows');if((!port||!port.contains(e.target))&&e.cancelable)e.preventDefault()}
 slot.addEventListener('touchmove',preventSheetBleed,{passive:false});
 slot.addEventListener('wheel',preventSheetBleed,{passive:false});
 slot.addEventListener('keydown',function(e){
  var key=normalizedRemoteKey(e);
  if(key==='Escape'||key==='BrowserBack'||key==='Backspace'&&e.target.tagName!=='INPUT'){
   e.preventDefault();e.stopImmediatePropagation();closeCategories(true);return
  }
  if(key==='Tab'){
   var controls=Array.prototype.filter.call(slot.querySelectorAll('button,input'),function(n){return !n.disabled&&!n.hidden&&n.getClientRects().length});
   var first=controls[0],last=controls[controls.length-1];
   if(!first)return;
   if(e.shiftKey&&document.activeElement===first||!e.shiftKey&&document.activeElement===last){e.preventDefault();e.stopPropagation();(e.shiftKey?last:first).focus()}
  }
 });
 resultsCopy.appendChild(resultsName);resultsCopy.appendChild(resultsCount);results.appendChild(resultsCopy);results.appendChild(sortButton);root.appendChild(results);
 sortMenu.id='wvCompactSortMenu';sortMenu.setAttribute('role','group');sortMenu.setAttribute('aria-label','Opções de ordenação');sortMenu.hidden=true;root.appendChild(sortMenu);
 status.setAttribute('role','status');status.setAttribute('aria-live','polite');root.appendChild(status);
 grid.setAttribute('aria-label','Títulos do catálogo');root.appendChild(grid);root.appendChild(pager);
 function alive(){return valid()&&v3&&v3.version===version&&msxVodScope(kind)===scope&&root.isConnected}
 function rowFor(id){return state.cats.filter(function(row){return String(row.id)===id})[0]}
 function setCompactSummary(data){
  var row=rowFor(selected),label=row?wvPremiumCategoryName(row.name,kind):selected||'Todos',whole=wvCompactCount(state.catalogTotal),
      shown=wvCompactCount(data&&data.total),num=selected?wvCompactCount(row&&row.count):whole;
  if(data&&data.partial_all&&selected===''){whole='';num=''}
  if(shown&&selected)num=shown;
  headTotal.textContent=whole?whole+' títulos':'';
  catName.textContent=label;catCount.textContent=num;
  trigger.setAttribute('aria-label','Categoria: '+label+(num?', '+num+' títulos':''));
  resultsName.textContent=label;resultsCount.textContent=data?(data.partial_all?'Catálogo parcial':shown?shown+' títulos':''):(num?num+' títulos':'');
 }
 function closeCategories(restore){
  if(slot.hidden)return;
  slot.hidden=true;trigger.setAttribute('aria-expanded','false');
  if(restore&&alive()){try{trigger.focus({preventScroll:true})}catch(e){trigger.focus()}}
 }
 function toggleCategories(){
  if(!alive())return;
  if(!slot.hidden){closeCategories(true);return}
  if(sortOpen)toggleSort();
  slot.hidden=false;trigger.setAttribute('aria-expanded','true');
  if(catPanel){var close=catPanel.querySelector('.wvCompactCategoryClose');if(close)close.focus();return}
  drawCategoryPanel()
 }
 function drawCategoryPanel(){
  if(!alive()||slot.hidden)return;
  slot.textContent='';var rows=[{id:'',name:'Todos',count:state.catalogTotal}].concat(state.cats);
  catPanel=wvPremiumCategoryPanel(kind,rows,selected,function(row){
   function select(){
    if(!alive())return;
    closeCategories(false);
    if(wvBackEnabled())wvBackFilter=row.id?current:'';
    group=String(row.id||'');resetPage();vodFocus='category';render();window.scrollTo(0,0)
   }
   if(row.adult||wvParentalItem(row)||msxRestrictedLabel(row.name)){closeCategories(false);wvParentalRequire(select,alive)}else select()
  },alive);slot.appendChild(catPanel);
  var close=btn('×',function(){closeCategories(true)},'wvCompactCategoryClose');
  close.setAttribute('aria-label','Fechar categorias');catPanel.querySelector('.wvPremiumCategoryHead').appendChild(close);
  if(!state.cats.length&&grid.getAttribute('aria-busy')==='true')catPanel.querySelector('.wvPremiumCategoryRows').appendChild(el('p','wvCompactCategoryLoading','Carregando categorias…'));
  try{close.focus({preventScroll:true})}catch(e){close.focus()}
 }
 function drawSort(){
  sortButton.textContent='';sortButton.appendChild(wvCompactIcon('sort'));sortButton.appendChild(el('span','',orderLabels[state.order]));
  sortButton.setAttribute('aria-label','Ordenação: '+orderLabels[state.order]);sortButton.setAttribute('aria-expanded',String(sortOpen));sortButton.setAttribute('aria-controls','wvCompactSortMenu');
  sortMenu.textContent='';
  ['az','za','year','recent'].forEach(function(key){
   var b=btn(orderLabels[key],function(){
    if(!alive())return;state.order=key;resetPage();vodFocus='order';render();window.scrollTo(0,0)
   });b.setAttribute('aria-pressed',String(key===state.order));sortMenu.appendChild(b)
  })
 }
 function toggleSort(){if(!alive())return;if(!slot.hidden)toggleCategories();sortOpen=!sortOpen;sortMenu.hidden=!sortOpen;sortButton.setAttribute('aria-expanded',String(sortOpen))}
 function showPage(data){
  if(!alive())return;if(!data||data.version!==version||!Array.isArray(data.items))throw Error('Catálogo atualizado; tente novamente');
  listData=data;state.cats=Array.isArray(data.categories)?data.categories:state.cats;
  state.cats.forEach(function(row){row.adult=!!row.adult||wvParentalItem(row)||msxRestrictedLabel(row.name)});
  state.catalogTotal=typeof data.catalog_total==='number'?data.catalog_total:null;state.partial=data.partial_all===true;
  if(!slot.hidden){catPanel=null;drawCategoryPanel()}
  setCompactSummary(data);grid.textContent='';pager.textContent='';grid.removeAttribute('aria-busy');trigger.removeAttribute('aria-busy');
  data.items.forEach(function(row){var card=wvCompactVodCard(row,kind,direct,version,state.cats);grid.appendChild(card);if(row.adult)wvParentalViewing=true});
  if(data.items.length)status.hidden=true;else{status.hidden=false;status.textContent=data.partial_all?'Lista geral indisponível. Escolha uma categoria.':'Nenhum título nesta categoria.'}
  if(history.length)pager.appendChild(btn('← Anterior',function(){if(alive()){after=history.pop();render();window.scrollTo(0,0)}}));
  if(data.next!==null&&typeof data.next==='number')pager.appendChild(btn('Próxima página →',function(){if(alive()){history.push(after);after=data.next;render();window.scrollTo(0,0)}},'wvCompactNext'));
  if(typeof wvMovieCategoryPending!=='undefined'&&wvMovieCategoryPending&&selected===String(wvMovieCategoryPending.id))wvMovieCategoryPending=null
 }
 function load(){
  grid.setAttribute('aria-busy','true');status.hidden=false;status.textContent='Carregando catálogo…';
  var params={token:token,version:version,kind:kind,order:state.order,offset:after||0,limit:WV_CLIENT_PAGE,parental_filter:true,artwork_thumbs:true,category_keys:true},cat=rowFor(selected);
  if(selected){params.category=selected;if(cat&&cat.cat_key)params.cat_key=cat.cat_key;if(cat&&cat.adult&&wvParentalCanOpen())params.adult_category=true}
  // A bounded startup prime is already authorized for this exact family
  // list/profile, revision and first A-Z page. Consume once, without
  // painting every card twice. Other filters/pages always fetch normally.
  var prime=!selected&&!(after||0)&&state.order==='az'&&!wvParentalViewing?msxVodPrimed[kind]:null;
  if(prime&&prime.scope===scope&&Date.now()-prime.at<180000&&prime.response&&prime.response.version===version&&Array.isArray(prime.response.items)&&Array.isArray(prime.response.categories)&&typeof prime.response.total==='number'&&!prime.response.partial_all){
   delete msxVodPrimed[kind];showPage(prime.response);return
  }
  boundedCheck('catalog/vod-browse',params,15000).then(showPage).catch(function(error){
   if(!alive())return;grid.removeAttribute('aria-busy');status.hidden=false;status.textContent='Não foi possível carregar o catálogo. ';
   status.appendChild(btn('Tentar novamente',load));
  })
 }
 drawSort();setCompactSummary(null);load()
}
"""

DIRECT = r"""
function vodCinema(c,valid,kind){
 if(wvCompactVodTouch()){wvCompactVod(c,valid,kind);return}
 var shell=el('div','vodCinema'),main=el('section','vodMain'),heading=el('h1','',kind==='series'?'Séries':'Filmes'),focus=vodFocus;vodFocus='';
 var header=el('div','vodHeader'),headingBox=el('div','vodHeading');
 headingBox.appendChild(el('span','vodEyebrow',kind==='series'?'SÉRIES':'FILMES'));headingBox.appendChild(heading);header.appendChild(headingBox);
 var order=el('select');order.setAttribute('aria-label','Ordem da lista');
 [['provider','Ordem da lista'],['az','A–Z'],['za','Z–A'],['recent','Recém-adicionados · 30 dias']].forEach(function(p){var o=el('option','',p[1]);o.value=p[0];order.appendChild(o)});
 order.value=vodOrder;order.onchange=function(){vodOrder=order.value;vodFocus='order';resetPage();render()};header.appendChild(order);main.appendChild(header);
 var msg=el('p','caption vodCount','Carregando categorias…');msg.setAttribute('role','status');msg.setAttribute('aria-live','polite');main.appendChild(msg);
 var grid=el('div','grid vodGrid');grid.setAttribute('aria-label','Títulos da categoria');main.appendChild(grid);
 var controls=el('div','toolbar vodPagination');main.appendChild(controls);shell.appendChild(main);c.appendChild(shell);
 function restore(target){if(!valid()||!target)return;var focused=document.activeElement;if(focused===document.body||focused===c||!focused||!focused.isConnected)target.focus()}
 if(focus==='order')restore(order);
 directPost('categories',{kind:kind,category_keys:true}).then(function(cats){
  if(!valid())return;
  if(!cats.length){msg.textContent='Nenhuma categoria disponível.';return}
  cats.forEach(function(cat){cat.adult=wvParentalItem(cat)||msxRestrictedLabel(cat.name)});
  if(!cats.some(function(x){return x.id===group&&(!x.adult||wvParentalCanOpen())})){
   var family=cats.filter(function(x){return !x.adult})[0];group=family?family.id:''
  }
  var panel=wvPremiumCategoryPanel(kind,cats,group,function(cat){
   function select(){if(wvBackEnabled())wvBackFilter=current;group=cat.id;vodFocus='category';resetPage();render()}
   if(cat.adult)wvParentalRequire(select,valid);else select()
  },valid);
  shell.insertBefore(panel,main);
  if(focus==='category'&&!document.body.classList.contains('wv-screen-touch'))panel._wvFocusCategory();
  var cat=cats.filter(function(x){return x.id===group})[0];
  if(!cat){msg.textContent='Escolha uma categoria.';return}
  heading.textContent=(vodOrder==='recent'?'Recém-adicionados · ':'')+wvPremiumCategoryName(cat.name,kind);msg.textContent='Carregando conteúdos…';
  var params={kind:kind,category:group,after:after,limit:60,order:vodOrder,parental_filter:true,adult_category:!!cat.adult,artwork_thumbs:true};
  if(cat.cat_key)params.cat_key=cat.cat_key;
  return directPost('page',params).then(function(d){
   if(!valid())return;msg.textContent=d.items.length?(after+1).toLocaleString('pt-BR')+'–'+(after+d.items.length).toLocaleString('pt-BR')+' de '+d.count.toLocaleString('pt-BR')+' títulos':(vodOrder==='recent'?'Nenhum título com data de inclusão válida nos últimos 30 dias nesta categoria.':'Nenhum título nesta categoria.');
   d.items.forEach(function(i){i.direct=true;i.adult=cat.adult||i.adult===true;i.version=d.version;i.group=cat.name;grid.appendChild(tile(i))});
   if(history.length)controls.appendChild(btn('← Anterior',function(){after=history.pop();vodFocus='grid';render()}));
   if(d.next!==null)controls.appendChild(btn('Próxima página →',function(){history.push(after);after=d.next;vodFocus='grid';render()},'primary'));
   if(focus==='grid')restore(grid.querySelector('.tile')||order);
   else if(focus.indexOf('item:')===0){var key=focus.slice(5),target=Array.prototype.find.call(grid.querySelectorAll('.tile'),function(b){return b.dataset.itemKey===key});restore(target||grid.querySelector('.tile')||order)}
  })
 }).catch(function(e){if(valid()){msg.textContent='Não foi possível carregar: '+e.message;controls.appendChild(btn('Tentar novamente',function(){vodFocus='grid';render()},'primary'))}})
}
"""

M3U = r"""
var names=Object.create(null),categoryRows=[],total=0,hasVOD=kind==='movie'||kind==='series',premiumFocus=vodFocus;vodFocus='';
groups.forEach(function(g){
 var row=names[g.category];
 if(!row){row=names[g.category]={id:g.category,name:g.category,count:0,cat_key:g.cat_key,adult:!!g.adult||msxRestrictedLabel(g.category)};categoryRows.push(row)}
 row.count+=Number(g.count)||0;if(!row.adult)total+=Number(g.count)||0
});
if(group&&!Object.prototype.hasOwnProperty.call(names,group))group='';
categoryRows.unshift({id:'',name:'Todas as categorias',count:total});
var panel=wvPremiumCategoryPanel(kind,categoryRows,group,function(row){
 function select(){if(wvBackEnabled())wvBackFilter=row.id?current:'';group=row.id;vodFocus='category';resetPage();render()}
 if(row.adult)wvParentalRequire(select,valid);else select()
},valid),catalogMain=c;
if(hasVOD&&!query){
 var shell=el('div','wvPremiumBrowse'),catalogBody=el('section','wvPremiumCatalogMain');
 shell.appendChild(panel);shell.appendChild(catalogBody);c.appendChild(shell);catalogMain=catalogBody;
}else c.appendChild(panel);
if(premiumFocus==='category'&&!document.body.classList.contains('wv-screen-touch'))panel._wvFocusCategory();
loading=el('p','caption','Carregando página...');loading.setAttribute('role','status');catalogMain.appendChild(loading);
"""

def apply(html):
    def replace(old,new):
        nonlocal html
        if html.count(old)!=1:
            raise ValueError('Premium categories anchor changed: '+old[:90])
        html=html.replace(old,new,1)
    def span(start,end,new):
        nonlocal html
        if html.count(start)!=1:
            raise ValueError('Premium categories start changed: '+start)
        a=html.index(start)
        b=html.index(end,a+len(start))
        html=html[:a]+new+html[b:]
    replace('</head>',CSS+REMOTE_CSS+COMPACT_CSS+'</head>')
    replace('var label=wvCategoryLabel(g.name);','var label=wvPremiumCategoryName(wvCategoryLabel(g.name),kind);b.title=String(g.name||label);')
    # The shared Android/native bridge and desktop keyboard routing both close
    # an open touch category sheet before applying the existing Back stack.
    replace('function wvBackHandle(){','function wvBackHandle(){\n if(wvCompactCategoryBack())return \'handled\';')
    replace('function cinemaBack(){','function cinemaBack(){\n if(wvCompactCategoryBack())return;')

    # Insert the panel constructor before callers, replacing direct-mode modal.
    span('function vodCinema(c,valid,kind){','var livePreview=null,livePreviewSerial=',HELPER+COMPACT_JS+DIRECT)
    # The virtual TV browser is optimized for remotes. Coarse-pointer phones
    # and tablets keep the touch catalogue in landscape as well.
    replace("!document.body.classList.contains('wv-screen-touch')&&(current==='movie'||current==='series')){mountMsxVod",
            "!document.body.classList.contains('wv-screen-touch')&&!wvPremiumTouchCatalog()&&(current==='movie'||current==='series')){mountMsxVod")
    replace("if(current==='home'&&!query){c.textContent='';vodHome(c,valid,false);return}\nvar kind=current==='sport'?",
            "if(current==='home'&&!query){c.textContent='';vodHome(c,valid,false);return}\nif(!query&&(current==='movie'||current==='series')&&wvCompactVodTouch()){wvCompactVod(c,valid,current);return}\nvar kind=current==='sport'?")
    # M3U catalog: use the provider-declared raw name and optional stable key.
    span("var bar=el('div','toolbar'),sel=el('select');sel.setAttribute('aria-label','Categoria');var names=Object.create(null);groups.forEach", "pageV3(kind,group,query,after,60).then(function(d){", M3U)
    # The compact inline pickers close before the Android/HTML Back action changes screen.
    replace(" var mobileVod=msxVodCurrent();\n if(mobileVod&&mobileVod.closeSearch())",
            " var compactOpen=$('content').querySelector('.wvCompactCategoryTrigger[aria-expanded=true],.wvCompactSort[aria-expanded=true]');\n if(compactOpen){compactOpen.click();if(usableFocus(compactOpen))compactOpen.focus();wvBackToast(true);return 'handled'}\n var mobileVod=msxVodCurrent();\n if(mobileVod&&mobileVod.closeSearch())")
    # Keep item pagination (not category pagination) and artwork behavior.
    a=html.index('pageV3(kind,group,query,after,60).then(function(d){',html.index('function renderV3(returnLive){'))
    b=html.index('var mediaRequests=new Set()',a)
    body=html[a:b]
    body=body.replace("var g=el('div','grid'+(kind==='live'?' livegrid':''));","var g=el('div','grid'+(kind==='live'?' livegrid':hasVOD?' vodGrid':''));")
    body=body.replace('c.appendChild(g);','catalogMain.appendChild(g);').replace('c.appendChild(controls);','catalogMain.appendChild(controls);').replace("c.appendChild(el('p','empty'","catalogMain.appendChild(el('p','empty'")
    html=html[:a]+body+html[b:]
    replace("if(kind)args.kind=kind;if(category)args.category=category;if(q)args.query=q;if(msxCinema){",
            "if(kind)args.kind=kind;if(category){args.category=category;if(v3.groups&&kind){var found=v3.groups.filter(function(g){return g.kind===kind&&g.category===category})[0];if(found&&found.cat_key)args.cat_key=found.cat_key}}if(q)args.query=q;if(msxCinema){")
    # Legacy paged catalogue uses the same embedded list without invented counts.
    replace("var bar=el('div','toolbar'),select=el('select'),state=el('p','caption','Carregando página…'),grid=el('div','grid'+(kind==='live'?' livegrid':'')),buttons=el('div','toolbar');\n state.setAttribute('role','status');select.setAttribute('aria-label','Categoria');bar.appendChild(select);",
            "var state=el('p','caption','Carregando página…'),grid=el('div','grid'+(kind==='live'?' livegrid':' vodGrid')),buttons=el('div','toolbar');\n state.setAttribute('role','status');var bar=wvPremiumCategoryPanel(kind,[],category,function(row){if(valid()){group=row.id;resetPage();render()}},valid);")
    span(" function option(name,value){var row=el('option','',name);row.value=value;select.appendChild(row)}\n function drawCategories(rows){"," var args={category:category,query:term.slice(0,180),sport:section==='sport',",
         """ function drawCategories(rows){
  var choices=[{id:'',name:'Todas as categorias'}];
  (rows||[]).forEach(function(row){if(row)choices.push({id:row,name:row})});
  if(category&&(!rows||rows.indexOf(category)<0))choices.push({id:category,name:category});
  bar._wvSetCategories(choices,category);bar.hidden=!!term||section==='fav'||choices.length<2
 }
 drawCategories(cached);
""")
    # The older non-unified Live fallback can still use the shared category list,
    # without introducing ghost entries for page navigation.
    span('function categoryWindow(list,rows,append){','function liveCinema(c,valid,returnLive){',
         "function categoryWindow(list,rows,append){list.textContent='';rows.forEach(append)}\n")
    return html
