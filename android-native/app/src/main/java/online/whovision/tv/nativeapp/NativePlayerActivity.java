package online.whovision.tv.nativeapp;
import android.app.Activity;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.view.WindowManager;
import android.widget.Toast;
import androidx.media3.common.MediaItem;
import androidx.media3.common.Player;
import androidx.media3.common.PlaybackException;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.ui.PlayerView;

/** Native Media3 screen. Never launches an external browser or an installer. */
public final class NativePlayerActivity extends Activity {
    private PlayerView view;private ExoPlayer player;private long saved=0;private boolean failed=false;
    @Override public void onCreate(Bundle state){super.onCreate(state);view=new PlayerView(this);view.setBackgroundColor(android.graphics.Color.BLACK);view.setUseController(true);view.setControllerAutoShow(true);getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);setContentView(view);hideBars();if(state!=null)saved=state.getLong("position",0);}
    private void hideBars(){getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN|View.SYSTEM_UI_FLAG_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);}
    @Override public void onWindowFocusChanged(boolean focused){super.onWindowFocusChanged(focused);if(focused)hideBars();}
    @Override protected void onStart(){super.onStart();String value=getIntent().getStringExtra("url");Uri url=value==null?Uri.EMPTY:Uri.parse(value);if(!"https".equals(url.getScheme())||url.getHost()==null||url.getUserInfo()!=null){Toast.makeText(this,"Transmissão segura indisponível",Toast.LENGTH_LONG).show();finish();return;}player=new ExoPlayer.Builder(this).build();view.setPlayer(player);player.addListener(new Player.Listener(){@Override public void onPlayerError(PlaybackException error){if(!failed){failed=true;Toast.makeText(NativePlayerActivity.this,"Não foi possível reproduzir esta fonte.",Toast.LENGTH_LONG).show();}}});player.setMediaItem(MediaItem.fromUri(url));if(saved>0&&!getIntent().getBooleanExtra("live",false))player.seekTo(saved);player.setPlayWhenReady(true);player.prepare();view.requestFocus();}
    @Override public boolean dispatchKeyEvent(android.view.KeyEvent key){if(player!=null&&key.getAction()==android.view.KeyEvent.ACTION_DOWN){int code=key.getKeyCode();if(code==android.view.KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE){if(player.isPlaying())player.pause();else player.play();return true;}}return super.dispatchKeyEvent(key);}
    @Override protected void onStop(){if(player!=null){saved=player.getCurrentPosition();view.setPlayer(null);player.release();player=null;}super.onStop();}
    @Override protected void onSaveInstanceState(Bundle out){out.putLong("position",player==null?saved:player.getCurrentPosition());super.onSaveInstanceState(out);}
}
