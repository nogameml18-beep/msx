package online.whovision.tv.nativeapp;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.Color;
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

/** Local, silent opening from the supplied WhoVision animation. Never blocks authentication. */
final class NativeStartupIntro {
    private final Activity activity;
    private final Runnable completed;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final Runnable deadline=this::finish;
    private Dialog dialog;
    private VideoView video;
    private boolean done;
    NativeStartupIntro(Activity activity,Runnable completed){this.activity=activity;this.completed=completed;}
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
            video=new VideoView(activity);
            video.setFocusable(false);
            video.setImportantForAccessibility(android.view.View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            if(Build.VERSION.SDK_INT>=26)video.setAudioFocusRequest(AudioManager.AUDIOFOCUS_NONE);
            box.addView(video,new FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));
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
            video.setOnPreparedListener(player->{if(!done){player.setVolume(0f,0f);player.setLooping(false);video.start();}});
            video.setOnCompletionListener(player->finish());
            video.setOnErrorListener((player,what,extra)->{finish();return true;});
            main.postDelayed(deadline,12000L);
            video.setVideoURI(Uri.parse("android.resource://"+activity.getPackageName()+"/"+R.raw.wv_startup_intro));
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
