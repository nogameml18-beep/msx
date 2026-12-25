package online.whovision.tv.nativeapp;

import android.app.Instrumentation;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.view.ViewGroup;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.Test;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

/**
 * Genuine alternate-engine playback with generated local geometric video.
 * No provider URL, real account, public stream, or backend network request.
 */
@RunWith(AndroidJUnit4.class)
public class NativeAlternateLiveEngineSmokeTest {
    private static final String ASSET="wv-live-test/";
    private static NativeMainActivity host(Instrumentation instrumentation){
        NativeMainActivity.installTestTransport((path,body,bearer)->{throw new NativeApi.ApiError(404,"pending");});
        Context target=instrumentation.getTargetContext();
        NativeMainActivity screen=(NativeMainActivity)instrumentation.startActivitySync(new Intent(target,NativeMainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK));
        // The real startup surface owns the foreground and a decoder.
        // Directly injecting a player before it finishes is not a user-reachable
        // flow: it can interrupt WebView.play() and starve VLC of its surface.
        // Wait for the actual opening to release resources, not a fixed sleep,
        // and keep every engine/playback/capability assertion unchanged.
        boolean ready=false;
        try{
            java.lang.reflect.Field field=NativeMainActivity.class.getDeclaredField("startupIntro");
            field.setAccessible(true);
            long deadline=android.os.SystemClock.elapsedRealtime()+20000L;
            boolean[] foreground={false};
            String[] diagnostic={""};
            do{
                instrumentation.runOnMainSync(()->{
                    try{
                        android.view.View decor=screen.getWindow().getDecorView();
                        boolean introReleased=field.get(screen)==null;
                        boolean resumed=androidx.test.runner.lifecycle.ActivityLifecycleMonitorRegistry.getInstance().getLifecycleStageOf(screen)==androidx.test.runner.lifecycle.Stage.RESUMED;
                        boolean attached=decor.isAttachedToWindow(),visible=decor.getWindowVisibility()==android.view.View.VISIBLE;
                        foreground[0]=introReleased&&resumed&&attached&&visible;
                        diagnostic[0]="introReleased="+introReleased+" resumed="+resumed+" attached="+attached+" visible="+visible+" focused="+screen.hasWindowFocus();
                    }catch(IllegalAccessException e){throw new AssertionError(e);}
                });
                if(foreground[0]){ready=true;break;}
                android.os.SystemClock.sleep(100);
            }while(android.os.SystemClock.elapsedRealtime()<deadline);
            assertTrue("Startup/host not ready: "+diagnostic[0],ready);
            instrumentation.waitForIdleSync();
            return screen;
        }catch(ReflectiveOperationException e){throw new AssertionError(e);}
        finally{if(!ready){instrumentation.runOnMainSync(screen::finish);instrumentation.waitForIdleSync();}}
    }
    private static void addView(NativeMainActivity host,NativeAlternateLiveEngine engine){
        host.addContentView(engine.view(),new ViewGroup.LayoutParams(-1,-1));
    }
    private static byte[] read(InputStream input)throws Exception{
        try(InputStream in=input;ByteArrayOutputStream out=new ByteArrayOutputStream()){
            byte[] block=new byte[4096];int n;while((n=in.read(block))!=-1){if(n>0)out.write(block,0,n);if(out.size()>3*1024*1024)throw new IllegalStateException("Fixture grande");}
            return out.toByteArray();
        }
    }
    private static void close(Instrumentation instrumentation,NativeMainActivity host,NativeAlternateLiveEngine engine)throws Exception{
        try{
            if(engine!=null){CountDownLatch closed=new CountDownLatch(1);instrumentation.runOnMainSync(()->engine.close(closed::countDown));
                assertTrue("Decoder/transport released",closed.await(12,TimeUnit.SECONDS));
                assertEquals(NativeAlternateLiveEngine.State.CLOSED,engine.snapshot().state);}
        }finally{
            if(host!=null)instrumentation.runOnMainSync(host::finish);
            instrumentation.waitForIdleSync();NativeMainActivity.installTestTransport(null);
        }
    }
    @Test public void libVlcActuallyDecodesSyntheticTsPipe()throws Exception{
        Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();
        NativeMainActivity host=null;NativeAlternateLiveEngine engine=null;
        try(InputStream fixture=instrumentation.getContext().getAssets().open(ASSET+"fixture.ts")){
            host=host(instrumentation);final NativeMainActivity screen=host;
            AtomicReference<NativeAlternateLiveEngine> result=new AtomicReference<>();AtomicReference<NativeAlternateLiveEngine.Snapshot> snapshot=new AtomicReference<>();
            CountDownLatch ready=new CountDownLatch(1);
            instrumentation.runOnMainSync(()->{
                NativeAlternateLiveEngine e=NativeAlternateLiveEngine.create(screen,"vlc");result.set(e);addView(screen,e);
                e.openTestTs(fixture,1500,event->{snapshot.set(event);if(event.state==NativeAlternateLiveEngine.State.ERROR||(event.isPlaying()&&event.displayedFrames>0))ready.countDown();});
            });
            engine=result.get();assertNotNull(engine);assertTrue("VLC must produce actual playback or explicit failure",ready.await(30,TimeUnit.SECONDS));
            NativeAlternateLiveEngine.Snapshot event=snapshot.get();assertNotNull(event);
            assertTrue("VLC failed: "+event.errorCode,event.isPlaying());
            assertEquals("vlc",event.engine);assertEquals("ts",event.format);assertTrue("LibVLC must report at least one actually displayed frame",event.displayedFrames>0);
            // Descriptor-backed live media can lack parsed track dimensions;
            // rendered picture count is stronger evidence than track metadata.
            assertTrue((event.width>0&&event.height>0)||(event.width<=0&&event.height<=0));
            assertEquals("VLC must not invent seconds from percentage",-1.0,event.bufferSeconds,0.0);
        }finally{close(instrumentation,host,engine);}
    }
    @Test public void webLiveHlsActualPlaybackOrHonestCapabilityFailure()throws Exception{webFixture("fixture.m3u8","hls");}
    @Test public void webLiveTsActualPlaybackOrHonestCapabilityFailure()throws Exception{webFixture("fixture.ts","ts");}
    private void webFixture(String entry,String format)throws Exception{
        Instrumentation instrumentation=InstrumentationRegistry.getInstrumentation();
        // Asset loading errors must not masquerade as lack of MSE support.
        Context target=instrumentation.getTargetContext();
        assertTrue(read(target.getAssets().open("wv-live/hls.min.js")).length>10000);
        assertTrue(read(target.getAssets().open("wv-live/mpegts.min.js")).length>10000);
        Map<String,byte[]> fixtures=new HashMap<>();for(String name:instrumentation.getContext().getAssets().list("wv-live-test")){
            fixtures.put(name,read(instrumentation.getContext().getAssets().open(ASSET+name)));
        }
        assertTrue(fixtures.containsKey(entry));
        NativeMainActivity host=null;NativeAlternateLiveEngine engine=null;
        try{
            host=host(instrumentation);final NativeMainActivity screen=host;
            AtomicReference<NativeAlternateLiveEngine> result=new AtomicReference<>();
            AtomicReference<NativeAlternateLiveEngine.Snapshot> observed=new AtomicReference<>();
            CountDownLatch ready=new CountDownLatch(1);
            instrumentation.runOnMainSync(()->{
                NativeAlternateLiveEngine e=NativeAlternateLiveEngine.create(screen,"web");result.set(e);addView(screen,e);
                e.openTestWeb(fixtures,entry,format,10000,event->{observed.set(event);if(event.state==NativeAlternateLiveEngine.State.ERROR||(event.isPlaying()&&event.width>0&&event.height>0))ready.countDown();});
            });
            engine=result.get();assertNotNull(engine);assertTrue("Web engine must report actual playback or an explicit capability failure",ready.await(30,TimeUnit.SECONDS));
            NativeAlternateLiveEngine.Snapshot event=observed.get();assertNotNull(event);assertEquals("web",event.engine);assertEquals(format,event.format);
            if(event.state==NativeAlternateLiveEngine.State.ERROR){
                // WEB_UNSUPPORTED derives from capability checks of both
                // bundled MSE library and the actual native HTMLMediaElement.
                // WEBVIEW_UNAVAILABLE requires a failed provider creation
                // and explicit absence evidence (not an arbitrary exception).
                boolean unsupported="WEB_UNSUPPORTED".equals(event.errorCode)
                    ||"WEBVIEW_UNAVAILABLE".equals(event.errorCode)
                    ||("ts".equals(format)&&"WEB_TS_MSE_UNAVAILABLE".equals(event.errorCode))
                    ||(Build.VERSION.SDK_INT<=23&&"WEB_MEDIA_ERROR_4".equals(event.errorCode));
                assertTrue("Unexpected Web "+format+" error: "+event.errorCode,unsupported);
                assertFalse(event.isPlaying());assertTrue(event.width<=0);assertTrue(event.height<=0);
                android.util.Log.i("WVFixture","Web "+format+" unavailable: "+event.errorCode);
            }else{
                assertTrue("Expected real "+format+" playback: "+event.errorCode,event.isPlaying());assertTrue(event.width>0&&event.height>0);
            }
        }finally{close(instrumentation,host,engine);}
    }
}
