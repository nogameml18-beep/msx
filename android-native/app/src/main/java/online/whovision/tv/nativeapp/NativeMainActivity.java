package online.whovision.tv.nativeapp;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.os.ResultReceiver;
import android.view.Window;
import android.view.WindowManager;
import java.lang.ref.WeakReference;
import java.util.UUID;
import android.app.UiModeManager;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.*;
import org.json.*;
import java.util.concurrent.*;

/** Native preview: zero WebView, all UI is Android Views and real catalog data. */
public final class NativeMainActivity extends Activity {
    private static final int BG=NativeWebLayout.BG, PANEL=NativeWebLayout.PANEL, EDGE=NativeWebLayout.EDGE, WHITE=NativeWebLayout.TEXT, MUTED=NativeWebLayout.MUTED, PURPLE=NativeWebLayout.ACCENT;
    // In-process instrumentation only. No Intent, network or public setting
    // can enable this transport, and release builds always ignore it.
    private static volatile NativeApi.Transport previewTestTransport;
    static void installTestTransport(NativeApi.Transport transport) {
        if (!BuildConfig.DEBUG) throw new SecurityException("Instrumentação restrita a debug");
        previewTestTransport=transport;
    }
    private static NativeApi createApi() {
        NativeApi.Transport transport=BuildConfig.DEBUG?previewTestTransport:null;
        return transport==null?new NativeApi():new NativeApi(transport);
    }
    private final NativeApi api=createApi();private final ExecutorService io=Executors.newSingleThreadExecutor();private final ExecutorService guideIo=Executors.newSingleThreadExecutor();private Future<?> guideTask;
    // Details and Home get their own executors: a stuck EPG/metadata call
    // on the shared single thread used to queue the synopsis forever.
    private final ExecutorService detailsIo=Executors.newSingleThreadExecutor();
    private final ExecutorService visibleDetailsIo=Executors.newFixedThreadPool(2);
    private final ExecutorService artworkIo=Executors.newFixedThreadPool(4);private final android.util.LruCache<String,java.util.List<String>> fallbackArt=new android.util.LruCache<>(256);private final java.util.Map<String,Long> artAttempt=new java.util.HashMap<>();private final java.util.Map<String,Integer> artRetries=new java.util.HashMap<>();private final java.util.Map<String,java.util.List<Runnable>> artWaiters=new java.util.HashMap<>();
    private final ExecutorService homeIo=Executors.newFixedThreadPool(2);
    private final NativeHomeRefresh homeRefresh=new NativeHomeRefresh();private Runnable homeRetry;private Future<?> homePollTask;private int homePollGeneration;
    private Runnable vodArtRetry;private Future<?> vodArtTask;private int vodArtAttempts,vodArtEpoch;private String vodArtScope="";private Runnable groupedRetry;private String groupedRetryScope="";private int groupedRetryAttempts;private ScrollView pendingHomeScroll;private int pendingHomeOffset;private final java.util.Set<String> continueTried=new java.util.HashSet<>();private final java.util.Map<String,Integer> continueRetryCount=new java.util.HashMap<>();
    private final java.util.Map<String,JSONObject> continueEnriched=new java.util.HashMap<>();
    // Catalog gets its own pool: a slow home/profile/settings call on the
    // shared single thread used to queue Filmes/Séries behind it with no
    // deadline, which read as "Carregando catálogo autorizado…" forever.
    private final ExecutorService entryIo=Executors.newSingleThreadExecutor();private final ExecutorService entryDetailsIo=Executors.newFixedThreadPool(3),entryGuideIo=Executors.newFixedThreadPool(2);private Future<?> entryTask;private final java.util.ArrayList<Future<?>> entryWorkers=new java.util.ArrayList<>();private boolean entryGateReady=false;private volatile int entryEpoch;private boolean entryVisible;private String entryMessage="Preparando sua lista…";private TextView entryText;private ProgressBar entryProgress;private int entryStage;private NativeEntryCache entryCache;private NativeUpdater nativeUpdater;private NativeStartupIntro startupIntro;private boolean startupUpdateChecked,startupIntroShown,startupChecking;private Runnable pendingStartupScreen;private boolean startupDestroyed;private final java.util.ArrayList<Runnable> afterIntro=new java.util.ArrayList<>();
    private final ExecutorService catalogIo=Executors.newFixedThreadPool(4),liveCategoryIo=Executors.newSingleThreadExecutor();private final ExecutorService vodPageIo=Executors.newSingleThreadExecutor();private Future<?> vodTask;private long vodRetryAfter;private NativeVodPager vodPager;private TextView vodStatus;private Future<?> catalogTask;private Runnable catalogWatchdog;
    private final Handler main=new Handler(Looper.getMainLooper());private final Runnable startStartupIntro=this::showStartupIntroWhenResumed;private NativeTokenStore store;private NativeImages images;
    private volatile NativeApi.Session session;
    private NativeProfiles profiles;private volatile String profile="principal";private final String presenceId=UUID.randomUUID().toString().replace("-","");
    // "Quem vai assistir?" full screen after login: picker stays until a
    // profile is chosen (last one highlighted, never skipped).
    private boolean profilePickerVisible=false,profileChosen=false,profileEditing=false,profileChoosing=false;private long profileChoiceEpoch;private String profileRetryId="";private boolean profileRetryOverride;private TextView profileStatus;private final ExecutorService profileIo=Executors.newSingleThreadExecutor(),profileFetchIo=Executors.newSingleThreadExecutor();private String pickerSignature="",pickerNote="";
    private long cacheCreated=0;private boolean validatingSession,revisionRecoveryPending;private boolean settingsBusy,refreshingPlaylist;private final Runnable revalidateTick=new Runnable(){public void run(){if(session!=null){verifySession();main.postDelayed(this,90000);}}};
    private final NativeResumeHistory resumeHistory=new NativeResumeHistory();
    private boolean resumeUiDirty,progressSyncUnavailable;private long progressStateEpoch,playbackEpoch,lastPlaybackSequence;
    private JSONObject playing;private NativeApi.Session playingSession;private String playingProfile="";
    private final Runnable presenceTick=new Runnable(){public void run(){final NativeApi.Session s=session;final String p=profile;if(s!=null&&profiles!=null){io.submit(()->{try{JSONObject r=api.profilePresence(s,p,presenceId,"heartbeat");if(!r.optBoolean("active"))api.profilePresence(s,p,presenceId,"claim");}catch(Exception ignored){}});main.postDelayed(this,45000);}}};private String mac="",tab="home",category="",categoryKey="",categoryName="Todos",query="";
    private int after=0,generation=0,catalogTotal=-1;private final java.util.ArrayList<Integer> pageStack=new java.util.ArrayList<>();private boolean busy=false,tv;private JSONArray categories=new JSONArray();
    private final android.util.LruCache<String,JSONObject> pages=new android.util.LruCache<>(24);private JSONObject[] cachedHome;private long cachedHomeAt=0;
    private final android.util.LruCache<String,Long> pageTimes=new android.util.LruCache<>(48);
    private final java.util.concurrent.ConcurrentHashMap<String,FutureTask<JSONObject>> vodFlights=new java.util.concurrent.ConcurrentHashMap<>();
    private volatile long catalogScopeEpoch;
    private String catalogScope(){NativeApi.Session current=session;return current==null?"":NativeArtwork.identity(current.code,profile,current.playlist,current.mode,current.revision,current.parentalUnlocked()?"u":"f",String.valueOf(catalogScopeEpoch));}
    private void clearCatalogCache(){cancelGroupedRetry();cancelHomeRetry();homeRefresh.reset();continueEnriched.clear();continueTried.clear();continueRetryCount.clear();pendingHomeScroll=null;pendingHomeOffset=0;stopLivePages();fallbackArt.evictAll();artAttempt.clear();artRetries.clear();artWaiters.clear();pages.evictAll();pageTimes.evictAll();catalogScopeEpoch++;if(images!=null&&session!=null)images.scope(artScope(session));cachedHome=null;cachedHomeAt=0;catalogTotal=-1;cacheCreated=System.currentTimeMillis();}
    private void putPage(String key,JSONObject page){pages.put(key,page);pageTimes.put(key,System.currentTimeMillis());}
    // First page + categories survive relaunch (same revision/profile/
    // parental scope only) so Filmes/Séries/Ao vivo open instantly and
    // then refresh; purged on logout/session loss. Never adult-filtered
    // content beyond what the server already sent for this scope.
    private String diskKey(String family){return session==null?"":NativeArtwork.identity(("home".equals(family)||"movie".equals(family)||"series".equals(family))?"vod-groups-v1:"+family:family,session.code,session.revision,session.playlist,session.mode,profile,session.parentalUnlocked()?"u":"f");}
    private void persistFirstPage(String family,JSONObject page){
        try{if(session==null||session.parentalUnlocked())return;String raw=page.toString();if(raw.length()>524288)return;
            getSharedPreferences("wv_catalog_cache",MODE_PRIVATE).edit().putString(diskKey(family),raw).apply();
        }catch(Exception ignored){}}
    private JSONObject diskFirstPage(String family){
        try{if(session==null||session.parentalUnlocked())return null;String raw=getSharedPreferences("wv_catalog_cache",MODE_PRIVATE).getString(diskKey(family),null);
            return raw==null?null:new JSONObject(raw);
        }catch(Exception ignored){return null;}}
    private void purgeDiskCache(){try{getSharedPreferences("wv_catalog_cache",MODE_PRIVATE).edit().clear().apply();if(entryCache!=null)entryCache.clear();}catch(Exception ignored){}}
    private String pageKey(String family,String category,String key,String q,int page){return pageKey(family,category,key,q,page,sortOrder(family));}
    private String pageKey(String family,String category,String key,String q,int page,String order){return new JSONArray().put(catalogScope()).put(family).put(category).put(key).put(q).put(page).put(order).toString();}
    // Organizar: chosen order per family, only values the backend
    // accepts (NativeParity.sortOptions); part of every cache key.
    private final java.util.Map<String,String> sortOrders=new java.util.HashMap<>();
    private String pendingSortOrder="";
    private String sortOrder(String family){
        String mode=session==null?"m3u":session.mode;
        return NativeParity.validOrder(family,mode,sortOrders.get(family));
    }
    private LinearLayout root,mainArea,nav;private TextView message;private boolean activationVisible=false,authenticatedWaitVisible=false;
    // While the login screen is up, re-check activation/list readiness so
    // panel linking + activation opens the app by itself, fields intact.
    private static final long ACTIVATION_POLL_MS=5000L;
    private long activationRetryAt;
    private final Runnable activationPoll=new Runnable(){public void run(){
        if(!foreground||session!=null||!activationVisible||isFinishing()||store.paused())return;
        long wait=activationRetryAt-android.os.SystemClock.elapsedRealtime();
        if(wait>0){scheduleActivationPoll(wait);return;}
        if(busy){scheduleActivationPoll(ACTIVATION_POLL_MS);return;}
        connect(false,true);
    }};
    private void scheduleActivationPoll(long delay){
        main.removeCallbacks(activationPoll);
        if(foreground&&session==null&&activationVisible&&!isFinishing()&&!store.paused())
            main.postDelayed(activationPoll,Math.max(delay,activationRetryAt-android.os.SystemClock.elapsedRealtime()));
    }
    private GridView grid;private JSONArray data=new JSONArray();
    private boolean collectionOpen=false;private String collectionKind="";
    private final NativeEmbeddedLive embeddedLive=new NativeEmbeddedLive();
    private NativePlayerPresence previewPresence;
    private NativeLocalCollections localCollections;
    private NativeLocalCollections localCollections(){if(localCollections==null)localCollections=new NativeLocalCollections(this);return localCollections;}
    private final ExecutorService previewIo=Executors.newFixedThreadPool(2);
    private Future<?> previewTask;private Runnable previewStart;private int previewEpoch;private long liveRetryNotBefore;
    private NativeApi.Session previewGrantSession;
    private NativeApi.LiveGrant previewGrant;
    private String previewGrantRef,previewGrantProfile,previewRequestedOutput;
    private Runnable resumePreviewTask;
    private androidx.media3.ui.PlayerView liveMiniPlayer;
    private TextView liveMiniStatus;private ImageView liveMiniLogo;private ImageButton liveMiniFavorite;
    private boolean foreground;
    private boolean liveGuideLoading;private Runnable liveGuideUpdate;private JSONObject livePreviewItem;private TextView livePreviewGuide,livePreviewNext,livePreviewTitle,livePreviewCategory;private ImageView livePreviewArt;private android.widget.ProgressBar livePreviewBar;private TextView liveCategoryCount;private int liveIndexedCount=-1;private Future<?> livePagesTask;private int livePageEpoch;private NativeLiveGroups liveGroups;private JSONArray liveGuideRows=new JSONArray();private JSONArray liveGuideDays=new JSONArray();
    // Nav inferior (captura de referência): 5 destinos fixos
    // Início/Ao vivo/Filmes/Séries/Futebol, ativo em pill roxo.
    // "Minha lista" continua aba real, acessível pelo avatar e
    // pelas Configurações — não ocupa a barra.
    private final String[] tabs={"home","live","movie","series","sport"};private final String[] labels={"Início","Ao vivo","Filmes","Séries","Futebol"};
    private final String[] tabIcons={"home","live","movie","series","sport"};
    // IDs estáveis p/ cadeia D-pad header/nav <-> hero (TV).
    private final int heroWatchId=View.generateViewId(),heroInfoId=View.generateViewId(),heroHeartId=View.generateViewId();
    private final int[] heroDotIds=new int[12];private int activeNavId=View.NO_ID;
    {for(int i=0;i<heroDotIds.length;i++)heroDotIds[i]=View.generateViewId();}
    private TextView clockView,titleClockView;
    private final Runnable clockTick=new Runnable(){public void run(){refreshClock();}};
    private void refreshClock(){
        main.removeCallbacks(clockTick);
        String label=clockLabel();
        if(clockView!=null)clockView.setText(label);
        if(titleClockView!=null)titleClockView.setText(label);
        // Align to the next local minute, without touching the login fields.
        if(foreground&&!isFinishing()&&session!=null)
            main.postDelayed(clockTick,60000L-System.currentTimeMillis()%60000L+50L);
    }
    private String clockLabel(){
        java.util.Locale pt=java.util.Locale.forLanguageTag("pt-BR");
        String time=new java.text.SimpleDateFormat("HH:mm",pt).format(new java.util.Date());
        if(tv)return time+"  ·  "+new java.text.SimpleDateFormat("EEE, dd 'de' MMM",pt).format(new java.util.Date());
        String date=new java.text.SimpleDateFormat("dd/MM",pt).format(new java.util.Date());
        return time+"\n"+date;
    }
    // Hero carousel state (real Top 10 / hero_candidates only).
    private final java.util.List<JSONObject> heroItems=new java.util.ArrayList<>();
    private final java.util.List<String> heroBadges=new java.util.ArrayList<>();
    private int heroIndex=0;private long heroPausedUntil=0;
    private android.widget.FrameLayout heroHolder;
    private final Runnable heroTick=new Runnable(){public void run(){
        if(session==null||!"home".equals(tab)||heroHolder==null||heroItems.size()<2||playbackPrefs().enabled("performance"))return;
        ScrollView scroll=currentHomeScroll();
        boolean heroVisible=scroll!=null&&scroll.getScrollY()<heroHolder.getBottom();
        if(heroVisible&&System.currentTimeMillis()>=heroPausedUntil&&!heroHolder.hasFocus()&&!isFinishing()){
            heroIndex=NativeParity.heroNext(heroIndex,heroItems.size(),1);renderHero();}
        main.postDelayed(this,6000);}};
    private final java.util.Map<String,JSONObject> collectionEnriched=new java.util.HashMap<>();
    private final java.util.Set<String> collectionTried=new java.util.HashSet<>();
    interface Work<T>{T run()throws Exception;}interface Done<T>{void done(T value);}interface IntAction{void run(int value);}
    @Override public void onCreate(Bundle state){super.onCreate(state);tv=isTv();if(tv)setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE);store=new NativeTokenStore(this);images=new NativeImages(this);entryCache=new NativeEntryCache(this);nativeUpdater=new NativeUpdater(this,()->session==null||store.paused()?"":session.token,()->startupIntro==null&&!"live".equals(tab)&&!"sport".equals(tab));localCollections=new NativeLocalCollections(this);mac=DeviceMac.resolve(this);
        // A cold start is not an authentication failure. Never inflate the
        // credential form until the proof/status request actually needs it.
        startupIntro=new NativeStartupIntro(this,this::finishStartupIntro);
        startupChecking=!store.paused();showStartupGate();
        if(startupChecking)connect(false);else pendingStartupScreen=()->showActivation("Sessão local encerrada. Verifique a ativação para entrar novamente.");
    }
    private void showStartupGate(){
        // Match the first frame of the authored intro. Android's starting
        // window already has the app icon; never insert another wordmark.
        FrameLayout gate=new FrameLayout(this);gate.setBackgroundColor(0xff000000);
        setContentView(gate);
        if(startupIntro==null){
            TextView loading=text("Conectando…",18,MUTED,false);loading.setGravity(Gravity.CENTER);
            gate.addView(loading,new FrameLayout.LayoutParams(-1,-1));
        }
    }
    private boolean deferStartupScreen(Runnable screen){
        if(startupIntro==null)return false;
        // Latest authenticated state wins; no hidden layout inflation,
        // image decoding, or keyboard/focus work competing with the video.
        pendingStartupScreen=screen;return true;
    }
    private void finishStartupIntro(){
        startupIntro=null;
        Runnable screen=pendingStartupScreen;pendingStartupScreen=null;
        if(startupDestroyed||isFinishing()){afterIntro.clear();return;}
        if(screen!=null)screen.run();else showStartupGate();
        java.util.ArrayList<Runnable> work=new java.util.ArrayList<>(afterIntro);afterIntro.clear();
        for(Runnable task:work)main.post(task);
        checkStartupUpdate();
    }
    private void showStartupIntroWhenResumed(){
        if(foreground&&!isFinishing()&&startupIntro!=null&&!startupIntroShown){
            startupIntroShown=true;startupIntro.show();
        }
    }
    private void afterStartupIntro(Runnable task){
        if(startupIntro!=null)afterIntro.add(task);else task.run();
    }
    private void checkStartupUpdate(){if(!startupUpdateChecked&&session!=null&&foreground&&startupIntro==null&&!isFinishing()&&previewTestTransport==null&&nativeUpdater!=null){startupUpdateChecked=true;nativeUpdater.check(false);}}
    private boolean isTv(){UiModeManager u=(UiModeManager)getSystemService(Context.UI_MODE_SERVICE);return (u!=null&&u.getCurrentModeType()==Configuration.UI_MODE_TYPE_TELEVISION)||NativeDisplay.fire(Build.MANUFACTURER,Build.MODEL)||getPackageManager().hasSystemFeature("android.software.leanback");}
    private int dp(float n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private int widthDp(){return getResources().getConfiguration().screenWidthDp;}
    private int contentPad(){return NativeWebLayout.contentPadding(tv);}
    private LinearLayout mobileHomeHeader;
    private int columns(){int c=NativeDisplay.columns(widthDp(),tv);return NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL)?Math.min(4,c):c;}
    private TextView text(String value,int size,int color,boolean bold){TextView v=new TextView(this);v.setText(value);v.setTextColor(color);v.setTextSize(size);v.setTextIsSelectable(false);if(bold)v.setTypeface(Typeface.DEFAULT,Typeface.BOLD);return v;}
    private GradientDrawable bg(int fill,int stroke,int radius){GradientDrawable b=new GradientDrawable();b.setColor(fill);b.setCornerRadius(dp(radius));if(stroke!=0)b.setStroke(dp(1),stroke);return b;}
    private StateListDrawable selectable(boolean active){
        StateListDrawable d=new StateListDrawable();
        GradientDrawable focus=bg(0xff422668,WHITE,12);focus.setStroke(dp(tv?3:2),WHITE);
        d.addState(new int[]{android.R.attr.state_focused},focus);
        d.addState(new int[]{android.R.attr.state_pressed},bg(0xff503080,PURPLE,12));
        GradientDrawable normal=active?bg(NativeWebLayout.PRIMARY,0xffaa78ff,12):bg(PANEL,EDGE,12);
        normal.setCornerRadius(dp(12));d.addState(new int[]{},normal);
        return d;
    }
    /** Nav/header pill: only the active destination (or a focused
     *  item on TV) paints a background; inactive items stay clean on
     *  the bar instead of six boxy panels. */
    private StateListDrawable navBg(boolean active){
        StateListDrawable d=new StateListDrawable();
        GradientDrawable focus=bg(0xff422668,WHITE,14);focus.setStroke(dp(tv?3:2),WHITE);
        d.addState(new int[]{android.R.attr.state_focused},focus);
        d.addState(new int[]{android.R.attr.state_pressed},bg(0xff503080,PURPLE,14));
        if(active){GradientDrawable pill=new GradientDrawable(
                GradientDrawable.Orientation.LEFT_RIGHT,new int[]{0xff6338a7,0xff8851ce});
            pill.setCornerRadius(dp(14));d.addState(new int[]{},pill);}
        else d.addState(new int[]{},bg(0x00000000,0,14));
        return d;
    }
    private Button button(String title,boolean active,Runnable click){
        Button b=new Button(this);b.setText(title);b.setAllCaps(false);b.setTextColor(WHITE);
        b.setTextSize(tv?17:14);b.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));b.setIncludeFontPadding(false);
        b.setMinHeight(dp(48));b.setMinimumHeight(dp(48));b.setMinWidth(0);b.setMinimumWidth(0);
        b.setPadding(dp(10),dp(5),dp(10),dp(5));b.setBackground(selectable(active));
        b.setOnClickListener(v->click.run());if(tv)b.setFocusableInTouchMode(true);return b;
    }
    private ImageView glyph(String name,int color){
        ImageView icon=new ImageView(this);icon.setImageDrawable(new NativeWebIcon(name,color));
        icon.setScaleType(ImageView.ScaleType.FIT_CENTER);icon.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        return icon;
    }
    private ImageButton iconButton(String name,String description,boolean active,Runnable action){
        ImageButton b=new ImageButton(this);b.setImageDrawable(new NativeWebIcon(name,WHITE));
        b.setScaleType(ImageView.ScaleType.FIT_CENTER);b.setPadding(dp(10),dp(10),dp(10),dp(10));
        b.setBackground(circleButton(active));b.setContentDescription(description);
        b.setFocusable(true);if(tv)b.setFocusableInTouchMode(true);b.setOnClickListener(v->action.run());
        return b;
    }
    private StateListDrawable circleButton(boolean active){
        StateListDrawable d=new StateListDrawable();GradientDrawable focus=bg(0xff422668,WHITE,999);
        focus.setStroke(dp(tv?3:2),WHITE);d.addState(new int[]{android.R.attr.state_focused},focus);
        d.addState(new int[]{android.R.attr.state_pressed},bg(0xff503080,PURPLE,999));
        d.addState(new int[]{},bg(active?NativeWebLayout.PRIMARY:0xff20172d,0xff50405e,999));return d;
    }
    private StateListDrawable cardBg(){
        StateListDrawable d=new StateListDrawable();GradientDrawable f=bg(0x00382451,WHITE,10);
        f.setStroke(dp(tv?3:2),WHITE);d.addState(new int[]{android.R.attr.state_focused},f);
        d.addState(new int[]{android.R.attr.state_pressed},bg(0xff20172d,PURPLE,10));
        d.addState(new int[]{},bg(0x00000000,0,10));return d;
    }
    private ScrollView hiddenScroll(){ScrollView v=new ScrollView(this);v.setVerticalScrollBarEnabled(false);v.setHorizontalScrollBarEnabled(false);return v;}
    private HorizontalScrollView hiddenRail(){HorizontalScrollView v=new HorizontalScrollView(this);v.setHorizontalScrollBarEnabled(false);v.setVerticalScrollBarEnabled(false);return v;}
    private LinearLayout linear(int direction){LinearLayout l=new LinearLayout(this);l.setOrientation(direction);return l;}
    private void gap(LinearLayout l,int height){View g=new View(this);l.addView(g,new LinearLayout.LayoutParams(1,dp(height)));}
    private void padding(View v,int n){v.setPadding(dp(n),dp(n),dp(n),dp(n));}
    private void buildRoot(){main.removeCallbacks(clockTick);clockView=null;titleClockView=null;stopLivePages();releaseEmbeddedPreview();liveMiniPlayer=null;liveMiniStatus=null;liveMiniLogo=null;liveMiniFavorite=null;root=linear(LinearLayout.VERTICAL);root.setBackgroundColor(BG);
        // Home: arte do hero encosta no topo (só o inset da status
        // bar); o header flutua SOBRE a arte, sem empurrá-la.
        boolean homeHero=session!=null&&"home".equals(tab)&&!profilePickerVisible&&!entryVisible;
        int topPad=homeHero?0:tv?12:0;
        int side=contentPad(),bottom=tv?10:0;mobileHomeHeader=null;
        root.setClipToPadding(false);
        root.setPadding(dp(side),dp(topPad),dp(side),dp(bottom));
        root.setOnApplyWindowInsetsListener((v,insets)->{v.setPadding(dp(side)+insets.getSystemWindowInsetLeft(),dp(topPad)+insets.getSystemWindowInsetTop(),dp(side)+insets.getSystemWindowInsetRight(),dp(bottom)+insets.getSystemWindowInsetBottom());return insets;});
        setContentView(root);root.requestApplyInsets();}
    private void brand(LinearLayout where){
        TextView name=text("WhoVision",NativeWebLayout.headerLogo(widthDp(),tv),WHITE,true);
        SpannableString logo=new SpannableString("WhoVision");logo.setSpan(new ForegroundColorSpan(WHITE),0,3,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);logo.setSpan(new ForegroundColorSpan(PURPLE),3,9,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        name.setText(logo);name.setTypeface(Typeface.create("sans-serif-black",Typeface.BOLD_ITALIC));name.setSingleLine(true);name.setEllipsize(TextUtils.TruncateAt.END);name.setIncludeFontPadding(false);where.addView(name);
    }
    private StateListDrawable fieldBg(){
        StateListDrawable d=new StateListDrawable();
        GradientDrawable focus=bg(0xcc241a3d,PURPLE,14);focus.setStroke(dp(2),PURPLE);
        d.addState(new int[]{android.R.attr.state_focused},focus);
        d.addState(new int[]{},bg(0x99140f24,0x66504063,14));
        return d;
    }
    private EditText loginField(String hint,boolean password){
        EditText v=new EditText(this);v.setSingleLine(true);v.setHint(hint);
        v.setTextColor(WHITE);v.setHintTextColor(0xff8d84a8);v.setTextSize(tv?18:16);
        v.setPadding(dp(16),dp(10),dp(16),dp(10));v.setBackground(fieldBg());
        v.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(256)});
        v.setSaveEnabled(false);if(Build.VERSION.SDK_INT>=26)v.setAutofillHints(password?android.view.View.AUTOFILL_HINT_PASSWORD:android.view.View.AUTOFILL_HINT_USERNAME);
        if(password)v.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        else v.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        return v;
    }
    private void loginFeedback(String value){
        if(message==null)return;
        message.setText(value==null?"":value);
        message.setContentDescription(value);
        message.setVisibility(TextUtils.isEmpty(value)?View.GONE:View.VISIBLE);
    }
    // Background polling is invisible in the clean login. Only actionable
    // account problems or an explicit login attempt merit a short message.
    private String actionableActivation(String state){
        if(state==null)return "";
        if(state.startsWith("Licença vencida"))return "Licença vencida. Solicite a renovação.";
        if(state.startsWith("Dispositivo bloqueado"))return "Dispositivo bloqueado.";
        if(state.startsWith("Código inválido"))return "Código inválido ou expirado.";
        if(state.startsWith("Verificando o vínculo"))return state;
        return "";
    }
    private void showActivation(String state){
        cancelHomeRetry();
        if(startupIntro!=null){
            activationVisible=true;authenticatedWaitVisible=false;
            deferStartupScreen(()->showActivation(state));scheduleActivationPoll(ACTIVATION_POLL_MS);return;
        }
        closeSearch();stopEntrySync();profileChoiceEpoch++;profileChoosing=false;profileRetryId="";authenticatedWaitVisible=false;activationVisible=true;profilePickerVisible=false;tv=isTv();scheduleActivationPoll(ACTIVATION_POLL_MS);buildRoot();
        root.setBackgroundColor(0xff080810);
        boolean wide=tv||widthDp()>=720;
        boolean compact=getResources().getConfiguration().screenHeightDp<470;
        FrameLayout stage=new FrameLayout(this);
        root.addView(stage,new LinearLayout.LayoutParams(-1,0,1));
        NativeLoginAmbience ambience=new NativeLoginAmbience(this,!playbackPrefs().enabled("performance"));
        stage.addView(ambience,new FrameLayout.LayoutParams(-1,-1));
        ScrollView scroll=hiddenScroll();scroll.setFillViewport(true);
        stage.addView(scroll,new FrameLayout.LayoutParams(-1,-1));
        LinearLayout box=linear(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);box.setPadding(dp(8),dp(compact?6:20),dp(8),dp(compact?6:20));
        scroll.addView(box,new ScrollView.LayoutParams(-1,-2));

        TextView logo=text("WhoVision",wide?46:widthDp()<350?33:40,WHITE,true);
        SpannableString mark=new SpannableString("WhoVision");
        mark.setSpan(new ForegroundColorSpan(WHITE),0,3,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        mark.setSpan(new ForegroundColorSpan(0xffb680ff),3,9,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        logo.setText(mark);logo.setTypeface(Typeface.create("sans-serif-black",Typeface.BOLD_ITALIC));
        logo.setGravity(Gravity.CENTER);logo.setIncludeFontPadding(false);logo.setSingleLine(true);
        box.addView(logo,new LinearLayout.LayoutParams(-1,-2));gap(box,compact?12:32);

        int formWidth=Math.max(dp(190),Math.min(dp(wide?460:400),dp(widthDp()-2*contentPad()-28)));
        int fieldHeight=dp(compact?44:54);
        LinearLayout form=linear(LinearLayout.VERTICAL);
        box.addView(form,new LinearLayout.LayoutParams(formWidth,-2));
        EditText provider=loginField("Provedor ou código",false),username=loginField("Usuário",false),password=loginField("Senha",true);
        provider.setContentDescription("Provedor ou código do provedor");username.setContentDescription("Usuário da lista");password.setContentDescription("Senha da lista");
        form.addView(provider,new LinearLayout.LayoutParams(-1,fieldHeight));gap(form,compact?7:12);
        form.addView(username,new LinearLayout.LayoutParams(-1,fieldHeight));gap(form,compact?7:12);
        LinearLayout secret=linear(LinearLayout.HORIZONTAL);
        secret.setBaselineAligned(false);secret.setGravity(Gravity.CENTER_VERTICAL);
        secret.addView(password,new LinearLayout.LayoutParams(0,fieldHeight,1));
        final Button[] eyeRef=new Button[1];
        Button eye=button("Mostrar",false,()->{
            boolean hidden=(password.getInputType()&android.text.InputType.TYPE_MASK_VARIATION)==android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD;
            password.setInputType(android.text.InputType.TYPE_CLASS_TEXT|(hidden?android.text.InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD:android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD));
            eyeRef[0].setText(hidden?"Ocultar":"Mostrar");password.setSelection(password.getText().length());});
        eyeRef[0]=eye;eye.setContentDescription("Mostrar ou ocultar senha");
        eye.setSingleLine(true);eye.setGravity(Gravity.CENTER);
        int eyeWidth=Math.max(dp(76),(int)Math.ceil(Math.max(eye.getPaint().measureText("Mostrar"),eye.getPaint().measureText("Ocultar")))+eye.getCompoundPaddingLeft()+eye.getCompoundPaddingRight()+dp(4));
        LinearLayout.LayoutParams ep=new LinearLayout.LayoutParams(eyeWidth,fieldHeight);ep.leftMargin=dp(6);secret.addView(eye,ep);form.addView(secret);gap(form,compact?9:18);
        Button[] submitRef=new Button[1];Button submit=button("Entrar",true,()->providerLogin(provider,username,password,submitRef[0]));submitRef[0]=submit;
        StateListDrawable actionBg=new StateListDrawable();
        GradientDrawable focused=bg(0xff8955db,WHITE,14);focused.setStroke(dp(3),WHITE);
        actionBg.addState(new int[]{android.R.attr.state_focused},focused);
        actionBg.addState(new int[]{android.R.attr.state_pressed},bg(0xff8955db,0xffbd9aff,14));
        GradientDrawable normal=new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,new int[]{0xff632bd3,0xff8c42e8});normal.setCornerRadius(dp(14));
        actionBg.addState(new int[]{},normal);submit.setBackground(actionBg);
        submit.setTextSize(17);form.addView(submit,new LinearLayout.LayoutParams(-1,dp(compact?46:54)));
        message=text("",13,0xffe3d0ff,false);message.setGravity(Gravity.CENTER);message.setPadding(0,dp(8),0,0);message.setMaxLines(3);message.setEllipsize(TextUtils.TruncateAt.END);
        message.setOnClickListener(v->{if(message!=null&&!TextUtils.isEmpty(message.getText()))new AlertDialog.Builder(this).setTitle("Conexão").setMessage(message.getText()).setPositiveButton("Voltar",null).show();});
        form.addView(message);loginFeedback(actionableActivation(state));

        gap(box,compact?8:24);
        TextView macText=text(mac.isEmpty()?"MAC indisponível":"MAC:  "+mac,widthDp()<350?12:14,0xffb3acc7,true);
        macText.setGravity(Gravity.CENTER);macText.setTypeface(Typeface.MONOSPACE,Typeface.NORMAL);
        macText.setContentDescription("MAC fixo deste aparelho: "+mac+". Toque para copiar; mantenha pressionado para opções de acesso.");
        macText.setFocusable(true);macText.setClickable(true);if(tv)macText.setFocusableInTouchMode(true);
        macText.setBackground(cardBg());macText.setPadding(dp(8),dp(8),dp(8),dp(8));
        macText.setOnClickListener(v->{android.content.ClipboardManager clip=(android.content.ClipboardManager)getSystemService(Context.CLIPBOARD_SERVICE);
            if(clip!=null){clip.setPrimaryClip(android.content.ClipData.newPlainText("MAC WhoVision",mac));Toast.makeText(this,"MAC copiado",Toast.LENGTH_SHORT).show();}});
        macText.setOnLongClickListener(v->{showLoginAccessOptions();return true;});
        box.addView(macText,new LinearLayout.LayoutParams(formWidth,-2));
        provider.setId(View.generateViewId());username.setId(View.generateViewId());password.setId(View.generateViewId());eye.setId(View.generateViewId());submit.setId(View.generateViewId());macText.setId(View.generateViewId());
        provider.setNextFocusDownId(username.getId());username.setNextFocusUpId(provider.getId());username.setNextFocusDownId(password.getId());password.setNextFocusUpId(username.getId());password.setNextFocusRightId(eye.getId());eye.setNextFocusLeftId(password.getId());password.setNextFocusDownId(submit.getId());eye.setNextFocusDownId(submit.getId());submit.setNextFocusUpId(password.getId());submit.setNextFocusDownId(macText.getId());macText.setNextFocusUpId(submit.getId());
        provider.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_NEXT);username.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_NEXT);password.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_DONE);
        password.setOnEditorActionListener((v,action,event)->{if(action==android.view.inputmethod.EditorInfo.IME_ACTION_DONE){submit.performClick();return true;}return false;});
        if(tv)provider.requestFocus();
    }
    // Recovery and explicit re-entry remain available without cluttering
    // the screen or silently overriding a user's intentional logout.
    private void showLoginAccessOptions(){
        new AlertDialog.Builder(this).setTitle("Opções de acesso")
            .setItems(new String[]{"Verificar vínculo","Recuperar acesso","Senha do MAC"},(dialog,index)->{
                if(index==0)connect(true);
                else if(index==1)recoveryRestoreDialog();
                else new AlertDialog.Builder(this).setTitle("Senha do MAC")
                    .setMessage("Esta senha protege alterações no painel. Não é necessária para abrir o aparelho. A senha atual não pode ser exibida.").setPositiveButton("Voltar",null).show();
            }).setNegativeButton("Voltar",null).show();
    }
    private void providerLogin(EditText provider,EditText username,EditText password,Button submit){
        if(busy||session!=null)return;
        String code=provider.getText().toString().trim();
        String user=username.getText().toString().trim();
        String pass=password.getText().toString();
        if(code.isEmpty()){loginFeedback("Informe o código do provedor ou o DNS da sua lista.");provider.requestFocus();return;}
        if(user.trim().isEmpty()){loginFeedback("Informe o usuário da sua lista.");username.requestFocus();return;}
        if(pass.isEmpty()){loginFeedback("Informe a senha da sua lista.");password.requestFocus();return;}
        // Re-mask on submit: preserving the value is not displaying it.
        password.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        store.resume();busy=true;submit.setEnabled(false);submit.setText("Conectando…");
        loginFeedback("Conectando…");
        final int mark=++generation;
        io.submit(()->{
            try{
                String token=api.providerLogin(mac,code,user,pass,
                    stage->main.post(()->{if(mark==generation&&message!=null)loginFeedback("Conectando…");}));
                if(mark!=generation||isFinishing())return;
                store.save(token);rememberInstallation(token);
                main.post(()->{
                    if(mark!=generation||isFinishing())return;
                    password.setText("");busy=false;store.resume();
                    loginFeedback("Lista encontrada! Carregando…");connect(true);
                });
            }catch(Exception e){
                NativeParity.LoginFailure failure=e instanceof NativeApi.ApiError
                    ?((NativeApi.ApiError)e).loginFailure()
                    :NativeParity.loginFailure(0,"","",0,"");
                main.post(()->{
                    if(mark!=generation||isFinishing())return;
                    busy=false;submit.setEnabled(true);submit.setText("Tentar novamente");
                    if(failure.clearPassword)password.setText("");
                    password.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
                    loginFeedback(failure.message);
                    if("provider".equals(failure.focus))provider.requestFocus();
                    else if("username".equals(failure.focus))username.requestFocus();
                    else if("password".equals(failure.focus))password.requestFocus();
                    else submit.requestFocus();
                    scheduleActivationPoll(ACTIVATION_POLL_MS);
                });
            }
        });
    }
    private void showAuthenticatedWait(String note){
        if(startupIntro!=null){
            authenticatedWaitVisible=true;activationVisible=true;
            deferStartupScreen(()->showAuthenticatedWait(note));scheduleActivationPoll(ACTIVATION_POLL_MS);return;
        }
        closeSearch();stopEntrySync();profileChoiceEpoch++;authenticatedWaitVisible=true;activationVisible=true;profilePickerVisible=false;tv=isTv();
        buildRoot();root.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR,new int[]{0xff20123a,0xff090b13,0xff09090e}));
        LinearLayout center=linear(LinearLayout.VERTICAL);center.setGravity(Gravity.CENTER);padding(center,18);root.addView(center,new LinearLayout.LayoutParams(-1,-1));
        LinearLayout logo=linear(LinearLayout.VERTICAL);logo.setGravity(Gravity.CENTER);brand(logo);center.addView(logo);gap(center,24);
        TextView heading=text("Atualizando sua lista",tv?26:22,WHITE,true);heading.setGravity(Gravity.CENTER);center.addView(heading);gap(center,12);
        message=text(note,tv?17:15,MUTED,false);message.setGravity(Gravity.CENTER);center.addView(message,new LinearLayout.LayoutParams(Math.min(dp(600),dp(widthDp()-55)),-2));gap(center,18);
        ProgressBar progress=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);progress.setIndeterminate(true);progress.setIndeterminateTintList(android.content.res.ColorStateList.valueOf(PURPLE));center.addView(progress,new LinearLayout.LayoutParams(Math.min(dp(510),dp(widthDp()-60)),dp(7)));gap(center,20);
        // Authenticated waiting is automatic; no reconnect button required.
        scheduleActivationPoll(ACTIVATION_POLL_MS);
    }
    private NativeApi.Session installedStatus(String token,boolean warm)throws Exception {
        return api.status(mac,token,warm,isTv()?"android_tv":"android_mobile",BuildConfig.VERSION_NAME);
    }
    private void rememberInstallation(String token){
        String proof=store.installationProof();
        if(proof.isEmpty())proof=store.replaceUnreadableInstallationProof();
        if(!proof.isEmpty())try{api.bindInstallation(mac,token,proof);}catch(Exception ignored){
            // Never discard an already authorized bearer on network failure.
            // Next successful startup retries enrollment before display.
            android.util.Log.w("WhoVisionSession","Installation enrollment not confirmed");
        }
    }
    private void connect(boolean explicit){connect(explicit,false);}
    private void connect(boolean explicit,boolean quiet){
        if(busy)return;if(explicit)store.resume();else if(store.paused())return;
        final int mark=++generation;busy=true;if(message!=null&&!quiet&&(explicit||authenticatedWaitVisible))loginFeedback("Confirmando acesso…");
        io.submit(()->{try{
            NativeApi.Session s;String cached=store.read();String proof=store.installationProof();
            boolean opened=false;
            if(cached.isEmpty()){
                // Never claim before the independent proof is durably stored.
                if(proof.isEmpty())throw new java.io.IOException("Não foi possível guardar a chave segura do aparelho.");
                api.checkInstallation(mac,proof);cached=api.openToken(mac,proof);store.save(cached);opened=true;
            }
            try{s=installedStatus(cached,false);}catch(NativeApi.ApiError e){
                if(e.status!=401)throw e;
                store.discardBearer();
                if(proof.isEmpty()||opened)throw e;
                // A proof-bound session can reissue the bearer only if still
                // authorized by the server. MAC alone is never used here.
                api.checkInstallation(mac,proof);cached=api.openToken(mac,proof);store.save(cached);opened=true;
                s=installedStatus(cached,false);
            }
            if(!opened)rememberInstallation(cached);
            final NativeApi.Session done=s;main.post(()->{if(mark!=generation||isFinishing())return;busy=false;startupChecking=false;pendingStartupScreen=null;resumeHistory.clear();session=done;authenticatedWaitVisible=false;
                reportPlatform(done);activationRetryAt=0;main.removeCallbacks(activationPoll);profile=lastProfile();clearCatalogCache();store.resume();images.scope(artScope(done));tab="home";category="";query="";profileChosen=false;beginEntrySync(done);main.removeCallbacks(revalidateTick);main.postDelayed(revalidateTick,90000);});
        }catch(Exception e){
            final String state=activationMessage(e);final boolean retry=activationRetryable(e);
            final boolean hasProof=!store.read().isEmpty();
            final boolean waiting=hasProof&&(e instanceof NativeApi.ApiError?((NativeApi.ApiError)e).authenticatedCatalogueWait()||((NativeApi.ApiError)e).status==429||((NativeApi.ApiError)e).status>=500||(((NativeApi.ApiError)e).status==403&&((NativeApi.ApiError)e).state.isEmpty()):true);
            final long nextDelay=e instanceof NativeApi.ApiError&&((NativeApi.ApiError)e).retryAfterMs>0?Math.max(5000L,((NativeApi.ApiError)e).retryAfterMs):e instanceof NativeApi.ApiError&&((NativeApi.ApiError)e).status==429?60000L:5000L;
            main.post(()->{if(mark!=generation||isFinishing())return;busy=false;startupChecking=false;session=null;resumeHistory.clear();
                if(waiting){if(!authenticatedWaitVisible)showAuthenticatedWait(state);else if(message!=null)message.setText(state);}
                else if(authenticatedWaitVisible||!activationVisible||message==null){images.clear();showActivation(state);}
                else if(explicit||!actionableActivation(state).isEmpty())loginFeedback(explicit&&actionableActivation(state).isEmpty()?"Não foi possível conectar. Confira o login.":actionableActivation(state));
                main.removeCallbacks(activationPoll);
                if(retry){activationRetryAt=android.os.SystemClock.elapsedRealtime()+nextDelay;scheduleActivationPoll(nextDelay);}
            });
        }});
    }
    private String artScope(NativeApi.Session s){return NativeArtwork.identity(s.token,s.code,s.playlist,s.revision,s.mode,profile,s.parentalUnlocked()?"u":"f");}
    private String entrySeenKey(NativeApi.Session s){return NativeEntrySyncPlan.stamp(s.code,s.playlist,s.revision,s.mode,profile,s.parentalUnlocked());}
    private void markEntrySeen(NativeApi.Session s){getSharedPreferences("wv_catalog_cache",MODE_PRIVATE).edit().putBoolean(entrySeenKey(s),true).apply();}
    private void persistHome(JSONObject[] value){if(!NativeEntrySyncPlan.homeReady(value))return;persistFirstPage("home",NativeApi.json("movie",value[0],"series",value[1]));}
    private JSONObject[] readHome(){JSONObject h=diskFirstPage("home");if(h==null||h.optJSONObject("movie")==null||h.optJSONObject("series")==null)return null;return new JSONObject[]{h.optJSONObject("movie"),h.optJSONObject("series")};}
    private void stopEntrySync(){entryEpoch++;entryVisible=false;entryGateReady=false;if(entryTask!=null){entryTask.cancel(true);entryTask=null;}for(Future<?> f:entryWorkers)f.cancel(true);entryWorkers.clear();}
    private boolean indexing(NativeApi.Session s){return !NativeEntrySyncPlan.complete(s.playlistStatus);}
    /** First startup waits for the server's complete revision, then prepares real initial pages.
     * Subsequent opens reuse the same authorized revision; never download the entire multi-million item catalog on a TV. */
    private void beginEntrySync(NativeApi.Session s){
        checkStartupUpdate();
        stopEntrySync();final int epoch=entryEpoch;
        // Always confirm the five catalog/Home pages plus the sports tab
        // against the current authorized revision before exposing navigation.
        // Same-scope disk art/pages are retained, but an old ready marker
        // cannot hide an HTTP 500 or a pending grouping/index on reopening.
        entryVisible=true;profilePickerVisible=false;activationVisible=false;entryStage=0;
        entryMessage=indexing(s)?"Aguardando a indexação completa do catálogo no servidor…":"Confirmando catálogo autorizado…";renderEntrySync();
        entryTask=entryIo.submit(()->{
            NativeApi.Session ready=s;
            try{
                long pollDeadline=android.os.SystemClock.elapsedRealtime()+NativeEntrySyncPlan.INDEX_POLL_WINDOW_MS;
                while(indexing(ready)&&!Thread.currentThread().isInterrupted()){
                    if(android.os.SystemClock.elapsedRealtime()>=pollDeadline)throw new java.io.IOException("Índice ainda em preparação");
                    Thread.sleep(2500);try{ready=installedStatus(s.token,false);}catch(NativeApi.ApiError e){if(!e.authenticatedCatalogueWait())throw e;}
                    final NativeApi.Session current=ready;main.post(()->{if(epoch==entryEpoch&&entryVisible){entryMessage=current.itemsCount>0?NativeReplicaB.grouped((int)Math.min(Integer.MAX_VALUE,current.itemsCount))+" itens indexados · aguardando conclusão do servidor":"Aguardando a indexação completa do catálogo no servidor…";paintEntry();}});
                }
                if(Thread.currentThread().isInterrupted())return;final NativeApi.Session complete=ready;main.post(()->{if(epoch!=entryEpoch||session!=s||isFinishing())return;
                session=complete;
                if(!s.revision.equals(complete.revision)||!s.playlist.equals(complete.playlist)||!s.mode.equals(complete.mode)){NativeLiveSession.revoke(s);resumeHistory.clear();clearCatalogCache();profiles=null;}
                images.scope(artScope(complete));entryStage=1;entryMessage=complete.itemsCount>0?NativeReplicaB.grouped((int)Math.min(Integer.MAX_VALUE,complete.itemsCount))+" itens disponíveis no servidor":"Catálogo autorizado disponível";paintEntry();prepareEntryPages(complete,epoch);});
            }catch(Exception ex){main.post(()->{if(epoch==entryEpoch&&session==s){if(ex instanceof NativeApi.ApiError){NativeApi.ApiError err=(NativeApi.ApiError)ex;if(err.status==401||err.status==403||(err.status==409&&!err.authenticatedCatalogueWait())){NativeLiveSession.revoke(s);session=null;resumeHistory.clear();clearCatalogCache();profiles=null;images.clear();if(err.status==401)store.discardBearer();showActivation(activationMessage(err));if(err.status==401)connect(false);return;}}
                entryMessage="Sincronização aguardando o servidor. Tentaremos novamente sem apagar a lista.";paintEntry();main.postDelayed(()->{if(epoch==entryEpoch&&entryVisible&&session==s)beginEntrySync(s);},5000);}});}
        });
    }
    private void renderEntrySync(){
        if(session==null||!entryVisible)return;
        if(deferStartupScreen(this::renderEntrySync))return;buildRoot();root.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR,new int[]{0xff20123a,0xff090b13,0xff09090e}));
        LinearLayout center=linear(LinearLayout.VERTICAL);center.setGravity(Gravity.CENTER);center.setPadding(dp(18),dp(20),dp(18),dp(20));root.addView(center,new LinearLayout.LayoutParams(-1,-1));
        LinearLayout logo=linear(LinearLayout.VERTICAL);logo.setGravity(Gravity.CENTER);brand(logo);center.addView(logo);gap(center,24);
        TextView title=text("Sincronizando seu conteúdo",tv?30:24,WHITE,true);title.setGravity(Gravity.CENTER);center.addView(title);gap(center,12);
        entryText=text(entryMessage,tv?18:15,MUTED,false);entryText.setGravity(Gravity.CENTER);entryText.setMaxLines(4);center.addView(entryText,new LinearLayout.LayoutParams(Math.min(dp(620),dp(widthDp()-52)),-2));gap(center,18);
        entryProgress=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);entryProgress.setMax(5);entryProgress.setProgressTintList(android.content.res.ColorStateList.valueOf(PURPLE));center.addView(entryProgress,new LinearLayout.LayoutParams(Math.min(dp(560),dp(widthDp()-60)),dp(7)));gap(center,18);
        paintEntry();
    }
    private void paintEntry(){if(entryText!=null)entryText.setText(entryMessage);if(entryProgress!=null){entryProgress.setIndeterminate(entryStage==0);if(entryStage>0)entryProgress.setProgress(entryStage);}}
    private void entryStep(int epoch,int stage,String label){main.post(()->{if(epoch==entryEpoch&&entryVisible&&entryStage<5){entryStage=stage;entryMessage=label;paintEntry();}});}
    private boolean entryValid(NativeApi.Session s,int epoch,String scope){
        return session==s&&epoch==entryEpoch&&scope.equals(catalogScope())&&!isFinishing();
    }
    private boolean entryUiValid(NativeApi.Session s,int epoch,String scope){
        if(entryValid(s,epoch,scope))return true;
        // PIN/grant changes invalidate in-flight work; restart the authorized
        // stage rather than leaving the synchronization screen stranded.
        if(session==s&&epoch==entryEpoch&&entryVisible&&!isFinishing()){
            clearCatalogCache();beginEntrySync(s);
        }
        return false;
    }
    private void openPreparedEntry(){
        if(profileChosen&&!profilePickerVisible&&profileRetryId.isEmpty()){
            showShell();load();refreshProfiles(false);maybeShowExpiry(session);
        }else{profileEditing=false;refreshProfiles(true);}
    }
    private void finishEntry(NativeApi.Session s,int epoch,String scope){
        if(!entryUiValid(s,epoch,scope)||!entryVisible||indexing(s))return;
        // The first-screen marker is not set merely because a timeout elapsed.
        if(!entryGateReady){retryEntry(s,epoch,scope,"Catálogo ainda não está pronto. Nova tentativa automática…");return;}
        if(NativeEntrySyncPlan.coherent(new JSONObject[]{diskFirstPage("movie"),diskFirstPage("series"),diskFirstPage("live")},readHome()))markEntrySeen(s);
        entryVisible=false;openPreparedEntry();
    }
    private void retryEntry(NativeApi.Session s,int epoch,String scope,String reason){
        if(!entryUiValid(s,epoch,scope)||!entryVisible)return;
        entryStage=0;entryMessage=reason;paintEntry();
        main.postDelayed(()->{if(entryUiValid(s,epoch,scope)&&entryVisible)beginEntrySync(s);},5000);
    }
    private void entryAccessFailure(NativeApi.Session s,int epoch,String scope,Exception failure){
        Throwable cause=failure instanceof RuntimeException&&failure.getCause()!=null?failure.getCause():failure;
        if(!(cause instanceof NativeApi.ApiError))return;
        NativeApi.ApiError err=(NativeApi.ApiError)cause;
        if(err.status!=401&&err.status!=403&&!err.revisionConflict())return;
        main.post(()->{if(!entryValid(s,epoch,scope))return;
            stopEntrySync();
            if(err.status==401||err.status==403){
                NativeLiveSession.revoke(s);session=null;resumeHistory.clear();clearCatalogCache();profiles=null;images.clear();
                if(err.status==401)store.discardBearer();
                showActivation(activationMessage(err));if(err.status==401)connect(false);
            }else{
                // Revision changed while preparing the initial screen. Keep the
                // existing bearer/proof and obtain the new authorized status.
                NativeLiveSession.revoke(s);session=null;resumeHistory.clear();clearCatalogCache();profiles=null;images.clear();
                generation++;busy=false;showAuthenticatedWait("Atualizando catálogo autorizado…");connect(false);
            }
        });
    }
    private void prepareEntryPages(NativeApi.Session s,int epoch){
        // The complete server index is confirmed before this point. Wait only
        // for real initial pages; optional metadata/EPG/art are a second stage.
        final String scope=catalogScope();
        final String[] families={"movie","series","live","sport"};
        final java.util.concurrent.atomic.AtomicReferenceArray<JSONObject> first=new java.util.concurrent.atomic.AtomicReferenceArray<>(4);
        final java.util.concurrent.atomic.AtomicReferenceArray<JSONObject> highlights=new java.util.concurrent.atomic.AtomicReferenceArray<>(2);
        final java.util.concurrent.CountDownLatch ready=new java.util.concurrent.CountDownLatch(6);
        final java.util.concurrent.atomic.AtomicInteger completed=new java.util.concurrent.atomic.AtomicInteger();
        for(int i=0;i<4;i++){final int n=i;final String family=families[i];entryWorkers.add(catalogIo.submit(()->{
            try{
                JSONObject page=fetchCatalog(s,family,"","","",0,NativeParity.defaultOrder(family,s.mode));
                if(!NativeEntrySyncPlan.entryPageReady(page))return;
                first.set(n,page);
                main.post(()->{if(!entryValid(s,epoch,scope))return;putPage(pageKey(family,"","","",0,NativeParity.defaultOrder(family,s.mode)),page);persistFirstPage(family,page);});
                int done=completed.incrementAndGet();entryStep(epoch,Math.min(4,1+done),"Telas do catálogo disponíveis · "+done+"/6");
            }catch(Exception error){entryAccessFailure(s,epoch,scope,error);}finally{ready.countDown();}
        }));}
        for(int i=0;i<2;i++){final int n=i;final String kind=i==0?"movie":"series";entryWorkers.add(homeIo.submit(()->{
            try{
                JSONObject page=fetchHomeKind(s,kind);
                if(!NativeEntrySyncPlan.entryHomeReady(page))return;
                highlights.set(n,page);
                main.post(()->{if(!entryValid(s,epoch,scope))return;
                    if(highlights.get(0)!=null&&highlights.get(1)!=null){JSONObject[] h={highlights.get(0),highlights.get(1)};cachedHome=h;cachedHomeAt=System.currentTimeMillis();persistHome(h);}
                });
                int done=completed.incrementAndGet();entryStep(epoch,Math.min(4,1+done),"Telas do catálogo disponíveis · "+done+"/6");
            }catch(Exception error){entryAccessFailure(s,epoch,scope,error);}finally{ready.countDown();}
        }));}
        entryTask=entryIo.submit(()->{
            try{ready.await(NativeEntrySyncPlan.PAGE_WAIT_MS,TimeUnit.MILLISECONDS);}catch(InterruptedException stop){Thread.currentThread().interrupt();return;}
            final JSONObject[] pages={first.get(0),first.get(1),first.get(2)};
            final JSONObject[] home={highlights.get(0),highlights.get(1)};
            main.post(()->{if(!entryUiValid(s,epoch,scope)||!entryVisible)return;
                if(completed.get()!=6||!NativeEntrySyncPlan.coherent(pages,home)||!NativeEntrySyncPlan.entryPageReady(first.get(3))){
                    retryEntry(s,epoch,scope,"Aguardando catálogo completo · telas "+completed.get()+"/6. Verificando novamente sozinho…");return;
                }
                entryStage=4;entryMessage="Preparando capas, sinopses e programação…";paintEntry();
                afterStartupIntro(()->{if(entryUiValid(s,epoch,scope)&&entryVisible)warmEntryDetails(s,pages,home,epoch,scope,completed.get());});
            });
        });
    }
    private void warmEntryDetails(NativeApi.Session s,JSONObject[] first,JSONObject[] home,int epoch,String scope,int pagesReady){
        // Confirm the actual first-screen assets and metadata, not all the
        // hundreds of thousands of rows. Missing provider metadata with a
        // successful non-pending response is legitimately unavailable;
        // errors/pending items are retried instead of being called complete.
        NativeEntrySyncPlan plan=NativeEntrySyncPlan.build(first,home,Math.max(6,Math.min(12,columns()*2)));
        final String expectedArtScope=artScope(s);final boolean unlocked=s.parentalUnlocked();
        final java.util.concurrent.atomic.AtomicInteger resolvedDetails=new java.util.concurrent.atomic.AtomicInteger(),resolvedGuides=new java.util.concurrent.atomic.AtomicInteger(),resolvedMissingArt=new java.util.concurrent.atomic.AtomicInteger();
        final java.util.ArrayList<NativeEntrySyncPlan.Art> missingArt=new java.util.ArrayList<>();
        for(NativeEntrySyncPlan.Art art:plan.art){
            if("live".equals(art.item.optString("kind")))continue;
            if(entryArtChain(s,art).isEmpty())missingArt.add(art);
        }
        final java.util.concurrent.CountDownLatch done=new java.util.concurrent.CountDownLatch(plan.details.size()+plan.guides.size()+missingArt.size());
        for(JSONObject t:plan.details)entryWorkers.add(entryDetailsIo.submit(()->{
            try{
                if(!entryValid(s,epoch,scope)||t.optBoolean("adult")&&!s.parentalUnlocked())return;
                JSONObject cached=entryCache.get(s,t,"meta",86400000);
                if(!NativeEntrySyncPlan.detailsReady(cached)){
                    long started=System.currentTimeMillis();JSONObject detail=api.metadata(s,t);
                    if(!entryValid(s,epoch,scope)||!NativeEntrySyncPlan.entryMetadataResolved(detail))return;
                    entryCache.putScoped(s,t,"meta",detail,started,unlocked);showWarmMeta(detail,expectedArtScope);
                }
                if(entryValid(s,epoch,scope))resolvedDetails.incrementAndGet();
            }catch(Exception error){entryAccessFailure(s,epoch,scope,error);}finally{done.countDown();}
        }));
        for(JSONObject t:plan.guides)entryWorkers.add(entryGuideIo.submit(()->{
            try{
                if(!entryValid(s,epoch,scope)||t.optBoolean("adult")&&!s.parentalUnlocked())return;
                JSONObject guide=entryCache.get(s,t,"epg",300000);
                if(!NativeEntrySyncPlan.guideReady(guide)){
                    long started=System.currentTimeMillis();guide=api.epgSchedule(s,t);
                    if(!entryValid(s,epoch,scope)||!NativeEntrySyncPlan.entryGuideResolved(guide))return;
                    if(NativeEntrySyncPlan.guideReady(guide))entryCache.putScoped(s,t,"epg",guide,started,unlocked);
                }
                if(entryValid(s,epoch,scope))resolvedGuides.incrementAndGet();
            }catch(Exception error){entryAccessFailure(s,epoch,scope,error);}finally{done.countDown();}
        }));
        for(NativeEntrySyncPlan.Art target:missingArt)entryWorkers.add(entryDetailsIo.submit(()->{
            try{
                if(!entryValid(s,epoch,scope)||target.item.optBoolean("adult")&&!s.parentalUnlocked())return;
                JSONObject fresh=api.posterArtwork(s,target.item,target.wide);
                if(!entryValid(s,epoch,scope)||!NativeEntrySyncPlan.entryArtworkResolved(fresh))return;
                if(!artworkChain(fresh,target.wide).isEmpty())entryCache.putScoped(s,target.item,target.wide?"hero_art":"poster_art",fresh,System.currentTimeMillis(),unlocked);
                resolvedMissingArt.incrementAndGet();
            }catch(Exception error){entryAccessFailure(s,epoch,scope,error);}finally{done.countDown();}
        }));
        entryTask=entryIo.submit(()->{
            long deadline=android.os.SystemClock.elapsedRealtime()+NativeEntrySyncPlan.WARM_WAIT_MS;
            java.util.ArrayList<NativeImages.WarmTarget> initial=entryArtTargets(s,plan);
            images.warmInitialTargets(initial,expectedArtScope,Math.min(10000,Math.max(1,deadline-android.os.SystemClock.elapsedRealtime())));
            boolean settled;
            try{settled=done.await(Math.max(1,deadline-android.os.SystemClock.elapsedRealtime()),TimeUnit.MILLISECONDS);}catch(InterruptedException stop){Thread.currentThread().interrupt();return;}
            java.util.ArrayList<NativeImages.WarmTarget> available=entryArtTargets(s,plan);
            int loaded=images.warmInitialTargets(available,expectedArtScope,Math.max(1,deadline-android.os.SystemClock.elapsedRealtime()));
            final int artReady=loaded,artTotal=available.size();final boolean resolved=settled&&resolvedDetails.get()==plan.details.size()&&resolvedGuides.get()==plan.guides.size()&&resolvedMissingArt.get()==missingArt.size();
            main.post(()->{
                if(!entryUiValid(s,epoch,scope)||!entryVisible)return;
                if(!resolved||artReady<artTotal){
                    retryEntry(s,epoch,scope,"Telas "+pagesReady+"/6 · capas "+artReady+"/"+artTotal+" · detalhes "+resolvedDetails.get()+"/"+plan.details.size()+" · EPG "+resolvedGuides.get()+"/"+plan.guides.size()+". Verificando novamente sozinho…");return;
                }
                entryGateReady=true;entryStage=5;
                entryMessage="Catálogo completo e telas prontas · capas disponíveis "+artReady+"/"+artTotal;
                paintEntry();main.postDelayed(()->finishEntry(s,epoch,scope),250);
            });
        });
    }
    private java.util.List<String> entryArtChain(NativeApi.Session s,NativeEntrySyncPlan.Art target){
        java.util.List<String> chain=artworkChain(target.item,target.wide);
        if(!"live".equals(target.item.optString("kind"))){
            JSONObject meta=entryCache.get(s,target.item,"meta",86400000);
            if(meta!=null)chain=NativeArtwork.merge(chain,artworkChain(meta,target.wide));
            JSONObject art=entryCache.get(s,target.item,target.wide?"hero_art":"poster_art",86400000);
            if(art!=null)chain=NativeArtwork.merge(chain,artworkChain(art,target.wide));
        }
        return chain;
    }
    private java.util.ArrayList<NativeImages.WarmTarget> entryArtTargets(NativeApi.Session s,NativeEntrySyncPlan plan){
        java.util.ArrayList<NativeImages.WarmTarget> out=new java.util.ArrayList<>();
        for(NativeEntrySyncPlan.Art target:plan.art)if(target.item!=null&&(!target.item.optBoolean("adult")||s.parentalUnlocked())){
            NativeArtwork.Role role="live".equals(target.item.optString("kind"))?NativeArtwork.Role.LOGO:target.wide?NativeArtwork.Role.BACKDROP:NativeArtwork.Role.POSTER;
            java.util.List<String> chain=entryArtChain(s,target);
            if(!chain.isEmpty())out.add(new NativeImages.WarmTarget(chain,role));
        }
        return out;
    }
    private void showWarmMeta(JSONObject detail,String expectedArtScope){java.util.ArrayList<String> urls=new java.util.ArrayList<>();urls.add(detail.optString("poster"));urls.add(detail.optString("backdrop"));JSONArray cast=NativeApi.array(detail,"cast");for(int i=0;i<Math.min(cast.length(),10);i++){JSONObject c=cast.optJSONObject(i);if(c!=null)urls.add(c.optString("photo"));}images.warmForScope(expectedArtScope,urls);}
    private void reportPlatform(NativeApi.Session s){if(previewTestTransport!=null)return;final boolean television=isTv();
        detailsIo.submit(()->{try{api.reportNativePlatform(s,mac,television,BuildConfig.VERSION_NAME);}catch(Exception ignored){}});}
    private void verifySession(){verifySession(false);}
    private void recoverRevision(){verifySession(true);}
    private void verifySession(boolean recovery){
        final NativeApi.Session previous=session;if(previous==null||entryVisible)return;
        if(validatingSession){if(recovery)revisionRecoveryPending=true;return;}
        validatingSession=true;revisionRecoveryPending=recovery;
        if(recovery&&message!=null)message.setText("Atualizando catálogo…");
        io.submit(()->{try{
            NativeApi.Session next=installedStatus(previous.token,false);
            if(recovery&&previous.revision.equals(next.revision)&&previous.mode.equals(next.mode)){
                Thread.sleep(600);next=installedStatus(previous.token,false);
            }
            final NativeApi.Session verified=next;
            main.post(()->{
                boolean retry=revisionRecoveryPending;revisionRecoveryPending=false;validatingSession=false;
                if(session!=previous||isFinishing())return;
                if(!previous.revision.equals(verified.revision)||!previous.mode.equals(verified.mode)||!previous.playlist.equals(verified.playlist)){
                    // Old cursors/categories and tokens cannot be replayed against a new revision.
                    // Retain the selected profile and tab, without entry sync or app restart.
                    generation++;busy=false;refreshingPlaylist=false;closeSearch();releaseEmbeddedPreview();session=verified;resumeHistory.clear();clearCatalogCache();profiles=null;
                    profileChoiceEpoch++;profileChoosing=!profileRetryId.isEmpty();
                    images.scope(artScope(verified));category="";categoryKey="";categoryName="Todos";after=0;pageStack.clear();categories=new JSONArray();collectionOpen=false;
                    collectionEnriched.clear();collectionTried.clear();continueEnriched.clear();continueTried.clear();continueRetryCount.clear();
                    beginEntrySync(verified);
                }else{
                    boolean wasUnlocked=previous.parentalUnlocked();
                    finishProfileRevisionRetry("Catálogo ainda em atualização. Toque no perfil para tentar novamente.");
                    previous.updateMetadataFrom(verified);
                    if(indexing(previous)){releaseEmbeddedPreview();beginEntrySync(previous);return;}
                    if(wasUnlocked&&!previous.parentalUnlocked()){
                        closeSearch();clearCatalogCache();category="";categoryKey="";categoryName="Todos";after=0;pageStack.clear();
                        if(profileChosen&&!profilePickerVisible){showShell();load();}
                    }else if(retry){
                        // One status revalidation per rejected request; manual retry can recheck again.
                        busy=false;if(!profilePickerVisible)showCatalogError(tab,"O catálogo está sendo atualizado. Tente novamente em instantes.");
                    }
                    if(foreground&&profileChosen&&!profilePickerVisible)maybeShowExpiry(previous);
                }
            });
        }catch(NativeApi.ApiError e){main.post(()->{
            boolean retry=revisionRecoveryPending;revisionRecoveryPending=false;validatingSession=false;
            if(session!=previous||isFinishing())return;
            if(e.status==409&&(e.authenticatedCatalogueWait()||"waiting".equals(e.state)||e.revisionConflict())){
                // The license remains valid but the catalogue snapshot is no longer
                // playable. Retain its bearer, stop old playback and poll status;
                // never re-claim by MAC or silently serve removed content.
                if(e.authenticatedCatalogueWait()&&profileRetryId.isEmpty()&&profileChosen){profileRetryId=profile;profileRetryOverride=false;profileChoosing=true;}
                NativeLiveSession.revoke(previous);generation++;busy=false;refreshingPlaylist=false;session=null;resumeHistory.clear();clearCatalogCache();profiles=null;images.clear();main.removeCallbacks(presenceTick);
                if(e.authenticatedCatalogueWait())showAuthenticatedWait(activationMessage(e));else showActivation(activationMessage(e));
            }else if(e.status==401||e.status==403){NativeLiveSession.revoke(previous);generation++;busy=false;refreshingPlaylist=false;session=null;resumeHistory.clear();clearCatalogCache();profiles=null;images.clear();if(e.status==401)store.discardBearer();main.removeCallbacks(presenceTick);showActivation(activationMessage(e));if(e.status==401)connect(false);}
            else {finishProfileRevisionRetry("Não foi possível atualizar a lista. Toque no perfil para tentar novamente.");if(retry&&!profilePickerVisible)showCatalogError(tab,"Não foi possível atualizar o catálogo agora. Tente novamente.");}
        });}catch(Exception e){main.post(()->{boolean retry=revisionRecoveryPending;revisionRecoveryPending=false;validatingSession=false;if(session==previous&&!isFinishing()){finishProfileRevisionRetry("Não foi possível atualizar a lista. Toque no perfil para tentar novamente.");if(retry&&!profilePickerVisible){busy=false;showCatalogError(tab,"Não foi possível atualizar o catálogo agora. Tente novamente.");}}});}});
    }
    private boolean activationRetryable(Exception e){
        if(e instanceof NativeApi.ApiError){NativeApi.ApiError a=(NativeApi.ApiError)e;
            return a.authenticatedCatalogueWait()||"pending".equals(a.state)||"waiting".equals(a.state)
                ||"session_active".equals(a.state)||"blocked".equals(a.state)||"expired".equals(a.state)
                ||a.status==401||a.status==403||a.status==404||a.status==409||a.status==429||a.status>=500;}
        return true;}
    private String activationMessage(Exception e){
        if(e instanceof NativeApi.ApiError){NativeApi.ApiError a=(NativeApi.ApiError)e;
            String items=a.itemsCount>0?" ("+String.format(java.util.Locale.forLanguageTag("pt-BR"),"%,d",a.itemsCount)+" itens"+("ready_partial".equals(a.playlistStatus)?", prévia disponível, indexando em segundo plano":"")+")":"";
            switch(a.state){
                case "expired":return "Licença vencida. Solicite renovação a quem vendeu o acesso.";
                case "blocked":return "Dispositivo bloqueado no painel.";
                case "session_active":return "Verificando o vínculo automaticamente a cada 5 segundos. Se a autorização anterior foi perdida, entre uma vez com seu provedor, usuário e senha.";
                case "pending":
                    if(a.playlistLinked)return "Lista vinculada a este aparelho"+items+". Falta ativar a licença no painel — assim que ativar, o app entra sozinho. Ou entre com código do provedor, usuário e senha.";
                    return "Aguardando ativação no painel. Assim que ativar, o app entra sozinho.";
                case "waiting":
                    if(a.playlistDetached)return "Lista desvinculada. Vincule outra lista no painel ou entre com suas credenciais.";
                    if(a.authenticatedCatalogueWait())return "Sua licença está ativa. Aguardando a atualização autorizada da lista…";
                    if(a.playlistLinked)return "Lista vinculada"+items+", preparando o catálogo. O app entra sozinho quando ficar pronta.";
                    return "Aguardando lista de reprodução. Vincule uma lista no painel ou entre com código do provedor, usuário e senha.";}
            if(a.status==401)return "Sessão encerrada. Entre novamente com seu provedor, usuário e senha.";
            if(a.status==404)return "MAC ainda não vinculado. Vincule no painel ou entre com código do provedor, usuário e senha — o app entra sozinho ao vincular.";
            if(a.status==429)return "Aguarde alguns instantes; verificando novamente sozinho…";}
        return "Não foi possível confirmar o acesso ou a lista. Verificando novamente sozinho…";}
    private void showShell(){
        if(!"home".equals(tab)||collectionOpen)cancelHomeRetry();
        activationVisible=false;profilePickerVisible=false;entryVisible=false;main.removeCallbacks(activationPoll);tv=layoutTv();buildRoot();
        boolean home="home".equals(tab)&&!collectionOpen;
        // Header da captura: logomarca à esquerda, busca e avatar à
        // direita. Na Home ele flutua SOBRE a arte do hero (sem faixa
        // separada empurrando o conteúdo); nas demais abas é a faixa
        // do topo. Relógio+data só na TV; Configurações e Minha lista
        // vivem no menu do avatar.
        LinearLayout header=linear(LinearLayout.HORIZONTAL);header.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout name=linear(LinearLayout.VERTICAL);brand(name);
        header.addView(name,new LinearLayout.LayoutParams(0,-2,1));
        int headerButton=NativeWebLayout.headerButton(widthDp(),tv);
        if(!tv)header.setMinimumHeight(dp(58));
        clockView=null;
        if(tv){
            clockView=text(clockLabel(),16,WHITE,true);
            clockView.setGravity(Gravity.CENTER);clockView.setIncludeFontPadding(false);
            clockView.setSingleLine(true);clockView.setContentDescription("Relógio e data");
            LinearLayout.LayoutParams clockParams=new LinearLayout.LayoutParams(
                dp(NativeParity.headerClockWidthDp(widthDp(),tv)),dp(48));
            clockParams.rightMargin=dp(6);header.addView(clockView,clockParams);
        }
        refreshClock();
        ImageButton global=iconButton("search","Buscar em todo o catálogo",false,this::globalSearchDialog);
        LinearLayout.LayoutParams searchParams=new LinearLayout.LayoutParams(dp(headerButton),dp(headerButton));
        searchParams.rightMargin=dp(8);header.addView(global,searchParams);
        ImageButton gear=iconButton("settings","Configurações",false,this::settings);
        LinearLayout.LayoutParams gearParams=new LinearLayout.LayoutParams(dp(headerButton),dp(headerButton));
        gearParams.rightMargin=dp(8);header.addView(gear,gearParams);
        String profileLabel=profiles==null?"Perfil":profiles.names.get(profile);
        if(profileLabel==null)profileLabel="Perfil";
        final String avatarLabel=profileLabel;
        ImageButton avatar=iconButton("profile","Perfil · "+profileLabel,true,this::profileDialog);
        header.addView(avatar,new LinearLayout.LayoutParams(dp(headerButton),dp(headerButton)));
        // Nav: 5 destinos SEMPRE visíveis. Mobile: barra inferior
        // fixa, ícone sobre rótulo. TV: fileira no topo (sobre o hero
        // na Home) com cadeia D-pad. Só o ativo ganha o pill roxo;
        // Minha lista (via avatar) não acende destino nenhum.
        nav=linear(LinearLayout.HORIZONTAL);nav.setClipChildren(true);
        nav.setBackground(tv?bg(0xcc0b0e17,0xff242a3c,12):bg(NativeWebLayout.CHROME,0xff25252d,0));
        nav.setPadding(dp(4),dp(2),dp(4),dp(2));
        int activeNav=-1;
        for(int i=0;i<tabs.length;i++){final String t=tabs[i];if(tab.equals(t))activeNav=i;
            boolean active=tab.equals(t);
            LinearLayout item=linear(NativeParity.navStacked(widthDp(),tv)?LinearLayout.VERTICAL:LinearLayout.HORIZONTAL);
            item.setGravity(Gravity.CENTER);item.setFocusable(true);item.setClickable(true);
            if(tv)item.setFocusableInTouchMode(true);
            item.setBackground(tv?navBg(active):navBg(false));item.setId(View.generateViewId());
            item.setContentDescription(labels[i]);item.setPadding(dp(1),dp(3),dp(1),dp(3));
            ImageView icon=glyph(tabIcons[i],active?NativeWebLayout.SELECTED_ICON:NativeWebLayout.ICON);
            icon.setPadding(dp(tv?4:10),dp(3),dp(tv?4:10),dp(3));
            if(!tv&&active)icon.setBackground(bg(0x38a855f7,0,16));
            TextView label=text(NativeParity.navDisplayLabel(labels[i],tv),
                NativeParity.navLabelSp(widthDp(),tv),active?WHITE:NativeWebLayout.ICON,active);
            label.setGravity(Gravity.CENTER);label.setIncludeFontPadding(false);
            label.setMaxLines(1);label.setSingleLine(true);
            if(!tv){item.addView(icon,new LinearLayout.LayoutParams(dp(47),dp(27)));
                LinearLayout.LayoutParams labelP=new LinearLayout.LayoutParams(-1,dp(18));labelP.topMargin=dp(2);item.addView(label,labelP);}
            else{LinearLayout.LayoutParams ip=new LinearLayout.LayoutParams(dp(26),dp(26));ip.rightMargin=dp(7);item.addView(icon,ip);item.addView(label);}
            item.setOnClickListener(v->switchTab(t));
            nav.addView(item,new LinearLayout.LayoutParams(0,dp(NativeWebLayout.navHeight(tv)),1));}
        for(int i=0;i<nav.getChildCount();i++){View child=nav.getChildAt(i);
            child.setNextFocusLeftId(nav.getChildAt(Math.max(0,i-1)).getId());
            child.setNextFocusRightId(nav.getChildAt(Math.min(nav.getChildCount()-1,i+1)).getId());
            if(tv&&home)child.setNextFocusDownId(heroWatchId);}
        activeNavId=activeNav>=0?nav.getChildAt(activeNav).getId():View.NO_ID;
        if(tv){global.setNextFocusDownId(activeNavId);gear.setNextFocusDownId(activeNavId);avatar.setNextFocusDownId(activeNavId);}
        mainArea=linear(LinearLayout.VERTICAL);
        if(home){
            // Palco full-bleed: conteúdo rolável embaixo, header (e a
            // nav, na TV) flutuando sobre a arte com scrim de leitura.
            // O overlay não bloqueia toque fora dos botões.
            android.widget.FrameLayout stage=new android.widget.FrameLayout(this);
            stage.addView(mainArea,new android.widget.FrameLayout.LayoutParams(-1,-1));
            LinearLayout overlay=linear(LinearLayout.VERTICAL);
            overlay.setPadding(dp(2),dp(8),dp(2),dp(tv?10:14));
            overlay.setBackground(new GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{0xb3090510,0x59090510,0x00090510}));
            overlay.addView(header);
            if(tv){gap(overlay,8);overlay.addView(nav);}
            android.widget.FrameLayout.LayoutParams overlayParams=
                new android.widget.FrameLayout.LayoutParams(-1,-2);
            overlayParams.gravity=Gravity.TOP;
            // Sangra até as bordas, alinhando logo/avatar com as rails.
            overlayParams.leftMargin=-dp(12);overlayParams.rightMargin=-dp(12);
            overlay.setPadding(dp(14),dp(8),dp(14),dp(tv?10:14));
            stage.setClipChildren(false);stage.setClipToPadding(false);
            stage.addView(overlay,overlayParams);if(!tv)mobileHomeHeader=overlay;
            root.addView(stage,new LinearLayout.LayoutParams(-1,0,1));
        }else{
            if(!tv){header.setBackgroundColor(NativeWebLayout.CHROME);}
            boolean hideHeader=!collectionOpen&&("live".equals(tab)||"movie".equals(tab)||"series".equals(tab));
            if(!hideHeader){root.addView(header);gap(root,tv?8:5);}
            if(tv){root.addView(nav);gap(root,8);}
            root.addView(mainArea,new LinearLayout.LayoutParams(-1,0,1));
        }
        if(!tv){LinearLayout.LayoutParams bar=new LinearLayout.LayoutParams(-1,-2);
            bar.leftMargin=-dp(contentPad());bar.rightMargin=-dp(contentPad());root.addView(nav,bar);}
        if(tv&&activeNav>=0)nav.getChildAt(activeNav).requestFocus();
    }
    private void switchTab(String next){if(session==null)return;cancelHomeRetry();stopLivePages();collectionOpen=false;generation++;busy=false;if(!"home".equals(next))main.removeCallbacks(heroTick);if(!tab.equals(next)){tab=next;category="";categoryKey="";categoryName="Todos";query="";after=0;pageStack.clear();categories=new JSONArray();}showShell();load();if(nativeUpdater!=null)nativeUpdater.showWhenReady();}
    // ---- "Quem vai assistir?" (tela cheia pos-login, modelo da referencia) ----
    private String lastProfile(){try{return getSharedPreferences("wv_profiles",MODE_PRIVATE).getString("last","principal");}catch(Exception e){return "principal";}}
    private void saveLastProfile(String id){try{getSharedPreferences("wv_profiles",MODE_PRIVATE).edit().putString("last",id).apply();}catch(Exception ignored){}}
    private void persistProfilesCache(NativeProfiles fresh){
        if(session==null||fresh==null)return;
        try{JSONObject cache=NativeApi.json("account",fresh.account,"records",fresh.profileOnlyRecords());
            getSharedPreferences("wv_profiles",MODE_PRIVATE).edit()
                .putString("cache|"+session.revision,cache.toString()).apply();
        }catch(Exception ignored){}}
    private NativeProfiles cachedProfiles(){
        if(session==null)return null;
        try{String raw=getSharedPreferences("wv_profiles",MODE_PRIVATE).getString("cache|"+session.revision,null);
            return raw==null?null:new NativeProfiles(new JSONObject(raw));
        }catch(Exception e){return null;}}
    private String profilesSignature(NativeProfiles value){
        if(value==null)return "";
        StringBuilder out=new StringBuilder();
        for(java.util.Map.Entry<String,String> e:value.names.entrySet())
            out.append(e.getKey()).append('=').append(e.getValue()).append(':').append(value.avatars.get(e.getKey())).append(';');
        return out.toString();}
    private void refreshProfiles(boolean choose){
        final NativeApi.Session s=session;if(s==null)return;
        final long observedProgressEpoch=progressStateEpoch;
        if(choose){if(profiles==null)profiles=cachedProfiles();pickerNote="";showProfilePicker();}
        profileFetchIo.submit(()->{try{NativeProfiles fresh=new NativeProfiles(api.profileCloud(s,null));main.post(()->{if(session!=s||isFinishing())return;
            // A profile GET started before our acknowledged progress PUT
            // cannot replace the newer cloud snapshot on the main thread.
            if(observedProgressEpoch!=progressStateEpoch){refreshProfiles(choose);return;}
            boolean changed=!profilesSignature(fresh).equals(profilesSignature(profiles));boolean recordsChanged=profiles==null||!fresh.records.toString().equals(profiles.records.toString());
            profiles=fresh;persistProfilesCache(fresh);
            if(!fresh.names.containsKey(profile))profile="principal";
            if(choose&&profilePickerVisible&&!profileRetryId.isEmpty()){
                String id=profileRetryId;boolean override=profileRetryOverride;profileRetryId="";profileChoosing=false;
                pickerNote="";showProfilePicker();
                if(fresh.names.containsKey(id))chooseProfile(id,override,false);
                else if(profileStatus!=null){profileStatus.setText("Este perfil não está mais disponível. Escolha outro perfil.");profileStatus.setVisibility(View.VISIBLE);}
                return;
            }
            if(profilePickerVisible){pickerNote="";if(changed||pickerSignature.isEmpty())showProfilePicker();}
            else if(choose&&!profileChosen){showProfilePicker();}
            else if(fresh.names.containsKey(profile)){main.removeCallbacks(presenceTick);main.postDelayed(presenceTick,45000);if(recordsChanged&&!busy&&"home".equals(tab)&&cachedHome!=null){renderHomePreservingScroll();}}
        });}catch(Exception e){main.post(()->{if(session!=s||isFinishing())return;
            if(profilePickerVisible){
                finishProfileRevisionRetry("Não foi possível recuperar os perfis. Toque no perfil para tentar novamente.");
                if(profiles==null){pickerNote="error";showProfilePicker();}
                else{pickerNote="Perfis salvos neste aparelho. Sem sincronização agora — o catálogo abre normalmente.";showProfilePicker();}
            }else if(!choose){Toast.makeText(this,"Perfis na nuvem indisponíveis. Catálogo acessível; histórico não será alterado.",Toast.LENGTH_LONG).show();}
        });}});
    }
    private void profileDialog(){profileEditing=false;refreshProfiles(true);}
    /** Menu do avatar (header so busca+avatar): trocar/gerenciar
     *  perfis e Configuracoes continuam a um toque, sem botao extra. */
    private void avatarMenu(String profileLabel){
        Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout box=linear(LinearLayout.VERTICAL);padding(box,16);box.setBackground(bg(NativeWebLayout.SHEET,EDGE,24));
        box.addView(text("Perfil · "+profileLabel,22,WHITE,true));gap(box,12);
        settingsRow(box,dialog,"Minha lista","Filmes e séries salvos",()->switchTab("mylist"));
        settingsRow(box,dialog,"Favoritos","Títulos e canais favoritos",()->cloudCollection("favorite","Favoritos"));
        settingsRow(box,dialog,"Vistos por último","Continuar assistindo",()->cloudCollection("progress","Vistos por último"));
        settingsRow(box,dialog,"Trocar perfil",null,this::profileDialog);
        settingsRow(box,dialog,"Gerenciar perfis",null,this::manageProfiles);
        settingsRow(box,dialog,"Configurações",null,this::settings);
        box.addView(button("Voltar",false,dialog::dismiss));
        dialog.setContentView(box);dialog.show();if(dialog.getWindow()!=null){
            dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
            dialog.getWindow().setGravity(tv?Gravity.CENTER:Gravity.BOTTOM);
            dialog.getWindow().setLayout(Math.min(dp(600),getResources().getDisplayMetrics().widthPixels),-2);}
    }
    private static final int[] AVATAR_COLORS={0xff7442ba,0xff286f9b,0xffad4279,0xff258678,0xffaa6a28,0xff5a58b6};
    private static final String[] AVATAR_ICONS={"✦","●","◆","▲","♥","★"};
    private GradientDrawable avatarBg(int avatar,boolean focused,boolean last){
        GradientDrawable d=bg(AVATAR_COLORS[Math.abs(avatar)%AVATAR_COLORS.length],0,18);
        if(focused)d.setStroke(dp(3),WHITE);
        else if(last)d.setStroke(dp(3),PURPLE);
        else d.setStroke(dp(1),0x66504063);
        return d;}
    private View profileCell(String id,String name,int avatar,int size,boolean last){
        LinearLayout cell=linear(LinearLayout.VERTICAL);cell.setGravity(Gravity.CENTER_HORIZONTAL);
        cell.setFocusable(true);cell.setClickable(true);if(tv)cell.setFocusableInTouchMode(true);
        cell.setContentDescription("Perfil "+name+(last?", último utilizado":""));
        FrameLayout frame=new FrameLayout(this);frame.setPadding(dp(3),dp(3),dp(3),dp(3));frame.setClipChildren(false);
        ImageView art=new ImageView(this);art.setImageDrawable(new NativeProfileArt(avatar));
        art.setScaleType(ImageView.ScaleType.FIT_XY);frame.addView(art,new FrameLayout.LayoutParams(-1,-1));
        StateListDrawable states=new StateListDrawable();states.addState(new int[]{android.R.attr.state_focused},bg(0,WHITE,10));states.addState(new int[]{android.R.attr.state_pressed},bg(0,PURPLE,10));states.addState(new int[]{},bg(0,last?0xff7759b8:0,10));frame.setBackground(states);frame.setDuplicateParentStateEnabled(true);
        cell.addView(frame,new LinearLayout.LayoutParams(dp(size),dp(size)));
        if(profileEditing){ImageView icon=glyph("edit",WHITE);icon.setPadding(dp(8),dp(8),dp(8),dp(8));icon.setBackground(bg(0xd9151120,0,999));FrameLayout.LayoutParams ep=new FrameLayout.LayoutParams(dp(36),dp(36),Gravity.BOTTOM|Gravity.END);ep.setMargins(0,0,dp(7),dp(7));frame.addView(icon,ep);}
        gap(cell,8);TextView label=text(name,tv?16:14,WHITE,false);label.setGravity(Gravity.CENTER);label.setMaxLines(2);label.setEllipsize(TextUtils.TruncateAt.END);cell.addView(label,new LinearLayout.LayoutParams(dp(size+22),-2));
        cell.setOnFocusChangeListener((v,focused)->{
            v.animate().scaleX(focused?1.06f:1f).scaleY(focused?1.06f:1f).setDuration(140).start();});
        cell.setOnClickListener(v->{if(profileChoosing)return;if(profileEditing){if(profiles!=null)editProfile(session,profiles,id);}else{v.animate().scaleX(.97f).scaleY(.97f).setDuration(85).withEndAction(()->v.animate().scaleX(1f).scaleY(1f).setDuration(100).start()).start();chooseProfile(id,false);}});
        return cell;}
    private View addProfileCell(int size){
        LinearLayout cell=linear(LinearLayout.VERTICAL);cell.setGravity(Gravity.CENTER_HORIZONTAL);
        cell.setFocusable(true);cell.setClickable(true);if(tv)cell.setFocusableInTouchMode(true);
        cell.setContentDescription("Adicionar perfil");
        FrameLayout art=new FrameLayout(this);TextView plus=text("+",tv?55:47,0xff17121f,true);plus.setGravity(Gravity.CENTER);plus.setIncludeFontPadding(false);plus.setBackground(bg(WHITE,0,999));FrameLayout.LayoutParams pp=new FrameLayout.LayoutParams(dp(size*.53f),dp(size*.53f),Gravity.CENTER);art.addView(plus,pp);art.setBackground(bg(0x00000000,0,9));
        cell.addView(art,new LinearLayout.LayoutParams(dp(size),dp(size)));
        gap(cell,8);TextView label=text("Adicionar perfil",tv?16:14,WHITE,false);label.setGravity(Gravity.CENTER);label.setMaxLines(2);cell.addView(label,new LinearLayout.LayoutParams(dp(size+22),-2));
        cell.setOnFocusChangeListener((v,f)->{
            v.animate().scaleX(f?1.06f:1f).scaleY(f?1.06f:1f).setDuration(140).start();});
        cell.setOnClickListener(v->{
            if(session==null||profileChoosing)return;
            if(profiles==null){refreshProfiles(true);return;}
            if(profiles.names.size()>=5){Toast.makeText(this,"Limite de cinco perfis atingido.",Toast.LENGTH_LONG).show();return;}
            editProfile(session,profiles,null);});
        return cell;}
    private Button outlineButton(String title,Runnable click){
        Button b=new Button(this);b.setText(title);b.setAllCaps(false);b.setTextColor(WHITE);
        b.setTextSize(tv?18:16);b.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
        b.setMinHeight(dp(56));b.setMinimumHeight(dp(56));b.setPadding(dp(18),dp(8),dp(18),dp(8));
        GradientDrawable normal=new GradientDrawable();normal.setColor(0x00000000);
        normal.setCornerRadius(dp(14));normal.setStroke(dp(1),0xff6b6285);
        GradientDrawable focused=new GradientDrawable();focused.setColor(0xff422668);
        focused.setCornerRadius(dp(14));focused.setStroke(dp(2),WHITE);
        StateListDrawable states=new StateListDrawable();
        states.addState(new int[]{android.R.attr.state_focused},focused);
        states.addState(new int[]{android.R.attr.state_pressed},focused);
        states.addState(new int[]{},normal);
        b.setBackground(states);b.setOnClickListener(v->click.run());
        if(tv)b.setFocusableInTouchMode(true);
        return b;}
    private void showProfilePicker(){
        if(session==null)return;cancelHomeRetry();cancelVodArtRefresh(false);
        if(deferStartupScreen(this::showProfilePicker))return;
        activationVisible=false;profilePickerVisible=true;main.removeCallbacks(activationPoll);
        buildRoot();
        root.setBackgroundColor(0xff08090e);
        ScrollView scroll=hiddenScroll();scroll.setFillViewport(true);
        LinearLayout box=linear(LinearLayout.VERTICAL);box.setGravity(Gravity.CENTER_HORIZONTAL);
        box.setPadding(dp(12),dp(tv?9:12),dp(12),dp(24));
        scroll.addView(box,new ViewGroup.LayoutParams(-1,-1));
        root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        // Logomarca centralizada no topo (identidade WhoVision).
        TextView logo=text("WhoVision",tv?36:31,WHITE,true);
        SpannableString logoText=new SpannableString("WhoVision");
        logoText.setSpan(new ForegroundColorSpan(WHITE),0,3,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        logoText.setSpan(new ForegroundColorSpan(PURPLE),3,9,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        logo.setText(logoText);logo.setTypeface(Typeface.create("sans-serif-black",Typeface.BOLD_ITALIC));
        logo.setGravity(Gravity.CENTER);logo.setSingleLine(true);logo.setIncludeFontPadding(false);
        FrameLayout head=new FrameLayout(this);head.addView(logo,new FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));
        ImageButton edit=iconButton(profileEditing?"check":"edit",profileEditing?"Concluir edição":"Editar perfis",false,()->{if(!profileChoosing){profileEditing=!profileEditing;showProfilePicker();}});edit.setId(View.generateViewId());FrameLayout.LayoutParams editP=new FrameLayout.LayoutParams(dp(44),dp(44),Gravity.END|Gravity.CENTER_VERTICAL);head.addView(edit,editP);
        if(profileChosen){ImageButton back=iconButton("back","Voltar ao catálogo",false,()->{if(profileChoosing)return;profileEditing=false;showShell();load();});head.addView(back,new FrameLayout.LayoutParams(dp(44),dp(44),Gravity.START|Gravity.CENTER_VERTICAL));}
        box.addView(head,new LinearLayout.LayoutParams(-1,dp(54)));gap(box,tv?12:Math.max(22,Math.min(50,getResources().getConfiguration().screenHeightDp/12)));
        TextView title=text(profileEditing?"Gerenciar perfis":"Quem está assistindo?",tv?28:21,WHITE,true);title.setGravity(Gravity.CENTER);box.addView(title,new LinearLayout.LayoutParams(-1,-2));
        profileStatus=text(profileChoosing?"Validando perfil…":"",13,0xffc4a9f4,false);profileStatus.setGravity(Gravity.CENTER);profileStatus.setVisibility(profileChoosing?View.VISIBLE:View.GONE);box.addView(profileStatus,new LinearLayout.LayoutParams(-1,-2));gap(box,tv?15:20);
        pickerSignature=profilesSignature(profiles);
        if(profiles==null&&"error".equals(pickerNote)){
            TextView error=text("Não foi possível carregar os perfis agora. Nenhum perfil foi alterado.",15,MUTED,false);
            error.setGravity(Gravity.CENTER);error.setLineSpacing(0,1.3f);
            box.addView(error,new LinearLayout.LayoutParams(Math.min(dp(520),dp(widthDp()-48)),-2));gap(box,20);
            Button retry=button("Tentar novamente",true,()->{pickerNote="";refreshProfiles(true);});
            box.addView(retry,new LinearLayout.LayoutParams(Math.min(dp(420),dp(widthDp()-48)),dp(56)));gap(box,12);
            Button principal=outlineButton("Entrar como Principal",()->{
                profile="principal";profileChosen=true;saveLastProfile("principal");
                showShell();load();refreshProfiles(false);});
            box.addView(principal,new LinearLayout.LayoutParams(Math.min(dp(420),dp(widthDp()-48)),dp(56)));
            if(tv)retry.requestFocus();
            return;
        }
        if(profiles==null){
            android.widget.ProgressBar wait=new android.widget.ProgressBar(this);
            LinearLayout row=linear(LinearLayout.HORIZONTAL);row.setGravity(Gravity.CENTER);
            row.addView(wait,new LinearLayout.LayoutParams(dp(42),dp(42)));box.addView(row);gap(box,14);
            TextView loading=text("Carregando perfis…",15,MUTED,false);loading.setGravity(Gravity.CENTER);
            box.addView(loading,new LinearLayout.LayoutParams(-1,-2));
            return;
        }
        String last=lastProfile();
        java.util.List<String> ids=new java.util.ArrayList<>(profiles.names.keySet());
        int total=ids.size()+(ids.size()<5?1:0);
        int cols=tv?Math.min(6,Math.max(2,total)):widthDp()>=480?Math.max(2,Math.min(total,Math.min(5,widthDp()/142))):2;
        int cellWidth=tv?Math.min(150,Math.max(82,(widthDp()-60)/cols)):Math.min(152,(widthDp()-40)/cols);
        int size=tv?Math.min(cellWidth-16,Math.max(76,getResources().getConfiguration().screenHeightDp/3)):Math.max(72,Math.min(getResources().getConfiguration().screenHeightDp<450?100:120,cellWidth-14));
        java.util.List<View> cells=new java.util.ArrayList<>();
        View focusTarget=null;
        for(String id:ids){
            Integer avatar=profiles.avatars.get(id);
            View cell=profileCell(id,profiles.names.get(id),avatar==null?0:avatar,size,id.equals(last));
            cells.add(cell);if(id.equals(last))focusTarget=cell;
        }
        if(ids.size()<5)cells.add(addProfileCell(size));
        if(focusTarget==null&&!cells.isEmpty())focusTarget=cells.get(0);
        for(int start=0;start<cells.size();start+=cols){
            LinearLayout row=linear(LinearLayout.HORIZONTAL);row.setGravity(Gravity.CENTER);
            for(int i=start;i<Math.min(start+cols,cells.size());i++){
                LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(dp(cellWidth),-2);
                p.setMargins(dp(5),dp(6),dp(5),dp(12));row.addView(cells.get(i),p);
            }
            box.addView(row,new LinearLayout.LayoutParams(-1,-2));
        }
        if(!pickerNote.isEmpty()&&!"error".equals(pickerNote)){
            gap(box,16);TextView note=text(pickerNote,13,MUTED,false);
            note.setGravity(Gravity.CENTER);note.setLineSpacing(0,1.3f);
            box.addView(note,new LinearLayout.LayoutParams(Math.min(dp(560),dp(widthDp()-48)),-2));
        }
        // D-pad deterministico: grade + Gerenciar perfis.
        for(View cell:cells)cell.setId(View.generateViewId());
        
        for(int i=0;i<cells.size();i++){
            View cell=cells.get(i);int col=i%cols;
            if(col>0)cell.setNextFocusLeftId(cells.get(i-1).getId());
            if(col<cols-1&&i+1<cells.size())cell.setNextFocusRightId(cells.get(i+1).getId());
            if(i-cols>=0)cell.setNextFocusUpId(cells.get(i-cols).getId());else cell.setNextFocusUpId(edit.getId());
            if(i+cols<cells.size())cell.setNextFocusDownId(cells.get(i+cols).getId());
        }
        if(!cells.isEmpty())edit.setNextFocusDownId((focusTarget==null?cells.get(0):focusTarget).getId());
        if(tv&&focusTarget!=null)focusTarget.requestFocus();
    }
    private void finishProfileRevisionRetry(String note){
        if(profileRetryId.isEmpty())return;
        profileRetryId="";profileChoosing=false;
        if(profileStatus!=null){profileStatus.setText(note);profileStatus.setVisibility(View.VISIBLE);}
    }
    private void chooseProfile(String id,boolean override){chooseProfile(id,override,true);}
    private void chooseProfile(String id,boolean override,boolean allowRevisionRetry){
        final NativeApi.Session s=session;if(s==null||profiles==null||profileChoosing)return;final String previous=profile;final long request=++profileChoiceEpoch;
        profileChoosing=true;if(profileStatus!=null){profileStatus.setText("Abrindo "+profiles.names.get(id)+"…");profileStatus.setVisibility(View.VISIBLE);}
        profileIo.submit(()->{try{
            JSONObject check=api.profilePresence(s,id,presenceId,override?"claim":"check");
            if(!override&&!check.optBoolean("in_use"))api.profilePresence(s,id,presenceId,"claim");
            main.post(()->{
                if(request!=profileChoiceEpoch||session!=s||isFinishing())return;profileChoosing=false;if(profileStatus!=null)profileStatus.setVisibility(View.GONE);
                if(!override&&check.optBoolean("in_use")){premiumProfileConflict(id);return;}
                profile=id;profileChosen=true;profileEditing=false;saveLastProfile(id);images.scope(artScope(s));collectionEnriched.clear();collectionTried.clear();continueEnriched.clear();continueTried.clear();continueRetryCount.clear();main.removeCallbacks(presenceTick);main.postDelayed(presenceTick,45000);if(!previous.equals(id))beginEntrySync(s);else{showShell();load();refreshProfiles(false);maybeShowExpiry(s);}
                if(!previous.equals(id))profileIo.submit(()->{try{api.profilePresence(s,previous,presenceId,"release");}catch(Exception ignored){}});
            });
        }catch(Exception e){main.post(()->{if(request==profileChoiceEpoch&&session==s&&!isFinishing()){
            if(e instanceof NativeApi.ApiError){NativeApi.ApiError failure=(NativeApi.ApiError)e;
                if(failure.revisionConflict()&&allowRevisionRetry){
                    // Presence is revision-bound, just like the catalogue. Revalidate the
                    // license/list first, fetch fresh profiles, then retry once; no bypass.
                    profileRetryId=id;profileRetryOverride=override;
                    if(profileStatus!=null){profileStatus.setText("Atualizando catálogo e perfis…");profileStatus.setVisibility(View.VISIBLE);}
                    recoverRevision();return;
                }
                if(failure.status==401||failure.status==403){profileChoosing=false;if(profileStatus!=null){profileStatus.setText("Acesso recusado. Verificando licença…");profileStatus.setVisibility(View.VISIBLE);}verifySession(true);return;}
            }
            profileChoosing=false;if(profileStatus!=null){profileStatus.setText("Não foi possível validar. Toque no perfil para tentar novamente.");profileStatus.setVisibility(View.VISIBLE);}else Toast.makeText(this,"Não foi possível selecionar o perfil. Tente novamente.",Toast.LENGTH_LONG).show();
        }});}});
    }
    private void premiumProfileConflict(String id){
        LinearLayout box=linear(LinearLayout.VERTICAL);Dialog dialog=sheet("Perfil em uso",box,420);
        box.addView(text("Este perfil está sendo utilizado em outro aparelho.",15,MUTED,false));gap(box,14);
        box.addView(button("Usar mesmo assim",true,()->{dialog.dismiss();chooseProfile(id,true);}),new LinearLayout.LayoutParams(-1,dp(48)));gap(box,8);
        box.addView(button("Escolher outro",false,dialog::dismiss),new LinearLayout.LayoutParams(-1,dp(48)));displaySheet(dialog,420);
    }
    private <T>void settingRequest(NativeApi.Session s,Work<T> work,Done<T> done){
        if(settingsBusy||session!=s||s==null)return;settingsBusy=true;
        io.submit(()->{try{T value=work.run();main.post(()->{settingsBusy=false;if(session==s&&!isFinishing()&&!isDestroyed())done.done(value);});}
        catch(Exception ex){main.post(()->{settingsBusy=false;if(session!=s||isFinishing()||isDestroyed())return;String msg="Não foi possível confirmar a operação. Tente novamente.";
            if(ex instanceof NativeApi.ApiError){NativeApi.ApiError a=(NativeApi.ApiError)ex;if("parental_pin_invalid".equals(a.errorCode))msg="Senha incorreta.";else if(a.status==429)msg="Muitas tentativas. Aguarde antes de tentar novamente.";}
            Toast.makeText(this,msg,Toast.LENGTH_LONG).show();});}});
    }
    private void settingsRow(LinearLayout box,Dialog dialog,String title,String subtitle,Runnable action){
        LinearLayout row=linear(LinearLayout.HORIZONTAL);row.setGravity(Gravity.CENTER_VERTICAL);
        row.setFocusable(true);row.setClickable(true);row.setFocusableInTouchMode(tv);
        row.setBackground(bg(PANEL,EDGE,12));padding(row,11);
        String symbol=title.contains("lista")?"category":title.contains("histórico")?"close":title.contains("perfil")||title.contains("Perfil")?"profile":title.contains("Favorito")?"heart":title.contains("Player")||title.contains("buffer")?"settings":title.contains("Sair")?"back":"info";
        ImageView leading=glyph(symbol,PURPLE);LinearLayout.LayoutParams leadP=new LinearLayout.LayoutParams(dp(24),dp(24));leadP.rightMargin=dp(12);row.addView(leading,leadP);
        row.setOnFocusChangeListener((v,f)->row.setBackground(f?selectable(false):bg(PANEL,EDGE,12)));
        LinearLayout copy=linear(LinearLayout.VERTICAL);
        TextView name=text(title,16,WHITE,true);name.setMaxLines(1);
        name.setEllipsize(TextUtils.TruncateAt.END);copy.addView(name);
        if(subtitle!=null&&!subtitle.isEmpty()){
            TextView sub=text(subtitle,13,MUTED,false);sub.setMaxLines(2);
            sub.setEllipsize(TextUtils.TruncateAt.END);copy.addView(sub);
        }
        row.addView(copy,new LinearLayout.LayoutParams(0,-2,1));
        TextView chevron=text("›",22,PURPLE,true);chevron.setPadding(dp(10),0,dp(2),0);
        row.addView(chevron);
        row.setContentDescription(subtitle==null||subtitle.isEmpty()?title:title+", "+subtitle);
        row.setOnClickListener(v->{dialog.dismiss();action.run();});
        row.setMinimumHeight(dp(52));box.addView(row,new LinearLayout.LayoutParams(-1,-2));gap(box,6);
    }
    private void settingsSection(LinearLayout box,String title){
        gap(box,10);box.addView(text(title,14,WHITE,true));gap(box,6);
    }
    private boolean layoutTv(){if(session==null)return isTv();String choice=playbackPrefs().get("screen","auto");return "tv".equals(choice)||("auto".equals(choice)&&isTv());}
    private NativePlaybackPrefs playbackPrefs(){return new NativePlaybackPrefs(this,session==null?"preview":session.code,profile);}
    private boolean expiryOpen;private String expiryCheckedDay="";
    private void maybeShowExpiry(NativeApi.Session s){
        if(session!=s||!profileChosen||expiryOpen||!foreground)return;String day=new java.text.SimpleDateFormat("yyyy-MM-dd",java.util.Locale.ROOT).format(new java.util.Date());
        String scope=s.code+"|"+s.revision+"|"+day+"|"+s.expires;if(scope.equals(expiryCheckedDay))return;expiryCheckedDay=scope;
        entryIo.submit(()->{
            long list=NativeExpiry.seconds(s.listExpiry,java.util.TimeZone.getDefault());if(list<=0)try{list=NativeExpiry.seconds(api.playlistExpiry(s,mac),java.util.TimeZone.getDefault());}catch(Exception ignored){}
            final long listExpiry=list;main.post(()->{if(session!=s||!foreground||profilePickerVisible||entryVisible||isFinishing())return;long earliest=NativeExpiry.earliest(s.expires,listExpiry);if(!NativeExpiry.near(earliest,System.currentTimeMillis()/1000))return;
                String key=scope+"|"+listExpiry;if(getSharedPreferences("wv_expiry_notice",MODE_PRIVATE).getString("last","").equals(key))return;showExpiry(s,listExpiry,key);});
        });
    }
    private void showExpiry(NativeApi.Session s,long listExpiry,String notice){
        if(expiryOpen||session!=s)return;expiryOpen=true;long earliest=NativeExpiry.earliest(s.expires,listExpiry);boolean license=s.expires>0&&s.expires==earliest;
        Dialog d=new Dialog(this);d.requestWindowFeature(Window.FEATURE_NO_TITLE);
        FrameLayout screen=new FrameLayout(this);screen.setBackground(bg(0xff11141d,0xff292a38,20));
        LinearLayout card=linear(LinearLayout.VERTICAL);padding(card,tv?26:23);card.setBackground(bg(0xff1b1525,0xff6f4996,18));
        card.addView(text("Validade da assinatura",tv?30:25,WHITE,true));gap(card,16);
        card.addView(text((license?"Licença WhoVision":"Lista de reprodução")+" · "+NativeExpiry.remaining(earliest,System.currentTimeMillis()/1000)+" · "+formatExpiry(earliest),18,WHITE,false));gap(card,16);
        card.addView(text("Licença do aplicativo: "+formatExpiry(s.expires)+" · Lista: "+formatExpiry(listExpiry),16,MUTED,false));gap(card,18);
        LinearLayout actions=linear(LinearLayout.HORIZONTAL);Button account=button("Ver minha conta",true,()->{d.dismiss();settings();});account.setAllCaps(false);actions.addView(account,new LinearLayout.LayoutParams(0,dp(52),1.35f));
        Button understood=button("Entendi",false,d::dismiss);LinearLayout.LayoutParams up=new LinearLayout.LayoutParams(0,dp(52),1);up.leftMargin=dp(8);actions.addView(understood,up);card.addView(actions);
        FrameLayout.LayoutParams cp=new FrameLayout.LayoutParams(Math.min(dp(tv?640:440),getResources().getDisplayMetrics().widthPixels-dp(28)),-2,Gravity.CENTER);screen.addView(card,cp);
        ImageButton back=iconButton("back","Voltar",false,d::dismiss);FrameLayout.LayoutParams bp=new FrameLayout.LayoutParams(dp(48),dp(48),Gravity.TOP|Gravity.START);bp.setMargins(dp(13),dp(13),0,0);screen.addView(back,bp);
        d.setContentView(screen);d.setOnDismissListener(v->{expiryOpen=false;getSharedPreferences("wv_expiry_notice",MODE_PRIVATE).edit().putString("last",notice).apply();});
        d.show();if(d.getWindow()!=null){d.getWindow().setBackgroundDrawableResource(android.R.color.transparent);d.getWindow().setLayout(-1,-1);}if(tv)understood.requestFocus();
    }
    private String formatExpiry(long value){return value<=0?"Não informada":new java.text.SimpleDateFormat("dd/MM/yyyy",java.util.Locale.forLanguageTag("pt-BR")).format(new java.util.Date(value*1000));}
    private void settingsFact(LinearLayout box,String title,String value){
        LinearLayout row=linear(LinearLayout.HORIZONTAL);row.setGravity(Gravity.CENTER_VERTICAL);
        row.addView(text(title,12,MUTED,false),new LinearLayout.LayoutParams(0,-2,1));
        TextView data=text(value,13,WHITE,true);data.setGravity(Gravity.END);data.setMaxLines(2);
        row.addView(data,new LinearLayout.LayoutParams(0,-2,1));row.setPadding(0,dp(7),0,dp(7));box.addView(row);
    }
    private Dialog sheet(String title,LinearLayout box,int maxWidth){
        Dialog d=new Dialog(this);d.requestWindowFeature(Window.FEATURE_NO_TITLE);
        ScrollView scroll=hiddenScroll();scroll.setVerticalScrollBarEnabled(false);
        box.setBackground(bg(NativeWebLayout.SHEET,EDGE,22));padding(box,16);
        if(title!=null&&!title.isEmpty()){box.addView(text(title,22,WHITE,true));gap(box,12);}
        scroll.addView(box);d.setContentView(scroll);
        return d;
    }
    private void displaySheet(Dialog dialog,int maxWidth){
        dialog.show();if(dialog.getWindow()!=null){dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
            dialog.getWindow().setGravity(tv?Gravity.CENTER:Gravity.BOTTOM);
            dialog.getWindow().setLayout(Math.min(getResources().getDisplayMetrics().widthPixels,dp(maxWidth)),Math.min(getResources().getDisplayMetrics().heightPixels-dp(36),dp(780)));}
    }
    private void settings(){
        final NativeApi.Session s=session;if(s==null)return;
        LinearLayout box=linear(LinearLayout.VERTICAL);Dialog dialog=sheet("Configurações",box,600);
        String profileName=profiles==null?"Perfil principal":profiles.names.get(profile);
        if(profileName!=null)box.addView(text(profileName,13,MUTED,false));gap(box,6);
        LinearLayout card=linear(LinearLayout.VERTICAL);card.setBackground(bg(PANEL,EDGE,14));padding(card,14);
        card.addView(text("ASSINATURA",11,MUTED,true));gap(card,4);card.addView(text("● Ativo",20,0xff8ee4ab,true));
        long remaining=s.expires>0?Math.max(0,(s.expires-System.currentTimeMillis()/1000+86399)/86400):0;
        card.addView(text(s.expires>0?"Válido até "+formatExpiry(s.expires)+" · "+remaining+" dias restantes":"Validade não informada",13,MUTED,false));gap(card,6);
        settingsFact(card,"Licença WhoVision",formatExpiry(s.expires));
        TextView listExpiry=text("Validade da lista · Consultando…",12,MUTED,false);card.addView(listExpiry);
        settingsFact(card,"Catálogo","xtream".equals(s.mode)?"Xtream · sob demanda":"M3U indexada");
        settingsFact(card,"Provedor do aplicativo",s.brandName);
        settingsFact(card,"Este aparelho",mac);
        settingsFact(card,"Versão do player","WhoVision · Media3 nativo");
        box.addView(card);
        if(previewTestTransport==null)detailsIo.submit(()->{try{String expiry=api.playlistExpiry(s,mac);
            main.post(()->{if(dialog.isShowing()&&session==s)listExpiry.setText("Validade da lista · "+(expiry.isEmpty()?"Não informada":expiry));});}
            catch(Exception ignored){main.post(()->{if(dialog.isShowing())listExpiry.setText("Validade da lista · Não informada");});}});
        else listExpiry.setText("Validade da lista · Não informada");
        settingsSection(box,"Lista");
        settingsRow(box,dialog,"Atualizar lista",refreshingPlaylist?"Atualização em andamento":"Recarregar conteúdo do provedor",this::refreshSelectedPlaylist);
        settingsRow(box,dialog,"Minhas listas","Alternar listas vinculadas",this::playlistDialog);
        settingsRow(box,dialog,"Sair desta lista","Desconectar a lista atual",this::confirmDetach);
        settingsSection(box,"Perfil");
        settingsRow(box,dialog,"Trocar de perfil",profileName,this::profileDialog);
        settingsRow(box,dialog,"Gerenciar perfis","Criar, editar ou excluir",()->{profileEditing=true;refreshProfiles(true);});
        settingsRow(box,dialog,"Minha lista","Filmes e séries salvos",()->switchTab("mylist"));
        settingsRow(box,dialog,"Favoritos","Títulos e canais favoritos",()->cloudCollection("favorite","Favoritos"));
        settingsRow(box,dialog,"Vistos por último","Continuar assistindo",()->cloudCollection("progress","Vistos por último"));
        settingsRow(box,dialog,"Limpar histórico","Continuar assistindo da lista atual",this::clearHistory);
        settingsSection(box,"Segurança");
        settingsRow(box,dialog,"Controle dos pais","Senha para conteúdo adulto",this::parentalSettings);
        settingsSection(box,"Reprodução");
        settingsRow(box,dialog,"Player e buffer",NativePlaybackPrefs.label(playbackPrefs().buffer()),this::playerSettings);
        settingsRow(box,dialog,"Modo de buffer",("auto".equals(playbackPrefs().liveMode())?"Automático · ":"Manual · ")+NativePlaybackPrefs.label(playbackPrefs().effective(true)),this::bufferSettings);
        if(isTv()||tv){
            settingsRow(box,dialog,"Modo da tela",screenLabel(playbackPrefs().get("screen","auto")),this::screenSettings);
            settingsSection(box,"Desempenho");
            settingsRow(box,dialog,"Modo desempenho",playbackPrefs().enabled("performance")?"Ativado · destaques sem rotação automática":"Desativado",()->{NativePlaybackPrefs p=playbackPrefs();p.setEnabled("performance",!p.enabled("performance"));if(p.enabled("performance"))main.removeCallbacks(heroTick);else if("home".equals(tab))main.postDelayed(heroTick,6000);settings();});
        }
        settingsSection(box,"Aplicativo");
        settingsRow(box,dialog,"Buscar atualizações","Verificar nova versão do WhoVision",()->nativeUpdater.check(true));
        settingsRow(box,dialog,"Recarregar aplicativo","Atualizar a sessão e o catálogo",()->{clearCatalogCache();verifySession();showShell();load();});
        settingsRow(box,dialog,"Informações técnicas","Versão e motor de reprodução",()->new AlertDialog.Builder(this).setTitle("Informações técnicas").setMessage("WhoVision "+BuildConfig.VERSION_NAME+"\\nAndroid "+Build.VERSION.RELEASE+"\\nMedia3 · nativo\\n"+(tv?"TV / controle remoto":"Celular / toque")).setPositiveButton("Voltar",null).show());
        settingsRow(box,dialog,"Código de recuperação Android","Guardar acesso antes de limpar os dados",this::recoveryPrepareDialog);
        settingsRow(box,dialog,"Sair da conta","Encerrar sessão local sem remover a licença",this::logoutLocal);
        box.addView(button("Voltar",false,dialog::dismiss),new LinearLayout.LayoutParams(-1,dp(48)));
        displaySheet(dialog,600);
    }
    private String screenLabel(String mode){return "tv".equals(mode)?"TV":"touch".equals(mode)?"Celular":"Automático";}
    private void screenSettings(){
        NativePlaybackPrefs prefs=playbackPrefs();LinearLayout box=linear(LinearLayout.VERTICAL);Dialog d=sheet("Modo da tela",box,500);
        box.addView(text("Automático adapta a interface à tela. Esta escolha não força a rotação.",13,MUTED,false));gap(box,8);
        for(String choice:new String[]{"auto","touch","tv"}){boolean on=choice.equals(prefs.get("screen","auto"));box.addView(button(screenLabel(choice)+(on?" ✓":""),on,()->{prefs.set("screen",choice);d.dismiss();showShell();load();}));gap(box,6);}
        displaySheet(d,500);
    }
    private void confirmDetach(){
        final NativeApi.Session s=session;if(s==null)return;
        new AlertDialog.Builder(this).setTitle("Sair desta lista?")
            .setMessage("A TV e a licença continuam ativas. Depois é só entrar com outra lista.")
            .setNegativeButton("Cancelar",null).setPositiveButton("Sair da lista",(d,w)->settingRequest(s,()->{api.detachPlaylist(s);return true;},ok->logoutLocal())).show();
    }
    private void clearHistory(){
        final NativeApi.Session s=session;final String pid=profile;if(s==null)return;
        new AlertDialog.Builder(this).setTitle("Limpar histórico").setMessage("Apagar Continuar assistindo do perfil atual nesta lista? Seus favoritos e Minha lista serão preservados.")
            .setNegativeButton("Cancelar",null).setPositiveButton("Limpar histórico",(d,w)->settingRequest(s,()->{
                NativeProfiles latest=new NativeProfiles(api.profileCloud(s,null));
                for(int page=0;page<80;page++){
                    JSONArray batch=new JSONArray();
                    for(int n=0;n<latest.records.length()&&batch.length()<25;n++){JSONObject record=latest.records.optJSONObject(n);
                        if(record==null||!"progress".equals(record.optString("kind"))||!pid.equals(record.optString("profile"))||record.optJSONObject("value")==null)continue;
                        String key=record.optString("key");if(key.isEmpty())continue;
                        batch.put(NativeApi.json("kind","progress","profile",pid,"key",key,"value",JSONObject.NULL,"base_updated_at",record.optLong("updated_at")));
                    }
                    if(batch.length()==0)return latest;
                    JSONObject result=api.profileCloud(s,NativeApi.json("version",s.revision,"account",latest.account,"changes",batch));
                    NativeProfiles.requireNoConflict(result);latest=new NativeProfiles(result);
                }
                throw new java.io.IOException("Histórico muito grande; repita para continuar");
            },fresh->{profiles=fresh;Toast.makeText(this,"Histórico limpo",Toast.LENGTH_SHORT).show();load();})).show();
    }
    private String engineLabel(String value){return "exo".equals(value)?"ExoPlayer (Media3)":"vlc".equals(value)?"VLC (TS ao vivo)":"web".equals(value)?"Web (somente Ao vivo)":"Automático · Media3 primeiro";}
    private String preferredLiveFormat(NativeApi.Session s,JSONObject item){
        if(!"xtream".equals(s.mode))return "auto";
        NativePlaybackPrefs prefs=playbackPrefs();String selected=prefs.liveOutput();
        if(!"auto".equals(selected))return selected;
        String memory=prefs.rememberedLive(s.playlist,item.optString("media_format",""));
        String[] parts=memory.split("\\|",-1);return parts.length==2?NativeRecoveryPolicy.normalize(parts[1]):"auto";
    }
    private void playerSettings(){
        NativePlaybackPrefs prefs=playbackPrefs();LinearLayout box=linear(LinearLayout.VERTICAL);Dialog d=sheet("Player e buffer",box,540);
        box.addView(text("REPRODUÇÃO",12,PURPLE,true));gap(box,10);
        settingsRow(box,d,"Buffer",("auto".equals(prefs.liveMode())?"Automático · ":"")+NativePlaybackPrefs.label(prefs.effective(true)),()->choosePlaybackBuffer());
        settingsRow(box,d,"Player",engineLabel(prefs.liveEngine()),()->chooseLiveEngine());
        settingsRow(box,d,"Formato do ao vivo",NativeRecoveryPolicy.formatLabel(prefs.liveOutput())+(session!=null&&"m3u".equals(session.mode)?" · M3U mantém a fonte":""),()->chooseLiveFormat());
        settingsRow(box,d,"Zoom do ao vivo","auto".equals(prefs.liveAspectMode())?"Automático":prefs.liveZoom()+"%",()->chooseLiveZoom());
        settingsRow(box,d,"Enquadramento do ao vivo","auto".equals(prefs.liveAspectMode())?"Automático":prefs.cover()?"Preencher tela":"Imagem completa",()->chooseLiveZoom());
        settingsRow(box,d,"Tempo de abertura",prefs.timing()?"Mostrar":"Não mostrar",()->{prefs.setEnabled("timing",!prefs.timing());playerSettings();});
        settingsRow(box,d,"Maratona inteligente",prefs.marathon()?"Ativada · próximo episódio":"Desativada",()->{prefs.setEnabled("marathon",!prefs.marathon());playerSettings();});
        box.addView(text("Automático prioriza a fonte rápida e estável. As opções de motor e buffer são aplicadas na próxima abertura. Alternativas só são tentadas após falha.",12,MUTED,false));gap(box,8);
        box.addView(button("Fechar",false,()->{d.dismiss();settings();}));displaySheet(d,540);
    }
    private void choosePlaybackBuffer(){
        NativePlaybackPrefs prefs=playbackPrefs();LinearLayout box=linear(LinearLayout.VERTICAL);Dialog d=sheet("Buffer",box,500);
        String current="auto".equals(prefs.liveMode())?"auto":prefs.liveManual();
        for(String mode:new String[]{"auto","fast","normal","stable"}){
            String label="auto".equals(mode)?"Automático (recomendado)":NativePlaybackPrefs.label(mode);
            box.addView(button(label+(mode.equals(current)?" ✓":""),mode.equals(current),()->{
                prefs.set("liveMode","auto".equals(mode)?"auto":"manual");if(!"auto".equals(mode)){prefs.set("liveManual",mode);prefs.set("buffer",mode);}d.dismiss();playerSettings();}));
            gap(box,5);
        }displaySheet(d,500);
    }
    private void chooseLiveEngine(){
        NativePlaybackPrefs prefs=playbackPrefs();LinearLayout box=linear(LinearLayout.VERTICAL);Dialog d=sheet("Player",box,500);
        for(String engine:new String[]{"auto","exo","vlc","web"}){
            box.addView(button(engineLabel(engine)+(engine.equals(prefs.liveEngine())?" ✓":""),engine.equals(prefs.liveEngine()),()->{prefs.set("liveEngine",engine);d.dismiss();playerSettings();}));gap(box,5);
        }
        box.addView(text("VLC e Web dependem do formato, do aparelho e da origem autorizada. A prévia leve e filmes/séries usam Media3.",13,MUTED,false));displaySheet(d,500);
    }
    private void chooseLiveFormat(){
        NativePlaybackPrefs prefs=playbackPrefs();LinearLayout box=linear(LinearLayout.VERTICAL);Dialog d=sheet("Formato do ao vivo",box,500);
        for(String value:new String[]{"auto","m3u8","ts"}){box.addView(button(NativeRecoveryPolicy.formatLabel(value)+(value.equals(prefs.liveOutput())?" ✓":""),value.equals(prefs.liveOutput()),()->{prefs.set("liveOutput",value);d.dismiss();playerSettings();}));gap(box,6);}
        box.addView(text("Em listas M3U a URL original é preservada. HLS ou TS só é solicitado quando o provedor Xtream oferece esse formato.",13,MUTED,false));displaySheet(d,500);
    }
    private void chooseLiveZoom(){
        NativePlaybackPrefs prefs=playbackPrefs();LinearLayout box=linear(LinearLayout.VERTICAL);Dialog d=sheet("Zoom do ao vivo",box,500);
        String mode=prefs.liveAspectMode();for(String option:new String[]{"auto","contain","cover"}){String text="auto".equals(option)?"Automático (recomendado)":"cover".equals(option)?"Preencher tela":"Imagem inteira · 100%";
            box.addView(button(text+(option.equals(mode)?" ✓":""),option.equals(mode),()->{prefs.setLiveAspect(option,100);d.dismiss();playerSettings();}));gap(box,6);}
        for(int value:new int[]{110,120,130,150}){boolean selected="manual".equals(mode)&&value==prefs.liveZoom();box.addView(button("Zoom "+value+"%"+(selected?" ✓":""),selected,()->{prefs.setLiveAspect("manual",value);d.dismiss();playerSettings();}));gap(box,6);}displaySheet(d,500);
    }
    private void chooseBuffer(boolean live){
        NativePlaybackPrefs prefs=playbackPrefs();String[] modes={"fast","normal","stable"};String current=live?prefs.liveManual():prefs.buffer();
        LinearLayout box=linear(LinearLayout.VERTICAL);Dialog d=sheet(live?"Perfil manual":"Buffer",box,500);
        for(String mode:modes){box.addView(button(NativePlaybackPrefs.label(mode)+(mode.equals(current)?" ✓":""),mode.equals(current),()->{
            prefs.set(live?"liveManual":"buffer",mode);d.dismiss();if(live)bufferSettings();else playerSettings();}),new LinearLayout.LayoutParams(-1,dp(48)));gap(box,6);}
        displaySheet(d,500);
    }
    private void bufferSettings(){
        final NativeApi.Session s=session;if(s==null)return;
        NativePlaybackPrefs prefs=playbackPrefs();LinearLayout box=linear(LinearLayout.VERTICAL);Dialog d=sheet("Modo de buffer",box,540);
        box.addView(text(("auto".equals(prefs.liveMode())?"Automático · ":"Manual · ")+NativePlaybackPrefs.label(prefs.effective(true))+" · aplicado na próxima abertura",14,MUTED,false));gap(box,10);
        for(String mode:new String[]{"auto","manual"})box.addView(button(("auto".equals(mode)?"Automático (Recomendado)":"Manual")+(mode.equals(prefs.liveMode())?" ✓":""),mode.equals(prefs.liveMode()),()->{prefs.set("liveMode",mode);d.dismiss();bufferSettings();}));
        if("manual".equals(prefs.liveMode()))settingsRow(box,d,"Perfil de buffer",NativePlaybackPrefs.label(prefs.liveManual()),()->chooseBuffer(true));
        Button measure=button("Reavaliar conexão",false,()->{d.dismiss();settingRequest(s,()->api.networkProbe(s),result->{
            prefs.recordProbe(result[0],result[1]);Toast.makeText(this,Math.round(result[0])+" Mbps medidos",Toast.LENGTH_LONG).show();bufferSettings();});});
        box.addView(measure);box.addView(button("Voltar",false,()->{d.dismiss();settings();}));displaySheet(d,540);
    }
    private void logoutLocal(){
        final NativeApi.Session prev=session;final String p=profile;if(prev==null)return;
        io.submit(()->{try{api.profilePresence(prev,p,presenceId,"release");}catch(Exception ignored){}});
        main.removeCallbacks(presenceTick);main.removeCallbacks(revalidateTick);generation++;busy=false;refreshingPlaylist=false;session=null;
        clearCatalogCache();purgeDiskCache();profiles=null;profileChosen=false;playing=null;resumeHistory.clear();store.pause();images.clear();showActivation("Sessão local encerrada. Verifique a ativação para entrar novamente.");
    }
    private void manageProfiles(){
        final NativeApi.Session s=session;if(s==null)return;
        settingRequest(s,()->new NativeProfiles(api.profileCloud(s,null)),fresh->{
            profiles=fresh;persistProfilesCache(fresh);if(profilePickerVisible)showProfilePicker();
            String[] ids=fresh.names.keySet().toArray(new String[0]);String[] labels=fresh.names.values().toArray(new String[0]);
            AlertDialog.Builder b=new AlertDialog.Builder(this).setTitle("Gerenciar perfis").setItems(labels,(d,w)->editProfile(s,fresh,ids[w])).setNegativeButton("Voltar",null);
            if(ids.length<5)b.setPositiveButton("Novo perfil",(d,w)->editProfile(s,fresh,null));b.show();
        });
    }
    private void editProfile(NativeApi.Session s,NativeProfiles snapshot,String id){
        if(session!=s)return;final String key=id==null?"p"+UUID.randomUUID().toString().replace("-",""):id;
        LinearLayout box=linear(LinearLayout.VERTICAL);Dialog dialog=sheet(id==null?"Novo perfil":"Editar perfil",box,520);
        box.addView(text("Nome do perfil",13,MUTED,true));gap(box,4);
        EditText name=loginField("Nome do perfil",false);name.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(24)});
        if(id!=null)name.setText(snapshot.names.get(id));box.addView(name,new LinearLayout.LayoutParams(-1,dp(48)));
        gap(box,14);box.addView(text("Escolha um avatar",14,WHITE,true));gap(box,10);
        Integer saved=snapshot.avatars.get(key);final int[] selected={saved==null?0:saved%AVATAR_COLORS.length};
        java.util.List<Button> choices=new java.util.ArrayList<>();
        for(int from=0;from<AVATAR_COLORS.length;from+=3){LinearLayout row=linear(LinearLayout.HORIZONTAL);
            for(int k=from;k<Math.min(from+3,AVATAR_COLORS.length);k++){final int index=k;
                Button choice=button("",false,()->{});NativeProfileArt art=new NativeProfileArt(index);art.setBounds(0,0,dp(48),dp(48));choice.setCompoundDrawables(null,art,null,null);choice.setGravity(Gravity.CENTER);choice.setTextSize(28);
                choice.setContentDescription("Avatar "+(index+1));choice.setBackground(avatarBg(index,false,index==selected[0]));
                choice.setOnFocusChangeListener((v,f)->choice.setBackground(avatarBg(index,f,index==selected[0])));
                choice.setOnClickListener(v->{selected[0]=index;for(int n=0;n<choices.size();n++)choices.get(n).setBackground(avatarBg(n,choices.get(n).hasFocus(),n==index));});
                choices.add(choice);
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,dp(70),1);lp.setMargins(dp(3),dp(3),dp(3),dp(3));row.addView(choice,lp);}
            box.addView(row);}
        gap(box,14);LinearLayout actions=linear(LinearLayout.HORIZONTAL);
        Button cancel=button("Cancelar",false,dialog::dismiss);actions.addView(cancel,new LinearLayout.LayoutParams(0,dp(48),1));
        Button save=button("Salvar",true,()->{String value=name.getText().toString().trim();if(value.isEmpty()){name.setError("Informe o nome");return;}dialog.dismiss();saveProfile(s,snapshot,key,value,selected[0],false);});
        LinearLayout.LayoutParams sp=new LinearLayout.LayoutParams(0,dp(48),1);sp.leftMargin=dp(8);actions.addView(save,sp);box.addView(actions);
        if(id!=null&&!id.equals("principal")){gap(box,8);box.addView(button("Excluir perfil",false,()->new AlertDialog.Builder(this).setTitle("Excluir perfil?")
            .setMessage("O perfil e seu histórico serão removidos da conta sincronizada. A licença e as listas serão preservadas.")
            .setNegativeButton("Cancelar",null).setPositiveButton("Excluir",(d,w)->{dialog.dismiss();saveProfile(s,snapshot,key,"",0,true);}).show()));}
        displaySheet(dialog,520);
    }
    private void saveProfile(NativeApi.Session s,NativeProfiles snapshot,String id,String name,int avatar,boolean delete){
        settingRequest(s,()->{JSONObject response=api.profileCloud(s,snapshot.profileChange(s,id,name,avatar,delete));NativeProfiles.requireNoConflict(response);return new NativeProfiles(response);},fresh->{
            profiles=fresh;persistProfilesCache(fresh);boolean changed=!fresh.names.containsKey(profile);
            Toast.makeText(this,delete?"Perfil excluído":"Perfil salvo",Toast.LENGTH_SHORT).show();
            if(profilePickerVisible){if(changed)profile="principal";pickerNote="";showProfilePicker();}
            else if(changed){images.scope(artScope(s));chooseProfile("principal",false);}
            else {showShell();load();manageProfiles();}
        });
    }
    private void playlistDialog(){
        final NativeApi.Session s=session;if(s==null)return;
        settingRequest(s,()->api.playlists(s),rows->{if(rows.length()==0){new AlertDialog.Builder(this).setTitle("Minhas listas").setMessage("Nenhuma lista liberada pelo administrador.").setPositiveButton("Voltar",null).show();return;}
            String[] labels=new String[rows.length()];for(int n=0;n<rows.length();n++){JSONObject row=rows.optJSONObject(n);labels[n]=row.optString("name")+(row.optBoolean("selected")?" • Em uso":"")+"\n"+("xtream".equals(row.optString("mode"))?"Xtream":row.optInt("count")+" itens");}
            new AlertDialog.Builder(this).setTitle("Minhas listas autorizadas").setItems(labels,(d,w)->{JSONObject row=rows.optJSONObject(w);if(row==null||row.optBoolean("selected"))return;
                new AlertDialog.Builder(this).setTitle("Trocar a lista ativa?").setMessage(row.optString("name")+" será utilizada neste aparelho. As suas outras listas permanecem vinculadas.")
                    .setPositiveButton("Selecionar",(dd,ww)->switchPlaylist(s,row.optString("id"))).setNegativeButton("Cancelar",null).show();}).setNegativeButton("Voltar",null).show();
        });
    }
    private void switchPlaylist(NativeApi.Session s,String id){
        final String oldProfile=profile;settingRequest(s,()->{try{api.profilePresence(s,oldProfile,presenceId,"release");}catch(Exception ignored){}api.selectPlaylist(s,id);try{return installedStatus(s.token,false);}catch(Exception ex){return null;}},next->{
            if(next==null){generation++;busy=false;session=null;resumeHistory.clear();profiles=null;clearCatalogCache();images.clear();showActivation("Lista alterada. Verifique a ativação para abrir o novo catálogo.");return;}
            applySession(next,true);Toast.makeText(this,"Lista selecionada",Toast.LENGTH_SHORT).show();
        });
    }
    private void applySession(NativeApi.Session next,boolean resetProfile){
        generation++;busy=false;resumeHistory.clear();session=next;reportPlatform(next);refreshingPlaylist=false;clearCatalogCache();profiles=null;if(resetProfile)profile="principal";
        images.scope(artScope(next));tab="home";category="";categoryKey="";categoryName="Todos";query="";after=0;if(resetProfile)profileChosen=false;beginEntrySync(next);
    }
    private void refreshSelectedPlaylist(){
        final NativeApi.Session s=session;if(s==null||refreshingPlaylist)return;
        settingRequest(s,()->{JSONArray lists=api.playlists(s);for(int n=0;n<lists.length();n++){JSONObject row=lists.optJSONObject(n);if(row.optBoolean("selected"))return api.refreshPlaylist(s,row.optString("id"));}throw new java.io.IOException("Lista não selecionada");},result->{
            String state=result.optString("state"),owner=result.optString("playlist"),job=result.optString("id");
            if("ready".equals(state)){finishRefresh(s);return;}
            if(("queued".equals(state)||"running".equals(state))&&NativeApi.playlistId(s,owner)&&!job.isEmpty()){refreshingPlaylist=true;Toast.makeText(this,"Atualizando lista em segundo plano",Toast.LENGTH_LONG).show();pollRefresh(s,owner,job,0);}
            else Toast.makeText(this,"Não foi possível iniciar a atualização.",Toast.LENGTH_LONG).show();
        });
    }
    private void pollRefresh(NativeApi.Session s,String owner,String job,int attempt){
        if(session!=s||isFinishing()||!refreshingPlaylist)return;
        if(attempt>=40){refreshingPlaylist=false;Toast.makeText(this,"Atualização ainda em processamento. O catálogo anterior continua disponível.",Toast.LENGTH_LONG).show();return;}
        main.postDelayed(()->{if(session!=s||isFinishing()||!refreshingPlaylist)return;io.submit(()->{try{JSONObject status=api.playlistRefreshStatus(s,owner,job);main.post(()->{
            if(session!=s||!refreshingPlaylist||isFinishing())return;String state=status.optString("state");
            if("ready".equals(state)){refreshingPlaylist=false;finishRefresh(s);}
            else if("queued".equals(state)||"running".equals(state))pollRefresh(s,owner,job,attempt+1);
            else{refreshingPlaylist=false;Toast.makeText(this,"Atualização não concluída. O catálogo anterior foi preservado.",Toast.LENGTH_LONG).show();}
        });}catch(Exception ex){main.post(()->{if(session==s){refreshingPlaylist=false;Toast.makeText(this,"Não foi possível confirmar a atualização. Tente mais tarde.",Toast.LENGTH_LONG).show();}});}});},3000);
    }
    private void finishRefresh(NativeApi.Session s){
        settingRequest(s,()->installedStatus(s.token,false),next->{applySession(next,false);Toast.makeText(this,"Lista atualizada",Toast.LENGTH_SHORT).show();});
    }
    private void parentalSettings(){
        final NativeApi.Session s=session;if(s==null)return;
        settingRequest(s,()->api.parental(s,"status",null,null),status->{
            boolean configured=status.optBoolean("configured"),enabled=status.optBoolean("enabled");
            boolean unlocked=s.parentalUnlocked();
            String[] labels=!configured?new String[]{"Criar senha e ativar proteção"}
                :enabled?new String[]{unlocked?"Bloquear agora":"Desbloquear com PIN","Alterar senha","Desativar proteção"}
                :new String[]{"Ativar proteção","Alterar senha"};
            new AlertDialog.Builder(this).setTitle("Controle dos pais • "+(enabled?(unlocked?"Desbloqueado por alguns minutos":"Ativo"):"Desativado")).setItems(labels,(d,w)->{
                if(!configured)pinDialog(s,"setup");
                else if(enabled&&w==0){if(unlocked)settingRequest(s,()->api.parental(s,"lock",null,null),r->{clearCatalogCache();showShell();load();Toast.makeText(this,"Conteúdo restrito bloqueado",Toast.LENGTH_SHORT).show();});else pinDialog(s,"unlock");}
                else if(w==1)pinDialog(s,"change");
                else pinDialog(s,enabled?"disable":"enable");
            }).setNegativeButton("Voltar",null).show();
        });
    }
    private EditText pinField(String hint){
        EditText v=new EditText(this);v.setSingleLine(true);v.setHint(hint);v.setInputType(android.text.InputType.TYPE_CLASS_NUMBER|android.text.InputType.TYPE_NUMBER_VARIATION_PASSWORD);v.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(4)});v.setSaveEnabled(false);return v;
    }
    private void pinDialog(NativeApi.Session s,String action){
        LinearLayout box=linear(LinearLayout.VERTICAL);padding(box,12);EditText current=pinField(action.equals("setup")?"Nova senha (4 dígitos)":"Senha atual");box.addView(current);
        EditText next=pinField("Nova senha"),confirm=pinField("Repita a nova senha");
        if(action.equals("change"))box.addView(next);if(action.equals("change")||action.equals("setup"))box.addView(confirm);
        box.addView(text(action.equals("unlock")?"O desbloqueio vale por alguns minutos só neste aparelho e nesta lista.":"A senha é confirmada no servidor e nunca fica salva no aparelho.",13,MUTED,false));
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Controle dos pais").setView(box).setPositiveButton("Confirmar",(d,w)->{}).setNegativeButton("Cancelar",null).create();dialog.show();dialog.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{String pin=current.getText().toString(),newPin=next.getText().toString();boolean change=action.equals("change"),setup=action.equals("setup");if(!pin.matches("[0-9]{4}")||change&&!newPin.matches("[0-9]{4}")||(change||setup)&&!(change?newPin:pin).equals(confirm.getText().toString())){current.setError("Confira os quatro números e a confirmação");return;}current.setText("");next.setText("");confirm.setText("");dialog.dismiss();
            settingRequest(s,()->api.parental(s,action,pin,change?newPin:null),status->{
                if(action.equals("unlock")){clearCatalogCache();showShell();load();Toast.makeText(this,"Desbloqueado por alguns minutos",Toast.LENGTH_LONG).show();}
                else{clearCatalogCache();Toast.makeText(this,"Proteção atualizada",Toast.LENGTH_SHORT).show();parentalSettings();}
            });});
    }
    private void recoveryPrepareDialog(){
        final NativeApi.Session s=session;if(s==null)return;
        new AlertDialog.Builder(this).setTitle("Gerar código de recuperação?").setMessage("Código de uso único, válido por 30 dias neste aparelho. Gerar um novo invalida o código anterior. Guarde-o em local seguro.")
            .setPositiveButton("Gerar",(d,w)->settingRequest(s,()->api.recoveryPrepare(s,mac),result->{AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Código de recuperação").setMessage(result.optString("recovery_code")+"\n\nGuarde este código fora do aplicativo. Não compartilhe com terceiros.").setPositiveButton("Fechar",null).create();dialog.show();dialog.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);})).setNegativeButton("Cancelar",null).show();
    }
    private void recoveryRestoreDialog(){
        if(session!=null||busy)return;EditText input=new EditText(this);input.setHint("Código de 16 caracteres");input.setSingleLine(true);input.setSaveEnabled(false);input.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(32)});
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Recuperar acesso deste aparelho").setView(input).setPositiveButton("Recuperar",(d,w)->{}).setNegativeButton("Cancelar",null).create();dialog.show();dialog.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{String code=input.getText().toString().trim();if(!code.toUpperCase(java.util.Locale.US).replaceAll("[-\\s]","").matches("[A-Z2-7]{16}")){input.setError("Informe os 16 caracteres");return;}input.setText("");dialog.dismiss();if(busy)return;busy=true;final int mark=++generation;
            io.submit(()->{try{String token=api.recoveryRestore(mac,code);if(mark!=generation||isFinishing())return;store.save(token);rememberInstallation(token);main.post(()->{if(mark!=generation||isFinishing())return;store.resume();busy=false;connect(true);});}
                catch(Exception e){main.post(()->{if(mark!=generation||isFinishing())return;busy=false;showActivation("Código inválido ou expirado. Confira e tente novamente.");});}});});
    }
    private SearchPanel searchPanel;
    private final ThreadPoolExecutor searchIo=(ThreadPoolExecutor)Executors.newFixedThreadPool(6);
    private void closeSearch(){if(searchPanel!=null)searchPanel.dialog.dismiss();}
    private void globalSearchDialog(){
        if(session==null)return;if(searchPanel!=null){searchPanel.dialog.dismiss();}
        cancelHomeRetry();cancelVodArtRefresh(false);SearchPanel panel=new SearchPanel(session,profile);searchPanel=panel;panel.show();
    }
    /** Full-screen, profile-scoped search. A new query invalidates old responses immediately;
     * the debounce bounds server load, while each family's first page appears independently. */
    private final class SearchPanel {
        final NativeApi.Session owner;final String pid,historyKey;final boolean unlocked;
        final Dialog dialog=new Dialog(NativeMainActivity.this);
        final NativeSearchState state=new NativeSearchState();
        final Future<?>[] tasks=new Future<?>[3];final boolean[] fetching=new boolean[3];final int[] groupRetries=new int[3];
        final LinearLayout[] sections=new LinearLayout[3];final Button[] filters=new Button[4];
        LinearLayout surface,body,recentBox;HorizontalScrollView filterRail;ScrollView scroll;
        EditText input;TextView status;Runnable debounce;int selected=-1;boolean closed,started;
        SearchPanel(NativeApi.Session s,String profileId){
            owner=s;pid=profileId;unlocked=s.parentalUnlocked();historyKey="query|"+s.code+"|"+s.playlist+"|"+pid;
        }
        boolean valid(){return !closed&&searchPanel==this&&session==owner&&profile.equals(pid)&&!isFinishing()&&owner.parentalUnlocked()==unlocked;}
        JSONArray history(){try{return new JSONArray(getSharedPreferences("wv_search_history",MODE_PRIVATE).getString(historyKey,"[]"));}catch(Exception ignored){return new JSONArray();}}
        void remember(String term){if(term.trim().isEmpty())return;
            getSharedPreferences("wv_search_history",MODE_PRIVATE).edit().putString(historyKey,NativeSearchState.remember(history(),term).toString()).apply();}
        void hideKeyboard(){((android.view.inputmethod.InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(input.getWindowToken(),0);}
        void show(){
            dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
            surface=linear(LinearLayout.VERTICAL);surface.setBackgroundColor(BG);
            int side=tv?22:14;surface.setPadding(dp(side),dp(tv?12:14),dp(side),dp(8));
            LinearLayout top=linear(LinearLayout.HORIZONTAL);top.setGravity(Gravity.CENTER_VERTICAL);
            ImageButton back=iconButton("back","Voltar da pesquisa",false,dialog::dismiss);
            top.addView(back,new LinearLayout.LayoutParams(dp(tv?52:44),dp(tv?52:44)));
            LinearLayout field=linear(LinearLayout.HORIZONTAL);field.setGravity(Gravity.CENTER_VERTICAL);field.setBackground(bg(PANEL,EDGE,28));
            LinearLayout.LayoutParams fieldParams=new LinearLayout.LayoutParams(0,dp(tv?56:48),1);fieldParams.leftMargin=dp(10);top.addView(field,fieldParams);
            ImageView searchGlyph=glyph("search",MUTED);LinearLayout.LayoutParams gp=new LinearLayout.LayoutParams(dp(22),dp(22));gp.leftMargin=dp(13);gp.rightMargin=dp(5);field.addView(searchGlyph,gp);
            input=new EditText(NativeMainActivity.this);input.setHint("Filme, série ou canal");input.setSingleLine(true);
            input.setContentDescription("Pesquisar filme, série ou canal");input.setTextColor(WHITE);input.setHintTextColor(MUTED);input.setTextSize(tv?21:16);
            input.setPadding(dp(4),0,dp(4),0);input.setBackgroundColor(Color.TRANSPARENT);
            input.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
            input.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(180)});
            input.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH);
            field.addView(input,new LinearLayout.LayoutParams(0,-1,1));
            Button clear=button("×",false,()->{input.setText("");input.requestFocus();});clear.setContentDescription("Limpar pesquisa");clear.setTextSize(20);
            clear.setBackgroundColor(Color.TRANSPARENT);clear.setPadding(0,0,0,0);field.addView(clear,new LinearLayout.LayoutParams(dp(40),-1));
            surface.addView(top);gap(surface,12);
            filterRail=hiddenRail();LinearLayout filterRow=linear(LinearLayout.HORIZONTAL);
            for(int n=0;n<4;n++){final int index=n-1;Button b=button(n==0?"Tudo":NativeSearchState.LABELS[n-1],n==0,()->select(index));b.setTextSize(tv?16:13);filters[n]=b;
                LinearLayout.LayoutParams fp=new LinearLayout.LayoutParams(-2,dp(tv?48:40));fp.rightMargin=dp(7);filterRow.addView(b,fp);}
            filterRail.addView(filterRow);surface.addView(filterRail);filterRail.setVisibility(View.GONE);
            status=text("",13,MUTED,false);status.setPadding(dp(4),dp(8),dp(4),dp(4));status.setVisibility(View.GONE);surface.addView(status);
            scroll=hiddenScroll();scroll.setFillViewport(true);body=linear(LinearLayout.VERTICAL);scroll.addView(body);surface.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
            recentBox=linear(LinearLayout.VERTICAL);body.addView(recentBox);
            for(int n=0;n<3;n++){sections[n]=linear(LinearLayout.VERTICAL);body.addView(sections[n]);sections[n].setVisibility(View.GONE);}
            showRecent();
            input.addTextChangedListener(new android.text.TextWatcher(){
                public void beforeTextChanged(CharSequence s,int start,int count,int after){}
                public void onTextChanged(CharSequence s,int start,int before,int count){changed(false);}
                public void afterTextChanged(android.text.Editable e){}
            });
            input.setOnEditorActionListener((v,action,event)->{
                if(action==android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH||
                    (event!=null&&event.getKeyCode()==android.view.KeyEvent.KEYCODE_ENTER&&event.getAction()==android.view.KeyEvent.ACTION_UP)){
                    String term=input.getText().toString().trim();if(!term.isEmpty()){remember(term);changed(true);}hideKeyboard();return true;
                }return false;});
            dialog.setContentView(surface);dialog.setOnDismissListener(d->{if(!closed){if(valid()&&started)remember(state.term());closed=true;cancel();state.start("");if(searchPanel==this){searchPanel=null;scheduleHomeRefresh();scheduleVisibleVodArtRefresh();}}});
            dialog.show();Window w=dialog.getWindow();if(w!=null){
                w.setBackgroundDrawableResource(android.R.color.transparent);
                w.setStatusBarColor(BG);w.setNavigationBarColor(BG);
                w.setLayout(-1,-1);w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE|(tv?WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN:WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE));
            }
            input.requestFocus();
            if(!tv)input.post(()->{if(valid())((android.view.inputmethod.InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).showSoftInput(input,android.view.inputmethod.InputMethodManager.SHOW_IMPLICIT);});
        }
        void cancel(){
            if(debounce!=null)main.removeCallbacks(debounce);debounce=null;
            for(int i=0;i<3;i++){if(tasks[i]!=null)tasks[i].cancel(true);tasks[i]=null;fetching[i]=false;groupRetries[i]=0;}searchIo.purge();
        }
        void showRecent(){
            recentBox.removeAllViews();recentBox.setVisibility(View.VISIBLE);JSONArray list=history();
            LinearLayout head=linear(LinearLayout.HORIZONTAL);head.setGravity(Gravity.CENTER_VERTICAL);
            head.addView(text("BUSCAS RECENTES",14,MUTED,true),new LinearLayout.LayoutParams(0,-2,1));
            if(list.length()>0){Button clear=button("Limpar",false,()->{getSharedPreferences("wv_search_history",MODE_PRIVATE).edit().remove(historyKey).apply();showRecent();});head.addView(clear,new LinearLayout.LayoutParams(-2,dp(40)));}
            recentBox.addView(head);gap(recentBox,8);
            if(list.length()==0){recentBox.addView(text("Suas buscas aparecerão aqui.",14,MUTED,false));return;}
            for(int i=0;i<list.length();i++){final String term=list.optString(i);Button item=button("◷  "+term,false,()->{input.setText(term);input.setSelection(input.length());remember(term);changed(true);hideKeyboard();});item.setGravity(Gravity.CENTER_VERTICAL|Gravity.START);
                recentBox.addView(item,new LinearLayout.LayoutParams(-2,dp(44)));gap(recentBox,7);}
        }
        void changed(boolean immediate){
            if(!valid())return;String term=input.getText().toString().trim();
            if(immediate&&term.equals(state.term())&&started&&debounce==null)return;
            cancel();long mark=state.start(term);started=false;selected=-1;
            for(int i=0;i<3;i++){sections[i].removeAllViews();sections[i].setVisibility(View.GONE);}
            status.setVisibility(View.GONE);scroll.scrollTo(0,0);
            if(term.isEmpty()){filterRail.setVisibility(View.GONE);showRecent();return;}
            recentBox.setVisibility(View.GONE);filterRail.setVisibility(View.VISIBLE);updateFilters();
            status.setText(term.length()<2&&!immediate?"Digite mais uma letra para pesquisar…":"Buscando…");status.setVisibility(View.VISIBLE);
            if(term.length()<2&&!immediate)return;
            debounce=()->{debounce=null;if(!valid()||!state.active(mark))return;started=true;for(int i=0;i<3;i++)fetch(i,null,mark);};
            if(immediate)debounce.run();else main.postDelayed(debounce,260);
        }
        void select(int index){hideKeyboard();selected=index;updateFilters();for(int i=0;i<3;i++)paint(i);scroll.scrollTo(0,0);}
        void updateFilters(){
            for(int n=0;n<4;n++){filters[n].setText(n==0?"Tudo":NativeSearchState.LABELS[n-1]+" "+state.count(n-1));filters[n].setBackground(selectable(selected==n-1));}
        }
        void fetch(int i,Object cursor,long mark){
            if(!valid()||!state.active(mark)||fetching[i])return;fetching[i]=true;
            final String term=state.term();
            tasks[i]=searchIo.submit(()->{try{
                JSONObject page=api.searchPage(owner,NativeSearchState.KINDS[i],term,cursor);
                main.post(()->{if(!valid()||!state.active(mark))return;fetching[i]=false;tasks[i]=null;
                    if(state.accept(mark,i,cursor,page)){updateFilters();paint(i);updateStatus();
                        if(state.groupPending(i)&&groupRetries[i]<5){
                            long[] delays={2000,3500,6000,10000,15000};long wait=delays[groupRetries[i]++];
                            main.postDelayed(()->{if(valid()&&state.active(mark)&&state.groupPending(i))fetch(i,null,mark);},wait);
                        }
                    }});
            }catch(Exception e){main.post(()->{if(!valid()||!state.active(mark))return;fetching[i]=false;tasks[i]=null;
                if(e instanceof NativeApi.ApiError){NativeApi.ApiError apiError=(NativeApi.ApiError)e;
                    if(apiError.revisionConflict()||apiError.status==401||apiError.status==403){dialog.dismiss();recoverRevision();return;}}
                if(state.fail(mark,i)){updateFilters();paint(i);updateStatus();}
            });}});
            paint(i);
        }
        void updateStatus(){boolean pending=false,any=false,failed=false;for(int i=0;i<3;i++){pending|=fetching[i];any|=state.rows(i).length()>0;failed|=state.failed(i);}
            status.setVisibility(pending||!any&&!failed?View.VISIBLE:View.GONE);
            status.setText(pending?"Buscando mais resultados…":"Nenhum conteúdo encontrado.");
        }
        void open(JSONObject item){if(!valid()){dialog.dismiss();return;}remember(state.term());hideKeyboard();details(item);}
        void paint(int i){
            LinearLayout section=sections[i];section.removeAllViews();
            if(selected!=-1&&selected!=i){section.setVisibility(View.GONE);return;}
            JSONArray rows=state.rows(i);int count=rows.length();
            if(count==0&&!state.failed(i)&&(!state.received(i)||selected==-1)){
                section.setVisibility(View.GONE);return;
            }
            section.setVisibility(View.VISIBLE);gap(section,13);
            section.addView(text(NativeSearchState.LABELS[i].toUpperCase(java.util.Locale.forLanguageTag("pt-BR")),14,MUTED,true));gap(section,9);
            if(state.groupPending(i))section.addView(text("Organizando versões…",13,MUTED,false));
            if(count==0&&!state.failed(i)){section.addView(text("Nenhum resultado nesta categoria.",14,MUTED,false));}
            int visible=selected==-1?Math.min(count,i==0?5:12):count;
            if(i==0){
                for(int j=0;j<visible;j++){JSONObject item=rows.optJSONObject(j);if(item==null)continue;LinearLayout card=posterCard(item,dp(320),true,-1);
                    card.setOnClickListener(v->open(item));section.addView(card,new LinearLayout.LayoutParams(-1,-2));gap(section,6);}
            }else{
                int cols=Math.max(2,NativeReplicaB.contentColumns(widthDp()-(tv?44:28),tv));
                int w=dp(NativeReplicaB.rowCardWidthDp(widthDp()-(tv?44:28),cols,9));
                for(int j=0;j<visible;j+=cols){LinearLayout row=linear(LinearLayout.HORIZONTAL);
                    for(int c=0;c<cols&&j+c<visible;c++){JSONObject item=rows.optJSONObject(j+c);if(item==null)continue;
                        LinearLayout card=posterCard(item,w,false);card.setOnClickListener(v->open(item));LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(w,-2);lp.rightMargin=dp(c==cols-1?0:9);row.addView(card,lp);}
                    section.addView(row);gap(section,10);}
            }
            if(state.failed(i)){
                section.addView(button("Tentar novamente",false,()->fetch(i,state.next(i),state.epoch())),new LinearLayout.LayoutParams(-1,dp(45)));
            }else if(fetching[i]){
                section.addView(text("Carregando…",13,MUTED,false));
            }else if(selected==-1&&(visible<count||state.next(i)!=null)){
                section.addView(button("Ver todos · "+NativeSearchState.LABELS[i],false,()->select(i)),new LinearLayout.LayoutParams(-1,dp(45)));
            }else if(state.next(i)!=null){
                section.addView(button("Carregar mais resultados",false,()->fetch(i,state.next(i),state.epoch())),new LinearLayout.LayoutParams(-1,dp(45)));
            }
        }
    }
    /** Minha lista: real tab with Favoritos + Continuar assistindo of
     *  the active profile, reusing the same cloud collection data as
     *  the settings shortcuts. Covers/progress are real (metadata
     *  enrichment bounded, never invented); every card can be removed. */
    private boolean inMyList(JSONObject item){return session!=null&&localCollections().contains(session,profile,"later",item);}
    private void toggleLater(JSONObject item,Runnable after){
        if(session==null)return;try{boolean saved=localCollections().toggleLater(session,profile,item);
            Toast.makeText(this,saved?"Adicionado à Minha lista":"Removido da Minha lista",Toast.LENGTH_SHORT).show();
            if(after!=null)after.run();
        }catch(Exception e){Toast.makeText(this,"Não foi possível alterar Minha lista.",Toast.LENGTH_LONG).show();}
    }
    private void loadMyList(){
        if(session==null)return;final NativeApi.Session s=session;final String pid=profile;
        JSONArray saved=localCollections().items(s,pid,"later");JSONArray rows=enrichCollection(saved);
        mainArea.removeAllViews();gap(mainArea,8);mainArea.addView(text("Minha lista",tv?27:26,WHITE,true));gap(mainArea,8);
        mainArea.addView(text("Perfil: "+(profiles==null?pid:profiles.names.get(pid))+" · Lista atual",13,MUTED,false));gap(mainArea,10);
        if(rows.length()==0){mainArea.addView(text("Nenhum título salvo para assistir mais tarde.",14,MUTED,false));return;}
        warmArt(rows);ScrollView scroll=hiddenScroll();LinearLayout cards=linear(LinearLayout.VERTICAL);scroll.addView(cards);mainArea.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        int cols=NativeWebLayout.catalogColumns(widthDp(),tv),gapDp=tv?8:10,w=dp(NativeReplicaB.rowCardWidthDp(widthDp()-2*contentPad(),cols,gapDp));
        for(int n=0;n<rows.length();n+=cols){LinearLayout row=linear(LinearLayout.HORIZONTAL);
            for(int c=0;c<cols&&n+c<rows.length();c++){
                JSONObject item=rows.optJSONObject(n+c);if(item==null)continue;
                LinearLayout holder=linear(LinearLayout.VERTICAL);holder.addView(posterCard(item,w,false));
                Button remove=button("Remover",false,()->toggleLater(item,this::loadMyList));remove.setContentDescription("Remover "+item.optString("name")+" da Minha lista");holder.addView(remove,new LinearLayout.LayoutParams(-1,dp(44)));
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,-2,1);lp.rightMargin=c<cols-1?dp(gapDp):0;row.addView(holder,lp);}
            // Preserve column geometry on the final row.
            for(int c=row.getChildCount();c<cols;c++)row.addView(new View(this),new LinearLayout.LayoutParams(0,1,1));
            cards.addView(row);gap(cards,10);}
        enrichCollectionAsync(rows,null,()->{if(session==s&&pid.equals(profile)&&"mylist".equals(tab))loadMyList();});
    }
    private void cloudCollection(String kind,String title){
        final NativeApi.Session s=session;final String pid=profile;if(s==null)return;
        io.submit(()->{try{NativeProfiles fresh=new NativeProfiles(api.profileCloud(s,null));
            main.post(()->{if(session!=s||!pid.equals(profile)||isFinishing())return;profiles=fresh;
                collectionOpen=true;collectionKind=kind;showShell();
                JSONArray rows="progress".equals(kind)?resumeHistory.rows(s,pid,fresh):fresh.items(kind,pid,s.parentalUnlocked());
                renderCollection(title,
                    "favorite".equals(kind)?rows:null,
                    "progress".equals(kind)?rows:null,false);
            });}catch(Exception e){main.post(()->{if(session==s)Toast.makeText(this,"Não foi possível sincronizar o perfil.",Toast.LENGTH_LONG).show();});}});
    }
    private String collectionKey(JSONObject item){
        return NativeVodGroups.rawIdentity(item);
    }
    /** Borrow real name/art for bare profile references: home payload
     *  first, then the bounded metadata cache. Nothing is invented. */
    private JSONArray enrichCollection(JSONArray rows){
        if(rows==null)return null;
        JSONArray out=new JSONArray();
        for(int i=0;i<rows.length();i++){JSONObject item=rows.optJSONObject(i);if(item==null)continue;
            JSONObject known=collectionEnriched.get(collectionKey(item));
            if(known==null&&cachedHome!=null){
                for(JSONObject payload:cachedHome){JSONArray items=NativeApi.array(payload,"items");
                    for(int j=0;j<items.length()&&known==null;j++){JSONObject candidate=items.optJSONObject(j);
                        if(candidate!=null&&sameTitle(item,candidate))known=candidate;}}}
            if(known==null){out.put(item);continue;}
            try{JSONObject merged=new JSONObject(item.toString());
                // A canonical work can supply display metadata, never the
                // representative's token, seq, category, ID or episode grant.
                for(String field:new String[]{"name","title","year","group","category_name","thumb","poster_thumb","poster_url","poster","logo","cover","tmdb_poster","backdrop_thumb","backdrop_url","backdrop","tmdb_backdrop","snapshot_logo","snapshot_backdrop"})
                    if(merged.optString(field).trim().isEmpty()&&known.has(field)&&!known.isNull(field))merged.put(field,known.opt(field));
                if(known.optBoolean("adult"))merged.put("adult",true);
                NativeVodGroups.copyVerifiedFields(known,merged);
                out.put(merged);
            }catch(JSONException ignored){out.put(item);}}
        return NativeVodGroups.distinctGroups(out);
    }
    private void enrichCollectionAsync(JSONArray favorites,JSONArray progress,Runnable rerender){
        final NativeApi.Session s=session;final String pid=profile;if(s==null)return;
        java.util.List<JSONObject> missing=new java.util.ArrayList<>();
        for(JSONArray rows:new JSONArray[]{favorites,progress}){
            if(rows==null)continue;
            for(int i=0;i<rows.length()&&missing.size()<24;i++){JSONObject item=rows.optJSONObject(i);
                if(item==null)continue;
                String kind=item.optString("kind");
                if(!"movie".equals(kind)&&!"series".equals(kind))continue;
                if(!NativeImages.allowed(art(item,false)).isEmpty()
                        &&!item.optString("name").trim().isEmpty())continue;
                if(collectionTried.add(collectionKey(item)))missing.add(item);}}
        if(missing.isEmpty())return;
        detailsIo.submit(()->{boolean changed=false;
            for(JSONObject item:missing){
                try{JSONObject info=api.metadata(s,item);
                    String name=info.optString("title",info.optString("name"));
                    String poster=info.optString("poster",info.optString("backdrop"));
                    String backdrop=info.optString("backdrop");
                    if(!name.trim().isEmpty()||!NativeImages.allowed(poster).isEmpty()){
                        collectionEnriched.put(collectionKey(item),NativeApi.json(
                            "name",name,"poster_url",poster,"backdrop_url",backdrop));
                        changed=true;}
                }catch(Exception ignored){}}
            if(changed)main.post(()->{if(session==s&&pid.equals(profile)&&!isFinishing())rerender.run();});
        });
    }
    private void renderCollection(String title,JSONArray favorites,JSONArray progress,boolean myList){
        JSONArray fav=enrichCollection(favorites);
        JSONArray cont=enrichCollection(progress);
        mainArea.removeAllViews();gap(mainArea,8);
        LinearLayout heading=linear(LinearLayout.HORIZONTAL);heading.setGravity(Gravity.CENTER_VERTICAL);
        heading.addView(text(title,tv?27:23,WHITE,true),new LinearLayout.LayoutParams(0,-2,1));
        titleClockView=text(clockLabel(),tv?15:12,MUTED,true);titleClockView.setGravity(Gravity.CENTER);
        heading.addView(titleClockView);
        mainArea.addView(heading);gap(mainArea,6);
        if(fav!=null||cont!=null){
            LinearLayout counts=linear(LinearLayout.HORIZONTAL);
            if(fav!=null){
                TextView chip=text(NativeReplicaB.sectionLabel("♥ Favoritos",
                    fav.length()),12,PURPLE,true);
                chip.setPadding(dp(10),dp(5),dp(10),dp(5));
                chip.setBackground(bg(0xff2a1c47,0xff6b4fae,14));counts.addView(chip);
            }
            if(cont!=null){
                TextView chip=text(NativeReplicaB.sectionLabel("Continuar",
                    cont.length()),12,PURPLE,true);
                chip.setPadding(dp(10),dp(5),dp(10),dp(5));
                chip.setBackground(bg(0xff2a1c47,0xff6b4fae,14));
                LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(-2,-2);
                cp.leftMargin=dp(8);counts.addView(chip,cp);
            }
            mainArea.addView(counts);gap(mainArea,4);
        }
        ScrollView scroll=hiddenScroll();LinearLayout sections=linear(LinearLayout.VERTICAL);
        scroll.addView(sections);mainArea.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        if(fav!=null)addCollectionSection(sections,"Favoritos",fav,"favorite",
            "Nenhum favorito neste perfil. Toque no coração de um título para adicionar.");
        if(cont!=null)addCollectionSection(sections,"Continuar assistindo",cont,"progress",
            "Nada em andamento neste perfil.");
        if(!myList){gap(sections,10);
            sections.addView(button("Voltar",false,()->{collectionOpen=false;showShell();load();}),
                new LinearLayout.LayoutParams(dp(tv?240:200),dp(50)));}
        enrichCollectionAsync(fav,cont,()->{
            if(myList&&"mylist".equals(tab))loadMyList();
            else if(collectionOpen&&((progress!=null&&"progress".equals(collectionKind))||(favorites!=null&&"favorite".equals(collectionKind))))
                renderCollection(title,favorites,progress==null?null:resumeHistory.rows(session,profile,profiles),false);});
    }
    private void addCollectionSection(LinearLayout sections,String title,JSONArray rows,String kind,String emptyText){
        gap(sections,8);
        LinearLayout heading=linear(LinearLayout.HORIZONTAL);heading.setGravity(Gravity.CENTER_VERTICAL);
        View accent=new View(this);accent.setBackground(bg(PURPLE,0,2));
        LinearLayout.LayoutParams stroke=new LinearLayout.LayoutParams(dp(4),dp(20));stroke.rightMargin=dp(8);
        heading.addView(accent,stroke);
        heading.addView(text(NativeReplicaB.sectionLabel(title.toUpperCase(java.util.Locale.forLanguageTag("pt-BR")),rows.length()),tv?21:17,WHITE,true));
        sections.addView(heading);gap(sections,8);
        if(rows.length()==0){sections.addView(text(emptyText,14,MUTED,false));return;}
        warmArt(rows);
        if("progress".equals(kind)){
            HorizontalScrollView rail=hiddenRail();
            rail.setHorizontalScrollBarEnabled(false);rail.setClipChildren(true);
            LinearLayout cards=linear(LinearLayout.HORIZONTAL);rail.addView(cards);
            sections.addView(rail);
            for(int i=0;i<rows.length();i++){JSONObject item=rows.optJSONObject(i);if(item==null)continue;
                LinearLayout holder=linear(LinearLayout.VERTICAL);
                holder.addView(continueCard(item));
                holder.addView(button("Remover",false,()->removeProgress(item)),
                    new LinearLayout.LayoutParams(-1,dp(46)));
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(dp(tv?300:240),-2);
                lp.rightMargin=dp(10);cards.addView(holder,lp);}
            return;
        }
        int cols=NativeReplicaB.contentColumns(widthDp()-28,tv);
        int w=dp(NativeReplicaB.rowCardWidthDp(widthDp()-28,cols,9));
        java.util.List<JSONObject> vod=new java.util.ArrayList<>();
        for(int i=0;i<rows.length();i++){JSONObject item=rows.optJSONObject(i);if(item==null)continue;
            if("live".equals(item.optString("kind"))){
                LinearLayout holder=linear(LinearLayout.VERTICAL);
                holder.addView(posterCard(item,widthDp()-28,true));
                holder.addView(button("♥ Remover dos favoritos",false,()->toggleFavorite(item,()->{
                    if("mylist".equals(tab))loadMyList();
                    else cloudCollection("favorite","Favoritos");})),
                    new LinearLayout.LayoutParams(-1,dp(46)));
                sections.addView(holder,new LinearLayout.LayoutParams(-1,-2));gap(sections,9);
            }else vod.add(item);}
        for(int i=0;i<vod.size();i+=cols){
            LinearLayout row=linear(LinearLayout.HORIZONTAL);
            for(int c=0;c<cols&&i+c<vod.size();c++){JSONObject item=vod.get(i+c);
                LinearLayout holder=linear(LinearLayout.VERTICAL);
                holder.addView(posterCard(item,w,false));
                holder.addView(button("♥ Remover",false,()->toggleFavorite(item,()->{
                    if("mylist".equals(tab))loadMyList();
                    else cloudCollection("favorite","Favoritos");})),
                    new LinearLayout.LayoutParams(w,dp(46)));
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(w,-2);
                if(c<cols-1)lp.rightMargin=dp(9);row.addView(holder,lp);}
            sections.addView(row);gap(sections,9);}
    }
    /** Remove from Continuar: mark completed in the cloud profile
     *  (the same record the player checkpoints), never a local-only hide. */
    private void removeProgress(JSONObject item){
        final NativeApi.Session s=session;final String pid=profile;
        if(s==null||profiles==null)return;
        double position=item.optDouble("_position",0),duration=item.optDouble("_duration",0);
        if(duration<=0){duration=Math.max(1,position);position=duration;}
        if(position>duration)position=duration;
        final JSONObject value=NativeApi.json("position",position,"duration",duration,"completed",true);
        io.submit(()->{try{NativeProfiles current=new NativeProfiles(api.profileCloud(s,null));
            JSONObject response=api.profileCloud(s,current.change(s,"progress",pid,item,value));
            NativeProfiles.requireNoConflict(response);NativeProfiles fresh=new NativeProfiles(response);
            main.post(()->{if(session==s&&pid.equals(profile)&&!isFinishing()){profiles=fresh;progressStateEpoch++;
                resumeHistory.remove(s,pid,fresh,item);resumeUiDirty=true;flushResumeUi();
                Toast.makeText(this,"Removido de Continuar assistindo",Toast.LENGTH_SHORT).show();
                if("mylist".equals(tab)&&!collectionOpen)loadMyList();}});
        }catch(Exception e){main.post(()->{if(session==s&&!isFinishing())
            Toast.makeText(this,"Não foi possível remover agora.",Toast.LENGTH_LONG).show();});}});
    }
    private void toggleFavorite(JSONObject item){toggleFavorite(item,null);}
    private void toggleFavorite(JSONObject item,Runnable after){
        final NativeApi.Session s=session;final String pid=profile;if(s==null||profiles==null)return;
        io.submit(()->{try{NativeProfiles current=new NativeProfiles(api.profileCloud(s,null));boolean on=!current.favorite(s,pid,item);JSONObject response=api.profileCloud(s,current.change(s,"favorite",pid,item,on));NativeProfiles.requireNoConflict(response);NativeProfiles fresh=new NativeProfiles(response);main.post(()->{if(session==s&&pid.equals(profile)&&!isFinishing()){profiles=fresh;Toast.makeText(this,on?"Adicionado aos favoritos":"Removido dos favoritos",Toast.LENGTH_SHORT).show();if(after!=null)after.run();}});}catch(Exception e){main.post(()->{if(session==s&&!isFinishing())Toast.makeText(this,"Não foi possível sincronizar o favorito.",Toast.LENGTH_LONG).show();});}});
    }
    private boolean isFavorite(JSONObject item){try{return profiles!=null&&profiles.favorite(session,profile,item);}catch(Exception e){return false;}}
    private <T>void request(Work<T> work,Done<T> done){final int mark=++generation;busy=true;io.submit(()->{try{T value=work.run();main.post(()->{if(mark!=generation||isFinishing())return;busy=false;done.done(value);});}catch(Exception ex){main.post(()->{if(mark!=generation||isFinishing())return;busy=false;if(ex instanceof NativeApi.ApiError&&((NativeApi.ApiError)ex).revisionConflict()){recoverRevision();return;}if(ex instanceof NativeApi.ApiError&&(((NativeApi.ApiError)ex).status==401||((NativeApi.ApiError)ex).status==403)){if(((NativeApi.ApiError)ex).status==401)store.discardBearer();NativeLiveSession.revoke(session);session=null;resumeHistory.clear();clearCatalogCache();profiles=null;images.clear();showActivation("Sessão expirada. Verifique a ativação.");if(((NativeApi.ApiError)ex).status==401)connect(false);return;}if(message!=null)message.setText(NativeParity.catalogFailure(tabLabel(tab),ex instanceof NativeApi.ApiError?((NativeApi.ApiError)ex).status:0,ex instanceof NativeApi.ApiError?((NativeApi.ApiError)ex).serverMessage:"",false));mainArea.addView(button("Tentar novamente",true,this::load));});}});}
    private String tabLabel(String family){return family.equals("home")?"Início":family.equals("live")?"Ao vivo":family.equals("movie")?"Filmes":family.equals("sport")?"Futebol e esportes":family.equals("mylist")?"Minha lista":"Séries";}
    /** Catalog load bounded by a watchdog: error with cause + retry, never infinite. */
    private <T>void catalogRequest(String family,Work<T> work,Done<T> done){catalogRequest(family,work,done,false);}
    private <T>void catalogRequest(String family,Work<T> work,Done<T> done,boolean quiet){
        final int mark=++generation;if(!quiet)busy=true;
        if(catalogTask!=null)catalogTask.cancel(true);
        if(catalogWatchdog!=null)main.removeCallbacks(catalogWatchdog);
        final boolean[] settled={false};
        catalogWatchdog=()->{
            if(settled[0]||mark!=generation||isFinishing())return;
            settled[0]=true;if(!quiet)busy=false;
            if(catalogTask!=null)catalogTask.cancel(true);
            if(!quiet)showCatalogError(family,NativeParity.catalogFailure(tabLabel(family),0,"",true));
        };
        main.postDelayed(catalogWatchdog,NativeParity.CATALOG_WATCHDOG_MS);
        catalogTask=catalogIo.submit(()->{
            int attempt=0;
            while(true){
                try{
                    T value=work.run();
                    main.post(()->{if(settled[0]||mark!=generation||isFinishing())return;
                        settled[0]=true;if(!quiet)busy=false;main.removeCallbacks(catalogWatchdog);done.done(value);});
                    return;
                }catch(Exception ex){
                    int status=ex instanceof NativeApi.ApiError?((NativeApi.ApiError)ex).status:0;
                    boolean ioFailure=!(ex instanceof NativeApi.ApiError);
                    if(mark==generation&&NativeParity.catalogShouldRetry(attempt,status,ioFailure)){
                        attempt++;
                        main.post(()->{if(mark==generation&&!settled[0]&&message!=null)
                            message.setText("Carregando catálogo autorizado… (tentando novamente)");});
                        try{Thread.sleep(1200);}catch(InterruptedException interrupted){return;}
                        continue;
                    }
                    main.post(()->{if(settled[0]||mark!=generation||isFinishing())return;
                        settled[0]=true;if(!quiet)busy=false;main.removeCallbacks(catalogWatchdog);
                        if(ex instanceof NativeApi.ApiError&&((NativeApi.ApiError)ex).revisionConflict()){recoverRevision();return;}
                        if(ex instanceof NativeApi.ApiError&&(status==401||status==403)){
                            if(status==401)store.discardBearer();NativeLiveSession.revoke(session);session=null;resumeHistory.clear();clearCatalogCache();purgeDiskCache();profiles=null;images.clear();
                            showActivation("Sessão expirada. Verifique a ativação.");if(((NativeApi.ApiError)ex).status==401)connect(false);return;}
                        if(!quiet)showCatalogError(family,NativeParity.catalogFailure(tabLabel(family),status,
                            ex instanceof NativeApi.ApiError?((NativeApi.ApiError)ex).serverMessage:"",false));});
                    return;
                }
            }
        });
    }
    private void showCatalogError(String family,String cause){
        mainArea.removeAllViews();gap(mainArea,"home".equals(family)?(tv?140:80):9);
        mainArea.addView(text(tabLabel(family),tv?28:25,WHITE,true));gap(mainArea,8);
        message=text(cause,15,MUTED,false);message.setLineSpacing(0,1.3f);mainArea.addView(message);gap(mainArea,14);
        Button retry=button("Tentar novamente",true,this::load);
        mainArea.addView(retry,new LinearLayout.LayoutParams(tv?dp(280):-1,dp(54)));
        if(tv)retry.requestFocus();
    }
    private void load(){
        if(session==null)return;if(tab.equals("mylist")){loadMyList();return;}
        final NativeApi.Session s=session;final String family=tab;final int page=after;final String selected=category,key=categoryKey,search=query;final String order=sortOrder(family);String cacheKey=pageKey(family,selected,key,search,page,order);
        // Disk first page is only the default order; a chosen order
        // must never be served the default-order snapshot.
        boolean firstPage=selected.isEmpty()&&search.isEmpty()&&page==0&&!family.equals("home")&&!family.equals("sport")
            &&order.equals(NativeParity.defaultOrder(family,s.mode));
        if(family.equals("home")&&cachedHome==null){cachedHome=readHome();if(cachedHome!=null)cachedHomeAt=0;}
        if(family.equals("home")&&cachedHome!=null){
            renderHomePreservingScroll();
            if(NativeParity.catalogStale(cachedHomeAt,System.currentTimeMillis()))refreshCatalog(s,family,selected,key,search,page,cacheKey,true,order);
            return;}
        JSONObject cached=pages.get(cacheKey);
        if(cached==null&&firstPage){cached=diskFirstPage(family);if(cached!=null)putPage(cacheKey,cached);}
        if(cached!=null){
            // Instant from cache (categories + first page + covers warm),
            // then a quiet refresh when stale: never a blank spinner.
            categories=NativeApi.family(NativeApi.array(cached,"categories"),s.parentalUnlocked());
            renderPage(cached,family.equals("live")||family.equals("sport"));
            Long at=pageTimes.get(cacheKey);
            if(NativeParity.catalogStale(at==null?0:at,System.currentTimeMillis()))
                refreshCatalog(s,family,selected,key,search,page,cacheKey,true,order);
            return;}
        mainArea.removeAllViews();gap(mainArea,family.equals("home")?(tv?140:80):9);
        mainArea.addView(text(tabLabel(family),tv?28:25,WHITE,true));
        message=text("Carregando catálogo autorizado…",14,MUTED,false);mainArea.addView(message);
        refreshCatalog(s,family,selected,key,search,page,cacheKey,false,order);
    }
    private JSONObject fetchCatalog(NativeApi.Session s,String family,String selected,String key,String search,int page)throws Exception{
        return fetchCatalog(s,family,selected,key,search,page,sortOrder(family));
    }
    private JSONObject fetchCatalog(NativeApi.Session s,String family,String selected,String key,String search,int page,String order)throws Exception{
        if(family.equals("live")&&("local:recent".equals(selected)||"local:favorite".equals(selected))){
            JSONArray rows;
            if("local:recent".equals(selected))rows=localCollections().items(s,profile,"recent_live");
            else {NativeProfiles fresh=new NativeProfiles(api.profileCloud(s,null));rows=onlyLive(fresh.items("favorite",profile,s.parentalUnlocked()));}
            JSONArray filtered=new JSONArray();String q=search.toLowerCase(java.util.Locale.ROOT);
            java.util.List<JSONObject> found=new java.util.ArrayList<>();
            for(int n=0;n<rows.length();n++){JSONObject item=rows.optJSONObject(n);if(item!=null&&(q.isEmpty()||item.optString("name").toLowerCase(java.util.Locale.ROOT).contains(q)))found.add(item);}
            if("az".equals(order)||"za".equals(order))java.util.Collections.sort(found,(x,y)->("za".equals(order)?-1:1)*x.optString("name").compareToIgnoreCase(y.optString("name")));
            int from=0,to=found.size();
            for(int n=from;n<to;n++)filtered.put(found.get(n));
            JSONObject result=NativeApi.json("items",filtered,"total",found.size(),"count",filtered.length(),"categories",api.liveCategories(s));
            if(to<found.size())result.put("next",to);
            return result;
        }
        if(family.equals("live")){
            // Separate category executor avoids a catalogue worker waiting
            // on its own saturated pool. A failed category request is not
            // a legitimate empty list; propagate the failure for automatic retry.
            java.util.concurrent.Future<JSONArray> cats=liveCategoryIo.submit(()->api.liveCategories(s));
            try{
                JSONObject d;
                if(search.isEmpty())d=api.live(s,selected,key,page,order);
                else{JSONArray rows=api.search(s,"live",search);d=NativeApi.json("items",rows,"total",rows.length(),"count",rows.length());}
                try{d.put("categories",cats.get(15,TimeUnit.SECONDS));}
                catch(ExecutionException error){Throwable cause=error.getCause();if(cause instanceof Exception)throw (Exception)cause;throw error;}
                return d;
            }finally{if(!cats.isDone())cats.cancel(true);}}
        if(family.equals("sport"))return api.sports(s,selected,key,page,order);
        return sharedVod(s,family,selected,key,search,page,order);
    }
    private JSONObject sharedVod(NativeApi.Session s,String family,String selected,String key,String search,int page,String order)throws Exception{
        final String flightKey=NativeArtwork.identity(s.code,s.playlist,s.mode,s.revision,profile,s.parentalUnlocked()?"u":"f",family,selected,key,search,String.valueOf(page),order,String.valueOf(catalogScopeEpoch));
        FutureTask<JSONObject> task=new FutureTask<>(()->fetchVodOnce(s,family,selected,key,search,page,order));
        FutureTask<JSONObject> existing=vodFlights.putIfAbsent(flightKey,task);
        try{if(existing==null)task.run();return (existing==null?task:existing).get();}
        catch(ExecutionException e){Throwable cause=e.getCause();if(cause instanceof Exception)throw (Exception)cause;throw e;}
        finally{if(existing==null)vodFlights.remove(flightKey,task);}
    }
    private JSONObject fetchVodOnce(NativeApi.Session s,String family,String selected,String key,String search,int page,String order)throws Exception{
        JSONObject result=api.vod(s,family,selected,key,search,page,order);
        if(page==0&&selected.isEmpty()&&search.isEmpty()&&NativeApi.array(result,"items").length()==0&&result.optLong("total",0)>0){
            // A positive authorized count with an empty first window is a
            // transient response, not a new/empty playlist.
            Thread.sleep(500);result=api.vod(s,family,selected,key,search,page,order);
        }
        return result;
    }
    private void cancelGroupedRetry(){if(groupedRetry!=null)main.removeCallbacks(groupedRetry);groupedRetry=null;groupedRetryScope="";groupedRetryAttempts=0;}
    private void scheduleGroupedRefresh(NativeApi.Session s,String family,String selected,String key,String search,String order,JSONObject response){
        if(!"movie".equals(family)&&!"series".equals(family))return;
        if(session!=s||!family.equals(tab)||!selected.equals(category)||!key.equals(categoryKey)||!search.equals(query)||!order.equals(sortOrder(family)))return;
        String signature=NativeArtwork.identity(catalogScope(),family,selected,key,search,order);
        if(!signature.equals(groupedRetryScope)){cancelGroupedRetry();groupedRetryScope=signature;}
        if(NativeVodGroups.supported(response)||!response.optBoolean("vod_groups_pending")){cancelGroupedRetry();return;}
        if(groupedRetry!=null||groupedRetryAttempts>=5)return;
        long[] delays={2000,3500,6000,10000,15000};long wait=delays[groupedRetryAttempts++];
        groupedRetry=()->{
            groupedRetry=null;
            if(session!=s||isFinishing()||!signature.equals(groupedRetryScope)||!signature.equals(NativeArtwork.identity(catalogScope(),family,category,categoryKey,query,sortOrder(family)))||!family.equals(tab))return;
            refreshCatalog(s,family,selected,key,search,0,pageKey(family,selected,key,search,0,order),true,order);
        };
        main.postDelayed(groupedRetry,wait);
    }
    private void refreshCatalog(NativeApi.Session s,String family,String selected,String key,String search,int page,String cacheKey,boolean quiet,String order){
        final String scope=catalogScope();
        if(family.equals("home")){
            catalogRequest(family,()->fetchHome(s),r->{
                if(session!=s||!scope.equals(catalogScope()))return;
                homePollTask=null;
                if(cachedHome!=null){r[0]=NativeApi.retainPopulatedHome(r[0],cachedHome[0],"movie");r[1]=NativeApi.retainPopulatedHome(r[1],cachedHome[1],"series");}
                boolean changed=cachedHome==null||!r[0].toString().equals(cachedHome[0].toString())||!r[1].toString().equals(cachedHome[1].toString());
                cachedHome=r;cachedHomeAt=System.currentTimeMillis();persistHome(r);
                if(tab.equals("home")&&!collectionOpen&&!profilePickerVisible){
                    if(!quiet||changed||currentHomeScroll()==null)renderHomePreservingScroll();
                    else scheduleHomeRefresh();
                }
                prefetchCatalog(s);
            },quiet);
            return;}
        catalogRequest(family,()->fetchCatalog(s,family,selected,key,search,page,order),r->{
            if(session!=s||!scope.equals(catalogScope()))return;
            if(page==0&&r.optBoolean("vod_groups_pending")&&
                    (NativeVodGroups.supported(pages.get(cacheKey))||
                     vodPager!=null&&vodPager.groupedContract()&&family.equals(tab)&&selected.equals(category)&&search.equals(query))){
                // Keep an already confirmed grouped snapshot for this exact
                // page while its replacement index is being prepared.
                scheduleGroupedRefresh(s,family,selected,key,search,order,r);
                return;
            }
            String storeKey=cacheKey;
            if(family.equals("sport")){
                categories=NativeApi.family(NativeApi.array(r,"categories"),s.parentalUnlocked());
                JSONObject choice=r.optJSONObject("sports_category");
                if(choice!=null){category=NativeApi.categoryId(choice);categoryKey=choice.optString("cat_key");categoryName=NativeApi.categoryName(choice);}
                else categoryName="Sem categorias esportivas";
                storeKey=pageKey(family,category,categoryKey,search,page,order);
            }else categories=NativeApi.family(NativeApi.array(r,"categories"),s.parentalUnlocked());
            putPage(storeKey,r);
            if(page==0)scheduleGroupedRefresh(s,family,selected,key,search,order,r);
            if(selected.isEmpty()&&search.isEmpty()&&page==0&&!family.equals("sport")
                    &&order.equals(NativeParity.defaultOrder(family,s.mode)))persistFirstPage(family,r);
            // Quiet refresh only repaints if the user is still on this page.
            if(!quiet||(tab.equals(family)&&after==page&&category.equals(selected)&&query.equals(search)
                    &&order.equals(sortOrder(family)))){
                // Same revision, keep a visible continuous grid and its scroll/focus.
                if(quiet&&vodPager!=null&&vodPager.sameContract(r)&&("movie".equals(family)||"series".equals(family))){
                    if(vodPager.mergeArtwork(NativeApi.family(NativeApi.array(r,"items"),s.parentalUnlocked()))&&grid!=null&&grid.getAdapter() instanceof BaseAdapter)
                        ((BaseAdapter)grid.getAdapter()).notifyDataSetChanged();
                    scheduleVisibleVodArtRefresh();
                }else renderPage(r,family.equals("live")||family.equals("sport"));
            }
        },quiet);
    }
    /** Warm Filmes/Séries/Ao vivo first pages + covers after Home. */
    private void prefetchCatalog(NativeApi.Session s){
        for(String family:new String[]{"movie","series","live"}){
            String key=pageKey(family,"","","",0,NativeParity.defaultOrder(family,s.mode));final String scope=catalogScope();
            if(pages.get(key)!=null)continue;
            JSONObject disk=diskFirstPage(family);
            if(disk!=null){putPage(key,disk);warmArt(NativeApi.array(disk,"items"));}
            catalogIo.submit(()->{try{
                JSONObject r=fetchCatalog(s,family,"","","",0,NativeParity.defaultOrder(family,s.mode));
                main.post(()->{if(session==s&&scope.equals(catalogScope())){putPage(key,r);persistFirstPage(family,r);
                    warmArt(NativeApi.family(NativeApi.array(r,"items"),s.parentalUnlocked()));}});
            }catch(Exception ignored){}});
        }
    }
    private void prefetchNext(NativeApi.Session s,String family,String selected,String key,String search,Object pageJson,String order){
        if("live".equals(family)||"sport".equals(family))return;
        JSONObject r=(JSONObject)pageJson;Object next=r.opt("next");
        if(!(next instanceof Number))return;
        int nextPage=((Number)next).intValue();
        String nextKey=pageKey(family,selected,key,search,nextPage,order);final String scope=catalogScope();
        if(pages.get(nextKey)!=null)return;
        catalogIo.submit(()->{try{
            JSONObject fresh=fetchCatalog(s,family,selected,key,search,nextPage,order);
            main.post(()->{if(session==s&&scope.equals(catalogScope())){putPage(nextKey,fresh);
                warmArt(NativeApi.family(NativeApi.array(fresh,"items"),s.parentalUnlocked()));}});
        }catch(Exception ignored){}});
    }
    /** Filmes e Séries em paralelo, cada um com retry próprio enquanto o
     *  backend responde refreshing/cache=cold (curadoria em andamento).
     *  Antes: sequencial, sem retry e cacheando o vazio — Top 10 Séries
     *  abria vazio e ficava vazio. Falha de um tipo não derruba o outro. */
    private JSONObject[] fetchHome(NativeApi.Session s)throws Exception{
        Future<JSONObject> movies=homeIo.submit(()->fetchHomeKind(s,"movie"));
        Future<JSONObject> series=homeIo.submit(()->fetchHomeKind(s,"series"));
        try{return new JSONObject[]{movies.get(45,TimeUnit.SECONDS),series.get(45,TimeUnit.SECONDS)};}
        catch(ExecutionException e){
            Throwable cause=e.getCause();
            if(cause instanceof RuntimeException&&cause.getCause() instanceof NativeApi.ApiError)
                throw (NativeApi.ApiError)cause.getCause();
            throw e;
        }finally{if(!movies.isDone())movies.cancel(true);if(!series.isDone())series.cancel(true);}
    }
    private JSONObject fetchHomeKind(NativeApi.Session s,String kind){
        JSONObject last=null;
        for(int attempt=0;attempt<5;attempt++){
            try{
                JSONObject payload=api.home(s,kind);last=payload;
                int titles=NativeApi.ranked(payload,"top",kind).length();
                if(attempt==0&&titles==0){
                    try{JSONObject indexed=api.homeFallback(s,kind);if(NativeApi.ranked(indexed,"top",kind).length()>0)return indexed;}
                    catch(NativeApi.ApiError denied){if(denied.status==401||denied.status==403||denied.revisionConflict())throw denied;}
                    catch(Exception ignored){}
                }
                boolean retry=NativeParity.homeNeedsRetry(payload.optBoolean("refreshing"),
                    payload.optString("cache"),titles);
                if(!retry)return payload;
            }catch(Exception e){
                if(e instanceof NativeApi.ApiError&&(((NativeApi.ApiError)e).status==401
                        ||((NativeApi.ApiError)e).status==403||((NativeApi.ApiError)e).revisionConflict()))throw new RuntimeException(e);
                last=NativeApi.json("items",new JSONArray(),"_error",true);
            }
            if(attempt<4){try{Thread.sleep(2200);}catch(InterruptedException ie){Thread.currentThread().interrupt();break;}}
        }
        if(!Thread.currentThread().isInterrupted()&&(last==null||NativeApi.ranked(last,"top",kind).length()==0)){
            try{JSONObject indexed=api.homeFallback(s,kind);if(NativeApi.ranked(indexed,"top",kind).length()>0)return indexed;}
            catch(NativeApi.ApiError denied){if(denied.status==401||denied.status==403||denied.revisionConflict())throw new RuntimeException(denied);}
            catch(Exception ignored){}
        }
        return last==null?NativeApi.json("items",new JSONArray(),"_error",true):last;
    }
    private void reloadHome(){
        if(session==null||!"home".equals(tab))return;
        cancelHomeRetry();homeRefresh.reset();cachedHome=null;showShell();load();
    }
    private ScrollView currentHomeScroll(){
        if(mainArea==null||!"home".equals(tab)||collectionOpen||profilePickerVisible||mainArea.getChildCount()==0)return null;
        View child=mainArea.getChildAt(0);return child instanceof ScrollView?(ScrollView)child:null;
    }
    private void renderHomePreservingScroll(){
        if(cachedHome==null||!"home".equals(tab)||collectionOpen||profilePickerVisible||mainArea==null)return;
        ScrollView old=currentHomeScroll();int offset=old==null?0:old==pendingHomeScroll?pendingHomeOffset:old.getScrollY();
        renderHome(cachedHome,offset);
    }
    private void renderHome(JSONObject[] payload,int offset){
        mainArea.removeAllViews();ScrollView scroll=hiddenScroll();scroll.setFillViewport(true);
        // Hero full-bleed: sangra até as bordas (margens negativas do
        // padding do root) sem pintar sobre header/nav — o ScrollView
        // continua sendo a fronteira vertical da rolagem. As rails
        // horizontais mantêm clip próprio (sem sobreposição ao rolar).
        scroll.setClipToPadding(false);scroll.setClipChildren(false);
        LinearLayout sections=linear(LinearLayout.VERTICAL);sections.setClipChildren(false);
        scroll.addView(sections);mainArea.addView(scroll,new LinearLayout.LayoutParams(-1,-1));
        if(!tv&&mobileHomeHeader!=null){LinearLayout cap=mobileHomeHeader;
            scroll.getViewTreeObserver().addOnScrollChangedListener(()->{
                if(cap!=mobileHomeHeader)return;
                if(scroll.getScrollY()>dp(20))cap.setBackgroundColor(NativeWebLayout.CHROME);
                else cap.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                    new int[]{0xe809090d,0x2e09090d,0x0009090d}));
            });
        }
        JSONArray movies=NativeApi.ranked(payload[0],"top","movie"),series=NativeApi.ranked(payload[1],"top","series");
        // Home parity (layout anterior): Hero real + Top 10 Filmes E
        // Top 10 Séries simultâneos, Continue só com capa/título reais.
        // Sem canais ao vivo, sem prateleiras extras, nada fictício.
        buildHeroItems(payload,movies,series);
        if(!heroItems.isEmpty()&&NativeParity.homeSectionAllowed("hero",false))addHero(sections);
        else gap(sections,tv?140:80); // sem hero: nada sob o overlay
        warmArt(movies);warmArt(series);
        if(profiles!=null&&session!=null){
            JSONArray cont=enrichContinue(resumeHistory.rows(session,profile,profiles),payload);
            JSONArray visible=new JSONArray();
            for(int i=0;i<cont.length();i++){JSONObject item=cont.optJSONObject(i);
                if(item!=null&&NativeResumeHistory.visible(item,NativeImages.allowed(art(item,true))))visible.put(item);}
            if(NativeParity.homeSectionAllowed("continue",visible.length()>0)){
                warmArt(visible);addContinueRail(sections,visible);
            }
            enrichContinueAsync(cont);
        }
        addRail(sections,"TOP 10 FILMES",movies,payload[0].optBoolean("_error"));
        addRail(sections,"TOP 10 SÉRIES",series,payload[1].optBoolean("_error"));
        if(movies.length()+series.length()==0&&heroItems.isEmpty())
            sections.addView(text("Nenhum destaque disponível para esta lista.",15,MUTED,false));
        // Restore after layout but BEFORE the first frame. A posted
        // scrollTo can execute before measurement (clamp to zero) or after
        // the new hero has already flashed at the top.
        pendingHomeScroll=offset>0?scroll:null;pendingHomeOffset=offset;
        if(offset>0)scroll.getViewTreeObserver().addOnPreDrawListener(new android.view.ViewTreeObserver.OnPreDrawListener(){
            public boolean onPreDraw(){
                scroll.getViewTreeObserver().removeOnPreDrawListener(this);
                if(currentHomeScroll()==scroll)scroll.scrollTo(0,offset);
                if(pendingHomeScroll==scroll){pendingHomeScroll=null;pendingHomeOffset=0;}
                return true;
            }});
        scheduleHomeRefresh();
    }
    private boolean homeRefreshVisible(){
        return foreground&&session!=null&&profileChosen&&!entryVisible&&!activationVisible
            &&"home".equals(tab)&&!collectionOpen&&!profilePickerVisible&&searchPanel==null&&!isFinishing()&&currentHomeScroll()!=null;
    }
    private void cancelHomeRetry(){
        if(homeRetry!=null){main.removeCallbacks(homeRetry);homeRetry=null;}
        // Cancel only our own quiet catalogue flight; never a navigation,
        // playback, or manual refresh. generation also rejects a queued result.
        if(homePollTask!=null&&homePollTask==catalogTask&&homePollGeneration==generation&&!busy){
            generation++;
            homePollTask.cancel(true);
            if(catalogWatchdog!=null)main.removeCallbacks(catalogWatchdog);
        }
        homePollTask=null;
    }
    private void scheduleHomeRefresh(){
        if(cachedHome==null||session==null)return;
        final NativeApi.Session s=session;final String scope=catalogScope();
        long delay=homeRefreshDelay(scope);
        if(delay<0){if(homeRetry!=null){main.removeCallbacks(homeRetry);homeRetry=null;}return;}
        if(homeRetry!=null)return;
        homeRetry=()->{
            homeRetry=null;
            if(!homeRefreshVisible()||session!=s||!scope.equals(catalogScope()))return;
            if(busy||(catalogTask!=null&&!catalogTask.isDone())){scheduleHomeRefresh();return;}
            if(homeRefreshDelay(scope)<0)return;
            homeRefresh.dispatched();
            String order=sortOrder("home");
            refreshCatalog(s,"home",category,categoryKey,query,after,pageKey("home",category,categoryKey,query,after,order),true,order);
            homePollTask=catalogTask;homePollGeneration=generation;
        };
        main.postDelayed(homeRetry,delay);
    }
    private long homeRefreshDelay(String scope){
        if(cachedHome==null)return -1L;
        boolean refreshing=false,heroRefreshing=false;
        for(JSONObject value:cachedHome){
            if(value==null)continue;
            refreshing|=value.optBoolean("refreshing")||"cold".equals(value.optString("cache"));
            heroRefreshing|=value.optBoolean("hero_refreshing")||value.optBoolean("artwork_refreshing");
        }
        return homeRefresh.delay(scope,refreshing,heroRefreshing,homeRefreshVisible());
    }
    /** Hero carousel sources, in order: Top 1 Filme, Top 1 Série,
     *  then real hero_candidates, then the rest of both Top 10 rails
     *  interleaved. Deduped, capped at 12, only titles with a real name
     *  and real backdrop/poster art. Badge rank is the real Top 10
     *  position (0 = candidate outside the Top 10). */
    private void buildHeroItems(JSONObject[] payload,JSONArray movies,JSONArray series){
        heroItems.clear();heroBadges.clear();
        java.util.Set<String> seen=new java.util.HashSet<>();
        java.util.List<JSONObject> ordered=new java.util.ArrayList<>();
        java.util.List<Integer> ranks=new java.util.ArrayList<>();
        JSONArray[] rails={movies,series};
        if(movies.length()>0){ordered.add(movies.optJSONObject(0));ranks.add(1);}
        if(series.length()>0){ordered.add(series.optJSONObject(0));ranks.add(1);}
        for(int n=0;n<2;n++){
            JSONArray candidates=NativeApi.ranked(payload[n],"hero_candidates",n==0?"movie":"series");
            for(int i=0;i<candidates.length();i++){
                JSONObject item=candidates.optJSONObject(i);
                int rank=0;
                for(int r=0;r<rails[n].length();r++)
                    if(sameTitle(item,rails[n].optJSONObject(r))){rank=r+1;break;}
                ordered.add(item);ranks.add(rank);}}
        for(int i=1;i<10;i++)for(int n=0;n<2;n++)
            if(i<rails[n].length()){ordered.add(rails[n].optJSONObject(i));ranks.add(i+1);}
        for(int i=0;i<ordered.size()&&heroItems.size()<heroDotIds.length;i++){
            JSONObject item=ordered.get(i);if(item==null)continue;
            if(item.optString("name").trim().isEmpty()
                    ||NativeImages.allowed(art(item,true)).isEmpty())continue;
            String key=NativeVodGroups.presentationIdentity(item);
            if(key.isEmpty()||!seen.add(key))continue;
            heroItems.add(item);
            heroBadges.add(NativeParity.heroBadge(ranks.get(i),
                "series".equals(item.optString("kind"))));}
        if(heroIndex>=heroItems.size())heroIndex=0;
    }
    private void addHero(LinearLayout sections){
        heroHolder=new android.widget.FrameLayout(this);
        LinearLayout.LayoutParams bleed=new LinearLayout.LayoutParams(-1,-2);
        bleed.leftMargin=-dp(14);bleed.rightMargin=-dp(14);
        sections.addView(heroHolder,bleed);gap(sections,14);
        renderHero();
        main.removeCallbacks(heroTick);
        if(heroItems.size()>1&&!playbackPrefs().enabled("performance"))main.postDelayed(heroTick,6000);
    }
    /** Rebuilds the hero (carousel/favorite) without dropping D-pad
     *  focus on the floor: the tagged control regains focus. */
    private void renderHeroKeepingFocus(String tag){
        renderHero();
        if(!tv||heroHolder==null)return;
        View target=heroHolder.findViewWithTag(tag);
        if(target!=null)target.requestFocus();
    }
    /** Hero full-bleed da captura: a arte real ocupa do topo até o
     *  Continuar (arte real INTEIRA, FIT_CENTER, sem crop nem
     *  deslocamento), logo/busca/avatar flutuam
     *  sobre ela (overlay do shell) e a cópia vive na faixa inferior
     *  sobre o scrim: badge TOP N DA SEMANA + chip Filme/Série,
     *  título grande, ano · categoria, Assistir roxo/Detalhes/
     *  coração e dots embaixo. Swipe horizontal troca o destaque
     *  (mobile); na TV os dots e as ações formam a cadeia D-pad. */
    private void renderHero(){
        if(heroHolder==null||heroItems.isEmpty())return;
        final JSONObject item=heroItems.get(Math.min(heroIndex,heroItems.size()-1));
        final boolean series="series".equals(item.optString("kind"));
        heroHolder.removeAllViews();
        android.widget.FrameLayout hero=new NativeHeroSwipe(this,tv?null:delta->{if(heroItems.size()>1){heroIndex=NativeParity.heroNext(heroIndex,heroItems.size(),delta);heroPausedUntil=System.currentTimeMillis()+15000;renderHero();}});
        GradientDrawable cinema=new GradientDrawable(GradientDrawable.Orientation.TL_BR,
            new int[]{0xff2a1745,0xff120a20,BG});
        hero.setBackground(cinema);hero.setClipChildren(true);
        int heroDp=tv?NativeParity.heroArtHeightDp(widthDp(),getResources().getConfiguration().screenHeightDp,true):
            NativeWebLayout.mobileHeroHeight(widthDp(),getResources().getConfiguration().screenHeightDp);
        int heroHeight=dp(heroDp);
        // Arte INTEIRA sem crop e sem deslocamento (v18): backdrop
        // real em caixa full-bleed 16:9 ancorada no topo com
        // FIT_CENTER; sem backdrop, a capa 2:3 entra inteira na
        // mesma caixa. Nada de CENTER_CROP cortando as laterais.
        String backdropArt="";
        for(String key:new String[]{"backdrop_thumb","backdrop_url","backdrop"}){
            String src=item.optString(key);
            if(!NativeImages.allowed(src).isEmpty()){backdropArt=src;break;}}
        ImageView backdrop=new ImageView(this);
        backdrop.setContentDescription(null);
        android.widget.FrameLayout.LayoutParams artParams;
        // Web uses object-fit: cover on a real wide backdrop; preserve
        // a poster-only fallback without stretching or wrong proportions.
        backdrop.setScaleType(backdropArt.isEmpty()?ImageView.ScaleType.FIT_CENTER:ImageView.ScaleType.CENTER_CROP);
        artParams=new android.widget.FrameLayout.LayoutParams(-1,heroHeight);
        // Fill the feature without distorting art. Landscape television retains
        // the complete portrait fallback over its own dimmed cinematic background.
        ImageView extension=new ImageView(this);extension.setScaleType(ImageView.ScaleType.CENTER_CROP);extension.setAlpha(.34f);extension.setVisibility(View.GONE);
        hero.addView(extension,new android.widget.FrameLayout.LayoutParams(-1,-1));
        artParams.gravity=Gravity.TOP|Gravity.CENTER_HORIZONTAL;
        hero.addView(backdrop,artParams);
        showFeatureArt(backdrop,item,()->{android.graphics.drawable.Drawable d=backdrop.getDrawable();if(d==null)return;boolean portrait=NativeArtwork.featurePortrait(d.getIntrinsicWidth(),d.getIntrinsicHeight());
            if(portrait){android.view.ViewGroup.LayoutParams full=backdrop.getLayoutParams();full.height=heroHeight;backdrop.setLayoutParams(full);backdrop.setScaleType(ImageView.ScaleType.FIT_CENTER);if(d instanceof android.graphics.drawable.BitmapDrawable){extension.setImageBitmap(((android.graphics.drawable.BitmapDrawable)d).getBitmap());extension.setVisibility(View.VISIBLE);}}
            else{backdrop.setScaleType(ImageView.ScaleType.CENTER_CROP);extension.setVisibility(View.GONE);
                if(!tv){android.view.ViewGroup.LayoutParams bounds=backdrop.getLayoutParams();bounds.height=Math.min(heroHeight,dp(widthDp())*9/16);backdrop.setLayoutParams(bounds);}}});
        View scrim=new View(this);
        scrim.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
            new int[]{0xcc070910,0x00070910,0x14070910,0xe6070910,BG}));
        hero.addView(scrim,new android.widget.FrameLayout.LayoutParams(-1,-1));
        LinearLayout copy=linear(LinearLayout.VERTICAL);
        int sidePad=tv?42:20;
        // Topo livre para o overlay logo/busca/avatar (+nav na TV).
        copy.setPadding(dp(sidePad),dp(tv?132:58),dp(sidePad),dp(12));
        copy.addView(new View(this),new LinearLayout.LayoutParams(1,0,1));
        // Badge do rank real + chip Filme/Série, logo acima do título.
        LinearLayout badgeRow=linear(LinearLayout.HORIZONTAL);
        badgeRow.setGravity(Gravity.CENTER_VERTICAL);
        String badgeText=heroBadges.get(Math.min(heroIndex,heroBadges.size()-1));
        if(!badgeText.isEmpty()){
            TextView badge=text(badgeText,tv?12:11,WHITE,true);
            badge.setPadding(dp(11),dp(5),dp(11),dp(5));badge.setSingleLine(true);
            GradientDrawable badgeBg=new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,
                new int[]{0xff6338a7,0xff8851ce});
            badgeBg.setCornerRadius(dp(999));badge.setBackground(badgeBg);
            badgeRow.addView(badge);
        }
        TextView kindChip=text(series?"Série":"Filme",tv?12:11,0xffd8cff0,true);
        kindChip.setPadding(dp(11),dp(5),dp(11),dp(5));kindChip.setSingleLine(true);
        kindChip.setBackground(bg(0x80241a3d,0x66504063,999));
        LinearLayout.LayoutParams chipParams=new LinearLayout.LayoutParams(-2,-2);
        if(!badgeText.isEmpty())chipParams.leftMargin=dp(8);
        badgeRow.addView(kindChip,chipParams);
        copy.addView(badgeRow);
        gap(copy,10);
        TextView title=text(item.optString("name"),tv?42:widthDp()<350?26:30,WHITE,true);
        title.setMaxLines(2);title.setEllipsize(TextUtils.TruncateAt.END);
        title.setIncludeFontPadding(false);copy.addView(title);
        String category=item.optString("category_name",item.optString("group","")).trim();
        if(category.isEmpty())category=item.optString("genre").trim();
        String year=item.optString("year").trim();
        String meta=year.isEmpty()?category
            :(category.isEmpty()||category.equals(year)?year:year+"  ·  "+category);
        if(!meta.isEmpty()){gap(copy,6);
            TextView metaView=text(meta,tv?16:13,0xffd8cff0,false);
            metaView.setSingleLine(true);metaView.setEllipsize(TextUtils.TruncateAt.END);
            copy.addView(metaView);}
        gap(copy,14);
        LinearLayout actions=linear(LinearLayout.HORIZONTAL);
        actions.setGravity(Gravity.CENTER_VERTICAL);
        Button watch=button("▶  Assistir",true,
            ()->{if(series)showSeasons(item);else play(item);});
        watch.setContentDescription(series
            ?"Assistir · ver temporadas de "+item.optString("name")
            :"Assistir "+item.optString("name"));
        watch.setTag("heroWatch");watch.setId(heroWatchId);watch.setSingleLine(true);
        watch.setEllipsize(TextUtils.TruncateAt.END);
        watch.setTextSize(tv?18:15);
        watch.setBackground(circleButton(true));
        actions.addView(watch,new LinearLayout.LayoutParams(0,dp(48),1));
        LinearLayout.LayoutParams infoParams=new LinearLayout.LayoutParams(dp(tv?56:44),dp(48));
        infoParams.leftMargin=dp(9);
        ImageButton info=iconButton("info","Detalhes",false,()->details(item));
        info.setTag("heroInfo");info.setId(heroInfoId);
        info.setContentDescription("Mais informações sobre "+item.optString("name"));
        actions.addView(info,infoParams);
        boolean favorite=isFavorite(item);
        ImageButton heart=iconButton(favorite?"heart_on":"heart","Favoritar",favorite,()->{
            heroPausedUntil=System.currentTimeMillis()+15000;
            if(profiles==null){Toast.makeText(this,
                "Perfis na nuvem indisponíveis agora; favorito não sincronizado.",
                Toast.LENGTH_LONG).show();return;}
            toggleFavorite(item,()->renderHeroKeepingFocus("heroHeart"));});
        heart.setTag("heroHeart");heart.setId(heroHeartId);
        heart.setPadding(dp(10),dp(10),dp(10),dp(10));
        StateListDrawable heartBg=new StateListDrawable();
        GradientDrawable heartFocus=bg(0xff422668,WHITE,999);heartFocus.setStroke(dp(tv?3:2),WHITE);
        heartBg.addState(new int[]{android.R.attr.state_focused},heartFocus);
        heartBg.addState(new int[]{android.R.attr.state_pressed},bg(0xff503080,PURPLE,999));
        heartBg.addState(new int[]{},favorite
            ?bg(0xff6338a7,PURPLE,999):bg(0x80241a3d,0x66504063,999));
        heart.setBackground(heartBg);
        heart.setContentDescription(favorite
            ?"Remover dos favoritos · Minha lista":"Favoritar · adicionar à Minha lista");
        LinearLayout.LayoutParams heartParams=new LinearLayout.LayoutParams(dp(tv?56:44),dp(48));
        heartParams.leftMargin=dp(9);actions.addView(heart,heartParams);
        copy.addView(actions);
        if(heroItems.size()>1){
            gap(copy,8);
            LinearLayout dots=linear(LinearLayout.HORIZONTAL);
            dots.setGravity(Gravity.CENTER);
            for(int i=0;i<heroItems.size();i++){final int index=i;
                TextView dot=text("",12,WHITE,true);
                android.graphics.drawable.GradientDrawable indicator=bg(i==heroIndex?0xffe5d5ff:0xff8f94a8,0,999);
                indicator.setSize(dp(i==heroIndex?18:6),dp(6));indicator.setBounds(0,0,dp(i==heroIndex?18:6),dp(6));
                dot.setCompoundDrawables(null,null,null,indicator);
                dot.setGravity(Gravity.CENTER);dot.setFocusable(true);dot.setClickable(true);
                if(tv)dot.setFocusableInTouchMode(true);
                dot.setTag("heroDot"+i);dot.setId(heroDotIds[i]);
                dot.setContentDescription("Destaque "+(i+1)+" de "+heroItems.size()
                    +": "+heroItems.get(i).optString("name"));
                dot.setPadding(dp(4),dp(8),dp(4),dp(8));
                StateListDrawable dotBg=new StateListDrawable();
                dotBg.addState(new int[]{android.R.attr.state_focused},bg(0x66422668,WHITE,999));
                dotBg.addState(new int[]{},bg(0x00000000,0,999));
                dot.setBackground(dotBg);
                dot.setOnClickListener(v->{heroIndex=index;
                    heroPausedUntil=System.currentTimeMillis()+15000;
                    renderHeroKeepingFocus("heroDot"+index);});
                dots.addView(dot,new LinearLayout.LayoutParams(dp(i==heroIndex?25:19),dp(28)));}
            copy.addView(dots);
        }
        hero.addView(copy,new android.widget.FrameLayout.LayoutParams(-1,-1));
        hero.setContentDescription("Destaque: "+item.optString("name"));
        // Cadeia D-pad (TV): nav -> Assistir/Detalhes/coração -> dots.
        if(tv){
            watch.setNextFocusUpId(activeNavId);
            info.setNextFocusUpId(activeNavId);
            heart.setNextFocusUpId(activeNavId);
            int activeDot=heroDotIds[Math.min(heroIndex,heroDotIds.length-1)];
            if(heroItems.size()>1){
                watch.setNextFocusDownId(activeDot);
                info.setNextFocusDownId(activeDot);
                heart.setNextFocusDownId(activeDot);
            }
        }
        heroHolder.addView(hero,new android.widget.FrameLayout.LayoutParams(-1,heroHeight));
        if(tv&&heroItems.size()>1){
            for(int i=0;i<heroItems.size()&&i<heroDotIds.length;i++){
                View dot=heroHolder.findViewWithTag("heroDot"+i);
                if(dot==null)continue;
                dot.setNextFocusUpId(heroWatchId);
                dot.setNextFocusLeftId(heroDotIds[Math.max(0,i-1)]);
                dot.setNextFocusRightId(heroDotIds[Math.min(heroItems.size()-1,i+1)]);}
        }
    }
    private String metaLine(JSONObject item){
        StringBuilder meta=new StringBuilder();
        String[] values={item.optString("year"),item.optString("genre"),
            item.optString("duration",item.optString("runtime"))};
        for(String value:values)if(value!=null&&!value.trim().isEmpty()){
            if(meta.length()>0)meta.append("  ·  ");meta.append(value.trim());}
        double rating=item.optDouble("rating",0);
        if(rating>0){if(meta.length()>0)meta.append("  ·  ");
            meta.append("★ ").append(String.format(java.util.Locale.forLanguageTag("pt-BR"),"%.1f",rating));}
        return meta.toString();
    }
    /** Continue records are bare references (kind+seq/id). Borrow the real
     *  name/art from the home payloads when the title is there. */
    private JSONArray enrichContinue(JSONArray rows,JSONObject[] payload){
        JSONArray out=new JSONArray();for(int i=0;i<rows.length();i++){
            JSONObject item=rows.optJSONObject(i);if(item==null)continue;
            try{JSONObject merged=new JSONObject(item.toString());
                JSONObject found=null;for(JSONObject p:payload){JSONArray items=NativeApi.array(p,"items");for(int j=0;j<items.length()&&found==null;j++){JSONObject candidate=items.optJSONObject(j);if(candidate!=null&&sameTitle(item,candidate))found=candidate;}}
                JSONObject known=continueEnriched.get(NativeVodGroups.rawIdentity(item));
                for(JSONObject source:new JSONObject[]{found,known})if(source!=null){
                    if(merged.optString("name").trim().isEmpty()||"episode".equals(item.optString("kind"))){String n=source.optString("name");if(!n.isEmpty())merged.put("name",n);}
                    for(String field:new String[]{"thumb","poster_url","poster","logo","cover","tmdb_poster","backdrop_thumb","backdrop_url","backdrop","tmdb_backdrop","snapshot_logo","snapshot_backdrop"}){
                        String value=source.optString(field);if(!NativeImages.allowed(value,field.contains("backdrop")).isEmpty()&&(merged.optString(field).isEmpty()||(source==known&&field.contains("backdrop"))))merged.put(field,value);}
                    for(String k:new String[]{"_season","_episode"})if(merged.optInt(k,0)<=0&&source.optInt(k,0)>0)merged.put(k,source.optInt(k));
                    NativeVodGroups.copyVerifiedFields(source,merged);
                }
                // Keep the exact episode/movie reference and progress from the cloud record.
                if(!hasLandscapeArt(merged)&&known!=null&&known.optString("backdrop_url").length()>0)merged.put("backdrop_url",known.optString("backdrop_url"));
                if(hasLandscapeArt(merged)&&"none".equals(merged.optString("backdrop_source")))merged.remove("backdrop_source");
                if(!merged.optString("poster_url").isEmpty()&&"none".equals(merged.optString("poster_source")))merged.remove("poster_source");
                out.put(merged);
            }catch(Exception ignored){out.put(item);}
        }return NativeVodGroups.distinctResume(out);
    }
    private boolean sameTitle(JSONObject a,JSONObject b){return NativeVodGroups.sameWork(a,b);}
    /** Titles not in the home payloads: fetch real metadata once (bounded)
     *  so Continue can show its cover; until then the card stays hidden
     *  instead of rendering black and empty. */
    private void enrichContinueAsync(JSONArray rows){
        final NativeApi.Session s=session;final String pid=profile;final String scope=catalogScope();
        if(s==null)return;
        java.util.List<JSONObject> missing=new java.util.ArrayList<>();
        for(int i=0;i<rows.length()&&missing.size()<8;i++){
            JSONObject item=rows.optJSONObject(i);if(item==null)continue;
            if(hasLandscapeArt(item)&&NativeParity.continueCardVisible(item.optString("name"),NativeImages.allowed(art(item,true))))continue;
            String kind=item.optString("kind");
            if(!"movie".equals(kind)&&!"series".equals(kind)
                    &&!"episode".equals(kind))continue;
            String key=NativeVodGroups.rawIdentity(item);
            if(continueTried.add(key))missing.add(item);
        }
        if(missing.isEmpty())return;
        detailsIo.submit(()->{
            final java.util.Map<String,JSONObject> updates=new java.util.HashMap<>();
            for(JSONObject item:missing){
                try{
                    String name=item.optString("name"),poster="",backdrop="";int season=0,episode=0;
                    if("episode".equals(item.optString("kind"))){
                        // Episodio: nome/capa da serie real (Xtream pelo
                        // series_id; M3U pela lista de episodios do seq)
                        // e T:E da linha real do episodio.
                        if("xtream".equals(s.mode)
                                &&!item.optString("series_id").isEmpty()){
                            JSONObject info=api.metadata(s,NativeApi.json(
                                "kind","series","category",item.optString("category"),
                                "id",item.optString("series_id")));
                            name=info.optString("title",info.optString("name"));
                            poster=info.optString("poster");backdrop=info.optString("backdrop",info.optString("backdrop_url"));
                        }else{
                            JSONObject payload=api.episodes(s,item);
                            name=payload.optString("series_name",
                                payload.optString("name",payload.optString("title")));
                            poster=payload.optString("poster",payload.optString("poster_url"));backdrop=payload.optString("backdrop",payload.optString("backdrop_url"));
                            JSONArray episodeRows=NativeApi.array(payload,"episodes","items");
                            for(int j=0;j<episodeRows.length();j++){
                                JSONObject row=episodeRows.optJSONObject(j);
                                if(row==null)continue;
                                if(row.optInt("seq",-1)==item.optInt("seq",-2)
                                        ||(item.optInt("seq",0)<=0
                                            &&row.optString("id").equals(item.optString("id")))){
                                    season=row.optInt("season",row.optInt("season_number",0));
                                    episode=row.optInt("episode",row.optInt("episode_num",0));
                                    if(name.trim().isEmpty())
                                        name=row.optString("series_name",row.optString("name"));
                                    if(NativeImages.allowed(poster).isEmpty())
                                        poster=art(row,true);
                                    break;}}
                        }
                    }else{
                        JSONObject info=api.metadata(s,item);
                        name=info.optString("title",info.optString("name"));
                        poster=info.optString("poster");backdrop=info.optString("backdrop",info.optString("backdrop_url"));
                    }
                    if(name.trim().isEmpty())name=item.optString("name");
                    if(!name.trim().isEmpty()&&(!NativeImages.allowed(poster).isEmpty()||!NativeImages.allowed(backdrop,true).isEmpty())){
                        JSONObject enriched=NativeApi.json("name",name,"poster_url",poster,"backdrop_url",backdrop);
                        if(season>0)enriched.put("_season",season);
                        if(episode>0)enriched.put("_episode",episode);
                        updates.put(NativeVodGroups.rawIdentity(item),enriched);}
                }catch(Exception ignored){}
            }
            main.post(()->{
                if(session!=s||!scope.equals(catalogScope())||!pid.equals(profile)||isFinishing())return;
                if(!updates.isEmpty()){continueEnriched.putAll(updates);if("home".equals(tab)&&cachedHome!=null)renderHomePreservingScroll();}
                if(!foreground||!"home".equals(tab))return;
                final java.util.List<String> retry=new java.util.ArrayList<>();
                for(JSONObject item:missing){String key=NativeVodGroups.rawIdentity(item);if(updates.containsKey(key))continue;
                    int count=continueRetryCount.containsKey(key)?continueRetryCount.get(key):0;
                    if(count<2){continueRetryCount.put(key,count+1);retry.add(key);}
                }
                if(!retry.isEmpty())main.postDelayed(()->{if(session==s&&scope.equals(catalogScope())&&foreground&&"home".equals(tab)&&!isFinishing()){continueTried.removeAll(retry);enrichContinueAsync(rows);}},8000L);
            });
        });
    }
    /** Section heading: purple accent + title, one style for every
     *  Home rail (Continuar / Top 10 Filmes / Top 10 Séries). */
    private void sectionHeading(LinearLayout sections,String title){
        LinearLayout heading=linear(LinearLayout.HORIZONTAL);heading.setGravity(Gravity.CENTER_VERTICAL);
        View accent=new View(this);accent.setBackground(bg(PURPLE,0,2));
        LinearLayout.LayoutParams stroke=new LinearLayout.LayoutParams(dp(4),dp(20));stroke.rightMargin=dp(9);
        heading.addView(accent,stroke);
        TextView label=text(title,tv?23:20,WHITE,true);
        label.setSingleLine(true);label.setEllipsize(TextUtils.TruncateAt.END);
        heading.addView(label,new LinearLayout.LayoutParams(0,-2,1));
        sections.addView(heading);gap(sections,10);
    }
    /** Landscape continue card (reference): 16:9 real backdrop/poster
     *  whole, title, T:E when the record carries it, remaining time
     *  and progress bar. Click resumes playback. */
    private int continueWidth(){return dp(tv?300:widthDp()>=700?272:Math.max(136,Math.min(230,(widthDp()-34)/2)));}
    private boolean hasLandscapeArt(JSONObject i){if(i==null)return false;for(String k:new String[]{"backdrop_thumb","backdrop_url","backdrop","tmdb_backdrop","snapshot_backdrop"})if(!NativeImages.allowed(i.optString(k),true).isEmpty())return true;return false;}
    private LinearLayout continueCard(JSONObject item){
        int w=continueWidth();
        LinearLayout card=linear(LinearLayout.VERTICAL);
        card.setFocusable(true);card.setClickable(true);card.setFocusableInTouchMode(tv);
        card.setBackground(navBg(false));padding(card,4);
        android.widget.FrameLayout artFrame=new android.widget.FrameLayout(this);
        artFrame.setBackground(bg(0xff20182f,0,12));artFrame.setClipChildren(true);artFrame.setClipToOutline(true);
        ImageView image=new ImageView(this);
        image.setScaleType(ImageView.ScaleType.CENTER_CROP);
        image.setContentDescription(null);
        artFrame.addView(image,new android.widget.FrameLayout.LayoutParams(-1,-1));
        TextView noCover=null;
        if(NativeImages.allowed(art(item,true)).isEmpty()){
            noCover=text("Capa indisponível",12,MUTED,false);noCover.setGravity(Gravity.CENTER);
            artFrame.addView(noCover,new android.widget.FrameLayout.LayoutParams(-1,-1));
        }
        final TextView placeholder=noCover;
        showArt(image,item,true,()->{if(placeholder!=null)placeholder.setVisibility(View.GONE);});
        card.addView(artFrame,new LinearLayout.LayoutParams(-1,(w-dp(8))*9/16));
        TextView name=text(item.optString("name","Título"),tv?16:14,WHITE,true);
        name.setMaxLines(1);name.setEllipsize(TextUtils.TruncateAt.END);
        name.setPadding(dp(2),dp(7),dp(2),0);card.addView(name);
        String episode=NativeParity.episodeLabel(
            item.optInt("_season",item.optInt("season",item.optInt("season_number",0))),
            item.optInt("_episode",item.optInt("episode",item.optInt("episode_num",0))));
        String remaining=NativeParity.continueRemainingLabel(
            item.optDouble("_position",0),item.optDouble("_duration",0));
        String sub=episode.isEmpty()?remaining
            :(remaining.isEmpty()?episode:episode+"  ·  "+remaining);
        if(!sub.isEmpty()){TextView subView=text(sub,12,MUTED,false);
            subView.setPadding(dp(2),dp(2),dp(2),0);card.addView(subView);}
        // Progresso sobre a base da arte (paisagem): visível sem
        // empurrar título/subtítulo nem sobrepor o texto.
        double fraction=NativeParity.progressFraction(
            item.optDouble("_position",0),item.optDouble("_duration",0));
        if(fraction>0){
            android.widget.ProgressBar bar=new android.widget.ProgressBar(
                this,null,android.R.attr.progressBarStyleHorizontal);
            bar.setMax(1000);bar.setProgress((int)Math.round(fraction*1000));
            bar.setProgressTintList(android.content.res.ColorStateList.valueOf(PURPLE));
            bar.setProgressBackgroundTintList(
                android.content.res.ColorStateList.valueOf(0x66090510));
            android.widget.FrameLayout.LayoutParams barParams=
                new android.widget.FrameLayout.LayoutParams(-1,dp(3));
            barParams.gravity=Gravity.BOTTOM;artFrame.addView(bar,barParams);}
        card.setContentDescription("Continuar assistindo: "+item.optString("name")
            +(sub.isEmpty()?"":", "+sub));
        card.setOnClickListener(v->{
            String kind=item.optString("kind");
            if("series".equals(kind))showSeasons(item);
            else if("live".equals(kind))openLive(item);
            else play(item);});
        return card;
    }
    private void addContinueRail(LinearLayout sections,JSONArray rows){
        sectionHeading(sections,"CONTINUAR ASSISTINDO");
        HorizontalScrollView rail=hiddenRail();rail.setHorizontalScrollBarEnabled(false);
        rail.setClipChildren(true);rail.setClipToPadding(true);rail.setPadding(dp(2),dp(2),dp(2),dp(4));
        LinearLayout cards=linear(LinearLayout.HORIZONTAL);cards.setClipChildren(true);
        rail.addView(cards);sections.addView(rail);
        int cardWidth=continueWidth();
        for(int i=0;i<rows.length();i++){JSONObject item=rows.optJSONObject(i);if(item==null)continue;
            if(!NativeResumeHistory.visible(item,NativeImages.allowed(art(item,true))))continue;
            LinearLayout c=continueCard(item);
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(cardWidth,-2);
            lp.rightMargin=dp(10);cards.addView(c,lp);}
        gap(sections,18);
    }
    private void addRail(LinearLayout sections,String title,JSONArray rows,boolean failed){
        sectionHeading(sections,title);
        if(rows.length()==0){
            // Empty cleanly, with retry — never a silent blank rail.
            sections.addView(text(failed?"Não foi possível carregar esta prateleira agora."
                :"Nenhum título disponível nesta lista.",14,MUTED,false));
            gap(sections,8);
            sections.addView(button("Tentar novamente",false,this::reloadHome),
                new LinearLayout.LayoutParams(dp(tv?240:200),dp(48)));
            gap(sections,16);return;
        }
        HorizontalScrollView rail=hiddenRail();rail.setHorizontalScrollBarEnabled(false);
        // Clipped rails: the hollow rank stays in its reserved column and
        // cannot paint over the neighbouring cover/title while scrolling.
        rail.setClipChildren(true);rail.setClipToPadding(true);rail.setPadding(dp(2),dp(2),dp(2),dp(4));
        LinearLayout cards=linear(LinearLayout.HORIZONTAL);cards.setClipChildren(true);
        rail.addView(cards);sections.addView(rail);
        // Peek: o próximo card aparece parcialmente na borda, sinal
        // de rolagem sem sobrepor o card vizinho (clip da rail).
        double visible=tv?Math.max(3,columns()-1)+0.35:widthDp()>=700?4.35:widthDp()>=500?3.3:2.3;
        int available=getResources().getDisplayMetrics().widthPixels-root.getPaddingLeft()-root.getPaddingRight();
        for(int i=0;i<Math.min(rows.length(),10);i++){
            JSONObject item=rows.optJSONObject(i);if(item==null)continue;
            int rankWidth=dp(NativeDisplay.rankColumnDp(i+1,widthDp(),tv));
            // Poster uniforme: a largura usa a coluna de 1 dígito para
            // todos; só a coluna do "10" é mais larga, a capa não encolhe.
            int baseRank=dp(NativeDisplay.rankColumnDp(9,widthDp(),tv));
            int w=Math.max(dp(82),Math.min(dp(tv?190:155),
                (int)((available-dp(8)*visible)/visible)-baseRank-dp(4)));
            LinearLayout pair=linear(LinearLayout.HORIZONTAL);pair.setGravity(Gravity.TOP);
            pair.setClipChildren(true);
            NativeRankView rank=new NativeRankView(this,i+1);
            LinearLayout.LayoutParams rankParams=new LinearLayout.LayoutParams(rankWidth,NativeDisplay.posterHeight(w-dp(4)));
            rankParams.rightMargin=dp(4);
            pair.addView(rank,rankParams);
            LinearLayout c=posterCard(item,w,false);c.setClipChildren(true);
            c.setContentDescription("Posição "+(i+1)+" · "+item.optString("name"));
            pair.addView(c,new LinearLayout.LayoutParams(w,-2));
            LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-2,-2);p.rightMargin=dp(8);cards.addView(pair,p);
        }
        gap(sections,18);
    }
    private void warmArt(JSONArray rows){
        if(rows==null)return;
        if(startupIntro!=null){
            final NativeApi.Session owner=session;
            // Queue only artwork from the current verified session. Fetching
            // and indexing catalogue JSON continue independently meanwhile.
            if(afterIntro.size()<32)afterStartupIntro(()->{if(session==owner&&!isFinishing())warmArt(rows);});
            return;
        }
        java.util.List<String> urls=new java.util.ArrayList<>();
        for(int i=0;i<rows.length();i++){JSONObject item=rows.optJSONObject(i);if(item!=null){java.util.List<String> chain=artworkChain(item,false);for(int n=0;n<Math.min(2,chain.size());n++)urls.add(chain.get(n));}}
        images.warm(urls);
    }
    private java.util.List<String> artworkChain(JSONObject item,boolean wide){return artworkChain(item,wide,false);}
    private java.util.List<String> artworkChain(JSONObject item,boolean wide,boolean feature){
        java.util.Map<String,String> fields=new java.util.LinkedHashMap<>();
        if(item==null)return new java.util.ArrayList<>();
        for(String k:new String[]{"thumb","poster_url","poster","logo","cover","tmdb_poster","backdrop_thumb","backdrop_url","backdrop","tmdb_backdrop","snapshot_logo","snapshot_backdrop","poster_source","backdrop_source"})fields.put(k,item.optString(k));
        if(fields.get("thumb").isEmpty())fields.put("thumb",item.optString("poster_thumb"));JSONObject snap=item.optJSONObject("snapshot");if(snap!=null){if(fields.get("snapshot_logo").isEmpty())fields.put("snapshot_logo",snap.optString("logo"));if(fields.get("snapshot_backdrop").isEmpty())fields.put("snapshot_backdrop",snap.optString("backdrop"));}
        java.util.List<String> raw="live".equals(item.optString("kind"))?NativeArtwork.logoChain(fields):feature?NativeArtwork.featureChain(fields):NativeArtwork.chain(wide,fields);
        java.util.List<String> out=new java.util.ArrayList<>();
        for(String candidate:raw){String real=NativeImages.allowed(candidate,wide);if(!real.isEmpty()&&!out.contains(real))out.add(real);}
        return out;
    }
    private String art(JSONObject item,boolean wide){java.util.List<String> chain=artworkChain(item,wide);return chain.isEmpty()?"":chain.get(0);}
    private String stableArt(JSONObject item,boolean wide){return session==null?"":NativeArtwork.identity(catalogScope(),item.optString("kind"),item.optString("category"),item.optString("seq",item.optString("id")),item.optString("title",item.optString("name")),item.optString("year"),session.parentalUnlocked()?"u":"f",wide?"wide":"poster");}
    private void showFeatureArt(ImageView image,JSONObject item,Runnable loaded){showArt(image,item,true,true,loaded);}
    private void showArt(ImageView image,JSONObject item,boolean wide,Runnable loaded){showArt(image,item,wide,false,loaded);}
    private void showArt(ImageView image,JSONObject item,boolean wide,boolean feature,Runnable loaded){
        if(item==null)return;NativeArtwork.Role role="live".equals(item.optString("kind"))?NativeArtwork.Role.LOGO:feature?NativeArtwork.Role.FEATURE:wide?NativeArtwork.Role.BACKDROP:NativeArtwork.Role.POSTER;
        final NativeApi.Session s=session;final String key=stableArt(item,wide)+(feature?"|feature":"");
        Runnable success=()->{artRetries.remove(key);if(wide&&image.getDrawable()!=null){int w=image.getDrawable().getIntrinsicWidth(),h=image.getDrawable().getIntrinsicHeight();image.setScaleType(w>h*1.25?ImageView.ScaleType.CENTER_CROP:ImageView.ScaleType.FIT_CENTER);}if(loaded!=null)loaded.run();};
        java.util.List<String> chain=NativeArtwork.merge(artworkChain(item,wide,feature),fallbackArt.get(key));
        if(s!=null&&!"live".equals(item.optString("kind"))){
            JSONObject cached=entryCache.get(s,item,wide?"hero_art":"poster_art",86400000);
            JSONObject meta=entryCache.get(s,item,"meta",86400000);
            if(feature){
                // Exact scoped high-quality metadata should win rather than
                // waiting behind an opaque low-resolution thumbnail.
                JSONObject proven=NativeDetailMetadata.merge(NativeDetailMetadata.merge(meta,cached),item);
                chain=NativeArtwork.merge(artworkChain(proven,wide,true),fallbackArt.get(key));
            }else{
                if(cached!=null)chain=NativeArtwork.merge(chain,artworkChain(cached,wide));
                if(meta!=null)chain=NativeArtwork.merge(chain,artworkChain(meta,wide));
            }
        }
        images.showCandidates(image,chain,role,success,()->recoverArt(s,item,wide,key,role,image,success),key);
        // Start the exact authorized artwork-only endpoint in parallel for every visible VOD item with no fast source.
        boolean slowOnly=true;for(String u:chain)if(!u.contains("/api/device/artwork-thumb/")){slowOnly=false;break;}
        if(!"live".equals(item.optString("kind"))&&image.getDrawable()==null&&slowOnly){
            final String currentScope=catalogScope();final Object tag=image.getTag();
            image.postDelayed(()->{if(s==session&&currentScope.equals(catalogScope())&&java.util.Objects.equals(tag,image.getTag())&&image.getDrawable()==null)
                recoverArt(s,item,wide,key,role,image,success);},180L);
        }
    }
    private void recoverArt(NativeApi.Session s,JSONObject item,boolean wide,String key,NativeArtwork.Role role,ImageView image,Runnable success){
        if(s==null||session!=s||isFinishing()||item.optBoolean("adult")&&!s.parentalUnlocked())return;
        if(role!=NativeArtwork.Role.LOGO&&(!foreground||image.getWindowToken()==null||!image.isShown()||!image.getGlobalVisibleRect(new android.graphics.Rect())))return;
        final String scope=catalogScope();final Object tag=image.getTag();final WeakReference<ImageView> ref=new WeakReference<>(image);
        Runnable render=()->{ImageView target=ref.get();if(target==null||target.getDrawable()!=null||session!=s||!scope.equals(catalogScope())||!java.util.Objects.equals(tag,target.getTag()))return;
            java.util.List<String> found=fallbackArt.get(key);if(found!=null&&!found.isEmpty())images.showCandidates(target,found,role,success,()->retryVisibleArt(s,item,wide,key,role,target,success),key);};
        java.util.List<Runnable> waiting=artWaiters.get(key);
        if(waiting!=null){if(waiting.size()<8)waiting.add(render);return;}
        long now=System.currentTimeMillis();Long last=artAttempt.get(key);if(last!=null&&now-last<14000){render.run();return;}
        if(artWaiters.size()>=96){retryVisibleArt(s,item,wide,key,role,image,success);return;}if(artAttempt.size()>512)artAttempt.clear();artAttempt.put(key,now);waiting=new java.util.ArrayList<>();waiting.add(render);artWaiters.put(key,waiting);
        artworkIo.submit(()->{java.util.List<String> result=new java.util.ArrayList<>();boolean pending=false;
            if("live".equals(item.optString("kind"))){try{JSONObject fresh=api.artwork(s,item);result=artworkChain(fresh,wide);}catch(Exception ignored){}}
            else try{
                JSONObject fresh=api.posterArtwork(s,item,wide);result=artworkChain(fresh,wide,role==NativeArtwork.Role.FEATURE);
                pending=fresh.optBoolean("artwork_pending")||fresh.optBoolean("artwork_refreshing");
                if(!pending&&!result.isEmpty()&&session==s&&scope.equals(catalogScope()))entryCache.put(s,item,wide?"hero_art":"poster_art",fresh);
            }catch(NativeApi.ApiError e){pending=e.status==429||e.status>=500;}catch(Exception ignored){pending=true;}
            final java.util.List<String> found=result;final boolean retry=pending;
            main.post(()->{if(session!=s||!scope.equals(catalogScope())||isFinishing()){artWaiters.remove(key);return;}java.util.List<Runnable> listeners=artWaiters.remove(key);if(!found.isEmpty())fallbackArt.put(key,found);if(listeners!=null)for(Runnable listener:listeners)listener.run();
                // Pending artwork is not a definitive missing cover; retry a bounded number of times
                // only for the same visible card, never a recycled row or another account.
                if(retry&&found.isEmpty()){ImageView target=ref.get();if(target!=null&&java.util.Objects.equals(tag,target.getTag()))retryVisibleArt(s,item,wide,key,role,target,success);}
            });
        });
    }
    private void retryVisibleArt(NativeApi.Session s,JSONObject item,boolean wide,String key,NativeArtwork.Role role,ImageView target,Runnable success){
        int attempts=artRetries.containsKey(key)?artRetries.get(key):0;if(attempts>=(role==NativeArtwork.Role.LOGO?2:4)||target.getDrawable()!=null||session!=s)return;
        if(artRetries.size()>512)artRetries.clear();artRetries.put(key,attempts+1);final WeakReference<ImageView> ref=new WeakReference<>(target);final Object tag=target.getTag();
        main.postDelayed(()->{ImageView view=ref.get();if(view!=null&&view.isShown()&&session==s&&foreground&&!isFinishing()&&view.getDrawable()==null&&java.util.Objects.equals(tag,view.getTag())){artAttempt.remove(key);recoverArt(s,item,wide,key,role,view,success);}},role==NativeArtwork.Role.LOGO?(attempts==0?2500:5500):new long[]{4000,8000,14000,20000}[attempts]);
    }
    private LinearLayout posterCard(JSONObject item,int w,boolean live){
        return posterCard(item,w,live,-1);
    }
    /** Card da réplica: Ao vivo = número + logo inteira + nome +
     *  categoria/EPG real da linha (se a lista embutir) + ▶; VOD =
     *  capa 2:3 inteira (FIT_CENTER, nunca recorte) + título em bloco
     *  fixo + ano/nota reais quando existem. Nada sobre a arte. */
    private LinearLayout posterCard(JSONObject item,int w,boolean live,int indexInPage){
        LinearLayout card=linear(live?LinearLayout.HORIZONTAL:LinearLayout.VERTICAL);card.setFocusable(true);card.setClickable(true);card.setFocusableInTouchMode(tv);card.setBackground(live?selectable(item==livePreviewItem):cardBg());padding(card,live?7:0);
        if(live)card.setGravity(Gravity.CENTER_VERTICAL);
        if(live&&indexInPage>=0){
            String sourceNumber=item.optString("number",item.optString("stream_number",""));
            TextView number=text(sourceNumber.matches("[0-9]{1,8}")&&!sourceNumber.matches("0+")?sourceNumber:NativeReplicaB.channelNumber(0,indexInPage),
                tv?15:11,MUTED,true);
            number.setGravity(Gravity.CENTER);number.setIncludeFontPadding(false);
            card.addView(number,new LinearLayout.LayoutParams(dp(tv?40:26),-2));
        }
        ImageView image=new ImageView(this);
        image.setContentDescription(null);
        String artwork=art(item,false);
        if(live){
            image.setScaleType(ImageView.ScaleType.FIT_CENTER);image.setBackground(bg(0xff252031,0,7));image.setClipToOutline(true);
            card.addView(image,new LinearLayout.LayoutParams(dp(tv?76:44),dp(tv?48:38)));
            showArt(image,item,false,null);
        }else{
            NativePosterFrame frame=new NativePosterFrame(this);
            frame.setBackground(bg(0xff1e182b,0,12));frame.setClipChildren(true);
            TextView placeholder=text(item.optString("name","Sem capa"),12,MUTED,true);
            placeholder.setGravity(Gravity.CENTER);placeholder.setMaxLines(4);
            placeholder.setEllipsize(TextUtils.TruncateAt.END);placeholder.setPadding(dp(8),dp(8),dp(8),dp(8));
            frame.addView(placeholder,new android.widget.FrameLayout.LayoutParams(-1,-1));
            image.setScaleType(ImageView.ScaleType.CENTER_CROP);
            frame.addView(image,new android.widget.FrameLayout.LayoutParams(-1,-1));
            showArt(image,item,false,null);
            String realYear=NativeWebLayout.yearBadge(item.optString("year"));
            if(!realYear.isEmpty()){
                TextView year=text(realYear,11,WHITE,true);year.setIncludeFontPadding(false);
                year.setBackground(bg(0xc20c0c12,0,6));year.setPadding(dp(6),dp(4),dp(6),dp(4));
                android.widget.FrameLayout.LayoutParams yp=new android.widget.FrameLayout.LayoutParams(-2,-2,Gravity.TOP|Gravity.END);
                yp.setMargins(dp(6),dp(6),dp(6),0);frame.addView(year,yp);
            }
            if(item.optBoolean("is_new",item.optBoolean("new",false))){
                TextView fresh=text("NOVO",10,WHITE,true);fresh.setIncludeFontPadding(false);fresh.setBackground(bg(0xff773db8,0,6));fresh.setPadding(dp(5),dp(4),dp(5),dp(4));
                android.widget.FrameLayout.LayoutParams np=new android.widget.FrameLayout.LayoutParams(-2,-2,Gravity.TOP|Gravity.START);np.setMargins(dp(6),dp(6),0,0);frame.addView(fresh,np);
            }
            card.addView(frame,new LinearLayout.LayoutParams(-1,-2));
        }
        String nameValue=live?NativeLiveGroups.name(item):item.optString("name","Título indisponível");
        TextView name=text(nameValue,tv?16:widthDp()<=350?12:13,WHITE,true);name.setMaxLines(live?1:2);name.setEllipsize(TextUtils.TruncateAt.END);name.setIncludeFontPadding(false);
        if(live){
            LinearLayout copy=linear(LinearLayout.VERTICAL);
            LinearLayout.LayoutParams np=new LinearLayout.LayoutParams(0,-2,1);np.leftMargin=dp(6);
            copy.addView(name);
            String epgNow=NativeReplicaB.firstNonEmpty(item.optString("epg_now"),
                item.optString("now_title"),item.optString("current_title"),
                item.optString("program_now"));
            String epgNext=NativeReplicaB.firstNonEmpty(item.optString("epg_next"),
                item.optString("next_title"),item.optString("program_next"));
            String secondary=!epgNow.isEmpty()
                ? NativeReplicaB.epgNowLabel(epgNow,"","")
                    + (epgNext.isEmpty()?"":"  ·  "+NativeReplicaB.epgNextLabel(epgNext,""))
                : NativeParity.liveSecondaryLabel(nameValue,
                    item.optString("category_name",item.optString("group","")));
            if(!secondary.isEmpty()){
                TextView sub=text(secondary,12,epgNow.isEmpty()?MUTED:PURPLE,false);sub.setMaxLines(1);
                sub.setEllipsize(TextUtils.TruncateAt.END);copy.addView(sub);
            }
            long nowTime=System.currentTimeMillis()/1000;
            long startTime=item.optLong("epg_start",item.optLong("start",0)),endTime=item.optLong("epg_end",item.optLong("end",0));
            if(!epgNow.isEmpty()&&startTime>0&&endTime>startTime&&nowTime>=startTime&&nowTime<endTime){
                ProgressBar progress=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);progress.setMax(1000);
                progress.setProgress((int)Math.round(NativeParity.epgProgress(startTime,endTime,nowTime)*1000));progress.setProgressTintList(android.content.res.ColorStateList.valueOf(PURPLE));
                copy.addView(progress,new LinearLayout.LayoutParams(-1,dp(3)));
            }
            card.addView(copy,np);
            if(tv){ImageView playMark=glyph("play",PURPLE);card.addView(playMark,new LinearLayout.LayoutParams(dp(22),dp(22)));}
            else{
                boolean on=isFavorite(item);ImageButton star=iconButton(on?"star_on":"star",on?"Remover canal favorito":"Favoritar canal",false,()->toggleFavorite(item,()->{if(grid!=null)grid.invalidateViews();paintLiveFavorite();}));
                star.setFocusable(false);star.setPadding(dp(10),dp(10),dp(10),dp(10));
                card.addView(star,new LinearLayout.LayoutParams(dp(44),dp(44)));
            }
        }
        else{name.setMinLines(2);name.setPadding(dp(1),dp(7),dp(1),dp(3));card.addView(name,new LinearLayout.LayoutParams(-1,-2));
            String versions=NativeVodGroups.countLabel(item);if(!versions.isEmpty()){TextView versionLabel=text(versions,11,MUTED,false);versionLabel.setSingleLine(true);card.addView(versionLabel,new LinearLayout.LayoutParams(-1,-2));}
            double fraction=NativeParity.progressFraction(item.optDouble("_position",0),item.optDouble("_duration",0));
            if(fraction>0){android.widget.ProgressBar bar=new android.widget.ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
                bar.setMax(1000);bar.setProgress((int)Math.round(fraction*1000));
                bar.setProgressTintList(android.content.res.ColorStateList.valueOf(PURPLE));
                card.addView(bar,new LinearLayout.LayoutParams(-1,dp(5)));}}
        String versions=live?"":NativeVodGroups.countLabel(item);card.setContentDescription(name.getText()+(versions.isEmpty()?"":", "+versions));card.setOnClickListener(v->details(item));return card;
    }
    /** Chip/botão de categoria da réplica (sidebar TV ou faixa mobile):
     *  nome + contagem real, selecionado em roxo WhoVision. */
    private Button categoryChip(String name,int count,boolean selected,Runnable click){
        Button b=button(NativeReplicaB.categoryLabel(name,count,selected),selected,click);
        b.setSingleLine(true);b.setEllipsize(TextUtils.TruncateAt.END);
        b.setGravity(Gravity.CENTER_VERTICAL|Gravity.START);
        b.setContentDescription(name+(count>=0?", "+NativeReplicaB.countLabel(count,
            "live".equals(tab)||"sport".equals(tab)):""));
        return b;
    }
    private void chooseCategory(String id,String key,String name){
        stopLivePages();category=id;categoryKey=key;categoryName=name;after=0;pageStack.clear();
        if(!pendingSortOrder.isEmpty()){
            if(!id.isEmpty())sortOrders.put(tab,pendingSortOrder);pendingSortOrder="";}
        load();
    }
    /** Sidebar de categorias (TV paisagem): lista vertical rolável com
     *  contagem por categoria; D-pad entra/sai pelas bordas da grade. */
    private static JSONArray onlyLive(JSONArray rows){JSONArray a=new JSONArray();for(int n=0;n<rows.length();n++){JSONObject row=rows.optJSONObject(n);if(row!=null&&"live".equals(row.optString("kind")))a.put(row);}return a;}
    private JSONArray pickerCategories(){
        JSONArray rows=new JSONArray();
        if("live".equals(tab)){
            int favorites=profiles==null?0:onlyLive(profiles.items("favorite",profile,session!=null&&session.parentalUnlocked())).length();
            rows.put(NativeApi.json("id","local:recent","name","Recentes","count",localCollections().items(session,profile,"recent_live").length()));
            rows.put(NativeApi.json("id","local:favorite","name","Favoritos","count",favorites));
        }
        if(!"sport".equals(tab))rows.put(NativeApi.json("id","","name","Todos","count",catalogTotal));
        for(int n=0;n<categories.length();n++){JSONObject row=categories.optJSONObject(n);if(row!=null)rows.put(row);}
        return rows;
    }
    private void recordRecentLive(JSONObject item){
        if(session==null||item==null)return;try{localCollections().recent(session,profile,item);}catch(Exception ignored){}
    }
    private View categorySidebar(){
        LinearLayout box=linear(LinearLayout.VERTICAL);
        box.setBackground(bg(PANEL,EDGE,16));padding(box,10);
        box.addView(text("CATEGORIAS",12,PURPLE,true));gap(box,8);
        ScrollView scroll=hiddenScroll();scroll.setVerticalScrollBarEnabled(false);
        LinearLayout list=linear(LinearLayout.VERTICAL);scroll.addView(list);
        box.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        addCategoryButtons(list,true);
        return box;
    }
    /** Same compact category trigger as published /tv touch layout. */
    private LinearLayout categoryTrigger(int count,boolean live){
        LinearLayout trigger=linear(LinearLayout.HORIZONTAL);trigger.setGravity(Gravity.CENTER_VERTICAL);
        trigger.setPadding(dp(12),dp(8),dp(12),dp(8));trigger.setBackground(selectable(false));
        trigger.setMinimumHeight(dp(live?48:61));trigger.setFocusable(true);trigger.setClickable(true);
        if(tv)trigger.setFocusableInTouchMode(true);
        ImageView icon=glyph("category",PURPLE);
        LinearLayout.LayoutParams ip=new LinearLayout.LayoutParams(dp(live?23:28),dp(live?23:28));ip.rightMargin=dp(12);trigger.addView(icon,ip);
        LinearLayout copy=linear(LinearLayout.VERTICAL);
        TextView label=text(live?"CATEGORIA DO AO VIVO":"CATEGORIA",11,MUTED,true);
        label.setLetterSpacing(.08f);label.setIncludeFontPadding(false);copy.addView(label);
        TextView name=text(displayCategory(categoryName),16,WHITE,true);name.setMaxLines(2);
        name.setEllipsize(TextUtils.TruncateAt.END);name.setIncludeFontPadding(false);copy.addView(name);trigger.addView(copy,new LinearLayout.LayoutParams(0,-2,1));
        if(count>=0){TextView qty=text(NativeReplicaB.grouped(count),13,MUTED,true);if(live)liveCategoryCount=qty;
            LinearLayout.LayoutParams qp=new LinearLayout.LayoutParams(-2,-2);qp.leftMargin=dp(10);trigger.addView(qty,qp);}
        ImageView down=glyph("down",PURPLE);LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(dp(20),dp(20));cp.leftMargin=dp(10);trigger.addView(down,cp);
        trigger.setContentDescription("Categoria: "+displayCategory(categoryName));trigger.setOnClickListener(v->categoryDialog());return trigger;
    }
    private String displayCategory(String raw){
        String name=NativeWebLayout.categoryName(raw);
        if("movie".equals(tab))name=name.replaceFirst("(?iu)^\\s*FILMES?\\s*[|:]\\s*","");
        if("series".equals(tab))name=name.replaceFirst("(?iu)^\\s*S[ÉE]RIES?\\s*[|:]\\s*","");
        return NativeWebLayout.categoryName(name.replaceFirst("^\\s*(?:\\|\\s*)+",""));
    }
    /** Native scrollable rows without a More Categories limit. */
    private void addCategoryButtons(LinearLayout where,boolean vertical){
        JSONArray all=pickerCategories();
        for(int index=0;index<all.length();index++){
            JSONObject r=all.optJSONObject(index);if(r==null)continue;
            String name=NativeApi.categoryName(r),id=NativeApi.categoryId(r),key=r.optString("cat_key");
            int count=r.optInt("count",r.optInt("total",-1));
            boolean selected=id.equals(category)&&key.equals(categoryKey);
            Button b=categoryChip(displayCategory(name),count,selected,()->chooseCategory(id,key,name));
            LinearLayout.LayoutParams lp=vertical
                ? new LinearLayout.LayoutParams(-1,dp(50))
                : new LinearLayout.LayoutParams(-2,dp(48));
            if(vertical)lp.bottomMargin=dp(6);else lp.rightMargin=dp(8);
            where.addView(b,lp);
        }
        if(vertical){
            Button filter=categoryChip("Filtrar categorias",-1,false,this::categoryDialog);
            where.addView(filter,0,new LinearLayout.LayoutParams(-1,dp(48)));
        }
    }
    /** Réplica Ao vivo/Filmes/Séries/Futebol: título+contagem, busca
     *  inline + organizar, categorias em sidebar (TV paisagem) ou
     *  chips (mobile), preview do canal ao lado da lista na TV e
     *  acima no mobile, grade de capas inteiras com foco visível e
     *  paginação fixa em fluxo (nada flutuando sobre o conteúdo). */
    private void renderPage(JSONObject d,boolean live){
        stopLivePages();liveCategoryCount=null;releaseEmbeddedPreview();liveMiniPlayer=null;liveMiniLogo=null;liveMiniStatus=null;liveMiniFavorite=null;
        mainArea.removeAllViews();gap(mainArea,8);
        String title=live?(tab.equals("sport")?"Futebol e esportes":"Ao vivo"):tab.equals("movie")?"Filmes":"Séries";
        int total=d.optInt("total",d.optInt("count",-1));
        liveIndexedCount=live?NativeLiveGroups.indexedCount(d):-1;if(liveIndexedCount>=0)total=liveIndexedCount;
        catalogTotal=d.optInt("catalog_total",category.isEmpty()?total:catalogTotal);
        data=NativeApi.family(NativeApi.array(d,"items"),session!=null&&session.parentalUnlocked());
        if(live){liveGroups=new NativeLiveGroups();liveGroups.add(data);data=liveGroups.items;}else{liveGroups=null;vodPager=new NativeVodPager(data,d.opt("next"),NativeVodGroups.supported(d));data=vodPager.items;}
        if(live)warmArt(data);
        else if(session!=null)scheduleGroupedRefresh(session,tab,category,categoryKey,query,sortOrder(tab),d);
        LinearLayout titleRow=linear(LinearLayout.HORIZONTAL);titleRow.setGravity(Gravity.CENTER_VERTICAL);
        titleRow.addView(text(title,tv?27:widthDp()<350?23:26,WHITE,true),new LinearLayout.LayoutParams(-2,-2));
        String countText=(!live&&d.optBoolean("vod_groups_pending"))?(catalogTotal>=0?NativeReplicaB.grouped(catalogTotal)+" itens":""):NativeReplicaB.countLabel(catalogTotal>=0?catalogTotal:total,live);
        if(!countText.isEmpty()){
            TextView countChip=text(countText,13,MUTED,false);
            countChip.setPadding(0,dp(3),0,dp(3));
            LinearLayout.LayoutParams ccp=new LinearLayout.LayoutParams(-2,-2);
            ccp.leftMargin=dp(10);titleRow.addView(countChip,ccp);
        }
        View titleSpacer=new View(this);
        titleRow.addView(titleSpacer,new LinearLayout.LayoutParams(0,1,1));
        titleClockView=tv?text(clockLabel(),15,MUTED,true):null;
        if(titleClockView!=null)titleRow.addView(titleClockView);
        if(tv||!live){mainArea.addView(titleRow);gap(mainArea,tv?8:14);}
        if(!live&&d.optBoolean("vod_groups_pending")){mainArea.addView(text("Organizando versões…",13,MUTED,false));gap(mainArea,8);}
        // Busca inline (campo + botão) e organizar, na mesma barra.
        LinearLayout bar=linear(LinearLayout.HORIZONTAL);bar.setGravity(Gravity.CENTER_VERTICAL);
        EditText searchField=new EditText(this);searchField.setSingleLine(true);
        searchField.setHint(NativeReplicaB.searchHint(tab));searchField.setText(query);
        searchField.setTextColor(WHITE);searchField.setHintTextColor(MUTED);
        searchField.setTextSize(tv?16:14);searchField.setPadding(dp(14),dp(8),dp(14),dp(8));
        searchField.setBackground(bg(BG,EDGE,14));
        searchField.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH);
        Runnable runSearch=()->{query=searchField.getText().toString().trim();
            after=0;pageStack.clear();load();};
        searchField.setOnEditorActionListener((v,action,event)->{
            if(action==android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH
                    ||action==android.view.inputmethod.EditorInfo.IME_ACTION_DONE){
                runSearch.run();return true;}return false;});
        bar.addView(searchField,new LinearLayout.LayoutParams(0,dp(50),1));
        Button searchButton=button("⌕ Buscar",!query.isEmpty(),runSearch);
        LinearLayout.LayoutParams sbp=new LinearLayout.LayoutParams(dp(tv?150:104),dp(50));
        sbp.leftMargin=dp(7);bar.addView(searchButton,sbp);
        if(!query.isEmpty()){
            Button clear=button("✕",false,()->{query="";after=0;pageStack.clear();load();});
            clear.setContentDescription("Limpar busca");
            LinearLayout.LayoutParams clp=new LinearLayout.LayoutParams(dp(52),dp(50));
            clp.leftMargin=dp(7);bar.addView(clear,clp);
        }
        String order=sortOrder(tab);
        Button sortButton=button("⇅ "+NativeParity.sortLabel(tab,session==null?"m3u":session.mode,order),
            !order.equals(NativeParity.defaultOrder(tab,session==null?"m3u":session.mode)),this::sortDialog);
        sortButton.setSingleLine(true);sortButton.setEllipsize(TextUtils.TruncateAt.END);
        sortButton.setContentDescription("Organizar: "
            +NativeParity.sortLabel(tab,session==null?"m3u":session.mode,order));
        LinearLayout.LayoutParams sortParams=new LinearLayout.LayoutParams(dp(tv?220:128),dp(50));
        sortParams.leftMargin=dp(7);bar.addView(sortButton,sortParams);
        if(tv){mainArea.addView(bar);gap(mainArea,8);}
        boolean sidebar=NativeReplicaB.useSidebar(tv,widthDp());
        LinearLayout body=linear(LinearLayout.HORIZONTAL);
        mainArea.addView(body,new LinearLayout.LayoutParams(-1,0,1));
        if(sidebar){
            LinearLayout.LayoutParams sp=new LinearLayout.LayoutParams(
                dp(NativeReplicaB.sidebarWidthDp(widthDp())),-1);
            sp.rightMargin=dp(10);body.addView(categorySidebar(),sp);
        }
        LinearLayout content=linear(LinearLayout.VERTICAL);
        body.addView(content,new LinearLayout.LayoutParams(0,-1,1));
        if(tv&&!sidebar){content.addView(categoryTrigger(total,live));gap(content,8);}
        if(!tv&&!live){
            content.addView(categoryTrigger(total,false),new LinearLayout.LayoutParams(-1,-2));gap(content,10);
            LinearLayout results=linear(LinearLayout.HORIZONTAL);results.setGravity(Gravity.CENTER_VERTICAL);
            LinearLayout copy=linear(LinearLayout.VERTICAL);
            TextView current=text(displayCategory(categoryName),15,WHITE,true);current.setMaxLines(2);current.setEllipsize(TextUtils.TruncateAt.END);copy.addView(current);
            String resultCount=d.optBoolean("vod_groups_pending")?(total>=0?NativeReplicaB.grouped(total)+" itens":""):NativeReplicaB.countLabel(total,false);
            if(!resultCount.isEmpty())copy.addView(text(resultCount,13,MUTED,false));
            if(!query.isEmpty()){TextView q=text("Busca: "+query,12,PURPLE,true);q.setMaxLines(1);q.setEllipsize(TextUtils.TruncateAt.END);copy.addView(q);}
            results.addView(copy,new LinearLayout.LayoutParams(0,-2,1));
            Button organize=button(NativeParity.sortLabel(tab,session==null?"m3u":session.mode,order),false,this::sortDialog);
            NativeWebIcon sortIcon=new NativeWebIcon("sort",PURPLE);sortIcon.setBounds(0,0,dp(16),dp(16));
            organize.setCompoundDrawables(sortIcon,null,null,null);organize.setCompoundDrawablePadding(dp(5));
            organize.setSingleLine(true);organize.setEllipsize(TextUtils.TruncateAt.END);
            organize.setContentDescription("Organizar: "+NativeParity.sortLabel(tab,session==null?"m3u":session.mode,order));
            results.addView(organize,new LinearLayout.LayoutParams(dp(widthDp()<350?98:112),dp(44)));
            ImageButton find=iconButton("search","Buscar nesta categoria",false,this::searchDialog);
            LinearLayout.LayoutParams fp=new LinearLayout.LayoutParams(dp(44),dp(44));fp.leftMargin=dp(6);results.addView(find,fp);content.addView(results);gap(content,10);
        }
        message=text(data.length()==0
            ? NativeReplicaB.emptyLabel(tab,query,categoryName):"",13,MUTED,false);
        if(data.length()==0){content.addView(message);gap(content,6);}
        boolean beside=live&&data.length()>0
            &&NativeReplicaB.previewBesideList(tv,widthDp());
        LinearLayout liveRow=linear(LinearLayout.HORIZONTAL);
        if(beside)content.addView(liveRow,new LinearLayout.LayoutParams(-1,0,1));
        else if(live&&data.length()>0){content.addView(livePreviewPane());gap(content,8);}
        if(live&&!tv){
            LinearLayout filters=linear(LinearLayout.HORIZONTAL);filters.setGravity(Gravity.CENTER_VERTICAL);
            filters.addView(categoryTrigger(total,true),new LinearLayout.LayoutParams(0,-2,1));
            ImageButton find=iconButton("search","Pesquisar canais",false,this::searchDialog);
            LinearLayout.LayoutParams fp=new LinearLayout.LayoutParams(dp(48),dp(48));fp.leftMargin=dp(6);filters.addView(find,fp);
            content.addView(filters);gap(content,6);
        }
        int contentWidthDp=widthDp()-2*contentPad()-(sidebar?NativeReplicaB.sidebarWidthDp(widthDp())+10:0)
            -(beside?NativeReplicaB.previewWidthDp(widthDp())+10:0);
        final int cols=live?1:NativeWebLayout.catalogColumns(tv?contentWidthDp:widthDp(),tv);
        final int cardGap=live?5:tv?8:widthDp()<=350?8:widthDp()>=650?13:11;
        grid=new NativePosterGrid(this,tv);grid.setVerticalScrollBarEnabled(false);grid.setHorizontalScrollBarEnabled(false);grid.setNumColumns(cols);
        grid.setHorizontalSpacing(dp(cardGap));grid.setVerticalSpacing(dp(cardGap));
        grid.setStretchMode(GridView.STRETCH_COLUMN_WIDTH);
        GradientDrawable ring=bg(0,WHITE,10);ring.setStroke(dp(tv?3:2),WHITE);grid.setSelector(ring);
        grid.setAdapter(new BaseAdapter(){
            public int getCount(){return data.length();}
            public Object getItem(int p){return data.optJSONObject(p);}
            public long getItemId(int p){return p;}
            @Override public boolean hasStableIds(){return true;}
            public View getView(int p,View old,ViewGroup parent){
                JSONObject i=data.optJSONObject(p);if(i==null)return text("",12,MUTED,false);
                int available=grid.getWidth()>0?grid.getWidth():dp(Math.max(200,contentWidthDp));
                LinearLayout cell=posterCard(i,(available-dp(cardGap)*(cols-1))/cols,live,p);
                cell.setOnClickListener(null);cell.setFocusableInTouchMode(false);
                cell.setFocusable(false);cell.setClickable(false);return cell;
            }});
        grid.setOnItemClickListener((p,v,i,id)->{JSONObject row=data.optJSONObject(i);if(row==null)return;
            if(live){if(row==livePreviewItem)play(row);else selectLivePreview(row);}else details(row);});
        grid.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onItemSelected(AdapterView<?> parent,View view,int position,long id){
                if(live){JSONObject row=data.optJSONObject(position);if(row!=null&&row!=livePreviewItem)selectLivePreview(row);}}
            public void onNothingSelected(AdapterView<?> parent){}});
        if(beside){
            liveRow.addView(grid,new LinearLayout.LayoutParams(0,-1,1));
            ScrollView previewScroll=hiddenScroll();
            previewScroll.setVerticalScrollBarEnabled(false);
            previewScroll.addView(livePreviewPane());
            LinearLayout.LayoutParams pp=new LinearLayout.LayoutParams(
                dp(NativeReplicaB.previewWidthDp(widthDp())),-1);
            pp.leftMargin=dp(10);liveRow.addView(previewScroll,pp);
        }else content.addView(grid,new LinearLayout.LayoutParams(-1,0,1));
        Object next=d.opt("next");boolean hasNext=next instanceof Number;
        if(!live&&vodPager!=null){
            vodStatus=text("",12,MUTED,false);vodStatus.setGravity(Gravity.CENTER);vodStatus.setVisibility(View.GONE);
            vodStatus.setPadding(dp(8),dp(4),dp(8),dp(4));content.addView(vodStatus,new LinearLayout.LayoutParams(-1,-2));
            final GridView target=grid;final NativeVodPager pager=vodPager;
            target.setOnScrollListener(new android.widget.AbsListView.OnScrollListener(){
                public void onScrollStateChanged(android.widget.AbsListView list,int state){}
                public void onScroll(android.widget.AbsListView list,int first,int visible,int totalItems){
                    if(vodPager==pager&&grid==target){
                        warmVodWindow(pager,first,visible);scheduleVisibleVodArtRefresh();
                        if(pager.shouldPrefetch(first,visible))requestNextVodPage(first+visible>=totalItems-Math.max(6,cols*3));
                    }
                }
            });
            // Keep up to three pages just ahead of the visible grid, not the full catalogue.
            target.post(()->{if(vodPager==pager&&grid==target){requestNextVodPage(false);scheduleVisibleVodArtRefresh();}});
        }
        if(live&&data.length()>0){
            int first=-1;for(int n=0;n<data.length();n++){JSONObject row=data.optJSONObject(n);if(row!=null&&NativeWebLayout.playableInitialLabel(row.optString("name"))){first=n;break;}}
            if(first>=0)selectLivePreview(data.optJSONObject(first));
            else if(liveMiniStatus!=null)liveMiniStatus.setText("Selecione um canal");
        }
        if(tv&&grid.getCount()>0){grid.setSelection(0);grid.requestFocus();}
        if(live){if(hasNext)continueLivePages(((Number)next).intValue());else updateLiveCount();}
    }
    private void warmVodWindow(NativeVodPager pager,int first,int visible){
        if(pager==null||visible<=0||!pager.shouldWarm(first,visible))return;
        int start=Math.max(0,first+visible),end=Math.min(pager.items.length(),start+Math.min(48,visible*2));
        JSONArray window=new JSONArray();for(int i=start;i<end;i++)window.put(pager.items.opt(i));
        warmArt(window);
    }
    private interface VodArtValidity {boolean valid();}
    private void cancelVodArtRefresh(boolean reset){
        if(vodArtRetry!=null){main.removeCallbacks(vodArtRetry);vodArtRetry=null;}
        if(vodArtTask!=null){vodArtTask.cancel(true);vodArtTask=null;}
        vodArtEpoch++;
        if(reset){vodArtAttempts=0;vodArtScope="";}
    }
    private void scheduleVisibleVodArtRefresh(){
        String family=tab;if(session==null||vodPager==null||grid==null||!family.matches("movie|series"))return;
        final NativeApi.Session owner=session;final NativeVodPager pager=vodPager;final GridView target=grid;
        final int cursor=pager.cursorForPosition(target.getFirstVisiblePosition());
        final String selected=category,key=categoryKey,search=query,order=sortOrder(family),scope=catalogScope();
        final String cacheKey=pageKey(family,selected,key,search,cursor,order),signature=NativeArtwork.identity(cacheKey);
        if(!signature.equals(vodArtScope)){cancelVodArtRefresh(true);vodArtScope=signature;}
        JSONObject response=pages.get(cacheKey);
        if(response==null||!response.optBoolean("artwork_refreshing")){if(vodArtRetry!=null||vodArtTask!=null)cancelVodArtRefresh(false);return;}
        if(!foreground||profilePickerVisible||collectionOpen||searchPanel!=null||vodArtRetry!=null||vodArtTask!=null||vodArtAttempts>=6)return;
        final int epoch=vodArtEpoch;
        VodArtValidity valid=()->foreground&&!isFinishing()&&!profilePickerVisible&&!collectionOpen&&searchPanel==null&&session==owner&&vodPager==pager&&grid==target
            &&scope.equals(catalogScope())&&family.equals(tab)&&selected.equals(category)&&key.equals(categoryKey)&&search.equals(query)&&order.equals(sortOrder(family))
            &&cursor==pager.cursorForPosition(target.getFirstVisiblePosition())&&epoch==vodArtEpoch;
        vodArtRetry=()->{
            vodArtRetry=null;if(!valid.valid())return;
            if(busy||(catalogTask!=null&&!catalogTask.isDone())||(vodTask!=null&&!vodTask.isDone())){scheduleVisibleVodArtRefresh();return;}
            vodArtAttempts++;
            vodArtTask=catalogIo.submit(()->{try{JSONObject fresh=fetchCatalog(owner,family,selected,key,search,cursor,order);
                main.post(()->{
                    if(!valid.valid())return;vodArtTask=null;
                    if(!pager.sameContract(fresh)){scheduleGroupedRefresh(owner,family,selected,key,search,order,fresh);return;}
                    boolean changed=pager.mergeArtwork(NativeApi.family(NativeApi.array(fresh,"items"),owner.parentalUnlocked()));
                    if(NativeApi.array(fresh,"items").length()>0){putPage(cacheKey,fresh);
                        if(cursor==0&&selected.isEmpty()&&search.isEmpty()&&order.equals(NativeParity.defaultOrder(family,owner.mode)))persistFirstPage(family,fresh);}
                    if(changed&&target.getAdapter() instanceof BaseAdapter)((BaseAdapter)target.getAdapter()).notifyDataSetChanged();
                    scheduleVisibleVodArtRefresh();
                });
            }catch(Exception error){main.post(()->{
                if(!valid.valid())return;vodArtTask=null;
                if(error instanceof NativeApi.ApiError&&(((NativeApi.ApiError)error).revisionConflict()||((NativeApi.ApiError)error).status==401||((NativeApi.ApiError)error).status==403)){recoverRevision();return;}
                scheduleVisibleVodArtRefresh();
            });}});
        };
        main.postDelayed(vodArtRetry,vodArtAttempts<3?4000:8000);
    }
    private void stopLivePages(){cancelVodArtRefresh(true);livePageEpoch++;if(livePagesTask!=null){livePagesTask.cancel(true);livePagesTask=null;}if(vodTask!=null){vodTask.cancel(true);vodTask=null;}vodPager=null;vodStatus=null;vodRetryAfter=0;}
    private void requestNextVodPage(boolean nearEnd){
        final NativeVodPager pager=vodPager;final NativeApi.Session s=session;final GridView target=grid;
        if(pager==null||s==null||target==null||isFinishing()||System.currentTimeMillis()<vodRetryAfter)return;
        final int cursor=pager.take();if(cursor<0)return;
        final String family=tab,selected=category,key=categoryKey,search=query,order=sortOrder(tab),pid=profile;final boolean unlocked=s.parentalUnlocked();
        final String cacheKey=pageKey(family,selected,key,search,cursor,order);final String scope=catalogScope();
        if(nearEnd&&vodStatus!=null){vodStatus.setText("Carregando mais títulos…");vodStatus.setOnClickListener(null);vodStatus.setVisibility(View.VISIBLE);}
        Done<JSONObject> append=page->{if(session!=s||!scope.equals(catalogScope())||vodPager!=pager||grid!=target||!family.equals(tab)||!selected.equals(category)||!key.equals(categoryKey)||!search.equals(query)||!pid.equals(profile)||!order.equals(sortOrder(tab))||s.parentalUnlocked()!=unlocked||isFinishing())return;
            if(!pager.sameContract(page)){
                // A deployment changed cursor semantics; restart from the
                // first authorized window instead of combining raw/grouped pages.
                pager.stop(cursor);pages.remove(cacheKey);after=0;
                refreshCatalog(s,family,selected,key,search,0,pageKey(family,selected,key,search,0,order),true,order);
                return;
            }
            putPage(cacheKey,page);scheduleGroupedRefresh(s,family,selected,key,search,order,page);JSONArray rows=NativeApi.family(NativeApi.array(page,"items"),unlocked);if(!pager.append(cursor,rows,page.opt("next")))return;
            if(vodStatus!=null)vodStatus.setVisibility(View.GONE);warmVodWindow(pager,target.getFirstVisiblePosition(),target.getChildCount());if(target.getAdapter() instanceof BaseAdapter)((BaseAdapter)target.getAdapter()).notifyDataSetChanged();
            main.post(()->{if(vodPager==pager&&grid==target&&pager.shouldPrefetch(target.getFirstVisiblePosition(),target.getChildCount()))requestNextVodPage(false);});};
        JSONObject cached=pages.get(cacheKey);if(cached!=null){main.post(()->append.done(cached));return;}
        vodTask=vodPageIo.submit(()->{try{JSONObject page=fetchCatalog(s,family,selected,key,search,cursor,order);main.post(()->append.done(page));}
        catch(Exception e){main.post(()->{if(session!=s||vodPager!=pager||grid!=target||isFinishing())return;pager.fail(cursor);vodRetryAfter=System.currentTimeMillis()+3500;if(e instanceof NativeApi.ApiError&&(((NativeApi.ApiError)e).revisionConflict()||((NativeApi.ApiError)e).status==401||((NativeApi.ApiError)e).status==403)){recoverRevision();return;}if(vodStatus!=null){vodStatus.setText("Mais títulos indisponíveis agora · Tentar novamente");vodStatus.setVisibility(View.VISIBLE);vodStatus.setOnClickListener(v->{vodRetryAfter=0;requestNextVodPage(true);});}});}});
    }
    private void updateLiveCount(){if(liveGroups==null)return;int n=NativeLiveGroups.displayCount(liveIndexedCount,liveGroups.items.length(),true);if(liveCategoryCount!=null)liveCategoryCount.setText(NativeReplicaB.grouped(n));if(category.isEmpty()&&query.isEmpty())catalogTotal=n;}
    /** Virtualized grid: show the first channels immediately and append every remaining cursor in background. */
    private void continueLivePages(int cursor){
        final int epoch=livePageEpoch;final NativeApi.Session s=session;final String family=tab,selected=category,key=categoryKey,q=query,order=sortOrder(tab),pid=profile;
        final boolean unlocked=s.parentalUnlocked();final GridView target=grid;final NativeLiveGroups groups=liveGroups;
        if(groups==null||!q.isEmpty())return;if(liveCategoryCount!=null){int known=NativeLiveGroups.displayCount(liveIndexedCount,groups.items.length(),false);liveCategoryCount.setText(known>=0?NativeReplicaB.grouped(known):"…");}
        livePagesTask=catalogIo.submit(()->{
            java.util.HashSet<Integer> visited=new java.util.HashSet<>();int next=cursor;
            while(!Thread.currentThread().isInterrupted()&&visited.add(next)){
                JSONObject page=null;for(int attempt=0;attempt<3;attempt++)try{page=api.live(s,selected,key,next,order);break;}catch(Exception failure){if(failure instanceof NativeApi.ApiError&&((NativeApi.ApiError)failure).revisionConflict()){main.post(()->{if(epoch==livePageEpoch&&session==s&&!isFinishing())recoverRevision();});return;}if(failure instanceof NativeApi.ApiError&&(((NativeApi.ApiError)failure).status==401||((NativeApi.ApiError)failure).status==403))break;try{Thread.sleep(800L*(attempt+1));}catch(InterruptedException stop){return;}}
                if(page==null){main.post(()->{if(epoch==livePageEpoch&&grid==target&&session==s&&!isFinishing()){Toast.makeText(this,"Alguns canais ainda não carregaram. Reabra a categoria para tentar novamente.",Toast.LENGTH_LONG).show();}});return;}
                final JSONArray rows=NativeApi.family(NativeApi.array(page,"items"),unlocked);final int indexed=NativeLiveGroups.indexedCount(page);final Object following=page.opt("next");
                final boolean finished=!(following instanceof Number)||visited.contains(following instanceof Number?((Number)following).intValue():-1);
                main.post(()->{if(epoch!=livePageEpoch||grid!=target||session!=s||!family.equals(tab)||!selected.equals(category)||!key.equals(categoryKey)||!pid.equals(profile)||s.parentalUnlocked()!=unlocked||isFinishing())return;
                    groups.add(rows);if(indexed>=0)liveIndexedCount=indexed;warmArt(rows);if(!finished&&liveCategoryCount!=null){int known=NativeLiveGroups.displayCount(liveIndexedCount,groups.items.length(),false);liveCategoryCount.setText(known>=0?NativeReplicaB.grouped(known):"…");}if(target.getAdapter() instanceof BaseAdapter)((BaseAdapter)target.getAdapter()).notifyDataSetChanged();if(finished)updateLiveCount();});
                if(finished)return;next=((Number)following).intValue();
            }
        });
    }
    /** Preview do canal (réplica): selo AO VIVO + categoria, logo
     *  inteira em caixa própria, título uma vez, EPG AGORA/A seguir em
     *  linhas separadas com barra de progresso e Assistir/Programação
     *  em linha própria — nenhum botão sobre título ou arte. EPG é
     *  100% da lista; sem EPG, texto honesto, nada inventado. */
    private View livePreviewPane(){
        LinearLayout pane=linear(LinearLayout.VERTICAL);
        pane.setBackgroundColor(BG);
        android.widget.FrameLayout stage=new android.widget.FrameLayout(this);
        stage.setBackground(bg(0xff10101a,0xff382c48,12));stage.setClipToOutline(true);
        int stageWidth=tv?NativeReplicaB.previewWidthDp(widthDp())-12:widthDp()-2*contentPad();
        int previewHeight=NativeWebLayout.liveStageHeight(stageWidth,getResources().getConfiguration().screenHeightDp,tv);
        liveMiniPlayer=new androidx.media3.ui.PlayerView(this);liveMiniPlayer.setUseController(false);
        liveMiniPlayer.setResizeMode(androidx.media3.ui.AspectRatioFrameLayout.RESIZE_MODE_FIT);
        liveMiniPlayer.setFocusable(false);stage.addView(liveMiniPlayer,new android.widget.FrameLayout.LayoutParams(-1,-1));
        liveMiniLogo=new ImageView(this);liveMiniLogo.setScaleType(ImageView.ScaleType.FIT_CENTER);
        liveMiniLogo.setBackgroundColor(0xff10101a);liveMiniLogo.setPadding(dp(22),dp(22),dp(22),dp(22));
        stage.addView(liveMiniLogo,new android.widget.FrameLayout.LayoutParams(-1,-1));
        liveMiniStatus=text("Selecionando canal…",12,MUTED,true);liveMiniStatus.setGravity(Gravity.CENTER);
        liveMiniStatus.setBackground(bg(0xb010101a,0,9));liveMiniStatus.setPadding(dp(10),dp(7),dp(10),dp(7));
        android.widget.FrameLayout.LayoutParams statusP=new android.widget.FrameLayout.LayoutParams(-2,-2,Gravity.CENTER);
        stage.addView(liveMiniStatus,statusP);
        TextView liveBadge=text("AO VIVO",11,WHITE,true);liveBadge.setPadding(dp(7),dp(5),dp(7),dp(5));liveBadge.setBackground(bg(0xffe5324f,0,6));
        android.widget.FrameLayout.LayoutParams bp=new android.widget.FrameLayout.LayoutParams(-2,-2,Gravity.TOP|Gravity.END);bp.setMargins(dp(8),dp(8),dp(8),dp(8));stage.addView(liveBadge,bp);
        ImageButton expand=iconButton("expand","Abrir canal em tela cheia",true,()->{if(livePreviewItem!=null)play(livePreviewItem);});
        expand.setPadding(dp(12),dp(12),dp(12),dp(12));android.widget.FrameLayout.LayoutParams ep=new android.widget.FrameLayout.LayoutParams(dp(54),dp(48),Gravity.BOTTOM|Gravity.END);ep.setMargins(dp(8),dp(8),dp(8),dp(8));stage.addView(expand,ep);
        stage.setOnClickListener(v->{if(livePreviewItem!=null)play(livePreviewItem);});pane.addView(stage,new LinearLayout.LayoutParams(-1,dp(previewHeight)));gap(pane,8);

        LinearLayout facts=linear(LinearLayout.VERTICAL);facts.setBackground(bg(0xff15111e,0xff352845,13));facts.setPadding(dp(10),dp(8),dp(10),dp(8));
        LinearLayout identity=linear(LinearLayout.HORIZONTAL);identity.setGravity(Gravity.CENTER_VERTICAL);
        livePreviewArt=new ImageView(this);livePreviewArt.setScaleType(ImageView.ScaleType.FIT_CENTER);
        livePreviewArt.setBackground(bg(0xff211a30,0,7));identity.addView(livePreviewArt,new LinearLayout.LayoutParams(dp(44),dp(34)));
        LinearLayout copy=linear(LinearLayout.VERTICAL);
        livePreviewTitle=text("",tv?20:15,WHITE,true);livePreviewTitle.setMaxLines(1);livePreviewTitle.setEllipsize(TextUtils.TruncateAt.END);copy.addView(livePreviewTitle);
        livePreviewCategory=text("",11,MUTED,false);livePreviewCategory.setMaxLines(1);livePreviewCategory.setEllipsize(TextUtils.TruncateAt.END);copy.addView(livePreviewCategory);
        LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(0,-2,1);cp.leftMargin=dp(9);identity.addView(copy,cp);
        liveMiniFavorite=iconButton("star","Favoritar canal atual",false,()->{
            if(livePreviewItem!=null)toggleFavorite(livePreviewItem,()->{paintLiveFavorite();if(grid!=null)grid.invalidateViews();});});
        identity.addView(liveMiniFavorite,new LinearLayout.LayoutParams(dp(44),dp(44)));facts.addView(identity);
        livePreviewGuide=text("Consultando programação…",tv?15:13,WHITE,false);
        livePreviewGuide.setMaxLines(1);livePreviewGuide.setEllipsize(TextUtils.TruncateAt.END);facts.addView(livePreviewGuide);gap(facts,3);
        livePreviewBar=new android.widget.ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        livePreviewBar.setMax(1000);livePreviewBar.setProgress(0);livePreviewBar.setProgressTintList(android.content.res.ColorStateList.valueOf(PURPLE));
        facts.addView(livePreviewBar,new LinearLayout.LayoutParams(-1,dp(4)));gap(facts,3);
        livePreviewNext=text("",12,MUTED,false);livePreviewNext.setSingleLine(true);livePreviewNext.setEllipsize(TextUtils.TruncateAt.END);facts.addView(livePreviewNext);
        // EPG is the actionable guide, not a second oversized button.
        View.OnClickListener guideTap=v->liveGuideDialog();
        livePreviewGuide.setMinHeight(dp(32));livePreviewGuide.setGravity(Gravity.CENTER_VERTICAL);livePreviewGuide.setFocusable(true);livePreviewGuide.setClickable(true);livePreviewGuide.setContentDescription("Abrir guia de programação completa");livePreviewGuide.setOnClickListener(guideTap);
        livePreviewBar.setOnClickListener(guideTap);livePreviewNext.setOnClickListener(guideTap);
        livePreviewGuide.setBackground(cardBg());pane.addView(facts);return pane;
    }
    private void paintLiveFavorite(){
        if(liveMiniFavorite==null||livePreviewItem==null)return;
        boolean on=isFavorite(livePreviewItem);
        liveMiniFavorite.setImageDrawable(new NativeWebIcon(on?"star_on":"star",on?0xffe2adff:WHITE));
        liveMiniFavorite.setContentDescription(on?"Remover dos favoritos":"Favoritar canal atual");
    }
    private void releaseEmbeddedPreview(){
        if(resumePreviewTask!=null){main.removeCallbacks(resumePreviewTask);resumePreviewTask=null;}
        previewGrant=null;previewGrantSession=null;previewGrantRef=null;previewGrantProfile=null;previewRequestedOutput=null;
        previewEpoch++;if(previewTask!=null){previewTask.cancel(true);previewTask=null;}
        if(previewStart!=null){main.removeCallbacks(previewStart);previewStart=null;}
        embeddedLive.close();
        if(previewPresence!=null){previewPresence.close();previewPresence=null;}
        if(liveMiniLogo!=null)liveMiniLogo.setVisibility(View.VISIBLE);
    }
    private void startEmbeddedPreview(JSONObject item){
        releaseEmbeddedPreview();
        if(item==null||session==null||liveMiniPlayer==null||!foreground||(previewTestTransport!=null&&!NativeEmbeddedLive.hasTestSource()))return;
        if(NativeLiveSession.presentationActive()||playing!=null){if(liveMiniStatus!=null){liveMiniStatus.setText("Reprodução em outra janela");liveMiniStatus.setVisibility(View.VISIBLE);}return;}
        if(android.os.SystemClock.elapsedRealtime()<liveRetryNotBefore){if(liveMiniStatus!=null){liveMiniStatus.setText("Aguarde o limite temporário da fonte");liveMiniStatus.setVisibility(View.VISIBLE);}return;}
        final NativeApi.Session s=session;final androidx.media3.ui.PlayerView target=liveMiniPlayer;
        final String pid=profile;final JSONObject source=NativeLiveGroups.source(item);final String ref=NativeLiveGroups.identity(source);
        final int epoch=previewEpoch;
        if(liveMiniStatus!=null){liveMiniStatus.setText("Carregando…");liveMiniStatus.setVisibility(View.VISIBLE);}
        previewStart=()->{
            if(epoch!=previewEpoch||session!=s||!foreground||NativeLiveSession.presentationActive()||playing!=null)return;
            previewTask=previewIo.submit(()->{
                try{
                    String requested=preferredLiveFormat(s,item);NativeApi.LiveGrant grant=api.authorizeInitial(s,source,requested);String url=grant.url;
                    String formatHint="auto".equals(grant.output)?item.optString("media_format",""):grant.output;
                    main.post(()->{if(epoch!=previewEpoch||session!=s||!foreground||target!=liveMiniPlayer||isFinishing()||!pid.equals(profile)||NativeLiveSession.presentationActive()||playing!=null)return;
                        previewGrantSession=s;previewGrant=grant;previewGrantRef=ref;previewGrantProfile=pid;previewRequestedOutput=requested;
                        embeddedLive.open(this,target,url,formatHint,playbackPrefs(),(status,playing)->{
                            if(epoch!=previewEpoch||target!=liveMiniPlayer)return;
                            if(liveMiniLogo!=null)liveMiniLogo.setVisibility(playing?View.GONE:View.VISIBLE);
                            if(liveMiniStatus!=null){liveMiniStatus.setText(status);liveMiniStatus.setVisibility(status.isEmpty()?View.GONE:View.VISIBLE);}
                            if(playing){
                                recordRecentLive(item);
                                if(previewPresence==null)previewPresence=NativePlayerPresence.create(api,s,isTv(),BuildConfig.VERSION_NAME,profile);
                                previewPresence.observe(NativePlayerPresence.Surface.PREVIEW,item,"playing",-1,-1);
                            }else if(previewPresence!=null){
                                if(status.startsWith("Carregando"))previewPresence.observe(NativePlayerPresence.Surface.PREVIEW,item,"buffering",-1,-1);
                                else {previewPresence.close();previewPresence=null;}
                            }
                        });});
                }catch(Exception error){main.post(()->{if(epoch==previewEpoch&&liveMiniStatus!=null){
                    liveMiniStatus.setText("Prévia indisponível · toque para assistir");liveMiniStatus.setVisibility(View.VISIBLE);}});}
            });
        };main.postDelayed(previewStart,280);
    }
    /** Programação por datas (réplica): chips Hoje/Amanhã/data real
     *  dos dias que a lista realmente retornou (days[] ou agrupamento
     *  das linhas por dia) e, abaixo, as linhas do dia escolhido com
     *  horário, título, selo AGORA e progresso. Dia vazio não aparece
     *  e nenhum programa é inventado. Retorna false sem programação. */
    private boolean addGuideSections(LinearLayout box,JSONArray rows,JSONArray days){
        long now=System.currentTimeMillis()/1000;
        int zone=java.util.TimeZone.getDefault().getOffset(now*1000)/1000;
        java.util.Locale pt=java.util.Locale.forLanguageTag("pt-BR");
        java.text.DateFormat clock=new java.text.SimpleDateFormat("HH:mm",pt);
        java.util.TreeMap<Integer,JSONArray> byDay=new java.util.TreeMap<>();
        java.util.Map<Integer,String> dates=new java.util.HashMap<>();
        if(days!=null)for(int i=0;i<days.length();i++){JSONObject day=days.optJSONObject(i);
            if(day==null)continue;
            int offset=day.optInt("offset",-1);
            JSONArray programs=day.optJSONArray("programs");
            if(offset<0||offset>7||programs==null||programs.length()==0)continue;
            byDay.put(offset,programs);dates.put(offset,day.optString("date"));}
        if(byDay.isEmpty()&&rows!=null){
            for(int n=0;n<rows.length();n++){JSONObject row=rows.optJSONObject(n);if(row==null)continue;
                long start=row.optLong("start",0),end=row.optLong("end",0);
                if(row.optString("title").trim().isEmpty()||end<=now)continue;
                int offset=NativeParity.epgDayOffset(Math.max(start,now),now,zone);
                if(offset<0)continue;
                JSONArray list=byDay.get(offset);
                if(list==null){list=new JSONArray();byDay.put(offset,list);}
                list.put(row);}}
        // Remove dias cujos programas já terminaram todos.
        java.util.List<Integer> emptyDays=new java.util.ArrayList<>();
        for(java.util.Map.Entry<Integer,JSONArray> e:byDay.entrySet()){
            boolean any=false;JSONArray programs=e.getValue();
            for(int n=0;n<programs.length();n++){JSONObject row=programs.optJSONObject(n);
                if(row!=null&&!row.optString("title").trim().isEmpty()
                        &&row.optLong("end",0)>now){any=true;break;}}
            if(!any)emptyDays.add(e.getKey());}
        for(Integer offset:emptyDays)byDay.remove(offset);
        if(byDay.isEmpty())return false;
        HorizontalScrollView chipsScroll=hiddenRail();
        chipsScroll.setHorizontalScrollBarEnabled(false);chipsScroll.setClipChildren(true);
        LinearLayout chips=linear(LinearLayout.HORIZONTAL);chipsScroll.addView(chips);
        box.addView(chipsScroll);gap(box,10);
        LinearLayout dayBox=linear(LinearLayout.VERTICAL);box.addView(dayBox);
        java.util.List<Button> chipButtons=new java.util.ArrayList<>();
        IntAction renderDay=offset->{
            dayBox.removeAllViews();
            JSONArray programs=byDay.get(offset);if(programs==null)return;
            for(int n=0;n<programs.length();n++){JSONObject row=programs.optJSONObject(n);
                if(row==null)continue;
                long start=row.optLong("start",0),end=row.optLong("end",0);
                String title=row.optString("title").trim();
                if(title.isEmpty()||end<=now)continue;
                boolean onAir=start<=now&&end>now;
                LinearLayout line=linear(LinearLayout.HORIZONTAL);
                line.setGravity(Gravity.CENTER_VERTICAL);
                line.setBackground(onAir?bg(0xff2a1c47,0xff6b4fae,12):bg(BG,EDGE,12));
                padding(line,10);
                TextView time=text(start>0?clock.format(new java.util.Date(start*1000)):"--:--",
                    14,onAir?PURPLE:MUTED,true);
                time.setIncludeFontPadding(false);
                line.addView(time,new LinearLayout.LayoutParams(dp(58),-2));
                LinearLayout copy=linear(LinearLayout.VERTICAL);
                LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(0,-2,1);
                cp.leftMargin=dp(8);
                TextView name=text(title,15,WHITE,onAir);
                name.setMaxLines(2);name.setEllipsize(TextUtils.TruncateAt.END);
                copy.addView(name);
                if(end>start){
                    String range=clock.format(new java.util.Date(start*1000))+"–"
                        +clock.format(new java.util.Date(end*1000));
                    copy.addView(text(range,12,MUTED,false));
                }
                if(onAir){
                    gap(copy,5);
                    android.widget.ProgressBar bar=new android.widget.ProgressBar(
                        this,null,android.R.attr.progressBarStyleHorizontal);
                    bar.setMax(1000);
                    bar.setProgress((int)Math.round(
                        NativeParity.epgProgress(start,end,now)*1000));
                    bar.setProgressTintList(
                        android.content.res.ColorStateList.valueOf(PURPLE));
                    copy.addView(bar,new LinearLayout.LayoutParams(-1,dp(5)));
                }
                line.addView(copy,cp);
                if(onAir){
                    TextView badge=text("AGORA",11,WHITE,true);
                    badge.setPadding(dp(8),dp(4),dp(8),dp(4));
                    badge.setBackground(bg(0xff6338a7,0,12));
                    LinearLayout.LayoutParams bp=new LinearLayout.LayoutParams(-2,-2);
                    bp.leftMargin=dp(8);line.addView(badge,bp);
                }
                dayBox.addView(line,new LinearLayout.LayoutParams(-1,-2));gap(dayBox,7);
            }
        };
        boolean first=true;
        for(Integer offset:byDay.keySet()){
            final int dayOffset=offset;
            String formatted="";
            String date=dates.get(offset);
            if(date!=null&&!date.isEmpty()){
                try{java.util.Date parsed=new java.text.SimpleDateFormat("yyyy-MM-dd",pt).parse(date);
                    formatted=new java.text.SimpleDateFormat("EEE, dd/MM",pt).format(parsed);
                }catch(Exception ignored){formatted=date;}}
            else formatted=new java.text.SimpleDateFormat("EEE, dd/MM",pt)
                .format(new java.util.Date((now+offset*86400L)*1000));
            Button chip=button(NativeReplicaB.guideDayChip(offset,formatted),first,()->{
                for(Button other:chipButtons)other.setBackground(selectable(false));
                chipButtons.get(new java.util.ArrayList<>(byDay.keySet()).indexOf(dayOffset))
                    .setBackground(selectable(true));
                renderDay.run(dayOffset);});
            chipButtons.add(chip);
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-2,dp(48));
            lp.rightMargin=dp(8);chips.addView(chip,lp);first=false;
        }
        renderDay.run(byDay.firstKey());
        return true;
    }
    private void liveGuideDialog(){
        if(livePreviewItem==null)return;
        final JSONObject requestedChannel=livePreviewItem;
        LinearLayout box=linear(LinearLayout.VERTICAL);padding(box,16);
        box.setBackground(bg(PANEL,EDGE,20));
        LinearLayout head=linear(LinearLayout.HORIZONTAL);head.setGravity(Gravity.CENTER_VERTICAL);
        ImageView logo=new ImageView(this);logo.setScaleType(ImageView.ScaleType.FIT_CENTER);
        logo.setBackground(bg(0xff20182f,0,10));logo.setClipToOutline(true);
        showArt(logo,livePreviewItem,false,null);
        head.addView(logo,new LinearLayout.LayoutParams(dp(tv?92:68),dp(tv?58:44)));
        LinearLayout headCopy=linear(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams hcp=new LinearLayout.LayoutParams(0,-2,1);hcp.leftMargin=dp(12);
        TextView channel=text(NativeLiveGroups.name(livePreviewItem),20,WHITE,true);
        channel.setMaxLines(1);channel.setEllipsize(TextUtils.TruncateAt.END);
        headCopy.addView(channel);
        headCopy.addView(text("Programação da lista · dias disponíveis no EPG",12,MUTED,false));
        head.addView(headCopy,hcp);box.addView(head);gap(box,12);
        LinearLayout guideBox=linear(LinearLayout.VERTICAL);box.addView(guideBox);
        Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        Runnable fill=()->{if(livePreviewItem!=requestedChannel)return;guideBox.removeAllViews();if(liveGuideLoading)guideBox.addView(text("Consultando programação…",14,MUTED,false));else if(!addGuideSections(guideBox,liveGuideRows,liveGuideDays))guideBox.addView(text("A lista não disponibilizou programação para este canal.",14,MUTED,false));};
        fill.run();liveGuideUpdate=fill;dialog.setOnDismissListener(v->{if(liveGuideUpdate==fill)liveGuideUpdate=null;});
        gap(box,12);Button back=button("Voltar",false,dialog::dismiss);box.addView(back,new LinearLayout.LayoutParams(-1,dp(48)));
        ScrollView scroll=hiddenScroll();scroll.addView(box);
        dialog.setContentView(scroll);dialog.show();
        if(dialog.getWindow()!=null){
            dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
            dialog.getWindow().setLayout(
                Math.min(getResources().getDisplayMetrics().widthPixels-dp(28),dp(tv?720:560)),
                Math.min(getResources().getDisplayMetrics().heightPixels-dp(48),dp(760)));}
        if(tv)back.requestFocus();
    }
    private void selectLivePreview(JSONObject item){
        if(item==null||session==null)return;livePreviewItem=item;liveGuideLoading=true;liveGuideUpdate=null;liveGuideRows=new JSONArray();liveGuideDays=new JSONArray();
        if(livePreviewTitle!=null)livePreviewTitle.setText(NativeLiveGroups.name(item));
        if(livePreviewCategory!=null){
            String secondary=NativeParity.liveSecondaryLabel(item.optString("name",""),
                item.optString("category_name",item.optString("group","")));
            livePreviewCategory.setText(secondary);
            livePreviewCategory.setVisibility(secondary.isEmpty()?View.GONE:View.VISIBLE);
        }
        if(livePreviewArt!=null)showArt(livePreviewArt,item,false,null);
        if(liveMiniLogo!=null)showArt(liveMiniLogo,item,false,null);paintLiveFavorite();startEmbeddedPreview(item);
        if(livePreviewGuide!=null)livePreviewGuide.setText("Consultando programação…");
        if(livePreviewNext!=null)livePreviewNext.setText("");
        if(livePreviewBar!=null)livePreviewBar.setProgress(0);
        if(grid!=null)grid.invalidateViews();
        final NativeApi.Session s=session;
        if(guideTask!=null)guideTask.cancel(true);
        guideTask=guideIo.submit(()->{
            try{
                JSONObject schedule=entryCache.get(s,item,"epg",300000);if(schedule==null){schedule=api.epgSchedule(s,item);entryCache.put(s,item,"epg",schedule);}
                JSONArray rows=NativeApi.array(schedule,"items","epg","programs");
                JSONArray days=NativeApi.array(schedule,"days");
                long now=System.currentTimeMillis()/1000;
                long[] starts=new long[rows.length()],ends=new long[rows.length()];
                for(int n=0;n<rows.length();n++){JSONObject r=rows.optJSONObject(n);
                    starts[n]=r==null?0:r.optLong("start",0);ends[n]=r==null?0:r.optLong("end",0);}
                int nowIndex=NativeParity.epgNowIndex(starts,ends,now);
                java.text.DateFormat clock=new java.text.SimpleDateFormat("HH:mm",java.util.Locale.forLanguageTag("pt-BR"));
                String shown="",nextShown="";double fraction=0;
                if(nowIndex>=0){
                    JSONObject cur=rows.optJSONObject(nowIndex);
                    shown=NativeReplicaB.epgNowLabel(cur.optString("title"),
                        starts[nowIndex]>0?clock.format(new java.util.Date(starts[nowIndex]*1000)):"",
                        ends[nowIndex]>0?clock.format(new java.util.Date(ends[nowIndex]*1000)):"");
                    fraction=NativeParity.epgProgress(starts[nowIndex],ends[nowIndex],now);
                    JSONObject nextRow=nowIndex+1<rows.length()?rows.optJSONObject(nowIndex+1):null;
                    if(nextRow!=null){
                        long nextStart=nextRow.optLong("start",0);
                        nextShown=NativeReplicaB.epgNextLabel(nextRow.optString("title"),
                            nextStart>0?clock.format(new java.util.Date(nextStart*1000)):"");
                    }
                }
                final String shownFinal=shown.isEmpty()
                    ?"A lista não disponibilizou programação para este canal.":shown;
                final String nextFinal=nextShown;
                final int progress=(int)Math.round(fraction*1000);
                main.post(()->{if(livePreviewItem==item&&livePreviewGuide!=null&&!isFinishing()){
                    liveGuideRows=rows;liveGuideDays=days;liveGuideLoading=false;if(liveGuideUpdate!=null)liveGuideUpdate.run();
                    livePreviewGuide.setText(shownFinal);
                    if(livePreviewNext!=null)livePreviewNext.setText(nextFinal);
                    if(livePreviewBar!=null)livePreviewBar.setProgress(progress);}});
            }catch(Exception e){
                main.post(()->{if(livePreviewItem==item&&livePreviewGuide!=null){liveGuideLoading=false;if(liveGuideUpdate!=null)liveGuideUpdate.run();livePreviewGuide.setText("Programação indisponível no momento.");}});
            }
        });
    }
    /** Organizar: only orders the backend accepts for this family/mode
     *  (verified in server code). Ao vivo M3U has no order parameter;
     *  Ao vivo Xtream A–Z/Z–A works inside a selected category, so
     *  choosing it from "Todos" asks for the category first instead of
     *  sending a request the backend would reject. */
    private void sortDialog(){
        if(session==null)return;
        final String family=tab,mode=session.mode;
        String[][] options=NativeParity.sortOptions(family,mode);
        String current=sortOrder(family);
        Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout box=linear(LinearLayout.VERTICAL);
        box.setPadding(dp(18),dp(18),dp(18),dp(18));box.setBackground(bg(PANEL,EDGE,18));
        box.addView(text("Organizar "+tabLabel(family),22,WHITE,true));gap(box,6);
        String note;
        if(options.length==1)note="Nesta lista, o Ao vivo segue a ordem da lista enviada no painel.";
        else if(("live".equals(family)||"sport".equals(family))&&"xtream".equals(mode))
            note=!query.isEmpty()
                ?"A busca mantém a relevância; a ordem vale ao navegar sem busca, dentro da categoria."
                :"A–Z e Z–A organizam os canais dentro da categoria selecionada.";
        else if(!query.isEmpty())note="A ordem vale também para os resultados da busca atual.";
        else note="A ordem é aplicada pelo servidor em todo o catálogo.";
        TextView noteView=text(note,13,MUTED,false);noteView.setLineSpacing(0,1.25f);
        box.addView(noteView);gap(box,12);
        for(String[] option:options){
            final String value=option[0];
            boolean selected=value.equals(current);
            Button choice=button(option[1]+(selected?"  ✓":""),selected,()->{
                dialog.dismiss();
                if(value.equals(sortOrder(family)))return;
                if(("live".equals(family))&&"xtream".equals(mode)
                        &&!"provider".equals(value)&&category.isEmpty()){
                    pendingSortOrder=value;
                    Toast.makeText(this,"Escolha a categoria para organizar de "+option[1],
                        Toast.LENGTH_LONG).show();
                    categoryDialog();return;}
                sortOrders.put(family,value);after=0;pageStack.clear();load();});
            choice.setGravity(Gravity.CENTER_VERTICAL|Gravity.START);
            box.addView(choice,new LinearLayout.LayoutParams(-1,dp(52)));gap(box,8);
            if(tv&&selected)choice.requestFocus();
        }
        box.addView(button("Voltar",false,dialog::dismiss),
            new LinearLayout.LayoutParams(-1,dp(50)));
        dialog.setContentView(box);dialog.show();
        if(dialog.getWindow()!=null){
            dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
            dialog.getWindow().setLayout(
                Math.min(getResources().getDisplayMetrics().widthPixels-dp(28),dp(520)),-2);}
    }
    private void categoryDialog(){
        final JSONArray all=pickerCategories();final Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout sheet=linear(LinearLayout.VERTICAL);sheet.setPadding(dp(15),dp(9),dp(15),dp(12));sheet.setBackground(bg(NativeWebLayout.SHEET,0xff413254,24));
        View handle=new View(this);handle.setBackground(bg(0xff675971,0,3));
        LinearLayout.LayoutParams hp=new LinearLayout.LayoutParams(dp(44),dp(4));hp.gravity=Gravity.CENTER_HORIZONTAL;sheet.addView(handle,hp);gap(sheet,9);
        LinearLayout header=linear(LinearLayout.HORIZONTAL);header.setGravity(Gravity.CENTER_VERTICAL);
        String heading="sport".equals(tab)?"Categorias de esportes":"live".equals(tab)?"Categoria do Ao vivo":"Categorias";
        TextView title=text(heading,21,WHITE,true);title.setMaxLines(2);
        header.addView(title,new LinearLayout.LayoutParams(0,-2,1));
        TextView count=text("",12,MUTED,false);header.addView(count);
        ImageButton close=iconButton("close","Fechar categorias",false,dialog::dismiss);
        LinearLayout.LayoutParams closeP=new LinearLayout.LayoutParams(dp(44),dp(44));closeP.leftMargin=dp(8);header.addView(close,closeP);sheet.addView(header);gap(sheet,8);
        EditText search=new EditText(this);search.setSingleLine(true);search.setHint("Filtrar categorias");search.setTextColor(WHITE);search.setHintTextColor(MUTED);search.setTextSize(16);
        search.setPadding(dp(12),dp(8),dp(12),dp(8));search.setBackground(bg(BG,EDGE,10));sheet.addView(search,new LinearLayout.LayoutParams(-1,dp(48)));gap(sheet,8);
        ListView list=new ListView(this);list.setDivider(null);list.setDividerHeight(dp(5));list.setVerticalScrollBarEnabled(false);list.setClipToPadding(false);list.setPadding(dp(2),0,dp(2),dp(5));
        sheet.addView(list,new LinearLayout.LayoutParams(-1,0,1));
        java.util.List<JSONObject> visible=new java.util.ArrayList<>();
        BaseAdapter adapter=new BaseAdapter(){
            public int getCount(){return visible.size();}
            public Object getItem(int p){return visible.get(p);}
            public long getItemId(int p){return p;}
            public View getView(int p,View old,ViewGroup parent){
                JSONObject row=visible.get(p);String id=NativeApi.categoryId(row),key=row.optString("cat_key");
                String name=displayCategory(NativeApi.categoryName(row));int n=row.optInt("count",row.optInt("total",-1));
                boolean selected=id.equals(category)&&key.equals(categoryKey);
                LinearLayout line=linear(LinearLayout.HORIZONTAL);line.setGravity(Gravity.CENTER_VERTICAL);
                line.setMinimumHeight(dp(52));line.setPadding(dp(11),dp(9),dp(11),dp(9));
                line.setBackground(bg(selected?0xff382451:0xff1d1828,selected?0xffa879e2:0xff352b43,11));
                TextView textLabel=text(name,14,WHITE,true);textLabel.setMaxLines(3);textLabel.setEllipsize(TextUtils.TruncateAt.END);
                line.addView(textLabel,new LinearLayout.LayoutParams(0,-2,1));
                if(n>=0){TextView number=text(NativeReplicaB.grouped(n),12,MUTED,true);number.setPadding(dp(7),dp(4),dp(7),dp(4));number.setBackground(bg(selected?0xff68429a:0xff30233f,0,6));line.addView(number);}
                ImageView check=glyph(selected?"check":"circle",selected?0xff160b24:0xff857398);
                if(selected)check.setBackground(bg(0xffaa7be3,0,99));check.setPadding(dp(2),dp(2),dp(2),dp(2));
                LinearLayout.LayoutParams checkP=new LinearLayout.LayoutParams(dp(19),dp(19));checkP.leftMargin=dp(8);line.addView(check,checkP);
                line.setContentDescription(name+(n>=0?", "+NativeReplicaB.grouped(n):"")+(selected?", selecionada":""));return line;
            }
        };
        list.setAdapter(adapter);list.setSelector(bg(0x00000000,WHITE,11));list.setDrawSelectorOnTop(tv);
        Runnable rebuild=()->{
            visible.clear();String q=search.getText().toString().trim().toLowerCase(java.util.Locale.ROOT);int active=-1;
            for(int n=0;n<all.length();n++){JSONObject row=all.optJSONObject(n);if(row==null)continue;
                String name=NativeApi.categoryName(row);if(!q.isEmpty()&&!name.toLowerCase(java.util.Locale.ROOT).contains(q)&&!displayCategory(name).toLowerCase(java.util.Locale.ROOT).contains(q))continue;
                if(NativeApi.categoryId(row).equals(category)&&row.optString("cat_key").equals(categoryKey))active=visible.size();
                visible.add(row);}
            count.setText(NativeReplicaB.grouped(visible.size())+" categorias");adapter.notifyDataSetChanged();
            if(tv&&active>=0)list.setSelection(active);
        };
        search.addTextChangedListener(new android.text.TextWatcher(){public void beforeTextChanged(CharSequence a,int b,int c,int d){}public void onTextChanged(CharSequence a,int b,int before,int count){rebuild.run();}public void afterTextChanged(android.text.Editable e){}});
        list.setOnItemClickListener((parent,view,p,id)->{JSONObject row=visible.get(p);String name=NativeApi.categoryName(row);String ident=NativeApi.categoryId(row);
            if(!pendingSortOrder.isEmpty()){if(!ident.isEmpty())sortOrders.put(tab,pendingSortOrder);pendingSortOrder="";}
            dialog.dismiss();chooseCategory(ident,row.optString("cat_key"),name);});
        rebuild.run();dialog.setOnDismissListener(d->pendingSortOrder="");
        dialog.setContentView(sheet);Window win=dialog.getWindow();
        if(win!=null){win.setBackgroundDrawableResource(android.R.color.transparent);win.setGravity(tv?Gravity.CENTER:Gravity.BOTTOM);win.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE|WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);}
        dialog.show();if(win!=null)win.setLayout(Math.min(dp(620),getResources().getDisplayMetrics().widthPixels),(int)(getResources().getDisplayMetrics().heightPixels*(tv?.78:.86)));
        if(tv)list.requestFocus();
    }
    private void searchDialog(){
        Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout box=linear(LinearLayout.VERTICAL);box.setPadding(dp(18),dp(18),dp(18),dp(18));
        box.setBackground(bg(PANEL,EDGE,20));
        box.addView(text(NativeReplicaB.searchHint(tab),22,WHITE,true));gap(box,6);
        box.addView(text("Busca na lista autorizada, sem sair desta tela.",13,MUTED,false));
        gap(box,12);
        EditText input=new EditText(this);input.setSingleLine(true);input.setText(query);
        input.setHint(NativeReplicaB.searchHint(tab));input.setTextColor(WHITE);
        input.setHintTextColor(MUTED);input.setPadding(dp(14),dp(10),dp(14),dp(10));
        input.setBackground(bg(BG,EDGE,14));
        input.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH);
        box.addView(input,new LinearLayout.LayoutParams(-1,dp(54)));gap(box,12);
        LinearLayout actions=linear(LinearLayout.HORIZONTAL);
        Button go=button("⌕ Buscar",true,()->{query=input.getText().toString().trim();
            after=0;pageStack.clear();dialog.dismiss();load();});
        actions.addView(go,new LinearLayout.LayoutParams(0,dp(52),1));
        if(!query.isEmpty()){
            Button clear=button("Limpar",false,()->{query="";after=0;pageStack.clear();
                dialog.dismiss();load();});
            LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(0,dp(52),1);
            cp.leftMargin=dp(8);actions.addView(clear,cp);
        }
        Button back=button("Voltar",false,dialog::dismiss);
        LinearLayout.LayoutParams bp=new LinearLayout.LayoutParams(0,dp(52),1);bp.leftMargin=dp(8);
        actions.addView(back,bp);box.addView(actions);
        input.setOnEditorActionListener((v,action,event)->{
            if(action==android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH){
                go.performClick();return true;}return false;});
        dialog.setContentView(box);dialog.show();
        if(dialog.getWindow()!=null){
            dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
            dialog.getWindow().setLayout(
                Math.min(getResources().getDisplayMetrics().widthPixels-dp(28),dp(560)),-2);}
    }
    /** Frente C — Detalhes premium do zero, sem sobreposição: tudo em
     *  fluxo vertical (barra superior, backdrop 16:9 inteiro, capa+título,
     *  Assistir/Favorito lado a lado, sinopse, elenco em cards,
     *  temporadas/episódios embutidos na série e relacionados). Nenhum
     *  texto ou botão fica sobre a arte nem sobre outro elemento; só
     *  dados reais da lista/TMDB, favorito alterna sem fechar a tela e
     *  a sinopse sempre termina (pronta, ausente ou tentar de novo). */
    private void details(JSONObject item){
        if(item==null||session==null)return;if("live".equals(item.optString("kind"))){openLive(item);return;}
        final NativeApi.Session s=session;final String pid=profile;
        final JSONObject warmed=NativeDetailMetadata.merge(item,entryCache.get(s,item,"meta",86400000L));
        final JSONObject[] visibleMetadata={warmed};
        boolean series="series".equals(item.optString("kind"));
        Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout surface=linear(LinearLayout.VERTICAL);surface.setBackgroundColor(0xff080a12);
        ScrollView sc=hiddenScroll();sc.setFillViewport(true);
        sc.setVerticalScrollBarEnabled(false);
        LinearLayout content=linear(LinearLayout.VERTICAL);content.setClipChildren(true);content.setBackgroundColor(0xff080a12);
        sc.addView(content);
        int dialogWidthDp=tv?NativeFrenteC.detailsDialogWidthDp(widthDp(),true):widthDp();
        // Barra superior em fluxo próprio: Voltar + tipo, sem cobrir a arte.
        LinearLayout topBar=linear(LinearLayout.HORIZONTAL);
        topBar.setGravity(Gravity.CENTER_VERTICAL);
        topBar.setPadding(dp(16),dp(6),dp(16),dp(6));topBar.setBackgroundColor(0xff0d1019);
        ImageButton back=iconButton("back","Voltar",false,dialog::dismiss);
        topBar.addView(back,new LinearLayout.LayoutParams(dp(42),dp(42)));
        View topSpacer=new View(this);
        topBar.addView(topSpacer,new LinearLayout.LayoutParams(0,1,1));
        TextView kindChip=text(series?"SÉRIE":"FILME",12,PURPLE,true);
        kindChip.setPadding(dp(12),dp(7),dp(12),dp(7));
        kindChip.setBackground(bg(0xff2a1c47,0xff6b4fae,14));
        topBar.addView(kindChip);
        String detailCategory=NativeReplicaB.firstNonEmpty(
            item.optString("category_name"),item.optString("group"));
        if(!detailCategory.isEmpty()){
            TextView categoryChip=text(detailCategory,12,MUTED,true);
            categoryChip.setMaxLines(1);categoryChip.setEllipsize(TextUtils.TruncateAt.END);
            categoryChip.setPadding(dp(12),dp(7),dp(12),dp(7));
            categoryChip.setBackground(bg(0xff241a3d,EDGE,14));
            LinearLayout.LayoutParams ccp=new LinearLayout.LayoutParams(0,-2,1);
            ccp.leftMargin=dp(8);topBar.addView(categoryChip,ccp);
        }
        surface.addView(topBar);surface.addView(sc,new LinearLayout.LayoutParams(-1,0,1));
        // Same Web portrait hierarchy: no empty backdrop until real art loads.
        ImageView backdrop=new ImageView(this);backdrop.setScaleType(ImageView.ScaleType.FIT_CENTER);
        backdrop.setBackgroundColor(0xff05050a);backdrop.setClipToOutline(true);
        backdrop.setContentDescription(null);
        String wide=art(item,true);
        int heroHeight=dp(NativeFrenteC.detailsHeroHeightDp(dialogWidthDp,tv));
        backdrop.setVisibility(View.GONE);
        content.addView(backdrop,new LinearLayout.LayoutParams(-1,heroHeight));
        LinearLayout body=linear(LinearLayout.VERTICAL);
        body.setPadding(dp(tv?26:18),dp(18),dp(tv?26:18),dp(22));
        content.addView(body);
        LinearLayout head=linear(LinearLayout.HORIZONTAL);head.setGravity(Gravity.TOP);
        ImageView poster=new NativePosterImageView(this);poster.setScaleType(ImageView.ScaleType.FIT_CENTER);
        poster.setBackground(bg(0xff05050a,EDGE,14));poster.setClipToOutline(true);
        String cover=art(item,false);
        int posterWidth=tv?dp(Math.min(NativeFrenteC.detailsPosterWidthDp(widthDp(),true),Math.max(76,getResources().getConfiguration().screenHeightDp/5))):dp(Math.min(120,Math.max(82,dialogWidthDp/3)));
        head.addView(poster,new LinearLayout.LayoutParams(posterWidth,
            NativeDisplay.posterHeight(Math.max(posterWidth,1))));
        poster.setVisibility(View.GONE);
        // Attach before requesting so a no-source cover can use the real
        // artwork endpoint; don't reserve a blank portrait when unavailable.
        Runnable revealPoster=()->poster.setVisibility(View.VISIBLE);
        Runnable revealBackdrop=()->{android.graphics.drawable.Drawable d=backdrop.getDrawable();
            if(d!=null&&NativeArtwork.featureLandscape(d.getIntrinsicWidth(),d.getIntrinsicHeight())){backdrop.setScaleType(ImageView.ScaleType.CENTER_CROP);backdrop.setVisibility(View.VISIBLE);}
        };
        LinearLayout copy=linear(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams copyParams=new LinearLayout.LayoutParams(0,-2,1);
        if(posterWidth>0)copyParams.leftMargin=dp(16);
        head.addView(copy,copyParams);
        TextView title=text(item.optString("name",item.optString("seriesName","Título")),tv?34:25,WHITE,true);
        title.setMaxLines(tv?3:5);title.setEllipsize(TextUtils.TruncateAt.END);
        title.setLineSpacing(0,1.08f);copy.addView(title);
        gap(copy,10);
        HorizontalScrollView chipsScroll=hiddenRail();
        chipsScroll.setHorizontalScrollBarEnabled(false);
        LinearLayout chipsRow=linear(LinearLayout.HORIZONTAL);
        chipsScroll.addView(chipsRow);
        copy.addView(chipsScroll);
        fillMetaChips(chipsRow,warmed==null?item:warmed,item);
        body.addView(head);gap(body,18);
        // Assistir + Favorito na mesma linha, larguras repartidas (sem corte).
        long resume=0;try{if(profiles!=null)resume=profiles.resume(s,profile,item);}catch(Exception ignored){}
        final JSONObject[] firstEpisode=new JSONObject[1];
        final LinearLayout seasonsBox=linear(LinearLayout.VERTICAL);final TextView[] synopsisAnchor=new TextView[1];
        Button watch=button(NativeFrenteC.watchLabel(series,resume,""),true,()->{
            if(series&&firstEpisode[0]==null){
                sc.post(()->sc.smoothScrollTo(0,Math.max(0,body.getTop()+seasonsBox.getTop())));
            }else{dialog.dismiss();
                if(series)playEpisode(item,firstEpisode[0],dialog);else play(item);}});
        watch.setTextSize(tv?19:16);
        body.addView(watch,new LinearLayout.LayoutParams(-1,dp(48)));gap(body,8);
        LinearLayout actions=linear(LinearLayout.HORIZONTAL);actions.setGravity(Gravity.CENTER_VERTICAL);
        Button favorite=button(isFavorite(item)?"Favorito":"Favoritar",isFavorite(item),()->{});
        updateDetailIcon(favorite,isFavorite(item)?"heart_on":"heart");
        favorite.setEnabled(profiles!=null);favorite.setOnClickListener(v->{
            favorite.setEnabled(false);toggleFavorite(item,()->{boolean on=isFavorite(item);favorite.setText(on?"Favorito":"Favoritar");
                updateDetailIcon(favorite,on?"heart_on":"heart");favorite.setBackground(selectable(on));favorite.setEnabled(true);});
            main.postDelayed(()->{if(dialog.isShowing())favorite.setEnabled(profiles!=null);},20000);
        });
        actions.addView(favorite,new LinearLayout.LayoutParams(0,dp(48),1));
        Button later=button(inMyList(item)?"Na minha lista":"Minha lista",inMyList(item),()->{});
        updateDetailIcon(later,inMyList(item)?"bookmark_on":"bookmark");
        later.setOnClickListener(v->toggleLater(item,()->{boolean on=inMyList(item);later.setText(on?"Na minha lista":"Minha lista");later.setBackground(selectable(on));updateDetailIcon(later,on?"bookmark_on":"bookmark");}));
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,dp(48),1);lp.leftMargin=dp(8);actions.addView(later,lp);body.addView(actions);
        if(series){gap(body,8);LinearLayout seriesActions=linear(LinearLayout.HORIZONTAL);
            Button facts=button("Detalhes",false,()->{if(synopsisAnchor[0]!=null)sc.post(()->sc.smoothScrollTo(0,body.getTop()+synopsisAnchor[0].getTop()));});
            seriesActions.addView(facts,new LinearLayout.LayoutParams(0,dp(48),1));
            Button seasons=button("Ver temporadas",false,()->sc.post(()->sc.smoothScrollTo(0,body.getTop()+seasonsBox.getTop())));
            LinearLayout.LayoutParams seasonP=new LinearLayout.LayoutParams(0,dp(48),1);seasonP.leftMargin=dp(8);seriesActions.addView(seasons,seasonP);
            body.addView(seriesActions);}
        // Trailer só com campo real (sem campo, sem botão).
        LinearLayout trailerBox=linear(LinearLayout.VERTICAL);body.addView(trailerBox);
        addTrailerButton(trailerBox,item);
        gap(body,20);
        body.addView(text("SINOPSE",13,PURPLE,true));gap(body,6);
        String known=NativeDetailMetadata.synopsis(warmed);
        TextView synopsis=text(known.isEmpty()?"Carregando sinopse…":known,15,0xffddd6f2,false);
        synopsisAnchor[0]=synopsis;synopsis.setLineSpacing(0,1.35f);body.addView(synopsis);gap(body,8);
        Button retry=button("Tentar carregar a sinopse novamente",false,()->{});
        retry.setVisibility(View.GONE);body.addView(retry,new LinearLayout.LayoutParams(-1,dp(49)));
        // Elenco em cards (foto real ou inicial), direção separada.
        LinearLayout castBox=linear(LinearLayout.VERTICAL);body.addView(castBox);
        addCastRail(castBox,warmed==null?item:warmed);
        // Série: temporadas e episódios dentro dos Detalhes.
        if(series){gap(body,4);body.addView(seasonsBox);
            loadDetailsSeasons(seasonsBox,item,dialog,watch,firstEpisode);}
        // Relacionados reais do payload, preenchidos com os metadados.
        LinearLayout relatedBox=linear(LinearLayout.VERTICAL);body.addView(relatedBox);
        dialog.setContentView(surface);Window win=dialog.getWindow();
        if(win!=null){win.setBackgroundDrawableResource(android.R.color.transparent);
            win.setGravity(tv?Gravity.CENTER:Gravity.BOTTOM);}
        dialog.show();
        if(win!=null)win.setLayout(tv?dp(dialogWidthDp):-1,tv?(int)(getResources().getDisplayMetrics().heightPixels*NativeFrenteC.detailsDialogHeightFraction(true)):-1);
        if(tv)watch.requestFocus();
        // Real cached metadata and cover first, then the authorized upgrade.
        // Use a visible poster slot while loading a real candidate; no layout
        // shift from an empty wide backdrop.
        poster.setVisibility(View.VISIBLE);
        showArt(poster,warmed,false,revealPoster);
        if(!tv)showFeatureArt(backdrop,warmed,revealBackdrop);
        String kind=item.optString("kind");
        if(!"movie".equals(kind)&&!"series".equals(kind)){
            if(known.isEmpty())synopsis.setText("Sinopse não disponibilizada nesta lista.");
            return;
        }
        final int[] token={0},metaRetries={0};final Future<?>[] request={null};
        dialog.setOnDismissListener(v->{token[0]++;if(request[0]!=null)request[0].cancel(true);});
        Runnable[] loadRef=new Runnable[1];
        loadRef[0]=()->{
            final int mark=++token[0];final long started=System.currentTimeMillis();final String requestScope=catalogScope();final boolean unlocked=s.parentalUnlocked();
            if(request[0]!=null)request[0].cancel(true);
            retry.setVisibility(View.GONE);
            if(NativeDetailMetadata.synopsis(visibleMetadata[0]).isEmpty())synopsis.setText("Carregando sinopse…");
            main.postDelayed(()->{
                if(mark!=token[0]||!dialog.isShowing()||isFinishing())return;
                if("retry".equals(NativeParity.detailsState(started,System.currentTimeMillis(),false,false))){
                    if(NativeDetailMetadata.synopsis(visibleMetadata[0]).isEmpty())
                        synopsis.setText("Não foi possível carregar a sinopse agora.");
                    if(NativeDetailMetadata.synopsis(visibleMetadata[0]).isEmpty()||NativeDetailMetadata.cast(visibleMetadata[0]).isEmpty())
                        retry.setVisibility(View.VISIBLE);
                }
            },NativeParity.DETAILS_TIMEOUT_MS+250);
            request[0]=visibleDetailsIo.submit(()->{
                try{
                    JSONObject info=api.metadata(s,item);if(session==s&&requestScope.equals(catalogScope()))entryCache.putScoped(s,item,"meta",info,started,unlocked);
                    main.post(()->{
                        if(mark!=token[0]||session!=s||!requestScope.equals(catalogScope())||!pid.equals(profile)||!dialog.isShowing()||isFinishing())return;
                        token[0]++;
                        JSONObject merged=NativeDetailMetadata.merge(visibleMetadata[0],info);visibleMetadata[0]=merged;
                        String plot=NativeDetailMetadata.synopsis(merged);
                        String displayPlot=plot.isEmpty()?"Sinopse não disponibilizada nesta lista.":plot;
                        if(!displayPlot.contentEquals(synopsis.getText()))synopsis.setText(displayPlot);
                        retry.setVisibility(plot.isEmpty()||NativeDetailMetadata.cast(merged).isEmpty()?View.VISIBLE:View.GONE);
                        String realTitle=info.optString("title",info.optString("name"));
                        if(!realTitle.trim().isEmpty())title.setText(realTitle.trim());
                        fillMetaChips(chipsRow,merged,item);
                        if(!castSignature(castPeople(merged),merged.optString("director")).equals(castBox.getTag()))addCastRail(castBox,merged);
                        if(!tv&&backdrop.getDrawable()==null&&!artworkChain(merged,true,true).isEmpty())showFeatureArt(backdrop,merged,revealBackdrop);
                        if(poster.getDrawable()==null&&!artworkChain(merged,false).isEmpty())showArt(poster,merged,false,revealPoster);
                        if(trailerBox.getChildCount()==0)addTrailerButton(trailerBox,info);
                        addRelatedRails(relatedBox,item,info,dialog);
                        if((info.optBoolean("artwork_pending")||info.optBoolean("artwork_refreshing")||info.optBoolean("metadata_pending"))&&metaRetries[0]<3){
                            final int settled=token[0];long delay=new long[]{4000,8000,12000}[metaRetries[0]++];
                            main.postDelayed(()->{if(token[0]==settled&&session==s&&pid.equals(profile)&&dialog.isShowing()&&foreground&&!isFinishing())loadRef[0].run();},delay);
                        }
                    });
                }catch(Exception failure){
                    main.post(()->{
                        if(mark!=token[0]||session!=s||!requestScope.equals(catalogScope())||!pid.equals(profile)||!dialog.isShowing()||isFinishing())return;
                        token[0]++;
                        if(NativeDetailMetadata.synopsis(visibleMetadata[0]).isEmpty())synopsis.setText("Não foi possível carregar a sinopse agora.");
                        retry.setVisibility(View.VISIBLE);
                    });
                }
            });
        };
        retry.setOnClickListener(v->{metaRetries[0]=0;loadRef[0].run();});
        loadRef[0].run();
    }
    /** Chips de metadados reais em faixa rolável: nunca cortam nem sobrepõem. */
    private void updateDetailIcon(Button b,String kind){NativeWebIcon icon=new NativeWebIcon(kind,WHITE);icon.setBounds(0,0,dp(18),dp(18));b.setCompoundDrawables(icon,null,null,null);b.setCompoundDrawablePadding(dp(5));}
    private void fillMetaChips(LinearLayout row,JSONObject source,JSONObject fallback){
        row.removeAllViews();
        String year=source.optString("year",fallback.optString("year"));
        double rating=source.optDouble("rating",fallback.optDouble("rating",0));
        String duration=source.optString("duration",
            source.optString("runtime",fallback.optString("duration",
                fallback.optString("runtime"))));
        String genre=source.optString("genre",fallback.optString("genre"));
        String category=source.optString("category_name",
            fallback.optString("category_name"));
        java.util.List<String> chips=NativeFrenteC.metaChips(
            year,rating,duration,genre,category);
        String versions=NativeVodGroups.variantLabel(fallback);if(!versions.isEmpty())chips.add("Fonte: "+versions);
        for(String chip:chips){
            TextView view=text(chip,13,0xffddd6f2,false);
            view.setSingleLine(true);
            view.setPadding(dp(12),dp(7),dp(12),dp(7));
            view.setBackground(bg(0xcc241a3d,0x66504063,14));
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-2,-2);
            lp.rightMargin=dp(8);row.addView(view,lp);
        }
        row.setVisibility(chips.isEmpty()?View.GONE:View.VISIBLE);
    }
    /** Pessoas reais do payload (objetos, strings ou texto achatado). */
    private java.util.List<String[]> castPeople(JSONObject source){
        return NativeFrenteC.cleanCast(NativeDetailMetadata.cast(source),12);
    }
    private String castSignature(java.util.List<String[]> people,String director){
        StringBuilder key=new StringBuilder();for(String[] p:people)key.append(NativeArtwork.identity(p));return key.append(NativeArtwork.identity(director)).toString();
    }
    /** Elenco: cards lado a lado com foto inteira ou inicial; sem dado, sem seção. */
    private void addCastRail(LinearLayout box,JSONObject source){
        java.util.List<String[]> people=castPeople(source);
        String director=NativeDetailMetadata.fact(source.opt("director"));
        box.setTag(castSignature(people,director));
        if(people.isEmpty()&&director.isEmpty()){box.removeAllViews();
            box.setVisibility(View.GONE);return;}
        box.removeAllViews();box.setVisibility(View.VISIBLE);
        gap(box,14);
        if(!people.isEmpty()){
            box.addView(text("ELENCO",13,PURPLE,true));gap(box,10);
            HorizontalScrollView scroll=hiddenRail();
            scroll.setHorizontalScrollBarEnabled(false);scroll.setClipChildren(true);
            LinearLayout cards=linear(LinearLayout.HORIZONTAL);
            scroll.addView(cards);box.addView(scroll);
            int cardWidth=dp(tv?116:98);int photoSize=dp(tv?84:72);
            for(String[] person:people){
                LinearLayout card=linear(LinearLayout.VERTICAL);
                card.setGravity(Gravity.CENTER_HORIZONTAL);
                card.setContentDescription(person[1].isEmpty()?person[0]
                    :person[0]+" como "+person[1]);
                if(!NativeImages.allowed(person[2]).isEmpty()){
                    ImageView photo=new ImageView(this);
                    photo.setScaleType(ImageView.ScaleType.FIT_CENTER);
                    photo.setBackground(bg(0xff241a3d,EDGE,18));
                    photo.setClipToOutline(true);photo.setContentDescription(null);
                    images.show(photo,person[2]);
                    card.addView(photo,new LinearLayout.LayoutParams(photoSize,photoSize));
                }else{
                    TextView initial=text(NativeFrenteC.initialOf(person[0]),
                        tv?32:28,WHITE,true);
                    initial.setGravity(Gravity.CENTER);initial.setIncludeFontPadding(false);
                    initial.setBackground(avatarBg(person[0].hashCode(),false,false));
                    card.addView(initial,new LinearLayout.LayoutParams(photoSize,photoSize));
                }
                gap(card,7);
                TextView name=text(person[0],13,WHITE,true);
                name.setGravity(Gravity.CENTER);name.setMaxLines(2);
                name.setEllipsize(TextUtils.TruncateAt.END);
                card.addView(name,new LinearLayout.LayoutParams(cardWidth,-2));
                if(!person[1].isEmpty()){
                    TextView character=text(person[1],12,MUTED,false);
                    character.setGravity(Gravity.CENTER);character.setMaxLines(2);
                    character.setEllipsize(TextUtils.TruncateAt.END);
                    card.addView(character,new LinearLayout.LayoutParams(cardWidth,-2));
                }
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(cardWidth,-2);
                lp.rightMargin=dp(10);cards.addView(card,lp);
            }
        }
        if(!director.isEmpty()){
            gap(box,10);
            TextView line=text("Direção: "+director.substring(0,
                Math.min(director.length(),120)),14,MUTED,false);
            line.setLineSpacing(0,1.3f);box.addView(line);
        }
    }
    /** Temporadas/episódios dentro dos Detalhes da série (dados da lista). */
    private void loadDetailsSeasons(LinearLayout box,JSONObject item,Dialog dialog,
            Button watch,JSONObject[] firstEpisode){
        final NativeApi.Session s=session;final String pid=profile;
        box.removeAllViews();gap(box,16);
        box.addView(text("TEMPORADAS E EPISÓDIOS",13,PURPLE,true));gap(box,8);
        TextView status=text("Carregando temporadas…",14,MUTED,false);
        box.addView(status);
        final int headerCount=box.getChildCount();
        final Done<JSONObject>[] display=new Done[1];
        display[0]=payload->{
            if(session!=s||!pid.equals(profile)||!dialog.isShowing()||isFinishing())return;
            JSONArray list=NativeVodGroups.distinctGroups(NativeApi.family(
                NativeApi.array(payload,"episodes","items"),s.parentalUnlocked()));
            boolean pending=payload.optBoolean("vod_groups_pending")&&!NativeVodGroups.supported(payload);
            if(list.length()==0){
                if(firstEpisode[0]==null)status.setText(pending?"Organizando versões…":"Temporadas indisponíveis nesta lista.");
            }else{
                java.util.TreeMap<Integer,java.util.List<JSONObject>> seasons=groupSeasons(list);
                status.setText(NativeFrenteC.episodesSummary(seasons.size(),list.length())+(pending?" · Organizando versões…":""));
                while(box.getChildCount()>headerCount)box.removeViewAt(box.getChildCount()-1);
                renderSeasonPicker(box,item,dialog,seasons);
                java.util.List<JSONObject> first=seasons.get(seasons.firstKey());
                if(first!=null&&!first.isEmpty()){
                    firstEpisode[0]=first.get(0);
                    String ep=first.get(0).optString("episode",first.get(0).optString("episode_num","")).trim();
                    if(!ep.isEmpty())watch.setText(NativeFrenteC.watchLabel(true,0,"T"+seasons.firstKey()+":E"+ep));
                }
            }
            if(pending)retryEpisodeGrouping(s,pid,item,dialog,display[0],0);
        };
        detailsIo.submit(()->{
            try{JSONObject payload=api.episodes(s,item);main.post(()->display[0].done(payload));}
            catch(Exception failure){main.post(()->{
                if(session!=s||!pid.equals(profile)||!dialog.isShowing()||isFinishing())return;
                status.setText("Não foi possível carregar as temporadas agora.");
                Button again=button("Tentar novamente",false,()->loadDetailsSeasons(box,item,dialog,watch,firstEpisode));
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,dp(49));lp.topMargin=dp(8);box.addView(again,lp);
            });}
        });
    }
    private void retryEpisodeGrouping(NativeApi.Session s,String pid,JSONObject item,Dialog dialog,Done<JSONObject> ready,int attempt){
        if(attempt>=5)return;
        long[] delays={2000,3500,6000,10000,15000};
        main.postDelayed(()->{
            if(session!=s||!pid.equals(profile)||!dialog.isShowing()||isFinishing())return;
            detailsIo.submit(()->{
                try{JSONObject response=api.episodes(s,item);main.post(()->{
                    if(session!=s||!pid.equals(profile)||!dialog.isShowing()||isFinishing())return;
                    if(NativeVodGroups.supported(response))ready.done(response);
                    else if(response.optBoolean("vod_groups_pending"))retryEpisodeGrouping(s,pid,item,dialog,ready,attempt+1);
                });}catch(Exception ignored){/* Keep last authorized rows; do not retry a denial. */}
            });
        },delays[attempt]);
    }
    private java.util.TreeMap<Integer,java.util.List<JSONObject>> groupSeasons(JSONArray list){
        java.util.TreeMap<Integer,java.util.List<JSONObject>> seasons=new java.util.TreeMap<>();
        for(int n=0;n<list.length();n++){JSONObject e=list.optJSONObject(n);if(e==null)continue;
            int season=e.optInt("season",e.optInt("season_number",1));
            java.util.List<JSONObject> eps=seasons.get(season);
            if(eps==null){eps=new java.util.ArrayList<>();seasons.put(season,eps);}eps.add(e);}
        return seasons;
    }
    /** Chips de temporada + episódios da temporada escolhida, em fluxo. */
    private void renderSeasonPicker(LinearLayout box,JSONObject item,Dialog dialog,
            java.util.TreeMap<Integer,java.util.List<JSONObject>> seasons){
        gap(box,10);
        HorizontalScrollView chipsScroll=hiddenRail();
        chipsScroll.setHorizontalScrollBarEnabled(false);
        LinearLayout chips=linear(LinearLayout.HORIZONTAL);
        chipsScroll.addView(chips);box.addView(chipsScroll);gap(box,12);
        LinearLayout episodesBox=linear(LinearLayout.VERTICAL);box.addView(episodesBox);
        java.util.List<Button> chipButtons=new java.util.ArrayList<>();
        IntAction renderSeason=seasonNumber->{
            episodesBox.removeAllViews();
            java.util.List<JSONObject> eps=seasons.get(seasonNumber);
            if(eps==null)return;
            episodesBox.addView(text("Temporada "+seasonNumber+" · "
                +eps.size()+(eps.size()==1?" episódio":" episódios"),17,WHITE,true));
            gap(episodesBox,8);
            for(JSONObject e:eps){
                episodesBox.addView(episodeRowView(item,e,dialog),
                    new LinearLayout.LayoutParams(-1,-2));
                gap(episodesBox,7);
            }
        };
        boolean first=true;
        for(Integer seasonNumber:seasons.keySet()){
            final int number=seasonNumber;
            Button chip=button(NativeFrenteC.seasonChipLabel(number,
                seasons.get(number).size()),first,()->{
                for(Button other:chipButtons)
                    other.setBackground(selectable(other.getText().toString()
                        .startsWith("Temporada "+number+" ·")));
                renderSeason.run(number);});
            chipButtons.add(chip);
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-2,dp(48));
            lp.rightMargin=dp(8);chips.addView(chip,lp);first=false;
        }
        renderSeason.run(seasons.firstKey());
    }
    /** Linha de episódio: miniatura inteira, título/meta/sinopse, ▶ à direita. */
    private View episodeRowView(JSONObject item,JSONObject e,Dialog dialog){
        LinearLayout row=linear(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setFocusable(true);row.setClickable(true);row.setFocusableInTouchMode(tv);
        row.setBackground(selectable(false));padding(row,8);
        ImageView thumb=new ImageView(this);thumb.setScaleType(ImageView.ScaleType.FIT_CENTER);
        thumb.setBackground(bg(BG,0,8));thumb.setContentDescription(null);
        String episodeArt=art(e,true);
        images.show(thumb,NativeImages.allowed(episodeArt).isEmpty()
            ?art(item,false):episodeArt);
        row.addView(thumb,new LinearLayout.LayoutParams(dp(tv?128:96),dp(tv?72:54)));
        LinearLayout copy=linear(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(0,-2,1);
        cp.leftMargin=dp(12);
        String ep=e.optString("episode",e.optString("episode_num",""));
        TextView name=text((ep.isEmpty()?"":"E"+ep+" · ")
            +e.optString("name",e.optString("title","Episódio")),15,WHITE,true);
        name.setMaxLines(2);name.setEllipsize(TextUtils.TruncateAt.END);
        copy.addView(name);
        String meta=e.optString("duration",e.optString("runtime",""));
        String variant=NativeVodGroups.variantLabel(e);if(!variant.isEmpty())meta+=(meta.isEmpty()?"":" · ")+"Fonte: "+variant;
        String plot=e.optString("plot",e.optString("overview",""));
        if(!meta.isEmpty())copy.addView(text(meta,13,MUTED,false));
        if(!plot.isEmpty()){TextView syn=text(plot,13,MUTED,false);syn.setMaxLines(2);
            syn.setEllipsize(TextUtils.TruncateAt.END);copy.addView(syn);}
        row.addView(copy,cp);
        TextView playIcon=text("▶",20,PURPLE,true);
        playIcon.setPadding(dp(10),0,dp(4),0);row.addView(playIcon);
        row.setContentDescription(name.getText());
        row.setOnClickListener(v->{dialog.dismiss();playEpisode(item,e,dialog);});
        return row;
    }
    private void playEpisode(JSONObject item,JSONObject e,Dialog dialog){
        final NativeApi.Session s=session;if(s==null||e==null)return;
        try{JSONObject playItem=new JSONObject(e.toString());
            if(playItem.has("seq")&&playItem.optString("kind").equals("series"))
                playItem.put("kind","episode");
            if(s.mode.equals("xtream")){playItem.put("kind","episode");
                if(playItem.optString("series_id").isEmpty())
                    playItem.put("series_id",item.optString("id"));
                if(playItem.optString("category").isEmpty())
                    playItem.put("category",item.optString("category"));}
            play(playItem);
        }catch(JSONException bad){
            Toast.makeText(this,"Episódio indisponível.",Toast.LENGTH_SHORT).show();}
    }
    private void addTrailerButton(LinearLayout box,JSONObject source){
        String url=NativeParity.trailerUrl(source.optString("trailer_url"),
            source.optString("trailer"),source.optString("youtube_url"),
            source.optString("video_url"));
        if(url.isEmpty())return;
        gap(box,10);
        box.addView(button("▶  Trailer",false,()->{
            try{startActivity(new Intent(Intent.ACTION_VIEW,android.net.Uri.parse(url)));}
            catch(Exception e){Toast.makeText(this,"Trailer indisponível neste aparelho.",
                Toast.LENGTH_LONG).show();}}),
            new LinearLayout.LayoutParams(-1,dp(50)));
    }
    /** Relacionados reais do payload (related_category/related_year),
     *  deduped across both rails and against the title itself. */
    private void addRelatedRails(LinearLayout box,JSONObject item,JSONObject info,Dialog dialog){
        box.removeAllViews();
        java.util.Set<String> seen=new java.util.HashSet<>();
        seen.add(NativeVodGroups.rawIdentity(item));seen.add(NativeVodGroups.presentationIdentity(item));
        String category=info.optString("category_name",item.optString("category_name","")).trim();
        String year=info.optString("year",item.optString("year","")).trim();
        String[][] rails={
            {"related_category",category.isEmpty()?"Relacionados":"Mais em "+category},
            {"related_year",year.isEmpty()?"":"Lançados em "+year}};
        for(String[] rail:rails){
            if(rail[1].isEmpty())continue;
            JSONArray rows=NativeApi.array(info,rail[0]);
            JSONArray visible=new JSONArray();
            for(int i=0;i<rows.length()&&visible.length()<15;i++){
                JSONObject row=rows.optJSONObject(i);if(row==null)continue;
                if(row.optString("name").trim().isEmpty())continue;
                if(row.optString("kind").isEmpty()){
                    try{row.put("kind",item.optString("kind"));}catch(JSONException ignored){}}
                String key=NativeVodGroups.presentationIdentity(row),rawKey=NativeVodGroups.rawIdentity(row);
                if(key.isEmpty()||seen.contains(rawKey)||!seen.add(key))continue;
                seen.add(rawKey);
                visible.put(row);}
            if(visible.length()==0)continue;
            warmArt(visible);
            gap(box,16);
            box.addView(text(rail[1].toUpperCase(java.util.Locale.forLanguageTag("pt-BR")),13,PURPLE,true));
            gap(box,8);
            HorizontalScrollView scroll=hiddenRail();
            scroll.setHorizontalScrollBarEnabled(false);scroll.setClipChildren(true);
            LinearLayout cards=linear(LinearLayout.HORIZONTAL);scroll.addView(cards);
            box.addView(scroll);
            int w=dp(tv?150:112);
            for(int i=0;i<visible.length();i++){JSONObject row=visible.optJSONObject(i);
                LinearLayout card=posterCard(row,w,false);
                card.setOnClickListener(v->{dialog.dismiss();details(row);});
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(w,-2);
                lp.rightMargin=dp(9);cards.addView(card,lp);}}
    }
    private void showSeasons(JSONObject item){
        final NativeApi.Session s=session;
        request(()->api.episodes(s,item),r->{
            JSONArray list=NativeVodGroups.distinctGroups(NativeApi.family(NativeApi.array(r,"episodes","items"),s.parentalUnlocked()));
            if(list.length()==0&&!r.optBoolean("vod_groups_pending")){Toast.makeText(this,"Temporadas indisponíveis nesta lista.",Toast.LENGTH_LONG).show();return;}
            java.util.TreeMap<Integer,java.util.List<JSONObject>> seasons=groupSeasons(list);
            Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
            ScrollView sc=hiddenScroll();LinearLayout content=linear(LinearLayout.VERTICAL);
            content.setPadding(dp(18),dp(16),dp(18),dp(16));content.setBackground(bg(PANEL,EDGE,20));
            sc.addView(content);
            LinearLayout head=linear(LinearLayout.HORIZONTAL);head.setGravity(Gravity.CENTER_VERTICAL);
            ImageView cover=new ImageView(this);cover.setScaleType(ImageView.ScaleType.FIT_CENTER);
            cover.setBackground(bg(BG,0,10));showArt(cover,item,false,null);
            head.addView(cover,new LinearLayout.LayoutParams(dp(tv?110:84),NativeDisplay.posterHeight(dp(tv?110:84))));
            LinearLayout headCopy=linear(LinearLayout.VERTICAL);
            LinearLayout.LayoutParams hcp=new LinearLayout.LayoutParams(0,-2,1);hcp.leftMargin=dp(14);
            headCopy.addView(text("SÉRIE",12,PURPLE,true));
            headCopy.addView(text(item.optString("name"),tv?27:22,WHITE,true));
            boolean grouping=r.optBoolean("vod_groups_pending")&&!NativeVodGroups.supported(r);
            TextView summary=text(NativeFrenteC.episodesSummary(seasons.size(),list.length())+(grouping?" · Organizando versões…":""),14,MUTED,false);
            headCopy.addView(summary);
            head.addView(headCopy,hcp);content.addView(head);gap(content,14);
            LinearLayout seasonContent=linear(LinearLayout.VERTICAL);content.addView(seasonContent);
            if(!seasons.isEmpty())renderSeasonPicker(seasonContent,item,dialog,seasons);
            gap(content,12);content.addView(button("Voltar",false,dialog::dismiss));
            dialog.setContentView(sc);
            Window win=dialog.getWindow();
            if(win!=null){win.setBackgroundDrawableResource(android.R.color.transparent);
                win.setGravity(tv?Gravity.CENTER:Gravity.BOTTOM);}
            dialog.show();
            if(win!=null)win.setLayout(tv?Math.min(dp(760),getResources().getDisplayMetrics().widthPixels-dp(36)):-1,
                (int)(getResources().getDisplayMetrics().heightPixels*(tv?.88:.92)));
            if(grouping)retryEpisodeGrouping(s,profile,item,dialog,next->{
                JSONArray verified=NativeVodGroups.distinctGroups(NativeApi.family(NativeApi.array(next,"items","episodes"),s.parentalUnlocked()));
                if(verified.length()==0)return;
                java.util.TreeMap<Integer,java.util.List<JSONObject>> grouped=groupSeasons(verified);
                int scrollY=sc.getScrollY();summary.setText(NativeFrenteC.episodesSummary(grouped.size(),verified.length()));
                seasonContent.removeAllViews();renderSeasonPicker(seasonContent,item,dialog,grouped);
                sc.post(()->sc.scrollTo(0,scrollY));
            },0);
        });
    }
    private void openLive(JSONObject item){
        final NativeApi.Session s=session;if(s==null||item==null)return;
        Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout box=linear(LinearLayout.VERTICAL);padding(box,16);
        box.setBackground(bg(PANEL,EDGE,20));
        LinearLayout head=linear(LinearLayout.HORIZONTAL);head.setGravity(Gravity.CENTER_VERTICAL);
        ImageView logo=new ImageView(this);logo.setScaleType(ImageView.ScaleType.FIT_CENTER);
        logo.setBackground(bg(0xff20182f,0,10));logo.setClipToOutline(true);
        showArt(logo,item,false,null);
        head.addView(logo,new LinearLayout.LayoutParams(dp(tv?92:68),dp(tv?58:44)));
        LinearLayout headCopy=linear(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams hcp=new LinearLayout.LayoutParams(0,-2,1);hcp.leftMargin=dp(12);
        TextView channel=text(item.optString("name","Canal"),20,WHITE,true);
        channel.setMaxLines(2);channel.setEllipsize(TextUtils.TruncateAt.END);
        headCopy.addView(channel);
        String categoryLabel=NativeParity.liveSecondaryLabel(item.optString("name",""),
            item.optString("category_name",item.optString("group","")));
        if(!categoryLabel.isEmpty())headCopy.addView(text(categoryLabel,13,PURPLE,true));
        head.addView(headCopy,hcp);box.addView(head);gap(box,12);
        LinearLayout guideBox=linear(LinearLayout.VERTICAL);box.addView(guideBox);
        guideBox.addView(text("Consultando programação…",15,MUTED,false));
        gap(box,12);
        LinearLayout actions=linear(LinearLayout.HORIZONTAL);
        Button watch=button("▶ Assistir ao vivo",true,()->{dialog.dismiss();play(item);});
        actions.addView(watch,new LinearLayout.LayoutParams(0,dp(52),1));
        Button favorite=button(isFavorite(item)?"♥ Favorito":"♡ Favoritar",
            isFavorite(item),()->toggleFavorite(item));
        LinearLayout.LayoutParams fp=new LinearLayout.LayoutParams(0,dp(52),1);fp.leftMargin=dp(8);
        actions.addView(favorite,fp);
        Button back=button("Voltar",false,dialog::dismiss);
        LinearLayout.LayoutParams bp=new LinearLayout.LayoutParams(0,dp(52),1);bp.leftMargin=dp(8);
        actions.addView(back,bp);box.addView(actions);
        ScrollView scroll=hiddenScroll();scroll.addView(box);
        dialog.setContentView(scroll);dialog.show();
        if(dialog.getWindow()!=null){
            dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
            dialog.getWindow().setLayout(
                Math.min(getResources().getDisplayMetrics().widthPixels-dp(28),dp(tv?720:560)),
                Math.min(getResources().getDisplayMetrics().heightPixels-dp(48),dp(760)));}
        if(tv)watch.requestFocus();
        // EPG is optional and must never block opening the actual authorized stream.
        if(guideTask!=null)guideTask.cancel(true);guideTask=guideIo.submit(()->{try{
            JSONObject schedule=api.epgSchedule(s,item);
            JSONArray rows=NativeApi.array(schedule,"items","epg","programs");
            JSONArray days=NativeApi.array(schedule,"days");
            main.post(()->{if(session==s&&dialog.isShowing()&&!isFinishing()){
                guideBox.removeAllViews();
                if(!addGuideSections(guideBox,rows,days))
                    guideBox.addView(text("A lista não disponibilizou programação.",14,MUTED,false));}});
        }catch(Exception e){main.post(()->{if(session==s&&dialog.isShowing()){
            guideBox.removeAllViews();
            guideBox.addView(text("Programação indisponível no momento.",14,MUTED,false));}});}});
    }
    private void play(JSONObject item){
        if(session==null||busy)return;
        if(NativeLiveSession.presentationActive()||playing!=null){Toast.makeText(this,"Feche ou maximize a janela em reprodução antes de abrir outra.",Toast.LENGTH_SHORT).show();return;}
        boolean live="live".equals(item.optString("kind"));
        if(live&&android.os.SystemClock.elapsedRealtime()<liveRetryNotBefore){Toast.makeText(this,"Aguarde o limite temporário da fonte antes de tentar novamente.",Toast.LENGTH_LONG).show();return;}
        final NativeApi.Session s=session;final String pid=profile;final String liveOutput=live?preferredLiveFormat(s,item):"auto";
        final JSONObject source=live?NativeLiveGroups.source(item):item;
        if(live&&previewGrant!=null&&embeddedLive.ready()&&NativeLivePresentation.sameScope(previewGrantSession==s,previewGrantProfile,pid,previewGrantRef,NativeLiveGroups.identity(source))
                &&liveOutput.equals(previewRequestedOutput)&&(!source.optBoolean("adult")||!s.parentalFilter())
                &&NativeLivePresentation.acceptsHandoff(playbackPrefs().liveEngine(),playbackPrefs().rememberedLive(s.playlist,item.optString("media_format","")))){
            NativeApi.LiveGrant grant=previewGrant;NativeEmbeddedLive.Handoff transfer=embeddedLive.take();
            if(transfer!=null){releaseEmbeddedPreview();launchPlayer(s,pid,item,grant,transfer);return;}
        }
        releaseEmbeddedPreview();request(()->api.authorizeInitial(s,source,liveOutput),grant->launchPlayer(s,pid,item,grant,null));
    }
    private void launchPlayer(NativeApi.Session s,String pid,JSONObject item,NativeApi.LiveGrant grant,NativeEmbeddedLive.Handoff transfer){
        boolean live="live".equals(item.optString("kind"));
        if(session!=s||!pid.equals(profile)||isFinishing()||NativeLiveSession.presentationActive()||playing!=null){if(transfer!=null)transfer.discard();return;}
        if(live)recordRecentLive(item);
        if(grant.originalFallback)Toast.makeText(this,"Formato escolhido indisponível; usando a fonte original.",Toast.LENGTH_SHORT).show();
        Intent i=new Intent(this,NativePlayerActivity.class);i.putExtra("url",grant.url);i.putExtra("title",live?NativeLiveGroups.name(item):item.optString("name"));
        i.putExtra("live",live);i.putExtra("live_output",grant.output);i.putExtra("category",item.optString("category_name",item.optString("group",categoryName)));
        int index=-1;if(live)for(int n=0;n<data.length();n++)if(data.optJSONObject(n)==item){index=n;break;}
        NativeLiveSession.install(api,s,index>=0?data:new JSONArray().put(item),Math.max(0,index),pid,live?categories:new JSONArray(),live?category:"",live?categoryKey:"",live?categoryName:"Todos");
        final NativeLiveSession.Holder holder=NativeLiveSession.get();
        if(!live&&holder!=null)holder.vodGrant=grant;
        if(transfer!=null){NativeLiveSession.offerPreview(holder,transfer);main.postDelayed(()->NativeLiveSession.expirePreview(holder,transfer),15000);}
        long resume=0;try{if(profiles!=null&&!live)resume=resumeHistory.resume(s,pid,profiles,item);}catch(Exception ignored){}
        i.putExtra("resume_ms",resume);playing=item;playingSession=s;playingProfile=pid;lastPlaybackSequence=0;
        final long epoch=++playbackEpoch;if(!live)i.putExtra("progress_receiver",new PlaybackReceiver(this,s,pid,item,epoch));
        if(live&&holder!=null){
            WeakReference<NativeMainActivity> host=new WeakReference<>(this);
            holder.onReleased=()->{NativeMainActivity a=host.get();if(a!=null)a.main.post(()->a.onLivePresentationReleased(holder,epoch));};
        }
        try{startActivityForResult(i,77);}
        catch(RuntimeException unavailable){NativeLiveSession.clear(holder);playing=null;Toast.makeText(this,"Não foi possível abrir a tela cheia.",Toast.LENGTH_SHORT).show();resumePreviewWhenReleased();}
    }
    private void onLivePresentationReleased(NativeLiveSession.Holder holder,long epoch){
        if(isFinishing()||session!=holder.session||!profile.equals(holder.profile)||playbackEpoch!=epoch)return;
        // The actual decoder and pending handoff have now been disposed.
        // A PiP close may not produce the usual foreground/result order.
        if(holder.revoked||holder.suppressPreview){
            liveRetryNotBefore=Math.max(liveRetryNotBefore,holder.previewRetryNotBefore);
            releaseEmbeddedPreview();livePreviewItem=null;
        }
        if(playing!=null&&"live".equals(playing.optString("kind")))playing=null;
        resumePreviewWhenReleased();
    }
    private void resumePreviewWhenReleased(){
        if(resumePreviewTask!=null)main.removeCallbacks(resumePreviewTask);
        final NativeApi.Session s=session;final JSONObject selected=livePreviewItem;
        if(!foreground||s==null||selected==null||liveMiniPlayer==null||!("live".equals(tab)||"sport".equals(tab)))return;
        if(embeddedLive.ready()||previewTask!=null||previewStart!=null)return;
        resumePreviewTask=new Runnable(){int checks;@Override public void run(){
            if(isFinishing()||!foreground||session!=s||livePreviewItem!=selected||liveMiniPlayer==null||!("live".equals(tab)||"sport".equals(tab)))return;
            if(NativeLiveSession.presentationActive()||playing!=null){if(++checks<40)main.postDelayed(this,150);return;}
            resumePreviewTask=null;startEmbeddedPreview(selected);
        }};main.post(resumePreviewTask);
    }
    private static final class PlaybackReceiver extends ResultReceiver {
        final WeakReference<NativeMainActivity> host;final NativeApi.Session s;final String profile;final JSONObject item;final long epoch;
        PlaybackReceiver(NativeMainActivity a,NativeApi.Session s,String p,JSONObject item,long epoch){super(a.main);host=new WeakReference<>(a);this.s=s;profile=p;this.item=item;this.epoch=epoch;}
        @Override protected void onReceiveResult(int code,Bundle result){
            NativeMainActivity a=host.get();
            if(a!=null&&result!=null&&code==RESULT_OK)a.acceptPlaybackProgress(s,profile,item,epoch,result);
        }
    }
    private void acceptPlaybackProgress(NativeApi.Session s,String pid,JSONObject original,long epoch,Bundle result){
        if(epoch!=playbackEpoch||session!=s||profiles==null||!pid.equals(profile)||original==null||isFinishing())return;
        long sequence=result.getLong("progress_sequence",0);
        if(sequence>0&&sequence<=lastPlaybackSequence)return;
        JSONObject item=original;
        // The private native player reports the currently authorized item
        // after switching episodes/related VOD. Invalid extras fail closed;
        // they must never write position to the originally opened episode.
        if(result.containsKey("playing_item")){
            try{
                String raw=result.getString("playing_item");
                if(raw==null||raw.length()>24576)return;
                item=NativeResumeHistory.reportedItem(s,original,new JSONObject(raw));
            }catch(Exception invalid){return;}
        }
        if(sequence>0)lastPlaybackSequence=sequence;
        checkpoint(s,pid,item,result.getLong("position_ms",0),result.getLong("duration_ms",0));
    }
    private void checkpoint(NativeApi.Session s,String pid,JSONObject item,long position,long duration){
        if(session!=s||profiles==null||!pid.equals(profile)||isFinishing())return;
        NativeResumeHistory.Entry entry=resumeHistory.record(s,pid,profiles,item,position,duration);
        if(entry==null)return;
        resumeUiDirty=true;flushResumeUi();
        syncProgress(entry,false);
    }
    private void syncProgress(NativeResumeHistory.Entry entry,boolean retry){
        io.submit(()->{
            if(!entry.active())return;
            try{
                JSONObject response=api.profileCloud(entry.session,entry.change());
                NativeProfiles updated=new NativeProfiles(response);
                if(!updated.account.equals(entry.base.account))throw new NativeApi.ApiError(403,"profile_account_changed");
                // Some servers acknowledge a previously successful retry as
                // a conflict. Accept only if the exact value is confirmed.
                boolean accepted=entry.confirmedBy(updated);
                if(accepted)entry.confirmOnWorker(updated);
                main.post(()->{
                    if(session!=entry.session||!entry.active()||isFinishing())return;
                    if(accepted)resumeHistory.acknowledge(entry,updated);else resumeHistory.reject(entry);
                    profiles=updated;progressStateEpoch++;
                    if(entry.profile.equals(profile)){
                        progressSyncUnavailable=false;resumeUiDirty=true;flushResumeUi();
                        if(!accepted&&foreground)Toast.makeText(this,"Histórico atualizado em outro aparelho.",Toast.LENGTH_SHORT).show();
                    }
                });
            }catch(Exception failure){
                main.post(()->{
                    if(session!=entry.session||!entry.active()||isFinishing())return;
                    if(failure instanceof NativeApi.ApiError){
                        NativeApi.ApiError err=(NativeApi.ApiError)failure;
                        if(err.status==401||err.status==403||err.revisionConflict()){
                            resumeHistory.reject(entry);resumeUiDirty=true;flushResumeUi();
                            if(err.revisionConflict())recoverRevision();else verifySession();return;
                        }
                        if(err.status>=400&&err.status<500&&err.status!=429){
                            resumeHistory.reject(entry);resumeUiDirty=true;flushResumeUi();return;
                        }
                    }
                    if(!retry&&resumeHistory.isLatestPending(entry)){
                        long delay=2000;
                        if(failure instanceof NativeApi.ApiError)delay=Math.max(delay,((NativeApi.ApiError)failure).retryAfterMs);
                        main.postDelayed(()->{if(session==entry.session&&entry.active()&&resumeHistory.isLatestPending(entry)&&!isFinishing())syncProgress(entry,true);},delay);
                    }else if(resumeHistory.isLatestPending(entry)){
                        resumeHistory.failed(entry);if(entry.profile.equals(profile)){progressSyncUnavailable=true;resumeUiDirty=true;flushResumeUi();}
                    }
                });
            }
        });
    }
    private void flushResumeUi(){
        if(!foreground||!resumeUiDirty||session==null||profiles==null||mainArea==null||profilePickerVisible)return;
        resumeUiDirty=false;
        if(collectionOpen&&"progress".equals(collectionKind))
            renderCollection("Continuar assistindo",null,resumeHistory.rows(session,profile,profiles),false);
        else if("home".equals(tab)&&!collectionOpen)renderHomePreservingScroll();
        if(progressSyncUnavailable){
            progressSyncUnavailable=false;
            Toast.makeText(this,"Progresso mantido nesta sessão. Sincronização indisponível.",Toast.LENGTH_SHORT).show();
        }
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request!=77)return;
        if(data!=null&&(data.getBooleanExtra("catalog_revision_changed",false)||data.getBooleanExtra("live_suppress_preview",false))){
            liveRetryNotBefore=Math.max(liveRetryNotBefore,data.getLongExtra("live_retry_not_before",0L));releaseEmbeddedPreview();livePreviewItem=null;
        }
        // Local update BEFORE any network/status refresh, even when the
        // progress receiver already observed this exact position in player.
        if(result==RESULT_OK&&data!=null&&data.getExtras()!=null)
            acceptPlaybackProgress(playingSession,playingProfile,playing,playbackEpoch,data.getExtras());
        playing=null;resumeUiDirty=true;flushResumeUi();verifySession();resumePreviewWhenReleased();
    }
    @Override public void onConfigurationChanged(Configuration config){super.onConfigurationChanged(config);if(startupIntro!=null){tv=isTv();return;}tv=isTv();if(session!=null){generation++;busy=false;if(entryVisible)renderEntrySync();else if(profilePickerVisible)showProfilePicker();else{showShell();load();}}else if(startupChecking)showStartupGate();else if(authenticatedWaitVisible)showAuthenticatedWait("Verificando sua lista autorizada…");else showActivation(store.paused()?"Sessão local encerrada.":"Verifique a ativação.");}
    @Override public void onBackPressed(){
        if(startupIntro!=null){startupIntro.finish();return;}
        if(entryVisible){new AlertDialog.Builder(this).setMessage("Deseja sair? A lista continua segura no servidor.").setNegativeButton("Continuar",null).setPositiveButton("Sair",(d,w)->finish()).show();return;}if(profilePickerVisible){if(profileChoosing)return;if(profileEditing){profileEditing=false;showProfilePicker();return;}if(profileChosen){showShell();load();}else new AlertDialog.Builder(this).setMessage("Deseja sair do WhoVision?").setPositiveButton("Sair",(d,w)->finish()).setNegativeButton("Continuar",null).show();return;}
        if(collectionOpen){collectionOpen=false;showShell();load();return;}
        if(session!=null&&!query.isEmpty()){query="";after=0;pageStack.clear();showShell();load();return;}
        if(session!=null&&!tab.equals("home")){switchTab("home");return;}new AlertDialog.Builder(this).setMessage("Deseja sair do WhoVision?").setPositiveButton("Sair",(d,w)->finish()).setNegativeButton("Continuar",null).show();}
    @Override protected void onResume(){super.onResume();foreground=true;refreshClock();if(nativeUpdater!=null)nativeUpdater.resume();checkStartupUpdate();
        if(startupIntro!=null&&!startupIntroShown){main.removeCallbacks(startStartupIntro);main.postDelayed(startStartupIntro,tv?220L:0L);}
        if(session==null&&activationVisible)scheduleActivationPoll(busy?ACTIVATION_POLL_MS:0);else if(session!=null&&!entryVisible)verifySession();
        if(session!=null&&(tab.equals("live")||tab.equals("sport"))&&liveMiniPlayer!=null&&livePreviewItem!=null){if(NativeLiveSession.presentationActive()||playing!=null){if(liveMiniStatus!=null){liveMiniStatus.setText("Reprodução em outra janela");liveMiniStatus.setVisibility(View.VISIBLE);}}resumePreviewWhenReleased();}if(session!=null&&profileChosen&&!profilePickerVisible&&!entryVisible)maybeShowExpiry(session);flushResumeUi();scheduleHomeRefresh();scheduleVisibleVodArtRefresh();}
    @Override protected void onPause(){foreground=false;cancelHomeRetry();cancelVodArtRefresh(false);if(nativeUpdater!=null)nativeUpdater.pause();main.removeCallbacks(startStartupIntro);if(startupIntroShown&&startupIntro!=null)startupIntro.finish();main.removeCallbacks(activationPoll);main.removeCallbacks(clockTick);releaseEmbeddedPreview();super.onPause();}
    @Override protected void onDestroy(){cancelHomeRetry();cancelGroupedRetry();main.removeCallbacks(startStartupIntro);startupDestroyed=true;resumeHistory.clear();pendingStartupScreen=null;if(startupIntro!=null)startupIntro.finish();closeSearch();searchIo.shutdownNow();if(nativeUpdater!=null)nativeUpdater.close();stopEntrySync();entryIo.shutdownNow();entryDetailsIo.shutdownNow();entryGuideIo.shutdownNow();stopLivePages();releaseEmbeddedPreview();previewIo.shutdownNow();generation++;session=null;refreshingPlaylist=false;main.removeCallbacks(presenceTick);main.removeCallbacks(revalidateTick);main.removeCallbacks(activationPoll);main.removeCallbacks(clockTick);main.removeCallbacks(heroTick);if(homeRetry!=null)main.removeCallbacks(homeRetry);io.shutdownNow();guideIo.shutdownNow();detailsIo.shutdownNow();visibleDetailsIo.shutdownNow();artworkIo.shutdownNow();homeIo.shutdownNow();profileChoiceEpoch++;profileIo.shutdownNow();profileFetchIo.shutdownNow();catalogIo.shutdownNow();liveCategoryIo.shutdownNow();vodPageIo.shutdownNow();if(images!=null)images.close();super.onDestroy();}
}
