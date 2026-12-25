"""Premium touch-only live catalogue. Keep the shared live player/TV grid."""
STYLE = r"""<style id="wv-mobile-live-premium-sheet">
body.wvUnifiedLive #content .wvLiveTouchPremium{background:#090810;min-height:0;height:100%;overflow:hidden}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveContext,body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveContextAside{display:none!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .liveCinema{
 grid-template:"preview" auto "categories" auto "channels" minmax(0,1fr) / minmax(0,1fr);
 grid-gap:8px;padding:7px 10px 0;height:100%;min-height:0;overflow:hidden}
body.wvUnifiedLive #content .wvLiveTouchPremium .livePreview{grid-area:preview;min-width:0;min-height:0;height:auto;overflow:visible}
body.wvUnifiedLive #content .wvLiveTouchPremium .liveCategories{grid-area:categories;min-height:0;height:auto;padding:0;border:0}
body.wvUnifiedLive #content .wvLiveTouchPremium .liveChannels{grid-area:channels;height:100%;min-height:0;overflow:hidden}
body.wvUnifiedLive #content .wvLiveTouchPremium .liveCategories>.liveScroll{display:none!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .livePreview .wvPreviewStage{
 position:relative;flex:none;box-sizing:content-box;width:100%;height:0!important;min-height:0!important;max-height:none!important;
 padding:56.25% 0 0!important;margin:0 0 8px;aspect-ratio:auto!important;border:0!important;
 border-radius:12px;overflow:hidden;background:#10101a;outline:1px solid #382c48}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvPreviewOverlayTop{padding:6px 8px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvPreviewOverlayTop strong{background:#e5324f;color:#fff;font-size:11px;font-weight:800;border-radius:6px;padding:5px 7px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvPreviewExpand{display:flex;align-items:center;justify-content:center;
 min-width:48px;min-height:48px;width:48px;height:48px;border-radius:12px;font-size:22px;background:#21172de8;color:white;border:1px solid #6b507e;line-height:1}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvChannelQuality{display:none!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvMobileCurrentCard{
 background:#15111e;border:1px solid #352845;border-radius:13px;padding:8px 10px;min-width:0;overflow:hidden}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvMobileCurrentCard .wvPreviewOverlayBottom{
 background:none;padding:0;margin:0 0 4px;display:flex;min-width:0;align-items:center}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvPreviewLogo{width:44px;height:34px;margin:0 9px 0 0;background:#211a30;border-radius:7px;min-width:44px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvPreviewIdentity h2{font-size:15px;line-height:1.25;color:#fff;font-weight:800}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvPreviewHint{display:none}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCurrentFavorite{flex:0 0 auto;min-height:44px;padding:5px 8px;margin-left:5px;
 border-radius:8px;border:1px solid #56416d;background:#251b34;color:#e2c6ff;font-size:12px;font-weight:700}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCurrentFavorite[aria-disabled=true]{opacity:.5}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeGuide{border:0;background:none;padding:0;margin:0;max-height:none;min-width:0;overflow:hidden;flex:none}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNowHeader strong{font-size:10px;color:#cba6ee}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeRemaining,body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeHours{font-size:10px;color:#bdb0cd}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNowTitle{font-size:14px;line-height:1.22;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin:2px 0 4px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeProgress{height:4px;margin:2px 0;background:#3c2c4f}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeProgressFill{background:#b782f6}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeHours{margin:2px 0}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeSynopsis,body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNext li:not(:first-child){display:none}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNext{margin:5px 0 0;display:flex;align-items:baseline;min-width:0}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNext[hidden],body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNow[hidden]{display:none!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNext h3{flex:0 0 auto;margin:0 6px 0 0;font-size:10px;color:#bd9bdf}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNext ol{flex:1 1 auto;min-width:0;margin:0}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNext li{padding:0;border:0;font-size:11px;min-width:0}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNext li time{flex:0 0 auto;margin-right:4px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNext li small{display:none}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeUnavailable{padding:1px 0;font-size:11px;margin:0;color:#bdb0cd}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvUnifiedActions[hidden]{display:none!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvUnifiedActions{padding:0;margin:0}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvUnifiedActions button{min-height:36px;font-size:12px;padding:4px}
body.wvUnifiedLive #content .wvLiveTouchPremium .livePreview p[role=status]{font-size:11px;margin:2px 0;max-height:28px;overflow:hidden}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLivePhoneFilters{display:flex;align-items:center;padding:0;margin:0;gap:6px;min-width:0}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLivePhoneFilters button:first-child{
 display:flex;align-items:center;text-align:left;min-width:0;min-height:48px;flex:1 1 0;margin-right:0;
 padding:6px 9px;background:#1e1729;border:1px solid #413052;border-radius:11px;color:#fff;font-size:14px;font-weight:700;white-space:normal}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLivePhoneFilters button:first-child:after{content:'⌄';flex:0 0 auto;margin-left:5px;float:none;color:#cba7f5;font-size:18px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryTriggerIcon{flex:0 0 21px;width:21px;height:21px;margin-right:8px;color:#cba7f5}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryTriggerIcon svg{width:100%;height:100%;display:block}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryTriggerCopy{display:flex;flex-direction:column;flex:1 1 0;min-width:0}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryTriggerLabel{font-size:9px;letter-spacing:.065em;line-height:1.15;color:#c8b2df;margin-bottom:2px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryTriggerName{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;line-height:1.2}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryTriggerCount{font-size:11px;color:#c5acdf;margin-left:6px;white-space:nowrap}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLivePhoneFilters button:last-child{flex:0 0 48px;width:48px;height:48px;min-height:48px;margin:0;padding:0;border-radius:11px;border:1px solid #413052;background:#1e1729;color:#fff}
body.wvUnifiedLive #content .wvLiveTouchPremium .liveChannels .liveScroll{display:block;min-height:0;max-height:none;height:100%;flex:1 1 0;padding:1px 1px 6px;overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain}
body.wvUnifiedLive #content .wvLiveTouchPremium .liveChannels .channelButton{display:flex;align-items:center;box-sizing:border-box;width:100%;min-height:62px;margin:0 0 5px;padding:6px 7px;border:1px solid #342942;border-radius:10px;background:#181321;color:#f5efff}
body.wvUnifiedLive #content .wvLiveTouchPremium .liveChannels .channelButton.selected{background:#322147;border-color:#9d6adb;color:#fff}
body.wvUnifiedLive #content .wvLiveTouchPremium .channelButton>*+*{margin-left:6px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvChannelCountIndex{flex:0 0 23px;min-width:0;font-size:10px;text-align:center;color:#b3a6c3}
body.wvUnifiedLive #content .wvLiveTouchPremium .channelArt{flex:0 0 44px;width:44px;height:38px;border-radius:7px;background:#252031}
body.wvUnifiedLive #content .wvLiveTouchPremium .channelName{font-size:13px;line-height:1.2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvChannelProgram{font-size:11px;color:#beaecf;line-height:1.2;margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvChannelStar{width:40px;min-width:40px;height:44px;font-size:21px;flex:0 0 40px;color:#bfadcf;margin-left:3px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvChannelStar.on{color:#e2adff}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveRowProgress{display:flex;align-items:center;margin-top:3px;gap:5px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveRowProgress[hidden]{display:none!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveRowTrack{flex:1 1 0;height:3px;border-radius:3px;background:#3e3050;overflow:hidden}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveRowFill{display:block;height:100%;background:#b782f6;width:0}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveRowPercent{font-size:10px;line-height:1;color:#c7afe4}
body.wvUnifiedLive #content .wvLiveTouchPremium.wvLiveSearching .liveCinema{grid-template:"categories" auto "channels" minmax(0,1fr) / minmax(0,1fr)}
body.wvUnifiedLive #content .wvLiveTouchPremium.wvLiveSearching .livePreview,body.wvUnifiedLive #content .wvLiveTouchPremium.wvLiveSearching .wvLivePhoneFilters{display:none!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLivePhoneSearch{position:static;display:flex;align-items:center;padding:0;margin:0;overflow:visible;max-height:none;gap:5px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLivePhoneSearch h2,body.wvUnifiedLive #content .wvLiveTouchPremium .wvLivePhoneSearch .primary{display:none}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLivePhoneSearch input{flex:1;min-width:0;min-height:44px;font-size:16px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLivePhoneSearch button{min-height:44px;padding:6px}
body.wvUnifiedLive.wvLiveSheetOpen #mobileNav{visibility:hidden!important;pointer-events:none}
body.wvUnifiedLive.wvPhoneDevice #play.wvLiveDocked #video,body.wvUnifiedLive.wvPhoneDevice #play.wvLiveDocked .wvMediaLoading{border-radius:12px;overflow:hidden}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategorySheet{position:fixed;left:0;right:0;top:0;bottom:0;z-index:1000;display:flex;align-items:flex-end;justify-content:center;background:#05030bc7;border:0;border-radius:0;padding:10px 0 0;max-height:none;overflow:hidden;overscroll-behavior:contain;-webkit-tap-highlight-color:transparent}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveSheetPanel{box-sizing:border-box;width:100%;max-width:620px;max-height:85vh;max-height:85dvh;min-height:0;display:flex;flex-direction:column;padding:8px 13px 12px;padding-bottom:calc(12px + env(safe-area-inset-bottom,0px));background:#17121f;border:1px solid #49365f;border-bottom:0;border-radius:22px 22px 0 0;box-shadow:0 -14px 50px #0008;overflow:hidden}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveSheetPanel:before{content:'';flex:0 0 4px;width:42px;height:4px;margin:0 auto 8px;background:#786587;border-radius:3px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveSheetHead{display:flex;align-items:center;justify-content:space-between;min-width:0;margin:0 0 7px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveSheetHead h2{font-size:19px;margin:0;color:#f7efff}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveSheetHead button{min-width:44px;min-height:44px;border-radius:11px;border:1px solid #4c3762;background:#251b33;color:#fff;font-size:23px;padding:0}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryRows{flex:0 1 auto;min-height:0;max-height:none;overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain;padding:3px;-webkit-overflow-scrolling:touch}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryRows button{display:flex;align-items:center;width:100%;box-sizing:border-box;min-height:49px;margin:0 0 5px;padding:8px 10px;background:#20182c;border:1px solid #392c4b;border-radius:9px;text-align:left;font-size:14px;font-weight:600;color:#f5eaff}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryRows button[aria-pressed=true]{background:#3b2555;border-color:#a879e2;color:#fff}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveSheetName{flex:1 1 0;min-width:0;white-space:normal;overflow-wrap:break-word;word-break:break-word}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryRows small{flex:0 0 auto;background:#32233f;border-radius:6px;color:#d9c5f0;font-size:12px;padding:3px 6px;margin-left:6px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryRows small:empty{display:none}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryRows button:after{content:'';display:block;box-sizing:border-box;flex:0 0 19px;width:19px;height:19px;border:1px solid #735f88;border-radius:50%;margin-left:8px}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryRows button[aria-pressed=true]:after{content:'✓';float:none;background:#ae7beb;border-color:#ae7beb;color:#1b0b2c;font-weight:bold;font-size:14px;line-height:17px;text-align:center}
@media(max-height:640px) and (orientation:portrait){
 body.wvUnifiedLive #content .wvLiveTouchPremium .liveCinema{grid-gap:5px;padding-top:4px}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvMobileCurrentCard{padding:5px 8px}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvPreviewLogo{height:28px}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCurrentFavorite{min-height:40px}
}
@media(orientation:landscape){
 body.wvUnifiedLive #content .wvLiveTouchPremium .liveCinema{grid-template:"preview categories" auto "preview channels" minmax(0,1fr) / minmax(0,46fr) minmax(0,54fr);padding:5px 9px}
 body.wvUnifiedLive #content .wvLiveTouchPremium .livePreview{height:100%;overflow-y:auto;overflow-x:hidden}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveSheetPanel{max-height:94vh;max-height:94dvh}
 body.wvUnifiedLive #content .wvLiveTouchPremium.wvLiveSearching .liveCinema{grid-template:"categories" auto "channels" minmax(0,1fr) / minmax(0,1fr)}
}

/* ===== Ao Vivo iPhone compacto real pos-#288: escala proporcional,
   mais canais visiveis, nenhum texto cortado ===== */
@media(max-width:480px) and (orientation:portrait){
 body.wvUnifiedLive #content .wvLiveTouchPremium .liveCinema{grid-gap:6px!important;padding:6px 8px 0!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .livePreview .wvPreviewStage{
  width:min(100%,min(320px,calc(30dvh*16/9)))!important;height:auto!important;aspect-ratio:16/9!important;
  padding:0!important;margin:0 auto 6px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvMobileCurrentCard{padding:6px 9px!important;border-radius:11px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvPreviewLogo{width:36px!important;min-width:36px!important;height:28px!important;margin-right:7px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvPreviewIdentity{min-width:0!important;flex:1 1 0!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvPreviewIdentity h2{font-size:14px!important;white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCurrentFavorite{min-height:36px!important;font-size:11px!important;padding:4px 7px!important;white-space:nowrap!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNowHeader{display:flex!important;align-items:baseline!important;justify-content:space-between!important;gap:8px!important;min-width:0!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeRemaining{flex:0 0 auto!important;white-space:nowrap!important;font-size:10px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNowTitle{font-size:13px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNext h3{white-space:nowrap!important;padding-left:1px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNext li{white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvLivePhoneFilters button:first-child{min-height:42px!important;padding:5px 8px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvLivePhoneFilters button:last-child{flex-basis:42px!important;width:42px!important;height:42px!important;min-height:42px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .liveChannels .channelButton{
  height:54px!important;min-height:54px!important;margin-bottom:4px!important;padding:5px 6px!important;border-radius:9px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvChannelCountIndex{flex-basis:19px!important;font-size:9px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .channelArt{flex-basis:38px!important;width:38px!important;height:32px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .channelName{font-size:12.5px!important;line-height:1.15!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvChannelProgram{font-size:10.5px!important;margin-top:2px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveRowProgress{margin-top:2px!important}
 body.wvUnifiedLive #content .wvLiveTouchPremium .wvChannelStar{width:34px!important;min-width:34px!important;flex-basis:34px!important;height:38px!important;font-size:18px!important}
 body.wvUnifiedLive .mobileNav,body.wvUnifiedLive #mobileNav{padding:3px 3px calc(3px + env(safe-area-inset-bottom,0px))!important}
 body.wvUnifiedLive .mobileNav .nav,body.wvUnifiedLive #mobileNav .nav{padding:3px 2px!important;font-size:10px!important;min-height:44px!important}
}
/* ===== Correcao senior iPhone: sem ghosting/sobreposicao, safe-area ===== */
body.wvUnifiedLive #content .wvLiveTouchPremium .liveChannels{display:flex!important;flex-direction:column!important;min-height:0!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryStatus{position:static!important;flex:0 0 auto!important;margin:0!important;padding:10px 4px!important;font-size:12px!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryStatus[hidden]{display:none!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .liveChannels .liveScroll{flex:1 1 0!important;height:auto!important;min-height:0!important;contain:layout paint!important;isolation:isolate!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .liveChannels .channelButton{transition:none!important;transform:none!important;contain:layout paint!important;-webkit-backface-visibility:hidden!important;backface-visibility:hidden!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategorySheet{background:#05030b!important;isolation:isolate!important;contain:layout paint!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveSheetPanel{transform:none!important;transition:none!important;contain:layout paint!important;padding-top:calc(8px + env(safe-area-inset-top,0px))!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryRows{contain:layout paint!important;isolation:isolate!important;background:#17121f!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryRows button{transition:none!important;transform:none!important;contain:layout paint!important;-webkit-backface-visibility:hidden!important;backface-visibility:hidden!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvMobileCurrentCard{box-sizing:border-box!important;width:100%!important;max-width:100%!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeGuide{box-sizing:border-box!important;width:100%!important;max-width:100%!important;padding-inline:1px!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNowHeader,body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNext{box-sizing:border-box!important;width:100%!important;max-width:100%!important;min-width:0!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeRemaining{margin-left:auto!important;padding-right:1px!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .wvGradeNext h3{flex:0 0 auto!important;margin-left:0!important;padding-left:1px!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .liveCinema{padding-top:calc(6px + env(safe-area-inset-top,0px))!important}

/* ===== Pixelacao/ghosting iPhone pos-#291: overlays opacos, sem transicao ===== */
.wvHomePreload,.wvCatalogSync{background:#07080b!important;transition:none!important;animation:none!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .liveChannels .liveScroll{background:#090810!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .channelButton{background:#181321!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .channelButton.selected{background:#322147!important}
#play #wvLiveOpenTime{top:auto!important;bottom:calc(10px + env(safe-area-inset-bottom,0px))!important;left:10px!important;right:auto!important;font-size:11px!important;padding:5px 9px!important;opacity:.94}
.wvUnifiedDialog{background:#0b0714!important;transition:none!important;animation:none!important;contain:layout paint!important;isolation:isolate!important}
body.wvUnifiedLive #content .wvLiveTouchPremium .liveChannels .liveScroll,body.wvUnifiedLive #content .wvLiveTouchPremium .wvLiveCategoryRows{overscroll-behavior:contain!important;-webkit-overflow-scrolling:auto!important}
.tile,.poster{contain:layout paint!important;-webkit-backface-visibility:hidden!important;backface-visibility:hidden!important;transition:none!important}
</style>"""

def apply(html):
    def once(old,new):
        nonlocal html
        if html.count(old)!=1:raise ValueError('mobile live anchor changed: '+old[:95])
        html=html.replace(old,new,1)
    once('</head>',STYLE+'</head>')
    once("function liveUnifiedGrid(c){\n var scope=", "function liveUnifiedGrid(c){\n var mobileLive=typeof wvPremiumTouchCatalog==='function'&&wvPremiumTouchCatalog();\n var scope=")
    once("var shell=el('section','wvUnifiedShell'),bar=", "var shell=el('section','wvUnifiedShell'+(mobileLive?' wvLiveTouchPremium':'')),bar=")
    once("c.textContent='';c.appendChild(shell);document.body.classList.add('wvUnifiedLive');document.body.classList.remove('wvUnifiedMenu');", """if(mobileLive){
  var card=el('section','wvMobileCurrentCard');right.insertBefore(card,schedule);
  card.appendChild(overlayBottom);overlayBottom.appendChild(fav);fav.classList.add('wvLiveCurrentFavorite');
  card.appendChild(schedule);card.appendChild(msg);card.appendChild(actions);
  expand.setAttribute('aria-label','Expandir vídeo');
  categoryTrigger.setAttribute('aria-expanded','false');
  right.addEventListener('scroll',dockGeometry);
 }
 c.textContent='';c.appendChild(shell);document.body.classList.add('wvUnifiedLive');document.body.classList.remove('wvUnifiedMenu');""")
    once("function updateCounts(){\n  Object.keys(catButtons)", """function displayLiveCount(value){var text=String(value==null?'':value);return /^\\d+$/.test(text)?Number(text).toLocaleString('pt-BR'):text}
 function paintMobileTrigger(){
  if(!mobileLive)return;
  var label=catTitle.textContent||'Todos',source=catButtons[mode],count=source&&source._wvCount.textContent||'';
  if(mode==='search')count=String(currentGroups.length);
  categoryTrigger.textContent='';
  var icon=el('span','wvLiveCategoryTriggerIcon'),copy=el('span','wvLiveCategoryTriggerCopy');
  if(typeof wvCompactIcon==='function'){icon.appendChild(wvCompactIcon('category'));categoryTrigger.appendChild(icon)}
  copy.appendChild(el('span','wvLiveCategoryTriggerLabel','CATEGORIA DO AO VIVO'));copy.appendChild(el('span','wvLiveCategoryTriggerName',label));categoryTrigger.appendChild(copy);
  if(count!=='')categoryTrigger.appendChild(el('small','wvLiveCategoryTriggerCount',displayLiveCount(count)));
  categoryTrigger.setAttribute('aria-label','Categoria: '+label+(count!==''?', '+count+' canais':''));
 }
 function updateCounts(){\n  Object.keys(catButtons)""")
    once("if(target.textContent!==value)target.textContent=value}\n  })\n }\n function catButton", "if(mobileLive)value=value===''?'…':displayLiveCount(value);if(target.textContent!==value)target.textContent=value;if(mobileLive&&target.parentNode){var label=target.parentNode.querySelector('.wvLiveSheetName');if(label)target.parentNode.setAttribute('aria-label',label.textContent+(value&&value!=='…'?' '+value:''))}}\n  });paintMobileTrigger()\n }\n function catButton")
    once("categoryTrigger.textContent=catTitle.textContent;", "if(mobileLive)paintMobileTrigger();else categoryTrigger.textContent=catTitle.textContent;")
    once("if(d.live_index===true&&typeof d.count==='number'){cat.total=d.count;cat.sourceCount=d.source_count;cat.indexed=true}", "if(d.live_index===true&&typeof d.count==='number'){cat.total=d.count;cat.sourceCount=d.source_count;cat.indexed=true}if(cat.synthetic&&d.category_counts){cats.forEach(function(entry){var n=d.category_counts[entry.id];if(typeof n==='number'&&isFinite(n)&&n>=0)entry.total=n});updateCounts()}")

    once("labels.appendChild(b._wvName);labels.appendChild(b._wvProgram);\n    b._wvStar", """labels.appendChild(b._wvName);labels.appendChild(b._wvProgram);
    if(mobileLive){b._wvProgress=el('span','wvLiveRowProgress');b._wvProgress.hidden=true;
     var track=el('span','wvLiveRowTrack');b._wvProgressFill=el('span','wvLiveRowFill');track.appendChild(b._wvProgressFill);
     b._wvProgressPercent=el('small','wvLiveRowPercent');b._wvProgress.appendChild(track);b._wvProgress.appendChild(b._wvProgressPercent);labels.appendChild(b._wvProgress)}
    b._wvStar""")
    once("if(b._wvProgram.textContent!==text)b._wvProgram.textContent=text\n }", """if(b._wvProgram.textContent!==text)b._wvProgram.textContent=text;
  if(b._wvProgress){var has=program&&Number(program.end)>Number(program.start);
   b._wvProgress.hidden=!has;
   if(has){var pct=Math.max(0,Math.min(100,Math.floor((Date.now()/1000-program.start)*100/(program.end-program.start))));
    b._wvProgressFill.style.width=pct+'%';b._wvProgressPercent.textContent=pct+'%';b._wvProgress.setAttribute('aria-label','Progresso atual '+pct+'%')}
  }
 }""")
    once("toggleFav(selectedRaw);fav.textContent=favorite(selectedRaw)?'★ Favoritado':'★ Favoritar';updateCounts();if(mode==='fav')display(false)", "toggleFav(selectedRaw);fav.textContent=favorite(selectedRaw)?'★ Favoritado':'★ Favoritar';updateCounts();if(mode==='fav')display(false);if(mobileLive)refreshFavorites()")
    once("function refreshFavorites(){updateCounts();if(selectedRaw)fav.textContent=favorite(selectedRaw)?'★ Favoritado':'☆ Favoritar';if(mode==='fav'&&!playing)display(false)}", "function refreshFavorites(){updateCounts();if(selectedRaw){fav.textContent=favorite(selectedRaw)?'★ Favoritado':'☆ Favoritar';if(mobileLive)fav.setAttribute('aria-pressed',String(favorite(selectedRaw)))}if(mode==='fav'&&!playing)display(false);else if(mobileLive)Array.prototype.forEach.call(channels.querySelectorAll('.channelButton'),function(b){if(!b._wvGroup||!b._wvStar)return;var on=favorite(b._wvGroup.selected);b._wvStar.textContent=on?'★':'☆';b._wvStar.classList.toggle('on',on);b._wvStar.setAttribute('aria-pressed',String(on))})}")
    once("b._wvStar.classList.toggle('on',on)});", "b._wvStar.classList.toggle('on',on);if(mobileLive)refreshFavorites()});")
    once("b._wvStar.classList.toggle('on',wvFav)}", "b._wvStar.classList.toggle('on',wvFav)}if(mobileLive&&b._wvStar)b._wvStar.setAttribute('aria-pressed',String(favorite(g.selected)))")
    once("fav.textContent=favorite(liveUnifiedItem(selected,raw))?'★ Favoritado':'☆ Favoritar'", "fav.textContent=favorite(liveUnifiedItem(selected,raw))?'★ Favoritado':'☆ Favoritar';if(mobileLive)fav.setAttribute('aria-pressed',String(favorite(liveUnifiedItem(selected,raw))))")
    once("promote(typeof wvIsMobile==='function'&&wvIsMobile())},'wvPreviewExpand'", "promote(mobileLive||typeof wvIsMobile==='function'&&wvIsMobile())},'wvPreviewExpand'")
    once("var previous=dialog._wvPrevious;dialog.remove();", "var previous=dialog._wvPrevious;dialog.remove();if(mobileLive&&dialog.classList.contains('wvLiveCategorySheet')){categoryTrigger.setAttribute('aria-expanded','false');document.body.classList.remove('wvLiveSheetOpen')}")
    once("dispose:function(){disposed=true;clearTimeout(liveRemoteSearchTimer);", "dispose:function(){disposed=true;if(mobileLive)document.body.classList.remove('wvLiveSheetOpen');clearTimeout(liveRemoteSearchTimer);")
    once("function showCategories(opener){\n  closeDialog();", """function showCategories(opener){
  closeDialog();
  if(mobileLive){
   var sheet=el('div','wvUnifiedDialog wvLiveCategorySheet'),panel=el('section','wvLiveSheetPanel'),head=el('div','wvLiveSheetHead');
   sheet.setAttribute('role','dialog');sheet.setAttribute('aria-modal','true');sheet.setAttribute('aria-label','Categorias de canais');sheet._wvPrevious=opener;
   var close=btn('×',closeDialog);close.setAttribute('aria-label','Fechar');head.appendChild(el('h2','','Categorias de canais'));head.appendChild(close);
   panel.appendChild(head);sheet.appendChild(panel);var rows=el('div','wvLiveCategoryRows'),counts=sheet._wvCategoryCounts=Object.create(null);panel.appendChild(rows);
   ['recent','fav','all'].concat(cats.map(function(cat){return cat.key})).forEach(function(key){
    var original=catButtons[key],cat=cats.find(function(entry){return entry.key===key});if(!original)return;
    var name=key==='all'?'Todos':key==='fav'?'Favoritos':key==='recent'?'Recentes':cat.name;
    var b=btn('',function(){closeDialog();if(wvBackEnabled())mobileFilter=key!=='all';setMode(key,name)});
    b.appendChild(el('span','wvLiveSheetName',name));b.setAttribute('aria-pressed',String(key===mode));b.dataset.category=key;
    var n=original._wvCount.textContent;counts[key]=el('small','',n===''?'…':displayLiveCount(n));b.appendChild(counts[key]);b.setAttribute('aria-label',name+(n&&n!=='…'?' '+displayLiveCount(n):''));rows.appendChild(b)
   });
   sheet.addEventListener('click',function(e){if(e.target===sheet){e.stopPropagation();closeDialog()}});
   function stopBleed(e){if(!rows.contains(e.target)&&e.cancelable)e.preventDefault()}
   sheet.addEventListener('touchmove',stopBleed,{passive:false});sheet.addEventListener('wheel',stopBleed,{passive:false});
   sheet.addEventListener('keydown',function(e){var key=normalizedRemoteKey(e);if(key==='Escape'||key==='BrowserBack'||key==='Backspace'){e.preventDefault();e.stopImmediatePropagation();closeDialog()}});
   shell.appendChild(sheet);document.body.classList.add('wvLiveSheetOpen');categoryTrigger.setAttribute('aria-expanded','true');
   try{close.focus({preventScroll:true})}catch(e){close.focus()}
   var marked=rows.querySelector('[aria-pressed=true]');
   if(marked){var box=marked.getBoundingClientRect(),port=rows.getBoundingClientRect();if(box.bottom>port.bottom)rows.scrollTop=box.bottom-port.bottom+5}
   return
  }""")
    once("if(instant&&wvIsMobile()){", "if(instant&&(wvIsMobile()||mobileLive)){")
    return html
