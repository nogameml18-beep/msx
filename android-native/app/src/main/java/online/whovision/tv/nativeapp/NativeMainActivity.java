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
    private static final int BG=0xff090910, PANEL=0xff181424, EDGE=0xff504063, WHITE=0xfff7f2ff, MUTED=0xffb9b1cd, PURPLE=0xffa775f4;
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
    private final ExecutorService homeIo=Executors.newFixedThreadPool(2);
    private int homeRefreshAttempts=0;private final java.util.Set<String> continueTried=new java.util.HashSet<>();
    private final java.util.Map<String,JSONObject> continueEnriched=new java.util.HashMap<>();
    // Catalog gets its own pool: a slow home/profile/settings call on the
    // shared single thread used to queue Filmes/Séries behind it with no
    // deadline, which read as "Carregando catálogo autorizado…" forever.
    private final ExecutorService catalogIo=Executors.newFixedThreadPool(4);private Future<?> catalogTask;private Runnable catalogWatchdog;
    private final Handler main=new Handler(Looper.getMainLooper());private NativeTokenStore store;private NativeImages images;private NativeOta ota;
    private NativeApi.Session session;
    private NativeProfiles profiles;private String profile="principal";private final String presenceId=UUID.randomUUID().toString().replace("-","");
    // "Quem vai assistir?" full screen after login: picker stays until a
    // profile is chosen (last one highlighted, never skipped).
    private boolean profilePickerVisible=false,profileChosen=false;private String pickerSignature="",pickerNote="";
    private long cacheCreated=0;private boolean validatingSession;private boolean settingsBusy,refreshingPlaylist;private final Runnable revalidateTick=new Runnable(){public void run(){if(session!=null){verifySession();main.postDelayed(this,90000);}}};
    private long lastProgress=0;private JSONObject playing;private NativeApi.Session playingSession;private String playingProfile="";
    private final Runnable presenceTick=new Runnable(){public void run(){final NativeApi.Session s=session;final String p=profile;if(s!=null&&profiles!=null){io.submit(()->{try{JSONObject r=api.profilePresence(s,p,presenceId,"heartbeat");if(!r.optBoolean("active"))api.profilePresence(s,p,presenceId,"claim");}catch(Exception ignored){}});main.postDelayed(this,45000);}}};private String mac="",tab="home",category="",categoryKey="",categoryName="Todos",query="";
    private int after=0,generation=0,catalogTotal=-1;private final java.util.ArrayList<Integer> pageStack=new java.util.ArrayList<>();private boolean busy=false,tv;private JSONArray categories=new JSONArray();
    private final android.util.LruCache<String,JSONObject> pages=new android.util.LruCache<>(24);private JSONObject[] cachedHome;private long cachedHomeAt=0;
    private final java.util.Map<String,Long> pageTimes=new java.util.HashMap<>();
    private void clearCatalogCache(){pages.evictAll();pageTimes.clear();cachedHome=null;cachedHomeAt=0;catalogTotal=-1;cacheCreated=System.currentTimeMillis();}
    private void putPage(String key,JSONObject page){pages.put(key,page);pageTimes.put(key,System.currentTimeMillis());}
    private void putDiskPage(String key,JSONObject page){pages.put(key,page);
        pageTimes.put(key,page.optLong("_wv_at",0));}
    /** Profile switch keeps the (family-filtered) Home snapshot: only
     *  Continue/favorites are per-profile and re-enrich on render. */
    private void clearCatalogCacheKeepHome(){pages.evictAll();pageTimes.clear();catalogTotal=-1;cacheCreated=System.currentTimeMillis();}
    // First page + categories survive relaunch (same revision/profile/
    // parental scope only) so Filmes/Séries/Ao vivo open instantly and
    // then refresh; purged on logout/session loss. Never adult-filtered
    // content beyond what the server already sent for this scope.
    private String diskKey(String family){return session==null?"":family+"|"+session.revision+"|"+profile+"|"+(session.parentalUnlocked()?"u":"f");}
    private void persistFirstPage(String family,JSONObject page){
        try{JSONObject copy=new JSONObject(page.toString());
            copy.put("_wv_at",System.currentTimeMillis());
            String raw=copy.toString();if(raw.length()>524288)return;
            getSharedPreferences("wv_catalog_cache",MODE_PRIVATE).edit().putString(diskKey(family),raw).apply();
        }catch(Exception ignored){}}
    private JSONObject diskFirstPage(String family){
        try{String raw=getSharedPreferences("wv_catalog_cache",MODE_PRIVATE).getString(diskKey(family),null);
            return raw==null?null:new JSONObject(raw);
        }catch(Exception ignored){return null;}}
    // Home (Top 10 filmes + séries) also survives relaunch, keyed only
    // by playlist revision: same revision paints instantly with zero
    // catalog requests inside the fresh window; a new revision is a
    // miss and runs the first-sync stages. Continue comes from the
    // persisted profile records (see persistProfilesCache).
    private boolean firstSync=false;private int syncStep=0;
    private void persistHome(JSONObject[] payload){
        if(session==null||payload==null||payload.length<2)return;
        try{JSONObject wrap=NativeApi.json("at",System.currentTimeMillis(),
                "movie",payload[0],"series",payload[1]);
            String raw=wrap.toString();if(raw.length()>1048576)return;
            getSharedPreferences("wv_catalog_cache",MODE_PRIVATE).edit()
                .putString("home|"+session.revision,raw).apply();
        }catch(Exception ignored){}}
    private boolean restoreDiskHome(){
        if(session==null||cachedHome!=null)return cachedHome!=null;
        try{String raw=getSharedPreferences("wv_catalog_cache",MODE_PRIVATE)
                .getString("home|"+session.revision,null);
            if(raw==null)return false;
            JSONObject wrap=new JSONObject(raw);
            JSONObject movie=wrap.optJSONObject("movie"),series=wrap.optJSONObject("series");
            if(movie==null||series==null)return false;
            cachedHome=new JSONObject[]{movie,series};
            cachedHomeAt=wrap.optLong("at",0);
            return true;
        }catch(Exception ignored){return false;}}
    /** Drop snapshots of other revisions so a changed list never
     *  resurrects and storage stays bounded. */
    private void pruneDiskCache(){
        if(session==null)return;
        try{android.content.SharedPreferences prefs=
                getSharedPreferences("wv_catalog_cache",MODE_PRIVATE);
            android.content.SharedPreferences.Editor edit=prefs.edit();
            for(String key:prefs.getAll().keySet())
                if(!key.contains("|"+session.revision+"|")
                        &&!key.endsWith("|"+session.revision))edit.remove(key);
            edit.apply();
        }catch(Exception ignored){}}
    private void purgeDiskCache(){try{getSharedPreferences("wv_catalog_cache",MODE_PRIVATE).edit().clear().apply();}catch(Exception ignored){}}
    private String pageKey(String family,String category,String key,String q,int page){return pageKey(family,category,key,q,page,sortOrder(family));}
    private String pageKey(String family,String category,String key,String q,int page,String order){return new JSONArray().put(session.revision).put(family).put(category).put(key).put(q).put(page).put(order).toString();}
    // Organizar: chosen order per family, only values the backend
    // accepts (NativeParity.sortOptions); part of every cache key.
    private final java.util.Map<String,String> sortOrders=new java.util.HashMap<>();
    private String pendingSortOrder="";
    private String sortOrder(String family){
        String mode=session==null?"m3u":session.mode;
        String chosen=sortOrders.get(family);
        if(chosen==null){try{chosen=getSharedPreferences("wv_sort",MODE_PRIVATE)
            .getString(family,null);}catch(Exception ignored){}
            if(chosen!=null)sortOrders.put(family,chosen);}
        return NativeParity.validOrder(family,mode,chosen);
    }
    private void saveSortOrder(String family,String value){
        sortOrders.put(family,value);
        try{getSharedPreferences("wv_sort",MODE_PRIVATE).edit()
            .putString(family,value).apply();}catch(Exception ignored){}}
    private LinearLayout root,mainArea,nav;private TextView message;private boolean activationVisible=false;
    // While the login screen is up, re-check activation/list readiness so
    // panel linking + activation opens the app by itself, fields intact.
    private final Runnable activationPoll=new Runnable(){public void run(){if(session==null&&activationVisible&&!busy&&!isFinishing())connect(false,true);}};private GridView grid;private JSONArray data=new JSONArray();
    private boolean collectionOpen=false;private JSONObject livePreviewItem;private TextView livePreviewGuide,livePreviewNext,livePreviewTitle,livePreviewCategory;private ImageView livePreviewArt;private android.widget.ProgressBar livePreviewBar;private Button livePreviewWatch;private JSONArray liveGuideRows=new JSONArray();private JSONArray liveGuideDays=new JSONArray();
    // Nav inferior (captura de referência): 5 destinos fixos
    // Início/Ao vivo/Filmes/Séries/Futebol, ativo em pill roxo.
    // "Minha lista" continua aba real, acessível pelo avatar e
    // pelas Configurações — não ocupa a barra.
    private final String[] tabs={"home","live","movie","series","sport"};private final String[] labels={"Início","Ao vivo","Filmes","Séries","Futebol"};
    private final String[] tabIcons={"⌂","▶","▣","☰","⚽"};
    // IDs estáveis p/ cadeia D-pad header/nav <-> hero (TV).
    private final int heroWatchId=View.generateViewId(),heroInfoId=View.generateViewId(),heroHeartId=View.generateViewId();
    private final int[] heroDotIds=new int[8];private int activeNavId=View.NO_ID;
    {for(int i=0;i<heroDotIds.length;i++)heroDotIds[i]=View.generateViewId();}
    private TextView clockView,titleClockView;
    private final Runnable clockTick=new Runnable(){public void run(){
        if(session!=null){String label=clockLabel();
            if(clockView!=null)clockView.setText(label);
            if(titleClockView!=null)titleClockView.setText(label);
            main.postDelayed(this,15000);}}};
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
        if(session==null||!"home".equals(tab)||heroHolder==null||heroItems.size()<2)return;
        if(System.currentTimeMillis()>=heroPausedUntil&&!heroHolder.hasFocus()&&!isFinishing()){
            heroIndex=NativeParity.heroNext(heroIndex,heroItems.size(),1);renderHero();}
        main.postDelayed(this,6000);}};
    private final java.util.Map<String,JSONObject> collectionEnriched=new java.util.HashMap<>();
    private final java.util.Set<String> collectionTried=new java.util.HashSet<>();
    interface Work<T>{T run()throws Exception;}interface Done<T>{void done(T value);}interface IntAction{void run(int value);}
    @Override public void onCreate(Bundle state){super.onCreate(state);tv=isTv();if(tv)setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE);store=new NativeTokenStore(this);images=new NativeImages(this);ota=new NativeOta(this);mac=DeviceMac.resolve(this);showActivation(store.paused()?"Sessão local encerrada. Verifique a ativação para entrar novamente.":"Verificando acesso autorizado…");if(!store.paused())connect(false);}
    // OTA: verifica ao abrir/retomar (throttle interno) e em fundo
    // enquanto aberto; prompt/download nunca bloqueiam a abertura.
    @Override protected void onResume(){super.onResume();if(ota!=null)ota.onForeground();}
    @Override protected void onPause(){if(ota!=null)ota.onBackground();super.onPause();}
    private boolean isTv(){UiModeManager u=(UiModeManager)getSystemService(Context.UI_MODE_SERVICE);return (u!=null&&u.getCurrentModeType()==Configuration.UI_MODE_TYPE_TELEVISION)||NativeDisplay.fire(Build.MANUFACTURER,Build.MODEL)||getPackageManager().hasSystemFeature("android.software.leanback");}
    private int dp(float n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private int widthDp(){return getResources().getConfiguration().screenWidthDp;}
    private int columns(){int c=NativeDisplay.columns(widthDp(),tv);return NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL)?Math.min(4,c):c;}
    private TextView text(String value,int size,int color,boolean bold){TextView v=new TextView(this);v.setText(value);v.setTextColor(color);v.setTextSize(size);v.setTextIsSelectable(false);if(bold)v.setTypeface(Typeface.DEFAULT,Typeface.BOLD);return v;}
    private GradientDrawable bg(int fill,int stroke,int radius){GradientDrawable b=new GradientDrawable();b.setColor(fill);b.setCornerRadius(dp(radius));if(stroke!=0)b.setStroke(dp(1),stroke);return b;}
    private StateListDrawable selectable(boolean active){
        StateListDrawable d=new StateListDrawable();
        GradientDrawable focus=bg(0xff422668,WHITE,12);focus.setStroke(dp(tv?3:2),WHITE);
        d.addState(new int[]{android.R.attr.state_focused},focus);
        d.addState(new int[]{android.R.attr.state_pressed},bg(0xff503080,PURPLE,12));
        GradientDrawable normal=active?new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,new int[]{0xff6338a7,0xff8851ce}):bg(PANEL,EDGE,12);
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
        b.setTextSize(tv?17:13);b.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
        b.setMinHeight(dp(48));b.setMinimumHeight(dp(48));b.setMinWidth(0);b.setMinimumWidth(0);
        b.setPadding(dp(10),dp(5),dp(10),dp(5));b.setBackground(selectable(active));
        b.setOnClickListener(v->click.run());if(tv)b.setFocusableInTouchMode(true);return b;
    }
    private LinearLayout linear(int direction){LinearLayout l=new LinearLayout(this);l.setOrientation(direction);return l;}
    // Sem linha lateral de subir/descer em nenhuma tela (pedido do
    // Kauan): rolagem continua por toque/D-pad, barra invisível.
    private ScrollView scrollView(){ScrollView v=new ScrollView(this);
        v.setVerticalScrollBarEnabled(false);v.setHorizontalScrollBarEnabled(false);
        v.setOverScrollMode(View.OVER_SCROLL_NEVER);return v;}
    private HorizontalScrollView hScrollView(){HorizontalScrollView v=new HorizontalScrollView(this);
        v.setVerticalScrollBarEnabled(false);v.setHorizontalScrollBarEnabled(false);
        v.setOverScrollMode(View.OVER_SCROLL_NEVER);return v;}
    private void gap(LinearLayout l,int height){View g=new View(this);l.addView(g,new LinearLayout.LayoutParams(1,dp(height)));}
    private void padding(View v,int n){v.setPadding(dp(n),dp(n),dp(n),dp(n));}
    private void buildRoot(){root=linear(LinearLayout.VERTICAL);root.setBackgroundColor(BG);
        // Home: arte do hero encosta no topo (só o inset da status
        // bar); o header flutua SOBRE a arte, sem empurrá-la.
        boolean homeHero=session!=null&&"home".equals(tab)&&!profilePickerVisible;
        int topPad=homeHero?0:12;
        root.setPadding(dp(14),dp(topPad),dp(14),dp(10));
        root.setOnApplyWindowInsetsListener((v,insets)->{v.setPadding(dp(14)+insets.getSystemWindowInsetLeft(),dp(topPad)+insets.getSystemWindowInsetTop(),dp(14)+insets.getSystemWindowInsetRight(),dp(10)+insets.getSystemWindowInsetBottom());return insets;});
        setContentView(root);root.requestApplyInsets();}
    private void brand(LinearLayout where){
        TextView name=text("WhoVision",NativeParity.headerLogoSp(widthDp(),tv),WHITE,true);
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
    private TextView fieldLabel(String value){
        TextView v=text(value.toUpperCase(java.util.Locale.forLanguageTag("pt-BR")),11,PURPLE,true);
        if(Build.VERSION.SDK_INT>=21)v.setLetterSpacing(0.18f);
        v.setPadding(dp(4),0,0,dp(6));return v;
    }
    private TextView footerLink(String title,Runnable click){
        TextView v=text(title,12,0xff8d84a8,false);v.setGravity(Gravity.CENTER);
        v.setPadding(dp(10),dp(12),dp(10),dp(12));v.setFocusable(true);
        StateListDrawable bgd=new StateListDrawable();
        bgd.addState(new int[]{android.R.attr.state_focused},bg(0x66422668,PURPLE,10));
        bgd.addState(new int[]{},bg(0x00000000,0,10));v.setBackground(bgd);
        if(tv)v.setFocusableInTouchMode(true);
        v.setOnClickListener(x->click.run());return v;
    }
    private void showActivation(String state){
        activationVisible=true;profilePickerVisible=false;main.removeCallbacks(activationPoll);main.postDelayed(activationPoll,5000);buildRoot();
        // Fundo cinematografico: degrade profundo + vinheta roxa da marca.
        GradientDrawable cinema=new GradientDrawable(GradientDrawable.Orientation.TL_BR,
            new int[]{0xff1b1030,0xff090910,0xff05050a});
        root.setBackground(cinema);
        ScrollView scroll=scrollView();scroll.setFillViewport(true);
        LinearLayout box=linear(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);box.setPadding(dp(6),dp(18),dp(6),dp(18));
        scroll.addView(box,new ViewGroup.LayoutParams(-1,-1));
        root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        int formWidth=Math.min(getResources().getDisplayMetrics().widthPixels-dp(36),dp(tv?560:500));
        LinearLayout form=linear(LinearLayout.VERTICAL);form.setGravity(Gravity.CENTER_HORIZONTAL);
        // Brilho radial atras da logomarca grande centralizada.
        android.widget.FrameLayout halo=new android.widget.FrameLayout(this);
        GradientDrawable glow=new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
            new int[]{0x558851ce,0x008851ce});
        glow.setGradientType(GradientDrawable.RADIAL_GRADIENT);
        glow.setGradientRadius(dp(tv?340:230));
        View glowView=new View(this);glowView.setBackground(glow);
        halo.addView(glowView,new android.widget.FrameLayout.LayoutParams(-1,dp(tv?190:150)));
        TextView logo=text("WhoVision",tv?68:widthDp()<350?42:52,WHITE,true);
        SpannableString logoText=new SpannableString("WhoVision");
        logoText.setSpan(new ForegroundColorSpan(WHITE),0,3,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        logoText.setSpan(new ForegroundColorSpan(PURPLE),3,9,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        logo.setText(logoText);logo.setTypeface(Typeface.create("sans-serif-black",Typeface.BOLD_ITALIC));
        logo.setGravity(Gravity.CENTER);logo.setSingleLine(true);logo.setIncludeFontPadding(false);
        if(Build.VERSION.SDK_INT>=21)logo.setLetterSpacing(-0.02f);
        android.widget.FrameLayout.LayoutParams logoP=new android.widget.FrameLayout.LayoutParams(-2,-2);
        logoP.gravity=Gravity.CENTER;halo.addView(logo,logoP);
        form.addView(halo,new LinearLayout.LayoutParams(-1,-2));
        TextView tagline=text("AO VIVO  ·  FILMES  ·  SÉRIES",tv?13:11,MUTED,true);
        tagline.setGravity(Gravity.CENTER);
        if(Build.VERSION.SDK_INT>=21)tagline.setLetterSpacing(0.32f);
        form.addView(tagline,new LinearLayout.LayoutParams(-1,-2));gap(form,tv?30:24);
        // Card de vidro fosco com provedor/usuario/senha/MAC.
        LinearLayout card=linear(LinearLayout.VERTICAL);
        GradientDrawable glass=new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
            new int[]{0xd92a2140,0xd9140f24});
        glass.setCornerRadius(dp(24));glass.setStroke(dp(1),0x80504063);
        card.setBackground(glass);
        if(Build.VERSION.SDK_INT>=21)card.setElevation(dp(12));
        card.setPadding(dp(22),dp(22),dp(22),dp(20));
        EditText provider=loginField("Provedor ou código",false);
        EditText username=loginField("Usuário",false);
        EditText password=loginField("Senha",true);
        provider.setContentDescription("Provedor ou código do provedor");
        username.setContentDescription("Usuário da lista");
        password.setContentDescription("Senha da lista");
        card.addView(fieldLabel("Provedor"));card.addView(provider,new LinearLayout.LayoutParams(-1,dp(56)));gap(card,12);
        card.addView(fieldLabel("Usuário"));card.addView(username,new LinearLayout.LayoutParams(-1,dp(56)));gap(card,12);
        card.addView(fieldLabel("Senha"));
        LinearLayout passRow=linear(LinearLayout.HORIZONTAL);
        passRow.addView(password,new LinearLayout.LayoutParams(0,dp(56),1));
        Button eye=button("◉",false,()->{
            boolean hidden=(password.getInputType()&android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD)!=0
                &&(password.getInputType()&android.text.InputType.TYPE_MASK_VARIATION)==android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD;
            password.setInputType(android.text.InputType.TYPE_CLASS_TEXT|(hidden
                ?android.text.InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD
                :android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD));
            password.setSelection(password.getText().length());
        });
        eye.setContentDescription("Mostrar ou ocultar senha");
        LinearLayout.LayoutParams eyeP=new LinearLayout.LayoutParams(dp(58),dp(56));eyeP.leftMargin=dp(8);
        passRow.addView(eye,eyeP);card.addView(passRow);gap(card,16);
        // MAC fixo em chip: toque copia, para vincular rapido no painel.
        TextView macText=text(mac.isEmpty()?"MAC indisponível":"MAC  "+mac+"   ⧉ Copiar",widthDp()<350?12:14,WHITE,true);
        macText.setSingleLine(true);
        macText.setGravity(Gravity.CENTER);macText.setTypeface(Typeface.MONOSPACE,Typeface.BOLD);
        macText.setPadding(dp(14),dp(9),dp(14),dp(9));
        StateListDrawable chip=new StateListDrawable();
        chip.addState(new int[]{android.R.attr.state_focused},bg(0xcc422668,WHITE,999));
        chip.addState(new int[]{},bg(0x80140f24,0x66504063,999));
        macText.setBackground(chip);macText.setFocusable(true);
        if(tv)macText.setFocusableInTouchMode(true);
        macText.setContentDescription("MAC fixo deste aparelho: "+mac+". Toque para copiar.");
        macText.setOnClickListener(v->{
            android.content.ClipboardManager clip=(android.content.ClipboardManager)getSystemService(Context.CLIPBOARD_SERVICE);
            if(clip!=null){clip.setPrimaryClip(android.content.ClipData.newPlainText("MAC WhoVision",mac));
                Toast.makeText(this,"MAC copiado",Toast.LENGTH_SHORT).show();}
        });
        LinearLayout macRow=linear(LinearLayout.HORIZONTAL);macRow.setGravity(Gravity.CENTER);
        macRow.addView(macText);card.addView(macRow);gap(card,14);
        message=text(state,14,MUTED,false);message.setGravity(Gravity.CENTER);
        message.setLineSpacing(0,1.25f);card.addView(message);gap(card,16);
        Button[] submitRef=new Button[1];
        Button submit=button("Entrar",true,()->providerLogin(provider,username,password,submitRef[0]));
        submitRef[0]=submit;submit.setTextSize(tv?19:17);
        if(Build.VERSION.SDK_INT>=21)submit.setLetterSpacing(0.04f);
        card.addView(submit,new LinearLayout.LayoutParams(-1,dp(58)));
        form.addView(card,new LinearLayout.LayoutParams(-1,-2));gap(form,20);
        // Opcoes secundarias: rodape bem discreto, sem competir com o Entrar.
        LinearLayout footer=linear(LinearLayout.HORIZONTAL);footer.setGravity(Gravity.CENTER);
        TextView haveAccess=footerLink("Já tenho acesso",()->connect(true));
        footer.addView(haveAccess);
        TextView dot=text("·",12,0xff8d84a8,false);dot.setGravity(Gravity.CENTER);footer.addView(dot);
        TextView recover=footerLink("Recuperar acesso",this::recoveryRestoreDialog);
        footer.addView(recover);
        form.addView(footer,new LinearLayout.LayoutParams(-1,-2));
        box.addView(form,new LinearLayout.LayoutParams(formWidth,-2));
        // Ordem de foco D-pad deterministica na TV/Fire.
        provider.setId(View.generateViewId());username.setId(View.generateViewId());
        password.setId(View.generateViewId());eye.setId(View.generateViewId());
        macText.setId(View.generateViewId());submit.setId(View.generateViewId());
        haveAccess.setId(View.generateViewId());recover.setId(View.generateViewId());
        provider.setNextFocusDownId(username.getId());
        username.setNextFocusDownId(password.getId());
        password.setNextFocusDownId(submit.getId());
        password.setNextFocusRightId(eye.getId());
        eye.setNextFocusDownId(macText.getId());
        macText.setNextFocusDownId(submit.getId());
        // Rodape alcancavel no D-pad (antes so por busca de foco).
        submit.setNextFocusDownId(haveAccess.getId());
        haveAccess.setNextFocusRightId(recover.getId());
        haveAccess.setNextFocusUpId(submit.getId());
        recover.setNextFocusLeftId(haveAccess.getId());
        recover.setNextFocusUpId(submit.getId());
        provider.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_NEXT);
        username.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_NEXT);
        password.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_DONE);
        password.setOnEditorActionListener((v,action,event)->{
            if(action==android.view.inputmethod.EditorInfo.IME_ACTION_DONE){
                submit.performClick();return true;}return false;});
        if(tv)provider.requestFocus();
    }
    private void providerLogin(EditText provider,EditText username,EditText password,Button submit){
        if(busy||session!=null)return;
        String code=provider.getText().toString().trim();
        String user=username.getText().toString().trim();
        String pass=password.getText().toString();
        if(code.isEmpty()){message.setText("Informe o código do provedor ou o DNS da sua lista.");provider.requestFocus();return;}
        if(user.trim().isEmpty()){message.setText("Informe o usuário da sua lista.");username.requestFocus();return;}
        if(pass.isEmpty()){message.setText("Informe a senha da sua lista.");password.requestFocus();return;}
        // Re-mask on submit: preserving the value is not displaying it.
        password.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);
        store.resume();busy=true;submit.setEnabled(false);submit.setText("Conectando…");
        message.setText("Etapa: verificando servidores do provedor…");
        final int mark=++generation;
        io.submit(()->{
            try{
                String token=api.providerLogin(mac,code,user,pass,
                    stage->main.post(()->{if(mark==generation&&message!=null)message.setText(stage);}));
                main.post(()->{
                    if(mark!=generation||isFinishing())return;
                    password.setText("");busy=false;store.save(token);store.resume();
                    message.setText("Lista encontrada! Carregando…");connect(true);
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
                    message.setText(failure.message);
                    if("provider".equals(failure.focus))provider.requestFocus();
                    else if("username".equals(failure.focus))username.requestFocus();
                    else if("password".equals(failure.focus))password.requestFocus();
                    else submit.requestFocus();
                    main.removeCallbacks(activationPoll);main.postDelayed(activationPoll,5000);
                });
            }
        });
    }
    private void connect(boolean explicit){connect(explicit,false);}
    private void connect(boolean explicit,boolean quiet){if(busy)return;if(explicit)store.resume();else if(store.paused())return;final int mark=++generation;busy=true;if(message!=null&&!quiet)message.setText(NativeParity.syncStageLabel(1,""));io.submit(()->{try{NativeApi.Session s;String cached=store.read();if(!cached.isEmpty()){try{s=api.status(mac,cached);}catch(NativeApi.ApiError e){if(e.status!=401)throw e;store.clear();s=api.open(mac);}}else s=api.open(mac);final NativeApi.Session done=s;main.post(()->{if(mark!=generation||isFinishing())return;busy=false;session=done;main.removeCallbacks(activationPoll);clearCatalogCache();pruneDiskCache();firstSync=!restoreDiskHome();syncStep=1;store.resume();store.save(done.token);images.scope(done.revision);tab="home";category="";query="";profileChosen=false;refreshProfiles(true);main.removeCallbacks(revalidateTick);main.postDelayed(revalidateTick,90000);});}catch(Exception e){final String state=activationMessage(e);final boolean retry=activationRetryable(e);main.post(()->{if(mark!=generation||isFinishing())return;busy=false;session=null;if(activationVisible&&message!=null){message.setText(state);if(retry){main.removeCallbacks(activationPoll);main.postDelayed(activationPoll,5000);}}else{images.clear();showActivation(state);if(retry){main.removeCallbacks(activationPoll);main.postDelayed(activationPoll,5000);}}});}});}
    private void verifySession(){
        final NativeApi.Session previous=session;if(previous==null||validatingSession)return;validatingSession=true;
        io.submit(()->{try{NativeApi.Session next=api.status(mac,previous.token,false);main.post(()->{validatingSession=false;if(session!=previous||isFinishing())return;if(!previous.revision.equals(next.revision)||!previous.mode.equals(next.mode)){
            generation++;busy=false;refreshingPlaylist=false;session=next;clearCatalogCache();pruneDiskCache();firstSync=!restoreDiskHome();syncStep=1;profiles=null;profile="principal";images.scope(next.revision);tab="home";category="";categoryKey="";categoryName="Todos";query="";after=0;profileChosen=false;refreshProfiles(true);
        }});}catch(NativeApi.ApiError e){main.post(()->{validatingSession=false;if(session!=previous||isFinishing())return;if(e.status==401||e.status==403||e.status==409){generation++;busy=false;refreshingPlaylist=false;session=null;clearCatalogCache();profiles=null;images.clear();if(e.status==401)store.clear();main.removeCallbacks(presenceTick);showActivation(activationMessage(e));}});}catch(Exception e){main.post(()->validatingSession=false);}});
    }
    private boolean activationRetryable(Exception e){
        if(e instanceof NativeApi.ApiError){NativeApi.ApiError a=(NativeApi.ApiError)e;
            return "pending".equals(a.state)||"waiting".equals(a.state)||a.status==404||a.status==429||a.status>=500;}
        return true;}
    private String activationMessage(Exception e){
        if(e instanceof NativeApi.ApiError){NativeApi.ApiError a=(NativeApi.ApiError)e;
            String items=a.itemsCount>0?" ("+String.format(java.util.Locale.forLanguageTag("pt-BR"),"%,d",a.itemsCount)+" itens"+("ready_partial".equals(a.playlistStatus)?", prévia disponível, indexando em segundo plano":"")+")":"";
            switch(a.state){
                case "expired":return "Licença vencida. Consulte o painel ou entre com código do provedor, usuário e senha.";
                case "blocked":return "Dispositivo bloqueado no painel.";
                case "pending":
                    if(a.playlistLinked)return "Lista vinculada a este aparelho"+items+". Falta ativar a licença no painel — assim que ativar, o app entra sozinho. Ou entre com código do provedor, usuário e senha.";
                    return "Aguardando ativação no painel. Assim que ativar, o app entra sozinho.";
                case "waiting":
                    if(a.playlistLinked)return "Lista vinculada"+items+", preparando o catálogo. O app entra sozinho quando ficar pronta.";
                    return "Aguardando lista de reprodução. Vincule uma lista no painel ou entre com código do provedor, usuário e senha.";}
            if(a.status==404)return "MAC ainda não vinculado. Vincule no painel ou entre com código do provedor, usuário e senha — o app entra sozinho ao vincular.";
            if(a.status==429)return "Aguarde alguns instantes; verificando novamente sozinho…";}
        return "Não foi possível confirmar o acesso ou a lista. Verificando novamente sozinho…";}
    private void showShell(){
        activationVisible=false;profilePickerVisible=false;main.removeCallbacks(activationPoll);buildRoot();
        boolean home="home".equals(tab)&&!collectionOpen;
        // Header da captura: logomarca à esquerda, busca e avatar à
        // direita. Na Home ele flutua SOBRE a arte do hero (sem faixa
        // separada empurrando o conteúdo); nas demais abas é a faixa
        // do topo. Relógio+data só na TV; Configurações e Minha lista
        // vivem no menu do avatar.
        LinearLayout header=linear(LinearLayout.HORIZONTAL);header.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout name=linear(LinearLayout.VERTICAL);brand(name);
        header.addView(name,new LinearLayout.LayoutParams(0,-2,1));
        int headerButton=NativeParity.headerButtonDp(widthDp(),tv);
        clockView=null;
        if(tv){
            clockView=text(clockLabel(),16,WHITE,true);
            clockView.setGravity(Gravity.CENTER);clockView.setIncludeFontPadding(false);
            clockView.setSingleLine(true);clockView.setContentDescription("Relógio e data");
            LinearLayout.LayoutParams clockParams=new LinearLayout.LayoutParams(
                dp(NativeParity.headerClockWidthDp(widthDp(),tv)),dp(48));
            clockParams.rightMargin=dp(6);header.addView(clockView,clockParams);
        }
        main.removeCallbacks(clockTick);main.postDelayed(clockTick,15000);
        Button global=button("⌕",false,this::globalSearchDialog);
        global.setBackground(navBg(false));
        global.setContentDescription("Buscar em todo o catálogo");
        global.setTextSize(tv?20:19);global.setPadding(0,0,0,0);
        LinearLayout.LayoutParams searchParams=new LinearLayout.LayoutParams(dp(headerButton),dp(48));
        searchParams.rightMargin=dp(6);header.addView(global,searchParams);
        String profileLabel=profiles==null?"Perfil":profiles.names.get(profile);
        if(profileLabel==null)profileLabel="Perfil";
        String initial=profileLabel.trim().isEmpty()?"P":profileLabel.trim().substring(0,1).toUpperCase(java.util.Locale.forLanguageTag("pt-BR"));
        final String avatarLabel=profileLabel;
        Button avatar=button(initial,true,()->avatarMenu(avatarLabel));
        avatar.setContentDescription("Perfil · "+profileLabel+". Minha lista, trocar perfil e configurações");
        avatar.setTextSize(tv?18:16);avatar.setPadding(0,0,0,0);
        header.addView(avatar,new LinearLayout.LayoutParams(dp(headerButton),dp(48)));
        // Nav: 5 destinos SEMPRE visíveis. Mobile: barra inferior
        // fixa, ícone sobre rótulo. TV: fileira no topo (sobre o hero
        // na Home) com cadeia D-pad. Só o ativo ganha o pill roxo;
        // Minha lista (via avatar) não acende destino nenhum.
        nav=linear(LinearLayout.HORIZONTAL);nav.setClipChildren(true);
        nav.setBackground(home&&tv?bg(0xcc181424,EDGE,18):bg(PANEL,EDGE,18));
        nav.setPadding(dp(2),dp(4),dp(2),dp(4));
        int activeNav=-1;
        for(int i=0;i<tabs.length;i++){final String t=tabs[i];if(tab.equals(t))activeNav=i;
            boolean active=tab.equals(t);
            LinearLayout item=linear(NativeParity.navStacked(widthDp(),tv)?LinearLayout.VERTICAL:LinearLayout.HORIZONTAL);
            item.setGravity(Gravity.CENTER);item.setFocusable(true);item.setClickable(true);
            if(tv)item.setFocusableInTouchMode(true);
            item.setBackground(navBg(active));item.setId(View.generateViewId());
            item.setContentDescription(labels[i]);item.setPadding(dp(1),dp(3),dp(1),dp(3));
            TextView icon=text(tabIcons[i],tv?17:19,active?WHITE:MUTED,true);
            icon.setGravity(Gravity.CENTER);icon.setSingleLine(true);icon.setIncludeFontPadding(false);
            TextView label=text(NativeParity.navDisplayLabel(labels[i],tv),
                NativeParity.navLabelSp(widthDp(),tv),active?WHITE:MUTED,active);
            label.setGravity(Gravity.CENTER);label.setIncludeFontPadding(false);
            label.setMaxLines(1);label.setSingleLine(true);
            if(!tv){item.addView(icon);
                item.addView(label,new LinearLayout.LayoutParams(-1,dp(20)));}
            else{LinearLayout.LayoutParams ip=new LinearLayout.LayoutParams(-2,-2);ip.rightMargin=dp(7);item.addView(icon,ip);item.addView(label);}
            item.setOnClickListener(v->switchTab(t));
            nav.addView(item,new LinearLayout.LayoutParams(0,dp(tv?52:58),1));}
        for(int i=0;i<nav.getChildCount();i++){View child=nav.getChildAt(i);
            child.setNextFocusLeftId(nav.getChildAt(Math.max(0,i-1)).getId());
            child.setNextFocusRightId(nav.getChildAt(Math.min(nav.getChildCount()-1,i+1)).getId());
            if(tv&&home)child.setNextFocusDownId(heroWatchId);}
        activeNavId=activeNav>=0?nav.getChildAt(activeNav).getId():View.NO_ID;
        if(tv){global.setNextFocusDownId(activeNavId);avatar.setNextFocusDownId(activeNavId);}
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
                new int[]{0x66090510,0x1a090510,0x00090510}));
            overlay.addView(header);
            if(tv){gap(overlay,8);overlay.addView(nav);}
            android.widget.FrameLayout.LayoutParams overlayParams=
                new android.widget.FrameLayout.LayoutParams(-1,-2);
            overlayParams.gravity=Gravity.TOP;
            // Sangra até as bordas, alinhando logo/avatar com as rails.
            overlayParams.leftMargin=-dp(12);overlayParams.rightMargin=-dp(12);
            overlay.setPadding(dp(14),dp(8),dp(14),dp(tv?10:14));
            stage.addView(overlay,overlayParams);
            root.addView(stage,new LinearLayout.LayoutParams(-1,0,1));
        }else{
            root.addView(header);gap(root,8);
            if(tv){root.addView(nav);gap(root,8);}
            root.addView(mainArea,new LinearLayout.LayoutParams(-1,0,1));
        }
        if(!tv){gap(root,8);root.addView(nav);}
        if(tv&&activeNav>=0)nav.getChildAt(activeNav).requestFocus();
    }
    private void switchTab(String next){if(session==null)return;collectionOpen=false;generation++;busy=false;if(!"home".equals(next))main.removeCallbacks(heroTick);if(!tab.equals(next)){tab=next;category="";categoryKey="";categoryName="Todos";query="";after=0;pageStack.clear();categories=new JSONArray();}showShell();load();}
    // ---- "Quem vai assistir?" (tela cheia pos-login, modelo da referencia) ----
    private String lastProfile(){try{return getSharedPreferences("wv_profiles",MODE_PRIVATE).getString("last","principal");}catch(Exception e){return "principal";}}
    private void saveLastProfile(String id){try{getSharedPreferences("wv_profiles",MODE_PRIVATE).edit().putString("last",id).apply();}catch(Exception ignored){}}
    private void persistProfilesCache(NativeProfiles fresh){
        if(session==null||fresh==null)return;
        try{JSONObject cache=NativeApi.json("account",fresh.account,"records",fresh.cacheRecords());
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
        if(choose){if(profiles==null)profiles=cachedProfiles();pickerNote="";showProfilePicker();}
        io.submit(()->{try{NativeProfiles fresh=new NativeProfiles(api.profileCloud(s,null));main.post(()->{if(session!=s||isFinishing())return;
            boolean changed=!profilesSignature(fresh).equals(profilesSignature(profiles));
            profiles=fresh;persistProfilesCache(fresh);
            if(!fresh.names.containsKey(profile))profile="principal";
            if(profilePickerVisible){pickerNote="";if(changed||pickerSignature.isEmpty())showProfilePicker();}
            else if(choose){showProfilePicker();}
            else if(fresh.names.containsKey(profile)){main.removeCallbacks(presenceTick);main.postDelayed(presenceTick,45000);if(!busy&&"home".equals(tab)&&cachedHome!=null){showShell();renderHome(cachedHome);}}
        });}catch(Exception e){main.post(()->{if(session!=s||isFinishing())return;
            if(profilePickerVisible){
                if(profiles==null){pickerNote="error";showProfilePicker();}
                else{pickerNote="Perfis salvos neste aparelho. Sem sincronização agora — o catálogo abre normalmente.";showProfilePicker();}
            }else if(!choose){Toast.makeText(this,"Perfis na nuvem indisponíveis. Catálogo acessível; histórico não será alterado.",Toast.LENGTH_LONG).show();}
        });}});
    }
    private void profileDialog(){refreshProfiles(true);}
    /** Menu do avatar (header so busca+avatar): trocar/gerenciar
     *  perfis e Configuracoes continuam a um toque, sem botao extra. */
    private void avatarMenu(String profileLabel){
        String[] options={"Minha lista","Trocar perfil","Gerenciar perfis","Configurações"};
        new AlertDialog.Builder(this).setTitle("Perfil · "+profileLabel)
            .setItems(options,(d,w)->{
                if(w==0)switchTab("mylist");
                else if(w==1)profileDialog();
                else if(w==2)manageProfiles();
                else settings();})
            .setNegativeButton("Voltar",null).show();}
    private GradientDrawable avatarBg(int avatar,boolean focused,boolean last){
        int[][] palette={{0xff6338a7,0xffa775f4},{0xff1d4e89,0xff4fa3e3},{0xff7a2e5a,0xffe35d9c},
            {0xff14532d,0xff4ade80},{0xff7c2d12,0xfff59e0b},{0xff164e63,0xff22d3ee},
            {0xff581c87,0xffc084fc},{0xff713f12,0xfffacc15}};
        int[] pair=palette[Math.abs(avatar)%palette.length];
        GradientDrawable d=new GradientDrawable(GradientDrawable.Orientation.TL_BR,pair);
        d.setCornerRadius(dp(28));
        if(focused)d.setStroke(dp(3),WHITE);
        else if(last)d.setStroke(dp(3),PURPLE);
        else d.setStroke(dp(1),0x66504063);
        return d;}
    private View profileCell(String id,String name,int avatar,int size,boolean last){
        LinearLayout cell=linear(LinearLayout.VERTICAL);cell.setGravity(Gravity.CENTER_HORIZONTAL);
        cell.setFocusable(true);cell.setClickable(true);if(tv)cell.setFocusableInTouchMode(true);
        cell.setContentDescription("Perfil "+name+(last?", último utilizado":""));
        TextView art=text(name.isEmpty()?"?":name.substring(0,1).toUpperCase(java.util.Locale.forLanguageTag("pt-BR")),tv?56:48,WHITE,true);
        art.setGravity(Gravity.CENTER);art.setIncludeFontPadding(false);
        StateListDrawable states=new StateListDrawable();
        states.addState(new int[]{android.R.attr.state_focused},avatarBg(avatar,true,last));
        states.addState(new int[]{android.R.attr.state_pressed},avatarBg(avatar,true,last));
        states.addState(new int[]{},avatarBg(avatar,false,last));
        art.setBackground(states);
        if(Build.VERSION.SDK_INT>=21)art.setElevation(dp(8));
        cell.addView(art,new LinearLayout.LayoutParams(dp(size),dp(size)));
        gap(cell,10);
        TextView label=text(name,tv?19:17,WHITE,last);label.setGravity(Gravity.CENTER);
        label.setSingleLine(true);label.setEllipsize(TextUtils.TruncateAt.END);
        cell.addView(label,new LinearLayout.LayoutParams(dp(size+28),-2));
        // Altura reservada igual para todos: "último acesso" não
        // desalinhar a fileira nem empurrar o nome dos vizinhos.
        TextView hint=text(last?"último acesso":" ",11,PURPLE,true);
        hint.setGravity(Gravity.CENTER);
        cell.addView(hint,new LinearLayout.LayoutParams(dp(size+28),-2));
        cell.setOnFocusChangeListener((v,focused)->{
            v.animate().scaleX(focused?1.06f:1f).scaleY(focused?1.06f:1f).setDuration(140).start();});
        cell.setOnClickListener(v->chooseProfile(id,false));
        return cell;}
    private View addProfileCell(int size){
        LinearLayout cell=linear(LinearLayout.VERTICAL);cell.setGravity(Gravity.CENTER_HORIZONTAL);
        cell.setFocusable(true);cell.setClickable(true);if(tv)cell.setFocusableInTouchMode(true);
        cell.setContentDescription("Adicionar perfil");
        TextView plus=text("+",tv?60:52,0xff8d84a8,false);plus.setGravity(Gravity.CENTER);
        plus.setIncludeFontPadding(false);
        GradientDrawable dashed=new GradientDrawable();dashed.setColor(0x00000000);
        dashed.setCornerRadius(dp(28));dashed.setStroke(dp(2),0xff6b6285,dp(9),dp(7));
        GradientDrawable focused=new GradientDrawable();focused.setColor(0x66422668);
        focused.setCornerRadius(dp(28));focused.setStroke(dp(3),WHITE);
        StateListDrawable states=new StateListDrawable();
        states.addState(new int[]{android.R.attr.state_focused},focused);
        states.addState(new int[]{android.R.attr.state_pressed},focused);
        states.addState(new int[]{},dashed);
        plus.setBackground(states);
        cell.addView(plus,new LinearLayout.LayoutParams(dp(size),dp(size)));
        gap(cell,10);
        TextView label=text("Adicionar",tv?19:17,MUTED,false);label.setGravity(Gravity.CENTER);
        label.setSingleLine(true);label.setEllipsize(TextUtils.TruncateAt.END);
        cell.addView(label,new LinearLayout.LayoutParams(dp(size+28),-2));
        TextView hint=text(" ",11,PURPLE,true);hint.setGravity(Gravity.CENTER);
        cell.addView(hint,new LinearLayout.LayoutParams(dp(size+28),-2));
        cell.setOnFocusChangeListener((v,f)->{
            v.animate().scaleX(f?1.06f:1f).scaleY(f?1.06f:1f).setDuration(140).start();});
        cell.setOnClickListener(v->{
            if(session==null)return;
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
        if(session==null)return;
        activationVisible=false;profilePickerVisible=true;main.removeCallbacks(activationPoll);
        buildRoot();
        root.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR,
            new int[]{0xff1b1030,0xff090910,0xff05050a}));
        ScrollView scroll=scrollView();scroll.setFillViewport(true);
        LinearLayout box=linear(LinearLayout.VERTICAL);box.setGravity(Gravity.CENTER_HORIZONTAL);
        box.setPadding(dp(20),dp(tv?30:44),dp(20),dp(30));
        scroll.addView(box,new ViewGroup.LayoutParams(-1,-1));
        root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        // Logomarca centralizada no topo (identidade WhoVision).
        TextView logo=text("WhoVision",tv?52:38,WHITE,true);
        SpannableString logoText=new SpannableString("WhoVision");
        logoText.setSpan(new ForegroundColorSpan(WHITE),0,3,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        logoText.setSpan(new ForegroundColorSpan(PURPLE),3,9,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        logo.setText(logoText);logo.setTypeface(Typeface.create("sans-serif-black",Typeface.BOLD_ITALIC));
        logo.setGravity(Gravity.CENTER);logo.setSingleLine(true);logo.setIncludeFontPadding(false);
        box.addView(logo,new LinearLayout.LayoutParams(-1,-2));gap(box,tv?26:34);
        TextView title=text("Quem vai assistir?",tv?40:32,WHITE,true);
        title.setGravity(Gravity.CENTER);box.addView(title,new LinearLayout.LayoutParams(-1,-2));gap(box,8);
        TextView subtitle=text("Cada perfil tem seu \"Continuar\" e seus favoritos.",tv?17:15,MUTED,false);
        subtitle.setGravity(Gravity.CENTER);box.addView(subtitle,new LinearLayout.LayoutParams(-1,-2));
        gap(box,tv?34:40);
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
        int cols=NativeFrenteC.profileColumns(widthDp(),tv,total);
        int cellWidth=NativeFrenteC.profileCellWidthDp(widthDp(),tv,total);
        int size=NativeFrenteC.profileAvatarDp(cellWidth);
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
                p.setMargins(dp(6),dp(8),dp(6),dp(10));row.addView(cells.get(i),p);
            }
            box.addView(row,new LinearLayout.LayoutParams(-1,-2));
        }
        gap(box,tv?26:30);
        Button manage=outlineButton("✎  Gerenciar perfis",this::manageProfiles);
        box.addView(manage,new LinearLayout.LayoutParams(Math.min(dp(560),dp(widthDp()-48)),dp(58)));
        if(!pickerNote.isEmpty()&&!"error".equals(pickerNote)){
            gap(box,16);TextView note=text(pickerNote,13,MUTED,false);
            note.setGravity(Gravity.CENTER);note.setLineSpacing(0,1.3f);
            box.addView(note,new LinearLayout.LayoutParams(Math.min(dp(560),dp(widthDp()-48)),-2));
        }
        // D-pad deterministico: grade + Gerenciar perfis.
        for(View cell:cells)cell.setId(View.generateViewId());
        manage.setId(View.generateViewId());
        for(int i=0;i<cells.size();i++){
            View cell=cells.get(i);int col=i%cols;
            if(col>0)cell.setNextFocusLeftId(cells.get(i-1).getId());
            if(col<cols-1&&i+1<cells.size())cell.setNextFocusRightId(cells.get(i+1).getId());
            if(i-cols>=0)cell.setNextFocusUpId(cells.get(i-cols).getId());
            cell.setNextFocusDownId(i+cols<cells.size()?cells.get(i+cols).getId():manage.getId());
        }
        if(!cells.isEmpty())manage.setNextFocusUpId((focusTarget==null?cells.get(0):focusTarget).getId());
        if(tv&&focusTarget!=null)focusTarget.requestFocus();
    }
    private void chooseProfile(String id,boolean override){
        final NativeApi.Session s=session;if(s==null||profiles==null)return;final String previous=profile;
        io.submit(()->{try{JSONObject check=api.profilePresence(s,id,presenceId,override?"claim":"check");if(!override&&!check.optBoolean("in_use"))api.profilePresence(s,id,presenceId,"claim");if((override||!check.optBoolean("in_use"))&&!previous.equals(id)){try{api.profilePresence(s,previous,presenceId,"release");}catch(Exception ignored){}}
        main.post(()->{if(session!=s||isFinishing())return;if(!override&&check.optBoolean("in_use")){new AlertDialog.Builder(this).setTitle("Perfil em uso").setMessage("Este perfil está sendo utilizado em outro aparelho.").setPositiveButton("Usar mesmo assim",(d,w)->chooseProfile(id,true)).setNegativeButton("Escolher outro",null).show();return;}profile=id;profileChosen=true;saveLastProfile(id);images.scope(s.revision);clearCatalogCacheKeepHome();restoreDiskHome();main.removeCallbacks(presenceTick);main.postDelayed(presenceTick,45000);showShell();load();refreshProfiles(false);});
        }catch(Exception e){main.post(()->{if(session==s)Toast.makeText(this,"Não foi possível selecionar o perfil. Tente novamente.",Toast.LENGTH_LONG).show();});}});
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
        row.setBackground(selectable(false));padding(row,12);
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
        box.addView(row,new LinearLayout.LayoutParams(-1,-2));gap(box,8);
    }
    private void settingsSection(LinearLayout box,String title){
        gap(box,6);box.addView(text(title,13,PURPLE,true));gap(box,8);
    }
    private void settings(){
        final NativeApi.Session s=session;if(s==null)return;
        Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        ScrollView scroll=scrollView();LinearLayout box=linear(LinearLayout.VERTICAL);box.setPadding(dp(18),dp(18),dp(18),dp(18));box.setBackground(bg(PANEL,EDGE,20));scroll.addView(box);
        LinearLayout head=linear(LinearLayout.HORIZONTAL);head.setGravity(Gravity.CENTER_VERTICAL);
        head.addView(text("WhoVision",18,PURPLE,true));
        TextView gear=text("  ·  Configurações",22,WHITE,true);
        head.addView(gear,new LinearLayout.LayoutParams(0,-2,1));
        box.addView(head);gap(box,12);
        LinearLayout card=linear(LinearLayout.VERTICAL);
        card.setBackground(bg(BG,EDGE,16));padding(card,14);
        String profileName=profiles==null?"Perfil principal":profiles.names.get(profile);
        card.addView(text(profileName==null||profileName.isEmpty()?"Perfil principal":profileName,18,WHITE,true));
        gap(card,4);
        card.addView(text("MAC: "+mac,14,MUTED,false));
        if(s.expires>0)card.addView(text("Licença válida até "+new java.text.SimpleDateFormat("dd/MM/yyyy",java.util.Locale.forLanguageTag("pt-BR")).format(new java.util.Date(s.expires*1000)),15,PURPLE,true));
        box.addView(card);
        settingsSection(box,"PERFIL");
        settingsRow(box,dialog,"Trocar perfil",profiles==null?"Perfis na nuvem":profiles.names.get(profile),this::profileDialog);
        settingsRow(box,dialog,"Gerenciar perfis","Criar, editar ou excluir",this::manageProfiles);
        settingsRow(box,dialog,"Minha lista","Favoritos e continuar assistindo",()->switchTab("mylist"));
        settingsRow(box,dialog,"Favoritos",null,()->cloudCollection("favorite","Favoritos"));
        settingsRow(box,dialog,"Continuar assistindo",null,()->cloudCollection("progress","Continuar assistindo"));
        settingsSection(box,"LISTA AUTORIZADA");
        settingsRow(box,dialog,"Minhas listas","Alternar entre listas vinculadas",this::playlistDialog);
        settingsRow(box,dialog,"Atualizar lista",refreshingPlaylist?"Atualização em andamento":"Atualizar pelo servidor, mantendo o catálogo atual até concluir",this::refreshSelectedPlaylist);
        settingsSection(box,"APLICATIVO");
        settingsRow(box,dialog,"Atualização do aplicativo","Versão "+ota.installedName()+" · canal "+NativeOtaPolicy.channelLabel(ota.channel())+" · baixar e instalar dentro do app",()->ota.openSettings());
        settingsSection(box,"SEGURANÇA");
        settingsRow(box,dialog,"Controle dos pais","Configurar a senha real no servidor",this::parentalSettings);
        settingsRow(box,dialog,"Código de recuperação","Código de uso único para este aparelho",this::recoveryPrepareDialog);
        settingsRow(box,dialog,"Encerrar sessão local","Não remove a licença ou a lista",this::logoutLocal);
        box.addView(button("Voltar",false,dialog::dismiss),new LinearLayout.LayoutParams(-1,dp(52)));
        dialog.setContentView(scroll);dialog.show();
        if(dialog.getWindow()!=null){dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);dialog.getWindow().setLayout(Math.min(getResources().getDisplayMetrics().widthPixels-dp(28),dp(660)),Math.min(getResources().getDisplayMetrics().heightPixels-dp(50),dp(720)));}
    }
    private void logoutLocal(){
        final NativeApi.Session prev=session;final String p=profile;if(prev==null)return;
        io.submit(()->{try{api.profilePresence(prev,p,presenceId,"release");}catch(Exception ignored){}});
        main.removeCallbacks(presenceTick);main.removeCallbacks(revalidateTick);generation++;busy=false;refreshingPlaylist=false;session=null;
        clearCatalogCache();purgeDiskCache();profiles=null;profileChosen=false;playing=null;store.pause();images.clear();showActivation("Sessão local encerrada. Verifique a ativação para entrar novamente.");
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
        LinearLayout box=linear(LinearLayout.VERTICAL);padding(box,12);EditText name=new EditText(this);name.setSingleLine(true);name.setHint("Nome do perfil");name.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(24)});if(id!=null)name.setText(snapshot.names.get(id));box.addView(name);
        Spinner avatar=new Spinner(this);String[] avatars=new String[32];for(int n=0;n<avatars.length;n++)avatars[n]="Avatar "+(n+1);ArrayAdapter<String> adapter=new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,avatars);avatar.setAdapter(adapter);Integer saved=snapshot.avatars.get(key);avatar.setSelection(saved==null?0:saved);box.addView(avatar);
        AlertDialog.Builder b=new AlertDialog.Builder(this).setTitle(id==null?"Novo perfil":"Editar perfil").setView(box).setNegativeButton("Cancelar",null);
        b.setPositiveButton("Salvar",(d,w)->{});if(id!=null&&!id.equals("principal"))b.setNeutralButton("Excluir",(d,w)->new AlertDialog.Builder(this).setTitle("Excluir perfil?")
            .setMessage("O perfil e seu histórico serão removidos da conta sincronizada nos demais aparelhos. A licença e as listas não serão alteradas.")
            .setPositiveButton("Excluir perfil",(dd,ww)->saveProfile(s,snapshot,key,"",0,true)).setNegativeButton("Cancelar",null).show());
        AlertDialog dialog=b.create();dialog.show();dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{String value=name.getText().toString().trim();if(value.isEmpty()){name.setError("Informe o nome");return;}dialog.dismiss();saveProfile(s,snapshot,key,value,avatar.getSelectedItemPosition(),false);});
    }
    private void saveProfile(NativeApi.Session s,NativeProfiles snapshot,String id,String name,int avatar,boolean delete){
        settingRequest(s,()->{JSONObject response=api.profileCloud(s,snapshot.profileChange(s,id,name,avatar,delete));NativeProfiles.requireNoConflict(response);return new NativeProfiles(response);},fresh->{
            profiles=fresh;persistProfilesCache(fresh);boolean changed=!fresh.names.containsKey(profile);
            Toast.makeText(this,delete?"Perfil excluído":"Perfil salvo",Toast.LENGTH_SHORT).show();
            if(profilePickerVisible){if(changed)profile="principal";pickerNote="";showProfilePicker();}
            else if(changed){images.scope(s.revision);chooseProfile("principal",false);}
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
        final String oldProfile=profile;settingRequest(s,()->{try{api.profilePresence(s,oldProfile,presenceId,"release");}catch(Exception ignored){}api.selectPlaylist(s,id);try{return api.status(mac,s.token,false);}catch(Exception ex){return null;}},next->{
            if(next==null){generation++;busy=false;session=null;profiles=null;clearCatalogCache();images.clear();showActivation("Lista alterada. Verifique a ativação para abrir o novo catálogo.");return;}
            applySession(next,true);Toast.makeText(this,"Lista selecionada",Toast.LENGTH_SHORT).show();
        });
    }
    private void applySession(NativeApi.Session next,boolean resetProfile){
        generation++;busy=false;session=next;refreshingPlaylist=false;clearCatalogCache();profiles=null;if(resetProfile)profile="principal";
        images.scope(next.revision);tab="home";category="";categoryKey="";categoryName="Todos";query="";after=0;if(resetProfile){profileChosen=false;refreshProfiles(true);}else{showShell();load();refreshProfiles(false);}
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
        settingRequest(s,()->api.status(mac,s.token,false),next->{applySession(next,false);Toast.makeText(this,"Lista atualizada",Toast.LENGTH_SHORT).show();});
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
            io.submit(()->{try{String token=api.recoveryRestore(mac,code);main.post(()->{if(mark!=generation||isFinishing())return;store.save(token);store.resume();busy=false;connect(true);});}
                catch(Exception e){main.post(()->{if(mark!=generation||isFinishing())return;busy=false;showActivation("Código inválido ou expirado. Confira e tente novamente.");});}});});
    }
    private void globalSearchDialog(){
        final NativeApi.Session s=session;if(s==null)return;
        Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout box=linear(LinearLayout.VERTICAL);box.setPadding(dp(18),dp(18),dp(18),dp(18));
        box.setBackground(bg(PANEL,EDGE,20));
        box.addView(text("Buscar no WhoVision",22,WHITE,true));gap(box,6);
        box.addView(text("Filmes, séries e canais da sua lista autorizada.",13,MUTED,false));
        gap(box,12);
        EditText input=new EditText(this);input.setHint("Filme, série ou canal");
        input.setSingleLine(true);input.setTextColor(WHITE);input.setHintTextColor(MUTED);
        input.setPadding(dp(14),dp(10),dp(14),dp(10));input.setBackground(bg(BG,EDGE,14));
        input.setFilters(new android.text.InputFilter[]{
            new android.text.InputFilter.LengthFilter(180)});
        input.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH);
        box.addView(input,new LinearLayout.LayoutParams(-1,dp(54)));gap(box,12);
        LinearLayout actions=linear(LinearLayout.HORIZONTAL);
        Button go=button("⌕ Buscar",true,()->{
            String term=input.getText().toString().trim();
            if(term.isEmpty()){input.setError("Informe um título");return;}
            if(settingsBusy){Toast.makeText(this,
                "Aguarde a operação atual terminar e tente de novo.",
                Toast.LENGTH_SHORT).show();return;}
            dialog.dismiss();
            runGlobalSearch(s,term);});
        actions.addView(go,new LinearLayout.LayoutParams(0,dp(52),1));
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
    /** Busca global real (lupa do header): filmes + séries + canais
     *  da lista autorizada em paralelo, com tela de carregamento
     *  imediata — nunca dialog fechado sem retorno. Falha de uma
     *  seção não derruba as outras (seção nula = erro com retry). */
    private void runGlobalSearch(NativeApi.Session s,String term){
        if(session!=s||settingsBusy)return;collectionOpen=true;showShell();
        mainArea.removeAllViews();gap(mainArea,8);
        mainArea.addView(text("Resultados da busca",tv?27:23,WHITE,true));
        gap(mainArea,10);
        LinearLayout wait=linear(LinearLayout.HORIZONTAL);
        wait.setGravity(Gravity.CENTER_VERTICAL);
        wait.addView(new android.widget.ProgressBar(this),
            new LinearLayout.LayoutParams(dp(34),dp(34)));
        TextView searching=text("Buscando “"+term+"” em filmes, séries e canais…",
            15,MUTED,false);
        LinearLayout.LayoutParams sp=new LinearLayout.LayoutParams(0,-2,1);
        sp.leftMargin=dp(12);wait.addView(searching,sp);
        mainArea.addView(wait);
        settingRequest(s,()->{JSONArray[] result=new JSONArray[3];
            String[] kinds={"movie","series","live"};
            Thread[] threads=new Thread[3];
            for(int n=0;n<3;n++){final int index=n;
                threads[n]=new Thread(()->{
                    try{result[index]=api.search(s,kinds[index],term);}
                    catch(Exception ignored){}});
                threads[n].start();}
            for(Thread thread:threads)thread.join();
            return result;},result->globalSearchResults(s,term,result));
    }
    private void globalSearchResults(NativeApi.Session s,String term,JSONArray[] rows){
        if(session!=s)return;collectionOpen=true;showShell();
        mainArea.removeAllViews();gap(mainArea,8);
        LinearLayout heading=linear(LinearLayout.HORIZONTAL);heading.setGravity(Gravity.CENTER_VERTICAL);
        heading.addView(text("Resultados da busca",tv?27:23,WHITE,true),new LinearLayout.LayoutParams(-2,-2));
        TextView termChip=text("“"+term+"”",12,PURPLE,true);
        termChip.setPadding(dp(10),dp(5),dp(10),dp(5));
        termChip.setBackground(bg(0xff2a1c47,0xff6b4fae,14));
        termChip.setMaxLines(1);termChip.setEllipsize(TextUtils.TruncateAt.END);
        LinearLayout.LayoutParams tcp=new LinearLayout.LayoutParams(0,-2,1);
        tcp.leftMargin=dp(10);heading.addView(termChip,tcp);
        mainArea.addView(heading);
        ScrollView scroll=scrollView();LinearLayout sections=linear(LinearLayout.VERTICAL);
        scroll.addView(sections);mainArea.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        String[] labels={"Filmes","Séries","Ao vivo"};
        for(int n=0;n<rows.length;n++){
            JSONArray list=rows[n];
            gap(sections,12);
            sections.addView(text(NativeReplicaB.sectionLabel(labels[n],
                list==null?-1:list.length()),18,PURPLE,true));gap(sections,6);
            if(list==null||list.length()==0){
                sections.addView(text(list==null?"Não foi possível consultar esta seção agora."
                    :"Nenhum resultado nesta seção.",14,MUTED,false));continue;}
            warmArt(list);
            boolean live=n==2;
            if(live){
                for(int i=0;i<list.length();i++){JSONObject item=list.optJSONObject(i);if(item==null)continue;
                    // Sem número de canal: a busca não é a grade do
                    // Ao vivo (pageStack de outra aba deslocaria o nº).
                    LinearLayout card=posterCard(item,dp(320),true,-1);
                    card.setOnClickListener(v->openLive(item));
                    sections.addView(card,new LinearLayout.LayoutParams(-1,-2));gap(sections,6);}
            }else{
                int cols=NativeReplicaB.contentColumns(widthDp()-28,tv);
                int w=dp(NativeReplicaB.rowCardWidthDp(widthDp()-28,cols,9));
                for(int i=0;i<list.length();i+=cols){
                    LinearLayout row=linear(LinearLayout.HORIZONTAL);
                    for(int c=0;c<cols&&i+c<list.length();c++){JSONObject item=list.optJSONObject(i+c);if(item==null)continue;
                        LinearLayout card=posterCard(item,w,false);
                        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(w,-2);
                        if(c<cols-1)lp.rightMargin=dp(9);
                        row.addView(card,lp);}
                    sections.addView(row);gap(sections,9);}
            }
        }
        boolean anyFailed=false;
        for(JSONArray row:rows)if(row==null)anyFailed=true;
        gap(sections,10);
        LinearLayout actions=linear(LinearLayout.HORIZONTAL);
        if(anyFailed){
            Button retry=button("Tentar novamente",true,
                ()->runGlobalSearch(s,term));
            actions.addView(retry,new LinearLayout.LayoutParams(0,dp(50),1));}
        Button again=button("⌕ Nova busca",!anyFailed,this::globalSearchDialog);
        LinearLayout.LayoutParams againParams=new LinearLayout.LayoutParams(0,dp(50),1);
        if(anyFailed)againParams.leftMargin=dp(8);
        actions.addView(again,againParams);
        Button back=button("Voltar",false,
            ()->{collectionOpen=false;showShell();load();});
        LinearLayout.LayoutParams backParams=new LinearLayout.LayoutParams(0,dp(50),1);
        backParams.leftMargin=dp(8);actions.addView(back,backParams);
        sections.addView(actions);
    }
    /** Minha lista: real tab with Favoritos + Continuar assistindo of
     *  the active profile, reusing the same cloud collection data as
     *  the settings shortcuts. Covers/progress are real (metadata
     *  enrichment bounded, never invented); every card can be removed. */
    private void loadMyList(){
        final NativeApi.Session s=session;final String pid=profile;if(s==null)return;
        mainArea.removeAllViews();gap(mainArea,8);
        mainArea.addView(text("Minha lista",tv?27:23,WHITE,true));gap(mainArea,8);
        message=text("Carregando sua lista…",14,MUTED,false);mainArea.addView(message);
        final int mark=generation;
        io.submit(()->{try{NativeProfiles fresh=new NativeProfiles(api.profileCloud(s,null));
            main.post(()->{if(session!=s||!pid.equals(profile)||mark!=generation||!"mylist".equals(tab)||isFinishing())return;
                profiles=fresh;
                renderCollection("Minha lista",
                    fresh.items("favorite",pid,s.parentalUnlocked()),
                    fresh.items("progress",pid,s.parentalUnlocked()),true);
            });}catch(Exception e){main.post(()->{if(session==s&&mark==generation&&"mylist".equals(tab)&&!isFinishing()){
                mainArea.removeAllViews();gap(mainArea,8);
                mainArea.addView(text("Minha lista",tv?27:23,WHITE,true));gap(mainArea,8);
                mainArea.addView(text("Não foi possível sincronizar o perfil agora. Confira a conexão e tente novamente.",15,MUTED,false));gap(mainArea,12);
                mainArea.addView(button("Tentar novamente",true,this::loadMyList),
                    new LinearLayout.LayoutParams(dp(tv?280:220),dp(52)));}});}});
    }
    private void cloudCollection(String kind,String title){
        final NativeApi.Session s=session;final String pid=profile;if(s==null)return;
        io.submit(()->{try{NativeProfiles fresh=new NativeProfiles(api.profileCloud(s,null));
            main.post(()->{if(session!=s||!pid.equals(profile)||isFinishing())return;profiles=fresh;
                collectionOpen=true;showShell();
                JSONArray rows=fresh.items(kind,pid,s.parentalUnlocked());
                renderCollection(title,
                    "favorite".equals(kind)?rows:null,
                    "progress".equals(kind)?rows:null,false);
            });}catch(Exception e){main.post(()->{if(session==s)Toast.makeText(this,"Não foi possível sincronizar o perfil.",Toast.LENGTH_LONG).show();});}});
    }
    private String collectionKey(JSONObject item){
        return item.optString("kind")+":"+NativeApi.homeIdentity(item)+":"+item.optInt("seq",0);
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
            try{JSONObject merged=new JSONObject(known.toString());
                for(String field:new String[]{"kind","seq","id","category","series_id","season","episode","_position","_duration","group","category_name"})
                    if(item.has(field))merged.put(field,item.opt(field));
                if(merged.optString("name").trim().isEmpty())merged.put("name",item.optString("name"));
                out.put(merged);
            }catch(JSONException ignored){out.put(item);}}
        return out;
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
        ScrollView scroll=scrollView();LinearLayout sections=linear(LinearLayout.VERTICAL);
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
            else if(collectionOpen)renderCollection(title,favorites,progress,false);});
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
            HorizontalScrollView rail=hScrollView();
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
            main.post(()->{if(session==s&&pid.equals(profile)&&!isFinishing()){profiles=fresh;
                Toast.makeText(this,"Removido de Continuar assistindo",Toast.LENGTH_SHORT).show();
                if("mylist".equals(tab))loadMyList();
                else if(collectionOpen)cloudCollection("progress","Continuar assistindo");}});
        }catch(Exception e){main.post(()->{if(session==s&&!isFinishing())
            Toast.makeText(this,"Não foi possível remover agora.",Toast.LENGTH_LONG).show();});}});
    }
    private void toggleFavorite(JSONObject item){toggleFavorite(item,null);}
    private void toggleFavorite(JSONObject item,Runnable after){
        final NativeApi.Session s=session;final String pid=profile;if(s==null||profiles==null)return;
        io.submit(()->{try{NativeProfiles current=new NativeProfiles(api.profileCloud(s,null));boolean on=!current.favorite(s,pid,item);JSONObject response=api.profileCloud(s,current.change(s,"favorite",pid,item,on));NativeProfiles.requireNoConflict(response);NativeProfiles fresh=new NativeProfiles(response);main.post(()->{if(session==s&&pid.equals(profile)&&!isFinishing()){profiles=fresh;Toast.makeText(this,on?"Adicionado aos favoritos · Minha lista":"Removido dos favoritos",Toast.LENGTH_SHORT).show();if(after!=null)after.run();}});}catch(Exception e){main.post(()->{if(session==s&&!isFinishing())Toast.makeText(this,"Não foi possível sincronizar o favorito.",Toast.LENGTH_LONG).show();});}});
    }
    private boolean isFavorite(JSONObject item){try{return profiles!=null&&profiles.favorite(session,profile,item);}catch(Exception e){return false;}}
    private <T>void request(Work<T> work,Done<T> done){final int mark=++generation;busy=true;io.submit(()->{try{T value=work.run();main.post(()->{if(mark!=generation||isFinishing())return;busy=false;done.done(value);});}catch(Exception ex){main.post(()->{if(mark!=generation||isFinishing())return;busy=false;if(ex instanceof NativeApi.ApiError&&(((NativeApi.ApiError)ex).status==401||((NativeApi.ApiError)ex).status==403)){store.clear();session=null;clearCatalogCache();profiles=null;images.clear();showActivation("Sessão expirada. Verifique a ativação.");return;}if(message!=null)message.setText(NativeParity.catalogFailure(tabLabel(tab),ex instanceof NativeApi.ApiError?((NativeApi.ApiError)ex).status:0,ex instanceof NativeApi.ApiError?((NativeApi.ApiError)ex).serverMessage:"",false));mainArea.addView(button("Tentar novamente",true,this::load));});}});}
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
                        if(ex instanceof NativeApi.ApiError&&(status==401||status==403)){
                            store.clear();session=null;clearCatalogCache();purgeDiskCache();profiles=null;images.clear();
                            showActivation("Sessão expirada. Verifique a ativação.");return;}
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
        if(family.equals("home"))restoreDiskHome();
        if(family.equals("home")&&cachedHome!=null){
            // Instant paint from disk; inside the fresh window there is
            // no catalog request at all, past it only a quiet refresh.
            renderHome(cachedHome);
            if(NativeParity.catalogStale(cachedHomeAt,System.currentTimeMillis()))
                refreshCatalog(s,family,selected,key,search,page,cacheKey,true,order);
            else{prefetchCatalog(s);startCoverWalker(s);}
            return;}
        JSONObject cached=pages.get(cacheKey);
        if(cached==null&&firstPage){cached=diskFirstPage(family);if(cached!=null)putDiskPage(cacheKey,cached);}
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
        if(family.equals("home")&&firstSync){
            // First sync of this revision: real stage + determinate bar
            // from completed steps, never a fake percentage.
            syncStep=2;
            message=text(NativeParity.syncStageLabel(2,""),15,MUTED,false);
            message.setLineSpacing(0,1.3f);mainArea.addView(message);gap(mainArea,12);
            android.widget.ProgressBar bar=new android.widget.ProgressBar(
                this,null,android.R.attr.progressBarStyleHorizontal);
            bar.setMax(100);bar.setProgress(NativeParity.syncPercent(1));
            bar.setProgressTintList(android.content.res.ColorStateList.valueOf(PURPLE));
            mainArea.addView(bar,new LinearLayout.LayoutParams(tv?dp(420):-1,dp(6)));
            gap(mainArea,10);
            mainArea.addView(text("Só na primeira vez desta lista. Nas próximas aberturas "
                +"o catálogo abre do cache e atualiza em segundo plano.",13,MUTED,false));
        }else{
            message=text("Carregando catálogo autorizado…",14,MUTED,false);mainArea.addView(message);
        }
        refreshCatalog(s,family,selected,key,search,page,cacheKey,false,order);
    }
    private JSONObject fetchCatalog(NativeApi.Session s,String family,String selected,String key,String search,int page)throws Exception{
        return fetchCatalog(s,family,selected,key,search,page,sortOrder(family));
    }
    private JSONObject fetchCatalog(NativeApi.Session s,String family,String selected,String key,String search,int page,String order)throws Exception{
        if(family.equals("live")){
            // Page and categories in parallel (was two sequential trips).
            java.util.concurrent.Future<JSONArray> cats=catalogIo.submit(()->api.liveCategories(s));
            JSONObject d;
            if(search.isEmpty())d=api.live(s,selected,key,page,order);
            else{JSONArray rows=api.search(s,"live",search);d=NativeApi.json("items",rows,"total",rows.length(),"count",rows.length());}
            try{d.put("categories",cats.get(15,TimeUnit.SECONDS));}
            catch(Exception e){d.put("categories",new JSONArray());}
            return d;}
        if(family.equals("sport"))return api.sports(s,selected,key,page,order);
        return api.vod(s,family,selected,key,search,page,order);
    }
    private void refreshCatalog(NativeApi.Session s,String family,String selected,String key,String search,int page,String cacheKey,boolean quiet,String order){
        if(family.equals("home")){
            catalogRequest(family,()->fetchHome(s),r->{cachedHome=r;cachedHomeAt=System.currentTimeMillis();persistHome(r);syncStep=3;if(tab.equals("home"))renderHome(r);prefetchCatalog(s);},quiet);
            return;}
        catalogRequest(family,()->fetchCatalog(s,family,selected,key,search,page,order),r->{
            String storeKey=cacheKey;
            if(family.equals("sport")){
                categories=NativeApi.family(NativeApi.array(r,"categories"),s.parentalUnlocked());
                JSONObject choice=r.optJSONObject("sports_category");
                if(choice!=null){category=NativeApi.categoryId(choice);categoryKey=choice.optString("cat_key");categoryName=NativeApi.categoryName(choice);}
                else categoryName="Sem categorias esportivas";
                storeKey=pageKey(family,category,categoryKey,search,page,order);
            }else categories=NativeApi.family(NativeApi.array(r,"categories"),s.parentalUnlocked());
            putPage(storeKey,r);
            if(selected.isEmpty()&&search.isEmpty()&&page==0&&!family.equals("sport")
                    &&order.equals(NativeParity.defaultOrder(family,s.mode)))persistFirstPage(family,r);
            // Quiet refresh only repaints if the user is still on this page.
            if(!quiet||(tab.equals(family)&&after==page&&category.equals(selected)&&query.equals(search)
                    &&order.equals(sortOrder(family)))){
                renderPage(r,family.equals("live")||family.equals("sport"));
                prefetchNext(s,family,selected,key,search,r,order);
            }
        },quiet);
    }
    /** Warm Filmes/Séries/Ao vivo first pages + covers after Home.
     *  Fresh disk snapshots need no request; stale ones refresh quietly. */
    private void prefetchCatalog(NativeApi.Session s){
        final int[] pending={0};
        for(String family:new String[]{"movie","series","live"}){
            String key=pageKey(family,"","","",0,NativeParity.defaultOrder(family,s.mode));
            if(pages.get(key)!=null)continue;
            JSONObject disk=diskFirstPage(family);
            if(disk!=null){putDiskPage(key,disk);warmArt(NativeApi.array(disk,"items"));
                if(!NativeParity.catalogStale(disk.optLong("_wv_at",0),
                        System.currentTimeMillis()))continue;}
            pending[0]++;
            catalogIo.submit(()->{try{
                JSONObject r=fetchCatalog(s,family,"","","",0,NativeParity.defaultOrder(family,s.mode));
                main.post(()->{if(session==s){putPage(key,r);persistFirstPage(family,r);
                    warmArt(NativeApi.family(NativeApi.array(r,"items"),s.parentalUnlocked()));
                    if(--pending[0]<=0){syncStep=4;firstSync=false;startCoverWalker(s);}}});
            }catch(Exception ignored){main.post(()->{if(--pending[0]<=0){firstSync=false;startCoverWalker(s);}});}});
        }
        if(pending[0]==0){firstSync=false;startCoverWalker(s);}
    }
    // ---- Background cover walker: every cover, visible first ----
    // Walks movie/series/live page by page at low priority after the
    // Home is up, resuming per revision across opens. Pauses while
    // playing, backs off on failure, stops at the real catalog end.
    private final ExecutorService warmIo=Executors.newSingleThreadExecutor();
    private volatile String warmWalkingRev="";
    private void startCoverWalker(NativeApi.Session s){
        if(s==null||s.revision.equals(warmWalkingRev))return;
        warmWalkingRev=s.revision;
        warmIo.submit(()->{
            try{
                for(String family:new String[]{"movie","series","live"}){
                    if(session!=s)return;
                    String doneKey="warmdone|"+family+"|"+s.revision;
                    String atKey="warmat|"+family+"|"+s.revision;
                    android.content.SharedPreferences prefs=
                        getSharedPreferences("wv_catalog_cache",MODE_PRIVATE);
                    if(prefs.getBoolean(doneKey,false))continue;
                    int offset=prefs.getInt(atKey,0),pagesDone=0,failures=0;
                    boolean hasNext=true;
                    while(NativeParity.warmWalkContinue(pagesDone,failures,hasNext)){
                        if(session!=s||isFinishing())return;
                        while(playing!=null&&session==s)Thread.sleep(2000);
                        try{
                            JSONObject r=fetchCatalog(s,family,"","","",offset,
                                NativeParity.defaultOrder(family,s.mode));
                            JSONArray rows=NativeApi.family(
                                NativeApi.array(r,"items"),s.parentalUnlocked());
                            final JSONArray warmRows=rows;
                            main.post(()->{if(session==s)warmArt(warmRows);});
                            Object next=r.opt("next");
                            hasNext=next instanceof Number&&rows.length()>0;
                            offset=hasNext?((Number)next).intValue():offset;
                            pagesDone++;failures=0;
                            prefs.edit().putInt(atKey,offset)
                                .putBoolean(doneKey,!hasNext).apply();
                        }catch(Exception e){
                            failures++;
                            Thread.sleep(5000L*failures);
                        }
                        Thread.sleep(350);
                    }
                }
            }catch(InterruptedException ignored){
            }finally{if(s.revision.equals(warmWalkingRev))warmWalkingRev="";}
        });
    }
    private void prefetchNext(NativeApi.Session s,String family,String selected,String key,String search,Object pageJson,String order){
        JSONObject r=(JSONObject)pageJson;Object next=r.opt("next");
        if(!(next instanceof Number))return;
        int nextPage=((Number)next).intValue();
        String nextKey=pageKey(family,selected,key,search,nextPage,order);
        if(pages.get(nextKey)!=null)return;
        catalogIo.submit(()->{try{
            JSONObject fresh=fetchCatalog(s,family,selected,key,search,nextPage,order);
            main.post(()->{if(session==s){putPage(nextKey,fresh);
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
        }
    }
    private JSONObject fetchHomeKind(NativeApi.Session s,String kind){
        JSONObject last=null;
        for(int attempt=0;attempt<5;attempt++){
            try{
                JSONObject payload=api.home(s,kind);last=payload;
                boolean retry=NativeParity.homeNeedsRetry(payload.optBoolean("refreshing"),
                    payload.optString("cache"),NativeApi.ranked(payload,"top",kind).length());
                if(!retry)return payload;
            }catch(Exception e){
                if(e instanceof NativeApi.ApiError&&(((NativeApi.ApiError)e).status==401
                        ||((NativeApi.ApiError)e).status==403))throw new RuntimeException(e);
                last=NativeApi.json("items",new JSONArray(),"_error",true);
            }
            if(attempt<4){try{Thread.sleep(2200);}catch(InterruptedException ie){Thread.currentThread().interrupt();break;}}
        }
        return last==null?NativeApi.json("items",new JSONArray(),"_error",true):last;
    }
    private void reloadHome(){
        if(session==null||!"home".equals(tab))return;
        homeRefreshAttempts=0;cachedHome=null;showShell();load();
    }
    private void renderHome(JSONObject[] payload){
        mainArea.removeAllViews();ScrollView scroll=scrollView();scroll.setFillViewport(true);
        // Hero full-bleed: sangra até as bordas (margens negativas do
        // padding do root) sem pintar sobre header/nav — o ScrollView
        // continua sendo a fronteira vertical da rolagem. As rails
        // horizontais mantêm clip próprio (sem sobreposição ao rolar).
        scroll.setClipToPadding(false);scroll.setClipChildren(false);
        LinearLayout sections=linear(LinearLayout.VERTICAL);sections.setClipChildren(false);
        scroll.addView(sections);mainArea.addView(scroll,new LinearLayout.LayoutParams(-1,-1));
        JSONArray movies=NativeApi.ranked(payload[0],"top","movie"),series=NativeApi.ranked(payload[1],"top","series");
        // Home parity (layout anterior): Hero real + Top 10 Filmes E
        // Top 10 Séries simultâneos, Continue só com capa/título reais.
        // Sem canais ao vivo, sem prateleiras extras, nada fictício.
        buildHeroItems(payload,movies,series);
        if(!heroItems.isEmpty()&&NativeParity.homeSectionAllowed("hero",false))addHero(sections);
        else gap(sections,tv?140:80); // sem hero: nada sob o overlay
        warmArt(movies);warmArt(series);
        if(profiles!=null&&session!=null){
            JSONArray cont=enrichContinue(profiles.items("progress",profile,session.parentalUnlocked()),payload);
            JSONArray visible=new JSONArray();
            for(int i=0;i<cont.length();i++){JSONObject item=cont.optJSONObject(i);
                if(item!=null&&NativeParity.continueCardVisible(item.optString("name"),NativeImages.allowed(art(item,true))))visible.put(item);}
            if(NativeParity.homeSectionAllowed("continue",visible.length()>0)){
                warmArt(visible);addContinueRail(sections,visible);
            }
            enrichContinueAsync(cont);
        }
        addRail(sections,"Top 10 filmes",movies,payload[0].optBoolean("_error"));
        addRail(sections,"Top 10 séries",series,payload[1].optBoolean("_error"));
        if(movies.length()+series.length()==0&&heroItems.isEmpty())
            sections.addView(text("Nenhum destaque disponível para esta lista.",15,MUTED,false));
        // Payload ainda refreshing (stale com itens): atualiza sozinho uma
        // vez, sem prender o usuário nem cachear o estado transitório.
        boolean refreshing=payload[0].optBoolean("refreshing")||payload[1].optBoolean("refreshing")
            ||"cold".equals(payload[0].optString("cache"))||"cold".equals(payload[1].optString("cache"));
        if(refreshing&&homeRefreshAttempts<3){
            homeRefreshAttempts++;final NativeApi.Session s=session;
            main.postDelayed(()->{if(session==s&&"home".equals(tab)&&!busy&&!isFinishing()){
                cachedHome=null;load();}},4000);
        }else if(!refreshing)homeRefreshAttempts=0;
    }
    /** Hero carousel sources, in order: Top 1 Filme, Top 1 Série,
     *  then real hero_candidates, then the rest of both Top 10 rails
     *  interleaved. Deduped, capped at 8, only titles with a real name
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
        for(int i=0;i<ordered.size()&&heroItems.size()<8;i++){
            JSONObject item=ordered.get(i);if(item==null)continue;
            if(item.optString("name").trim().isEmpty()
                    ||NativeImages.allowed(art(item,true)).isEmpty())continue;
            String key=item.optString("kind")+":"+NativeApi.homeIdentity(item)+":"+item.optInt("seq",0);
            if(!seen.add(key))continue;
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
        if(heroItems.size()>1)main.postDelayed(heroTick,6000);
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
        android.widget.FrameLayout hero=new android.widget.FrameLayout(this);
        GradientDrawable cinema=new GradientDrawable(GradientDrawable.Orientation.TL_BR,
            new int[]{0xff2a1745,0xff120a20,BG});
        hero.setBackground(cinema);hero.setClipChildren(true);
        int heroHeight=dp(NativeParity.heroArtHeightDp(widthDp(),
            getResources().getConfiguration().screenHeightDp,tv));
        // Arte INTEIRA sem crop e sem deslocamento (v18): backdrop
        // real em caixa full-bleed 16:9 ancorada no topo com
        // FIT_CENTER; sem backdrop, a capa 2:3 entra inteira na
        // mesma caixa. Nada de CENTER_CROP cortando as laterais.
        // Arte preenche o hero inteiro igual ao web/referência:
        // celular em retrato usa a capa 2:3 (mesma proporção do
        // hero, sem corte feio); TV usa o backdrop paisagem.
        // FIT_CENTER em caixa 16:9 deixava faixa preta no topo e
        // o título caía no degradê — era o visual quebrado da v18.
        String backdropArt="",posterArt="";
        for(String key:new String[]{"backdrop_thumb","backdrop_url","backdrop"}){
            String src=item.optString(key);
            if(!NativeImages.allowed(src).isEmpty()){backdropArt=src;break;}}
        for(String key:new String[]{"thumb","poster_url","poster","cover","tmdb_poster"}){
            String src=item.optString(key);
            if(!NativeImages.allowed(src).isEmpty()){posterArt=src;break;}}
        String heroArt=tv?(backdropArt.isEmpty()?posterArt:backdropArt)
            :(posterArt.isEmpty()?backdropArt:posterArt);
        ImageView backdrop=new ImageView(this);
        backdrop.setContentDescription(null);
        backdrop.setScaleType(ImageView.ScaleType.CENTER_CROP);
        images.show(backdrop,heroArt.isEmpty()?art(item,true):heroArt);
        hero.addView(backdrop,new android.widget.FrameLayout.LayoutParams(-1,-1));
        View scrim=new View(this);
        scrim.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
            new int[]{0x40090510,0x00090510,0x00090510,0x99090510,0xff090910}));
        hero.addView(scrim,new android.widget.FrameLayout.LayoutParams(-1,-1));
        LinearLayout copy=linear(LinearLayout.VERTICAL);
        int sidePad=tv?42:18;
        // Topo livre para o overlay logo/busca/avatar (+nav na TV).
        copy.setPadding(dp(sidePad),dp(tv?132:72),dp(sidePad),dp(14));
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
        TextView title=text(item.optString("name"),tv?48:34,WHITE,true);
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
        actions.addView(watch,new LinearLayout.LayoutParams(0,dp(54),3));
        LinearLayout.LayoutParams infoParams=new LinearLayout.LayoutParams(0,dp(54),2);
        infoParams.leftMargin=dp(9);
        Button info=button("Detalhes",false,()->details(item));
        info.setTag("heroInfo");info.setId(heroInfoId);
        info.setContentDescription("Mais informações sobre "+item.optString("name"));
        info.setTextSize(tv?17:14);info.setSingleLine(true);
        actions.addView(info,infoParams);
        boolean favorite=isFavorite(item);
        Button heart=button(favorite?"♥":"♡",favorite,()->{
            heroPausedUntil=System.currentTimeMillis()+15000;
            if(profiles==null){Toast.makeText(this,
                "Perfis na nuvem indisponíveis agora; favorito não sincronizado.",
                Toast.LENGTH_LONG).show();return;}
            toggleFavorite(item,()->renderHeroKeepingFocus("heroHeart"));});
        heart.setTag("heroHeart");heart.setId(heroHeartId);
        heart.setTextSize(20);heart.setPadding(0,0,0,0);
        StateListDrawable heartBg=new StateListDrawable();
        GradientDrawable heartFocus=bg(0xff422668,WHITE,999);heartFocus.setStroke(dp(tv?3:2),WHITE);
        heartBg.addState(new int[]{android.R.attr.state_focused},heartFocus);
        heartBg.addState(new int[]{android.R.attr.state_pressed},bg(0xff503080,PURPLE,999));
        heartBg.addState(new int[]{},favorite
            ?bg(0xff6338a7,PURPLE,999):bg(0x80241a3d,0x66504063,999));
        heart.setBackground(heartBg);
        heart.setContentDescription(favorite
            ?"Remover dos favoritos · Minha lista":"Favoritar · adicionar à Minha lista");
        LinearLayout.LayoutParams heartParams=new LinearLayout.LayoutParams(dp(54),dp(54));
        heartParams.leftMargin=dp(9);actions.addView(heart,heartParams);
        copy.addView(actions);
        if(heroItems.size()>1){
            gap(copy,8);
            LinearLayout dots=linear(LinearLayout.HORIZONTAL);
            dots.setGravity(Gravity.CENTER);
            for(int i=0;i<heroItems.size();i++){final int index=i;
                TextView dot=text(i==heroIndex?"●":"○",i==heroIndex?14:11,
                    i==heroIndex?PURPLE:0xffcfc4e8,true);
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
                dots.addView(dot);}
            copy.addView(dots);
        }
        hero.addView(copy,new android.widget.FrameLayout.LayoutParams(-1,-1));
        hero.setContentDescription("Destaque: "+item.optString("name"));
        // Swipe horizontal (mobile): troca o destaque sem roubar a
        // rolagem vertical nem os toques nos botões/dots.
        hero.setOnTouchListener(new View.OnTouchListener(){
            private float downX,downY;private boolean horizontal;
            public boolean onTouch(View v,android.view.MotionEvent event){
                if(tv||heroItems.size()<2)return false;
                float density=getResources().getDisplayMetrics().density;
                switch(event.getActionMasked()){
                    case android.view.MotionEvent.ACTION_DOWN:
                        downX=event.getX();downY=event.getY();horizontal=false;return false;
                    case android.view.MotionEvent.ACTION_MOVE:
                        if(!horizontal&&Math.abs(event.getX()-downX)>24*density
                                &&Math.abs(event.getX()-downX)>Math.abs(event.getY()-downY)){
                            horizontal=true;
                            v.getParent().requestDisallowInterceptTouchEvent(true);}
                        return horizontal;
                    case android.view.MotionEvent.ACTION_UP:
                        int delta=NativeParity.heroSwipeDelta(
                            (event.getX()-downX)/density,(event.getY()-downY)/density);
                        if(horizontal&&delta!=0){
                            heroIndex=NativeParity.heroNext(heroIndex,heroItems.size(),delta);
                            heroPausedUntil=System.currentTimeMillis()+15000;
                            renderHero();return true;}
                        return horizontal;
                    case android.view.MotionEvent.ACTION_CANCEL:
                        return horizontal;
                    default:return false;}}});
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
        JSONArray out=new JSONArray();
        for(int i=0;i<rows.length();i++){
            JSONObject item=rows.optJSONObject(i);if(item==null)continue;
            if(NativeParity.continueCardVisible(item.optString("name"),NativeImages.allowed(art(item,false)))){out.put(item);continue;}
            JSONObject found=null;
            for(JSONObject p:payload){JSONArray items=NativeApi.array(p,"items");
                for(int j=0;j<items.length()&&found==null;j++){JSONObject candidate=items.optJSONObject(j);
                    if(candidate!=null&&sameTitle(item,candidate))found=candidate;}}
            if(found==null){
                JSONObject known=continueEnriched.get(item.optString("kind")+":"+NativeApi.homeIdentity(item)+":"+item.optInt("seq",0));
                if(known!=null)try{JSONObject merged=new JSONObject(item.toString());
                    merged.put("name",known.optString("name"));merged.put("poster_url",known.optString("poster_url"));
                    if(known.optInt("_season",0)>0)merged.put("_season",known.optInt("_season"));
                    if(known.optInt("_episode",0)>0)merged.put("_episode",known.optInt("_episode"));
                    out.put(merged);continue;}catch(JSONException ignored){}
                out.put(item);continue;}
            try{JSONObject merged=new JSONObject(found.toString());
                merged.put("_position",item.optDouble("_position",0));
                merged.put("_duration",item.optDouble("_duration",0));
                // Progresso de episodio continua episodio: identidade
                // e T:E reais do registro vencem a capa da serie, para
                // o toque retomar o episodio (nao abrir temporadas).
                if("episode".equals(item.optString("kind"))){
                    merged.put("kind","episode");
                    for(String key:new String[]{"seq","category","id","series_id"})
                        if(item.has(key))merged.put(key,item.opt(key));}
                if(item.optInt("_season",0)>0)merged.put("_season",item.optInt("_season"));
                if(item.optInt("_episode",0)>0)merged.put("_episode",item.optInt("_episode"));
                out.put(merged);}catch(JSONException ignored){out.put(item);}
        }
        return out;
    }
    private boolean sameTitle(JSONObject a,JSONObject b){
        String kind=a.optString("kind");
        if(!kind.isEmpty()&&!kind.equals(b.optString("kind"))
                &&!("episode".equals(kind)&&"series".equals(b.optString("kind"))))return false;
        String ai=NativeApi.homeIdentity(a),bi=NativeApi.homeIdentity(b);
        if(!ai.isEmpty()&&ai.equals(bi))return true;
        return a.optInt("seq",-1)>0&&a.optInt("seq",-2)==b.optInt("seq",-1);
    }
    /** Titles not in the home payloads: fetch real metadata once (bounded)
     *  so Continue can show its cover; until then the card stays hidden
     *  instead of rendering black and empty. */
    private void enrichContinueAsync(JSONArray rows){
        final NativeApi.Session s=session;final String pid=profile;
        if(s==null)return;
        java.util.List<JSONObject> missing=new java.util.ArrayList<>();
        for(int i=0;i<rows.length()&&missing.size()<8;i++){
            JSONObject item=rows.optJSONObject(i);if(item==null)continue;
            if(NativeParity.continueCardVisible(item.optString("name"),NativeImages.allowed(art(item,false))))continue;
            String kind=item.optString("kind");
            if(!"movie".equals(kind)&&!"series".equals(kind)
                    &&!"episode".equals(kind))continue;
            String key=kind+":"+NativeApi.homeIdentity(item)+":"+item.optInt("seq",0);
            if(continueTried.add(key))missing.add(item);
        }
        if(missing.isEmpty())return;
        detailsIo.submit(()->{
            boolean changed=false;
            for(JSONObject item:missing){
                try{
                    String name="",poster="";int season=0,episode=0;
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
                            poster=info.optString("poster",info.optString("backdrop"));
                        }else{
                            JSONObject payload=api.episodes(s,item);
                            name=payload.optString("series_name",
                                payload.optString("name",payload.optString("title")));
                            poster=payload.optString("poster",
                                payload.optString("backdrop",
                                payload.optString("poster_url")));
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
                        poster=info.optString("poster",info.optString("backdrop"));
                    }
                    if(!name.trim().isEmpty()&&!NativeImages.allowed(poster).isEmpty()){
                        JSONObject enriched=NativeApi.json("name",name,"poster_url",poster);
                        if(season>0)enriched.put("_season",season);
                        if(episode>0)enriched.put("_episode",episode);
                        continueEnriched.put(item.optString("kind")+":"+NativeApi.homeIdentity(item)+":"+item.optInt("seq",0),
                            enriched);
                        changed=true;}
                }catch(Exception ignored){}
            }
            if(changed)main.post(()->{
                if(session==s&&pid.equals(profile)&&"home".equals(tab)&&cachedHome!=null&&!isFinishing())
                    renderHome(cachedHome);});
        });
    }
    /** Section heading: purple accent + title, one style for every
     *  Home rail (Continuar / Top 10 Filmes / Top 10 Séries). */
    private void sectionHeading(LinearLayout sections,String title){
        LinearLayout heading=linear(LinearLayout.HORIZONTAL);heading.setGravity(Gravity.CENTER_VERTICAL);
        TextView label=text(title,tv?24:20,WHITE,true);
        label.setSingleLine(true);label.setEllipsize(TextUtils.TruncateAt.END);
        heading.addView(label,new LinearLayout.LayoutParams(0,-2,1));
        sections.addView(heading);gap(sections,10);
    }
    /** Landscape continue card (reference): 16:9 real backdrop/poster
     *  whole, title, T:E when the record carries it, remaining time
     *  and progress bar. Click resumes playback. */
    private LinearLayout continueCard(JSONObject item){
        int w=dp(tv?300:widthDp()>=700?272:232);
        LinearLayout card=linear(LinearLayout.VERTICAL);
        card.setFocusable(true);card.setClickable(true);card.setFocusableInTouchMode(tv);
        card.setBackground(navBg(false));padding(card,4);
        android.widget.FrameLayout artFrame=new android.widget.FrameLayout(this);
        artFrame.setBackground(bg(0xff20182f,0,10));artFrame.setClipChildren(true);
        ImageView image=new ImageView(this);
        image.setScaleType(ImageView.ScaleType.FIT_CENTER);
        image.setContentDescription(null);
        artFrame.addView(image,new android.widget.FrameLayout.LayoutParams(-1,-1));
        images.show(image,art(item,true));
        TextView playMark=text("▶",18,WHITE,true);playMark.setGravity(Gravity.CENTER);
        playMark.setPadding(dp(11),dp(7),dp(11),dp(7));
        playMark.setBackground(bg(0xaa241a3d,PURPLE,999));
        android.widget.FrameLayout.LayoutParams playParams=
            new android.widget.FrameLayout.LayoutParams(-2,-2);
        playParams.gravity=Gravity.CENTER;artFrame.addView(playMark,playParams);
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
                new android.widget.FrameLayout.LayoutParams(-1,dp(5));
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
        sectionHeading(sections,"Continuar assistindo");
        HorizontalScrollView rail=hScrollView();rail.setHorizontalScrollBarEnabled(false);
        rail.setClipChildren(true);rail.setClipToPadding(true);rail.setPadding(dp(2),dp(2),dp(2),dp(4));
        LinearLayout cards=linear(LinearLayout.HORIZONTAL);cards.setClipChildren(true);
        rail.addView(cards);sections.addView(rail);
        int cardWidth=dp(tv?300:widthDp()>=700?272:232);
        for(int i=0;i<rows.length();i++){JSONObject item=rows.optJSONObject(i);if(item==null)continue;
            if(!NativeParity.continueCardVisible(item.optString("name"),NativeImages.allowed(art(item,true))))continue;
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
        HorizontalScrollView rail=hScrollView();rail.setHorizontalScrollBarEnabled(false);
        // Clipped rails: the hollow rank stays in its reserved column and
        // cannot paint over the neighbouring cover/title while scrolling.
        rail.setClipChildren(true);rail.setClipToPadding(true);rail.setPadding(dp(2),dp(2),dp(2),dp(4));
        LinearLayout cards=linear(LinearLayout.HORIZONTAL);cards.setClipChildren(true);
        rail.addView(cards);sections.addView(rail);
        // Peek: o próximo card aparece parcialmente na borda, sinal
        // de rolagem sem sobrepor o card vizinho (clip da rail).
        double visible=tv?Math.max(3,columns()-1)+0.35:widthDp()>=700?4.6:widthDp()>=500?3.6:3.15;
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
            LinearLayout.LayoutParams rankParams=new LinearLayout.LayoutParams(rankWidth,NativeDisplay.posterHeight(w-dp(8)));
            rankParams.rightMargin=dp(4);
            pair.addView(rank,rankParams);
            LinearLayout c=posterCard(item,w,false);c.setClipChildren(true);
            c.setContentDescription("Posição "+(i+1)+" · "+item.optString("name"));
            pair.addView(c,new LinearLayout.LayoutParams(w,-2));
            LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-2,-2);p.rightMargin=dp(6);cards.addView(pair,p);
        }
        gap(sections,18);
    }
    private void warmArt(JSONArray rows){
        if(rows==null)return;java.util.List<String> urls=new java.util.ArrayList<>();
        for(int i=0;i<rows.length();i++){JSONObject item=rows.optJSONObject(i);if(item!=null)urls.add(art(item,false));}
        images.warm(urls);
    }
    private String art(JSONObject item,boolean wide){String[] keys=wide?new String[]{"backdrop_thumb","backdrop_url","backdrop","thumb","poster_url","logo","poster","tmdb_poster"}:new String[]{"thumb","poster_url","poster","logo","cover","tmdb_poster"};for(String k:keys){String src=item.optString(k);if(!NativeImages.allowed(src).isEmpty())return src;}return "";}
    private LinearLayout posterCard(JSONObject item,int w,boolean live){
        return posterCard(item,w,live,-1);
    }
    /** Card da réplica: Ao vivo = número + logo inteira + nome +
     *  categoria/EPG real da linha (se a lista embutir) + ▶; VOD =
     *  capa 2:3 inteira (FIT_CENTER, nunca recorte) + título em bloco
     *  fixo + ano/nota reais quando existem. Nada sobre a arte. */
    private LinearLayout posterCard(JSONObject item,int w,boolean live,int indexInPage){
        LinearLayout card=linear(live?LinearLayout.HORIZONTAL:LinearLayout.VERTICAL);card.setFocusable(true);card.setClickable(true);card.setFocusableInTouchMode(tv);card.setBackground(selectable(live&&item==livePreviewItem));padding(card,live?8:4);
        if(live)card.setGravity(Gravity.CENTER_VERTICAL);
        if(live&&indexInPage>=0){
            TextView number=text(NativeReplicaB.channelNumber(pageStack.size()*36,indexInPage),
                tv?15:13,PURPLE,true);
            number.setGravity(Gravity.CENTER);number.setIncludeFontPadding(false);
            card.addView(number,new LinearLayout.LayoutParams(dp(tv?46:40),-2));
        }
        ImageView image=live?new ImageView(this):new NativePosterImageView(this);
        image.setScaleType(ImageView.ScaleType.FIT_CENTER);
        image.setBackground(bg(0xff20182f,0,9));image.setClipToOutline(true);image.setContentDescription(null);
        String artwork=art(item,false);
        if(live||!NativeImages.allowed(artwork).isEmpty()){
            card.addView(image,new LinearLayout.LayoutParams(live?dp(tv?76:60):-1,live?dp(tv?48:38):-2));
            images.show(image,artwork);
        }else{
            android.widget.FrameLayout frame=new android.widget.FrameLayout(this);
            frame.setBackground(bg(0xff241a3d,EDGE,9));frame.setClipChildren(true);
            TextView placeholder=text(item.optString("name","Sem capa"),13,MUTED,true);
            placeholder.setGravity(Gravity.CENTER);placeholder.setMaxLines(4);
            placeholder.setEllipsize(TextUtils.TruncateAt.END);placeholder.setPadding(dp(8),dp(8),dp(8),dp(8));
            android.widget.FrameLayout.LayoutParams pp=new android.widget.FrameLayout.LayoutParams(-1,-1);
            pp.gravity=Gravity.CENTER;frame.addView(placeholder,pp);
            card.addView(frame,new LinearLayout.LayoutParams(-1,NativeDisplay.posterHeight(Math.max(1,w-dp(8)))));
        }
        String nameValue=item.optString("name","Título indisponível");
        TextView name=text(nameValue,tv?16:14,WHITE,true);name.setMaxLines(live?1:2);name.setEllipsize(TextUtils.TruncateAt.END);name.setIncludeFontPadding(false);
        if(live){
            LinearLayout copy=linear(LinearLayout.VERTICAL);
            LinearLayout.LayoutParams np=new LinearLayout.LayoutParams(0,-2,1);np.leftMargin=dp(12);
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
            card.addView(copy,np);
            TextView playMark=text("▶",16,PURPLE,true);playMark.setPadding(dp(8),0,dp(2),0);
            card.addView(playMark);
        }
        else{name.setMinLines(2);name.setPadding(dp(2),dp(5),dp(2),0);card.addView(name,new LinearLayout.LayoutParams(-1,-2));
            String meta=NativeReplicaB.cardMeta(item.optString("year"),
                item.optString("rating"));
            TextView metaView=text(meta,12,MUTED,false);metaView.setMaxLines(1);
            metaView.setMinLines(1);metaView.setEllipsize(TextUtils.TruncateAt.END);
            metaView.setPadding(dp(2),dp(2),dp(2),0);
            card.addView(metaView,new LinearLayout.LayoutParams(-1,-2));
            double fraction=NativeParity.progressFraction(item.optDouble("_position",0),item.optDouble("_duration",0));
            if(fraction>0){android.widget.ProgressBar bar=new android.widget.ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
                bar.setMax(1000);bar.setProgress((int)Math.round(fraction*1000));
                bar.setProgressTintList(android.content.res.ColorStateList.valueOf(PURPLE));
                card.addView(bar,new LinearLayout.LayoutParams(-1,dp(5)));}}
        card.setContentDescription(name.getText());card.setOnClickListener(v->details(item));return card;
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
        category=id;categoryKey=key;categoryName=name;after=0;pageStack.clear();
        if(!pendingSortOrder.isEmpty()){
            if(!id.isEmpty())saveSortOrder(tab,pendingSortOrder);pendingSortOrder="";}
        load();
    }
    /** Sidebar de categorias (TV paisagem): lista vertical rolável com
     *  contagem por categoria; D-pad entra/sai pelas bordas da grade. */
    private View categorySidebar(){
        LinearLayout box=linear(LinearLayout.VERTICAL);
        box.setBackground(bg(PANEL,EDGE,16));padding(box,10);
        box.addView(text("CATEGORIAS",12,PURPLE,true));gap(box,8);
        ScrollView scroll=scrollView();scroll.setVerticalScrollBarEnabled(false);
        LinearLayout list=linear(LinearLayout.VERTICAL);scroll.addView(list);
        box.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        addCategoryButtons(list,true);
        return box;
    }
    /** Faixa de chips de categorias (mobile retrato/toque). */
    private View categoryChips(){
        HorizontalScrollView scroll=hScrollView();
        scroll.setHorizontalScrollBarEnabled(false);scroll.setClipChildren(true);
        LinearLayout row=linear(LinearLayout.HORIZONTAL);scroll.addView(row);
        addCategoryButtons(row,false);
        return scroll;
    }
    private void addCategoryButtons(LinearLayout where,boolean vertical){
        boolean sport="sport".equals(tab);
        for(int index=sport?0:-1;index<categories.length();index++){
            JSONObject r=index<0?null:categories.optJSONObject(index);
            if(index>=0&&r==null)continue;
            String name=r==null?"Todos":r.optString("name",
                r.optString("category_name",r.optString("category","Categoria")));
            String id=r==null?"":r.optString("id",
                r.optString("category_id",r.optString("category")));
            String key=r==null?"":r.optString("cat_key");
            int count=r==null?catalogTotal:r.optInt("count",r.optInt("total",-1));
            boolean selected=id.equals(category)&&key.equals(categoryKey);
            Button b=categoryChip(name,count,selected,()->chooseCategory(id,key,name));
            LinearLayout.LayoutParams lp=vertical
                ? new LinearLayout.LayoutParams(-1,dp(50))
                : new LinearLayout.LayoutParams(-2,dp(48));
            if(vertical)lp.bottomMargin=dp(6);else lp.rightMargin=dp(8);
            where.addView(b,lp);
        }
        if(categories.length()>8){
            Button more=categoryChip("Filtrar…",-1,false,this::categoryDialog);
            LinearLayout.LayoutParams lp=vertical
                ? new LinearLayout.LayoutParams(-1,dp(50))
                : new LinearLayout.LayoutParams(-2,dp(48));
            where.addView(more,lp);
        }
    }
    /** Réplica Ao vivo/Filmes/Séries/Futebol: título+contagem, busca
     *  inline + organizar, categorias em sidebar (TV paisagem) ou
     *  chips (mobile), preview do canal ao lado da lista na TV e
     *  acima no mobile, grade de capas inteiras com foco visível e
     *  paginação fixa em fluxo (nada flutuando sobre o conteúdo). */
    private void renderPage(JSONObject d,boolean live){
        mainArea.removeAllViews();gap(mainArea,8);
        String title=live?(tab.equals("sport")?"Futebol e esportes":"Ao vivo"):tab.equals("movie")?"Filmes":"Séries";
        int total=d.optInt("total",d.optInt("count",-1));
        catalogTotal=d.optInt("catalog_total",category.isEmpty()?total:catalogTotal);
        data=NativeApi.family(NativeApi.array(d,"items"),session!=null&&session.parentalUnlocked());
        warmArt(data);
        LinearLayout titleRow=linear(LinearLayout.HORIZONTAL);titleRow.setGravity(Gravity.CENTER_VERTICAL);
        titleRow.addView(text(title,tv?27:23,WHITE,true),new LinearLayout.LayoutParams(-2,-2));
        String countText=NativeReplicaB.countLabel(total,live);
        if(!countText.isEmpty()){
            TextView countChip=text(countText,12,PURPLE,true);
            countChip.setPadding(dp(10),dp(5),dp(10),dp(5));
            countChip.setBackground(bg(0xff2a1c47,0xff6b4fae,14));
            LinearLayout.LayoutParams ccp=new LinearLayout.LayoutParams(-2,-2);
            ccp.leftMargin=dp(10);titleRow.addView(countChip,ccp);
        }
        View titleSpacer=new View(this);
        titleRow.addView(titleSpacer,new LinearLayout.LayoutParams(0,1,1));
        titleClockView=text(clockLabel(),tv?15:12,MUTED,true);titleClockView.setGravity(Gravity.CENTER);
        titleRow.addView(titleClockView);mainArea.addView(titleRow);gap(mainArea,8);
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
        mainArea.addView(bar);gap(mainArea,8);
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
        if(!sidebar&&(categories.length()>0||!tab.equals("sport"))){
            content.addView(categoryChips());gap(content,8);
        }
        message=text(data.length()==0
            ? NativeReplicaB.emptyLabel(tab,query,categoryName):"",13,MUTED,false);
        if(data.length()==0){content.addView(message);gap(content,6);}
        boolean beside=live&&data.length()>0
            &&NativeReplicaB.previewBesideList(tv,widthDp());
        LinearLayout liveRow=linear(LinearLayout.HORIZONTAL);
        if(beside)content.addView(liveRow,new LinearLayout.LayoutParams(-1,0,1));
        else if(live&&data.length()>0){content.addView(livePreviewPane());gap(content,8);}
        int contentWidthDp=widthDp()-28-(sidebar?NativeReplicaB.sidebarWidthDp(widthDp())+10:0)
            -(beside?NativeReplicaB.previewWidthDp(widthDp())+10:0);
        final int cols=live?1:NativeReplicaB.contentColumns(contentWidthDp,tv);
        grid=new NativePosterGrid(this,tv);grid.setNumColumns(cols);
        grid.setHorizontalSpacing(dp(7));grid.setVerticalSpacing(dp(7));
        grid.setStretchMode(GridView.STRETCH_COLUMN_WIDTH);
        GradientDrawable ring=bg(0,WHITE,10);ring.setStroke(dp(tv?3:2),WHITE);grid.setSelector(ring);
        grid.setAdapter(new BaseAdapter(){
            public int getCount(){return data.length();}
            public Object getItem(int p){return data.optJSONObject(p);}
            public long getItemId(int p){return p;}
            public View getView(int p,View old,ViewGroup parent){
                JSONObject i=data.optJSONObject(p);if(i==null)return text("",12,MUTED,false);
                int available=grid.getWidth()>0?grid.getWidth():dp(Math.max(200,contentWidthDp));
                LinearLayout cell=posterCard(i,(available-dp(7)*(cols-1))/cols,live,p);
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
            ScrollView previewScroll=scrollView();
            previewScroll.setVerticalScrollBarEnabled(false);
            previewScroll.addView(livePreviewPane());
            LinearLayout.LayoutParams pp=new LinearLayout.LayoutParams(
                dp(NativeReplicaB.previewWidthDp(widthDp())),-1);
            pp.leftMargin=dp(10);liveRow.addView(previewScroll,pp);
        }else content.addView(grid,new LinearLayout.LayoutParams(-1,0,1));
        // Fixed pagination bar in the layout (never floating over content):
        // Anterior | faixa/total | Próxima, always in the same place.
        LinearLayout pages=linear(LinearLayout.HORIZONTAL);
        pages.setGravity(Gravity.CENTER_VERTICAL);pages.setBackground(bg(PANEL,EDGE,14));padding(pages,6);
        Object next=d.opt("next");
        boolean hasNext=next instanceof Number;
        if(!pageStack.isEmpty()||hasNext){
            boolean canPrev=!pageStack.isEmpty();
            Button prev=button("← Anterior",false,()->{if(!pageStack.isEmpty()){after=pageStack.remove(pageStack.size()-1);load();}});
            prev.setEnabled(canPrev);prev.setAlpha(canPrev?1f:0.35f);
            pages.addView(prev,new LinearLayout.LayoutParams(0,dp(48),1));
            int from=data.length()==0?0:pageStack.size()*36+1,to=pageStack.size()*36+data.length();
            String range=String.format(java.util.Locale.forLanguageTag("pt-BR"),"%,d–%,d",from,to)
                +(total>=0?" de "+String.format(java.util.Locale.forLanguageTag("pt-BR"),"%,d",total):"");
            TextView rangeView=text(range,13,MUTED,true);rangeView.setGravity(Gravity.CENTER);
            pages.addView(rangeView,new LinearLayout.LayoutParams(0,-2,1));
            Button nextButton=button("Próxima →",hasNext,()->{if(hasNext){pageStack.add(after);after=((Number)next).intValue();load();}});
            nextButton.setEnabled(hasNext);nextButton.setAlpha(hasNext?1f:0.35f);
            pages.addView(nextButton,new LinearLayout.LayoutParams(0,dp(48),1));
            gap(content,6);content.addView(pages);
        }
        if(live&&data.length()>0)selectLivePreview(data.optJSONObject(0));
        if(tv&&grid.getCount()>0){grid.setSelection(0);grid.requestFocus();}
    }
    /** Preview do canal (réplica): selo AO VIVO + categoria, logo
     *  inteira em caixa própria, título uma vez, EPG AGORA/A seguir em
     *  linhas separadas com barra de progresso e Assistir/Programação
     *  em linha própria — nenhum botão sobre título ou arte. EPG é
     *  100% da lista; sem EPG, texto honesto, nada inventado. */
    private View livePreviewPane(){
        LinearLayout pane=linear(LinearLayout.VERTICAL);
        pane.setBackground(bg(PANEL,EDGE,16));padding(pane,12);
        LinearLayout badges=linear(LinearLayout.HORIZONTAL);badges.setGravity(Gravity.CENTER_VERTICAL);
        TextView liveBadge=text("● AO VIVO",12,WHITE,true);
        liveBadge.setPadding(dp(10),dp(5),dp(10),dp(5));
        liveBadge.setBackground(bg(0xff6338a7,0,14));badges.addView(liveBadge);
        livePreviewCategory=text("",12,PURPLE,true);livePreviewCategory.setMaxLines(1);
        livePreviewCategory.setEllipsize(TextUtils.TruncateAt.END);
        livePreviewCategory.setPadding(dp(10),dp(5),dp(10),dp(5));
        livePreviewCategory.setBackground(bg(0xff2a1c47,0xff6b4fae,14));
        LinearLayout.LayoutParams bcp=new LinearLayout.LayoutParams(0,-2,1);
        bcp.leftMargin=dp(8);badges.addView(livePreviewCategory,bcp);
        pane.addView(badges);gap(pane,10);
        livePreviewArt=new ImageView(this);livePreviewArt.setScaleType(ImageView.ScaleType.FIT_CENTER);
        livePreviewArt.setBackground(bg(0xff20182f,0,12));livePreviewArt.setClipToOutline(true);
        livePreviewArt.setContentDescription(null);
        pane.addView(livePreviewArt,new LinearLayout.LayoutParams(-1,dp(tv?150:92)));
        gap(pane,10);
        livePreviewTitle=text("",tv?22:18,WHITE,true);livePreviewTitle.setMaxLines(2);
        livePreviewTitle.setEllipsize(TextUtils.TruncateAt.END);pane.addView(livePreviewTitle);
        gap(pane,6);
        livePreviewGuide=text("Consultando programação…",tv?15:13,WHITE,false);
        livePreviewGuide.setMaxLines(2);livePreviewGuide.setEllipsize(TextUtils.TruncateAt.END);
        livePreviewGuide.setLineSpacing(dp(2),1.15f);pane.addView(livePreviewGuide);gap(pane,4);
        livePreviewBar=new android.widget.ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        livePreviewBar.setMax(1000);livePreviewBar.setProgress(0);
        livePreviewBar.setProgressTintList(android.content.res.ColorStateList.valueOf(PURPLE));
        pane.addView(livePreviewBar,new LinearLayout.LayoutParams(-1,dp(5)));gap(pane,6);
        livePreviewNext=text("",tv?14:13,MUTED,false);livePreviewNext.setMaxLines(1);
        livePreviewNext.setEllipsize(TextUtils.TruncateAt.END);pane.addView(livePreviewNext);
        gap(pane,10);
        LinearLayout actions=linear(LinearLayout.HORIZONTAL);
        livePreviewWatch=button("▶ Assistir",true,()->{if(livePreviewItem!=null)play(livePreviewItem);});
        actions.addView(livePreviewWatch,new LinearLayout.LayoutParams(0,dp(52),1));
        Button guide=button("Programação",false,this::liveGuideDialog);
        LinearLayout.LayoutParams gp=new LinearLayout.LayoutParams(0,dp(52),1);gp.leftMargin=dp(8);
        actions.addView(guide,gp);pane.addView(actions);
        return pane;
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
        HorizontalScrollView chipsScroll=hScrollView();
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
        LinearLayout box=linear(LinearLayout.VERTICAL);padding(box,16);
        box.setBackground(bg(PANEL,EDGE,20));
        LinearLayout head=linear(LinearLayout.HORIZONTAL);head.setGravity(Gravity.CENTER_VERTICAL);
        ImageView logo=new ImageView(this);logo.setScaleType(ImageView.ScaleType.FIT_CENTER);
        logo.setBackground(bg(0xff20182f,0,10));logo.setClipToOutline(true);
        images.show(logo,art(livePreviewItem,false));
        head.addView(logo,new LinearLayout.LayoutParams(dp(tv?92:68),dp(tv?58:44)));
        LinearLayout headCopy=linear(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams hcp=new LinearLayout.LayoutParams(0,-2,1);hcp.leftMargin=dp(12);
        TextView channel=text(livePreviewItem.optString("name","Canal"),20,WHITE,true);
        channel.setMaxLines(1);channel.setEllipsize(TextUtils.TruncateAt.END);
        headCopy.addView(channel);
        headCopy.addView(text("Programação da lista · dias disponíveis no EPG",12,MUTED,false));
        head.addView(headCopy,hcp);box.addView(head);gap(box,12);
        if(!addGuideSections(box,liveGuideRows,liveGuideDays))
            box.addView(text("A lista não disponibilizou programação para este canal.",14,MUTED,false));
        gap(box,12);
        LinearLayout actions=linear(LinearLayout.HORIZONTAL);
        Button watch=button("▶ Assistir",true,()->{if(livePreviewItem!=null)play(livePreviewItem);});
        actions.addView(watch,new LinearLayout.LayoutParams(0,dp(52),1));
        Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        Button back=button("Voltar",false,dialog::dismiss);
        LinearLayout.LayoutParams bp=new LinearLayout.LayoutParams(0,dp(52),1);bp.leftMargin=dp(8);
        actions.addView(back,bp);box.addView(actions);
        ScrollView scroll=scrollView();scroll.addView(box);
        dialog.setContentView(scroll);dialog.show();
        if(dialog.getWindow()!=null){
            dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
            dialog.getWindow().setLayout(
                Math.min(getResources().getDisplayMetrics().widthPixels-dp(28),dp(tv?720:560)),
                Math.min(getResources().getDisplayMetrics().heightPixels-dp(48),dp(760)));}
        if(tv)watch.requestFocus();
    }
    private void selectLivePreview(JSONObject item){
        if(item==null||session==null)return;livePreviewItem=item;liveGuideRows=new JSONArray();liveGuideDays=new JSONArray();
        if(livePreviewTitle!=null)livePreviewTitle.setText(item.optString("name","Canal"));
        if(livePreviewCategory!=null){
            String secondary=NativeParity.liveSecondaryLabel(item.optString("name",""),
                item.optString("category_name",item.optString("group","")));
            livePreviewCategory.setText(secondary);
            livePreviewCategory.setVisibility(secondary.isEmpty()?View.GONE:View.VISIBLE);
        }
        if(livePreviewArt!=null)images.show(livePreviewArt,art(item,false));
        if(livePreviewGuide!=null)livePreviewGuide.setText("Consultando programação…");
        if(livePreviewNext!=null)livePreviewNext.setText("");
        if(livePreviewBar!=null)livePreviewBar.setProgress(0);
        if(grid!=null)grid.invalidateViews();
        final NativeApi.Session s=session;
        if(guideTask!=null)guideTask.cancel(true);
        guideTask=guideIo.submit(()->{
            try{
                JSONObject schedule=api.epgSchedule(s,item);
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
                    liveGuideRows=rows;liveGuideDays=days;
                    livePreviewGuide.setText(shownFinal);
                    if(livePreviewNext!=null)livePreviewNext.setText(nextFinal);
                    if(livePreviewBar!=null)livePreviewBar.setProgress(progress);}});
            }catch(Exception e){
                main.post(()->{if(livePreviewItem==item&&livePreviewGuide!=null)
                    livePreviewGuide.setText("Programação indisponível no momento.");});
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
                saveSortOrder(family,value);after=0;pageStack.clear();load();});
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
        final JSONArray list=categories;final Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout sheet=linear(LinearLayout.VERTICAL);sheet.setPadding(dp(16),dp(18),dp(16),dp(16));sheet.setBackground(bg(PANEL,EDGE,22));sheet.addView(text(tab.equals("sport")?"Categorias de esportes":tab.equals("live")?"Categorias do Ao vivo":"Categorias",24,WHITE,true));gap(sheet,8);
        EditText search=new EditText(this);search.setSingleLine(true);search.setHint("Filtrar categorias");search.setTextColor(WHITE);search.setHintTextColor(MUTED);search.setPadding(dp(13),dp(8),dp(13),dp(8));search.setBackground(bg(BG,EDGE,12));sheet.addView(search,new LinearLayout.LayoutParams(-1,dp(48)));gap(sheet,8);
        ScrollView scroll=scrollView();LinearLayout choices=linear(LinearLayout.VERTICAL);scroll.addView(choices);sheet.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        Runnable rebuild=()->{choices.removeAllViews();String q=search.getText().toString().trim().toLowerCase(java.util.Locale.ROOT);
            for(int index=tab.equals("sport")?0:-1;index<list.length();index++){JSONObject r=index<0?null:list.optJSONObject(index);if(index>=0&&r==null)continue;
                String name=r==null?"Todos":r.optString("name",r.optString("category_name",r.optString("category","Categoria")));
                if(!name.toLowerCase(java.util.Locale.ROOT).contains(q))continue;String id=r==null?"":r.optString("id",r.optString("category_id",r.optString("category"))),key=r==null?"":r.optString("cat_key");int count=r==null?catalogTotal:r.optInt("count",r.optInt("total",-1));boolean selected=id.equals(category)&&key.equals(categoryKey);
                Button b=button(name+(count>=0?"   ·   "+String.format(java.util.Locale.forLanguageTag("pt-BR"),"%,d",count):"")+(selected?"  ✓":""),selected,()->{category=id;categoryKey=key;categoryName=name;after=0;pageStack.clear();if(!pendingSortOrder.isEmpty()){if(!id.isEmpty())sortOrders.put(tab,pendingSortOrder);pendingSortOrder="";}dialog.dismiss();load();});
                b.setGravity(Gravity.CENTER_VERTICAL|Gravity.START);LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.bottomMargin=dp(5);choices.addView(b,lp);if(tv&&selected)b.requestFocus();
            }
        };search.addTextChangedListener(new android.text.TextWatcher(){public void beforeTextChanged(CharSequence a,int b,int c,int d){}public void onTextChanged(CharSequence a,int b,int before,int count){rebuild.run();}public void afterTextChanged(android.text.Editable e){}});rebuild.run();sheet.addView(button("Fechar",false,()->{pendingSortOrder="";dialog.dismiss();}));dialog.setContentView(sheet);Window win=dialog.getWindow();if(win!=null){win.setBackgroundDrawableResource(android.R.color.transparent);win.setGravity(tv?Gravity.CENTER:Gravity.BOTTOM);win.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE|WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);}dialog.show();if(win!=null)win.setLayout(tv?Math.min(dp(580),getResources().getDisplayMetrics().widthPixels-dp(36)):-1,(int)(getResources().getDisplayMetrics().heightPixels*(tv?.78:.84)));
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
        boolean series="series".equals(item.optString("kind"));
        Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        ScrollView sc=scrollView();sc.setFillViewport(true);
        sc.setVerticalScrollBarEnabled(false);
        LinearLayout content=linear(LinearLayout.VERTICAL);content.setClipChildren(true);
        content.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
            new int[]{0xff171126,BG,0xff05050a}));
        sc.addView(content);
        int dialogWidthDp=NativeFrenteC.detailsDialogWidthDp(widthDp(),tv);
        // Barra superior em fluxo próprio: Voltar + tipo, sem cobrir a arte.
        LinearLayout topBar=linear(LinearLayout.HORIZONTAL);
        topBar.setGravity(Gravity.CENTER_VERTICAL);
        topBar.setPadding(dp(14),dp(12),dp(14),dp(10));
        Button back=button(tv?"‹  Voltar":"‹",false,dialog::dismiss);
        back.setContentDescription("Voltar");
        if(!tv)back.setTextSize(22);
        topBar.addView(back,new LinearLayout.LayoutParams(tv?-2:dp(52),dp(48)));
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
        content.addView(topBar);
        // Backdrop inteiro (FIT_CENTER, sem crop) em caixa 16:9 reservada.
        ImageView backdrop=new ImageView(this);backdrop.setScaleType(ImageView.ScaleType.FIT_CENTER);
        backdrop.setBackgroundColor(0xff05050a);backdrop.setClipToOutline(true);
        backdrop.setContentDescription(null);
        String wide=art(item,true);
        int heroHeight=dp(NativeFrenteC.detailsHeroHeightDp(dialogWidthDp,tv));
        if(NativeImages.allowed(wide).isEmpty())backdrop.setVisibility(View.GONE);
        else images.show(backdrop,wide);
        content.addView(backdrop,new LinearLayout.LayoutParams(-1,heroHeight));
        LinearLayout body=linear(LinearLayout.VERTICAL);
        body.setPadding(dp(tv?26:18),dp(18),dp(tv?26:18),dp(22));
        content.addView(body);
        LinearLayout head=linear(LinearLayout.HORIZONTAL);head.setGravity(Gravity.TOP);
        ImageView poster=new NativePosterImageView(this);poster.setScaleType(ImageView.ScaleType.FIT_CENTER);
        poster.setBackground(bg(0xff05050a,EDGE,14));poster.setClipToOutline(true);
        String cover=art(item,false);
        int posterWidth=dp(NativeFrenteC.detailsPosterWidthDp(widthDp(),tv));
        if(posterWidth==0||NativeImages.allowed(cover).isEmpty())poster.setVisibility(View.GONE);
        else images.show(poster,cover);
        head.addView(poster,new LinearLayout.LayoutParams(posterWidth,
            NativeDisplay.posterHeight(Math.max(posterWidth,1))));
        LinearLayout copy=linear(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams copyParams=new LinearLayout.LayoutParams(0,-2,1);
        if(posterWidth>0)copyParams.leftMargin=dp(16);
        head.addView(copy,copyParams);
        TextView title=text(item.optString("name",item.optString("seriesName","Título")),tv?34:26,WHITE,true);
        title.setMaxLines(3);title.setEllipsize(TextUtils.TruncateAt.END);
        title.setLineSpacing(0,1.08f);copy.addView(title);
        gap(copy,10);
        HorizontalScrollView chipsScroll=hScrollView();
        chipsScroll.setHorizontalScrollBarEnabled(false);
        LinearLayout chipsRow=linear(LinearLayout.HORIZONTAL);
        chipsScroll.addView(chipsRow);
        copy.addView(chipsScroll);
        fillMetaChips(chipsRow,item,item);
        body.addView(head);gap(body,18);
        // Assistir + Favorito na mesma linha, larguras repartidas (sem corte).
        long resume=0;try{if(profiles!=null)resume=profiles.resume(s,profile,item);}catch(Exception ignored){}
        final JSONObject[] firstEpisode=new JSONObject[1];
        final LinearLayout seasonsBox=linear(LinearLayout.VERTICAL);
        Button watch=button(NativeFrenteC.watchLabel(series,resume,""),true,()->{
            if(series&&firstEpisode[0]==null){
                sc.post(()->sc.smoothScrollTo(0,Math.max(0,seasonsBox.getTop())));
            }else{dialog.dismiss();
                if(series)playEpisode(item,firstEpisode[0],dialog);else play(item);}});
        watch.setTextSize(tv?19:16);
        LinearLayout actions=linear(LinearLayout.HORIZONTAL);
        actions.setGravity(Gravity.CENTER_VERTICAL);
        actions.addView(watch,new LinearLayout.LayoutParams(0,dp(56),3));
        if(profiles!=null){
            Button favorite=button(NativeFrenteC.favoriteLabel(isFavorite(item)),
                isFavorite(item),()->{});
            favorite.setTextSize(tv?17:15);
            favorite.setContentDescription(isFavorite(item)
                ?"Remover dos favoritos":"Favoritar · adicionar à Minha lista");
            favorite.setOnClickListener(v->{
                favorite.setEnabled(false);
                toggleFavorite(item,()->{
                    boolean on=isFavorite(item);
                    favorite.setText(NativeFrenteC.favoriteLabel(on));
                    favorite.setBackground(selectable(on));
                    favorite.setContentDescription(on
                        ?"Remover dos favoritos"
                        :"Favoritar · adicionar à Minha lista");
                    favorite.setEnabled(true);});
                // Se a sincronização falhar, o botão volta a ficar clicável.
                main.postDelayed(()->favorite.setEnabled(true),20000);});
            LinearLayout.LayoutParams favParams=new LinearLayout.LayoutParams(0,dp(56),2);
            favParams.leftMargin=dp(10);actions.addView(favorite,favParams);
        }
        body.addView(actions);
        // Trailer só com campo real (sem campo, sem botão).
        LinearLayout trailerBox=linear(LinearLayout.VERTICAL);body.addView(trailerBox);
        addTrailerButton(trailerBox,item);
        gap(body,20);
        body.addView(text("SINOPSE",13,PURPLE,true));gap(body,6);
        String known=NativeParity.detailSynopsis(item.optString("plot"),item.optString("overview"),item.optString("snapshot_plot"));
        TextView synopsis=text(known.isEmpty()?"Carregando sinopse…":known,15,0xffddd6f2,false);
        synopsis.setLineSpacing(0,1.35f);body.addView(synopsis);gap(body,8);
        Button retry=button("Tentar carregar a sinopse novamente",false,()->{});
        retry.setVisibility(View.GONE);body.addView(retry,new LinearLayout.LayoutParams(-1,dp(49)));
        // Elenco em cards (foto real ou inicial), direção separada.
        LinearLayout castBox=linear(LinearLayout.VERTICAL);body.addView(castBox);
        addCastRail(castBox,item);
        // Série: temporadas e episódios dentro dos Detalhes.
        if(series){gap(body,4);body.addView(seasonsBox);
            loadDetailsSeasons(seasonsBox,item,dialog,watch,firstEpisode);}
        // Relacionados reais do payload, preenchidos com os metadados.
        LinearLayout relatedBox=linear(LinearLayout.VERTICAL);body.addView(relatedBox);
        dialog.setContentView(sc);Window win=dialog.getWindow();
        if(win!=null){win.setBackgroundDrawableResource(android.R.color.transparent);
            win.setGravity(tv?Gravity.CENTER:Gravity.BOTTOM);}
        dialog.show();
        if(win!=null)win.setLayout(dp(dialogWidthDp),
            (int)(getResources().getDisplayMetrics().heightPixels
                *NativeFrenteC.detailsDialogHeightFraction(tv)));
        if(tv)watch.requestFocus();
        String kind=item.optString("kind");
        if(!"movie".equals(kind)&&!"series".equals(kind)){
            if(known.isEmpty())synopsis.setText("Sinopse não disponibilizada nesta lista.");
            return;
        }
        final int[] token={0};
        Runnable[] loadRef=new Runnable[1];
        loadRef[0]=()->{
            final int mark=++token[0];final long started=System.currentTimeMillis();
            retry.setVisibility(View.GONE);
            if(known.isEmpty())synopsis.setText("Carregando sinopse…");
            main.postDelayed(()->{
                if(mark!=token[0]||!dialog.isShowing()||isFinishing())return;
                if("retry".equals(NativeParity.detailsState(started,System.currentTimeMillis(),false,false))
                        &&known.isEmpty()){
                    synopsis.setText("Não foi possível carregar a sinopse agora.");
                    retry.setVisibility(View.VISIBLE);
                }
            },NativeParity.DETAILS_TIMEOUT_MS+250);
            detailsIo.submit(()->{
                try{
                    JSONObject info=api.metadata(s,item);
                    main.post(()->{
                        if(mark!=token[0]||session!=s||!pid.equals(profile)||!dialog.isShowing()||isFinishing())return;
                        token[0]++;
                        String plot=NativeParity.detailSynopsis(info.optString("overview"),info.optString("plot"),known);
                        synopsis.setText(plot.isEmpty()?"Sinopse não disponibilizada nesta lista.":plot);
                        retry.setVisibility(View.GONE);
                        String realTitle=info.optString("title",info.optString("name"));
                        if(!realTitle.trim().isEmpty())title.setText(realTitle.trim());
                        fillMetaChips(chipsRow,info,item);
                        addCastRail(castBox,info);
                        String realBackdrop=info.optString("backdrop");
                        if(!NativeImages.allowed(realBackdrop).isEmpty()){
                            backdrop.setVisibility(View.VISIBLE);images.show(backdrop,realBackdrop);}
                        String realPoster=info.optString("poster");
                        if(!NativeImages.allowed(realPoster).isEmpty()&&posterWidth>0){
                            poster.setVisibility(View.VISIBLE);images.show(poster,realPoster);}
                        if(trailerBox.getChildCount()==0)addTrailerButton(trailerBox,info);
                        addRelatedRails(relatedBox,item,info,dialog);
                    });
                }catch(Exception failure){
                    main.post(()->{
                        if(mark!=token[0]||session!=s||!pid.equals(profile)||!dialog.isShowing()||isFinishing())return;
                        token[0]++;
                        if(known.isEmpty()){
                            synopsis.setText("Não foi possível carregar a sinopse agora.");
                            retry.setVisibility(View.VISIBLE);
                        }
                    });
                }
            });
        };
        retry.setOnClickListener(v->loadRef[0].run());
        loadRef[0].run();
    }
    /** Chips de metadados reais em faixa rolável: nunca cortam nem sobrepõem. */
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
        java.util.List<String[]> raw=new java.util.ArrayList<>();
        JSONArray people=NativeApi.array(source,"cast");
        for(int n=0;n<people.length();n++){
            JSONObject person=people.optJSONObject(n);
            if(person!=null)raw.add(new String[]{person.optString("name"),
                person.optString("character"),person.optString("photo")});
            else if(people.optString(n)!=null)
                raw.add(new String[]{people.optString(n),"",""});
        }
        if(raw.isEmpty())raw=NativeFrenteC.castFromFlat(
            source.optString("cast",source.optString("actors")));
        return NativeFrenteC.cleanCast(raw,12);
    }
    /** Elenco: cards lado a lado com foto inteira ou inicial; sem dado, sem seção. */
    private void addCastRail(LinearLayout box,JSONObject source){
        java.util.List<String[]> people=castPeople(source);
        String director=source.optString("director").trim();
        if(people.isEmpty()&&director.isEmpty()){box.removeAllViews();
            box.setVisibility(View.GONE);return;}
        box.removeAllViews();box.setVisibility(View.VISIBLE);
        gap(box,14);
        if(!people.isEmpty()){
            box.addView(text("ELENCO",13,PURPLE,true));gap(box,10);
            HorizontalScrollView scroll=hScrollView();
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
        box.removeAllViews();
        gap(box,16);
        box.addView(text("TEMPORADAS E EPISÓDIOS",13,PURPLE,true));gap(box,8);
        TextView status=text("Carregando temporadas…",14,MUTED,false);
        box.addView(status);
        detailsIo.submit(()->{
            try{
                JSONObject payload=api.episodes(s,item);
                JSONArray list=NativeApi.family(
                    NativeApi.array(payload,"episodes","items"),
                    s.parentalUnlocked());
                main.post(()->{
                    if(session!=s||!pid.equals(profile)||!dialog.isShowing()
                            ||isFinishing())return;
                    if(list.length()==0){
                        status.setText("Temporadas indisponíveis nesta lista.");
                        return;}
                    java.util.TreeMap<Integer,java.util.List<JSONObject>> seasons=
                        groupSeasons(list);
                    status.setText(NativeFrenteC.episodesSummary(
                        seasons.size(),list.length()));
                    renderSeasonPicker(box,item,dialog,seasons);
                    java.util.List<JSONObject> first=seasons.get(seasons.firstKey());
                    if(first!=null&&!first.isEmpty()){
                        firstEpisode[0]=first.get(0);
                        String ep=first.get(0).optString("episode",
                            first.get(0).optString("episode_num","")).trim();
                        if(!ep.isEmpty())watch.setText(NativeFrenteC.watchLabel(
                            true,0,"T"+seasons.firstKey()+":E"+ep));
                    }
                });
            }catch(Exception failure){
                main.post(()->{
                    if(session!=s||!dialog.isShowing()||isFinishing())return;
                    status.setText("Não foi possível carregar as temporadas agora.");
                    Button again=button("Tentar novamente",false,()->{});
                    again.setOnClickListener(v->loadDetailsSeasons(
                        box,item,dialog,watch,firstEpisode));
                    LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,dp(49));
                    lp.topMargin=dp(8);box.addView(again,lp);
                });
            }
        });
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
        HorizontalScrollView chipsScroll=hScrollView();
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
        seen.add(item.optString("kind")+":"+NativeApi.homeIdentity(item)+":"+item.optInt("seq",0));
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
                String key=row.optString("kind")+":"+NativeApi.homeIdentity(row)+":"+row.optInt("seq",0);
                if(!seen.add(key))continue;
                visible.put(row);}
            if(visible.length()==0)continue;
            warmArt(visible);
            gap(box,16);
            box.addView(text(rail[1].toUpperCase(java.util.Locale.forLanguageTag("pt-BR")),13,PURPLE,true));
            gap(box,8);
            HorizontalScrollView scroll=hScrollView();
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
            JSONArray list=NativeApi.family(NativeApi.array(r,"episodes","items"),s.parentalUnlocked());
            if(list.length()==0){Toast.makeText(this,"Temporadas indisponíveis nesta lista.",Toast.LENGTH_LONG).show();return;}
            java.util.TreeMap<Integer,java.util.List<JSONObject>> seasons=groupSeasons(list);
            Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
            ScrollView sc=scrollView();LinearLayout content=linear(LinearLayout.VERTICAL);
            content.setPadding(dp(18),dp(16),dp(18),dp(16));content.setBackground(bg(PANEL,EDGE,20));
            sc.addView(content);
            LinearLayout head=linear(LinearLayout.HORIZONTAL);head.setGravity(Gravity.CENTER_VERTICAL);
            ImageView cover=new ImageView(this);cover.setScaleType(ImageView.ScaleType.FIT_CENTER);
            cover.setBackground(bg(BG,0,10));images.show(cover,art(item,false));
            head.addView(cover,new LinearLayout.LayoutParams(dp(tv?110:84),NativeDisplay.posterHeight(dp(tv?110:84))));
            LinearLayout headCopy=linear(LinearLayout.VERTICAL);
            LinearLayout.LayoutParams hcp=new LinearLayout.LayoutParams(0,-2,1);hcp.leftMargin=dp(14);
            headCopy.addView(text("SÉRIE",12,PURPLE,true));
            headCopy.addView(text(item.optString("name"),tv?27:22,WHITE,true));
            headCopy.addView(text(NativeFrenteC.episodesSummary(
                seasons.size(),list.length()),14,MUTED,false));
            head.addView(headCopy,hcp);content.addView(head);gap(content,14);
            renderSeasonPicker(content,item,dialog,seasons);
            gap(content,12);content.addView(button("Voltar",false,dialog::dismiss));
            dialog.setContentView(sc);
            Window win=dialog.getWindow();
            if(win!=null){win.setBackgroundDrawableResource(android.R.color.transparent);
                win.setGravity(tv?Gravity.CENTER:Gravity.BOTTOM);}
            dialog.show();
            if(win!=null)win.setLayout(tv?Math.min(dp(760),getResources().getDisplayMetrics().widthPixels-dp(36)):-1,
                (int)(getResources().getDisplayMetrics().heightPixels*(tv?.88:.92)));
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
        images.show(logo,art(item,false));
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
        ScrollView scroll=scrollView();scroll.addView(box);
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
    private void play(JSONObject item){if(session==null||busy)return;final NativeApi.Session s=session;final String pid=profile;
        request(()->api.authorize(s,item),url->{Intent i=new Intent(this,NativePlayerActivity.class);i.putExtra("url",url);i.putExtra("title",item.optString("name"));boolean live="live".equals(item.optString("kind"));i.putExtra("live",live);
            i.putExtra("category",item.optString("category_name",item.optString("group",categoryName)));
            {int index=-1;if(live)for(int n=0;n<data.length();n++)if(data.optJSONObject(n)==item){index=n;break;}
                NativeLiveSession.install(api,s,index>=0?data:new JSONArray().put(item),Math.max(0,index),pid);}long resume=0;try{if(profiles!=null&&!live)resume=profiles.resume(s,pid,item);}catch(Exception ignored){}i.putExtra("resume_ms",resume);
            playing=item;playingSession=s;playingProfile=pid;lastProgress=0;
            if(!live)i.putExtra("progress_receiver",new PlaybackReceiver(this,s,pid,item));
            startActivityForResult(i,77);});}
    private static final class PlaybackReceiver extends ResultReceiver {
        final WeakReference<NativeMainActivity> host;final NativeApi.Session s;final String profile;final JSONObject item;
        PlaybackReceiver(NativeMainActivity a,NativeApi.Session s,String p,JSONObject item){super(a.main);host=new WeakReference<>(a);this.s=s;profile=p;this.item=item;}
        @Override protected void onReceiveResult(int code,Bundle result){NativeMainActivity a=host.get();if(a!=null&&result!=null)a.checkpoint(s,profile,item,result.getLong("position_ms",0),result.getLong("duration_ms",0));}
    }
    private void checkpoint(NativeApi.Session s,String pid,JSONObject item,long position,long duration){
        if(session!=s||profiles==null||!pid.equals(profile)||item==null||position<3000||duration<=0||position>duration+5000||"live".equals(item.optString("kind"))||Math.abs(position-lastProgress)<1000)return;lastProgress=position;final NativeProfiles snapshot=profiles;
        io.submit(()->{try{JSONObject val=NativeApi.json("position",position/1000.0,"duration",duration/1000.0,"completed",position>=duration-20000&&position>duration*.90);
            // T:E real do episodio em reproducao, para o card
            // Continuar mostrar "T2:E5" sem inventar nada.
            int season=item.optInt("season",item.optInt("season_number",0));
            int episode=item.optInt("episode",item.optInt("episode_num",0));
            if(season>0&&episode>0){val.put("season",season);val.put("episode",episode);}JSONObject response=api.profileCloud(s,snapshot.change(s,"progress",pid,item,val));NativeProfiles updated=new NativeProfiles(response);main.post(()->{if(session==s&&pid.equals(profile)&&!isFinishing())profiles=updated;});NativeProfiles.requireNoConflict(response);}catch(Exception ignored){}});
    }
    @Override protected void onActivityResult(int request,int result,Intent data){super.onActivityResult(request,result,data);if(request==77){verifySession();if(result==RESULT_OK&&data!=null)checkpoint(playingSession,playingProfile,playing,data.getLongExtra("position_ms",0),data.getLongExtra("duration_ms",0));playing=null;}}
    @Override public void onConfigurationChanged(Configuration config){super.onConfigurationChanged(config);tv=isTv();if(session!=null){generation++;busy=false;if(profilePickerVisible)showProfilePicker();else{showShell();load();}}else showActivation(store.paused()?"Sessão local encerrada.":"Verifique a ativação.");}
    @Override public void onBackPressed(){
        if(profilePickerVisible){if(profileChosen){showShell();load();}else new AlertDialog.Builder(this).setMessage("Deseja sair do WhoVision?").setPositiveButton("Sair",(d,w)->finish()).setNegativeButton("Continuar",null).show();return;}
        if(collectionOpen){collectionOpen=false;showShell();load();return;}
        if(session!=null&&!query.isEmpty()){query="";after=0;pageStack.clear();showShell();load();return;}
        if(session!=null&&!tab.equals("home")){switchTab("home");return;}new AlertDialog.Builder(this).setMessage("Deseja sair do WhoVision?").setPositiveButton("Sair",(d,w)->finish()).setNegativeButton("Continuar",null).show();}
    @Override protected void onDestroy(){generation++;session=null;refreshingPlaylist=false;main.removeCallbacks(presenceTick);main.removeCallbacks(revalidateTick);main.removeCallbacks(activationPoll);main.removeCallbacks(clockTick);main.removeCallbacks(heroTick);io.shutdownNow();guideIo.shutdownNow();detailsIo.shutdownNow();homeIo.shutdownNow();catalogIo.shutdownNow();if(images!=null)images.close();if(ota!=null)ota.close();super.onDestroy();}
}
