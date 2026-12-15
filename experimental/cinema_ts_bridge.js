/*
 * Isolated Cinema integration candidate. Injected inside the Cinema closure
 * only by the laboratory HTTP handler; never served by the normal backend.
 * No global feature flag, no provider proxy, no silent format substitution.
 */
(function(){
    var originalStart=startFullMedia,originalDetach=detachMedia,originalStop=stop,
        originalRefresh=refreshTransport,originalFit=applyTransportFit,originalRetry=retryPlayback,session=null,expectedRetry=null,expectedAudio=null;
    var ids=['mediaBack10','mediaForward10','mediaSeek','mediaToggle','mediaTracks'];
    var originalCanHide=cinemaCanHide,originalWake=wakeCinema,originalReport=diagnosticReport;
    // Keep the injected classic script parseable by older TV engines. Modern
    // syntax belongs to the lazy module, which is never fetched for HLS/MP4/Live.
    var runtimePromise=null;
    function loadTsRuntime(){
        if(typeof window.__wvTsLoadModules==='function')return Promise.resolve(window.__wvTsLoadModules);
        if(runtimePromise)return runtimePromise;
        runtimePromise=new Promise(function(resolve,reject){
            var script=document.createElement('script'),timer;
            function finish(error){
                clearTimeout(timer);script.onload=null;script.onerror=null;
                if(error){script.remove();reject(error)}
                else resolve(window.__wvTsLoadModules);
            }
            script.type='module';script.src='/lab-ts/ts_runtime_loader.mjs';
            script.onload=function(){finish(typeof window.__wvTsLoadModules==='function'?null:Error('TS module loader unavailable'))};
            script.onerror=function(){finish(Error('TS module loader failed'))};
            timer=setTimeout(function(){finish(Error('TS module loader timeout'))},8000);
            document.head.appendChild(script);
        }).catch(function(error){runtimePromise=null;throw error});
        return runtimePromise;
    }
    function updateTsReport(s){
        if(!s||lastMedia!==s.metric)return;
        var e=s.engine,m=s.metric;
        if(e){
            var r=e.rangeMetrics;
            m.cachePeak=r&&Number.isFinite(r.peakCacheBytes)?r.peakCacheBytes:null;
            m.readPeak=r&&Number.isFinite(r.peakActiveReads)?r.peakActiveReads:null;
            m.subtitleErrors=e.subtitleErrors;
        }
    }
    diagnosticReport=function(m){
        if(!m||m.format!=='TS Cinema')return originalReport(m);
        updateTsReport(session);
        var value=function(n){return Number.isFinite(n)&&n>=0?n:null};
        var ms=value(m.openMs),first=value(m.firstFrameMs),action=value(m.actionFirstFrameMs),cache=value(m.cachePeak),reads=value(m.readPeak);
        var states={opening:'Abertura em andamento',playing:'Reprodução iniciada',unsupported:'Dispositivo incompatível',source:'Fonte incompatível',duration:'Duração indisponível',transient:'Falha de reprodução',closed:'Sessão encerrada'};
        var reason=m.failure==='TS_RANGE'?['WV-TS-RANGE','Fonte sem intervalos de bytes utilizáveis']:typeof m.failure==='string'?diagnosticReason(m.failure):null;
        return ['WhoVision · Cinema TS candidato','Motor: MPEG-TS · WebCodecs','Tipo: Sob demanda',
          'Estado: '+(Object.prototype.hasOwnProperty.call(states,m.state)?states[m.state]:'Não identificado'),
          reason?'Causa: '+reason[0]+' · '+reason[1]:'',
          m.failure==='HTTP'?'Orientação: solicite uma fonte HTTPS autorizada ao provedor.':m.failure==='ADDRESS'?'Orientação: solicite a revisão da lista ao responsável.':'',
          'Tempo de abertura: '+(ms===null?'Não disponível':(ms/1000).toFixed(2)+' s'),
          'Primeiro quadro desenhado (observado): '+(first===null?'Não disponível':(first/1000).toFixed(2)+' s'),
          'Comando até primeiro quadro observado: '+(action===null?'Não disponível':(action/1000).toFixed(2)+' s'),retryDiagnostic(m),
          'Pico de cache externo: '+(cache===null?'Não disponível':(cache/1048576).toFixed(2)+' MiB'),
          'Pico de leituras simultâneas: '+(reads===null?'Não disponível':reads),
          'Falhas de legenda: '+(value(m.subtitleErrors)===null?'Não disponível':m.subtitleErrors),
          'APIs de decodificação: '+(m.capable===true?'Presentes':m.capable===false?'Indisponíveis':'Não consultadas')].filter(Boolean).join('\n');
    };
    cinemaCanHide=function(){
        if(!session)return originalCanHide();
        var e=session.engine;
        return !!(e&&e.ready&&!e.closed&&!e.error&&!e.paused&&!session.ended&&!session.failed&&playing&&preferences().cinema&&$('settingsModal').classList.contains('hidden')&&$('playRetry').classList.contains('hidden')&&$('marathonPanel').classList.contains('hidden')&&!retryBusy);
    };
    wakeCinema=function(){
        if(!session)return originalWake();
        clearCinemaIdle();
        if(!cinemaCanHide())return;
        var s=session;
        cinemaIdleTimer=setTimeout(function(){
            cinemaIdleTimer=null;
            if(session!==s||!cinemaCanHide())return;
            var root=$('play');
            if(root.contains(document.activeElement)&&document.activeElement!==s.canvas)s.canvas.focus();
            // focusin may have scheduled another timer; don't let it undo idle.
            clearTimeout(cinemaIdleTimer);cinemaIdleTimer=null;
            root.classList.add('cinemaIdle');
        },4000);
    };
    function clearOpeningDeadline(s){clearTimeout(s.openingTimer);s.openingTimer=null}
    // A confirmed frame at the beginning is a valid in-session recovery point.
    // The minimum position for persistent history must not affect reconnection.
    function rememberTsRetry(s){
        var e=s&&s.engine;
        if(!s||!validVodCheckpointScope(s.scope)||!e||!(e.drawn>0)||!Number.isFinite(e.confirmedPosition)||!Number.isFinite(e.duration)||e.duration<=0||e.confirmedPosition<0||e.confirmedPosition>e.duration)return false;
        retryPosition=e.confirmedPosition;
        saveConfirmedVodCheckpoint(s.scope,{position:retryPosition,duration:e.duration,completed:false});
        return true;
    }
    function dispose(save){
        var s=session;session=null;
        if(!s)return;
        clearOpeningDeadline(s);updateTsReport(s);if(lastMedia===s.metric&&!s.failed)s.metric.state='closed';
        if(save&&!s.ended)rememberTsRetry(s);
        if(s.binding)s.binding.dispose(false);
        ids.forEach(function(id){var n=$(id);n.onclick=s.handlers[id].click;n.onchange=s.handlers[id].change});
        if(s.engine)Promise.resolve(s.engine.close()).catch(function(){});
        else if(s.audio)Promise.resolve(s.audio.close()).catch(function(){});
        if(s.subtitleWrap)s.subtitleWrap.remove();else s.canvas.remove();$('video').classList.remove('hidden');mediaLoadingState($('video'),'ready');
    }
    detachMedia=function(v){if(v===$('video'))dispose(true);return originalDetach(v)};
    stop=function(){expectedRetry=null;expectedAudio=null;dispose(true);return originalStop()};
    retryPlayback=function(){if(session&&validVodCheckpointScope(session.scope)){expectedRetry=session.scope.item;expectedAudio=session.engine&&session.engine.audioTracks[session.engine.track]||session.audioPreference||null;rememberTsRetry(session)}return originalRetry()};
    refreshTransport=function(){if(session){if(session.binding)session.binding.refresh();return}return originalRefresh()};
    var originalVodRemoteSeek=vodRemoteSeek;
    vodRemoteSeek=function(delta,repeat){if(session){if(session.binding)session.binding.seekRelative(delta,repeat===true);return}return originalVodRemoteSeek(delta,repeat)};
    var originalVodRemoteRelease=vodRemoteRelease;
    vodRemoteRelease=function(){if(session&&session.binding)session.binding.releaseRemoteSeek();return originalVodRemoteRelease()};
    ['loadedmetadata','durationchange','timeupdate','playing','pause','ended','error','progress','emptied'].forEach(function(event){$('video').removeEventListener(event,originalRefresh);$('video').addEventListener(event,refreshTransport)});
    applyTransportFit=function(){originalFit();if(session)session.canvas.style.objectFit=['contain','cover','fill'][transportFit]};
    function error(s,cause){
        var permanent=!!(s.capabilityError&&cause instanceof s.capabilityError);
        if(session!==s||s.failed||!validVodCheckpointScope(s.scope))return;
        s.failed=true;clearOpeningDeadline(s);mediaLoadingState($('video'),'ready');updateTsReport(s);if(lastMedia===s.metric){s.metric.state=permanent?(cause.code==='UNKNOWN_DURATION'?'duration':'source'):'transient';s.metric.failure=permanent?(cause.code==='RANGE_UNAVAILABLE'?'TS_RANGE':'FORMAT'):'TS_TRANSPORT'}clearCinemaIdle();clearMarathon();
        rememberTsRetry(s);
        if(s.binding){s.binding.dispose(false);s.binding=null}
        if(s.engine)Promise.resolve(s.engine.close()).catch(function(){});
        else if(s.audio)Promise.resolve(s.audio.close()).catch(function(){});
        if(permanent){
            clearPlaybackRetry();show('playRetry',false);$('mediaTracks').disabled=true;
            $('playMsg').textContent=cause.code==='RANGE_UNAVAILABLE'?'A fonte MPEG-TS não oferece os intervalos de bytes necessários para avanço e retomada.':cause.code==='UNKNOWN_DURATION'?'A fonte MPEG-TS não informa uma duração utilizável para avanço e retomada.':'A fonte MPEG-TS não possui faixas de vídeo e áudio compatíveis com este dispositivo.';
            $('back').focus();return;
        }
        show('playRetry',true);
        // Reuse the existing bounded retry and real licensing path. The same
        // budget is shared by decoder and authorization transport failures.
        if(autoRetryCount<2){
            autoRetryCount++;
            $('playMsg').textContent='Falha no motor TS experimental. Reconectando ('+autoRetryCount+'/2)…';
            clearTimeout(playbackRetryTimer);
            playbackRetryTimer=setTimeout(function(){
                playbackRetryTimer=null;
                if(session===s&&validVodCheckpointScope(s.scope))retryPlayback();
            },autoRetryCount*1500);
        }else $('playMsg').textContent='Falha no motor TS experimental. Tente novamente ou volte ao catálogo.';
    }
    var originalMediaEnded=vodMediaEnded;
    // Use the same series identity, licensing and countdown. No synthetic video ended event.
    function tsEnded(){return !!(session&&session.ended&&validVodCheckpointScope(session.scope))}
    vodMediaEnded=function(){return session?tsEnded():originalMediaEnded()};

    // Classify before any decoder or network operation. A TS retry is never
    // allowed to become a different format, even if the authorization changes.
    function tsRoute(item,parsed,retrying,secure){
        if(!item||item.kind==='live')return 'native';
        var ts=!!(parsed&&/\.ts$/i.test(parsed.pathname));
        if(retrying&&!ts)return 'changed';
        if(!ts)return 'native';
        if(!['http:','https:'].includes(parsed.protocol)||parsed.username||parsed.password)return 'address';
        if(secure&&parsed.protocol!=='https:')return 'insecure';
        return 'cinema';
    }
    function rejectTsRoute(reason){
        expectedRetry=null;expectedAudio=null;dispose(false);
        var v=$('video');originalDetach(v);resumeReady=false;
        clearPlaybackRetry();clearCinemaIdle();clearMarathon();
        resetTransport();show('playRetry',false);show('playBlocked',reason==='insecure');show('playNativeReturn',false);
        $('nativeSelectionHint').hidden=true;
        v.classList.add('hidden');v.controls=false;$('mediaTracks').disabled=true;
        lastMedia={format:'TS Cinema',state:'source',failure:reason==='insecure'?'HTTP':'ADDRESS'};
        mediaLoadingState(v,'ready');
        $('playMsg').textContent=reason==='changed'?'A fonte MPEG-TS original não está mais disponível. Volte ao catálogo.':reason==='insecure'?'A fonte MPEG-TS exige transporte HTTPS autorizado. Não foi possível abrir esta fonte.':'Endereço MPEG-TS incompatível. Volte ao catálogo.';
        $('back').focus();
    }
    startFullMedia=function(url,forceLibrary,preferredUrl){
        var parsed;try{parsed=new URL(url,location.href)}catch(e){}
        if(expectedRetry&&expectedRetry!==chosen){expectedRetry=null;expectedAudio=null}
        var route=tsRoute(chosen,parsed,!!(expectedRetry&&expectedRetry===chosen),location.protocol==='https:');
        if(route==='native'){$('mediaTracks').disabled=false;return originalStart(url,forceLibrary,preferredUrl)}
        if(route!=='cinema'){rejectTsRoute(route);return}
        $('mediaTracks').disabled=false;
        var audioPreference=expectedRetry===chosen?expectedAudio:null;
        expectedRetry=null;expectedAudio=null;dispose(true);originalDetach($('video'));resumeReady=false;
        resetTransport();show('playRetry',false);show('playBlocked',false);show('playNativeReturn',false);
        var scope=captureVodCheckpointScope();if(!scope){$('playMsg').textContent='Sessão TS inválida.';return}
        var v=$('video'),started=performance.now(),metric={format:'TS Cinema',state:'opening',capable:!!(window.isSecureContext&&typeof window.VideoDecoder==='function'&&typeof window.AudioDecoder==='function'&&typeof window.AudioContext==='function')};
        if(chosen._wvRetryAudit){metric.retryCount=chosen._wvRetryAudit.count;metric.retryCause=chosen._wvRetryAudit.cause;metric.retryCauses=Array.isArray(chosen._wvRetryAudit.recent)?chosen._wvRetryAudit.recent.slice(-5):[]}
        lastMedia=metric;
        beginFullLoading(v,chosen.name);
        // Missing browser APIs are a permanent capability limitation, not a
        // transient network error. Do not retry or substitute another source.
        if(!metric.capable){
            metric.state='unsupported';mediaLoadingState(v,'ready');
            clearPlaybackRetry();clearCinemaIdle();clearMarathon();
            v.classList.add('hidden');v.controls=false;
            $('mediaTracks').disabled=true;
            $('playMsg').textContent='Este dispositivo não oferece os recursos necessários para reproduzir MPEG-TS com avanço e retrocesso.';
            $('back').focus();return;
        }
        var canvas=document.createElement('canvas');canvas.id='experimentalTsCanvas';canvas._wvMetric=metric;
        canvas.width=1280;canvas.height=720;canvas.tabIndex=0;canvas.setAttribute('aria-label','Vídeo');
        canvas.style.cssText='display:block;width:100%;max-height:70vh;background:black;object-fit:contain;';
        v.insertAdjacentElement('afterend',canvas);v.classList.add('hidden');v.controls=false;
        var s={scope:scope,canvas:canvas,metric:metric,handlers:{},engine:null,binding:null,audio:null,ended:false,failed:false,audioPreference:audioPreference};
        session=s;
        $('mediaTracks').disabled=true;
        s.openingTimer=setTimeout(function(){error(s,Error('TS opening timeout'))},25000);
        ids.forEach(function(id){var n=$(id);s.handlers[id]={click:n.onclick,change:n.onchange};n.onclick=null;n.onchange=null});
        var valid=function(){return session===s&&!s.failed&&validVodCheckpointScope(scope)};
        var requested=Number(resumeSeek||retryPosition||0);
        $('playMsg').textContent='Preparando TS experimental…';
        try{s.audio=new AudioContext()}catch(e){error(s);return}
        // The real title authorization has already completed in play()/retryPlayback().
        var parts,engine;
        loadTsRuntime().then(function(load){
            if(!valid())return null;
            return load(!!window.__wvLabBoundedSource,!!window.__wvLabSeekChunk,window.__wvLabDvbMenu===true);
        }).then(function(runtime){
            if(!runtime||!valid())return;
            parts=runtime.parts;
            var factory=null,configureTrack=null,rangeModule=runtime.range,probe=runtime.probe;
            if(rangeModule){
                var ticket=chosen.relayTicket;factory=ticket?function(lib,address,options){return rangeModule.createTsRangeSource(lib,address,Object.assign({},options,{relayTicket:ticket}))}:rangeModule.createTsRangeSource;
                if(probe)configureTrack=function(track){probe.configureTsSeekChunk(track,window.__wvLabSeekChunk)};
            }
            var observer=null,modules=runtime.subtitles;
            if(factory&&modules){
                var wrap=document.createElement('div'),overlay=document.createElement('canvas');
                wrap.style.cssText='position:relative;width:100%;';
                canvas.insertAdjacentElement('beforebegin',wrap);wrap.appendChild(canvas);
                overlay.id='experimentalTsSubtitleCanvas';overlay.width=canvas.width;overlay.height=canvas.height;
                overlay.setAttribute('aria-hidden','true');
                overlay.style.cssText='position:absolute;inset:0;width:100%;height:100%;pointer-events:none;object-fit:fill;';
                wrap.appendChild(overlay);s.subtitleWrap=wrap;
                var store={getItem:function(k){return localStorage.getItem(k)},setItem:function(k,v){localStorage.setItem(k,v)}};
                var prefs=new modules[1].SubtitlePreferences(store,function(k){return valid()&&k===scope});
                observer=new modules[0].AutomaticDvbObserver(overlay,function(tracks){return prefs.choose(scope,tracks)},function(){
                    // Use the same intrinsic canvas ratio and object-fit as the video.
                    var box=canvas.getBoundingClientRect(),w=box.width,h=box.height;
                    if(w<=0||h<=0)return null;
                    var sx=w/canvas.width,sy=h/canvas.height,fit=['contain','cover','fill'][transportFit]||'contain';
                    if(fit==='fill')return null;
                    var scale=fit==='cover'?Math.max(sx,sy):Math.min(sx,sy);
                    var dw=canvas.width*scale/sx,dh=canvas.height*scale/sy;
                    return {x:(overlay.width-dw)/2,y:(overlay.height-dh)/2,width:dw,height:dh};
                });
                s.subtitleObserver=observer;
                s.subtitleMenu=modules[2].bindSubtitleMenu({observer:observer,preferences:prefs,scope:scope,isCurrent:valid});
            }
            s.capabilityError=parts[1].TsCapabilityError;
            engine=s.engine=new parts[1].TsTransport(parts[0],canvas,s.audio,s.audio.destination,factory,configureTrack,observer);
            canvas._wvTs=engine; // lab assertion only; never persisted
            return engine.open(url);
        }).then(function(){
            if(!valid()||!engine)return;
            if(audioPreference){var match=engine.audioTracks.find(function(t){return t.supported&&Number.isInteger(audioPreference.pid)&&t.pid===audioPreference.pid&&t.language===audioPreference.language});if(!match)match=engine.audioTracks.find(function(t){return t.supported&&t.index===audioPreference.index&&t.language===audioPreference.language});if(!match&&audioPreference.language&&audioPreference.language!=='und')match=engine.audioTracks.find(function(t){return t.supported&&t.language===audioPreference.language});if(match)engine.track=match.index;else s.audioUnavailable=true;}
            if(requested>0&&requested<engine.duration-.5)return engine.seek(requested);
        }).then(function(){
            if(!valid()||!engine)return;
            return engine.play();
        }).then(function(){
            if(!valid()||!engine)return;
            // Do not report startup before a decoded frame is drawn.
            var frameDeadline=performance.now()+8000;
            function waitFrame(){
                if(!valid()||engine.drawn)return;
                if(engine.error)throw engine.error;
                if(performance.now()>frameDeadline)throw Error('TS first frame timeout');
                return new Promise(function(resolve){setTimeout(resolve,25)}).then(waitFrame);
            }
            return waitFrame();
        }).then(function(){
            if(!valid()||!engine)return;
            metric.firstFrameMs=performance.now()-started;if(Number.isFinite(chosen._wvOpenStarted))metric.actionFirstFrameMs=Math.max(metric.firstFrameMs,Date.now()-chosen._wvOpenStarted);
            $('mediaTracks').disabled=false;
            s.binding=parts[2].bindTsControls({engine:engine,scope:scope,isCurrent:valid,
                onCheckpoint:function(k,row){if(s.ended&&!row.completed&&engine.currentTime<engine.duration-.5){s.ended=false;clearMarathon()}if(!s.ended)saveConfirmedVodCheckpoint(k,row)},
                onError:function(cause){error(s,cause)},
                onCommand:function(){if(valid()){clearMarathon();clearCinemaIdle()}},
                onCommandComplete:function(){if(valid())wakeCinema()},
                onEnded:function(){if(!valid()||s.ended)return;s.ended=true;$('playMsg').textContent='Fim do vídeo.';beginMarathon()}});
            $('mediaTracks').onclick=function(){
                settingsModal('Áudio e legendas',function(c){
                    c.appendChild(el('h3','','Áudio'));
                    engine.audioTracks.forEach(function(track){var lang=({por:'Português',eng:'Inglês',spa:'Espanhol',fra:'Francês',deu:'Alemão',jpn:'Japonês'})[track.language]||((track.language&&track.language!=='und')?track.language:'');var label='Faixa '+(track.index+1)+(lang?' · '+lang:'');var b=btn((engine.track===track.index?'✓ ':'')+label+(track.supported?'':' · incompatível'),function(){if(valid())s.binding.selectAudio(track.index).then(function(){if(valid())$('mediaTracks').click()})});b.disabled=!track.supported;b.setAttribute('aria-pressed',engine.track===track.index?'true':'false');c.appendChild(b)});
                    c.appendChild(el('h3','','Legendas'));
                    if(s.subtitleMenu&&s.subtitleObserver.session){
                        var epoch=s.subtitleObserver.session.epoch;
                        s.subtitleMenu.rows(engine.subtitleTracks).forEach(function(row){
                            var b=btn((row.selected?'✓ ':'')+row.label,function(){
                                if(!valid())return;
                                var result=s.subtitleMenu.select(row.index,epoch);
                                if(result.accepted){if(!result.saved)$('playMsg').textContent='Preferência de legenda não foi salva.';$('mediaTracks').click()}
                            });
                            b.disabled=row.disabled;b.setAttribute('aria-pressed',row.selected?'true':'false');c.appendChild(b);
                        });
                        if(!engine.subtitleTracks.length)c.appendChild(el('p','caption','Nenhuma faixa de legenda identificada na análise inicial.'));
                        c.appendChild(el('p','caption','Legendas DVB experimentais; disponibilidade depende da fonte e do cache.'));
                        return;
                    }
                    if(!engine.subtitleTracks.length)c.appendChild(el('p','caption','Nenhuma faixa de legenda identificada na análise inicial.'));
                    else engine.subtitleTracks.forEach(function(track){
                        var language=({por:'Português',eng:'Inglês',spa:'Espanhol',fra:'Francês',deu:'Alemão',jpn:'Japonês'})[track.language]||track.language;
                        var b=btn(language+' · '+(track.kind==='dvb'?'DVB':'Teletexto')+' · decodificação indisponível',function(){});
                        b.disabled=true;c.appendChild(b)
                    });
                    c.appendChild(el('p','caption','A reprodução de legendas incorporadas em TS ainda não está disponível neste motor experimental.'))
                })
            };
            if(!valid())return;
            clearOpeningDeadline(s);mediaLoadingState(v,'ready');metric.openMs=performance.now()-started;metric.state='playing';updateTsReport(s);
            wakeCinema();
            resumeSeek=0;rememberTsRetry(s);
            $('playMsg').textContent=s.audioUnavailable?'Faixa de áudio anterior indisponível; usando faixa compatível.':'';
            if(chosen&&chosen.viewTicket&&v3&&v3.direct&&chosen.version===v3.version){
                var ticket=chosen.viewTicket;chosen.viewTicket=null;directPost('view',{ticket:ticket}).catch(function(){});
            }
        }).catch(function(cause){error(s,cause)});
    };
    window.addEventListener('pagehide',function(){dispose(true)});
})();
