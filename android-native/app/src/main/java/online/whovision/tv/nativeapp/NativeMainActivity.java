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
    private final Handler main=new Handler(Looper.getMainLooper());private NativeTokenStore store;private NativeImages images;
    private NativeApi.Session session;
    private NativeProfiles profiles;private String profile="principal";private final String presenceId=UUID.randomUUID().toString().replace("-","");
    private long cacheCreated=0;private boolean validatingSession;private boolean settingsBusy,refreshingPlaylist;private final Runnable revalidateTick=new Runnable(){public void run(){if(session!=null){verifySession();main.postDelayed(this,90000);}}};
    private long lastProgress=0;private JSONObject playing;private NativeApi.Session playingSession;private String playingProfile="";
    private final Runnable presenceTick=new Runnable(){public void run(){final NativeApi.Session s=session;final String p=profile;if(s!=null&&profiles!=null){io.submit(()->{try{JSONObject r=api.profilePresence(s,p,presenceId,"heartbeat");if(!r.optBoolean("active"))api.profilePresence(s,p,presenceId,"claim");}catch(Exception ignored){}});main.postDelayed(this,45000);}}};private String mac="",tab="home",category="",categoryKey="",categoryName="Todos",query="";
    private int after=0,generation=0,catalogTotal=-1;private boolean busy=false,tv;private JSONArray categories=new JSONArray();
    private final android.util.LruCache<String,JSONObject> pages=new android.util.LruCache<>(4);private JSONObject[] cachedHome;
    private void clearCatalogCache(){pages.evictAll();cachedHome=null;catalogTotal=-1;cacheCreated=System.currentTimeMillis();}
    private String pageKey(String family,String category,String key,String q,int page){return new JSONArray().put(session.revision).put(family).put(category).put(key).put(q).put(page).toString();}
    private LinearLayout root,mainArea,nav;private TextView message;private boolean activationVisible=false;
    // While the login screen is up, re-check activation/list readiness so
    // panel linking + activation opens the app by itself, fields intact.
    private final Runnable activationPoll=new Runnable(){public void run(){if(session==null&&activationVisible&&!busy&&!isFinishing())connect(false,true);}};private GridView grid;private JSONArray data=new JSONArray();
    private boolean collectionOpen=false;private JSONObject livePreviewItem;private TextView livePreviewGuide,livePreviewTitle;private ImageView livePreviewArt;private android.widget.ProgressBar livePreviewBar;private Button livePreviewWatch;
    private final String[] tabs={"home","live","movie","series","sport"};private final String[] labels={"Início","Ao vivo","Filmes","Séries","Futebol"};
    private final String[] tabIcons={"⌂","▶","▣","☰","⚽"};
    interface Work<T>{T run()throws Exception;}interface Done<T>{void done(T value);}interface IntAction{void run(int value);}
    @Override public void onCreate(Bundle state){super.onCreate(state);tv=isTv();if(tv)setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE);store=new NativeTokenStore(this);images=new NativeImages(this);mac=DeviceMac.resolve(this);showActivation(store.paused()?"Sessão local encerrada. Verifique a ativação para entrar novamente.":"Verificando acesso autorizado…");if(!store.paused())connect(false);}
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
    private Button button(String title,boolean active,Runnable click){
        Button b=new Button(this);b.setText(title);b.setAllCaps(false);b.setTextColor(WHITE);
        b.setTextSize(tv?17:13);b.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
        b.setMinHeight(dp(48));b.setMinimumHeight(dp(48));b.setMinWidth(0);b.setMinimumWidth(0);
        b.setPadding(dp(10),dp(5),dp(10),dp(5));b.setBackground(selectable(active));
        b.setOnClickListener(v->click.run());if(tv)b.setFocusableInTouchMode(true);return b;
    }
    private LinearLayout linear(int direction){LinearLayout l=new LinearLayout(this);l.setOrientation(direction);return l;}
    private void gap(LinearLayout l,int height){View g=new View(this);l.addView(g,new LinearLayout.LayoutParams(1,dp(height)));}
    private void padding(View v,int n){v.setPadding(dp(n),dp(n),dp(n),dp(n));}
    private void buildRoot(){root=linear(LinearLayout.VERTICAL);root.setBackgroundColor(BG);root.setPadding(dp(14),dp(12),dp(14),dp(10));root.setOnApplyWindowInsetsListener((v,insets)->{v.setPadding(dp(14)+insets.getSystemWindowInsetLeft(),dp(12)+insets.getSystemWindowInsetTop(),dp(14)+insets.getSystemWindowInsetRight(),dp(10)+insets.getSystemWindowInsetBottom());return insets;});setContentView(root);root.requestApplyInsets();}
    private void brand(LinearLayout where){
        TextView name=text("WhoVision",tv?33:widthDp()<350?23:28,WHITE,true);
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
        activationVisible=true;main.removeCallbacks(activationPoll);main.postDelayed(activationPoll,5000);buildRoot();
        // Fundo cinematografico: degrade profundo + vinheta roxa da marca.
        GradientDrawable cinema=new GradientDrawable(GradientDrawable.Orientation.TL_BR,
            new int[]{0xff1b1030,0xff090910,0xff05050a});
        root.setBackground(cinema);
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);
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
        TextView macText=text("MAC  "+(mac.isEmpty()?"Indisponível":mac),14,WHITE,true);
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
        footer.addView(footerLink("Já tenho acesso",()->connect(true)));
        TextView dot=text("·",12,0xff8d84a8,false);dot.setGravity(Gravity.CENTER);footer.addView(dot);
        footer.addView(footerLink("Recuperar acesso",this::recoveryRestoreDialog));
        form.addView(footer,new LinearLayout.LayoutParams(-1,-2));
        box.addView(form,new LinearLayout.LayoutParams(formWidth,-2));
        // Ordem de foco D-pad deterministica na TV/Fire.
        provider.setId(View.generateViewId());username.setId(View.generateViewId());
        password.setId(View.generateViewId());eye.setId(View.generateViewId());
        macText.setId(View.generateViewId());submit.setId(View.generateViewId());
        provider.setNextFocusDownId(username.getId());
        username.setNextFocusDownId(password.getId());
        password.setNextFocusDownId(submit.getId());
        password.setNextFocusRightId(eye.getId());
        eye.setNextFocusDownId(macText.getId());
        macText.setNextFocusDownId(submit.getId());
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
    private void connect(boolean explicit,boolean quiet){if(busy)return;if(explicit)store.resume();else if(store.paused())return;final int mark=++generation;busy=true;if(message!=null&&!quiet)message.setText("Confirmando licença e lista…");io.submit(()->{try{NativeApi.Session s;String cached=store.read();if(!cached.isEmpty()){try{s=api.status(mac,cached);}catch(NativeApi.ApiError e){if(e.status!=401)throw e;store.clear();s=api.open(mac);}}else s=api.open(mac);final NativeApi.Session done=s;main.post(()->{if(mark!=generation||isFinishing())return;busy=false;session=done;main.removeCallbacks(activationPoll);clearCatalogCache();store.resume();store.save(done.token);images.scope(done.token+"|"+done.revision+"|principal");tab="home";category="";query="";showShell();load();refreshProfiles(true);main.removeCallbacks(revalidateTick);main.postDelayed(revalidateTick,90000);});}catch(Exception e){final String state=activationMessage(e);final boolean retry=activationRetryable(e);main.post(()->{if(mark!=generation||isFinishing())return;busy=false;session=null;if(activationVisible&&message!=null){message.setText(state);if(retry){main.removeCallbacks(activationPoll);main.postDelayed(activationPoll,5000);}}else{images.clear();showActivation(state);if(retry){main.removeCallbacks(activationPoll);main.postDelayed(activationPoll,5000);}}});}});}
    private void verifySession(){
        final NativeApi.Session previous=session;if(previous==null||validatingSession)return;validatingSession=true;
        io.submit(()->{try{NativeApi.Session next=api.status(mac,previous.token,false);main.post(()->{validatingSession=false;if(session!=previous||isFinishing())return;if(!previous.revision.equals(next.revision)||!previous.mode.equals(next.mode)){
            generation++;busy=false;refreshingPlaylist=false;session=next;clearCatalogCache();profiles=null;profile="principal";images.scope(next.token+"|"+next.revision+"|principal");tab="home";category="";categoryKey="";categoryName="Todos";query="";after=0;showShell();load();refreshProfiles(true);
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
    private void showShell(){activationVisible=false;main.removeCallbacks(activationPoll);buildRoot();LinearLayout header=linear(LinearLayout.HORIZONTAL);header.setGravity(Gravity.CENTER_VERTICAL);LinearLayout name=linear(LinearLayout.VERTICAL);brand(name);name.addView(text(tv?"Cinema • TV":"Cinema",12,MUTED,false));header.addView(name,new LinearLayout.LayoutParams(0,-2,1));Button global=button("⌕",false,this::globalSearchDialog);global.setContentDescription("Buscar em todo o catálogo");global.setTextSize(tv?14:12);global.setPadding(dp(5),dp(3),dp(5),dp(3));header.addView(global,new LinearLayout.LayoutParams(dp(tv?84:64),dp(48)));String profileLabel=profiles==null?"Perfil / ajustes":profiles.names.get(profile);Button profileButton=button("⚙  "+profileLabel,false,this::settings);profileButton.setTextSize(tv?16:widthDp()<350?11:13);profileButton.setMaxWidth(dp(tv?190:widthDp()<350?95:122));profileButton.setSingleLine(true);profileButton.setEllipsize(TextUtils.TruncateAt.END);profileButton.setContentDescription("Perfil e ajustes · "+profileLabel);header.addView(profileButton);root.addView(header);gap(root,10);
        nav=linear(LinearLayout.HORIZONTAL);int activeNav=0;for(int i=0;i<tabs.length;i++){final String t=tabs[i];Button b=button(tabIcons[i]+"  "+labels[i],tab.equals(t),()->switchTab(t));b.setId(View.generateViewId());if(tab.equals(t))activeNav=i;b.setTextSize(tv?16:widthDp()<360?11:12);b.setPadding(dp(2),dp(4),dp(2),dp(4));b.setSingleLine(true);b.setEllipsize(TextUtils.TruncateAt.END);b.setContentDescription(labels[i]);LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(0,dp(48),1);p.setMargins(dp(2),0,dp(2),0);nav.addView(b,p);}if(tv){root.addView(nav);for(int i=0;i<nav.getChildCount();i++){View child=nav.getChildAt(i);child.setNextFocusLeftId(nav.getChildAt(Math.max(0,i-1)).getId());child.setNextFocusRightId(nav.getChildAt(Math.min(nav.getChildCount()-1,i+1)).getId());}nav.getChildAt(activeNav).requestFocus();}mainArea=linear(LinearLayout.VERTICAL);root.addView(mainArea,new LinearLayout.LayoutParams(-1,0,1));if(!tv)root.addView(nav);}
    private void switchTab(String next){if(session==null)return;collectionOpen=false;generation++;busy=false;if(!tab.equals(next)){tab=next;category="";categoryKey="";categoryName="Todos";query="";after=0;categories=new JSONArray();}showShell();load();}
    private void refreshProfiles(boolean choose){
        final NativeApi.Session s=session;if(s==null)return;
        io.submit(()->{try{NativeProfiles fresh=new NativeProfiles(api.profileCloud(s,null));main.post(()->{if(session!=s||isFinishing())return;profiles=fresh;if(!fresh.names.containsKey(profile))profile="principal";if(choose)profileDialog();else if(profiles.names.containsKey(profile)){main.removeCallbacks(presenceTick);main.postDelayed(presenceTick,45000);if(!busy&&"home".equals(tab)&&cachedHome!=null){showShell();renderHome(cachedHome);}}});}catch(Exception e){main.post(()->{if(session==s&&!isFinishing()){profiles=null;Toast.makeText(this,"Perfis na nuvem indisponíveis. Catálogo acessível; histórico não será alterado.",Toast.LENGTH_LONG).show();}});}});
    }
    private void profileDialog(){if(session==null)return;if(profiles==null){refreshProfiles(true);return;}final String[] ids=profiles.names.keySet().toArray(new String[0]);final String[] names=profiles.names.values().toArray(new String[0]);new AlertDialog.Builder(this).setTitle("Quem está assistindo?").setItems(names,(d,w)->chooseProfile(ids[w],false)).setNegativeButton("Agora não",null).show();}
    private void chooseProfile(String id,boolean override){
        final NativeApi.Session s=session;if(s==null||profiles==null)return;final String previous=profile;
        io.submit(()->{try{JSONObject check=api.profilePresence(s,id,presenceId,override?"claim":"check");if(!override&&!check.optBoolean("in_use"))api.profilePresence(s,id,presenceId,"claim");if((override||!check.optBoolean("in_use"))&&!previous.equals(id)){try{api.profilePresence(s,previous,presenceId,"release");}catch(Exception ignored){}}
        main.post(()->{if(session!=s||isFinishing())return;if(!override&&check.optBoolean("in_use")){new AlertDialog.Builder(this).setTitle("Perfil em uso").setMessage("Este perfil está sendo utilizado em outro aparelho.").setPositiveButton("Usar mesmo assim",(d,w)->chooseProfile(id,true)).setNegativeButton("Escolher outro",(d,w)->profileDialog()).show();return;}profile=id;images.scope(s.token+"|"+s.revision+"|"+id);clearCatalogCache();main.removeCallbacks(presenceTick);main.postDelayed(presenceTick,45000);showShell();load();});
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
        if(subtitle!=null&&!subtitle.isEmpty())box.addView(text(subtitle,12,MUTED,false));
        Button b=button(title,false,()->{dialog.dismiss();action.run();});b.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);
        box.addView(b,new LinearLayout.LayoutParams(-1,-2));gap(box,8);
    }
    private void settings(){
        final NativeApi.Session s=session;if(s==null)return;
        Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        ScrollView scroll=new ScrollView(this);LinearLayout box=linear(LinearLayout.VERTICAL);box.setPadding(dp(18),dp(18),dp(18),dp(18));box.setBackground(bg(PANEL,EDGE,18));scroll.addView(box);
        box.addView(text("Configurações",26,WHITE,true));gap(box,8);
        box.addView(text("MAC: "+mac,14,MUTED,false));
        if(s.expires>0)box.addView(text("Licença válida até "+new java.text.SimpleDateFormat("dd/MM/yyyy",java.util.Locale.forLanguageTag("pt-BR")).format(new java.util.Date(s.expires*1000)),15,WHITE,true));
        gap(box,12);box.addView(text("PERFIL",13,PURPLE,true));gap(box,5);
        settingsRow(box,dialog,"Trocar perfil",profiles==null?"Perfis na nuvem":profiles.names.get(profile),this::profileDialog);
        settingsRow(box,dialog,"Gerenciar perfis","Criar, editar ou excluir",this::manageProfiles);
        settingsRow(box,dialog,"Favoritos",null,()->cloudCollection("favorite","Favoritos"));
        settingsRow(box,dialog,"Continuar assistindo",null,()->cloudCollection("progress","Continuar assistindo"));
        box.addView(text("LISTA AUTORIZADA",13,PURPLE,true));gap(box,5);
        settingsRow(box,dialog,"Minhas listas","Alternar entre listas vinculadas",this::playlistDialog);
        settingsRow(box,dialog,"Atualizar lista",refreshingPlaylist?"Atualização em andamento":"Atualizar pelo servidor, mantendo o catálogo atual até concluir",this::refreshSelectedPlaylist);
        box.addView(text("SEGURANÇA",13,PURPLE,true));gap(box,5);
        settingsRow(box,dialog,"Controle dos pais","Configurar a senha real no servidor",this::parentalSettings);
        settingsRow(box,dialog,"Código de recuperação","Código de uso único para este aparelho",this::recoveryPrepareDialog);
        settingsRow(box,dialog,"Encerrar sessão local","Não remove a licença ou a lista",this::logoutLocal);
        box.addView(button("Voltar",false,dialog::dismiss));dialog.setContentView(scroll);dialog.show();
        if(dialog.getWindow()!=null){dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);dialog.getWindow().setLayout(Math.min(getResources().getDisplayMetrics().widthPixels-dp(28),dp(660)),Math.min(getResources().getDisplayMetrics().heightPixels-dp(50),dp(690)));}
    }
    private void logoutLocal(){
        final NativeApi.Session prev=session;final String p=profile;if(prev==null)return;
        io.submit(()->{try{api.profilePresence(prev,p,presenceId,"release");}catch(Exception ignored){}});
        main.removeCallbacks(presenceTick);main.removeCallbacks(revalidateTick);generation++;busy=false;refreshingPlaylist=false;session=null;
        clearCatalogCache();profiles=null;playing=null;store.pause();images.clear();showActivation("Sessão local encerrada. Verifique a ativação para entrar novamente.");
    }
    private void manageProfiles(){
        final NativeApi.Session s=session;if(s==null)return;
        settingRequest(s,()->new NativeProfiles(api.profileCloud(s,null)),fresh->{
            profiles=fresh;String[] ids=fresh.names.keySet().toArray(new String[0]);String[] labels=fresh.names.values().toArray(new String[0]);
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
            profiles=fresh;boolean changed=!fresh.names.containsKey(profile);if(changed){images.scope(s.token+"|"+s.revision+"|principal");chooseProfile("principal",false);}
            else {showShell();load();}
            Toast.makeText(this,delete?"Perfil excluído":"Perfil salvo",Toast.LENGTH_SHORT).show();if(!changed)manageProfiles();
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
        images.scope(next.token+"|"+next.revision+"|"+profile);tab="home";category="";categoryKey="";categoryName="Todos";query="";after=0;showShell();load();refreshProfiles(resetProfile);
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
        final NativeApi.Session s=session;if(s==null)return;EditText input=new EditText(this);input.setHint("Filme, série ou canal");input.setSingleLine(true);input.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(180)});
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Buscar em todo o catálogo").setView(input).setPositiveButton("Buscar",(d,w)->{}).setNegativeButton("Cancelar",null).create();dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{String term=input.getText().toString().trim();if(term.isEmpty()){input.setError("Informe um título");return;}dialog.dismiss();
            settingRequest(s,()->{JSONArray[] result=new JSONArray[3];String[] kinds={"movie","series","live"};for(int n=0;n<3;n++)try{result[n]=api.search(s,kinds[n],term);}catch(Exception ignored){}return result;},result->globalSearchResults(s,result));});
    }
    private void globalSearchResults(NativeApi.Session s,JSONArray[] rows){
        if(session!=s)return;collectionOpen=true;showShell();
        mainArea.removeAllViews();gap(mainArea,8);
        mainArea.addView(text("Resultados da busca",tv?27:23,WHITE,true));
        ScrollView scroll=new ScrollView(this);LinearLayout sections=linear(LinearLayout.VERTICAL);
        scroll.addView(sections);mainArea.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        String[] labels={"Filmes","Séries","Ao vivo"};
        for(int n=0;n<rows.length;n++){
            gap(sections,10);sections.addView(text(labels[n],18,PURPLE,true));gap(sections,6);
            JSONArray list=rows[n];
            if(list==null||list.length()==0){
                sections.addView(text(list==null?"Não foi possível consultar":"Nenhum resultado",14,MUTED,false));continue;}
            warmArt(list);
            boolean live=n==2;
            if(live){
                for(int i=0;i<list.length();i++){JSONObject item=list.optJSONObject(i);if(item==null)continue;
                    LinearLayout card=posterCard(item,dp(320),true);
                    card.setOnClickListener(v->openLive(item));
                    sections.addView(card,new LinearLayout.LayoutParams(-1,-2));gap(sections,6);}
            }else{
                int cols=columns();int w=dp(tv?170:118);
                for(int i=0;i<list.length();i+=cols){
                    LinearLayout row=linear(LinearLayout.HORIZONTAL);
                    for(int c=0;c<cols&&i+c<list.length();c++){JSONObject item=list.optJSONObject(i+c);if(item==null)continue;
                        LinearLayout card=posterCard(item,w,false);
                        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(w,-2);lp.rightMargin=dp(9);
                        row.addView(card,lp);}
                    sections.addView(row);gap(sections,9);}
            }
        }
        gap(sections,10);sections.addView(button("Voltar",false,()->{collectionOpen=false;showShell();load();}));
    }
    private void cloudCollection(String kind,String title){
        final NativeApi.Session s=session;final String pid=profile;if(s==null)return;
        io.submit(()->{try{NativeProfiles fresh=new NativeProfiles(api.profileCloud(s,null));
            main.post(()->{if(session!=s||!pid.equals(profile)||isFinishing())return;profiles=fresh;
                JSONArray rows=fresh.items(kind,pid,s.parentalUnlocked());
                collectionOpen=true;showShell();mainArea.removeAllViews();gap(mainArea,8);
                mainArea.addView(text(title,tv?27:23,WHITE,true));gap(mainArea,8);
                if(rows.length()==0){mainArea.addView(text("Nenhum título neste perfil.",15,MUTED,false));}
                else{
                    warmArt(rows);
                    ScrollView scroll=new ScrollView(this);LinearLayout sections=linear(LinearLayout.VERTICAL);
                    scroll.addView(sections);mainArea.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
                    int cols=columns();int w=dp(tv?170:118);
                    for(int i=0;i<rows.length();i+=cols){
                        LinearLayout row=linear(LinearLayout.HORIZONTAL);
                        for(int c=0;c<cols&&i+c<rows.length();c++){JSONObject item=rows.optJSONObject(i+c);if(item==null)continue;
                            boolean live="live".equals(item.optString("kind"));
                            LinearLayout card=posterCard(item,live?dp(320):w,live);
                            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(live?dp(320):w,-2);lp.rightMargin=dp(9);
                            row.addView(card,lp);}
                        sections.addView(row);gap(sections,9);}
                }
                gap(mainArea,10);mainArea.addView(button("Voltar",false,()->{collectionOpen=false;showShell();load();}));
            });}catch(Exception e){main.post(()->{if(session==s)Toast.makeText(this,"Não foi possível sincronizar o perfil.",Toast.LENGTH_LONG).show();});}});
    }
    private void toggleFavorite(JSONObject item){
        final NativeApi.Session s=session;final String pid=profile;if(s==null||profiles==null)return;
        io.submit(()->{try{NativeProfiles current=new NativeProfiles(api.profileCloud(s,null));boolean on=!current.favorite(s,pid,item);JSONObject response=api.profileCloud(s,current.change(s,"favorite",pid,item,on));NativeProfiles.requireNoConflict(response);NativeProfiles fresh=new NativeProfiles(response);main.post(()->{if(session==s&&pid.equals(profile)&&!isFinishing()){profiles=fresh;Toast.makeText(this,on?"Adicionado aos favoritos":"Removido dos favoritos",Toast.LENGTH_SHORT).show();}});}catch(Exception e){main.post(()->{if(session==s&&!isFinishing())Toast.makeText(this,"Não foi possível sincronizar o favorito.",Toast.LENGTH_LONG).show();});}});
    }
    private boolean isFavorite(JSONObject item){try{return profiles!=null&&profiles.favorite(session,profile,item);}catch(Exception e){return false;}}
    private <T>void request(Work<T> work,Done<T> done){final int mark=++generation;busy=true;io.submit(()->{try{T value=work.run();main.post(()->{if(mark!=generation||isFinishing())return;busy=false;done.done(value);});}catch(Exception ex){main.post(()->{if(mark!=generation||isFinishing())return;busy=false;if(ex instanceof NativeApi.ApiError&&(((NativeApi.ApiError)ex).status==401||((NativeApi.ApiError)ex).status==403)){store.clear();session=null;clearCatalogCache();profiles=null;images.clear();showActivation("Sessão expirada. Verifique a ativação.");return;}if(message!=null)message.setText("Não foi possível carregar. Tente novamente.");mainArea.addView(button("Tentar novamente",false,this::load));});}});}
    private void load(){
        if(session==null)return;if(System.currentTimeMillis()-cacheCreated>300000)clearCatalogCache();final NativeApi.Session s=session;final String family=tab;final int page=after;final String selected=category,key=categoryKey,search=query;String cacheKey=pageKey(family,selected,key,search,page);
        if(family.equals("home")&&cachedHome!=null){renderHome(cachedHome);return;}
        JSONObject cached=pages.get(cacheKey);if(cached!=null){categories=NativeApi.family(NativeApi.array(cached,"categories"),s.parentalUnlocked());renderPage(cached,family.equals("live")||family.equals("sport"));return;}
        mainArea.removeAllViews();gap(mainArea,9);String title=family.equals("home")?"Início":family.equals("live")?"Ao vivo":family.equals("movie")?"Filmes":family.equals("sport")?"Futebol e esportes":"Séries";mainArea.addView(text(title,tv?28:25,WHITE,true));message=text("Carregando catálogo autorizado…",14,MUTED,false);mainArea.addView(message);
        if(family.equals("home")){request(()->new JSONObject[]{api.home(s,"movie"),api.home(s,"series")},r->{cachedHome=r;renderHome(r);});return;}
        if(family.equals("live")){request(()->{JSONObject d=api.live(s,selected,key,page);d.put("categories",api.liveCategories(s));return d;},r->{pages.put(cacheKey,r);categories=NativeApi.family(NativeApi.array(r,"categories"),s.parentalUnlocked());renderPage(r,true);});return;}
        if(family.equals("sport")){request(()->api.sports(s,selected,key,page),r->{categories=NativeApi.family(NativeApi.array(r,"categories"),s.parentalUnlocked());JSONObject choice=r.optJSONObject("sports_category");if(choice!=null){category=NativeApi.categoryId(choice);categoryKey=choice.optString("cat_key");categoryName=NativeApi.categoryName(choice);}else categoryName="Sem categorias esportivas";pages.put(pageKey(family,category,categoryKey,search,page),r);renderPage(r,true);});return;}
        request(()->api.vod(s,family,selected,key,search,page),r->{pages.put(cacheKey,r);categories=NativeApi.family(NativeApi.array(r,"categories"),s.parentalUnlocked());renderPage(r,false);});
    }
    private void renderHome(JSONObject[] payload){
        mainArea.removeAllViews();ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.setClipToPadding(false);
        LinearLayout sections=linear(LinearLayout.VERTICAL);scroll.addView(sections);mainArea.addView(scroll,new LinearLayout.LayoutParams(-1,-1));
        JSONArray movies=NativeApi.ranked(payload[0],"top"),series=NativeApi.ranked(payload[1],"top");
        // Home parity: ONLY Top 10 Filmes + Top 10 Séries on the same
        // screen (no hero, no live, no extra shelves), plus Continue
        // watching when the profile has real progress items.
        warmArt(movies);warmArt(series);
        addRail(sections,"TOP 10 FILMES",movies);addRail(sections,"TOP 10 SÉRIES",series);
        if(profiles!=null&&session!=null){
            JSONArray cont=profiles.items("progress",profile,session.parentalUnlocked());
            if(NativeParity.homeSectionAllowed("continue",cont.length()>0)){
                warmArt(cont);addContinueRail(sections,cont);
            }
        }
        if(movies.length()+series.length()==0)sections.addView(text("Nenhum destaque disponível para esta lista.",15,MUTED,false));
    }
    private void addContinueRail(LinearLayout sections,JSONArray rows){
        LinearLayout heading=linear(LinearLayout.HORIZONTAL);heading.setGravity(Gravity.CENTER_VERTICAL);
        View accent=new View(this);accent.setBackground(bg(PURPLE,0,2));
        LinearLayout.LayoutParams stroke=new LinearLayout.LayoutParams(dp(4),dp(20));stroke.rightMargin=dp(8);
        heading.addView(accent,stroke);heading.addView(text("CONTINUAR ASSISTINDO",tv?23:19,WHITE,true));
        sections.addView(heading);gap(sections,8);
        HorizontalScrollView rail=new HorizontalScrollView(this);rail.setHorizontalScrollBarEnabled(false);
        LinearLayout cards=linear(LinearLayout.HORIZONTAL);rail.addView(cards);sections.addView(rail);
        int w=dp(tv?170:128);
        for(int i=0;i<rows.length();i++){JSONObject item=rows.optJSONObject(i);if(item==null)continue;
            LinearLayout c=posterCard(item,w,false);
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(w,-2);lp.rightMargin=dp(10);
            cards.addView(c,lp);}
        gap(sections,16);
    }
    private void addRail(LinearLayout sections,String title,JSONArray rows){
        LinearLayout heading=linear(LinearLayout.HORIZONTAL);heading.setGravity(Gravity.CENTER_VERTICAL);View accent=new View(this);accent.setBackground(bg(PURPLE,0,2));LinearLayout.LayoutParams stroke=new LinearLayout.LayoutParams(dp(4),dp(20));stroke.rightMargin=dp(8);heading.addView(accent,stroke);heading.addView(text(title,tv?23:19,WHITE,true));sections.addView(heading);gap(sections,8);
        HorizontalScrollView rail=new HorizontalScrollView(this);rail.setHorizontalScrollBarEnabled(false);rail.setClipToPadding(false);rail.setPadding(dp(3),dp(3),dp(3),dp(4));
        LinearLayout cards=linear(LinearLayout.HORIZONTAL);rail.addView(cards);sections.addView(rail);
        int rankWidth=dp(tv?widthDp()>=1300?65:54:widthDp()<350?38:46);
        int visible=tv?Math.max(3,columns()-1):widthDp()>=700?4:widthDp()>=500?3:2;
        int available=getResources().getDisplayMetrics().widthPixels-root.getPaddingLeft()-root.getPaddingRight();
        int w=Math.max(dp(86),Math.min(dp(tv?190:155),(available-dp(7)*(visible-1)-dp(6))/visible-rankWidth));
        for(int i=0;i<Math.min(rows.length(),10);i++){
            JSONObject item=rows.optJSONObject(i);if(item==null)continue;
            LinearLayout pair=linear(LinearLayout.HORIZONTAL);pair.setGravity(Gravity.TOP);
            NativeRankView rank=new NativeRankView(this,i+1);pair.addView(rank,new LinearLayout.LayoutParams(rankWidth,NativeDisplay.posterHeight(w-dp(8))));
            LinearLayout c=posterCard(item,w,false);c.setContentDescription("Posição "+(i+1)+" · "+item.optString("name"));pair.addView(c,new LinearLayout.LayoutParams(w,-2));
            LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-2,-2);p.rightMargin=dp(7);cards.addView(pair,p);
        }
        gap(sections,16);
    }
    private void warmArt(JSONArray rows){
        if(rows==null)return;java.util.List<String> urls=new java.util.ArrayList<>();
        for(int i=0;i<rows.length();i++){JSONObject item=rows.optJSONObject(i);if(item!=null)urls.add(art(item,false));}
        images.warm(urls);
    }
    private String art(JSONObject item,boolean wide){String[] keys=wide?new String[]{"backdrop_thumb","backdrop_url","backdrop","thumb","poster_url","logo","poster"}:new String[]{"thumb","poster_url","poster","logo","cover"};for(String k:keys){String src=item.optString(k);if(!NativeImages.allowed(src).isEmpty())return src;}return "";}
    private LinearLayout posterCard(JSONObject item,int w,boolean live){
        LinearLayout card=linear(live?LinearLayout.HORIZONTAL:LinearLayout.VERTICAL);card.setFocusable(true);card.setClickable(true);card.setFocusableInTouchMode(tv);card.setBackground(selectable(false));padding(card,4);
        ImageView image=live?new ImageView(this):new NativePosterImageView(this);
        image.setScaleType(ImageView.ScaleType.FIT_CENTER);
        image.setBackground(bg(0xff20182f,0,9));image.setClipToOutline(true);image.setContentDescription(null);
        card.addView(image,new LinearLayout.LayoutParams(live?dp(52):-1,live?dp(52):-2));images.show(image,art(item,false));
        TextView name=text(item.optString("name","Título indisponível"),tv?15:13,WHITE,true);name.setMaxLines(2);name.setEllipsize(TextUtils.TruncateAt.END);name.setGravity(live?Gravity.CENTER_VERTICAL:Gravity.TOP);name.setIncludeFontPadding(false);
        if(live){LinearLayout.LayoutParams np=new LinearLayout.LayoutParams(0,-2,1);np.leftMargin=dp(12);card.addView(name,np);}
        else{name.setMinLines(2);name.setPadding(dp(2),dp(5),dp(2),0);card.addView(name,new LinearLayout.LayoutParams(-1,-2));
            double fraction=NativeParity.progressFraction(item.optDouble("_position",0),item.optDouble("_duration",0));
            if(fraction>0){android.widget.ProgressBar bar=new android.widget.ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
                bar.setMax(1000);bar.setProgress((int)Math.round(fraction*1000));
                bar.setProgressTintList(android.content.res.ColorStateList.valueOf(PURPLE));
                card.addView(bar,new LinearLayout.LayoutParams(-1,dp(5)));}}
        card.setContentDescription(name.getText());card.setOnClickListener(v->details(item));return card;
    }
    private void renderPage(JSONObject d,boolean live){
        mainArea.removeAllViews();gap(mainArea,8);
        String title=live?(tab.equals("sport")?"Futebol e esportes":"Ao vivo"):tab.equals("movie")?"Filmes":"Séries";
        int total=d.optInt("total",d.optInt("count",-1));
        catalogTotal=d.optInt("catalog_total",category.isEmpty()?total:-1);
        mainArea.addView(text(title+(total>=0?"  ·  "+String.format(java.util.Locale.forLanguageTag("pt-BR"),"%,d",total):""),tv?27:23,WHITE,true));
        LinearLayout bar=linear(LinearLayout.HORIZONTAL);
        bar.addView(button("Categoria: "+categoryName,false,this::categoryDialog),new LinearLayout.LayoutParams(0,dp(49),1));
        if(!live)bar.addView(button("⌕ Buscar",false,this::searchDialog));
        mainArea.addView(bar);gap(mainArea,6);
        data=NativeApi.family(NativeApi.array(d,"items"),session!=null&&session.parentalUnlocked());
        warmArt(data);
        message=text(data.length()==0?(tab.equals("sport")?"Nenhuma categoria esportiva disponível nesta lista.":"Nenhum título encontrado nesta categoria."):"",13,MUTED,false);
        mainArea.addView(message);
        if(live&&data.length()>0)mainArea.addView(livePreviewPane());
        grid=new NativePosterGrid(this,tv);grid.setNumColumns(live?1:columns());
        grid.setHorizontalSpacing(dp(7));grid.setVerticalSpacing(dp(7));
        grid.setStretchMode(GridView.STRETCH_COLUMN_WIDTH);
        GradientDrawable ring=bg(0,WHITE,10);ring.setStroke(dp(tv?3:2),WHITE);grid.setSelector(ring);
        grid.setAdapter(new BaseAdapter(){
            public int getCount(){return data.length();}
            public Object getItem(int p){return data.optJSONObject(p);}
            public long getItemId(int p){return p;}
            public View getView(int p,View old,ViewGroup parent){
                JSONObject i=data.optJSONObject(p);if(i==null)return text("",12,MUTED,false);
                int available=grid.getWidth()>0?grid.getWidth():getResources().getDisplayMetrics().widthPixels-dp(28);
                int cols=live?1:columns();
                LinearLayout cell=posterCard(i,(available-dp(7)*(cols-1))/cols,live);
                cell.setOnClickListener(null);cell.setFocusableInTouchMode(false);
                cell.setFocusable(false);cell.setClickable(false);return cell;
            }});
        grid.setOnItemClickListener((p,v,i,id)->{JSONObject row=data.optJSONObject(i);if(row==null)return;
            if(live){if(row==livePreviewItem)play(row);else selectLivePreview(row);}else details(row);});
        grid.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onItemSelected(AdapterView<?> parent,View view,int position,long id){
                if(live){JSONObject row=data.optJSONObject(position);if(row!=null&&row!=livePreviewItem)selectLivePreview(row);}}
            public void onNothingSelected(AdapterView<?> parent){}});
        mainArea.addView(grid,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout pages=linear(LinearLayout.HORIZONTAL);
        if(after>0)pages.addView(button("← Anterior",false,()->{after=Math.max(0,after-36);load();}));
        Object next=d.opt("next");
        if(next instanceof Number)pages.addView(button("Próxima →",true,()->{after=((Number)next).intValue();load();}));
        mainArea.addView(pages);
        if(live&&data.length()>0)selectLivePreview(data.optJSONObject(0));
        if(tv&&grid.getCount()>0){grid.setSelection(0);grid.requestFocus();}
    }
    /** Live preview: whole channel art + real EPG now/next + progress. */
    private View livePreviewPane(){
        LinearLayout pane=linear(LinearLayout.HORIZONTAL);
        pane.setBackground(bg(PANEL,EDGE,16));padding(pane,12);pane.setGravity(Gravity.CENTER_VERTICAL);
        livePreviewArt=new ImageView(this);livePreviewArt.setScaleType(ImageView.ScaleType.FIT_CENTER);
        livePreviewArt.setBackground(bg(0xff20182f,0,10));
        pane.addView(livePreviewArt,new LinearLayout.LayoutParams(dp(tv?150:104),dp(tv?96:68)));
        LinearLayout copy=linear(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(0,-2,1);cp.leftMargin=dp(14);
        livePreviewTitle=text("",tv?22:18,WHITE,true);livePreviewTitle.setMaxLines(1);
        livePreviewTitle.setEllipsize(TextUtils.TruncateAt.END);copy.addView(livePreviewTitle);
        livePreviewGuide=text("Consultando programação…",tv?15:13,MUTED,false);
        livePreviewGuide.setMaxLines(3);livePreviewGuide.setEllipsize(TextUtils.TruncateAt.END);
        copy.addView(livePreviewGuide);
        livePreviewBar=new android.widget.ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
        livePreviewBar.setMax(1000);livePreviewBar.setProgress(0);
        livePreviewBar.setProgressTintList(android.content.res.ColorStateList.valueOf(PURPLE));
        copy.addView(livePreviewBar,new LinearLayout.LayoutParams(-1,dp(5)));
        pane.addView(copy,cp);
        livePreviewWatch=button("▶ Assistir",true,()->{if(livePreviewItem!=null)play(livePreviewItem);});
        pane.addView(livePreviewWatch,new LinearLayout.LayoutParams(dp(tv?150:112),dp(54)));
        pane.setOnClickListener(v->{if(livePreviewItem!=null)play(livePreviewItem);});
        return pane;
    }
    private void selectLivePreview(JSONObject item){
        if(item==null||session==null)return;livePreviewItem=item;
        if(livePreviewTitle!=null)livePreviewTitle.setText(item.optString("name","Canal"));
        if(livePreviewArt!=null)images.show(livePreviewArt,art(item,false));
        if(livePreviewGuide!=null)livePreviewGuide.setText("Consultando programação…");
        if(livePreviewBar!=null)livePreviewBar.setProgress(0);
        final NativeApi.Session s=session;
        if(guideTask!=null)guideTask.cancel(true);
        guideTask=guideIo.submit(()->{
            try{
                JSONArray rows=api.epg(s,item);
                long now=System.currentTimeMillis()/1000;
                long[] starts=new long[rows.length()],ends=new long[rows.length()];
                for(int n=0;n<rows.length();n++){JSONObject r=rows.optJSONObject(n);
                    starts[n]=r==null?0:r.optLong("start",0);ends[n]=r==null?0:r.optLong("end",0);}
                int nowIndex=NativeParity.epgNowIndex(starts,ends,now);
                java.text.DateFormat clock=new java.text.SimpleDateFormat("HH:mm",java.util.Locale.forLanguageTag("pt-BR"));
                StringBuilder text=new StringBuilder();double fraction=0;
                if(nowIndex>=0){
                    JSONObject cur=rows.optJSONObject(nowIndex);
                    text.append("AGORA · ").append(cur.optString("title"));
                    if(starts[nowIndex]>0)text.append("  ").append(clock.format(new java.util.Date(starts[nowIndex]*1000)))
                        .append("–").append(clock.format(new java.util.Date(ends[nowIndex]*1000)));
                    fraction=NativeParity.epgProgress(starts[nowIndex],ends[nowIndex],now);
                    JSONObject nextRow=nowIndex+1<rows.length()?rows.optJSONObject(nowIndex+1):null;
                    if(nextRow!=null&&!nextRow.optString("title").isEmpty())
                        text.append("\nA seguir · ").append(nextRow.optString("title"));
                }
                final String shown=text.length()==0?"A lista não disponibilizou programação para este canal.":text.toString();
                final int progress=(int)Math.round(fraction*1000);
                main.post(()->{if(livePreviewItem==item&&livePreviewGuide!=null&&!isFinishing()){
                    livePreviewGuide.setText(shown);
                    if(livePreviewBar!=null)livePreviewBar.setProgress(progress);}});
            }catch(Exception e){
                main.post(()->{if(livePreviewItem==item&&livePreviewGuide!=null)
                    livePreviewGuide.setText("Programação indisponível no momento.");});
            }
        });
    }
    private void categoryDialog(){
        final JSONArray list=categories;final Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout sheet=linear(LinearLayout.VERTICAL);sheet.setPadding(dp(16),dp(18),dp(16),dp(16));sheet.setBackground(bg(PANEL,EDGE,22));sheet.addView(text(tab.equals("sport")?"Categorias de esportes":tab.equals("live")?"Categorias do Ao vivo":"Categorias",24,WHITE,true));gap(sheet,8);
        EditText search=new EditText(this);search.setSingleLine(true);search.setHint("Filtrar categorias");search.setTextColor(WHITE);search.setHintTextColor(MUTED);search.setPadding(dp(13),dp(8),dp(13),dp(8));search.setBackground(bg(BG,EDGE,12));sheet.addView(search,new LinearLayout.LayoutParams(-1,dp(48)));gap(sheet,8);
        ScrollView scroll=new ScrollView(this);LinearLayout choices=linear(LinearLayout.VERTICAL);scroll.addView(choices);sheet.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        Runnable rebuild=()->{choices.removeAllViews();String q=search.getText().toString().trim().toLowerCase(java.util.Locale.ROOT);
            for(int index=tab.equals("sport")?0:-1;index<list.length();index++){JSONObject r=index<0?null:list.optJSONObject(index);if(index>=0&&r==null)continue;
                String name=r==null?"Todos":r.optString("name",r.optString("category_name",r.optString("category","Categoria")));
                if(!name.toLowerCase(java.util.Locale.ROOT).contains(q))continue;String id=r==null?"":r.optString("id",r.optString("category_id",r.optString("category"))),key=r==null?"":r.optString("cat_key");int count=r==null?catalogTotal:r.optInt("count",r.optInt("total",-1));boolean selected=id.equals(category)&&key.equals(categoryKey);
                Button b=button(name+(count>=0?"   ·   "+String.format(java.util.Locale.forLanguageTag("pt-BR"),"%,d",count):"")+(selected?"  ✓":""),selected,()->{category=id;categoryKey=key;categoryName=name;after=0;dialog.dismiss();load();});
                b.setGravity(Gravity.CENTER_VERTICAL|Gravity.START);LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.bottomMargin=dp(5);choices.addView(b,lp);if(tv&&selected)b.requestFocus();
            }
        };search.addTextChangedListener(new android.text.TextWatcher(){public void beforeTextChanged(CharSequence a,int b,int c,int d){}public void onTextChanged(CharSequence a,int b,int before,int count){rebuild.run();}public void afterTextChanged(android.text.Editable e){}});rebuild.run();sheet.addView(button("Fechar",false,dialog::dismiss));dialog.setContentView(sheet);Window win=dialog.getWindow();if(win!=null){win.setBackgroundDrawableResource(android.R.color.transparent);win.setGravity(tv?Gravity.CENTER:Gravity.BOTTOM);win.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE|WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);}dialog.show();if(win!=null)win.setLayout(tv?Math.min(dp(580),getResources().getDisplayMetrics().widthPixels-dp(36)):-1,(int)(getResources().getDisplayMetrics().heightPixels*(tv?.78:.84)));
    }
    private void searchDialog(){EditText input=new EditText(this);input.setSingleLine(true);input.setText(query);new AlertDialog.Builder(this).setTitle("Buscar título").setView(input).setPositiveButton("Buscar",(d,w)->{query=input.getText().toString().trim();after=0;load();}).setNegativeButton("Cancelar",null).show();}
    private void details(JSONObject item){
        if(item==null||session==null)return;if("live".equals(item.optString("kind"))){openLive(item);return;}
        final NativeApi.Session s=session;boolean series="series".equals(item.optString("kind"));
        Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        ScrollView sc=new ScrollView(this);LinearLayout content=linear(LinearLayout.VERTICAL);content.setPadding(dp(20),dp(18),dp(20),dp(18));content.setBackground(bg(PANEL,EDGE,20));sc.addView(content);
        ImageView artView=new ImageView(this);artView.setScaleType(ImageView.ScaleType.FIT_CENTER);artView.setBackground(bg(BG,0,12));content.addView(artView,new LinearLayout.LayoutParams(-1,dp(tv?220:180)));String artwork=art(item,true);if(NativeImages.allowed(artwork).isEmpty())artView.setVisibility(View.GONE);else images.show(artView,artwork);gap(content,12);
        content.addView(text(series?"SÉRIE":"FILME",13,PURPLE,true));content.addView(text(item.optString("name"),tv?29:24,WHITE,true));String year=item.optString("year","");if(!year.isEmpty())content.addView(text(year,14,MUTED,false));gap(content,14);
        long resume=0;try{if(profiles!=null)resume=profiles.resume(s,profile,item);}catch(Exception ignored){}
        Button watch=button(series?"Ver temporadas":resume>0?"Continuar assistindo":"Assistir",true,()->{dialog.dismiss();if(series)showSeasons(item);else play(item);});content.addView(watch,new LinearLayout.LayoutParams(-1,dp(52)));gap(content,8);
        LinearLayout actions=linear(LinearLayout.HORIZONTAL);Button fav=button(isFavorite(item)?"Remover favorito":"Favoritar",false,()->{dialog.dismiss();toggleFavorite(item);});if(profiles!=null)actions.addView(fav,new LinearLayout.LayoutParams(0,dp(49),1));actions.addView(button("Voltar",false,dialog::dismiss),new LinearLayout.LayoutParams(0,dp(49),1));content.addView(actions);gap(content,12);
        TextView synopsis=text("",15,MUTED,false),cast=text("",14,MUTED,false);
        synopsis.setVisibility(View.GONE);cast.setVisibility(View.GONE);content.addView(synopsis);content.addView(cast);
        dialog.setContentView(sc);Window win=dialog.getWindow();if(win!=null){win.setBackgroundDrawableResource(android.R.color.transparent);win.setGravity(tv?Gravity.CENTER:Gravity.BOTTOM);}dialog.show();if(win!=null)win.setLayout(tv?Math.min(dp(620),getResources().getDisplayMetrics().widthPixels-dp(36)):-1,-2);if(tv)watch.requestFocus();
        String kind=item.optString("kind");final String pid=profile;
        if("movie".equals(kind)||"series".equals(kind)){
            synopsis.setText("Carregando sinopse…");synopsis.setVisibility(View.VISIBLE);
            if(guideTask!=null)guideTask.cancel(true);
            guideTask=guideIo.submit(()->{try{JSONObject info=api.metadata(s,item);main.post(()->{
                if(session!=s||!pid.equals(profile)||!dialog.isShowing()||isFinishing())return;
                String plot=info.optString("overview",info.optString("plot",""));if(!plot.isEmpty()){synopsis.setText(plot.substring(0,Math.min(plot.length(),1800)));synopsis.setVisibility(View.VISIBLE);}else synopsis.setVisibility(View.GONE);
                JSONArray people=NativeApi.array(info,"cast");StringBuilder line=new StringBuilder();for(int n=0;n<Math.min(6,people.length());n++){JSONObject person=people.optJSONObject(n);if(person==null)continue;String name=person.optString("name").trim();if(!name.isEmpty()){if(line.length()>0)line.append(", ");line.append(name,0,Math.min(name.length(),90));}}
                if(line.length()>0){cast.setText("Elenco: "+line);cast.setVisibility(View.VISIBLE);}
                String actual=info.optString("backdrop","");if(!NativeImages.allowed(actual).isEmpty()){
                    artView.setVisibility(View.VISIBLE);images.show(artView,actual);
                }
            });}catch(Exception ignored){main.post(()->{if(session==s&&pid.equals(profile)&&dialog.isShowing())synopsis.setVisibility(View.GONE);});}});
        }
    }
    private void showSeasons(JSONObject item){
        final NativeApi.Session s=session;
        request(()->api.episodes(s,item),r->{
            JSONArray list=NativeApi.family(NativeApi.array(r,"episodes","items"),s.parentalUnlocked());
            if(list.length()==0){Toast.makeText(this,"Temporadas indisponíveis nesta lista.",Toast.LENGTH_LONG).show();return;}
            java.util.TreeMap<Integer,java.util.List<JSONObject>> seasons=new java.util.TreeMap<>();
            for(int n=0;n<list.length();n++){JSONObject e=list.optJSONObject(n);if(e==null)continue;
                int season=e.optInt("season",e.optInt("season_number",1));
                java.util.List<JSONObject> eps=seasons.get(season);
                if(eps==null){eps=new java.util.ArrayList<>();seasons.put(season,eps);}eps.add(e);}
            Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
            ScrollView sc=new ScrollView(this);LinearLayout content=linear(LinearLayout.VERTICAL);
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
            headCopy.addView(text(seasons.size()+(seasons.size()==1?" temporada":" temporadas")
                +" · "+list.length()+" episódios",14,MUTED,false));
            head.addView(headCopy,hcp);content.addView(head);gap(content,14);
            HorizontalScrollView chipsScroll=new HorizontalScrollView(this);
            chipsScroll.setHorizontalScrollBarEnabled(false);
            LinearLayout chips=linear(LinearLayout.HORIZONTAL);chipsScroll.addView(chips);
            content.addView(chipsScroll);gap(content,12);
            LinearLayout episodesBox=linear(LinearLayout.VERTICAL);content.addView(episodesBox);
            gap(content,12);content.addView(button("Voltar",false,dialog::dismiss));
            IntAction renderSeason=seasonNumber->{
                episodesBox.removeAllViews();
                java.util.List<JSONObject> eps=seasons.get(seasonNumber);
                if(eps==null)return;
                episodesBox.addView(text("Temporada "+seasonNumber+" · "+eps.size()+" episódios",17,WHITE,true));
                gap(episodesBox,8);
                for(JSONObject e:eps){
                    LinearLayout row=linear(LinearLayout.HORIZONTAL);row.setGravity(Gravity.CENTER_VERTICAL);
                    row.setFocusable(true);row.setClickable(true);row.setFocusableInTouchMode(tv);
                    row.setBackground(selectable(false));padding(row,8);
                    ImageView thumb=new ImageView(this);thumb.setScaleType(ImageView.ScaleType.FIT_CENTER);
                    thumb.setBackground(bg(BG,0,8));
                    String episodeArt=art(e,true);
                    images.show(thumb,NativeImages.allowed(episodeArt).isEmpty()?art(item,false):episodeArt);
                    row.addView(thumb,new LinearLayout.LayoutParams(dp(tv?128:96),dp(tv?72:54)));
                    LinearLayout copy=linear(LinearLayout.VERTICAL);
                    LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(0,-2,1);cp.leftMargin=dp(12);
                    String ep=e.optString("episode",e.optString("episode_num",""));
                    copy.addView(text((ep.isEmpty()?"":"E"+ep+" · ")+e.optString("name",e.optString("title","Episódio")),15,WHITE,true));
                    String meta=e.optString("duration",e.optString("runtime",""));
                    String plot=e.optString("plot",e.optString("overview",""));
                    if(!meta.isEmpty())copy.addView(text(meta,13,MUTED,false));
                    if(!plot.isEmpty()){TextView syn=text(plot,13,MUTED,false);syn.setMaxLines(2);
                        syn.setEllipsize(TextUtils.TruncateAt.END);copy.addView(syn);}
                    row.addView(copy,cp);
                    row.addView(text("▶",20,PURPLE,true));
                    row.setContentDescription(copy.getChildAt(0) instanceof TextView
                        ?((TextView)copy.getChildAt(0)).getText():"Episódio");
                    row.setOnClickListener(v->{
                        try{JSONObject playItem=new JSONObject(e.toString());
                            if(playItem.has("seq")&&playItem.optString("kind").equals("series"))playItem.put("kind","episode");
                            if(s.mode.equals("xtream")){playItem.put("kind","episode");
                                if(playItem.optString("series_id").isEmpty())playItem.put("series_id",item.optString("id"));
                                if(playItem.optString("category").isEmpty())playItem.put("category",item.optString("category"));}
                            dialog.dismiss();play(playItem);
                        }catch(JSONException bad){Toast.makeText(this,"Episódio indisponível.",Toast.LENGTH_SHORT).show();}
                    });
                    episodesBox.addView(row,new LinearLayout.LayoutParams(-1,-2));gap(episodesBox,7);
                }
            };
            boolean first=true;
            for(Integer seasonNumber:seasons.keySet()){
                final int number=seasonNumber;
                Button chip=button("Temporada "+number,first,()->renderSeason.run(number));
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-2,dp(48));lp.rightMargin=dp(8);
                chips.addView(chip,lp);first=false;
            }
            renderSeason.run(seasons.firstKey());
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
        final NativeApi.Session s=session;LinearLayout box=linear(LinearLayout.VERTICAL);padding(box,16);
        TextView guide=text("Consultando programação…",15,MUTED,false);guide.setPadding(0,dp(8),0,dp(8));box.addView(guide);ScrollView scroll=new ScrollView(this);scroll.addView(box);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle(item.optString("name")).setView(scroll).setPositiveButton("Assistir ao vivo",(d,w)->play(item)).setNeutralButton(isFavorite(item)?"Remover favorito":"Favoritar",(d,w)->toggleFavorite(item)).setNegativeButton("Voltar",null).create();dialog.show();
        // EPG is optional and must never block opening the actual authorized stream.
        if(guideTask!=null)guideTask.cancel(true);guideTask=guideIo.submit(()->{try{JSONArray rows=api.epg(s,item);StringBuilder content=new StringBuilder();java.text.DateFormat clock=new java.text.SimpleDateFormat("HH:mm",java.util.Locale.forLanguageTag("pt-BR"));
            long now=System.currentTimeMillis()/1000;for(int n=0;n<rows.length();n++){JSONObject row=rows.optJSONObject(n);if(row==null)continue;String title=row.optString("title");long start=row.optLong("start",0),end=row.optLong("end",0);if(end>0&&end<now)continue;if(title.isEmpty())continue;if(start>0)content.append(clock.format(new java.util.Date(start*1000))).append("  ");if(start<=now&&end>now)content.append("AGORA · ");content.append(title).append("\n\n");if(content.length()>2400)break;}
            main.post(()->{if(session==s&&dialog.isShowing()&&!isFinishing())guide.setText(content.length()==0?"A lista não disponibilizou programação.":content.toString().trim());});
        }catch(Exception e){main.post(()->{if(session==s&&dialog.isShowing())guide.setText("Programação indisponível no momento.");});}});
    }
    private void play(JSONObject item){if(session==null||busy)return;final NativeApi.Session s=session;final String pid=profile;
        request(()->api.authorize(s,item),url->{Intent i=new Intent(this,NativePlayerActivity.class);i.putExtra("url",url);i.putExtra("title",item.optString("name"));boolean live="live".equals(item.optString("kind"));i.putExtra("live",live);
            i.putExtra("category",item.optString("category_name",item.optString("group",categoryName)));
            if(live){int index=-1;for(int n=0;n<data.length();n++)if(data.optJSONObject(n)==item){index=n;break;}
                NativeLiveSession.install(api,s,index>=0?data:new JSONArray().put(item),Math.max(0,index));}long resume=0;try{if(profiles!=null&&!live)resume=profiles.resume(s,pid,item);}catch(Exception ignored){}i.putExtra("resume_ms",resume);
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
        io.submit(()->{try{JSONObject val=NativeApi.json("position",position/1000.0,"duration",duration/1000.0,"completed",position>=duration-20000&&position>duration*.90);JSONObject response=api.profileCloud(s,snapshot.change(s,"progress",pid,item,val));NativeProfiles updated=new NativeProfiles(response);main.post(()->{if(session==s&&pid.equals(profile)&&!isFinishing())profiles=updated;});NativeProfiles.requireNoConflict(response);}catch(Exception ignored){}});
    }
    @Override protected void onActivityResult(int request,int result,Intent data){super.onActivityResult(request,result,data);if(request==77){verifySession();if(result==RESULT_OK&&data!=null)checkpoint(playingSession,playingProfile,playing,data.getLongExtra("position_ms",0),data.getLongExtra("duration_ms",0));playing=null;}}
    @Override public void onConfigurationChanged(Configuration config){super.onConfigurationChanged(config);tv=isTv();if(session!=null){generation++;busy=false;showShell();load();}else showActivation(store.paused()?"Sessão local encerrada.":"Verifique a ativação.");}
    @Override public void onBackPressed(){
        if(collectionOpen){collectionOpen=false;showShell();load();return;}
        if(session!=null&&!query.isEmpty()){query="";after=0;showShell();load();return;}
        if(session!=null&&!tab.equals("home")){switchTab("home");return;}new AlertDialog.Builder(this).setMessage("Deseja sair do WhoVision?").setPositiveButton("Sair",(d,w)->finish()).setNegativeButton("Continuar",null).show();}
    @Override protected void onDestroy(){generation++;session=null;refreshingPlaylist=false;main.removeCallbacks(presenceTick);main.removeCallbacks(revalidateTick);main.removeCallbacks(activationPoll);io.shutdownNow();guideIo.shutdownNow();if(images!=null)images.close();super.onDestroy();}
}
