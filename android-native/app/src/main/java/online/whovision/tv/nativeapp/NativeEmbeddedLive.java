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
import androidx.media3.datasource.DataSource;
import androidx.media3.datasource.ResolvingDataSource;
import androidx.media3.exoplayer.DefaultLoadControl;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector;
import androidx.media3.ui.PlayerView;

/** One authorized preview. Its already rendered decoder may move between surfaces. */
final class NativeEmbeddedLive {
    private ExoPlayer player;
    private PlayerView view;
    private DefaultTrackSelector selector;
    private Player.Listener listener;
    private boolean firstFrame;
    private String bufferProfile;
    private static volatile DataSource.Factory previewTestSource;
    static void installTestSource(DataSource.Factory factory){if(!BuildConfig.DEBUG)throw new SecurityException("Instrumentação restrita");previewTestSource=factory;}
    static boolean hasTestSource(){return BuildConfig.DEBUG&&previewTestSource!=null;}
    static final class Handoff {
        final ExoPlayer player;final DefaultTrackSelector selector;final String bufferProfile;
        private PlayerView previousView;private boolean claimed,closed;
        Handoff(ExoPlayer p,DefaultTrackSelector s,PlayerView view,String buffer){player=p;selector=s;previousView=view;bufferProfile=buffer;}
        boolean matches(String url){MediaItem current=player.getCurrentMediaItem();return !closed&&!claimed&&current!=null&&current.localConfiguration!=null&&url!=null&&url.equals(current.localConfiguration.uri.toString())&&player.getPlayerError()==null;}
        boolean claim(PlayerView target){
            if(claimed||closed||target==null||player.getCurrentMediaItem()==null||player.getPlayerError()!=null)return false;
            try{PlayerView.switchTargetView(player,previousView,target);claimed=true;previousView=null;return true;}
            catch(RuntimeException failure){target.setPlayer(null);discard();return false;}
        }
        void discard(){if(claimed||closed)return;closed=true;if(previousView!=null){previousView.setPlayer(null);previousView=null;}player.release();}
    }
    boolean ready(){return player!=null&&view!=null&&firstFrame&&player.getPlaybackState()==Player.STATE_READY&&player.isPlaying()&&player.getCurrentMediaItem()!=null&&player.getPlayerError()==null;}
    Handoff take(){
        if(!ready())return null;
        Handoff transfer=new Handoff(player,selector,view,bufferProfile);
        if(listener!=null)player.removeListener(listener);
        player=null;selector=null;view=null;listener=null;firstFrame=false;return transfer;
    }
    interface State {void changed(String status,boolean visible);}
    void open(Context context,PlayerView target,String url,String hint,NativePlaybackPrefs preferences,State state){
        close();if(!NativeMediaPolicy.https(url)){state.changed("Prévia indisponível",false);return;}
        view=target;firstFrame=false;Context app=context.getApplicationContext();
        try{
            DefaultHttpDataSource.Factory http=new DefaultHttpDataSource.Factory()
                .setAllowCrossProtocolRedirects(false).setConnectTimeoutMs(8000).setReadTimeoutMs(10000);
            ResolvingDataSource.Factory secure=new ResolvingDataSource.Factory(http,spec->{
                if(!NativeMediaPolicy.https(spec.uri.toString()))throw new java.io.IOException("Transmissão não segura");
                return spec;
            });
            selector=new DefaultTrackSelector(app);
            if(NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL)){
                selector.setParameters(selector.buildUponParameters().setMaxVideoSize(1920,1080)
                    .setMaxVideoFrameRate(30).setPreferredVideoMimeType(MimeTypes.VIDEO_H264)
                    .setExceedVideoConstraintsIfNecessary(false).setExceedRendererCapabilitiesIfNecessary(false));
            }
            bufferProfile=preferences.effective(true);int[] b=NativePlaybackPrefs.durations(bufferProfile,true);
            target.setResizeMode(preferences.cover()?androidx.media3.ui.AspectRatioFrameLayout.RESIZE_MODE_ZOOM:androidx.media3.ui.AspectRatioFrameLayout.RESIZE_MODE_FIT);
            DefaultLoadControl buffers=new DefaultLoadControl.Builder()
                .setBufferDurationsMs(b[0],b[1],b[2],b[3]).setPrioritizeTimeOverSizeThresholds(true).build();
            player=new ExoPlayer.Builder(app,new androidx.media3.exoplayer.DefaultRenderersFactory(app).setEnableDecoderFallback(true)).setTrackSelector(selector).setLoadControl(buffers)
                .setMediaSourceFactory(new DefaultMediaSourceFactory(hasTestSource()?previewTestSource:secure))
                .setAudioAttributes(new AudioAttributes.Builder().setUsage(C.USAGE_MEDIA)
                    .setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(),true)
                .setHandleAudioBecomingNoisy(true).build();
            ExoPlayer active=player;target.setUseController(false);target.setPlayer(active);
            listener=new Player.Listener(){
                @Override public void onRenderedFirstFrame(){if(player==active)firstFrame=true;}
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
            };active.addListener(listener);
            MediaItem.Builder item=new MediaItem.Builder().setUri(Uri.parse(url));String format=NativeRecoveryPolicy.detectFormat(url,hint);
            if("m3u8".equals(format))item.setMimeType(MimeTypes.APPLICATION_M3U8);else if("ts".equals(format))item.setMimeType("video/mp2t");
            active.setMediaItem(item.build());active.prepare();active.play();
        }catch(RuntimeException error){close();state.changed("Prévia indisponível",false);}
    }
    void close(){
        if(view!=null){view.setPlayer(null);view=null;}
        if(player!=null){if(listener!=null)player.removeListener(listener);player.release();player=null;}selector=null;listener=null;firstFrame=false;
    }
}
