package online.whovision.tv;

import android.app.ActivityManager;
import android.app.PictureInPictureParams;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.util.Rational;
import android.view.View;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.ResultReceiver;
import android.os.SystemClock;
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
import androidx.media3.common.Format;
import androidx.media3.common.MediaItem;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.common.Tracks;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.datasource.DefaultHttpDataSource;
import androidx.media3.exoplayer.DefaultLoadControl;
import androidx.media3.exoplayer.DefaultRenderersFactory;
import androidx.media3.exoplayer.ExoPlaybackException;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.analytics.AnalyticsListener;
import androidx.media3.exoplayer.mediacodec.MediaCodecInfo;
import androidx.media3.exoplayer.mediacodec.MediaCodecSelector;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector;
import androidx.media3.exoplayer.upstream.DefaultLoadErrorHandlingPolicy;
import androidx.media3.ui.PlayerView;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;

@UnstableApi
public class PlayerActivity extends AppCompatActivity {
    static final int LIVE_FAVORITE = 1;
    static final int VOD_CHECKPOINT = 2;
    static final String CHECKPOINT_RECEIVER = "wvCheckpointReceiver";
    private final NativePlaybackCheckpoint checkpoint = new NativePlaybackCheckpoint();
    private ResultReceiver checkpointReceiver;
    private final Runnable checkpointTick = new Runnable() {
        @Override public void run() {
            if (checkpointReceiver == null || player == null || ended || isFinishing()) return;
            if (player.isPlaying()) emitCheckpoint(false);
            handler.postDelayed(this, NativePlaybackCheckpoint.INTERVAL_MS);
        }
    };
    private String exitReason = "";
    private boolean liveFailed;
    private final Runnable retry = this::prepare;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable stable = () -> attempts = 0;
    private PlayerView video;
    private FrameLayout stage;
    private PlayerControls controls;
    private ExoPlayer player;
    private long position, duration;
    private boolean live, ended, resume = true;
    private int attempts;
    private NativeVodRecovery vodRecovery = new NativeVodRecovery();
    private boolean recoveryPending, limited;
    private int recoveryHeight, recoveries, errorCode;
    private long dropped, openingAt, lastSeekAt = -5000, firstFrameMs = -1;
    private String decoderName, previousDecoder;
    private Format observedVideo;
    private DefaultTrackSelector selector;
    private final Runnable vodStall = () -> {
        if (player != null && !live && firstFrameMs >= 0 && player.getPlayWhenReady()
                && player.getPlaybackState() == Player.STATE_BUFFERING) {
            recoverVod(NativeVodRecovery.STALL, player.getVideoFormat());
        }
    };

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
        if (!live) checkpointReceiver = getIntent().getParcelableExtra(CHECKPOINT_RECEIVER);
        position = state == null ? getIntent().getLongExtra("position", 0) : state.getLong("position");
        if (state != null) {
            duration = state.getLong("duration");
            resume = state.getBoolean("resume");
            vodRecovery = new NativeVodRecovery(state.getBoolean("vodLowered"), state.getBoolean("vodRestarted"));
            recoveryHeight = state.getInt("vodRecoveryHeight");
            recoveries = state.getInt("vodRecoveries");
        }
        // Never expose a landscape surface measured against old portrait bounds.
        if (!MainActivity.isTelevision(this)) overridePendingTransition(0, 0);
        getWindow().setBackgroundDrawable(new ColorDrawable(Color.BLACK));
        stage = new FrameLayout(this);
        stage.setBackgroundColor(Color.BLACK);
        video = new PlayerView(this);
        video.setUseController(false);
        video.setFocusable(false);
        video.setShowBuffering(PlayerView.SHOW_BUFFERING_NEVER);
        // Exactly one title per PlayerActivity; a new launch starts with a new
        // shutter, while in-place retry can retain this title's last valid frame.
        video.setKeepContentOnPlayerReset(true);
        video.setVisibility(View.INVISIBLE);
        stage.addView(video, new FrameLayout.LayoutParams(-1, -1));
        controls = new PlayerControls(this, video, live, () -> {
            handler.removeCallbacks(retry);
            attempts = 0;
            resume = true;
            resetVodRecovery();
            prepare();
        });
        controls.setVisibility(View.INVISIBLE);
        stage.addView(controls, new FrameLayout.LayoutParams(-1, -1));
        stage.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> updateStage());
        setContentView(stage);
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override public void handleOnBackPressed() {
                if (!controls.dismiss()) finish();
            }
        });
    }

    private void updateStage() {
        if (stage == null || video == null || controls == null) return;
        boolean pip = Build.VERSION.SDK_INT >= 26 && isInPictureInPictureMode();
        Configuration configuration = getResources().getConfiguration();
        // Large-screen/desktop compatibility modes can disregard the manifest's
        // orientation restriction. Fit that actual window instead of hiding it.
        boolean resizable = (Build.VERSION.SDK_INT >= 24 && isInMultiWindowMode())
            || (Build.VERSION.SDK_INT >= 36 && configuration.smallestScreenWidthDp >= 600);
        boolean landscape = configuration.orientation == Configuration.ORIENTATION_LANDSCAPE;
        boolean aligned = PlayerPresentationPolicy.canReveal(resizable, pip, landscape,
            stage.getWidth(), stage.getHeight());
        // INVISIBLE keeps both children measured so no second-size flash on reveal.
        video.setVisibility(aligned ? View.VISIBLE : View.INVISIBLE);
        boolean controlsVisible = aligned && !pip;
        boolean wasVisible = controls.getVisibility() == View.VISIBLE;
        controls.setVisibility(controlsVisible ? View.VISIBLE : View.INVISIBLE);
        if (controlsVisible && !wasVisible) controls.presentationReady();
    }

    @Override public void onConfigurationChanged(Configuration configuration) {
        super.onConfigurationChanged(configuration);
        updateStage();
        if (stage != null) stage.requestLayout();
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (!focused || video == null || (Build.VERSION.SDK_INT >= 26 && isInPictureInPictureMode())) return;
        WindowInsetsControllerCompat bars = WindowCompat.getInsetsController(getWindow(), video);
        bars.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        bars.hide(WindowInsetsCompat.Type.systemBars());
    }

    @Override public boolean dispatchKeyEvent(KeyEvent event) {
        if (controls != null && controls.getVisibility() == View.VISIBLE && controls.handle(event)) return true;
        return super.dispatchKeyEvent(event);
    }

    @Override protected void onStart() {
        super.onStart();
        HashMap<String,String> headers = new HashMap<>();
        for (String key : new String[]{"User-Agent", "Referer"}) {
            String value = getIntent().getStringExtra(key);
            if (PlaybackPolicy.validHeader(value)) headers.put(key, value);
        }
        ActivityManager memory = (ActivityManager) getSystemService(ACTIVITY_SERVICE);
        limited = "AFTM".equalsIgnoreCase(Build.MODEL) || memory != null &&
            (memory.isLowRamDevice() || memory.getMemoryClass() <= 128);
        DefaultHttpDataSource.Factory http = new DefaultHttpDataSource.Factory()
            .setAllowCrossProtocolRedirects(true).setDefaultRequestProperties(headers)
            .setConnectTimeoutMs(live ? 10000 : 8000).setReadTimeoutMs(live ? 15000 : 12000);
        // Media3 issues Range from DataSpec and handles 206/position itself. A
        // circular, app-authored Range header would break retries and seeking.
        NativeVodRecovery.Buffer profile = NativeVodRecovery.buffer(limited, live);
        DefaultLoadControl.Builder buffering = new DefaultLoadControl.Builder()
            .setBufferDurationsMs(profile.min, profile.max, profile.play, profile.rebuffer);
        if (!live) buffering.setTargetBufferBytes(profile.bytes)
            .setPrioritizeTimeOverSizeThresholds(false).setBackBuffer(profile.back, false);
        selector = new DefaultTrackSelector(this);
        applyQualityLimit();
        DefaultRenderersFactory renderers = new DefaultRenderersFactory(this);
        if (!live) renderers.setEnableDecoderFallback(true).setMediaCodecSelector(this::preferredDecoders);
        DefaultMediaSourceFactory sources = new DefaultMediaSourceFactory(http);
        if (!live) sources.setLoadErrorHandlingPolicy(new DefaultLoadErrorHandlingPolicy(2));
        player = new ExoPlayer.Builder(this, renderers)
            .setMediaSourceFactory(sources).setTrackSelector(selector)
            .setLoadControl(buffering.build()).setAudioAttributes(AudioAttributes.DEFAULT, true)
            .setHandleAudioBecomingNoisy(true).build();
        video.setPlayer(player);
        controls.attach(player);
        player.addAnalyticsListener(new AnalyticsListener() {
            @Override public void onVideoDecoderInitialized(EventTime time, String name,
                    long initializedAt, long duration) {
                decoderName = name;
            }

            @Override public void onDroppedVideoFrames(EventTime time, int count, long elapsedMs) {
                dropped += Math.max(0, count);
                long now = SystemClock.elapsedRealtime();
                if (!live && firstFrameMs >= 0 && now - lastSeekAt >= 3000 && player != null && player.isPlaying()
                        && vodRecovery.severeDrops(count, elapsedMs, now)) {
                    recoverVod(NativeVodRecovery.STALL, player.getVideoFormat());
                }
            }
        });
        player.addListener(new Player.Listener() {
            @Override public void onRenderedFirstFrame() {
                if (firstFrameMs < 0) firstFrameMs = Math.max(0, SystemClock.elapsedRealtime() - openingAt);
                if (player != null && player.getVideoFormat() != null) observedVideo = player.getVideoFormat();
                controls.vodFirstFrame();
            }

            @Override public void onPositionDiscontinuity(Player.PositionInfo before, Player.PositionInfo after, int reason) {
                if (reason == Player.DISCONTINUITY_REASON_SEEK) {
                    lastSeekAt = SystemClock.elapsedRealtime();
                    vodRecovery.clearDropWindow();
                    handler.removeCallbacks(vodStall);
                }
            }
            @Override public void onTracksChanged(Tracks tracks) { controls.tracks(tracks); }

            @Override public void onIsPlayingChanged(boolean playing) {
                handler.removeCallbacks(stable);
                if (playing) handler.postDelayed(stable, 20000);
            }

            @Override public void onPlayWhenReadyChanged(boolean playWhenReady, int reason) {
                if (!playWhenReady) emitCheckpoint(true);
            }

            @Override public void onPlayerError(PlaybackException error) {
                errorCode = error.errorCode;
                if (!live && error.errorCode >= PlaybackException.ERROR_CODE_DECODER_INIT_FAILED &&
                        error.errorCode <= PlaybackException.ERROR_CODE_DECODING_FORMAT_UNSUPPORTED) {
                    Format format = error instanceof ExoPlaybackException
                        ? ((ExoPlaybackException) error).rendererFormat : null;
                    if ((format == null || format.sampleMimeType == null || format.sampleMimeType.startsWith("video/"))
                            && recoverVod(NativeVodRecovery.DECODER, format)) return;
                }
                boolean transientError = error.errorCode == PlaybackException.ERROR_CODE_BEHIND_LIVE_WINDOW
                    || (error.errorCode >= 2000 && error.errorCode <= 2004);
                failed(transientError);
            }

            @Override public void onPlaybackStateChanged(int state) {
                handler.removeCallbacks(vodStall);
                if (!live && firstFrameMs >= 0 && state == Player.STATE_BUFFERING)
                    handler.postDelayed(vodStall, NativeVodRecovery.STALL_MS);
                if (state != Player.STATE_ENDED) return;
                if (live) failed(true);
                else {
                    ended = true;
                    finish();
                }
            }
        });
        prepare();
        if (checkpointReceiver != null) handler.postDelayed(checkpointTick, NativePlaybackCheckpoint.INTERVAL_MS);
    }

    private void emitCheckpoint(boolean immediate) {
        if (live || ended || checkpointReceiver == null || player == null || isFinishing()) return;
        long current = player.getCurrentPosition(), total = player.getDuration();
        if (!checkpoint.record(SystemClock.elapsedRealtime(), current, total, immediate)) return;
        Bundle sample = new Bundle();
        sample.putLong("positionMs", current);
        sample.putLong("durationMs", total);
        checkpointReceiver.send(VOD_CHECKPOINT, sample);
    }

    @Override protected void onPause() {
        emitCheckpoint(true);
        super.onPause();
    }

    private List<MediaCodecInfo> preferredDecoders(String mime, boolean secure, boolean tunneling)
            throws androidx.media3.exoplayer.mediacodec.MediaCodecUtil.DecoderQueryException {
        ArrayList<MediaCodecInfo> choices = new ArrayList<>(
            MediaCodecSelector.DEFAULT.getDecoderInfos(mime, secure, tunneling));
        if (mime != null && mime.startsWith("video/")) {
            // Preserve order within each class and Media3's profile/device
            // workarounds. Do not prefer software for UHD as a recovery method.
            final String prior = previousDecoder;
            choices.sort((left, right) -> Integer.compare(
                decoderPriority(left, prior), decoderPriority(right, prior)));
        }
        return choices;
    }

    private static int decoderPriority(MediaCodecInfo info, String previous) {
        return info.hardwareAccelerated ? (info.name.equals(previous) ? 1 : 0) : 2;
    }

    private void applyQualityLimit() {
        if (selector == null) return;
        DefaultTrackSelector.Parameters.Builder limit = selector.buildUponParameters();
        if (recoveryHeight > 0) {
            limit.setMaxVideoSize(recoveryHeight <= 720 ? 1280 : 1920, recoveryHeight)
                .setExceedVideoConstraintsIfNecessary(false);
        } else {
            limit.setMaxVideoSize(Integer.MAX_VALUE, Integer.MAX_VALUE)
                .setExceedVideoConstraintsIfNecessary(true);
        }
        selector.setParameters(limit);
    }

    private int lowerTrackHeight() {
        int best = 0;
        for (Tracks.Group group : player.getCurrentTracks().getGroups()) {
            if (group.getType() != C.TRACK_TYPE_VIDEO) continue;
            for (int i = 0; i < group.length; i++) {
                Format candidate = group.getTrackFormat(i);
                if (!group.isTrackSupported(i) || candidate.width <= 0 || candidate.height <= 0
                        || NativeVodRecovery.exceedsFullHd(candidate.width, candidate.height)) continue;
                if (limited && candidate.width <= 1280 && candidate.height <= 720) return 720;
                best = 1080;
            }
        }
        return best;
    }

    private boolean recoverVod(int reason, Format format) {
        if (player == null || live || isFinishing()) return false;
        if (recoveryPending) return true;
        Format current = format != null && format.width > 0 ? format : player.getVideoFormat();
        if (current == null || current.width <= 0) current = observedVideo;
        if (current != null) observedVideo = current;
        int lowerHeight = lowerTrackHeight();
        boolean uhd = current != null && NativeVodRecovery.exceedsFullHd(current.width, current.height);
        int action = vodRecovery.next(reason, uhd, lowerHeight > 0);
        if (action == NativeVodRecovery.NONE) return false;
        remember();
        position = NativeVodRecovery.resumePosition(position, duration);
        recoveryPending = true;
        recoveries++;
        if (action == NativeVodRecovery.LOWER) recoveryHeight = lowerHeight;
        if (action == NativeVodRecovery.RESTART && reason == NativeVodRecovery.DECODER)
            previousDecoder = decoderName;
        ExoPlayer recovering = player;
        handler.post(() -> {
            try {
                if (isFinishing() || player != recovering) return;
                // Release the renderer's codec/sample queues before re-preparing at
                // the same timestamp. The PlayerView and controls remain attached.
                recovering.stop();
                applyQualityLimit();
                prepare();
            } finally {
                recoveryPending = false;
            }
        });
        return true;
    }

    private void resetVodRecovery() {
        vodRecovery = new NativeVodRecovery();
        recoveryHeight = recoveries = errorCode = 0;
        previousDecoder = null;
        applyQualityLimit();
    }

    String mediaDiagnostics() {
        if (player == null) return "";
        var size = player.getVideoSize();
        Format format = player.getVideoFormat();
        if (format == null) format = observedVideo;
        boolean hdr = format != null && format.colorInfo != null &&
            (format.colorInfo.colorTransfer == C.COLOR_TRANSFER_HLG
                || format.colorInfo.colorTransfer == C.COLOR_TRANSFER_ST2084);
        return PlayerDiagnosticPolicy.nativeReport(firstFrameMs, player.getTotalBufferedDuration(),
            size.width > 0 ? size.width : format == null ? 0 : format.width,
            size.height > 0 ? size.height : format == null ? 0 : format.height,
            format == null ? null : format.sampleMimeType, decoderName, hdr, dropped, recoveries, errorCode);
    }

    private void prepare() {
        handler.removeCallbacks(vodStall);
        vodRecovery.clearDropWindow();
        openingAt = SystemClock.elapsedRealtime();
        firstFrameMs = -1;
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
        updateStage();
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
        if (!MainActivity.isTelevision(this)) overridePendingTransition(0, 0);
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        remember();
        state.putLong("position", position);
        state.putLong("duration", duration);
        state.putBoolean("resume", resume);
        state.putBoolean("vodLowered", vodRecovery.lowered());
        state.putBoolean("vodRestarted", vodRecovery.restarted());
        state.putInt("vodRecoveryHeight", recoveryHeight);
        state.putInt("vodRecoveries", recoveries);
        super.onSaveInstanceState(state);
    }

    @Override protected void onStop() {
        emitCheckpoint(true);
        remember();
        handler.removeCallbacksAndMessages(null);
        recoveryPending = false;
        controls.detach();
        video.setPlayer(null);
        player.release();
        player = null;
        super.onStop();
    }
}
