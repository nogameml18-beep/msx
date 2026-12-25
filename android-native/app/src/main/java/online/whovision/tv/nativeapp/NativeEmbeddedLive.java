package online.whovision.tv.nativeapp;

import android.content.Context;
import android.net.Uri;
import android.os.Build;
import androidx.media3.common.AudioAttributes;
import androidx.media3.common.C;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.datasource.DefaultHttpDataSource;
import androidx.media3.datasource.ResolvingDataSource;
import androidx.media3.exoplayer.DefaultLoadControl;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector;
import androidx.media3.ui.PlayerView;

/** A single, authorized, native Media3 preview. Release before fullscreen or
 * background to avoid competing decoders/connections on older Fire TV. */
final class NativeEmbeddedLive {
    private ExoPlayer player;
    private PlayerView view;
    interface State {void changed(String status,boolean visible);}
    void open(Context context,PlayerView target,String url,String hint,NativePlaybackPrefs preferences,State state){
        close();if(!NativeMediaPolicy.https(url)){state.changed("Prévia indisponível",false);return;}
        view=target;
        try{
            DefaultHttpDataSource.Factory http=new DefaultHttpDataSource.Factory()
                .setAllowCrossProtocolRedirects(false).setConnectTimeoutMs(8000).setReadTimeoutMs(10000);
            ResolvingDataSource.Factory secure=new ResolvingDataSource.Factory(http,spec->{
                if(!NativeMediaPolicy.https(spec.uri.toString()))throw new java.io.IOException("Transmissão não segura");
                return spec;
            });
            DefaultTrackSelector selector=new DefaultTrackSelector(context);
            if(NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL)){
                selector.setParameters(selector.buildUponParameters().setMaxVideoSize(1920,1080)
                    .setMaxVideoFrameRate(30).setPreferredVideoMimeType(MimeTypes.VIDEO_H264)
                    .setExceedVideoConstraintsIfNecessary(false).setExceedRendererCapabilitiesIfNecessary(false));
            }
            int[] b=NativePlaybackPrefs.durations(preferences.effective(true),true);
            target.setResizeMode(preferences.cover()?androidx.media3.ui.AspectRatioFrameLayout.RESIZE_MODE_ZOOM:androidx.media3.ui.AspectRatioFrameLayout.RESIZE_MODE_FIT);
            DefaultLoadControl buffers=new DefaultLoadControl.Builder()
                .setBufferDurationsMs(b[0],b[1],b[2],b[3]).setPrioritizeTimeOverSizeThresholds(true).build();
            player=new ExoPlayer.Builder(context,new androidx.media3.exoplayer.DefaultRenderersFactory(context).setEnableDecoderFallback(true)).setTrackSelector(selector).setLoadControl(buffers)
                .setMediaSourceFactory(new DefaultMediaSourceFactory(secure))
                .setAudioAttributes(new AudioAttributes.Builder().setUsage(C.USAGE_MEDIA)
                    .setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(),true)
                .setHandleAudioBecomingNoisy(true).build();
            ExoPlayer active=player;target.setUseController(false);target.setPlayer(active);
            active.addListener(new Player.Listener(){
                @Override public void onPlaybackStateChanged(int value){
                    if(player!=active)return;
                    if(value==Player.STATE_READY&&active.isPlaying())state.changed("",true);
                    else if(value==Player.STATE_BUFFERING)state.changed("Carregando…",false);
                    else if(value==Player.STATE_ENDED)state.changed("Canal indisponível",false);
                }
                @Override public void onIsPlayingChanged(boolean playing){if(player==active&&playing)state.changed("",true);}
                @Override public void onPlayerError(PlaybackException error){
                    if(player==active)state.changed("Prévia indisponível · toque para assistir",false);
                }
            });
            MediaItem.Builder item=new MediaItem.Builder().setUri(Uri.parse(url));String format=NativeRecoveryPolicy.detectFormat(url,hint);
            if("m3u8".equals(format))item.setMimeType(MimeTypes.APPLICATION_M3U8);else if("ts".equals(format))item.setMimeType("video/mp2t");
            active.setMediaItem(item.build());active.prepare();active.play();
        }catch(RuntimeException error){close();state.changed("Prévia indisponível",false);}
    }
    void close(){
        if(view!=null){view.setPlayer(null);view=null;}
        if(player!=null){player.release();player=null;}
    }
}
