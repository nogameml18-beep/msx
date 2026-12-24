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
            // Capture only the synthetic geometric fixture and native controls.
            try(InputStream shell=new android.os.ParcelFileDescriptor.AutoCloseInputStream(instrumentation.getUiAutomation().executeShellCommand("screencap -p /data/local/tmp/wv-native-ui-player.png"))){
                byte[] buffer=new byte[1024];while(shell.read(buffer)!=-1){}
            }
        }finally{
            if(activity!=null){final NativePlayerActivity closing=activity;instrumentation.runOnMainSync(closing::finish);instrumentation.waitForIdleSync();}
            NativePlayerActivity.installTestMedia(false);fixture.delete();
        }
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
            assertTrue(ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.text("HD265")),5000));
            assertTrue(ui.wait(androidx.test.uiautomator.Until.hasObject(androidx.test.uiautomator.By.text("HD2")),8000));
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
}
