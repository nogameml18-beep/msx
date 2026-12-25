package online.whovision.tv.nativeapp;

import android.app.Activity;
import android.app.Dialog;
import android.app.UiModeManager;
import android.content.Context;
import android.content.res.Configuration;
import android.media.AudioManager;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.Window;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.VideoView;

/** Local opening from the supplied WhoVision animation. Never blocks authentication. */
final class NativeStartupIntro {
    private final Activity activity;
    private final Runnable completed;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final Runnable deadline=this::finish;
    private Dialog dialog;
    private VideoView video;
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
    void show(){
        if(done||activity.isFinishing()){finish();return;}
        try{
            dialog=new Dialog(activity,android.R.style.Theme_Material_NoActionBar_Fullscreen);
            dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
            FrameLayout box=new FrameLayout(activity);
            box.setBackgroundColor(0xff080810);
            box.setContentDescription("Abertura WhoVision, toque ou OK para pular");
            box.setFocusable(true);box.setFocusableInTouchMode(true);box.setClickable(true);
            box.setOnClickListener(v->finish());
            resourceId=resourceForActivity(activity);
            final boolean portrait=resourceId==R.raw.wv_startup_intro_portrait;
            video=new VideoView(activity);
            video.setFocusable(false);
            video.setImportantForAccessibility(android.view.View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            if(Build.VERSION.SDK_INT>=26)video.setAudioFocusRequest(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT);
            box.addView(video,new FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));
            // The new portrait source is framed vertically (540x1170) with the mark
            // entirely inside the safe center; fill tall screens without
            // stretching, affecting device orientation, or moving the UI.
            if(portrait)box.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob)->{
                if(video==null)return;
                int w=r-l,h=b-t;if(w<=0||h<=0)return;
                float scale=Math.max(w/540f,h/1170f);
                int vw=(int)Math.ceil(540*scale),vh=(int)Math.ceil(1170*scale);
                FrameLayout.LayoutParams params=(FrameLayout.LayoutParams)video.getLayoutParams();
                if(params.width!=vw||params.height!=vh){params.width=vw;params.height=vh;video.setLayoutParams(params);}
            });
            video.setOnTouchListener((v,event)->{if(event.getAction()==MotionEvent.ACTION_UP)finish();return true;});
            dialog.setContentView(box);
            dialog.setOnDismissListener(d->finish());
            dialog.setOnKeyListener((d,key,event)->{
                if(key==KeyEvent.KEYCODE_BACK||key==KeyEvent.KEYCODE_DPAD_CENTER||key==KeyEvent.KEYCODE_ENTER||key==KeyEvent.KEYCODE_BUTTON_A){
                    if(event.getAction()==KeyEvent.ACTION_UP)finish();
                    return true;
                }
                return false;
            });
            dialog.show();
            Window window=dialog.getWindow();
            if(window!=null){window.setLayout(WindowManager.LayoutParams.MATCH_PARENT,WindowManager.LayoutParams.MATCH_PARENT);window.setFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN,WindowManager.LayoutParams.FLAG_FULLSCREEN);}
            box.requestFocus();
            video.setOnPreparedListener(player->{if(!done){player.setVolume(1f,1f);player.setLooping(false);video.start();}});
            video.setOnCompletionListener(player->finish());
            video.setOnErrorListener((player,what,extra)->{finish();return true;});
            main.postDelayed(deadline,9000L);
            video.setVideoURI(Uri.parse("android.resource://"+activity.getPackageName()+"/"+resourceId));
            video.start();
        }catch(RuntimeException e){finish();}
    }
    int position(){return video==null?0:video.getCurrentPosition();}
    boolean isPlaying(){return video!=null&&video.isPlaying();}
    void finish(){
        if(done)return;done=true;
        main.removeCallbacks(deadline);
        if(video!=null){try{video.stopPlayback();}catch(RuntimeException ignored){}video=null;}
        if(dialog!=null){dialog.setOnDismissListener(null);try{dialog.dismiss();}catch(RuntimeException ignored){}dialog=null;}
        completed.run();
    }
}
