package online.whovision.tv.nativeapp;

import java.util.Objects;
import java.util.UUID;
import java.util.concurrent.*;
import org.json.JSONObject;

/** Real, best-effort native playback monitoring. No stream URL or credentials
 * ever enter the event. One shared worker keeps preview stop ordered before
 * a new fullscreen heartbeat; bounded queue and short request timeout prevent
 * an unavailable monitoring service from slowing the player.
 */
final class NativePlayerPresence {
    static final String PATH="/api/device/player-presence";
    static final long HEARTBEAT_SECONDS=15L;
    enum Surface {
        PREVIEW("preview"), FULLSCREEN("fullscreen"), VOD("vod");
        final String wire; Surface(String wire){this.wire=wire;}
    }
    interface Transport {boolean post(String path,String bearer,String body);}
    interface TokenSupplier {String token();}
    private static final ThreadPoolExecutor NETWORK=new ThreadPoolExecutor(1,1,30,TimeUnit.SECONDS,
        new ArrayBlockingQueue<Runnable>(8),r->{Thread t=new Thread(r,"wv-presence-http");t.setDaemon(true);return t;},new ThreadPoolExecutor.DiscardOldestPolicy());
    static {NETWORK.allowCoreThreadTimeOut(true);}
    private final ScheduledExecutorService scheduler=Executors.newSingleThreadScheduledExecutor(r->{Thread t=new Thread(r,"wv-player-presence");t.setDaemon(true);return t;});
    private final Transport transport;private final TokenSupplier tokens;
    private final String platform,appVersion,session=UUID.randomUUID().toString().replace("-","");
    private ScheduledFuture<?> ticker;
    private String profile="principal",state="idle",kind,title,seriesTitle,category;
    private Surface surface;private int season,episode;private long positionMs=-1,durationMs=-1;
    private boolean closed;
    NativePlayerPresence(Transport transport,TokenSupplier tokens,String platform,String appVersion){
        this.transport=transport;this.tokens=tokens;this.platform=platform;this.appVersion=appVersion;
    }
    static NativePlayerPresence create(NativeApi api,NativeApi.Session session,boolean tv,String version,String profile){
        NativePlayerPresence p=new NativePlayerPresence((path,bearer,body)->{
            try{return api.playerPresence(session,new JSONObject(body));}catch(Exception ignored){return false;}
        },()->session.token,tv?"android_tv":"android_mobile",version);
        p.setProfile(profile);return p;
    }
    synchronized void setProfile(String profile){if(profile!=null&&!profile.trim().isEmpty())this.profile=profile;}
    private static String safe(String raw){
        if(raw==null)return null;String s=raw.trim();
        if(s.isEmpty()||s.matches("(?is).*(://|\\bwww\\.|\\b(password|passwd|username|api[_-]?key|token|bearer)\\s*[:=]).*"))return null;
        s=s.replaceAll("[\\p{Cntrl}]"," ");return s.length()>180?s.substring(0,180):s;
    }
    /** Observation is driven by Media3's actual state and current item.
     * Repeated same-state observations only refresh the position for next tick.
     * Initial buffering isn't falsely reported as playing.
     */
    synchronized void observe(Surface nextSurface,JSONObject row,String nextState,long pos,long dur){
        if(closed||row==null||nextSurface==null||nextState==null||!nextState.matches("playing|paused|buffering"))return;
        String nextKind=row.optString("kind"),nextTitle=safe(row.optString("name",row.optString("title")));
        if("live".equals(nextKind))nextTitle=safe(NativeLiveGroups.name(row));
        String nextCategory=safe(row.optString("category_name",row.optString("group")));
        String nextSeries=safe(row.optString("series_title",row.optString("series_name")));
        if(row.optBoolean("adult")){
            nextTitle="Conteúdo restrito";nextCategory="Adulto";nextSeries=null;
        }
        if(nextTitle==null||!nextKind.matches("live|movie|series|episode")){stop();return;}
        int nextSeason=NativeLiveSession.seasonOf(row),nextEpisode=NativeLiveSession.episodeOf(row);
        boolean changed=title==null||!Objects.equals(title,nextTitle)||!Objects.equals(kind,nextKind)
            ||!Objects.equals(seriesTitle,nextSeries)||!Objects.equals(category,nextCategory)
            ||season!=nextSeason||episode!=nextEpisode||surface!=nextSurface||!Objects.equals(state,nextState);
        kind=nextKind;title=nextTitle;seriesTitle=nextSeries;category=nextCategory;season=nextSeason;episode=nextEpisode;
        surface=nextSurface;state=nextState;positionMs=pos;durationMs=dur;
        if(ticker==null||ticker.isDone())ticker=scheduler.scheduleAtFixedRate(()->{
            synchronized(NativePlayerPresence.this){if(!closed&&title!=null)beat();}
        },HEARTBEAT_SECONDS,HEARTBEAT_SECONDS,TimeUnit.SECONDS);
        if(changed)beat();
    }
    synchronized void stop(){
        if(title==null)return;
        title=null;state="idle";if(ticker!=null){ticker.cancel(false);ticker=null;}
        send(payload(session,"stop","idle",profile,platform,appVersion,surface,null,null,null,0,0,null,-1,-1));
    }
    synchronized void close(){if(closed)return;stop();closed=true;scheduler.shutdownNow();}
    private void beat(){send(payload(session,"heartbeat",state,profile,platform,appVersion,surface,kind,title,seriesTitle,season,episode,category,positionMs,durationMs));}
    private void send(String body){
        String bearer;try{bearer=tokens.token();}catch(RuntimeException ignored){return;}
        if(bearer==null||bearer.isEmpty()||transport==null)return;
        NETWORK.execute(()->{try{transport.post(PATH,bearer,body);}catch(RuntimeException ignored){}});
    }
    static String payload(String session,String action,String state,String profile,String platform,String version,
        Surface surface,String kind,String title,String seriesTitle,int season,int episode,String category,long pos,long dur){
        JSONObject body=NativeApi.json("session",session,"action",action,"state",state,"profile",profile,"platform",platform,"app_version",version,"surface",surface==null?null:surface.wire);
        JSONObject content=title==null?null:NativeApi.json("kind",kind,"title",title,"series_title",seriesTitle,
            "season",season>0?season:null,"episode",episode>0?episode:null,"category",category);
        try{
            if(content!=null)body.put("content",content);
            if(pos>=0)body.put("position_seconds",pos/1000L);
            if(dur>0)body.put("duration_seconds",dur/1000L);
        }catch(org.json.JSONException impossible){throw new IllegalArgumentException(impossible);}
        return body.toString();
    }
}
