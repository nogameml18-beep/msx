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
                ref.get().showController();
                int playId=target.getResources().getIdentifier("exo_play_pause","id",target.getPackageName());
                View play=playId==0?null:ref.get().findViewById(playId);
                assertNotNull("Native Media3 play/pause control",play);
                assertTrue("Media3 UI play/pause click",play.performClick());
                assertFalse("Native UI pause",player.get().getPlayWhenReady());
                // Exercise the Activity's real remote handlers explicitly.
                // System routing of global media keys varies by emulator;
                // catalogue D-pad uses separate physical injected key tests.
                assertTrue(screen.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_MEDIA_PLAY)));
                assertTrue(screen.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_MEDIA_PLAY)));
                assertTrue("Remote handler play",player.get().getPlayWhenReady());
                assertTrue(screen.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_MEDIA_PAUSE)));
                assertFalse("Remote handler pause",player.get().getPlayWhenReady());
                ref.get().showController();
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
}
