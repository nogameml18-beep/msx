package online.whovision.tv.nativeapp;

import android.app.Activity;
import android.app.UiModeManager;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.text.TextUtils;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.ResultReceiver;
import android.os.SystemClock;
import android.view.KeyEvent;
import android.view.Gravity;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.Button;
import android.widget.ImageButton;
import android.widget.TextView;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.widget.Toast;

import androidx.media3.common.AudioAttributes;
import androidx.media3.common.C;
import androidx.media3.common.MediaItem;
import androidx.media3.common.Player;
import androidx.media3.common.PlaybackException;
import androidx.media3.datasource.DefaultHttpDataSource;
import androidx.media3.datasource.DefaultDataSource;
import androidx.media3.datasource.DataSource;
import androidx.media3.datasource.ResolvingDataSource;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector;
import androidx.media3.common.MimeTypes;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import androidx.media3.ui.PlayerView;
import androidx.media3.ui.DefaultTimeBar;

import java.io.IOException;

/** Native Media3 screen. No external browser, installer or unsafe transport. */
public final class NativePlayerActivity extends Activity {
    private static final long CHECKPOINT_MS = 15000L;
    // In-process debug instrumentation only. No Intent or network input can
    // enable local fixture playback, and release always enforces HTTPS.
    private static volatile boolean previewFixture;
    static void installTestMedia(boolean enabled) {
        if(!BuildConfig.DEBUG)throw new SecurityException("Instrumentação restrita a debug");
        previewFixture=enabled;
    }
    private String fixtureMedia;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private PlayerView view;
    private LinearLayout playerHeader,errorCard;
    private TextView playerState;
    private Button retryButton;
    private ExoPlayer player;
    private ResultReceiver progressReceiver;
    private long saved, lastDuration, lastSeekAt, lastSentAt, lastSentPosition = -1, lastSentDuration;
    private int interceptedDpadKey = KeyEvent.KEYCODE_UNKNOWN;
    private boolean resumePlay = true, failed, live, tv, validSource, foreground;
    private final Runnable checkpoint = new Runnable() {
        @Override public void run() {
            if (!foreground || player == null) return;
            if (player.isPlaying()) publishProgress();
            handler.postDelayed(this, CHECKPOINT_MS);
        }
    };

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        String raw = getIntent().getStringExtra("url");
        if(BuildConfig.DEBUG&&previewFixture){
            java.io.File file=new java.io.File(getCacheDir(),"wv-player-fixture.mp4");
            if(file.isFile())fixtureMedia=Uri.fromFile(file).toString();
        }
        validSource = fixtureMedia!=null||NativeMediaPolicy.https(raw);
        if (!validSource) {
            Toast.makeText(this, "Transmissão segura indisponível", Toast.LENGTH_LONG).show();
            finish();
            return;
        }
        live = getIntent().getBooleanExtra("live", false);
        tv = isTv();
        saved = live ? 0 : Math.max(0L, getIntent().getLongExtra("resume_ms", 0L));
        if (state != null) {
            saved = live ? 0 : Math.max(0L, state.getLong("position", saved));
            lastDuration = Math.max(0L, state.getLong("duration", 0L));
            resumePlay = state.getBoolean("resume_play", true);
        }
        progressReceiver = getIntent().getParcelableExtra("progress_receiver");
        view = new PlayerView(this);
        view.setBackgroundColor(Color.BLACK);
        view.setUseController(true);
        view.setControllerAutoShow(true);
        view.setControllerShowTimeoutMs(tv ? 3500 : 5000);
        view.setControllerAnimationEnabled(!tv);
        view.setControllerHideOnTouch(true);
        view.setFocusable(true);
        view.setShowPreviousButton(false);
        view.setShowNextButton(false);
        view.setShowShuffleButton(false);
        view.setShowRewindButton(!live);
        view.setShowFastForwardButton(!live);
        view.setShowSubtitleButton(!live);
        view.setShowBuffering(PlayerView.SHOW_BUFFERING_WHEN_PLAYING);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setContentView(buildPremiumPlayer());
        styleMediaControls();
        hideBars();
    }

    private int dp(float n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private GradientDrawable shape(int color,int radius,int border){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(radius));if(border!=0)d.setStroke(dp(2),border);return d;}
    private StateListDrawable controlBackground(boolean primary){
        StateListDrawable d=new StateListDrawable();
        d.addState(new int[]{android.R.attr.state_focused},shape(0xff5839a3,32,Color.WHITE));
        d.addState(new int[]{android.R.attr.state_pressed},shape(0xff704ac9,32,0xffd9c6ff));
        d.addState(new int[]{},shape(primary?0xff7951df:0x241f1538,32,primary?0xffae89f8:0));
        return d;
    }
    private TextView label(String text,int size,int color,boolean bold){
        TextView v=new TextView(this);v.setText(text);v.setTextSize(size);v.setTextColor(color);v.setTextIsSelectable(false);
        if(bold)v.setTypeface(Typeface.DEFAULT,Typeface.BOLD);return v;
    }
    private Button action(String title,boolean primary,Runnable run){
        Button button=new Button(this);button.setText(title);button.setTextColor(Color.WHITE);button.setAllCaps(false);button.setTextSize(tv?17:14);
        button.setMinimumHeight(dp(48));button.setMinHeight(dp(48));button.setPadding(dp(18),dp(8),dp(18),dp(8));button.setBackground(controlBackground(primary));button.setOnClickListener(v->run.run());return button;
    }
    private View mediaControl(String name){int id=getResources().getIdentifier(name,"id",getPackageName());return id==0?null:view.findViewById(id);}
    private void styleMediaControls(){
        // Media3 retains functional native controls and time-bar accessibility;
        // colors and focused/pressed backgrounds are purely presentation.
        View bar=mediaControl("exo_progress");
        if(bar instanceof DefaultTimeBar){
            DefaultTimeBar progress=(DefaultTimeBar)bar;progress.setPlayedColor(0xffa77bf8);progress.setScrubberColor(0xffe3d2ff);
            progress.setBufferedColor(0x998c77aa);progress.setUnplayedColor(0x557d7089);
        }
        for(String key:new String[]{"exo_play_pause","exo_rew","exo_ffwd","exo_settings","exo_subtitle","exo_fullscreen","exo_overflow_show","exo_overflow_hide"}){
            View button=mediaControl(key);if(button==null)continue;button.setBackground(controlBackground("exo_play_pause".equals(key)));
            if(button instanceof ImageButton)((ImageButton)button).setColorFilter(Color.WHITE);
        }
        if(live){View time=mediaControl("exo_time");if(time!=null)time.setVisibility(View.INVISIBLE);}
    }
    private FrameLayout buildPremiumPlayer(){
        FrameLayout stage=new FrameLayout(this);stage.setBackgroundColor(Color.BLACK);stage.addView(view,new FrameLayout.LayoutParams(-1,-1));
        playerHeader=new LinearLayout(this);playerHeader.setOrientation(LinearLayout.VERTICAL);
        playerHeader.setPadding(dp(tv?28:18),dp(tv?18:12),dp(tv?28:18),dp(tv?20:12));
        GradientDrawable shade=new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,new int[]{0xf0080710,0xb00b0711,0x000b0711});
        playerHeader.setBackground(shade);
        LinearLayout top=new LinearLayout(this);top.setGravity(Gravity.CENTER_VERTICAL);
        Button back=action("‹  Voltar",false,()->{publishProgress();finish();});back.setContentDescription("Voltar ao catálogo");
        top.addView(back,new LinearLayout.LayoutParams(-2,dp(48)));
        LinearLayout titleBox=new LinearLayout(this);titleBox.setOrientation(LinearLayout.VERTICAL);
        titleBox.setPadding(dp(16),0,dp(10),0);
        TextView brand=label("WhoVision",tv?18:14,0xffcdafff,true);
        titleBox.addView(brand);
        String name=getIntent().getStringExtra("title");TextView title=label(name==null||name.trim().isEmpty()?(live?"Canal ao vivo":"Reprodução"):name,tv?25:19,Color.WHITE,true);
        title.setMaxLines(1);title.setEllipsize(TextUtils.TruncateAt.END);titleBox.addView(title);
        top.addView(titleBox,new LinearLayout.LayoutParams(0,-2,1));
        playerState=label(live?"● AO VIVO":"CINEMA",tv?13:11,Color.WHITE,true);
        playerState.setPadding(dp(11),dp(7),dp(11),dp(7));playerState.setBackground(shape(live?0xffa21d3b:0xff36235c,14,0));
        top.addView(playerState,new LinearLayout.LayoutParams(-2,-2));playerHeader.addView(top);
        stage.addView(playerHeader,new FrameLayout.LayoutParams(-1,-2,Gravity.TOP));
        // The overlay follows Media3 controller visibility and does not
        // intercept touch/remote navigation when the controller is hidden.
        view.setControllerVisibilityListener((PlayerView.ControllerVisibilityListener) visibility->{
            if(playerHeader!=null)playerHeader.setVisibility(visibility==View.VISIBLE?View.VISIBLE:View.GONE);
        });
        errorCard=new LinearLayout(this);errorCard.setOrientation(LinearLayout.VERTICAL);errorCard.setGravity(Gravity.CENTER);
        errorCard.setPadding(dp(22),dp(20),dp(22),dp(20));errorCard.setBackground(shape(0xf2191428,18,0xff5a467a));
        TextView headline=label("Transmissão indisponível",tv?22:18,Color.WHITE,true);
        headline.setGravity(Gravity.CENTER);errorCard.addView(headline);
        TextView detail=label("Não foi possível abrir esta fonte. Verifique a conexão ou tente novamente.",tv?16:14,0xffcfcae5,false);
        detail.setGravity(Gravity.CENTER);detail.setPadding(0,dp(8),0,dp(12));errorCard.addView(detail,new LinearLayout.LayoutParams(-1,-2));
        retryButton=action("Tentar novamente",true,()->{if(player!=null){failed=false;errorCard.setVisibility(View.GONE);player.prepare();player.play();view.requestFocus();view.showController();}});
        errorCard.addView(retryButton,new LinearLayout.LayoutParams(-1,dp(48)));
        Button goBack=action("Voltar ao catálogo",false,()->{publishProgress();finish();});
        LinearLayout.LayoutParams backParams=new LinearLayout.LayoutParams(-1,dp(48));backParams.topMargin=dp(8);errorCard.addView(goBack,backParams);
        FrameLayout.LayoutParams ep=new FrameLayout.LayoutParams(Math.max(dp(240),Math.min(dp(tv?560:400),getResources().getDisplayMetrics().widthPixels-dp(44))),-2,Gravity.CENTER);
        stage.addView(errorCard,ep);errorCard.setVisibility(View.GONE);
        return stage;
    }
    private boolean isTv() {
        UiModeManager mode = (UiModeManager) getSystemService(Context.UI_MODE_SERVICE);
        return (mode != null && mode.getCurrentModeType() == Configuration.UI_MODE_TYPE_TELEVISION)
            || NativeDisplay.fire(Build.MANUFACTURER, Build.MODEL)
            || getPackageManager().hasSystemFeature("android.software.leanback");
    }

    private void hideBars() {
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            WindowInsetsController controller = getWindow().getInsetsController();
            if (controller != null) {
                controller.hide(WindowInsets.Type.systemBars());
                controller.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            }
        } else {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        }
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (focused && validSource) hideBars();
    }

    private void initialize() {
        if (!validSource || isFinishing() || player != null) return;
        failed = false;
        // Reject insecure HLS playlists/segments and downgrade redirects even
        // on API 22, where networkSecurityConfig is not available.
        DefaultHttpDataSource.Factory https = new DefaultHttpDataSource.Factory()
            .setAllowCrossProtocolRedirects(false).setConnectTimeoutMs(10000).setReadTimeoutMs(12000);
        ResolvingDataSource.Factory checked = new ResolvingDataSource.Factory(https, spec -> {
            if (!NativeMediaPolicy.https(spec.uri.toString())) throw new IOException("Transmissão não segura");
            return spec;
        });
        AudioAttributes audio = new AudioAttributes.Builder().setUsage(C.USAGE_MEDIA)
            .setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build();
        DefaultTrackSelector selector=new DefaultTrackSelector(this);
        // First-generation AFTM officially supports up to 1080p30; prefer AVC
        // and never deliberately choose an out-of-bounds video rendition.
        if(NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL)){
            selector.setParameters(selector.buildUponParameters().setMaxVideoSize(1920,1080)
                .setMaxVideoFrameRate(30).setPreferredVideoMimeType(MimeTypes.VIDEO_H264)
                .setExceedVideoConstraintsIfNecessary(false).setExceedRendererCapabilitiesIfNecessary(false));
        }
        DataSource.Factory source=fixtureMedia==null?checked:new DefaultDataSource.Factory(this);
        player = new ExoPlayer.Builder(this).setTrackSelector(selector)
            .setMediaSourceFactory(new DefaultMediaSourceFactory(source))
            .setAudioAttributes(audio, true)
            .setHandleAudioBecomingNoisy(true)
            .setSeekBackIncrementMs(10000).setSeekForwardIncrementMs(10000).build();
        view.setPlayer(player);
        player.addListener(new Player.Listener() {
            @Override public void onPlayerError(PlaybackException error) {
                if (!failed) {
                    failed = true;
                    errorCard.setVisibility(View.VISIBLE);
                    view.showController();
                    if(tv)retryButton.requestFocus();
                }
            }
            @Override public void onPlaybackStateChanged(int state) {
                if(playerState==null)return;
                if(state==Player.STATE_BUFFERING)playerState.setText("CARREGANDO");
                else playerState.setText(live?"● AO VIVO":"CINEMA");
                if(state==Player.STATE_READY&&!failed&&errorCard!=null)errorCard.setVisibility(View.GONE);
            }
            @Override public void onPlayWhenReadyChanged(boolean playing, int reason) {
                // UI pause is an immediate cloud checkpoint, not only the timer.
                if (foreground && !playing && reason == Player.PLAY_WHEN_READY_CHANGE_REASON_USER_REQUEST)
                    publishProgress();
            }
        });
        MediaItem.Builder item = new MediaItem.Builder().setUri(Uri.parse(fixtureMedia==null?getIntent().getStringExtra("url"):fixtureMedia));
        String mime = NativeMediaPolicy.mime(getIntent().getStringExtra("mime"));
        if (mime != null) item.setMimeType(mime);
        player.setMediaItem(item.build());
        if (!live && saved > 0) player.seekTo(saved);
        player.setPlayWhenReady(false);
        player.prepare();
        if (tv) {
            view.requestFocus();
            view.showController();
        }
    }

    @Override protected void onStart() {
        super.onStart();
        if (Build.VERSION.SDK_INT > 23) initialize();
    }

    @Override protected void onResume() {
        super.onResume();
        if (Build.VERSION.SDK_INT <= 23) initialize();
        if (player == null) return;
        foreground = true;
        player.setPlayWhenReady(resumePlay);
        handler.removeCallbacks(checkpoint);
        handler.postDelayed(checkpoint, CHECKPOINT_MS);
    }

    @Override protected void onPause() {
        foreground = false;
        handler.removeCallbacks(checkpoint);
        if (player != null) {
            resumePlay = player.getPlayWhenReady();
            publishProgress();
            player.pause();
        }
        // Fire OS 5/API 22 has limited decoder resources. Release during
        // pause, not only Stop, following Media3's older-device lifecycle.
        if (Build.VERSION.SDK_INT <= 23) release();
        super.onPause();
    }

    @Override protected void onStop() {
        release();
        super.onStop();
    }

    private void release() {
        handler.removeCallbacks(checkpoint);
        if (player != null) {
            publishProgress();
            view.setPlayer(null);
            player.release();
            player = null;
        }
    }

    private void publishProgress() {
        if (player == null || live) return;
        long duration = player.getDuration();
        if (!NativeMediaPolicy.validProgress(live, player.isCurrentMediaItemSeekable(), duration)) return;
        saved = NativeMediaPolicy.position(player.getCurrentPosition(), duration);
        lastDuration = duration;
        // Activity result has only authorized playback position, never URL,
        // token or any provider credentials.
        Intent result = new Intent().putExtra("position_ms", saved).putExtra("duration_ms", lastDuration);
        setResult(Activity.RESULT_OK, result);
        long now = SystemClock.elapsedRealtime();
        if (progressReceiver != null && (saved != lastSentPosition || lastDuration != lastSentDuration
                || now - lastSentAt >= 1000L)) {
            lastSentPosition = saved; lastSentDuration = lastDuration; lastSentAt = now;
            Bundle progress = new Bundle();
            progress.putLong("position_ms", saved);
            progress.putLong("duration_ms", lastDuration);
            try { progressReceiver.send(Activity.RESULT_OK, progress); } catch (RuntimeException ignored) {}
        }
    }

    private void togglePlay() {
        if (player.getPlayWhenReady()) {
            player.pause();
        } else {
            if (failed) {
                failed = false;
                if(errorCard!=null)errorCard.setVisibility(View.GONE);
                player.prepare(); // User-initiated retry; never switches source.
            }
            player.play();
        }
        view.showController();
    }

    private void seek(boolean forward, int repeats) {
        long now = SystemClock.elapsedRealtime();
        if (repeats > 0 && now - lastSeekAt < 180L) return;
        lastSeekAt = now;
        if (!live && player.isCurrentMediaItemSeekable()) {
            if (forward) player.seekForward(); else player.seekBack();
        }
    }

    @Override public boolean dispatchKeyEvent(KeyEvent key) {
        if (player != null) {
            int code = key.getKeyCode(), repeats = key.getRepeatCount();
            boolean down = key.getAction() == KeyEvent.ACTION_DOWN;
            // A hidden-controller key-down may reveal the Media3 controller.
            // Consume its matching key-up rather than activating the now
            // focused button a second time.
            if (code == interceptedDpadKey) {
                if (!down) interceptedDpadKey = KeyEvent.KEYCODE_UNKNOWN;
                else if (code == KeyEvent.KEYCODE_DPAD_LEFT || code == KeyEvent.KEYCODE_DPAD_RIGHT)
                    seek(code == KeyEvent.KEYCODE_DPAD_RIGHT, repeats);
                return true;
            }
            switch (code) {
                case KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE:
                    if (down && repeats == 0) togglePlay();
                    return true;
                case KeyEvent.KEYCODE_MEDIA_PLAY:
                    if (down && repeats == 0 && !player.getPlayWhenReady()) togglePlay();
                    return true;
                case KeyEvent.KEYCODE_MEDIA_PAUSE:
                    if (down && repeats == 0 && player.getPlayWhenReady()) togglePlay();
                    return true;
                case KeyEvent.KEYCODE_MEDIA_STOP:
                    if (down && repeats == 0) { publishProgress(); finish(); }
                    return true;
                case KeyEvent.KEYCODE_MEDIA_FAST_FORWARD:
                case KeyEvent.KEYCODE_MEDIA_REWIND:
                    if (down) seek(code == KeyEvent.KEYCODE_MEDIA_FAST_FORWARD, repeats);
                    return true;
                default:
                    if (tv && !view.isControllerFullyVisible()) {
                        if (code == KeyEvent.KEYCODE_DPAD_CENTER || code == KeyEvent.KEYCODE_ENTER) {
                            if (down && repeats == 0) { interceptedDpadKey = code; togglePlay(); }
                            return true;
                        }
                        if (!live && (code == KeyEvent.KEYCODE_DPAD_LEFT || code == KeyEvent.KEYCODE_DPAD_RIGHT)) {
                            if (down) { interceptedDpadKey = code; seek(code == KeyEvent.KEYCODE_DPAD_RIGHT, repeats); }
                            return true;
                        }
                    }
            }
        }
        return super.dispatchKeyEvent(key);
    }

    @Override public void onBackPressed() {
        publishProgress();
        super.onBackPressed();
    }

    @Override protected void onSaveInstanceState(Bundle out) {
        if (player != null && !live) {
            long duration = player.getDuration();
            if (NativeMediaPolicy.validProgress(false, player.isCurrentMediaItemSeekable(), duration)) {
                saved = NativeMediaPolicy.position(player.getCurrentPosition(), duration);
                lastDuration = duration;
            }
        }
        out.putLong("position", saved);
        out.putLong("duration", lastDuration);
        out.putBoolean("resume_play", foreground && player != null ? player.getPlayWhenReady() : resumePlay);
        super.onSaveInstanceState(out);
    }

    @Override protected void onDestroy() {
        release();
        progressReceiver = null;
        super.onDestroy();
    }
}
