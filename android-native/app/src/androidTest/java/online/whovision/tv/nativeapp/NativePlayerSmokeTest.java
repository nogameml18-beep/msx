package online.whovision.tv.nativeapp;

import android.app.Instrumentation;
import android.content.Context;
import android.content.Intent;
import android.os.SystemClock;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import androidx.media3.common.Player;
import androidx.media3.ui.PlayerView;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import java.io.*;
import java.util.concurrent.atomic.AtomicReference;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

/** Exercises actual Media3 decoding of an original, locally generated AVC fixture. */
@RunWith(AndroidJUnit4.class)
public final class NativePlayerSmokeTest {
    private View findByDescription(View v,String description){
        if(description.equals(String.valueOf(v.getContentDescription())))return v;
        if(v instanceof ViewGroup)for(int i=0;i<((ViewGroup)v).getChildCount();i++){
            View found=findByDescription(((ViewGroup)v).getChildAt(i),description);
            if(found!=null)return found;
        }
        return null;
    }
    private PlayerView findPlayer(View v){
        if(v instanceof PlayerView)return (PlayerView)v;
        if(v instanceof ViewGroup)for(int i=0;i<((ViewGroup)v).getChildCount();i++){
            PlayerView p=findPlayer(((ViewGroup)v).getChildAt(i));if(p!=null)return p;
        }
        return null;
    }
    @Test public void nativePlaybackControlsAndPremiumOsd() throws Exception {
        Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();
        Context target=instrumentation.getTargetContext();
        File fixture=new File(target.getCacheDir(),"wv-player-fixture.mp4");
        try(InputStream in=instrumentation.getContext().getAssets().open("wv-player-fixture.mp4");OutputStream out=new FileOutputStream(fixture)){
            byte[] bytes=new byte[4096];int n;while((n=in.read(bytes))!=-1)out.write(bytes,0,n);
        }
        NativePlayerActivity activity=null;
        NativePlayerActivity.installTestMedia(true);
        try{
            Intent intent=new Intent(target,NativePlayerActivity.class).putExtra("title","Vídeo local de homologação").putExtra("live",false).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity=(NativePlayerActivity)instrumentation.startActivitySync(intent);
            final NativePlayerActivity screen=activity;
            final AtomicReference<PlayerView> ref=new AtomicReference<>();
            final AtomicReference<Player> player=new AtomicReference<>();
            long deadline=SystemClock.elapsedRealtime()+18000;
            boolean ready=false;
            while(SystemClock.elapsedRealtime()<deadline){
                final boolean[] playing={false};
                instrumentation.runOnMainSync(()->{PlayerView p=findPlayer(screen.getWindow().getDecorView());ref.set(p);if(p!=null){Player x=p.getPlayer();player.set(x);playing[0]=x!=null&&x.getPlaybackState()==Player.STATE_READY&&x.getDuration()>15000&&x.getVideoSize().width>0&&x.getPlayWhenReady();}});
                if(playing[0]){ready=true;break;}SystemClock.sleep(150);
            }
            assertTrue("The local AVC fixture must actually decode and become READY",ready);
            assertNotNull(ref.get());assertNotNull(player.get());
            instrumentation.runOnMainSync(()->{
                // Single premium OSD: Media3 controller must be off and the
                // player must already be landscape (no vertical letterbox).
                assertFalse("Media3 controller duplicado desligado",
                    ref.get().isControllerFullyVisible());
                assertTrue("Fullscreen horizontal imediato",
                    screen.getResources().getConfiguration().orientation
                        ==android.content.res.Configuration.ORIENTATION_LANDSCAPE);
                View play=findByDescription(screen.getWindow().getDecorView(),"Pausar");
                assertNotNull("Botao Pausar do OSD unico",play);
                View back=findByDescription(screen.getWindow().getDecorView(),"Voltar 10s");
                View forward=findByDescription(screen.getWindow().getDecorView(),"Avançar 10s");
                assertNotNull(back);assertNotNull(forward);
                ViewGroup controlRow=(ViewGroup)play.getParent().getParent();
                assertTrue("Voltar, pausar e avançar na ordem de foco visual",
                    controlRow.indexOfChild((View)back.getParent())<controlRow.indexOfChild((View)play.getParent())&&
                    controlRow.indexOfChild((View)play.getParent())<controlRow.indexOfChild((View)forward.getParent()));
                assertNull("Sem favoritar no OSD VOD",findByDescription(screen.getWindow().getDecorView(),"Favoritar"));
                assertTrue("OSD play/pause click",play.performClick());
                assertFalse("Native UI pause",player.get().getPlayWhenReady());
                // Exercise the Activity's real remote handlers explicitly.
                // System routing of global media keys varies by emulator;
                // catalogue D-pad uses separate physical injected key tests.
                assertTrue(screen.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_MEDIA_PLAY)));
                assertTrue(screen.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_MEDIA_PLAY)));
                assertTrue("Remote handler play",player.get().getPlayWhenReady());
                assertTrue(screen.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_MEDIA_PAUSE)));
                assertFalse("Remote handler pause",player.get().getPlayWhenReady());
            });
            // A source with no subtitles still has an accessible discovery
            // control, but must report absence rather than invent a language.
            androidx.test.uiautomator.UiDevice ui=androidx.test.uiautomator.UiDevice.getInstance(instrumentation);
            instrumentation.runOnMainSync(()->{
                View subtitle=findByDescription(screen.getWindow().getDecorView(),"Áudios e legendas");
                assertNotNull(subtitle);assertTrue(subtitle.isShown());assertTrue(subtitle.performClick());
                assertNull(findByDescription(screen.getWindow().getDecorView(),"Áudio"));
                assertNull(findByDescription(screen.getWindow().getDecorView(),"Legendas"));
            });
            assertTrue("Compact selector honestly reports absent selectable subtitles",
                ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.textContains("Sem legendas selecionáveis")),5000));
            assertFalse("No obsolete manual source lookup",ui.hasObject(androidx.test.uiautomator.By.textContains("Consultar versões")));
            instrumentation.runOnMainSync(()->assertNull("No invented text track",trackRow(screen.trackDialogDecorForTest(),"Legendas: Português")));
            ui.pressBack();
            // Capture only the synthetic geometric fixture and native controls.
            try(InputStream shell=new android.os.ParcelFileDescriptor.AutoCloseInputStream(instrumentation.getUiAutomation().executeShellCommand("screencap -p /data/local/tmp/wv-native-ui-player.png"))){
                byte[] buffer=new byte[1024];while(shell.read(buffer)!=-1){}
            }
        }finally{
            if(activity!=null){final NativePlayerActivity closing=activity;instrumentation.runOnMainSync(closing::finish);instrumentation.waitForIdleSync();}
            NativePlayerActivity.installTestMedia(false);fixture.delete();
        }
    }

    /** An actual local MP4 has two AAC audio and two tx3g subtitle tracks.
     * Exercise the production UI and Media3 selection instead of mocks. */
    @Test public void vodAudioAndSubtitleSelectorsSwitchRealTracks() throws Exception {
        Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();
        Context target=instrumentation.getTargetContext();
        File fixture=new File(target.getCacheDir(),"wv-player-fixture.mp4");
        try(InputStream in=instrumentation.getContext().getAssets().open("wv-vod-tracks-fixture.mp4");
            OutputStream out=new FileOutputStream(fixture)){
            byte[] bytes=new byte[8192];int n;while((n=in.read(bytes))!=-1)out.write(bytes,0,n);
        }
        // A real VOD catalogue holder exercises the previous favorite
        // condition, without touching any account or network service.
        NativeApi fake=new NativeApi((path,body,bearer)->NativeApi.json("ok",true));
        NativeApi.Session session=new NativeApi.Session("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
            NativeApi.json("status","active","catalog_v3",true,"revision","0123456789abcdef0123456789abcdef",
            "catalog_mode","m3u","code","TRACKTEST1","expires",4102444800L));
        NativeLiveSession.install(fake,session,new org.json.JSONArray().put(NativeApi.json("kind","movie","seq",1,"name","Fixture de faixas")),0);
        NativeLiveSession.Holder holder=NativeLiveSession.get();
        NativePlaybackPrefs prefs=new NativePlaybackPrefs(target,holder.session.code,holder.profile);
        prefs.rememberVodAudioLanguage(null);
        NativePlayerActivity activity=null;NativePlayerActivity.installTestMedia(true);
        androidx.test.uiautomator.UiDevice ui=androidx.test.uiautomator.UiDevice.getInstance(instrumentation);
        try{
            activity=(NativePlayerActivity)instrumentation.startActivitySync(new Intent(target,NativePlayerActivity.class)
                .putExtra("title","Fixture de faixas").putExtra("live",false).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            final NativePlayerActivity screen=activity;
            AtomicReference<Player> player=new AtomicReference<>();
            assertTrue("Actual decoder exposes two supported audio and subtitle tracks",
                waitPlayer(instrumentation,15000,()->{
                    PlayerView pv=findPlayer(screen.getWindow().getDecorView());Player x=pv==null?null:pv.getPlayer();
                    player.set(x);if(x==null||x.getPlaybackState()!=Player.STATE_READY)return false;
                    int audio=0,text=0;
                    for(androidx.media3.common.Tracks.Group g:x.getCurrentTracks().getGroups())
                        for(int i=0;i<g.length;i++)if(g.isTrackSupported(i)){
                            if(g.getType()==androidx.media3.common.C.TRACK_TYPE_AUDIO)audio++;
                            if(g.getType()==androidx.media3.common.C.TRACK_TYPE_TEXT)text++;
                        }
                    return audio>=2&&text>=2;
                }));
            instrumentation.runOnMainSync(()->{
                View decor=screen.getWindow().getDecorView();
                assertNull("A holder nao deve gerar favoritos no player VOD",findByDescription(decor,"Favoritar"));
                player.get().pause();
                View audio=findByDescription(decor,"Áudios e legendas");assertNotNull(audio);assertTrue(audio.performClick());
            });
            assertTrue("Seletor recebe foco local",waitPlayer(instrumentation,5000,()->{
                View overlay=screen.trackDialogDecorForTest();
                return overlay!=null&&overlay.isAttachedToWindow()&&overlay.hasFocus()
                    &&screen.getCurrentFocus() instanceof android.widget.Button
                    &&String.valueOf(screen.getCurrentFocus().getContentDescription()).startsWith("Áudio:");
            }));
            instrumentation.runOnMainSync(()->{
                View original=screen.getCurrentFocus();
                long position=player.get().getCurrentPosition();
                assertTrue(screen.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_DPAD_DOWN)));
                assertTrue(screen.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_DPAD_DOWN)));
                assertNotSame("Controle remoto move foco para outra opção",original,screen.getCurrentFocus());
                assertTrue(screen.trackDialogDecorForTest().hasFocus());
                assertTrue(screen.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_DPAD_UP)));
                assertTrue(screen.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_DPAD_UP)));
                assertSame("Controle remoto mantém foco dentro do seletor",original,screen.getCurrentFocus());
                assertEquals("Controle remoto não busca vídeo atrás do modal",position,player.get().getCurrentPosition());
            });
            instrumentation.runOnMainSync(screen::onBackPressed);
            assertTrue("Voltar fecha só o seletor",waitPlayer(instrumentation,5000,()->screen.trackDialogDecorForTest()==null&&!screen.isFinishing()));
            instrumentation.runOnMainSync(()->{
                View audio=findByDescription(screen.getWindow().getDecorView(),"Áudios e legendas");assertNotNull(audio);assertTrue(audio.performClick());
            });
            choose(instrumentation,screen,"Áudio: Português",true);
            assertTrue("Actual Portuguese audio selected by explicit override",waitPlayer(instrumentation,8000,()->
                selectedOverride(player.get(),androidx.media3.common.C.TRACK_TYPE_AUDIO,"pt","por")));
            assertTrue(prefs.vodAudioLanguage().matches("pt|por"));
            final AtomicReference<androidx.media3.common.MediaItem> playingItem=new AtomicReference<>();
            final long[] beforeTrackChange={0};
            instrumentation.runOnMainSync(()->{player.get().seekTo(2500);player.get().play();});
            assertTrue("Fixture avançando antes de trocar áudio",waitPlayer(instrumentation,8000,()->player.get().isPlaying()&&player.get().getCurrentPosition()>=2500));
            instrumentation.runOnMainSync(()->{
                playingItem.set(player.get().getCurrentMediaItem());beforeTrackChange[0]=player.get().getCurrentPosition();
                assertNotNull("Modal stays mounted while playback advances",screen.trackDialogDecorForTest());
            });
            choose(instrumentation,screen,"Áudio: Inglês",false);
            assertTrue("Actual English audio selected by explicit override",waitPlayer(instrumentation,8000,()->
                selectedOverride(player.get(),androidx.media3.common.C.TRACK_TYPE_AUDIO,"en","eng")));
            assertTrue(prefs.vodAudioLanguage().matches("en|eng"));
            assertTrue("Troca de áudio preserva reprodução e posição",waitPlayer(instrumentation,8000,()->
                player.get().getPlayWhenReady()&&player.get().isPlaying()&&java.util.Objects.equals(playingItem.get(),player.get().getCurrentMediaItem())
                &&player.get().getCurrentPosition()>=beforeTrackChange[0]-500&&player.get().getCurrentPosition()<20000));
            instrumentation.runOnMainSync(()->player.get().pause());
            choose(instrumentation,screen,"Legendas: Inglês",false);
            assertTrue("Actual English subtitle selected by explicit override",waitPlayer(instrumentation,8000,()->
                selectedOverride(player.get(),androidx.media3.common.C.TRACK_TYPE_TEXT,"en","eng")));
            choose(instrumentation,screen,"Legendas: Português",false);
            assertTrue("Actual Portuguese subtitle selected by explicit override",waitPlayer(instrumentation,8000,()->
                selectedOverride(player.get(),androidx.media3.common.C.TRACK_TYPE_TEXT,"pt","por")));
            instrumentation.runOnMainSync(()->{player.get().seekTo(2000);player.get().play();});
            assertTrue("Actual subtitle cue decoded",waitPlayer(instrumentation,8000,()->{
                for(androidx.media3.common.text.Cue cue:player.get().getCurrentCues().cues)
                    if(cue.text!=null&&cue.text.toString().contains("Legenda de teste"))return true;
                return false;
            }));
            instrumentation.runOnMainSync(()->player.get().pause());
            choose(instrumentation,screen,"Legendas: Desligadas",false);
            assertTrue("Off disables the actual text track and clears cues",waitPlayer(instrumentation,8000,()->{
                if(!player.get().getTrackSelectionParameters().disabledTrackTypes.contains(androidx.media3.common.C.TRACK_TYPE_TEXT))return false;
                for(androidx.media3.common.Tracks.Group g:player.get().getCurrentTracks().getGroups())
                    if(g.getType()==androidx.media3.common.C.TRACK_TYPE_TEXT&&g.isSelected())return false;
                return player.get().getCurrentCues().cues.isEmpty();
            }));
            assertEquals("off",prefs.vodSubtitleMode());
            choose(instrumentation,screen,"Legendas: Automáticas",false);
            assertEquals("auto",prefs.vodSubtitleMode());
            assertTrue(waitPlayer(instrumentation,8000,()->!player.get().getTrackSelectionParameters().disabledTrackTypes.contains(androidx.media3.common.C.TRACK_TYPE_TEXT)));
            choose(instrumentation,screen,"Áudio: Automático",false);
            assertEquals("",prefs.vodAudioLanguage());
            assertTrue("Automatic mode removes audio override",waitPlayer(instrumentation,8000,()->{
                for(androidx.media3.common.TrackSelectionOverride override:player.get().getTrackSelectionParameters().overrides.values())
                    if(override.getType()==androidx.media3.common.C.TRACK_TYPE_AUDIO)return false;
                return true;
            }));
            instrumentation.runOnMainSync(()->{
                View conclude=trackRow(screen.trackDialogDecorForTest(),"Voltar");
                assertNotNull("Concluir remains available",conclude);assertTrue(conclude.performClick());
            });
            assertTrue("Concluir closes only the modal",waitPlayer(instrumentation,5000,()->screen.trackDialogDecorForTest()==null&&!screen.isFinishing()&&player.get()!=null));
        }finally{
            prefs.rememberVodAudioLanguage(null);prefs.rememberVodSubtitleMode("");
            if(activity!=null){final NativePlayerActivity closing=activity;instrumentation.runOnMainSync(closing::finish);instrumentation.waitForIdleSync();}
            NativeLiveSession.clear(holder);
            NativePlayerActivity.installTestMedia(false);fixture.delete();
        }
    }
    /** Real containers and HLS sidecar playlists, generated locally from the
     * synthetic MP4. No protected content, remote server, or mocked player. */
    @Test public void vodFormatsExposeTracksFromActualSource() throws Exception {
        Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();
        Context target=instrumentation.getTargetContext();
        String[] assets=instrumentation.getContext().getAssets().list("wv-vod-formats");
        assertNotNull(assets);
        for(String asset:assets)try(InputStream in=instrumentation.getContext().getAssets().open("wv-vod-formats/"+asset);
                                  OutputStream out=new FileOutputStream(new File(target.getCacheDir(),asset))){
            byte[] bytes=new byte[4096];int n;while((n=in.read(bytes))!=-1)out.write(bytes,0,n);
        }
        NativePlaybackPrefs prefs=new NativePlaybackPrefs(target,"preview","principal");
        try{
            for(String file:new String[]{"wv-tracks-multi.mkv","wv-tracks-multi.ts","wv-tracks-master.m3u8","wv-tracks-dash.mpd"}){
                android.util.Log.i("WV_TrackTest","Testing actual container "+file);
                boolean hasText=!file.endsWith(".ts")&&!file.endsWith(".mpd");prefs.rememberVodAudioLanguage(null);
                NativePlayerActivity.installTestMediaFile(file);
                NativePlayerActivity activity=null;
                try{
                    activity=(NativePlayerActivity)instrumentation.startActivitySync(new Intent(target,NativePlayerActivity.class)
                        .putExtra("title","Fixture "+file).putExtra("live",false).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                    final NativePlayerActivity screen=activity;
                    AtomicReference<Player> player=new AtomicReference<>();
                    assertTrue("Faixas reais da fonte "+file,waitPlayer(instrumentation,15000,()->{
                        PlayerView pv=findPlayer(screen.getWindow().getDecorView());Player x=pv==null?null:pv.getPlayer();
                        player.set(x);if(x==null||x.getPlaybackState()!=Player.STATE_READY)return false;
                        int audio=0,text=0;
                        for(androidx.media3.common.Tracks.Group g:x.getCurrentTracks().getGroups())for(int i=0;i<g.length;i++)
                            if(g.isTrackSupported(i)){if(g.getType()==androidx.media3.common.C.TRACK_TYPE_AUDIO)audio++;if(g.getType()==androidx.media3.common.C.TRACK_TYPE_TEXT)text++;}
                        return audio>=2&&(hasText?text>=1:text==0);
                    }));
                    instrumentation.runOnMainSync(()->{
                        player.get().pause();player.get().seekTo(0);
                        View menu=findByDescription(screen.getWindow().getDecorView(),"Áudios e legendas");
                        assertNotNull(menu);assertTrue(menu.performClick());
                    });
                    // The dedicated MP4 regression exercises actual touch and
                    // D-pad. Here the actual accessibility click exercises the
                    // same native button while isolating container semantics
                    // from intermediate Activity/viewport coordinate changes.
                    // Both languages come from the actual stream or manifest.
                    choose(instrumentation,screen,"Áudio: Português",true);
                    assertTrue("Áudio PT da fonte "+file,waitPlayer(instrumentation,8000,()->selectedOverride(player.get(),androidx.media3.common.C.TRACK_TYPE_AUDIO,"pt","por")));
                    choose(instrumentation,screen,"Áudio: Inglês",true);
                    assertTrue("Áudio EN da fonte "+file,waitPlayer(instrumentation,8000,()->selectedOverride(player.get(),androidx.media3.common.C.TRACK_TYPE_AUDIO,"en","eng")));
                    if(hasText){
                        choose(instrumentation,screen,"Legendas: Português",true);
                        assertTrue("Legenda real da fonte "+file,waitPlayer(instrumentation,8000,()->selectedOverride(player.get(),androidx.media3.common.C.TRACK_TYPE_TEXT,"pt","por")));
                        instrumentation.runOnMainSync(()->{player.get().seekTo(2000);player.get().play();});
                        assertTrue("Legenda decodificada da fonte "+file,waitPlayer(instrumentation,8000,()->{
                            for(androidx.media3.common.text.Cue cue:player.get().getCurrentCues().cues)
                                if(cue.text!=null&&cue.text.toString().contains("Legenda"))return true;
                            return false;
                        }));
                    }
                    android.util.Log.i("WV_TrackTest","Actual container verified "+file);
                }finally{
                    if(activity!=null){final NativePlayerActivity closing=activity;instrumentation.runOnMainSync(closing::finish);instrumentation.waitForIdleSync();}
                    NativePlayerActivity.installTestMedia(false);
                }
            }
        }finally{
            prefs.rememberVodAudioLanguage(null);prefs.rememberVodSubtitleMode("");
            NativePlayerActivity.installTestMedia(false);
            for(String asset:assets)new File(target.getCacheDir(),asset).delete();
        }
    }
    @Test public void duplicateLanguagesAndAuthorizedExternalSubtitlesUseRealTracks() throws Exception {
        Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();Context target=instrumentation.getTargetContext();
        byte[] fixture;
        try(InputStream in=instrumentation.getContext().getAssets().open("wv-vod-tracks-fixture.mp4");ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] bytes=new byte[4096];int n;while((n=in.read(bytes))!=-1)out.write(bytes,0,n);fixture=out.toByteArray();
        }
        java.nio.ByteBuffer b=java.nio.ByteBuffer.wrap(fixture);
        int moov=mp4Child(b,0,fixture.length,"moov"),end=moov+b.getInt(moov),audio=0;
        for(int at=moov+8;at+8<=end;at+=b.getInt(at)){
            if(!mp4Type(b,at).equals("trak"))continue;
            int mdia=mp4Child(b,at+8,at+b.getInt(at),"mdia");
            int mediaEnd=mdia+b.getInt(mdia),hdlr=mp4Child(b,mdia+8,mediaEnd,"hdlr");
            if(!"soun".equals(mp4Fourcc(b,hdlr+16)))continue;
            int mdhd=mp4Child(b,mdia+8,mediaEnd,"mdhd");
            b.putShort(mdhd+(b.get(mdhd+8)==1?40:28),(short)((16<<10)|(15<<5)|18));audio++;
        }
        assertEquals(2,audio);
        String url="https://fixture.invalid/duplicate.mp4";
        JSONObject grant=NativeApi.json("subtitle_tracks",new JSONArray()
            .put(NativeApi.json("url","https://fixture.invalid/one.srt","language","es","label","Externa SRT"))
            .put(NativeApi.json("url","https://fixture.invalid/two.vtt","language","fr","label","Externa VTT"))
            .put(NativeApi.json("url","https://fixture.invalid/broken.srt","language","de")));
        java.util.List<NativeSubtitleSources.Prepared> prepared=NativeSubtitleSources.prepare(grant,(u,deadline)->{
            if(u.endsWith("broken.srt"))throw new IOException("fixture unavailable");
            return (u.endsWith(".srt")?"1\n00:00:01,000 --> 00:00:10,000\nSRT externa real\n":"WEBVTT\n\n00:00:01.000 --> 00:00:10.000\nVTT externa real\n").getBytes(java.nio.charset.StandardCharsets.UTF_8);
        },1_000_000_000L);
        assertEquals(2,prepared.size());
        NativeApi fake=new NativeApi((path,body,bearer)->new JSONObject());
        NativeApi.Session session=new NativeApi.Session("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
            NativeApi.json("status","active","catalog_v3",true,"revision","0123456789abcdef0123456789abcdef","catalog_mode","m3u","code","TRACKTEST228","expires",4102444800L));
        NativeLiveSession.install(fake,session,new JSONArray().put(NativeApi.json("kind","movie","seq",1,"name","Fixture")),0);
        NativeLiveSession.Holder holder=NativeLiveSession.get();
        holder.vodGrant=new NativeApi.LiveGrant(url,"auto",false,prepared,false);
        NativePlayerActivity.installTestVodSource(()->new androidx.media3.datasource.ByteArrayDataSource(fixture));
        NativePlaybackPrefs prefs=new NativePlaybackPrefs(target,"TRACKTEST228","principal");
        prefs.rememberVodAudioLanguage(null);prefs.rememberVodSubtitleMode("");
        NativePlayerActivity activity=null;
        try{
            activity=(NativePlayerActivity)instrumentation.startActivitySync(new Intent(target,NativePlayerActivity.class)
                .putExtra("title","Fixture").putExtra("url",url).putExtra("live",false).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            final NativePlayerActivity screen=activity;AtomicReference<Player> player=new AtomicReference<>();
            AtomicReference<java.util.List<MediaTrackHelper.Choice>> choices=new AtomicReference<>();
            assertTrue("Both same-language audio groups and external subtitles actually exposed",waitPlayer(instrumentation,15000,()->{
                PlayerView pv=findPlayer(screen.getWindow().getDecorView());Player x=pv==null?null:pv.getPlayer();player.set(x);
                if(x==null||x.getPlaybackState()!=Player.STATE_READY)return false;
                choices.set(MediaTrackHelper.choices(x.getCurrentTracks(),androidx.media3.common.C.TRACK_TYPE_AUDIO));
                return choices.get().size()==2&&MediaTrackHelper.choices(x.getCurrentTracks(),androidx.media3.common.C.TRACK_TYPE_TEXT).size()==4;
            }));
            assertNotEquals(choices.get().get(0).getKey(),choices.get().get(1).getKey());
            assertNotEquals(choices.get().get(0).getTitle(),choices.get().get(1).getTitle());
            AtomicReference<androidx.media3.common.MediaItem> item=new AtomicReference<>();
            instrumentation.runOnMainSync(()->{
                player.get().pause();player.get().seekTo(3000);item.set(player.get().getCurrentMediaItem());
                assertTrue(findByDescription(screen.getWindow().getDecorView(),"Áudios e legendas").performClick());
            });
            for(MediaTrackHelper.Choice choice:choices.get()){
                choose(instrumentation,screen,"Áudio: "+choice.getTitle(),true);
                assertTrue(waitPlayer(instrumentation,8000,()->{
                    androidx.media3.common.TrackSelectionOverride o=player.get().getTrackSelectionParameters().overrides.get(choice.getGroup().getMediaTrackGroup());
                    return o!=null&&o.trackIndices.contains(choice.getIndex())&&player.get().getCurrentMediaItem().equals(item.get());
                }));
            }
            for(String label:new String[]{"SRT","VTT"}){
                AtomicReference<String> title=new AtomicReference<>();
                instrumentation.runOnMainSync(()->{
                    for(MediaTrackHelper.Choice c:MediaTrackHelper.choices(player.get().getCurrentTracks(),androidx.media3.common.C.TRACK_TYPE_TEXT))
                        if(c.getTitle().contains("Externa "+label))title.set(c.getTitle());
                });
                assertNotNull("Authorized external track "+label,title.get());
                choose(instrumentation,screen,"Legendas: "+title.get(),true);
                instrumentation.runOnMainSync(()->{player.get().seekTo(3000);player.get().play();});
                assertTrue("Actual decoded cue "+label,waitPlayer(instrumentation,8000,()->{
                    for(androidx.media3.common.text.Cue cue:player.get().getCurrentCues().cues)
                        if(cue.text!=null&&cue.text.toString().contains(label+" externa real"))return true;
                    return false;
                }));
                instrumentation.runOnMainSync(()->player.get().pause());
            }
            instrumentation.runOnMainSync(()->{
                // VTT is the lower row; D-pad must be able to reach Off again
                // without trapping focus in an internally scrolled RecyclerView.
                final View modal=screen.trackDialogDecorForTest();
                for(int i=0;i<6;i++){
                    if(String.valueOf(screen.getCurrentFocus().getContentDescription()).startsWith("Legendas: Desligadas"))break;
                    screen.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_DPAD_UP));
                    screen.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_DPAD_UP));
                    assertTrue(modal.hasFocus());
                }
                assertTrue(String.valueOf(screen.getCurrentFocus().getContentDescription()).startsWith("Legendas: Desligadas"));
            });
            choose(instrumentation,screen,"Legendas: Desligadas",true);
            assertTrue(waitPlayer(instrumentation,5000,()->player.get().getTrackSelectionParameters().disabledTrackTypes.contains(androidx.media3.common.C.TRACK_TYPE_TEXT)&&player.get().getCurrentCues().cues.isEmpty()));
        }finally{
            if(activity!=null){final NativePlayerActivity closing=activity;instrumentation.runOnMainSync(closing::finish);instrumentation.waitForIdleSync();}
            NativePlayerActivity.installTestVodSource(null);NativeLiveSession.clear(holder);
            prefs.rememberVodAudioLanguage(null);prefs.rememberVodSubtitleMode("");
        }
    }

    private static View trackRow(View v,String prefix){
        if(v==null)return null;
        CharSequence desc=v.getContentDescription();
        if(desc!=null&&desc.toString().startsWith(prefix))return v;
        if(v instanceof ViewGroup){
            ViewGroup group=(ViewGroup)v;
            for(int i=0;i<group.getChildCount();i++){
                View found=trackRow(group.getChildAt(i),prefix);if(found!=null)return found;
            }
        }
        return null;
    }
    private static String trackViewState(View v){
        if(v==null)return "null";
        android.graphics.Rect r=new android.graphics.Rect();boolean visible=v.getGlobalVisibleRect(r);
        int[] xy=new int[2];v.getLocationOnScreen(xy);
        return v.getClass().getSimpleName()+"@"+xy[0]+","+xy[1]+" size="+v.getWidth()+"x"+v.getHeight()
            +" visibility="+v.getVisibility()+" shown="+v.isShown()+" focus="+v.hasFocus()+" windowFocus="+v.hasWindowFocus()
            +" enabled="+v.isEnabled()+" visibleRect="+visible+":"+r+" scroll="+v.getScrollX()+","+v.getScrollY();
    }
    private void choose(Instrumentation instrumentation,NativePlayerActivity screen,String startsWith,boolean accessibility){
        AtomicReference<View> originalPanel=new AtomicReference<>();
        instrumentation.runOnMainSync(()->originalPanel.set(screen.trackDialogDecorForTest()));
        assertNotNull("Mounted track panel",originalPanel.get());
        boolean ready=waitPlayer(instrumentation,5000,()->{
            View decor=screen.trackDialogDecorForTest();View row=trackRow(decor,startsWith);
            android.graphics.Rect visible=new android.graphics.Rect();
            // The input actions below are dispatched within this Activity's actual
            // view tree. WindowManager focus may be absent in a headless runner
            // even while the resumed player owns a fully visible focused modal.
            if(decor==null||!decor.isAttachedToWindow()||decor.getWindowVisibility()!=View.VISIBLE||!decor.hasFocus()
                    ||row==null||!row.isShown()||row.getWidth()<=0||row.getHeight()<=0)return false;
            boolean hasVisible=row.getGlobalVisibleRect(visible);
            boolean full=hasVisible&&visible.width()>=row.getWidth()-2&&visible.height()>=row.getHeight()-2
                &&row.getHeight()>=Math.round(48*row.getResources().getDisplayMetrics().density);
            // Reveal even a fully clipped row; returning early before scrolling
            // would never reach a lower track in a short landscape viewport.
            if(!full){screen.revealTrackRow(row);return false;}
            // Calculate and dispatch in the SAME main-thread callback. Older
            // Android releases can expose stale screen coordinates during
            // ScrollView focus changes; these two global rects share a root.
            android.graphics.Rect overlayRect=new android.graphics.Rect();
            if(!decor.getGlobalVisibleRect(overlayRect))return false;
            activateTrackTarget(decor,row,visible,overlayRect,startsWith,accessibility);
            return true;
        });
        if(!ready){
            final String[] debug={""};
            instrumentation.runOnMainSync(()->{
                View decor=screen.trackDialogDecorForTest();View row=trackRow(decor,startsWith);
                StringBuilder b=new StringBuilder("target=").append(startsWith).append(" activityFocus=").append(screen.hasWindowFocus())
                    .append(" overlay=").append(trackViewState(decor)).append(" row=").append(trackViewState(row));
                if(row!=null)for(android.view.ViewParent parent=row.getParent();parent instanceof View;parent=parent.getParent())
                    b.append(" ancestor=").append(trackViewState((View)parent));
                PlayerView pv=findPlayer(screen.getWindow().getDecorView());Player player=pv==null?null:pv.getPlayer();
                if(player!=null)b.append(" state=").append(player.getPlaybackState()).append(" playWhenReady=").append(player.getPlayWhenReady())
                    .append(" pos=").append(player.getCurrentPosition()).append(" groups=").append(player.getCurrentTracks().getGroups().size());
                debug[0]=b.toString();android.util.Log.e("WV_TrackTest",debug[0]);
            });
            fail("Diálogo focado e alvo plenamente visível: "+debug[0]);
        }
        assertTrue("Selecting a track retains the identical mounted panel and row focus: "+startsWith,
            waitPlayer(instrumentation,5000,()->{
                View modal=screen.trackDialogDecorForTest();
                View row=trackRow(modal,startsWith);
                return modal==originalPanel.get()&&modal.hasFocus()&&row!=null&&row.hasFocus();
            }));
        if(!startsWith.contains("Automát"))assertTrue("Checkmark reflects real renderer state: "+startsWith,
            waitPlayer(instrumentation,8000,()->{
                View row=trackRow(screen.trackDialogDecorForTest(),startsWith);
                return row!=null&&row.isSelected()&&String.valueOf(row.getContentDescription()).contains("selecionada");
            }));
    }
    private void activateTrackTarget(View decor,View row,android.graphics.Rect visible,
                                     android.graphics.Rect overlayRect,String startsWith,boolean accessibility){
            assertNotNull(row);assertTrue(row instanceof android.widget.Button);
            if(!decor.hasWindowFocus())android.util.Log.w("WV_TrackTest",
                "WindowManager focus absent; attached visible modal has local focus: "+trackViewState(decor)
                    +" target="+startsWith+" "+trackViewState(row));
            assertTrue(row.isEnabled());assertTrue(row.isFocusable());assertTrue(row.isClickable());assertTrue(row.hasOnClickListeners());
            if(accessibility){
                assertTrue("Ação acessível do botão real: "+startsWith,row.performAccessibilityAction(android.view.accessibility.AccessibilityNodeInfo.ACTION_CLICK,null));
            }else{
                if("Áudio: Inglês".equals(startsWith)){
                    assertFalse("Primeiro toque precisa selecionar faixa ainda sem foco",row.isFocused());
                }
                // Root coordinates are consistent on API22 and modern devices.
                float x=visible.exactCenterX()-overlayRect.left,y=visible.exactCenterY()-overlayRect.top;
                assertTrue("Centro real de "+startsWith+" target="+visible+" overlay="+overlayRect+
                    " touch="+x+","+y+" size="+decor.getWidth()+"x"+decor.getHeight(),
                    x>=0&&x<decor.getWidth()&&y>=0&&y<decor.getHeight());
                long time=SystemClock.uptimeMillis();
                android.view.MotionEvent down=android.view.MotionEvent.obtain(time,time,android.view.MotionEvent.ACTION_DOWN,x,y,0);
                android.view.MotionEvent up=android.view.MotionEvent.obtain(time,time+30,android.view.MotionEvent.ACTION_UP,x,y,0);
                try{
                    assertTrue("Toque recebido no diálogo: "+startsWith,decor.dispatchTouchEvent(down));
                    assertTrue("Soltar toque no botão: "+startsWith,decor.dispatchTouchEvent(up));
                }finally{down.recycle();up.recycle();}
            }
    }
    private static boolean selectedOverride(Player player,int type,String shortCode,String longCode){
        for(androidx.media3.common.Tracks.Group g:player.getCurrentTracks().getGroups())if(g.getType()==type)
            for(int i=0;i<g.length;i++)if(g.isTrackSelected(i)){
                String language=g.getTrackFormat(i).language;
                androidx.media3.common.TrackSelectionOverride override=player.getTrackSelectionParameters().overrides.get(g.getMediaTrackGroup());
                if((shortCode.equals(language)||longCode.equals(language))&&override!=null&&override.trackIndices.contains(i))return true;
            }
        return false;
    }
    private static boolean waitPlayer(Instrumentation instrumentation,long timeout,java.util.concurrent.Callable<Boolean> condition){
        final boolean[] yes={false};long end=SystemClock.elapsedRealtime()+timeout;
        do{
            instrumentation.runOnMainSync(()->{try{yes[0]=condition.call();}catch(Exception ex){throw new AssertionError(ex);}});
            if(yes[0])return true;SystemClock.sleep(100);
        }while(SystemClock.elapsedRealtime()<end);
        return false;
    }

    @Test public void liveGuideCategoriesAndSourceQualityMenu() throws Exception {
        Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();Context target=instrumentation.getTargetContext();
        File fixture=new File(target.getCacheDir(),"wv-player-fixture.mp4");
        try(InputStream in=instrumentation.getContext().getAssets().open("wv-player-fixture.mp4");OutputStream out=new FileOutputStream(fixture)){byte[] bytes=new byte[4096];int n;while((n=in.read(bytes))!=-1)out.write(bytes,0,n);}
        org.json.JSONObject premium=NativeApi.json("id","premiere","name","Premiere","count",1,"cat_key","");
        org.json.JSONObject sport=NativeApi.json("id","sport","name","Esportes","count",1,"cat_key","");
        org.json.JSONArray categories=new org.json.JSONArray().put(premium).put(sport);
        org.json.JSONObject uhd=NativeApi.json("kind","live","seq",11,"name","PREMIERE 2 UHD","category","premiere");
        org.json.JSONObject hd1=NativeApi.json("kind","live","seq",12,"name","PREMIERE 2 HD1","category","premiere");
        org.json.JSONObject hevc=NativeApi.json("kind","live","seq",13,"name","PREMIERE 2 HD265","category","premiere");
        org.json.JSONObject hd2=NativeApi.json("kind","live","seq",14,"name","PREMIERE 2 HD2","category","premiere");
        java.util.concurrent.CountDownLatch playingPresence=new java.util.concurrent.CountDownLatch(1), stoppedPresence=new java.util.concurrent.CountDownLatch(1);
        NativeApi fake=new NativeApi((path,body,bearer)->{
            if(path.equals("/api/device/player-presence")){assertEquals("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",bearer);assertFalse(body.has("token"));assertFalse(body.has("url"));if("playing".equals(body.optString("state"))){assertEquals("fullscreen",body.optString("surface"));assertEquals("PREMIERE 2",body.getJSONObject("content").getString("title"));playingPresence.countDown();}if("stop".equals(body.optString("action")))stoppedPresence.countDown();return NativeApi.json("ok",true);}
            if(path.endsWith("/catalog/page")){
                if("sport".equals(body.optString("category")))return NativeApi.json("items",new org.json.JSONArray().put(NativeApi.json("kind","live","seq",20,"name","CANAL ESPORTIVO","category","sport")),"count",1);
                if(!body.optString("query").isEmpty())return NativeApi.json("items",new org.json.JSONArray().put(uhd).put(hd1).put(hevc).put(hd2),"count",4);
                if(body.optInt("after",0)==1)return NativeApi.json("items",new org.json.JSONArray().put(NativeApi.json("kind","live","seq",30,"name","PREMIERE 3 HD","category","premiere")),"count",2,"live_index",true);
                return NativeApi.json("items",new org.json.JSONArray().put(uhd).put(hd1).put(hevc).put(hd2),"count",2,"live_index",true,"next",1);
            }
            if(path.endsWith("/catalog/epg"))return NativeApi.json("programs",new org.json.JSONArray());
            if(path.contains("profile-cloud"))return NativeApi.json("account","fedcba9876543210fedcba9876543210","records",new org.json.JSONArray());
            return new org.json.JSONObject();
        });
        NativeApi.Session session=new NativeApi.Session("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",NativeApi.json("status","active","catalog_v3",true,"revision","0123456789abcdef0123456789abcdef","catalog_mode","m3u","code","ABCDEF1234","expires",4102444800L));
        NativeLiveGroups grouped=new NativeLiveGroups();grouped.add(new org.json.JSONArray().put(uhd).put(hd1).put(hevc));
        NativeLiveSession.install(fake,session,grouped.items,0,"principal",categories,"premiere","","Premiere");
        NativePlayerActivity screen=null;NativePlayerActivity.installTestMedia(true);
        androidx.test.uiautomator.UiDevice ui=androidx.test.uiautomator.UiDevice.getInstance(instrumentation);
        try{
            screen=(NativePlayerActivity)instrumentation.startActivitySync(new Intent(target,NativePlayerActivity.class).putExtra("title","PREMIERE 2").putExtra("live",true).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            final NativePlayerActivity activity=screen;
            instrumentation.runOnMainSync(()->{View decor=activity.getWindow().getDecorView();assertNull(findByDescription(decor,"Pausar"));assertNull(findByDescription(decor,"Canal −"));assertNull(findByDescription(decor,"Canal +"));View guide=findByDescription(decor,"Guia");assertNotNull(guide);guide.performClick();});
            assertTrue(ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.text("Premiere")),5000));
            assertTrue("Opening guide must obtain total and all cursor pages",ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.text("2 canais")),8000));
            instrumentation.runOnMainSync(()->{View header=findByDescription(activity.getWindow().getDecorView(),"Inteira");if(header!=null)assertFalse("Guide hides player header",header.isShown());});
            instrumentation.runOnMainSync(()->{View next=findByDescription(activity.getWindow().getDecorView(),"Próxima categoria");assertNotNull(next);next.performClick();});
            assertTrue("Real category request must show its own channel",ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.text("CANAL ESPORTIVO")),8000));
            instrumentation.runOnMainSync(()->activity.onBackPressed());
            instrumentation.runOnMainSync(()->{View quality=findByDescription(activity.getWindow().getDecorView(),"Qualidade");assertNotNull(quality);quality.performClick();});
            assertTrue(ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.text("HD265 · lista")),5000));
            assertTrue(ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.text("HD2 · lista")),8000));
            ui.pressBack();
            instrumentation.runOnMainSync(()->{View diagnostic=findByDescription(activity.getWindow().getDecorView(),"Diagnóstico");assertNotNull(diagnostic);diagnostic.performClick();});
            assertTrue("Premium diagnostic title",ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.text("Diagnóstico")),5000));
            assertTrue("Actual playback engine information",ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.textContains("WhoVision Media3")),5000));
            androidx.test.uiautomator.UiObject2 close=ui.wait(androidx.test.uiautomator.Until.findObject(androidx.test.uiautomator.By.text("Fechar")),5000);assertNotNull("Visible diagnostic close button",close);close.click();
            assertTrue("Diagnostic closes back to actual player",ui.wait(androidx.test.uiautomator.Until.gone(androidx.test.uiautomator.By.textContains("WhoVision Media3")),5000));
            assertTrue("Media3 actual playing state is visible to the panel",playingPresence.await(8,java.util.concurrent.TimeUnit.SECONDS));
        }finally{if(screen!=null){final NativePlayerActivity closing=screen;instrumentation.runOnMainSync(closing::finish);instrumentation.waitForIdleSync();}NativePlayerActivity.installTestMedia(false);fixture.delete();}
        assertTrue("Closing player reports stop",stoppedPresence.await(8,java.util.concurrent.TimeUnit.SECONDS));
    }
    private static byte[] qualityFixture(Instrumentation instrumentation,String name)throws Exception{
        try(InputStream in=instrumentation.getContext().getAssets().open("wv-live-test/"+name);ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] b=new byte[4096];int n;while((n=in.read(b))!=-1)out.write(b,0,n);return out.toByteArray();
        }
    }
    private boolean awaitQuality(Instrumentation instrumentation,NativePlayerActivity activity,int height,String key)throws Exception{
        java.lang.reflect.Field selected=NativePlayerActivity.class.getDeclaredField("selectedLiveSources"),pending=NativePlayerActivity.class.getDeclaredField("qualitySwitch");
        selected.setAccessible(true);pending.setAccessible(true);final boolean[] ok={false};
        long end=SystemClock.elapsedRealtime()+18000;
        while(SystemClock.elapsedRealtime()<end){
            instrumentation.runOnMainSync(()->{
                PlayerView v=findPlayer(activity.getWindow().getDecorView());
                Player player=v==null?null:v.getPlayer();
                try{
                    java.util.Map<?,?> map=(java.util.Map<?,?>)selected.get(activity);
                    JSONObject source=(JSONObject)map.get(0);
                    ok[0]=player!=null&&player.isPlaying()&&player.getVideoSize().height==height&&pending.get(activity)==null
                        &&(key==null||source!=null&&key.equals(source.optString("seq")));
                }catch(Exception e){throw new AssertionError(e);}
            });
            if(ok[0])return true;SystemClock.sleep(80);
        }return false;
    }
    private void activateQualityRow(Instrumentation instrumentation,NativePlayerActivity activity,String title,boolean remote)throws Exception{
        java.lang.reflect.Field field=NativePlayerActivity.class.getDeclaredField("liveQualityWindow");
        field.setAccessible(true);
        instrumentation.waitForIdleSync();
        instrumentation.runOnMainSync(()->{
            try{
                android.app.Dialog visible=(android.app.Dialog)field.get(activity);
                assertNotNull("Real quality dialog",visible);assertTrue(visible.isShowing());
                View row=findByDescription(visible.getWindow().getDecorView(),title);
                assertNotNull("Real selectable row "+title,row);assertTrue(row.isShown());assertTrue(row.isEnabled());
                assertTrue(row.getWidth()>0&&row.getHeight()>0);
                long now=SystemClock.uptimeMillis();
                if(remote){
                    row.setFocusableInTouchMode(true);assertTrue(row.requestFocus());
                    assertTrue(row.dispatchKeyEvent(new KeyEvent(now,now,KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_DPAD_CENTER,0)));
                    assertTrue(row.dispatchKeyEvent(new KeyEvent(now,now+16,KeyEvent.ACTION_UP,KeyEvent.KEYCODE_DPAD_CENTER,0)));
                }else{
                    // Dispatch a genuine DOWN/UP sequence to the real Button, bypassing
                    // only emulator/SystemUI coordinate routing, not View touch/click handling.
                    android.view.MotionEvent down=android.view.MotionEvent.obtain(now,now,android.view.MotionEvent.ACTION_DOWN,row.getWidth()/2f,row.getHeight()/2f,0);
                    android.view.MotionEvent up=android.view.MotionEvent.obtain(now,now+16,android.view.MotionEvent.ACTION_UP,row.getWidth()/2f,row.getHeight()/2f,0);
                    try{assertTrue(row.dispatchTouchEvent(down));assertTrue(row.dispatchTouchEvent(up));}finally{down.recycle();up.recycle();}
                }
            }catch(ReflectiveOperationException e){throw new AssertionError(e);}
        });
    }
    private static void awaitLiveGrant(java.util.List<Integer> grants,int seq){
        long until=SystemClock.elapsedRealtime()+6000;
        while(!grants.contains(seq)&&SystemClock.elapsedRealtime()<until)SystemClock.sleep(50);
        assertTrue("Visible quality row must send exactly its source authorization: "+seq,grants.contains(seq));
    }
    @Test public void realLiveQualityCommitsFirstFrameAndRollsBackBrokenSource() throws Exception {
        Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();Context target=instrumentation.getTargetContext();
        byte[] sd=qualityFixture(instrumentation,"wv-quality-360.ts"),hd=qualityFixture(instrumentation,"wv-quality-720.ts");
        JSONObject low=NativeApi.json("kind","live","seq",71,"name","Canal sintético SD","category","TV","media_format","ts");
        JSONObject high=NativeApi.json("kind","live","seq",72,"name","Canal sintético HD","category","TV","media_format","ts");
        JSONObject invalid=NativeApi.json("kind","live","seq",73,"name","Canal sintético FHD","category","TV","media_format","ts");
        JSONArray variants=new JSONArray().put(low).put(high).put(invalid);
        java.util.List<Integer> grants=java.util.Collections.synchronizedList(new java.util.ArrayList<>());
        java.util.concurrent.atomic.AtomicInteger program=new java.util.concurrent.atomic.AtomicInteger();
        NativeApi fake=new NativeApi((path,body,bearer)->{
            if(path.endsWith("/catalog/play")){
                int seq=body.optInt("seq");grants.add(seq);
                return NativeApi.json("url","https://fixture.invalid/live/"+(seq==71?"360":seq==72?"720":"broken")+".ts");
            }
            if(path.endsWith("/catalog/page"))return NativeApi.json("items",variants,"count",3);
            if(path.endsWith("/catalog/epg")){program.incrementAndGet();return NativeApi.json("programs",new JSONArray());}
            if(path.endsWith("/player-presence"))return NativeApi.json("ok",true);
            if(path.contains("profile-cloud"))return NativeApi.json("records",new JSONArray());
            return new JSONObject();
        });
        NativeApi.Session session=new NativeApi.Session("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",NativeApi.json("status","active","catalog_v3",true,"revision","0123456789abcdef0123456789abcdef","catalog_mode","m3u","code","AABBCC1122","expires",4102444800L));
        NativeLiveGroups groups=new NativeLiveGroups();groups.add(variants);
        new NativePlaybackPrefs(target,"AABBCC1122","principal").set("liveEngine","exo");
        NativeLiveSession.install(fake,session,groups.items,0);
        NativePlayerActivity.installTestLiveSource(()->new androidx.media3.datasource.DataSource(){
            private androidx.media3.datasource.ByteArrayDataSource delegate;
            public void addTransferListener(androidx.media3.datasource.TransferListener listener){}
            public long open(androidx.media3.datasource.DataSpec spec)throws IOException{
                String path=spec.uri.getPath();
                if(path!=null&&path.endsWith("broken.ts"))throw new IOException("Synthetic broken stream");
                delegate=new androidx.media3.datasource.ByteArrayDataSource(path!=null&&path.endsWith("720.ts")?hd:sd);
                return delegate.open(spec);
            }
            public int read(byte[] buffer,int offset,int length)throws IOException{return delegate==null?-1:delegate.read(buffer,offset,length);}
            public android.net.Uri getUri(){return delegate==null?null:delegate.getUri();}
            public void close()throws IOException{if(delegate!=null){delegate.close();delegate=null;}}
        });
        NativePlayerActivity screen=null;
        try{
            screen=(NativePlayerActivity)instrumentation.startActivitySync(new Intent(target,NativePlayerActivity.class)
              .putExtra("title","Canal sintético").putExtra("url","https://fixture.invalid/live/360.ts").putExtra("live",true).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            final NativePlayerActivity activity=screen;
            assertTrue("Actual initial 360p frame",awaitQuality(instrumentation,activity,360,null));
            androidx.test.uiautomator.UiDevice ui=androidx.test.uiautomator.UiDevice.getInstance(instrumentation);
            instrumentation.runOnMainSync(()->{View quality=findByDescription(activity.getWindow().getDecorView(),"Qualidade");assertNotNull(quality);quality.performClick();});
            androidx.test.uiautomator.UiObject2 highButton=ui.wait(androidx.test.uiautomator.Until.findObject(androidx.test.uiautomator.By.text("HD · lista")),5000);
            assertNotNull(highButton);
            activateQualityRow(instrumentation,activity,"HD · lista",NativeStartupIntro.television(activity));
            awaitLiveGrant(grants,72);
            assertTrue("Commit only after new 720p frame",awaitQuality(instrumentation,activity,720,"72"));
            int epgBefore=program.get();
            instrumentation.runOnMainSync(()->findByDescription(activity.getWindow().getDecorView(),"Qualidade").performClick());
            androidx.test.uiautomator.UiObject2 failButton=ui.wait(androidx.test.uiautomator.Until.findObject(androidx.test.uiautomator.By.text("FHD · lista")),5000);
            assertNotNull(failButton);
            activateQualityRow(instrumentation,activity,"FHD · lista",NativeStartupIntro.television(activity));
            awaitLiveGrant(grants,73);
            assertTrue("Previously decoded 720p source restored after failed candidate",awaitQuality(instrumentation,activity,720,"72"));
            assertEquals(java.util.Arrays.asList(72,73),new java.util.ArrayList<>(grants));
            assertEquals(epgBefore,program.get());
        }finally{
            if(screen!=null){final NativePlayerActivity closing=screen;instrumentation.runOnMainSync(closing::finish);instrumentation.waitForIdleSync();}
            NativePlayerActivity.installTestLiveSource(null);
        }
    }
    @Test public void actualLiveEofRevalidatesLegacy404WithoutReusingSeq() throws Exception {
        Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();
        Context target=instrumentation.getTargetContext();
        final String token="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",old="0123456789abcdef0123456789abcdef",next="11111111111111111111111111111111";
        byte[] video;
        try(InputStream in=instrumentation.getContext().getAssets().open("wv-live-test/fixture.ts");ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1)out.write(b,0,n);video=out.toByteArray();
        }
        assertTrue(video.length>0);
        java.util.concurrent.atomic.AtomicInteger grants=new java.util.concurrent.atomic.AtomicInteger(),checks=new java.util.concurrent.atomic.AtomicInteger();
        NativeApi fake=new NativeApi((path,body,bearer)->{
            if(path.equals("/api/device/catalog/play")){
                grants.incrementAndGet();assertEquals(token,body.optString("token"));assertEquals(old,body.optString("version"));assertEquals(17,body.optInt("seq"));
                // Production before the backend hotfix reports 404, not 409,
                // when the revision was replaced between opening and recovery.
                throw new NativeApi.ApiError(404,"","","Conteúdo não encontrado",0);
            }
            if(path.equals("/api/device/status")){
                checks.incrementAndGet();assertEquals(token,body.optString("token"));assertFalse(body.optBoolean("home_warmup",true));
                return NativeApi.json("status","active","catalog_v3",true,"revision",next,"catalog_mode","m3u","playlist_id","fixture-list","code","EOFTEST001","expires",4102444800L);
            }
            if(path.equals("/api/device/player-presence"))return NativeApi.json("ok",true);
            if(path.endsWith("/catalog/epg"))return NativeApi.json("programs",new org.json.JSONArray());
            if(path.contains("profile-cloud"))return NativeApi.json("records",new org.json.JSONArray());
            return new org.json.JSONObject();
        });
        NativeApi.Session session=new NativeApi.Session(token,NativeApi.json("status","active","catalog_v3",true,"revision",old,"catalog_mode","m3u","playlist_id","fixture-list","code","EOFTEST001","expires",4102444800L));
        org.json.JSONObject station=NativeApi.json("kind","live","seq",17,"name","Canal sintético EOF","category","TV","media_format","ts");
        new NativePlaybackPrefs(target,"EOFTEST001","principal").set("liveEngine","exo");
        NativeLiveSession.install(fake,session,new org.json.JSONArray().put(station),0);
        NativePlayerActivity.installTestLiveSource(()->new androidx.media3.datasource.ByteArrayDataSource(video));
        NativePlayerActivity screen=null;
        try{
            screen=(NativePlayerActivity)instrumentation.startActivitySync(new Intent(target,NativePlayerActivity.class)
                .putExtra("title","Canal sintético EOF").putExtra("url","https://fixture.invalid/live/fixture.ts").putExtra("live",true).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            final NativePlayerActivity actual=screen;final boolean[] decoded={false};
            long until=SystemClock.elapsedRealtime()+35000;
            while(SystemClock.elapsedRealtime()<until&&checks.get()==0){
                instrumentation.runOnMainSync(()->{PlayerView p=findPlayer(actual.getWindow().getDecorView());Player x=p==null?null:p.getPlayer();if(x!=null&&x.getVideoSize().width>0&&x.isPlaying())decoded[0]=true;});
                SystemClock.sleep(80);
            }
            assertTrue("Finite local TS really decoded before ending",decoded[0]);
            androidx.test.uiautomator.UiDevice ui=androidx.test.uiautomator.UiDevice.getInstance(instrumentation);
            assertTrue("Stale list diagnosed from API, not a false missing station",ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.textContains("A lista mudou")),10000));
            assertEquals("Only one old-reference grant",1,grants.get());
            assertEquals("One authorized status lookup",1,checks.get());
            androidx.test.uiautomator.UiObject2 retry=ui.findObject(androidx.test.uiautomator.By.text("Tentar novamente"));if(retry!=null)retry.click();
            SystemClock.sleep(1200);assertEquals("Must not silently use old seq with new revision",1,grants.get());
        }finally{
            if(screen!=null){final NativePlayerActivity closing=screen;instrumentation.runOnMainSync(closing::finish);instrumentation.waitForIdleSync();}
            NativePlayerActivity.installTestLiveSource(null);
        }
    }
    private static boolean checkpointFor(java.util.Queue<String> received,int seq){
        for(String item:received)if(item.startsWith(seq+":"))return true;
        return false;
    }
    @Test public void episodeSideActionsSeekAuthorizeAndCheckpointActualEpisode() throws Exception {
        Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();
        Context target=instrumentation.getTargetContext();
        File fixture=new File(target.getCacheDir(),"wv-player-fixture.mp4");
        try(InputStream in=instrumentation.getContext().getAssets().open("wv-player-fixture.mp4");
                OutputStream out=new FileOutputStream(fixture)){
            byte[] bytes=new byte[4096];int n;while((n=in.read(bytes))!=-1)out.write(bytes,0,n);
        }
        final String token="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",revision="0123456789abcdef0123456789abcdef";
        final org.json.JSONObject first=NativeApi.json("kind","episode","seq",41,"category","Anime fixture",
            "name","Episódio fixture 1","season",1,"episode",2,"intro_start_ms",0,"intro_end_ms",8000);
        final org.json.JSONObject second=NativeApi.json("kind","episode","seq",42,"category","Anime fixture",
            "name","Episódio fixture 2","season",2,"episode",1);
        final java.util.concurrent.atomic.AtomicInteger grants=new java.util.concurrent.atomic.AtomicInteger();
        final java.util.concurrent.atomic.AtomicReference<Throwable> contract=new java.util.concurrent.atomic.AtomicReference<>();
        NativeApi api=new NativeApi((path,body,bearer)->{
            try{
                if(path.equals("/api/device/catalog/episodes")){
                    assertEquals(token,body.optString("token"));
                    assertEquals(revision,body.optString("version"));
                    assertEquals(41,body.optInt("seq"));
                    return NativeApi.json("episodes",new org.json.JSONArray().put(second).put(first));
                }
                if(path.equals("/api/device/catalog/play")){
                    assertEquals(token,body.optString("token"));
                    assertEquals(revision,body.optString("version"));
                    assertEquals(42,body.optInt("seq"));
                    // First denied grant must leave the currently playing
                    // episode intact; second selection is authorized.
                    if(grants.incrementAndGet()==1)throw new NativeApi.ApiError(403,"blocked");
                    return NativeApi.json("url","https://fixture.invalid/authorized-episode.mp4");
                }
                if(path.contains("profile-cloud"))return NativeApi.json("account","fedcba9876543210fedcba9876543210","records",new org.json.JSONArray());
                if(path.endsWith("/player-presence"))return NativeApi.json("ok",true);
                if(path.endsWith("/catalog/vod-variants"))return NativeApi.json("vod_groups",false);
                throw new AssertionError("Unexpected fixture route "+path);
            }catch(NativeApi.ApiError rejected){throw rejected;}
            catch(Throwable invalid){contract.set(invalid);throw new IOException(invalid);}
        });
        NativeApi.Session session=new NativeApi.Session(token,NativeApi.json("status","active","catalog_v3",true,
            "revision",revision,"catalog_mode","m3u","code","CTSEPISODE1","expires",4102444800L));
        NativeLiveSession.install(api,session,new org.json.JSONArray().put(first),0,"fixture-profile");
        NativePlaybackPrefs prefs=new NativePlaybackPrefs(target,"CTSEPISODE1","fixture-profile");
        prefs.setEnabled("marathon",false);
        final java.util.concurrent.ConcurrentLinkedQueue<String> received=new java.util.concurrent.ConcurrentLinkedQueue<>();
        final java.util.concurrent.atomic.AtomicLong lastSequence=new java.util.concurrent.atomic.AtomicLong();
        android.os.ResultReceiver receipt=new android.os.ResultReceiver(new android.os.Handler(android.os.Looper.getMainLooper())){
            @Override protected void onReceiveResult(int code,android.os.Bundle data){
                try{
                    long sequence=data.getLong("progress_sequence");
                    assertTrue(sequence>lastSequence.getAndSet(sequence));
                    org.json.JSONObject item=new org.json.JSONObject(data.getString("playing_item"));
                    assertFalse(item.has("url"));assertFalse(item.has("token"));
                    received.add(item.optInt("seq")+":"+data.getLong("position_ms"));
                }catch(Throwable invalid){contract.set(invalid);}
            }
        };
        NativePlayerActivity activity=null;NativePlayerActivity.installTestMedia(true);
        try{
            activity=(NativePlayerActivity)instrumentation.startActivitySync(new Intent(target,NativePlayerActivity.class)
                .putExtra("title","Episódio fixture 1").putExtra("live",false)
                .putExtra("progress_receiver",receipt).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            final NativePlayerActivity screen=activity;
            androidx.test.uiautomator.UiDevice ui=androidx.test.uiautomator.UiDevice.getInstance(instrumentation);
            assertTrue("Contextual intro action must be visible on a decoded marked episode",
                ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.desc("Pular abertura")),18000));
            instrumentation.runOnMainSync(()->{
                Player player=findPlayer(screen.getWindow().getDecorView()).getPlayer();
                player.pause();player.seekTo(1000);
            });
            long introDeadline=SystemClock.elapsedRealtime()+8000;
            boolean openingReady=false;
            while(SystemClock.elapsedRealtime()<introDeadline){
                final boolean[] ready={false};
                instrumentation.runOnMainSync(()->{
                    Player player=findPlayer(screen.getWindow().getDecorView()).getPlayer();
                    View opening=findByDescription(screen.getWindow().getDecorView(),"Pular abertura");
                    ready[0]=player.getPlaybackState()==Player.STATE_READY&&opening.isShown();
                });
                if(ready[0]){openingReady=true;break;}
                SystemClock.sleep(100);
            }
            assertTrue(openingReady);
            instrumentation.runOnMainSync(()->{
                Player player=findPlayer(screen.getWindow().getDecorView()).getPlayer();
                assertFalse(findByDescription(screen.getWindow().getDecorView(),"Próximo episódio").isShown());
                View opening=findByDescription(screen.getWindow().getDecorView(),"Pular abertura");
                assertTrue(opening.isShown());assertTrue(opening.performClick());
                assertTrue("Real Media3 seek must advance to the opening end",player.getCurrentPosition()>=7900);
                player.seekTo(player.getDuration()-500);
            });
            assertTrue("Near the actual ending, a contextual next action appears",
                ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.desc("Próximo episódio")),10000));
            instrumentation.runOnMainSync(()->findByDescription(screen.getWindow().getDecorView(),"Próximo episódio").performClick());
            long until=SystemClock.elapsedRealtime()+8000;
            while(SystemClock.elapsedRealtime()<until&&grants.get()<1)SystemClock.sleep(100);
            assertEquals(1,grants.get());
            assertEquals(41,NativeLiveSession.get().current().optInt("seq"));
            assertTrue("Rejected next action returns without changing title",
                ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.desc("Próximo episódio")),8000));
            instrumentation.runOnMainSync(()->findByDescription(screen.getWindow().getDecorView(),"Próximo episódio").performClick());
            until=SystemClock.elapsedRealtime()+16000;
            boolean started=false;
            while(SystemClock.elapsedRealtime()<until){
                final boolean[] ready={false};
                instrumentation.runOnMainSync(()->{
                    Player player=findPlayer(screen.getWindow().getDecorView()).getPlayer();
                    ready[0]=NativeLiveSession.get().current().optInt("seq")==42
                        &&player!=null&&player.getPlaybackState()==Player.STATE_READY;
                });
                if(ready[0]){started=true;break;}
                SystemClock.sleep(100);
            }
            assertTrue("Next season begins actual playback of the authorized fixture",started);
            assertEquals(2,grants.get());
            instrumentation.runOnMainSync(()->{
                Player player=findPlayer(screen.getWindow().getDecorView()).getPlayer();
                player.seekTo(6000);
                player.pause();
            });
            until=SystemClock.elapsedRealtime()+5000;
            while(SystemClock.elapsedRealtime()<until&&!checkpointFor(received,42))SystemClock.sleep(80);
            assertTrue("Old episode retains its own checkpoint",checkpointFor(received,41));
            assertTrue("New episode checkpoints carry the new identity",checkpointFor(received,42));
            assertNull("No unexpected API or checkpoint contract error",contract.get());
        }finally{
            if(activity!=null){final NativePlayerActivity screen=activity;instrumentation.runOnMainSync(screen::finish);instrumentation.waitForIdleSync();}
            NativePlayerActivity.installTestMedia(false);NativeLiveSession.clear(NativeLiveSession.get());fixture.delete();
        }
    }

    @Test public void realVodVariantAuthorizationCommitsAndRollsBackAtSamePausedPosition() throws Exception {
        Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();Context target=instrumentation.getTargetContext();
        byte[] fixture;
        try(InputStream in=instrumentation.getContext().getAssets().open("wv-vod-tracks-fixture.mp4");ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] bytes=new byte[4096];int n;while((n=in.read(bytes))!=-1)out.write(bytes,0,n);fixture=out.toByteArray();
        }
        final byte[] englishOnly=englishOnlySyntheticMp4(fixture);
        String revision="0123456789abcdef0123456789abcdef";
        String work="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        JSONObject first=NativeApi.json("kind","movie","seq",91,"name","Fixture original","work_key",work,
            "variant_quality","HD","variant_audio","original","variant_subtitles","legendado","variants_count",3,"_wv_grouped",true,"alignment","unknown");
        JSONObject second=NativeApi.json("kind","movie","seq",92,"name","Fixture alternativa","work_key",work,
            "variant_quality","FHD","variant_audio","dub","variants_count",3,"_wv_grouped",true,"alignment","unknown");
        JSONObject broken=NativeApi.json("kind","movie","seq",93,"name","Fixture inválida","work_key",work,
            "variant_quality","4K","variants_count",3,"_wv_grouped",true,"alignment","unknown");
        JSONArray items=new JSONArray().put(first).put(second).put(broken);
        java.util.List<Integer> grants=java.util.Collections.synchronizedList(new java.util.ArrayList<>());
        java.util.concurrent.atomic.AtomicInteger discoveries=new java.util.concurrent.atomic.AtomicInteger();
        NativeApi fake=new NativeApi((path,body,bearer)->{
            if(path.endsWith("/catalog/vod-variants")){
                discoveries.incrementAndGet();assertEquals(revision,body.optString("version"));
                int seq=body.optInt("seq");
                JSONObject anchor=seq==91?first:seq==92?second:broken;
                return NativeApi.json("version",revision,"vod_groups",true,"work_key",work,"anchor",anchor,"items",items,"next",JSONObject.NULL);
            }
            if(path.endsWith("/catalog/play")){
                int seq=body.optInt("seq");grants.add(seq);
                return NativeApi.json("url","https://fixture.invalid/vod/"+seq+".mp4");
            }
            if(path.endsWith("/player-presence"))return NativeApi.json("ok",true);
            if(path.contains("profile-cloud"))return NativeApi.json("records",new JSONArray());
            return new JSONObject();
        });
        NativeApi.Session session=new NativeApi.Session("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
            NativeApi.json("status","active","catalog_v3",true,"revision",revision,"catalog_mode","m3u","code","VODTEST223","expires",4102444800L));
        JSONObject raw=new JSONObject(first.toString());raw.remove("work_key");raw.remove("_wv_grouped");raw.remove("variants_count");
        NativeLiveSession.install(fake,session,new JSONArray().put(raw),0);
        NativePlayerActivity.installTestVodSource(()->new androidx.media3.datasource.DataSource(){
            private androidx.media3.datasource.ByteArrayDataSource delegate;
            public void addTransferListener(androidx.media3.datasource.TransferListener listener){}
            public long open(androidx.media3.datasource.DataSpec spec)throws IOException{
                String path=spec.uri.getPath();
                if(path!=null&&path.endsWith("/93.mp4"))throw new IOException("Synthetic broken source");
                delegate=new androidx.media3.datasource.ByteArrayDataSource(path!=null&&path.endsWith("/91.mp4")?englishOnly:fixture);
                return delegate.open(spec);
            }
            public int read(byte[] buffer,int offset,int length)throws IOException{return delegate==null?-1:delegate.read(buffer,offset,length);}
            public android.net.Uri getUri(){return delegate==null?null:delegate.getUri();}
            public void close()throws IOException{if(delegate!=null){delegate.close();delegate=null;}}
        });
        NativePlayerActivity created=null;
        try{
            created=(NativePlayerActivity)instrumentation.startActivitySync(new Intent(target,NativePlayerActivity.class)
              .putExtra("title","Fixture original").putExtra("url","https://fixture.invalid/vod/91.mp4").putExtra("live",false).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            final NativePlayerActivity activity=created;
            assertTrue("Decode initial VOD",waitPlayer(instrumentation,18000,()->{
                PlayerView view=findPlayer(activity.getWindow().getDecorView());Player player=view==null?null:view.getPlayer();
                return player!=null&&player.getPlaybackState()==Player.STATE_READY&&player.getDuration()>5000&&hasOnlyEnglishAudio(player);
            }));
            instrumentation.runOnMainSync(()->{
                Player player=findPlayer(activity.getWindow().getDecorView()).getPlayer();
                player.pause();player.seekTo(4000);
            });
            assertTrue("Initial paused seek",waitPlayer(instrumentation,8000,()->{
                Player player=findPlayer(activity.getWindow().getDecorView()).getPlayer();
                return player.getPlaybackState()==Player.STATE_READY&&!player.getPlayWhenReady()&&Math.abs(player.getCurrentPosition()-4000)<1000;
            }));
            assertTrue("Raw current item prefetches metadata before opening any menu",waitPlayer(instrumentation,8000,()->discoveries.get()>0));
            instrumentation.runOnMainSync(()->findByDescription(activity.getWindow().getDecorView(),"Qualidade").performClick());
            variantClick(instrumentation,activity,"Qualidade: 180p");
            assertTrue("Actual video track override and unchanged paused position",waitPlayer(instrumentation,8000,()->{
                Player p=findPlayer(activity.getWindow().getDecorView()).getPlayer();
                for(androidx.media3.common.TrackSelectionOverride o:p.getTrackSelectionParameters().overrides.values())
                    if(o.getType()==androidx.media3.common.C.TRACK_TYPE_VIDEO)
                        return !p.getPlayWhenReady()&&Math.abs(p.getCurrentPosition()-4000)<1000;
                return false;
            }));
            instrumentation.runOnMainSync(()->findByDescription(activity.getWindow().getDecorView(),"Qualidade").performClick());
            variantClick(instrumentation,activity,"Qualidade: Automática");
            assertTrue("Automatic quality removes specific rendition override",waitPlayer(instrumentation,8000,()->{
                Player p=findPlayer(activity.getWindow().getDecorView()).getPlayer();
                for(androidx.media3.common.TrackSelectionOverride o:p.getTrackSelectionParameters().overrides.values())
                    if(o.getType()==androidx.media3.common.C.TRACK_TYPE_VIDEO)return false;
                return true;
            }));
            assertEquals("Reopening quality reuses metadata cache",1,discoveries.get());
            AtomicReference<View> opened=new AtomicReference<>(), focused=new AtomicReference<>();
            instrumentation.runOnMainSync(()->{
                View controls=findByDescription(activity.getWindow().getDecorView(),"Áudios e legendas");assertNotNull(controls);controls.performClick();
                opened.set(activity.trackDialogDecorForTest());
            });
            assertTrue("Initially focused actual audio row",waitPlayer(instrumentation,5000,()->{
                View f=activity.getCurrentFocus();
                if(f==null||!String.valueOf(f.getContentDescription()).startsWith("Áudio:"))return false;
                focused.set(f);return true;
            }));
            assertTrue("Verified group fetches dubbed version inline, without replacing modal or inventing a Portuguese track",
                waitPlayer(instrumentation,10000,()->{
                    View modal=activity.trackDialogDecorForTest();
                    return modal==opened.get()&&trackRow(modal,"Áudio: Inglês")!=null&&trackRow(modal,"Áudio: Português")==null
                        &&trackRow(modal,"Versão: Dublada · FHD")!=null
                        &&trackRow(modal,"Versão: 4K · Idioma não informado")!=null
                        &&trackRow(modal,"Versão atual:")!=null&&activity.getCurrentFocus()==focused.get();
                }));
            variantClick(instrumentation,activity,"Versão: Dublada · FHD");
            variantClick(instrumentation,activity,"Versão: Tentar posição atual");
            assertTrue("New actual VOD source committed only after decode, position and pause retained",awaitVodVariant(instrumentation,activity,92,4000));
            instrumentation.runOnMainSync(()->findByDescription(activity.getWindow().getDecorView(),"Qualidade").performClick());
            variantClick(instrumentation,activity,"Versão: 4K");
            variantClick(instrumentation,activity,"Versão: Tentar posição atual");
            assertTrue("Broken variant actually authorized",waitPlayer(instrumentation,8000,()->grants.contains(93)));
            assertTrue("Previous source newly authorized and decoded after failure",waitPlayer(instrumentation,35000,()->grants.size()>=3)
                &&awaitVodVariant(instrumentation,activity,92,4000));
            assertEquals(java.util.Arrays.asList(92,93,92),new java.util.ArrayList<>(grants));
        }finally{
            if(created!=null){final NativePlayerActivity closing=created;instrumentation.runOnMainSync(closing::finish);instrumentation.waitForIdleSync();}
            NativePlayerActivity.installTestVodSource(null);NativeLiveSession.clear(NativeLiveSession.get());
        }
    }
    /** Fixture-only ISO-BMFF edit: hide non-English audio and text trak atoms using
     * same-size free atoms; offsets, actual media bytes and video timing stay intact. */
    private static byte[] englishOnlySyntheticMp4(byte[] source){
        byte[] result=source.clone();java.nio.ByteBuffer b=java.nio.ByteBuffer.wrap(result);
        int moov=mp4Child(b,0,result.length,"moov");
        assertTrue("Synthetic fixture moov",moov>=0);
        int end=moov+b.getInt(moov),audio=0,video=0,masked=0;
        for(int at=moov+8;at+8<=end;){
            int size=b.getInt(at);assertTrue("Fixture atom size",size>=8&&size<=end-at);
            if(mp4Type(b,at).equals("trak")){
                int mdia=mp4Child(b,at+8,at+size,"mdia");
                assertTrue(mdia>=0);
                int mediaEnd=mdia+b.getInt(mdia),hdlr=mp4Child(b,mdia+8,mediaEnd,"hdlr");
                int mdhd=mp4Child(b,mdia+8,mediaEnd,"mdhd");assertTrue(hdlr>=0&&mdhd>=0);
                String handler=mp4Fourcc(b,hdlr+16);
                int language=b.getShort(mdhd+(b.get(mdhd+8)==1?40:28))&0xffff;
                int english=(('e'-96)<<10)|(('n'-96)<<5)|('g'-96);
                if("vide".equals(handler))video++;
                else if("soun".equals(handler)&&language==english)audio++;
                else {b.putInt(at+4,0x66726565);masked++;}
            }
            at+=size;
        }
        assertEquals("Exactly one English audio track retained",1,audio);
        assertEquals("Exactly one video retained",1,video);
        assertTrue("Other actual tracks removed from the fixture only",masked>0);
        return result;
    }
    private static int mp4Child(java.nio.ByteBuffer b,int start,int end,String type){
        for(int at=start;at+8<=end;){int size=b.getInt(at);if(size<8||size>end-at)return -1;
            if(type.equals(mp4Type(b,at)))return at;at+=size;}return -1;
    }
    private static String mp4Type(java.nio.ByteBuffer b,int at){return mp4Fourcc(b,at+4);}
    private static String mp4Fourcc(java.nio.ByteBuffer b,int at){
        char[] c=new char[4];for(int i=0;i<4;i++)c[i]=(char)(b.get(at+i)&255);return new String(c);
    }
    private static boolean hasOnlyEnglishAudio(Player player){
        int audio=0,text=0;boolean english=false;
        for(androidx.media3.common.Tracks.Group group:player.getCurrentTracks().getGroups()){
            if(group.getType()==androidx.media3.common.C.TRACK_TYPE_TEXT)text+=group.length;
            if(group.getType()==androidx.media3.common.C.TRACK_TYPE_AUDIO){
                audio+=group.length;
                for(int i=0;i<group.length;i++)english|="en".equals(NativeTrackLabels.preferenceLanguage(group.getTrackFormat(i).language));
            }
        }
        return audio==1&&text==0&&english;
    }
    private void variantClick(Instrumentation instrumentation,NativePlayerActivity activity,String prefix){
        assertTrue("Actual visible VOD variant control: "+prefix,waitPlayer(instrumentation,10000,()->{
            View modal=activity.trackDialogDecorForTest(), row=trackRow(modal,prefix);
            if(modal==null||row==null||!row.isShown()||!row.isEnabled()||row.getWidth()<=0||row.getHeight()<=0)return false;
            android.graphics.Rect visible=new android.graphics.Rect();
            if(!row.getGlobalVisibleRect(visible)||visible.height()<row.getHeight()-2){activity.revealTrackRow(row);return false;}
            return row.performAccessibilityAction(android.view.accessibility.AccessibilityNodeInfo.ACTION_CLICK,null);
        }));
    }
    private boolean awaitVodVariant(Instrumentation instrumentation,NativePlayerActivity activity,int seq,long position)throws Exception {
        java.lang.reflect.Field pending=NativePlayerActivity.class.getDeclaredField("variantChange");pending.setAccessible(true);
        return waitPlayer(instrumentation,25000,()->{
            PlayerView view=findPlayer(activity.getWindow().getDecorView());Player player=view==null?null:view.getPlayer();
            NativeLiveSession.Holder holder=NativeLiveSession.get();
            return player!=null&&holder!=null&&holder.current().optInt("seq")==seq&&pending.get(activity)==null
                &&player.getPlaybackState()==Player.STATE_READY&&!player.getPlayWhenReady()
                &&Math.abs(player.getCurrentPosition()-position)<=2000L&&player.getVideoSize().height>0;
        });
    }
    @Test public void vodGatewayFailureOffersOnlyActualAuthorizedAlternateAfterFreshRetry() throws Exception {
        Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();Context target=instrumentation.getTargetContext();
        byte[] fixture;
        try(InputStream in=instrumentation.getContext().getAssets().open("wv-vod-tracks-fixture.mp4");ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] bytes=new byte[4096];int n;while((n=in.read(bytes))!=-1)out.write(bytes,0,n);fixture=out.toByteArray();
        }
        String revision="gateway-fixture-revision",work="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        JSONObject unavailable=NativeApi.json("kind","movie","seq",95,"name","Fixture 4K HDR","variant_quality","4K",
            "work_key",work,"variants_count",2,"_wv_grouped",true);
        JSONObject alternate=NativeApi.json("kind","movie","seq",96,"name","Fixture alternativa","work_key",work);
        java.util.List<Integer> grants=java.util.Collections.synchronizedList(new java.util.ArrayList<>());
        NativeApi fake=new NativeApi((path,body,bearer)->{
            if(path.endsWith("/catalog/vod-variants")){
                assertEquals(revision,body.optString("version"));
                return NativeApi.json("vod_groups",true,"version",revision,"work_key",work,"anchor",body.optInt("seq")==95?unavailable:alternate,
                    "items",new JSONArray().put(unavailable).put(alternate),"next",JSONObject.NULL);
            }
            if(path.endsWith("/catalog/play")){
                assertEquals(revision,body.optString("version"));
                int seq=body.optInt("seq");grants.add(seq);
                return NativeApi.json("url","https://fixture.invalid/recovery/"+seq+".mp4");
            }
            if(path.endsWith("/player-presence"))return NativeApi.json("ok",true);
            if(path.contains("profile-cloud"))return NativeApi.json("records",new JSONArray());
            return new JSONObject();
        });
        NativeApi.Session session=new NativeApi.Session("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
            NativeApi.json("status","active","catalog_v3",true,"revision",revision,"catalog_mode","m3u","code","VODERR226","expires",4102444800L));
        NativeLiveSession.install(fake,session,new JSONArray().put(unavailable),0);
        NativePlayerActivity.installTestVodSource(()->new androidx.media3.datasource.DataSource(){
            private androidx.media3.datasource.ByteArrayDataSource delegate;
            public void addTransferListener(androidx.media3.datasource.TransferListener listener){}
            public long open(androidx.media3.datasource.DataSpec spec)throws IOException{
                String path=spec.uri.getPath();
                if(path!=null&&path.endsWith("/95.mp4"))
                    throw new androidx.media3.datasource.HttpDataSource.InvalidResponseCodeException(502,"Synthetic gateway",null,
                        java.util.Collections.emptyMap(),spec,new byte[0]);
                delegate=new androidx.media3.datasource.ByteArrayDataSource(fixture);return delegate.open(spec);
            }
            public int read(byte[] buffer,int offset,int length)throws IOException{return delegate==null?-1:delegate.read(buffer,offset,length);}
            public android.net.Uri getUri(){return delegate==null?null:delegate.getUri();}
            public void close()throws IOException{if(delegate!=null){delegate.close();delegate=null;}}
        });
        NativePlayerActivity created=null;
        try{
            created=(NativePlayerActivity)instrumentation.startActivitySync(new Intent(target,NativePlayerActivity.class)
              .putExtra("title","Fixture 4K HDR").putExtra("url","https://fixture.invalid/recovery/95.mp4").putExtra("live",false).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            final NativePlayerActivity activity=created;
            assertTrue("After one fresh grant of same source, actual authorized alternative becomes visible",
                waitPlayer(instrumentation,45000,()->{
                    View action=findByDescription(activity.getWindow().getDecorView(),"Ver outras fontes");
                    return action!=null&&action.isShown()&&grants.equals(java.util.Arrays.asList(95));
                }));
            assertEquals(95,NativeLiveSession.get().current().optInt("seq"));
            instrumentation.runOnMainSync(()->{
                View action=findByDescription(activity.getWindow().getDecorView(),"Ver outras fontes");assertNotNull(action);action.performClick();
            });
            variantClick(instrumentation,activity,"Versão: Outra fonte · Resolução não informada");
            assertTrue("Failed source has no verified aligned position",waitPlayer(instrumentation,5000,()->
                trackRow(activity.trackDialogDecorForTest(),"Versão: Tentar posição atual")==null&&
                trackRow(activity.trackDialogDecorForTest(),"Versão: Do início")!=null));
            variantClick(instrumentation,activity,"Versão: Do início");
            java.lang.reflect.Field pending=NativePlayerActivity.class.getDeclaredField("variantChange");pending.setAccessible(true);
            assertTrue("Explicit authorized alternate decodes, commits and starts at beginning",
                waitPlayer(instrumentation,25000,()->{
                    PlayerView v=findPlayer(activity.getWindow().getDecorView());Player player=v==null?null:v.getPlayer();
                    NativeLiveSession.Holder holder=NativeLiveSession.get();
                    return player!=null&&holder!=null&&holder.current().optInt("seq")==96&&pending.get(activity)==null
                        &&player.getPlaybackState()==Player.STATE_READY&&player.getVideoSize().height>0&&player.getCurrentPosition()<5000;
                }));
            assertEquals(java.util.Arrays.asList(95,96),new java.util.ArrayList<>(grants));
        }finally{
            if(created!=null){final NativePlayerActivity closing=created;instrumentation.runOnMainSync(closing::finish);instrumentation.waitForIdleSync();}
            NativePlayerActivity.installTestVodSource(null);NativeLiveSession.clear(NativeLiveSession.get());
        }
    }
}
