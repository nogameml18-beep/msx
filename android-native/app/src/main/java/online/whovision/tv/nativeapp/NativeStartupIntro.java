package online.whovision.tv.nativeapp;

import android.app.Activity;
import android.app.UiModeManager;
import android.content.Context;
import android.content.res.Configuration;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.WindowManager;
import android.widget.FrameLayout;
import androidx.media3.common.AudioAttributes;
import androidx.media3.common.C;
import androidx.media3.common.MediaItem;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.DefaultRenderersFactory;
import androidx.media3.ui.AspectRatioFrameLayout;
import androidx.media3.ui.PlayerView;

/** Local opening from the supplied WhoVision animation. Never blocks authentication. */
final class NativeStartupIntro {
    private final Activity activity;
    private final Runnable completed;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final Runnable deadline=this::finish;
    private PlayerView video;
    private ExoPlayer player;
    private boolean firstFrame;
    private boolean fullscreenAdded;
    private long preparedAt;
    private boolean done;
    private int resourceId;
    NativeStartupIntro(Activity activity,Runnable completed){this.activity=activity;this.completed=completed;}
    static boolean television(Activity activity){
        UiModeManager mode=(UiModeManager)activity.getSystemService(Context.UI_MODE_SERVICE);
        return (mode!=null&&mode.getCurrentModeType()==Configuration.UI_MODE_TYPE_TELEVISION)
            ||NativeDisplay.fire(Build.MANUFACTURER,Build.MODEL)
            ||activity.getPackageManager().hasSystemFeature("android.software.leanback");
    }
    static int resourceForLayout(int width,int height,boolean television){
        if(width<=0||height<=0)return television?R.raw.wv_startup_intro:R.raw.wv_startup_intro_portrait;
        // Near-square windows (foldables/tablets) use the authored square
        // composition. Landscape phones use the short horizontal clip;
        // large TV screens use the separate 720p horizontal source.
        float ratio=width/(float)height;
        if(ratio>=0.84f&&ratio<=1.19f)return R.raw.wv_startup_intro_square;
        if(width<height)return R.raw.wv_startup_intro_portrait;
        return television?R.raw.wv_startup_intro:R.raw.wv_startup_intro_short_landscape;
    }
    static int resourceForActivity(Activity activity){
        Configuration config=activity.getResources().getConfiguration();
        int width=config.screenWidthDp,height=config.screenHeightDp;
        if(width<=0||height<=0){
            android.util.DisplayMetrics display=activity.getResources().getDisplayMetrics();
            width=display.widthPixels;height=display.heightPixels;
        }
        return resourceForLayout(width,height,television(activity));
    }
    int resourceId(){return resourceId;}
    @androidx.media3.common.util.UnstableApi
    void show(){
        if(done||activity.isFinishing()){finish();return;}
        try{
            // Keep one Activity window: no second splash, dialog animation,
            // status-bar relayout, or competing surface behind the intro.
            FrameLayout box=new FrameLayout(activity);
            box.setBackgroundColor(0xff000000);
            box.setContentDescription("Abertura WhoVision, toque ou OK para pular");
            box.setFocusable(true);box.setFocusableInTouchMode(true);box.setClickable(true);
            box.setOnClickListener(v->finish());
            box.setOnKeyListener((v,key,event)->{
                if(key==KeyEvent.KEYCODE_DPAD_CENTER||key==KeyEvent.KEYCODE_ENTER||key==KeyEvent.KEYCODE_BUTTON_A){
                    if(event.getAction()==KeyEvent.ACTION_UP)finish();
                    return true;
                }
                return false;
            });
            resourceId=resourceForActivity(activity);
            video=new PlayerView(activity);
            video.setUseController(false);
            video.setFocusable(false);
            video.setImportantForAccessibility(android.view.View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            video.setShutterBackgroundColor(0xff000000);
            // Media3's hardware SurfaceView and aspect-ratio layout own the
            // video geometry; avoid the layout listener resizing VideoView
            // repeatedly while its decoder is preparing.
            video.setResizeMode(resourceId==R.raw.wv_startup_intro_portrait?
                AspectRatioFrameLayout.RESIZE_MODE_ZOOM:AspectRatioFrameLayout.RESIZE_MODE_FIT);
            video.setOnTouchListener((v,event)->{if(event.getAction()==MotionEvent.ACTION_UP)finish();return true;});
            box.addView(video,new FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));
            fullscreenAdded=(activity.getWindow().getAttributes().flags&WindowManager.LayoutParams.FLAG_FULLSCREEN)==0;
            if(fullscreenAdded)activity.getWindow().addFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN);
            activity.setContentView(box);
            box.requestFocus();
            player=new ExoPlayer.Builder(activity,new DefaultRenderersFactory(activity).setEnableDecoderFallback(true)).build();
            video.setPlayer(player);
            player.setAudioAttributes(new AudioAttributes.Builder().setUsage(C.USAGE_MEDIA)
                .setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(),true);
            player.addListener(new Player.Listener(){
                @Override public void onRenderedFirstFrame(){
                    firstFrame=true;
                    android.util.Log.i("WhoVisionStartup","First intro frame ms="+(android.os.SystemClock.elapsedRealtime()-preparedAt));
                }
                @Override public void onPlaybackStateChanged(int state){if(state==Player.STATE_ENDED)finish();}
                @Override public void onPlayerError(PlaybackException error){finish();}
            });
            player.setRepeatMode(Player.REPEAT_MODE_OFF);
            main.postDelayed(deadline,9000L);
            player.setMediaItem(MediaItem.fromUri(Uri.parse("android.resource://"+activity.getPackageName()+"/"+resourceId)));
            preparedAt=android.os.SystemClock.elapsedRealtime();
            player.prepare();
            player.play();
        }catch(RuntimeException e){finish();}
    }
    int position(){return player==null?0:(int)player.getCurrentPosition();}
    boolean isPlaying(){return player!=null&&player.isPlaying();}
    boolean hasFirstFrame(){return firstFrame;}
    @androidx.media3.common.util.UnstableApi
    void finish(){
        if(done)return;done=true;
        main.removeCallbacks(deadline);
        if(video!=null){video.setPlayer(null);video=null;}
        if(player!=null){
            try{
                androidx.media3.exoplayer.DecoderCounters counters=player.getVideoDecoderCounters();
                if(counters!=null){counters.ensureUpdated();android.util.Log.i("WhoVisionStartup",
                    "Intro frames rendered="+counters.renderedOutputBufferCount+" dropped="+counters.droppedBufferCount);}
            }catch(RuntimeException ignored){}
            try{player.release();}catch(RuntimeException ignored){}player=null;
        }
        if(fullscreenAdded)activity.getWindow().clearFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN);
        completed.run();
    }
}
