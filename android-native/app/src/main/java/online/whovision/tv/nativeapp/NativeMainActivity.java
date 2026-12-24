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
import android.provider.Settings;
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
    private LinearLayout root,mainArea,nav;private TextView message;private GridView grid;private JSONArray data=new JSONArray();
    private final String[] tabs={"home","live","movie","series","sport"};private final String[] labels={"Início","Ao vivo","Filmes","Séries","Futebol"};
    interface Work<T>{T run()throws Exception;}interface Done<T>{void done(T value);}
    @Override public void onCreate(Bundle state){super.onCreate(state);tv=isTv();if(tv)setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE);store=new NativeTokenStore(this);images=new NativeImages(this);mac=DeviceMac.fromAndroidId(Settings.Secure.getString(getContentResolver(),Settings.Secure.ANDROID_ID));showActivation(store.paused()?"Sessão local encerrada. Verifique a ativação para entrar novamente.":"Verificando acesso autorizado…");if(!store.paused())connect(false);}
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
    private void showActivation(String state){buildRoot();root.setGravity(Gravity.CENTER);brand(root);gap(root,14);TextView title=text("Acesso do aparelho",22,WHITE,true);root.addView(title);gap(root,12);TextView macText=text("MAC: "+(mac.isEmpty()?"Indisponível":mac),16,MUTED,true);root.addView(macText);gap(root,12);message=text(state,15,MUTED,false);message.setGravity(Gravity.CENTER);root.addView(message);gap(root,14);root.addView(button("Verificar ativação",true,()->connect(true)));gap(root,8);root.addView(button("Recuperar acesso",false,this::recoveryRestoreDialog));gap(root,8);root.addView(text("Ative este MAC pelo painel autorizado. A versão nativa está em homologação.",14,MUTED,false));}
    private void connect(boolean explicit){if(busy)return;if(explicit)store.resume();else if(store.paused())return;final int mark=++generation;busy=true;if(message!=null)message.setText("Confirmando licença e lista…");io.submit(()->{try{NativeApi.Session s;String cached=store.read();if(!cached.isEmpty()){try{s=api.status(mac,cached);}catch(NativeApi.ApiError e){if(e.status!=401)throw e;store.clear();s=api.open(mac);}}else s=api.open(mac);final NativeApi.Session done=s;main.post(()->{if(mark!=generation||isFinishing())return;busy=false;session=done;clearCatalogCache();store.resume();store.save(done.token);images.scope(done.token+"|"+done.revision+"|principal");tab="home";category="";query="";showShell();load();refreshProfiles(true);main.removeCallbacks(revalidateTick);main.postDelayed(revalidateTick,90000);});}catch(Exception e){final String state=activationMessage(e);main.post(()->{if(mark!=generation||isFinishing())return;busy=false;session=null;images.clear();showActivation(state);});}});}
    private void verifySession(){
        final NativeApi.Session previous=session;if(previous==null||validatingSession)return;validatingSession=true;
        io.submit(()->{try{NativeApi.Session next=api.status(mac,previous.token,false);main.post(()->{validatingSession=false;if(session!=previous||isFinishing())return;if(!previous.revision.equals(next.revision)||!previous.mode.equals(next.mode)){
            generation++;busy=false;refreshingPlaylist=false;session=next;clearCatalogCache();profiles=null;profile="principal";images.scope(next.token+"|"+next.revision+"|principal");tab="home";category="";categoryKey="";categoryName="Todos";query="";after=0;showShell();load();refreshProfiles(true);
        }});}catch(NativeApi.ApiError e){main.post(()->{validatingSession=false;if(session!=previous||isFinishing())return;if(e.status==401||e.status==403||e.status==409){generation++;busy=false;refreshingPlaylist=false;session=null;clearCatalogCache();profiles=null;images.clear();if(e.status==401)store.clear();main.removeCallbacks(presenceTick);showActivation(activationMessage(e));}});}catch(Exception e){main.post(()->validatingSession=false);}});
    }
    private String activationMessage(Exception e){if(e instanceof NativeApi.ApiError){NativeApi.ApiError a=(NativeApi.ApiError)e;switch(a.state){case "expired":return "Licença vencida. Consulte o painel.";case "blocked":return "Dispositivo bloqueado no painel.";case "pending":return "Aguardando ativação no painel.";case "waiting":return "Aguardando lista de reprodução.";}if(a.status==404)return "MAC ainda não vinculado. Ative no painel.";if(a.status==429)return "Aguarde alguns instantes antes de consultar novamente.";}return "Não foi possível confirmar o acesso ou a lista. Verifique a conexão e tente de novo.";}
    private void showShell(){buildRoot();LinearLayout header=linear(LinearLayout.HORIZONTAL);header.setGravity(Gravity.CENTER_VERTICAL);LinearLayout name=linear(LinearLayout.VERTICAL);brand(name);name.addView(text(tv?"Cinema • TV":"Cinema",12,MUTED,false));header.addView(name,new LinearLayout.LayoutParams(0,-2,1));Button global=button("Buscar",false,this::globalSearchDialog);global.setContentDescription("Buscar em todo o catálogo");global.setTextSize(tv?14:12);global.setPadding(dp(5),dp(3),dp(5),dp(3));header.addView(global,new LinearLayout.LayoutParams(dp(tv?84:64),dp(48)));String profileLabel=profiles==null?"Perfil / ajustes":profiles.names.get(profile);Button profileButton=button(profileLabel,false,this::settings);profileButton.setTextSize(tv?16:widthDp()<350?11:13);profileButton.setMaxWidth(dp(tv?190:widthDp()<350?95:122));profileButton.setSingleLine(true);profileButton.setEllipsize(TextUtils.TruncateAt.END);profileButton.setContentDescription("Perfil e ajustes · "+profileLabel);header.addView(profileButton);root.addView(header);gap(root,10);
        nav=linear(LinearLayout.HORIZONTAL);int activeNav=0;for(int i=0;i<tabs.length;i++){final String t=tabs[i];Button b=button(labels[i],tab.equals(t),()->switchTab(t));b.setId(View.generateViewId());if(tab.equals(t))activeNav=i;b.setTextSize(tv?16:widthDp()<360?11:12);b.setPadding(dp(2),dp(4),dp(2),dp(4));b.setSingleLine(true);b.setEllipsize(TextUtils.TruncateAt.END);b.setContentDescription(labels[i]);LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(0,dp(48),1);p.setMargins(dp(2),0,dp(2),0);nav.addView(b,p);}if(tv){root.addView(nav);for(int i=0;i<nav.getChildCount();i++){View child=nav.getChildAt(i);child.setNextFocusLeftId(nav.getChildAt(Math.max(0,i-1)).getId());child.setNextFocusRightId(nav.getChildAt(Math.min(nav.getChildCount()-1,i+1)).getId());}nav.getChildAt(activeNav).requestFocus();}mainArea=linear(LinearLayout.VERTICAL);root.addView(mainArea,new LinearLayout.LayoutParams(-1,0,1));if(!tv)root.addView(nav);}
    private void switchTab(String next){if(session==null)return;generation++;busy=false;if(!tab.equals(next)){tab=next;category="";categoryKey="";categoryName="Todos";query="";after=0;categories=new JSONArray();}showShell();load();}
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
            String[] labels=configured?new String[]{enabled?"Desativar proteção":"Ativar proteção","Alterar senha","Bloquear agora"}:new String[]{"Criar senha e ativar proteção"};
            new AlertDialog.Builder(this).setTitle("Controle dos pais • "+(enabled?"Ativo":"Desativado")).setItems(labels,(d,w)->{
                if(!configured)pinDialog(s,"setup");else if(w==0)pinDialog(s,enabled?"disable":"enable");else if(w==1)pinDialog(s,"change");
                else settingRequest(s,()->api.parental(s,"lock",null,null),r->parentalSettings());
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
        box.addView(text("A senha é confirmada no servidor. Esta prévia continua filtrando conteúdos adultos.",13,MUTED,false));
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Controle dos pais").setView(box).setPositiveButton("Confirmar",(d,w)->{}).setNegativeButton("Cancelar",null).create();dialog.show();dialog.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->{String pin=current.getText().toString(),newPin=next.getText().toString();boolean change=action.equals("change"),setup=action.equals("setup");if(!pin.matches("[0-9]{4}")||change&&!newPin.matches("[0-9]{4}")||(change||setup)&&!(change?newPin:pin).equals(confirm.getText().toString())){current.setError("Confira os quatro números e a confirmação");return;}current.setText("");next.setText("");confirm.setText("");dialog.dismiss();
            settingRequest(s,()->api.parental(s,action,pin,change?newPin:null),status->{Toast.makeText(this,"Proteção atualizada",Toast.LENGTH_SHORT).show();parentalSettings();});});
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
        if(session!=s)return;Dialog dialog=new Dialog(this);dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);ScrollView sc=new ScrollView(this);LinearLayout box=linear(LinearLayout.VERTICAL);padding(box,14);box.setBackground(bg(PANEL,EDGE,18));sc.addView(box);box.addView(text("Resultados da busca",24,WHITE,true));String[] labels={"Filmes","Séries","Ao vivo"};
        for(int n=0;n<rows.length;n++){gap(box,8);box.addView(text(labels[n],18,PURPLE,true));JSONArray list=rows[n];if(list==null||list.length()==0){box.addView(text(list==null?"Não foi possível consultar":"Nenhum resultado",14,MUTED,false));continue;}for(int i=0;i<list.length();i++){JSONObject item=list.optJSONObject(i);if(item!=null)box.addView(button(item.optString("name","Título"),false,()->{dialog.dismiss();details(item);}));}}
        gap(box,10);box.addView(button("Voltar",false,dialog::dismiss));dialog.setContentView(sc);dialog.show();if(dialog.getWindow()!=null)dialog.getWindow().setLayout(Math.min(getResources().getDisplayMetrics().widthPixels-dp(24),dp(640)),Math.min(getResources().getDisplayMetrics().heightPixels-dp(60),dp(650)));
    }
    private void cloudCollection(String kind,String title){
        final NativeApi.Session s=session;final String pid=profile;if(s==null)return;
        io.submit(()->{try{NativeProfiles fresh=new NativeProfiles(api.profileCloud(s,null));main.post(()->{if(session!=s||!pid.equals(profile)||isFinishing())return;profiles=fresh;JSONArray rows=fresh.items(kind,pid);String[] names=new String[rows.length()];for(int n=0;n<rows.length();n++)names[n]=rows.optJSONObject(n).optString("name","Título");AlertDialog.Builder b=new AlertDialog.Builder(this).setTitle(title).setNegativeButton("Voltar",null);if(names.length==0)b.setMessage("Nenhum título neste perfil.");else b.setItems(names,(d,w)->details(rows.optJSONObject(w)));b.show();});}catch(Exception e){main.post(()->{if(session==s)Toast.makeText(this,"Não foi possível sincronizar o perfil.",Toast.LENGTH_LONG).show();});}});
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
        JSONObject cached=pages.get(cacheKey);if(cached!=null){categories=NativeApi.family(NativeApi.array(cached,"categories"));renderPage(cached,family.equals("live")||family.equals("sport"));return;}
        mainArea.removeAllViews();gap(mainArea,9);String title=family.equals("home")?"Início":family.equals("live")?"Ao vivo":family.equals("movie")?"Filmes":family.equals("sport")?"Futebol e esportes":"Séries";mainArea.addView(text(title,tv?28:25,WHITE,true));message=text("Carregando catálogo autorizado…",14,MUTED,false);mainArea.addView(message);
        if(family.equals("home")){request(()->new JSONObject[]{api.home(s,"movie"),api.home(s,"series")},r->{cachedHome=r;renderHome(r);});return;}
        if(family.equals("live")){request(()->{JSONObject d=api.live(s,selected,key,page);d.put("categories",api.liveCategories(s));return d;},r->{pages.put(cacheKey,r);categories=NativeApi.family(NativeApi.array(r,"categories"));renderPage(r,true);});return;}
        if(family.equals("sport")){request(()->api.sports(s,selected,key,page),r->{categories=NativeApi.family(NativeApi.array(r,"categories"));JSONObject choice=r.optJSONObject("sports_category");if(choice!=null){category=NativeApi.categoryId(choice);categoryKey=choice.optString("cat_key");categoryName=NativeApi.categoryName(choice);}else categoryName="Sem categorias esportivas";pages.put(pageKey(family,category,categoryKey,search,page),r);renderPage(r,true);});return;}
        request(()->api.vod(s,family,selected,key,search,page),r->{pages.put(cacheKey,r);categories=NativeApi.family(NativeApi.array(r,"categories"));renderPage(r,false);});
    }
    private void renderHome(JSONObject[] payload){
        mainArea.removeAllViews();ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.setClipToPadding(false);
        LinearLayout sections=linear(LinearLayout.VERTICAL);scroll.addView(sections);mainArea.addView(scroll,new LinearLayout.LayoutParams(-1,-1));
        JSONArray movies=NativeApi.ranked(payload[0],"top"),series=NativeApi.ranked(payload[1],"top");
        JSONObject hero=NativeApi.ranked(payload[0],"hero_candidates").optJSONObject(0);if(hero==null)hero=NativeApi.ranked(payload[1],"hero_candidates").optJSONObject(0);
        if(hero!=null){sections.addView(heroCard(hero),new LinearLayout.LayoutParams(-1,dp(tv?widthDp()>=950?300:250:widthDp()>=600?290:260)));gap(sections,16);}
        addRail(sections,"TOP 10 FILMES",movies);addRail(sections,"TOP 10 SÉRIES",series);
        if(profiles!=null){sections.addView(button("Continuar assistindo",false,()->cloudCollection("progress","Continuar assistindo")));gap(sections,6);sections.addView(button("Favoritos do perfil",false,()->cloudCollection("favorite","Favoritos")));}
        if(movies.length()+series.length()==0)sections.addView(text("Nenhum destaque disponível para esta lista.",15,MUTED,false));
    }
    private View heroCard(JSONObject featured){
        FrameLayout frame=new FrameLayout(this);frame.setBackground(bg(PANEL,EDGE,16));frame.setClipToOutline(true);
        ImageView artwork=new ImageView(this);artwork.setScaleType(ImageView.ScaleType.CENTER_CROP);artwork.setContentDescription(null);
        frame.addView(artwork,new FrameLayout.LayoutParams(-1,-1));images.show(artwork,art(featured,true));
        View shade=new View(this);shade.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,new int[]{0x55211332,0x770b0815,0xf0090910,0xff090910}));
        frame.addView(shade,new FrameLayout.LayoutParams(-1,-1));LinearLayout copy=linear(LinearLayout.VERTICAL);copy.setPadding(dp(15),dp(8),dp(15),dp(14));
        FrameLayout.LayoutParams panel=new FrameLayout.LayoutParams(-1,-2,Gravity.BOTTOM);frame.addView(copy,panel);
        TextView eyebrow=text("DESTAQUE DO CATÁLOGO",11,0xffe6ccff,true);eyebrow.setBackground(bg(0x88273849,0xff7353aa,7));eyebrow.setPadding(dp(8),dp(4),dp(8),dp(4));copy.addView(eyebrow,new LinearLayout.LayoutParams(-2,-2));gap(copy,8);
        TextView title=text(featured.optString("name"),tv?32:25,WHITE,true);title.setMaxLines(2);title.setEllipsize(TextUtils.TruncateAt.END);title.setIncludeFontPadding(false);copy.addView(title);
        boolean series="series".equals(featured.optString("kind"));String year=featured.optString("year");copy.addView(text((series?"Série":"Filme")+(year.isEmpty()?"":"  ·  "+year),13,MUTED,true));gap(copy,9);
        LinearLayout buttons=linear(LinearLayout.HORIZONTAL);
        Button watch=button(series?"Ver temporadas":"Assistir",true,()->{if(series)showSeasons(featured);else play(featured);});
        Button details=button("Detalhes",false,()->details(featured));
        LinearLayout.LayoutParams first=new LinearLayout.LayoutParams(0,dp(48),1);first.rightMargin=dp(7);buttons.addView(watch,first);buttons.addView(details,new LinearLayout.LayoutParams(0,dp(48),1));copy.addView(buttons);
        return frame;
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
    private String art(JSONObject item,boolean wide){String[] keys=wide?new String[]{"backdrop_thumb","backdrop_url","backdrop","thumb","poster_url","logo","poster"}:new String[]{"thumb","poster_url","poster","logo","cover"};for(String k:keys){String src=item.optString(k);if(!NativeImages.allowed(src).isEmpty())return src;}return "";}
    private LinearLayout posterCard(JSONObject item,int w,boolean live){
        LinearLayout card=linear(live?LinearLayout.HORIZONTAL:LinearLayout.VERTICAL);card.setFocusable(true);card.setClickable(true);card.setFocusableInTouchMode(tv);card.setBackground(selectable(false));padding(card,4);
        ImageView image=live?new ImageView(this):new NativePosterImageView(this);
        image.setScaleType(live?ImageView.ScaleType.FIT_CENTER:ImageView.ScaleType.CENTER_CROP);
        image.setBackground(bg(0xff20182f,0,9));image.setClipToOutline(true);image.setContentDescription(null);
        card.addView(image,new LinearLayout.LayoutParams(live?dp(52):-1,live?dp(52):-2));images.show(image,art(item,false));
        TextView name=text(item.optString("name","Título indisponível"),tv?15:13,WHITE,true);name.setMaxLines(2);name.setEllipsize(TextUtils.TruncateAt.END);name.setGravity(live?Gravity.CENTER_VERTICAL:Gravity.TOP);name.setIncludeFontPadding(false);
        if(live){LinearLayout.LayoutParams np=new LinearLayout.LayoutParams(0,-2,1);np.leftMargin=dp(12);card.addView(name,np);}
        else{name.setMinLines(2);name.setPadding(dp(2),dp(5),dp(2),0);card.addView(name,new LinearLayout.LayoutParams(-1,-2));}
        card.setContentDescription(name.getText());card.setOnClickListener(v->details(item));return card;
    }
    private void renderPage(JSONObject d,boolean live){mainArea.removeAllViews();gap(mainArea,8);String title=live?(tab.equals("sport")?"Futebol e esportes":"Ao vivo"):tab.equals("movie")?"Filmes":"Séries";int total=d.optInt("total",d.optInt("count",-1));catalogTotal=d.optInt("catalog_total",category.isEmpty()?total:-1);mainArea.addView(text(title+(total>=0?"  ·  "+String.format(java.util.Locale.forLanguageTag("pt-BR"),"%,d",total):""),tv?27:23,WHITE,true));LinearLayout bar=linear(LinearLayout.HORIZONTAL);bar.addView(button("Categoria: "+categoryName,false,this::categoryDialog),new LinearLayout.LayoutParams(0,dp(49),1));if(!live)bar.addView(button("Buscar",false,this::searchDialog));mainArea.addView(bar);gap(mainArea,6);data=NativeApi.family(NativeApi.array(d,"items"));message=text(data.length()==0?(tab.equals("sport")?"Nenhuma categoria esportiva disponível nesta lista.":"Nenhum título encontrado nesta categoria."):"",13,MUTED,false);mainArea.addView(message);
        grid=new NativePosterGrid(this,tv);grid.setNumColumns(live?1:columns());grid.setHorizontalSpacing(dp(7));grid.setVerticalSpacing(dp(7));grid.setStretchMode(GridView.STRETCH_COLUMN_WIDTH);GradientDrawable ring=bg(0,WHITE,10);ring.setStroke(dp(tv?3:2),WHITE);grid.setSelector(ring);grid.setAdapter(new BaseAdapter(){public int getCount(){return data.length();}public Object getItem(int p){return data.optJSONObject(p);}public long getItemId(int p){return p;}public View getView(int p,View old,ViewGroup parent){JSONObject i=data.optJSONObject(p);if(i==null)return text("",12,MUTED,false);int available=grid.getWidth()>0?grid.getWidth():getResources().getDisplayMetrics().widthPixels-dp(28);int cols=live?1:columns();LinearLayout cell=posterCard(i,(available-dp(7)*(cols-1))/cols,live);cell.setOnClickListener(null);cell.setFocusableInTouchMode(false);cell.setFocusable(false);cell.setClickable(false);return cell;}});grid.setOnItemClickListener((p,v,i,id)->{JSONObject row=data.optJSONObject(i);if(row!=null){details(row);}});mainArea.addView(grid,new LinearLayout.LayoutParams(-1,0,1));LinearLayout pages=linear(LinearLayout.HORIZONTAL);if(after>0)pages.addView(button("← Anterior",false,()->{after=Math.max(0,after-36);load();}));Object next=d.opt("next");if(next instanceof Number)pages.addView(button("Próxima →",true,()->{after=((Number)next).intValue();load();}));mainArea.addView(pages);if(tv&&grid.getCount()>0){grid.setSelection(0);grid.requestFocus();}}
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
        ImageView artView=new ImageView(this);artView.setScaleType(ImageView.ScaleType.CENTER_CROP);artView.setBackground(bg(BG,0,12));content.addView(artView,new LinearLayout.LayoutParams(-1,dp(tv?220:180)));String artwork=art(item,true);if(NativeImages.allowed(artwork).isEmpty())artView.setVisibility(View.GONE);else images.show(artView,artwork);gap(content,12);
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
        final NativeApi.Session s=session;request(()->api.episodes(s,item),r->{JSONArray list=NativeApi.family(NativeApi.array(r,"episodes","items"));if(list.length()==0){Toast.makeText(this,"Temporadas indisponíveis nesta lista.",Toast.LENGTH_LONG).show();return;}
            java.util.TreeMap<Integer,java.util.List<JSONObject>> seasons=new java.util.TreeMap<>();
            for(int n=0;n<list.length();n++){JSONObject e=list.optJSONObject(n);if(e==null)continue;int season=e.optInt("season",e.optInt("season_number",1));java.util.List<JSONObject> eps=seasons.get(season);if(eps==null){eps=new java.util.ArrayList<>();seasons.put(season,eps);}eps.add(e);}
            Integer[] numbers=seasons.keySet().toArray(new Integer[0]);String[] names=new String[numbers.length];for(int n=0;n<numbers.length;n++)names[n]="Temporada "+numbers[n]+" · "+seasons.get(numbers[n]).size()+" episódios";
            new AlertDialog.Builder(this).setTitle("Temporadas • "+item.optString("name")).setItems(names,(d,n)->{java.util.List<JSONObject> eps=seasons.get(numbers[n]);String[] titles=new String[eps.size()];for(int i=0;i<eps.size();i++){JSONObject e=eps.get(i);String ep=e.optString("episode",e.optString("episode_num",""));titles[i]=(ep.isEmpty()?"": "E"+ep+" · ")+e.optString("name",e.optString("title","Episódio"));}
                new AlertDialog.Builder(this).setTitle(names[n]).setItems(titles,(dd,i)->{try{JSONObject e=new JSONObject(eps.get(i).toString());if(e.has("seq")&&e.optString("kind").equals("series"))e.put("kind","episode");if(s.mode.equals("xtream")){e.put("kind","episode");if(e.optString("series_id").isEmpty())e.put("series_id",item.optString("id"));if(e.optString("category").isEmpty())e.put("category",item.optString("category"));}play(e);}catch(JSONException bad){Toast.makeText(this,"Episódio indisponível.",Toast.LENGTH_SHORT).show();}}).setNegativeButton("Voltar",(dd,i)->showSeasons(item)).show();
            }).setNegativeButton("Voltar",null).show();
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
        request(()->api.authorize(s,item),url->{Intent i=new Intent(this,NativePlayerActivity.class);i.putExtra("url",url);i.putExtra("title",item.optString("name"));boolean live="live".equals(item.optString("kind"));i.putExtra("live",live);long resume=0;try{if(profiles!=null&&!live)resume=profiles.resume(s,pid,item);}catch(Exception ignored){}i.putExtra("resume_ms",resume);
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
    @Override public void onBackPressed(){if(session!=null&&!tab.equals("home")){switchTab("home");return;}new AlertDialog.Builder(this).setMessage("Deseja sair do WhoVision?").setPositiveButton("Sair",(d,w)->finish()).setNegativeButton("Continuar",null).show();}
    @Override protected void onDestroy(){generation++;session=null;refreshingPlaylist=false;main.removeCallbacks(presenceTick);main.removeCallbacks(revalidateTick);io.shutdownNow();guideIo.shutdownNow();if(images!=null)images.close();super.onDestroy();}
}
