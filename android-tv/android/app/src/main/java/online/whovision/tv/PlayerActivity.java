package online.whovision.tv;

import android.app.Activity;
import android.os.Bundle;
import android.widget.Toast;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import androidx.media3.common.MediaItem;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.ui.PlayerView;

public class PlayerActivity extends Activity {
    private PlayerView view;
    private ExoPlayer player;
    private long position;
    private boolean playWhenReady = true;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        view = new PlayerView(this);
        view.setKeepScreenOn(true);
        setContentView(view);
        view.requestFocus();
        WindowInsetsControllerCompat bars = WindowCompat.getInsetsController(getWindow(), view);
        bars.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        bars.hide(WindowInsetsCompat.Type.systemBars());
        if (state != null) {
            position = state.getLong("position");
            playWhenReady = state.getBoolean("play", true);
        }
    }

    @Override
    protected void onStart() {
        super.onStart();
        player = new ExoPlayer.Builder(this).build();
        view.setPlayer(player);
        player.addListener(new Player.Listener() {
            @Override
            public void onPlayerError(PlaybackException error) {
                Toast.makeText(PlayerActivity.this, "Não foi possível reproduzir o vídeo.", Toast.LENGTH_SHORT).show();
                finish();
            }

            @Override
            public void onPlaybackStateChanged(int state) {
                if (state == Player.STATE_ENDED) finish();
            }
        });
        player.setMediaItem(MediaItem.fromUri(getIntent().getData()), position);
        player.setPlayWhenReady(playWhenReady);
        player.prepare();
    }

    private void rememberPlayback() {
        if (player == null) return;
        position = player.isCurrentMediaItemLive() ? 0 : player.getCurrentPosition();
        playWhenReady = player.getPlayWhenReady();
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        rememberPlayback();
        state.putLong("position", position);
        state.putBoolean("play", playWhenReady);
        super.onSaveInstanceState(state);
    }

    @Override
    protected void onStop() {
        rememberPlayback();
        view.setPlayer(null);
        player.release();
        player = null;
        super.onStop();
    }
}
