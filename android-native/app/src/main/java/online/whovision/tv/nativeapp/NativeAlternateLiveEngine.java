package online.whovision.tv.nativeapp;

import android.annotation.TargetApi;
import android.content.Context;
import android.graphics.Color;
import android.net.http.SslError;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.ParcelFileDescriptor;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.WebResourceRequest;
import android.webkit.ConsoleMessage;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONObject;
import org.json.JSONTokener;
import org.videolan.libvlc.LibVLC;
import org.videolan.libvlc.Media;
import org.videolan.libvlc.MediaPlayer;
import org.videolan.libvlc.interfaces.IMedia;
import org.videolan.libvlc.util.VLCVideoLayout;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.URL;
import java.util.Arrays;
import java.util.ArrayList;
import javax.net.ssl.SSLException;

/**
 * Real alternate LIVE engines; VOD stays on Media3. No credentials are sent
 * to a WebView JS bridge or VLC network stack. A single instance owns one
 * playback attempt, and close(Runnable) notifies after resource release:
 * caller closes the previous decoder before starting another.
 *
 * All public calls and callbacks are on the main thread; transport lives on
 * a worker. The snapshot is immutable, includes no media URL and is safe
 * for native OSD, diagnostics and player-presence. Null/unknown values are
 * not invented; -1 indicates unavailable size/measurement.
 */
abstract class NativeAlternateLiveEngine implements AutoCloseable {
    enum State {IDLE,CONNECTING,BUFFERING,PLAYING,PAUSED,ENDED,ERROR,CLOSED}
    interface Listener {void changed(Snapshot current);}
    static final class Snapshot {
        final String engine,format,errorCode;
        final State state;
        final int width,height,httpStatus,retryAfterSeconds;
        final float bufferPercent;
        final double bufferSeconds;
        /** Measured transfer throughput in bytes/sec, -1 when unknown/stale. */
        final long downloadBps;
        final int displayedFrames,lostFrames;
        Snapshot(String engine,String format,State state,int width,int height,
                 float bufferPercent,double bufferSeconds,String errorCode,int httpStatus,int retryAfterSeconds){
            this(engine,format,state,width,height,bufferPercent,bufferSeconds,errorCode,httpStatus,retryAfterSeconds,-1);
        }
        Snapshot(String engine,String format,State state,int width,int height,float bufferPercent,double bufferSeconds,String errorCode,int httpStatus,int retryAfterSeconds,long downloadBps){
            this(engine,format,state,width,height,bufferPercent,bufferSeconds,errorCode,httpStatus,retryAfterSeconds,downloadBps,-1,-1);
        }
        Snapshot(String engine,String format,State state,int width,int height,float bufferPercent,double bufferSeconds,String errorCode,int httpStatus,int retryAfterSeconds,long downloadBps,int displayedFrames,int lostFrames){
            this.downloadBps=downloadBps;this.displayedFrames=displayedFrames;this.lostFrames=lostFrames;
            this.engine=engine;this.format=format;this.state=state;this.width=width;this.height=height;
            this.bufferPercent=bufferPercent;this.bufferSeconds=bufferSeconds;this.errorCode=errorCode;
            this.httpStatus=httpStatus;this.retryAfterSeconds=retryAfterSeconds;
        }
        boolean isPlaying(){return state==State.PLAYING;}
        boolean isBuffering(){return state==State.CONNECTING||state==State.BUFFERING;}
    }
    final Handler ui=new Handler(Looper.getMainLooper());
    private final String engine;
    private volatile Snapshot current;
    private volatile long measuredDownloadBps=-1,downloadAt=0;
    private volatile int displayedFrames=-1,lostFrames=-1;
    Listener listener;
    volatile boolean closed,error;
    boolean desiredPlay=true,fill,opened;
    private boolean releaseDone;
    private final ArrayList<Runnable> releaseCallbacks=new ArrayList<>();
    NativeAlternateLiveEngine(String engine){
        this.engine=engine;current=new Snapshot(engine,"auto",State.IDLE,-1,-1,-1,-1,"",0,0);
    }
    static NativeAlternateLiveEngine create(Context context,String engine){
        if("vlc".equalsIgnoreCase(engine))return new VlcTs(context);
        if("web".equalsIgnoreCase(engine)){
            try{return new Html5(context);}
            catch(RuntimeException|LinkageError unavailable){
                if(webProviderMissing(unavailable))return new UnavailableWeb(context);
                throw unavailable;
            }
        }
        throw new IllegalArgumentException("Motor alternativo inválido");
    }
    private static boolean webProviderMissing(Throwable error){
        if(Build.VERSION.SDK_INT>=26)try{if(WebView.getCurrentWebViewPackage()==null)return true;}catch(RuntimeException ignored){}
        for(Throwable e=error;e!=null;e=e.getCause()){
            String name=e.getClass().getName(),message=e.getMessage();
            if(name.contains("MissingWebViewPackage")||message!=null&&(message.contains("No WebView installed")||message.contains("WebView is not available")||message.contains("WebView package is not installed")))return true;
            if(e.getCause()==e)break;
        }
        return false;
    }
    private static final class UnavailableWeb extends NativeAlternateLiveEngine {
        private final View placeholder;
        UnavailableWeb(Context context){super("web");placeholder=new View(context);placeholder.setBackgroundColor(Color.BLACK);}
        @Override View view(){return placeholder;}
        @Override void begin(String url,String format,int bufferMs){fail("WEBVIEW_UNAVAILABLE",0,0);}
        @Override void setPlayback(boolean play){}
        @Override void layoutFill(boolean fill){}
        @Override void dispose(Runnable done){ui.post(done);}
    }
    abstract View view();
    abstract void begin(String url,String format,int bufferMs);
    abstract void setPlayback(boolean enabled);
    abstract void layoutFill(boolean enabled);
    abstract void dispose(Runnable done);
    final Snapshot snapshot(){
        Snapshot s=current;long now=android.os.SystemClock.elapsedRealtime(),rate=!closed&&!error&&downloadAt>0&&now-downloadAt<=10000?measuredDownloadBps:-1;
        return new Snapshot(s.engine,s.format,s.state,s.width,s.height,s.bufferPercent,s.bufferSeconds,s.errorCode,s.httpStatus,s.retryAfterSeconds,rate,displayedFrames,lostFrames);
    }
    final void frameStats(int displayed,int lost){displayedFrames=displayed;lostFrames=lost;}
    final void downloadRate(long bytesPerSecond,long measuredAt){
        if(bytesPerSecond>0&&measuredAt>0&&!closed&&!error){measuredDownloadBps=bytesPerSecond;downloadAt=measuredAt;}
        else {measuredDownloadBps=-1;downloadAt=0;}
    }
    final void open(String authorizedHttpsUrl,String format,int bufferMs,Listener listener){
        if(closed||opened)throw new IllegalStateException("Motor já utilizado");
        opened=true;this.listener=listener;
        String f=NativeTsStreamPolicy.normalizeFormat(format);
        if("auto".equals(f))f=NativeTsStreamPolicy.formatFromUrl(authorizedHttpsUrl);
        update(f,State.CONNECTING,-1,-1,-1,-1);
        if(!NativeMediaPolicy.https(authorizedHttpsUrl)){
            fail("UNSAFE_URL",0,0);return;
        }
        begin(authorizedHttpsUrl,f,Math.max(500,Math.min(60000,bufferMs)));
    }
    /** In-process instrumentation only; no URL/Intent switch can enable this in a release APK. */
    final void openTestTs(InputStream syntheticTs,int bufferMs,Listener listener){
        if(!BuildConfig.DEBUG)throw new SecurityException("Instrumentação restrita");
        if(!(this instanceof VlcTs)||opened||closed||syntheticTs==null)throw new IllegalStateException("Fixture inválida");
        opened=true;this.listener=listener;update("ts",State.CONNECTING,-1,-1,-1,-1);
        ((VlcTs)this).beginFixture(syntheticTs,Math.max(500,Math.min(60000,bufferMs)));
    }
    /** Only packaged/in-memory synthetic video assets; unknown fixture paths are blocked. */
    final void openTestWeb(java.util.Map<String,byte[]> assets,String entry,String format,int bufferMs,Listener listener){
        if(!BuildConfig.DEBUG)throw new SecurityException("Instrumentação restrita");
        if(!(this instanceof Html5)&&!(this instanceof UnavailableWeb)||opened||closed||assets==null||entry==null||!assets.containsKey(entry))throw new IllegalStateException("Fixture inválida");
        opened=true;this.listener=listener;String f=NativeTsStreamPolicy.normalizeFormat(format);update(f,State.CONNECTING,-1,-1,-1,-1);
        if(this instanceof UnavailableWeb){fail("WEBVIEW_UNAVAILABLE",0,0);return;}
        ((Html5)this).beginFixture(assets,entry,f,Math.max(500,Math.min(60000,bufferMs)));
    }
    final void pause(){
        if(closed||error)return;desiredPlay=false;setPlayback(false);
    }
    final void resume(){
        if(closed||error)return;desiredPlay=true;setPlayback(true);
    }
    final void setFill(boolean enabled){fill=enabled;if(!closed&&!error)layoutFill(enabled);}
    final void update(String format,State state,int width,int height,float percent,double seconds){
        if(closed||error)return;
        // Dimensions and buffer measurements are queryable only when the actual
        // engine reports them. Retain the latest genuine dimensions during rebuffer.
        Snapshot before=current;current=new Snapshot(engine,format,state,width>0?width:before.width,height>0?height:before.height,
            percent>=0&&percent<=100?percent:-1,seconds>=0&&!Double.isNaN(seconds)&&!Double.isInfinite(seconds)?seconds:-1,"",0,0);
        notifyListener();
    }
    final void fail(String code,int status,int retry){
        if(closed||error)return;error=true;Snapshot before=current;
        current=new Snapshot(engine,before.format,State.ERROR,before.width,before.height,-1,-1,code,status,Math.max(0,retry));
        notifyListener();
    }
    private void notifyListener(){Listener l=listener;if(l!=null)l.changed(snapshot());}
    @Override public final void close(){close(null);}
    final void close(Runnable after){
        if(after!=null){if(releaseDone){ui.post(after);return;}releaseCallbacks.add(after);}
        if(closed)return;
        closed=true;Snapshot old=current;current=new Snapshot(engine,old.format,State.CLOSED,old.width,old.height,-1,-1,"",0,0);
        listener=null;
        dispose(()->{
            if(releaseDone)return;releaseDone=true;
            ArrayList<Runnable> callbacks=new ArrayList<>(releaseCallbacks);releaseCallbacks.clear();
            for(Runnable callback:callbacks)callback.run();
        });
    }
    static int retrySeconds(String value){
        if(value==null)return 0;return (int)Math.min(Integer.MAX_VALUE,Math.max(1L,NativeRecoveryPolicy.vodRetryDelayMs(value)/1000L));
    }

    /** VLC never sees a network locator. The Java HTTPS transport validates
     * redirects, refuses non-TS data, and feeds a bounded OS pipe. No relay,
     * local TCP listener, credential injection or arbitrary VLC options.
     */
    private static final class VlcTs extends NativeAlternateLiveEngine {
        private final Context context;
        private final VLCVideoLayout video;
        private final Object lock=new Object();
        private volatile HttpURLConnection connection;
        private volatile ParcelFileDescriptor reader,writer;
        private volatile Thread transport;
        private LibVLC lib;
        private MediaPlayer player;
        private boolean closingTransport,everPlaying;
        private int actualDisplayed=-1;
        private final Runnable pollFrames=new Runnable(){public void run(){
            if(closed||error||player==null||snapshot().state==State.ENDED)return;
            if(desiredPlay&&player.isPlaying())report(State.PLAYING,-1);
            ui.postDelayed(this,everPlaying?1000:250);
        }};
        private final Runnable watchdog=()->{if(!closed&&!error&&!everPlaying&&desiredPlay){abortTransport();fail("VLC_START_TIMEOUT",0,0);}};
        VlcTs(Context context){
            super("vlc");this.context=context.getApplicationContext();
            video=new VLCVideoLayout(context);video.setBackgroundColor(Color.BLACK);
        }
        @Override View view(){return video;}
        @Override void begin(String url,String format,int bufferMs){
            if("hls".equals(format)){fail("VLC_NEEDS_TS",0,0);return;}
            transport=new Thread(()->stream(url,bufferMs,null),"wv-live-ts-https");
            transport.setDaemon(true);transport.start();ui.postDelayed(watchdog,20000);
        }
        private void beginFixture(InputStream input,int bufferMs){
            transport=new Thread(()->stream(null,bufferMs,input),"wv-live-ts-fixture");
            transport.setDaemon(true);transport.start();ui.postDelayed(watchdog,20000);
        }
        private static boolean publicHost(String host)throws IOException {
            if(host==null||host.isEmpty()||host.equalsIgnoreCase("localhost")||host.toLowerCase(java.util.Locale.ROOT).endsWith(".local"))return false;
            InetAddress[] addresses=InetAddress.getAllByName(host);
            if(addresses.length==0)return false;
            for(InetAddress a:addresses){
                if(a.isAnyLocalAddress()||a.isLoopbackAddress()||a.isLinkLocalAddress()||a.isSiteLocalAddress()||a.isMulticastAddress())return false;
                byte[] b=a.getAddress();
                if(b.length==4){
                    int first=b[0]&255,second=b[1]&255;
                    if(first==0||first==127||(first==100&&second>=64&&second<=127)||first>=224)return false;
                }else if(b.length==16&&((b[0]&0xfe)==0xfc))return false;
            }
            return true;
        }
        private static final class StatusFailure extends IOException {
            final int status,retry;
            StatusFailure(int status,int retry){super("http_status");this.status=status;this.retry=retry;}
        }
        private HttpURLConnection connect(String source)throws IOException {
            URL url=new URL(source);
            for(int hop=0;hop<=4;hop++){
                if(closed||!NativeMediaPolicy.https(url.toExternalForm())||!publicHost(url.getHost()))throw new IOException("unsafe_url");
                HttpURLConnection c=(HttpURLConnection)url.openConnection();
                synchronized(lock){if(closingTransport){c.disconnect();throw new IOException("cancelled");}connection=c;}
                c.setInstanceFollowRedirects(false);c.setConnectTimeout(8000);c.setReadTimeout(15000);c.setUseCaches(false);
                c.setRequestProperty("Accept","video/mp2t,application/octet-stream;q=0.9,*/*;q=0.1");c.setRequestProperty("Accept-Encoding","identity");
                int status=c.getResponseCode();
                if(status==301||status==302||status==303||status==307||status==308){
                    String location=c.getHeaderField("Location");c.disconnect();connection=null;
                    if(hop>=4)throw new IOException("unsafe_redirect");
                    url=NativeTsStreamPolicy.redirect(url,location);continue;
                }
                if(status<200||status>=300){int retry=retrySeconds(c.getHeaderField("Retry-After"));c.disconnect();throw new StatusFailure(status,retry);}
                return c;
            }
            throw new IOException("unsafe_redirect");
        }
        private void stream(String authorizedUrl,int bufferMs,InputStream fixture){
            ParcelFileDescriptor[] pair=null;LibVLC createdLib=null;MediaPlayer createdPlayer=null;
            boolean ownershipPosted=false;String stage="transport";
            try{
                HttpURLConnection c=fixture==null?connect(authorizedUrl):null;
                try(InputStream input=fixture==null?c.getInputStream():fixture){
                    byte[] initial=new byte[4096];int count=NativeTsStreamPolicy.readHeader(input,initial);
                    if(!NativeTsStreamPolicy.isTsHeader(initial,count)){
                        ui.post(()->fail("NOT_MPEG_TS",0,0));return;
                    }
                    if(closed)return;
                    pair=ParcelFileDescriptor.createPipe();
                    synchronized(lock){
                        if(closingTransport){pair[0].close();pair[1].close();return;}
                        reader=pair[0];writer=pair[1];
                    }
                    // Heavy native initialization off UI; the actual vout is attached
                    // to the visible VLCVideoLayout on Android's main looper.
                    stage="create_lib";
                    // LibVLC adds platform defaults to the supplied list.
                    createdLib=new LibVLC(context,new ArrayList<>(Arrays.asList("--quiet","--no-video-title-show","--stats")));
                    stage="create_player";createdPlayer=new MediaPlayer(createdLib);
                    stage="media_fd";Media media=new Media(createdLib,pair[0].getFileDescriptor());
                    try{
                        media.setHWDecoderEnabled(true,false);
                        media.addOption(":demux=ts");
                        media.addOption(":file-caching="+bufferMs);
                        media.addOption(":live-caching="+bufferMs);
                        media.addOption(":network-caching="+bufferMs);
                        stage="set_media";createdPlayer.setMedia(media);
                    }finally{media.release();}
                    final LibVLC nextLib=createdLib;final MediaPlayer nextPlayer=createdPlayer;
                    ownershipPosted=true;
                    ui.post(()->install(nextLib,nextPlayer));
                    try(OutputStream output=new ParcelFileDescriptor.AutoCloseOutputStream(pair[1])){
                        output.write(initial,0,count);
                        byte[] block=new byte[32768];int n;
                        long sampleAt=android.os.SystemClock.elapsedRealtime(),sampleBytes=0;
                        while(!closed&&(n=input.read(block))>=0){if(n>0){
                            output.write(block,0,n);
                            // Actual bytes delivered through the pipe per elapsed
                            // time (includes backpressure; not link capacity).
                            if(fixture==null){
                                sampleBytes+=n;long now=android.os.SystemClock.elapsedRealtime(),elapsed=now-sampleAt;
                                if(elapsed>=1000){downloadRate(Math.round(sampleBytes*1000.0/elapsed),now);sampleAt=now;sampleBytes=0;}
                            }
                        }}
                    }
                }finally{if(c!=null)c.disconnect();}
            }catch(StatusFailure e){ui.post(()->fail(e.status==429?"RATE_LIMITED":"HTTP_STATUS",e.status,e.retry));}
            catch(SSLException e){ui.post(()->fail("TLS",0,0));}
            catch(LinkageError|RuntimeException e){android.util.Log.w("WVAltEngine","vlc stage="+stage+" error="+e.getClass().getSimpleName());ui.post(()->fail("VLC_UNAVAILABLE",0,0));}
            catch(IOException e){if(!closed){String code="unsafe_url".equals(e.getMessage())||"unsafe_redirect".equals(e.getMessage())?"UNSAFE_URL":"NETWORK";ui.post(()->fail(code,0,0));}}
            finally{
                if(!ownershipPosted){releaseDetached(createdPlayer,createdLib);closeDescriptors();}
                synchronized(lock){writer=null;connection=null;}
            }
        }
        private void install(LibVLC nextLib,MediaPlayer next){
            if(closed||error){releaseAsync(next,nextLib,()->{});return;}
            lib=nextLib;player=next;
            try{
                next.attachViews(video,null,false,true);
                next.setEventListener(event->ui.post(()->{
                    if(closed||error||player!=next)return;
                    switch(event.type){
                        case MediaPlayer.Event.Buffering:
                            if(desiredPlay){
                                float pc=event.getBuffering();
                                report(next.isPlaying()?State.PLAYING:State.BUFFERING,pc);
                            }break;
                        case MediaPlayer.Event.Playing:
                            if(!desiredPlay){next.pause();report(State.PAUSED,-1);}
                            else report(State.PLAYING,-1);break;
                        case MediaPlayer.Event.Paused:report(State.PAUSED,-1);break;
                        case MediaPlayer.Event.EndReached:report(State.ENDED,-1);break;
                        case MediaPlayer.Event.EncounteredError:
                            abortTransport();fail("VLC_PLAYBACK",0,0);break;
                        case MediaPlayer.Event.Vout:
                            report(snapshot().state,snapshot().bufferPercent);break;
                    }
                }));
                layoutFill(fill);
                report(desiredPlay?State.BUFFERING:State.PAUSED,0);
                if(desiredPlay)next.play();ui.postDelayed(pollFrames,250);
            }catch(LinkageError|RuntimeException e){android.util.Log.w("WVAltEngine","vlc stage=attach error="+e.getClass().getSimpleName());abortTransport();fail("VLC_START",0,0);}
        }
        private void report(State state,float percent){
            int width=-1,height=-1;
            try{if(player!=null){
                IMedia media=player.getMedia();
                if(media!=null)try{
                    IMedia.Stats stats=media.getStats();
                    if(stats!=null){actualDisplayed=stats.displayedPictures;frameStats(actualDisplayed,stats.lostPictures);}
                }finally{media.release();}
                // A stream through a non-seekable descriptor may never have parsed
                // track metadata. Unknown dimensions are honest, not an error.
                if(everPlaying){IMedia.VideoTrack t=player.getCurrentVideoTrack();if(t!=null){width=t.width;height=t.height;}}
            }}catch(RuntimeException ignored){}
            if(state==State.PLAYING&&!everPlaying){
                if(actualDisplayed>0){everPlaying=true;ui.removeCallbacks(watchdog);android.util.Log.i("WVAltEngine","vlc rendered frames="+actualDisplayed);}
                else state=State.BUFFERING;
            }
            update("ts",state,width,height,percent,-1);
        }
        @Override void setPlayback(boolean enabled){
            if(player==null)return;
            try{if(enabled)player.play();else player.pause();}catch(RuntimeException e){abortTransport();fail("VLC_PLAYBACK",0,0);}
        }
        @Override void layoutFill(boolean enabled){
            if(player==null)return;
            try{player.setVideoScale(enabled?MediaPlayer.ScaleType.SURFACE_FIT_SCREEN:MediaPlayer.ScaleType.SURFACE_BEST_FIT);}catch(RuntimeException ignored){}
        }
        private void closeDescriptors(){
            ParcelFileDescriptor r,w;synchronized(lock){r=reader;reader=null;w=writer;writer=null;}
            if(w!=null)try{w.close();}catch(IOException ignored){}
            if(r!=null)try{r.close();}catch(IOException ignored){}
        }
        private void abortTransport(){
            HttpURLConnection c; synchronized(lock){closingTransport=true;c=connection;connection=null;}
            // Closing the writer first ends or unblocks the decoder before stop.
            closeDescriptors();
            if(c!=null){Thread unblock=new Thread(c::disconnect,"wv-vlc-disconnect");unblock.setDaemon(true);unblock.start();}
            Thread worker=transport;if(worker!=null)worker.interrupt();
        }
        private static void releaseDetached(MediaPlayer player,LibVLC lib){
            if(player!=null){try{player.stop();}catch(Exception ignored){}try{player.release();}catch(Exception ignored){}}
            if(lib!=null)try{lib.release();}catch(Exception ignored){}
        }
        private void releaseAsync(MediaPlayer old,LibVLC oldLib,Runnable done){
            Thread thread=new Thread(()->{try{releaseDetached(old,oldLib);Thread stream=transport;if(stream!=null&&stream!=Thread.currentThread())try{stream.join(2000);}catch(InterruptedException ignored){Thread.currentThread().interrupt();}}finally{ui.post(done);}},"wv-vlc-release");
            thread.setDaemon(true);thread.start();
        }
        @Override void dispose(Runnable done){
            ui.removeCallbacks(watchdog);ui.removeCallbacks(pollFrames);abortTransport();MediaPlayer old=player;LibVLC oldLib=lib;player=null;lib=null;
            if(old!=null){try{old.setEventListener(null);}catch(RuntimeException ignored){}try{old.detachViews();}catch(RuntimeException ignored){}}
            releaseAsync(old,oldLib,done);
        }
    }

    /**
     * Local HTML5 page, not the app's web portal. No JavascriptInterface,
     * credentials, cookie handoff, downloadable code or external navigation.
     * Only the authorized HTTPS media origin may load subresources. Old
     * WebViews with no actual HLS or TS capability fail honestly.
     */
    private static final class Html5 extends NativeAlternateLiveEngine {
        private static final String LOCAL="https://appassets.androidplatform.net/wv-live/index.html";
        private final WebView web;
        private volatile String source,mediaOrigin,selectedFormat;
        private volatile java.util.Map<String,byte[]> fixtureAssets;
        private static final String STATIC="https://appassets.androidplatform.net/wv-live/";
        private static final String FIXTURE="https://appassets.androidplatform.net/wv-fixture/";
        private boolean pageReady,everPlaying,rendererGone;
        private long startMs,bufferSince;
        Html5(Context context){
            super("web");web=new WebView(context);web.setBackgroundColor(Color.BLACK);
            WebSettings s=web.getSettings();s.setJavaScriptEnabled(true);
            s.setAllowFileAccess(false);s.setAllowContentAccess(false);
            s.setAllowFileAccessFromFileURLs(false);s.setAllowUniversalAccessFromFileURLs(false);
            s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);s.setDomStorageEnabled(false);
            s.setJavaScriptCanOpenWindowsAutomatically(false);s.setSupportMultipleWindows(false);
            s.setMediaPlaybackRequiresUserGesture(false);s.setCacheMode(WebSettings.LOAD_NO_CACHE);
            CookieManager.getInstance().setAcceptThirdPartyCookies(web,false);
            web.setWebViewClient(Build.VERSION.SDK_INT>=26?new ModernClient():new SafeClient());
            web.setWebChromeClient(new WebChromeClient(){
                @Override public boolean onConsoleMessage(ConsoleMessage message){
                    // Never log raw browser messages or source URLs.
                    if(message.messageLevel()==ConsoleMessage.MessageLevel.ERROR){
                        String category="error",raw=message.message();
                        for(String name:new String[]{"SyntaxError","TypeError","ReferenceError","NotSupportedError"})if(raw!=null&&raw.contains(name)){category=name;break;}
                        android.util.Log.w("WVAltEngine","web console "+category+" line="+message.lineNumber());
                    }
                    return true;
                }
            });
        }
        @Override View view(){return web;}
        @Override void begin(String url,String format,int bufferMs){
            if("auto".equals(format)){fail("WEB_FORMAT_UNKNOWN",0,0);return;}
            try{mediaOrigin=NativeTsStreamPolicy.origin(url);}catch(IOException e){fail("UNSAFE_URL",0,0);return;}
            source=url;selectedFormat=format;startMs=android.os.SystemClock.elapsedRealtime();
            loadPage(bufferMs);
        }
        void beginFixture(java.util.Map<String,byte[]> assets,String entry,String format,int bufferMs){
            if(!entry.matches("[A-Za-z0-9_.-]{1,100}")||entry.contains("..")){fail("BAD_FIXTURE",0,0);return;}
            fixtureAssets=new java.util.HashMap<>(assets);mediaOrigin="https://appassets.androidplatform.net";source=FIXTURE+entry;selectedFormat=format;startMs=android.os.SystemClock.elapsedRealtime();loadPage(bufferMs);
        }
        private void loadPage(int bufferMs){
            // Origin formatted from URI host + port, no path/query data in CSP.
            String html="<!doctype html><html><head><meta charset='utf-8'>"
                +"<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; script-src 'unsafe-inline' https://appassets.androidplatform.net; style-src 'unsafe-inline'; media-src blob: "+mediaOrigin+"; connect-src "+mediaOrigin+"; object-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'\">"
                +"<meta name='viewport' content='width=device-width,initial-scale=1'>"
                +"<style>html,body{margin:0;background:#000;width:100%;height:100%;overflow:hidden}video{width:100%;height:100%;object-fit:contain;background:#000}</style></head>"
                +"<body><video id='v' playsinline webkit-playsinline preload='auto'></video><script src='"+STATIC+"hls.min.js'></script><script src='"+STATIC+"mpegts.min.js'></script><script>"
                +"var v=document.getElementById('v'),state='connecting',err='',started=false,hls=null,ts=null,http=0,networkMode='html5',download=-1,downloadAt=0;var requestedBuffer="+Math.max(1,bufferMs/1000)+";"
                +"function failure(code,status){state='error';err=code;http=(typeof status==='number'&&status>=100&&status<=599)?status:0;shutdown()}"
                +"function shutdown(){try{if(hls){hls.destroy();hls=null}if(ts){ts.unload();ts.detachMediaElement();ts.destroy();ts=null}v.pause();v.removeAttribute('src');v.load()}catch(_){}}"
                +"var streamIOResult=null;function streamIO(){if(streamIOResult!==null)return streamIOResult;if(typeof fetch==='function'&&typeof ReadableStream!=='undefined')return streamIOResult=true;try{var x=new XMLHttpRequest();x.open('GET',location.href,true);x.responseType='moz-chunked-arraybuffer';return streamIOResult=x.responseType==='moz-chunked-arraybuffer'}catch(_){return streamIOResult=false}}"
                +"function go(url,fmt){var mime=fmt==='hls'?'application/x-mpegURL':'video/mp2t';var support=v.canPlayType(mime);if(fmt==='hls'&&!support)support=v.canPlayType('application/vnd.apple.mpegurl');state='buffering';"
                +"if(fmt==='hls'&&window.Hls&&Hls.isSupported()){networkMode='hls.js';var policy={default:{maxTimeToFirstByteMs:8000,maxLoadTimeMs:20000,timeoutRetry:null,errorRetry:null}};hls=new Hls({enableWorker:false,maxBufferLength:requestedBuffer,maxMaxBufferLength:Math.max(requestedBuffer,requestedBuffer*2),manifestLoadPolicy:policy,playlistLoadPolicy:policy,fragLoadPolicy:policy,keyLoadPolicy:policy});hls.on(Hls.Events.MEDIA_ATTACHED,function(){hls.loadSource(url)});hls.on(Hls.Events.MANIFEST_PARSED,function(){playVideo()});hls.on(Hls.Events.FRAG_LOADED,function(_,d){try{var s=d.stats||d.frag.stats,l=s.loading;if(s.loaded>0&&l&&l.end>l.start){download=Math.round(s.loaded*1000/(l.end-l.start));downloadAt=Date.now()}}catch(_){}});hls.on(Hls.Events.ERROR,function(_,e){if(e&&e.fatal)failure('WEB_HLS_ERROR',e.response&&e.response.code)});hls.attachMedia(v);return}"
                +"if(fmt==='ts'){if(!window.mpegts){failure('WEB_ASSET_UNAVAILABLE',0);return}try{if(!mpegts.isSupported()||!streamIO()||!mpegts.getFeatureList().mseLivePlayback){failure('WEB_TS_MSE_UNAVAILABLE',0);return}}catch(_){failure('WEB_TS_CAPABILITY_ERROR',0);return}networkMode='mpegts.js';try{ts=mpegts.createPlayer({type:'mpegts',isLive:true,url:url},{enableWorker:false,enableStashBuffer:true});ts.on(mpegts.Events.ERROR,function(_,__,info){failure('WEB_TS_ERROR',info&&info.code)});ts.attachMediaElement(v);ts.load();playVideo();return}catch(_){failure('WEB_TS_ERROR',0);return}}"
                +"if(!support){if(window.MediaSource&&((fmt==='hls'&&!window.Hls)||(fmt==='ts'&&!window.mpegts)))failure('WEB_ASSET_UNAVAILABLE',0);else failure('WEB_UNSUPPORTED',0);return}v.src=url;playVideo()}"
                +"function playVideo(){try{var p=v.play();if(p&&p.catch)p.catch(function(){if(state!=='error')failure('WEB_PLAY_REJECTED',0)})}catch(_){if(state!=='error')failure('WEB_PLAY_REJECTED',0)}}"
                +"v.addEventListener('playing',function(){if(state!=='error'){started=true;state='playing'}});v.addEventListener('waiting',function(){if(state!=='error')state='buffering'});"
                +"v.addEventListener('stalled',function(){if(state!=='error')state='buffering'});v.addEventListener('pause',function(){if(started&&state!=='error')state='paused'});"
                +"v.addEventListener('ended',function(){if(state!=='error')state='ended'});v.addEventListener('error',function(){if(state!=='error')failure('WEB_MEDIA_ERROR_'+(v.error?v.error.code:0),0)});"
                +"var presented=0;if(typeof v.requestVideoFrameCallback==='function'){var frame=function(){presented++;v.requestVideoFrameCallback(frame)};v.requestVideoFrameCallback(frame)};"
                +"function frames(){if(presented>0)return presented;try{if(typeof v.getVideoPlaybackQuality==='function'){var q=v.getVideoPlaybackQuality();return Math.max(0,q.totalVideoFrames-q.droppedVideoFrames-1)}}catch(_){}return -1}"
                +"function status(){var b=-1;try{for(var i=0;i<v.buffered.length;i++){if(v.currentTime>=v.buffered.start(i)&&v.currentTime<=v.buffered.end(i)){b=v.buffered.end(i)-v.currentTime;break}}}catch(_){}return JSON.stringify({state:state,error:err,http:http,w:v.videoWidth||0,h:v.videoHeight||0,buffer:b,frames:frames(),networkMode:networkMode,mse:typeof MediaSource!=='undefined',streamIO:streamIO(),tsLib:!!window.mpegts,hlsLib:!!window.Hls,ready:v.readyState,net:v.networkState,download:download,downloadAge:downloadAt>0?Date.now()-downloadAt:-1})}"
                +"function fit(on){v.style.objectFit=on?'cover':'contain'}"
                +"</script></body></html>";
            web.loadDataWithBaseURL(LOCAL,html,"text/html","UTF-8",null);
            ui.postDelayed(tick,300);
        }
        private final Runnable tick=new Runnable(){@Override public void run(){
            if(closed||error)return;
            if(!pageReady){
                if(android.os.SystemClock.elapsedRealtime()-startMs>15000){fail("WEB_START_TIMEOUT",0,0);return;}
                ui.postDelayed(this,300);return;
            }
            web.evaluateJavascript("status()",value->{
                if(closed||error)return;
                try{
                    Object decoded=new JSONTokener(value).nextValue();
                    if(decoded instanceof String){
                        JSONObject data=new JSONObject((String)decoded);String state=data.optString("state");
                        if("error".equals(state)){
                            logWebState(data);
                            String code=data.optString("error","WEB_MEDIA_ERROR");
                            if(!code.matches("WEB_(UNSUPPORTED|ASSET_UNAVAILABLE|PLAY_REJECTED|MEDIA_ERROR_[0-9]+|HLS_ERROR|TS_ERROR|TS_MSE_UNAVAILABLE|TS_CAPABILITY_ERROR|JS_ERROR)"))code="WEB_MEDIA_ERROR";
                            int http=data.optInt("http",0);if(http<100||http>599)http=0;
                            fail(http==429?"RATE_LIMITED":code,http,0);return;
                        }
                        State shown="playing".equals(state)?State.PLAYING:"paused".equals(state)?State.PAUSED:
                            "ended".equals(state)?State.ENDED:"buffering".equals(state)?State.BUFFERING:State.CONNECTING;
                        long now=android.os.SystemClock.elapsedRealtime();
                        if(shown==State.PLAYING){everPlaying=true;bufferSince=0;}
                        else if(shown==State.BUFFERING||shown==State.CONNECTING){
                            if(bufferSince==0)bufferSince=now;
                            if(desiredPlay&&((!everPlaying&&now-startMs>20000)||(everPlaying&&now-bufferSince>30000))){
                                logWebState(data);web.evaluateJavascript("shutdown()",ignored->{});
                                fail(everPlaying?"WEB_STALL_TIMEOUT":"WEB_START_TIMEOUT",0,0);return;
                            }
                        }else bufferSince=0;
                        long age=data.optLong("downloadAge",-1),rate=data.optLong("download",-1);
                        if(fixtureAssets==null&&rate>0&&age>=0&&age<=10000)downloadRate(rate,now-age);else downloadRate(-1,0);
                        frameStats(data.optInt("frames",-1),-1);
                        update(selectedFormat,shown,data.optInt("w"),data.optInt("h"),-1,data.optDouble("buffer",-1));
                    }
                }catch(Exception ignored){}
                ui.postDelayed(this,500);
            });
        }};
        private static void logWebState(JSONObject data){
            String mode=data.optString("networkMode");
            if(!"html5".equals(mode)&&!"hls.js".equals(mode)&&!"mpegts.js".equals(mode))mode="unknown";
            android.util.Log.w("WVAltEngine","web mode="+mode+" mse="+data.optBoolean("mse")+" streamIO="+data.optBoolean("streamIO")+" tsLib="+data.optBoolean("tsLib")+" hlsLib="+data.optBoolean("hlsLib")+" ready="+data.optInt("ready",-1)+" network="+data.optInt("net",-1));
        }
        private boolean allowed(String raw){
            if(LOCAL.equals(raw))return true;
            if(fixtureAssets!=null)return false; // fixture can never reach network
            if(mediaOrigin==null)return false;
            try{return mediaOrigin.equals(NativeTsStreamPolicy.origin(raw));}catch(IOException e){return false;}
        }
        private class SafeClient extends WebViewClient {
            @Override public boolean shouldOverrideUrlLoading(WebView view,String url){return true;}
            @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest request){return true;}
            @Override public WebResourceResponse shouldInterceptRequest(WebView view,WebResourceRequest request){
                return intercept(request.getUrl().toString());
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view,String url){
                return intercept(url);
            }
            @Override public void onReceivedSslError(WebView view,SslErrorHandler handler,SslError e){handler.cancel();if(!closed)fail("TLS",0,0);}
            @Override public void onPageFinished(WebView view,String url){
                if(closed||error||pageReady||!LOCAL.equals(url))return;
                pageReady=true;
                // No HTML concatenation of the source; quote into argument to trusted local code.
                web.evaluateJavascript("try{go("+JSONObject.quote(source)+","+JSONObject.quote(selectedFormat)+");fit("+fill+")}catch(e){if(typeof failure==='function')failure('WEB_JS_ERROR',0)}",ignored->{});
            }
            private WebResourceResponse intercept(String url){
                if(url.equals(STATIC+"hls.min.js")||url.equals(STATIC+"mpegts.min.js")){
                    String file=url.substring(STATIC.length());
                    try{return new WebResourceResponse("application/javascript","UTF-8",web.getContext().getAssets().open("wv-live/"+file));}
                    catch(IOException unavailable){return denied();}
                }
                if(fixtureAssets!=null&&url.startsWith(FIXTURE)){
                    String key=url.substring(FIXTURE.length());byte[] bytes=fixtureAssets.get(key);
                    if(bytes==null||key.contains("..")||!key.matches("[A-Za-z0-9_.-]{1,100}"))return denied();
                    String mime=key.endsWith(".m3u8")?"application/vnd.apple.mpegurl":key.endsWith(".ts")?"video/mp2t":"video/mp4";
                    return new WebResourceResponse(mime,null,new ByteArrayInputStream(bytes));
                }
                return allowed(url)?null:denied();
            }
            private WebResourceResponse denied(){return new WebResourceResponse("text/plain","UTF-8",new ByteArrayInputStream(new byte[0]));}
        }
        @TargetApi(26) private final class ModernClient extends SafeClient {
            @Override public boolean onRenderProcessGone(WebView view,RenderProcessGoneDetail detail){
                pageReady=false;rendererGone=true;
                try{if(web.getParent() instanceof ViewGroup)((ViewGroup)web.getParent()).removeView(web);web.destroy();}catch(RuntimeException ignored){}
                fail("WEB_RENDERER_GONE",0,0);return true;
            }
        }
        @Override void setPlayback(boolean enabled){
            if(pageReady)web.evaluateJavascript(enabled?"playVideo()":"v.pause()",ignored->{});
        }
        @Override void layoutFill(boolean enabled){if(pageReady)web.evaluateJavascript("fit("+enabled+")",ignored->{});}
        @Override void dispose(Runnable done){
            ui.removeCallbacks(tick);source=null;mediaOrigin=null;fixtureAssets=null;
            try{if(!rendererGone){web.stopLoading();web.setWebViewClient(new WebViewClient());if(web.getParent() instanceof ViewGroup)((ViewGroup)web.getParent()).removeView(web);web.destroy();}}
            catch(RuntimeException ignored){}
            ui.post(done);
        }
    }
}
