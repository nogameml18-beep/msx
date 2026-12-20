package online.whovision.tv;

import android.app.PictureInPictureParams;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.util.Rational;
import android.view.View;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.ResultReceiver;
import android.view.KeyEvent;
import android.view.WindowManager;
import android.widget.FrameLayout;
import androidx.activity.OnBackPressedCallback;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import androidx.media3.common.AudioAttributes;
import androidx.media3.common.C;
import androidx.media3.common.MediaItem;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.common.Tracks;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.datasource.DefaultHttpDataSource;
import androidx.media3.exoplayer.DefaultLoadControl;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import androidx.media3.ui.PlayerView;
import java.util.HashMap;

@UnstableApi
public class PlayerActivity extends AppCompatActivity {
    static final int LIVE_FAVORITE = 1;
    private String exitReason = "";
    private boolean liveFailed;
    private final Runnable retry = this::prepare;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable stable = () -> attempts = 0;
    private PlayerView video;
    private PlayerControls controls;
    private ExoPlayer player;
    private long position, duration;
    private boolean live, ended, resume = true;
    private int attempts;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        if (Build.VERSION.SDK_INT >= 28) {
            WindowManager.LayoutParams lp = getWindow().getAttributes();
            lp.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            getWindow().setAttributes(lp);
        }
        live = getIntent().getBooleanExtra("live", false);
        position = state == null ? getIntent().getLongExtra("position", 0) : state.getLong("position");
        if (state != null) {
            duration = state.getLong("duration");
            resume = state.getBoolean("resume");
        }
        FrameLayout root = new FrameLayout(this);
        video = new PlayerView(this);
        video.setUseController(false);
        video.setFocusable(false);
        video.setShowBuffering(PlayerView.SHOW_BUFFERING_NEVER);
        root.addView(video);
        controls = new PlayerControls(this, video, live, () -> {
            handler.removeCallbacks(retry);
            attempts = 0;
            resume = true;
            prepare();
        });
        root.addView(controls);
        setContentView(root);
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override public void handleOnBackPressed() {
                if (!controls.dismiss()) finish();
            }
        });
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (!focused || video == null || (Build.VERSION.SDK_INT >= 26 && isInPictureInPictureMode())) return;
        WindowInsetsControllerCompat bars = WindowCompat.getInsetsController(getWindow(), video);
        bars.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        bars.hide(WindowInsetsCompat.Type.systemBars());
    }

    @Override public boolean dispatchKeyEvent(KeyEvent event) {
        if (controls != null && controls.handle(event)) return true;
        return super.dispatchKeyEvent(event);
    }

    @Override protected void onStart() {
        super.onStart();
        HashMap<String,String> headers = new HashMap<>();
        for (String key : new String[]{"User-Agent", "Referer"}) {
            String value = getIntent().getStringExtra(key);
            if (PlaybackPolicy.validHeader(value)) headers.put(key, value);
        }
        DefaultHttpDataSource.Factory http = new DefaultHttpDataSource.Factory()
            .setAllowCrossProtocolRedirects(true).setDefaultRequestProperties(headers)
            .setConnectTimeoutMs(10000).setReadTimeoutMs(15000);
        DefaultLoadControl buffer = new DefaultLoadControl.Builder()
            .setBufferDurationsMs(live ? 6000 : 18000, live ? 18000 : 45000,
                live ? 1000 : 2000, live ? 2000 : 4000).build();
        player = new ExoPlayer.Builder(this)
            .setMediaSourceFactory(new DefaultMediaSourceFactory(http))
            .setLoadControl(buffer).setAudioAttributes(AudioAttributes.DEFAULT, true)
            .setHandleAudioBecomingNoisy(true).build();
        video.setPlayer(player);
        controls.attach(player);
        player.addListener(new Player.Listener() {
            @Override public void onRenderedFirstFrame() { controls.vodFirstFrame(); }
            @Override public void onTracksChanged(Tracks tracks) { controls.tracks(tracks); }

            @Override public void onIsPlayingChanged(boolean playing) {
                handler.removeCallbacks(stable);
                if (playing) handler.postDelayed(stable, 20000);
            }

            @Override public void onPlayerError(PlaybackException error) {
                boolean transientError = error.errorCode == PlaybackException.ERROR_CODE_BEHIND_LIVE_WINDOW
                    || (error.errorCode >= 2000 && error.errorCode <= 2004);
                failed(transientError);
            }

            @Override public void onPlaybackStateChanged(int state) {
                if (state != Player.STATE_ENDED) return;
                if (live) failed(true);
                else {
                    ended = true;
                    finish();
                }
            }
        });
        prepare();
    }

    private void prepare() {
        liveFailed = false;
        controls.ready();
        MediaItem item = MediaItem.fromUri(getIntent().getData());
        if (live) player.setMediaItem(item);
        else player.setMediaItem(item, position);
        player.setPlayWhenReady(resume);
        player.prepare();
    }

    private void failed(boolean recoverable) {
        remember();
        long delay = PlaybackPolicy.retryDelay(live && recoverable, attempts);
        if (delay == 0) {
            liveFailed = live;
            controls.error();
            return;
        }
        attempts++;
        controls.reconnecting();
        handler.removeCallbacks(retry);
        handler.postDelayed(retry, delay);
    }

    private void remember() {
        if (player == null) return;
        resume = player.getPlayWhenReady();
        if (live) return;
        if (player.getDuration() != C.TIME_UNSET) duration = player.getDuration();
        position = Math.max(0, player.getCurrentPosition());
    }

    boolean canOfferLivePictureInPicture() {
        return Build.VERSION.SDK_INT >= 26
            && getPackageManager().hasSystemFeature(PackageManager.FEATURE_PICTURE_IN_PICTURE);
    }

    boolean enterLivePictureInPicture() {
        if (!live || player == null || liveFailed || !canOfferLivePictureInPicture()
                || Build.VERSION.SDK_INT < 26 || isFinishing()) return false;
        try {
            return enterPictureInPictureMode(new PictureInPictureParams.Builder()
                .setAspectRatio(new Rational(16, 9)).build());
        } catch (IllegalStateException | SecurityException unavailable) {
            return false;
        }
    }

    @Override public void onPictureInPictureModeChanged(boolean active, Configuration configuration) {
        super.onPictureInPictureModeChanged(active, configuration);
        // PiP is still visible: keep Media3 attached until the Activity actually stops.
        if (controls != null) controls.setVisibility(active ? View.INVISIBLE : View.VISIBLE);
    }

    void requestLiveExit(String reason) {
        exitReason = reason;
        finish();
    }

    @SuppressWarnings("deprecation")
    void toggleLiveFavorite() {
        ResultReceiver receiver = getIntent().getParcelableExtra("liveReceiver");
        if (receiver != null) receiver.send(LIVE_FAVORITE, null);
    }

    @Override public void finish() {
        remember();
        String result = "{\"positionMs\":" + position + ",\"durationMs\":" + duration
            + ",\"ended\":" + ended + (exitReason.isEmpty() && !liveFailed ? ""
                : ",\"reason\":\"" + (exitReason.isEmpty() ? "error" : exitReason) + "\"") + "}";
        setResult(RESULT_OK, new Intent().putExtra("result", result));
        super.finish();
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        remember();
        state.putLong("position", position);
        state.putLong("duration", duration);
        state.putBoolean("resume", resume);
        super.onSaveInstanceState(state);
    }

    @Override protected void onStop() {
        remember();
        handler.removeCallbacksAndMessages(null);
        controls.detach();
        video.setPlayer(null);
        player.release();
        player = null;
        super.onStop();
    }
}
