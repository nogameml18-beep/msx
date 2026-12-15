// Modern syntax is isolated here, never injected into the classic TV script.
// Fixed same-origin module paths only. No media is requested during module load.
window.__wvTsLoadModules=function(bounded,seekChunk,dvb){
    return Promise.all([
        Promise.all([import('./mediabunny.mjs'),import('./ts_transport.mjs'),import('./ts_controls.mjs')]),
        bounded?import('./ts_range_source.mjs'):null,
        bounded&&seekChunk?import('./ts_seek_probe.mjs'):null,
        bounded&&dvb?Promise.all([import('./ts_dvb_auto_observer.mjs'),import('./ts_subtitle_preferences.mjs'),import('./ts_subtitle_menu.mjs')]):null
    ]).then(function(values){return {parts:values[0],range:values[1],probe:values[2],subtitles:values[3]}});
};
