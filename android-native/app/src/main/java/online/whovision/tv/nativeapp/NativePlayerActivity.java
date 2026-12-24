package online.whovision.tv.nativeapp;

import android.app.Activity;
import android.app.UiModeManager;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.text.TextUtils;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.ResultReceiver;
import android.os.SystemClock;
import android.view.KeyEvent;
import android.view.Gravity;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.Button;
import android.widget.ImageButton;
import android.widget.TextView;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.widget.Toast;

import androidx.media3.common.AudioAttributes;
import androidx.media3.common.C;
import androidx.media3.common.MediaItem;
import androidx.media3.common.Player;
import androidx.media3.common.PlaybackException;
import androidx.media3.datasource.DefaultHttpDataSource;
import androidx.media3.datasource.DefaultDataSource;
import androidx.media3.datasource.DataSource;
import androidx.media3.datasource.ResolvingDataSource;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.Format;
import androidx.media3.common.Tracks;
import androidx.media3.ui.AspectRatioFrameLayout;
import android.app.AlertDialog;
import android.app.PictureInPictureParams;
import android.util.Rational;
import android.widget.ScrollView;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import androidx.media3.ui.PlayerView;
import androidx.media3.ui.DefaultTimeBar;

import java.io.IOException;

/** Native Media3 screen. No external browser, installer or unsafe transport. */
public final class NativePlayerActivity extends Activity {
    private static final long CHECKPOINT_MS = 15000L;
    // In-process debug instrumentation only. No Intent or network input can
    // enable local fixture playback, and release always enforces HTTPS.
    private static volatile boolean previewFixture;
    static void installTestMedia(boolean enabled) {
        if(!BuildConfig.DEBUG)throw new SecurityException("Instrumentação restrita a debug");
        previewFixture=enabled;
    }
    private String fixtureMedia;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private PlayerView view;
    private LinearLayout playerHeader,errorCard,osdBar,guidePanel;
    private View panelScrim;
    private TextView playerState,programTitle,titleView,categoryView;
    private android.widget.ProgressBar programBar;
    private Button retryButton,fillButton;
    private ExoPlayer player;
    private DefaultTrackSelector trackSelector;
    private NativeLiveSession.Holder liveHolder;
    private final ExecutorService io=Executors.newSingleThreadExecutor();
    private boolean fillScreen,zapping;
    private long programStart,programEnd;
    private final Runnable programTick=new Runnable(){public void run(){
        if(programBar!=null&&programEnd>programStart&&programStart>0)
            programBar.setProgress((int)Math.round(
                NativeParity.epgProgress(programStart,programEnd,System.currentTimeMillis()/1000)*1000));
        handler.postDelayed(this,30000);}};
    private ResultReceiver progressReceiver;
    private long saved, lastDuration, lastSeekAt, lastSentAt, lastSentPosition = -1, lastSentDuration;
    private int interceptedDpadKey = KeyEvent.KEYCODE_UNKNOWN;
    private boolean resumePlay = true, failed, live, tv, validSource, foreground;
    private final Runnable checkpoint = new Runnable() {
        @Override public void run() {
            if (!foreground || player == null) return;
            if (player.isPlaying()) publishProgress();
            handler.postDelayed(this, CHECKPOINT_MS);
        }
    };

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        String raw = getIntent().getStringExtra("url");
        if(BuildConfig.DEBUG&&previewFixture){
            java.io.File file=new java.io.File(getCacheDir(),"wv-player-fixture.mp4");
            if(file.isFile())fixtureMedia=Uri.fromFile(file).toString();
        }
        validSource = fixtureMedia!=null||NativeMediaPolicy.https(raw);
        if (!validSource) {
            Toast.makeText(this, "Transmissão segura indisponível", Toast.LENGTH_LONG).show();
            finish();
            return;
        }
        live = getIntent().getBooleanExtra("live", false);
        if(live)liveHolder=NativeLiveSession.get();
        tv = isTv();
        saved = live ? 0 : Math.max(0L, getIntent().getLongExtra("resume_ms", 0L));
        if (state != null) {
            saved = live ? 0 : Math.max(0L, state.getLong("position", saved));
            lastDuration = Math.max(0L, state.getLong("duration", 0L));
            resumePlay = state.getBoolean("resume_play", true);
        }
        progressReceiver = getIntent().getParcelableExtra("progress_receiver");
        view = new PlayerView(this);
        view.setBackgroundColor(Color.BLACK);
        view.setUseController(true);
        view.setControllerAutoShow(true);
        view.setControllerShowTimeoutMs(tv ? 3500 : 5000);
        view.setControllerAnimationEnabled(!tv);
        view.setControllerHideOnTouch(true);
        view.setFocusable(true);
        view.setShowPreviousButton(false);
        view.setShowNextButton(false);
        view.setShowShuffleButton(false);
        view.setShowRewindButton(!live);
        view.setShowFastForwardButton(!live);
        view.setShowSubtitleButton(!live);
        view.setShowBuffering(PlayerView.SHOW_BUFFERING_WHEN_PLAYING);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setContentView(buildPremiumPlayer());
        styleMediaControls();
        hideBars();
        refreshProgram();
        handler.postDelayed(programTick,30000);
    }

    private int dp(float n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private GradientDrawable shape(int color,int radius,int border){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(radius));if(border!=0)d.setStroke(dp(2),border);return d;}
    private StateListDrawable controlBackground(boolean primary){
        StateListDrawable d=new StateListDrawable();
        d.addState(new int[]{android.R.attr.state_focused},shape(0xff5839a3,32,Color.WHITE));
        d.addState(new int[]{android.R.attr.state_pressed},shape(0xff704ac9,32,0xffd9c6ff));
        d.addState(new int[]{},shape(primary?0xff7951df:0x241f1538,32,primary?0xffae89f8:0));
        return d;
    }
    private TextView label(String text,int size,int color,boolean bold){
        TextView v=new TextView(this);v.setText(text);v.setTextSize(size);v.setTextColor(color);v.setTextIsSelectable(false);
        if(bold)v.setTypeface(Typeface.DEFAULT,Typeface.BOLD);return v;
    }
    private Button action(String title,boolean primary,Runnable run){
        Button button=new Button(this);button.setText(title);button.setTextColor(Color.WHITE);button.setAllCaps(false);button.setTextSize(tv?17:14);
        button.setMinimumHeight(dp(48));button.setMinHeight(dp(48));button.setPadding(dp(18),dp(8),dp(18),dp(8));button.setBackground(controlBackground(primary));button.setOnClickListener(v->run.run());return button;
    }
    private View mediaControl(String name){int id=getResources().getIdentifier(name,"id",getPackageName());return id==0?null:view.findViewById(id);}
    private void styleMediaControls(){
        // Media3 retains functional native controls and time-bar accessibility;
        // colors and focused/pressed backgrounds are purely presentation.
        View bar=mediaControl("exo_progress");
        if(bar instanceof DefaultTimeBar){
            DefaultTimeBar progress=(DefaultTimeBar)bar;progress.setPlayedColor(0xffa77bf8);progress.setScrubberColor(0xffe3d2ff);
            progress.setBufferedColor(0x998c77aa);progress.setUnplayedColor(0x557d7089);
        }
        for(String key:new String[]{"exo_play_pause","exo_rew","exo_ffwd","exo_settings","exo_subtitle","exo_fullscreen","exo_overflow_show","exo_overflow_hide"}){
            View button=mediaControl(key);if(button==null)continue;button.setBackground(controlBackground("exo_play_pause".equals(key)));
            if(button instanceof ImageButton)((ImageButton)button).setColorFilter(Color.WHITE);
        }
        if(live){View time=mediaControl("exo_time");if(time!=null)time.setVisibility(View.INVISIBLE);}
    }
    private FrameLayout buildPremiumPlayer(){
        FrameLayout stage=new FrameLayout(this);stage.setBackgroundColor(Color.BLACK);stage.addView(view,new FrameLayout.LayoutParams(-1,-1));
        playerHeader=new LinearLayout(this);playerHeader.setOrientation(LinearLayout.VERTICAL);
        playerHeader.setPadding(dp(tv?28:18),dp(tv?18:12),dp(tv?28:18),dp(tv?20:12));
        GradientDrawable shade=new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,new int[]{0xf0080710,0xb00b0711,0x000b0711});
        playerHeader.setBackground(shade);
        LinearLayout top=new LinearLayout(this);top.setGravity(Gravity.CENTER_VERTICAL);
        Button back=action("‹  Voltar",false,()->{publishProgress();finish();});back.setContentDescription("Voltar ao catálogo");
        top.addView(back,new LinearLayout.LayoutParams(-2,dp(48)));
        LinearLayout titleBox=new LinearLayout(this);titleBox.setOrientation(LinearLayout.VERTICAL);
        titleBox.setPadding(dp(16),0,dp(10),0);
        TextView brand=label("WhoVision",tv?18:14,0xffcdafff,true);
        titleBox.addView(brand);
        String name=getIntent().getStringExtra("title");titleView=label(name==null||name.trim().isEmpty()?(live?"Canal ao vivo":"Reprodução"):name,tv?25:19,Color.WHITE,true);
        titleView.setMaxLines(1);titleView.setEllipsize(TextUtils.TruncateAt.END);titleBox.addView(titleView);
        String category=getIntent().getStringExtra("category");
        categoryView=label(category==null?"":category,tv?14:12,0xffcfcae5,false);
        categoryView.setMaxLines(1);categoryView.setEllipsize(TextUtils.TruncateAt.END);
        titleBox.addView(categoryView);
        top.addView(titleBox,new LinearLayout.LayoutParams(0,-2,1));
        fillButton=circularTop("⛶","Inteira",this::toggleFill);
        top.addView(fillButton,new LinearLayout.LayoutParams(dp(56),dp(56)));
        if(pipSupported())top.addView(circularTop("▣","PiP",this::enterPip),
            new LinearLayout.LayoutParams(dp(56),dp(56)));
        playerState=label(live?"● AO VIVO":"CINEMA",tv?13:11,Color.WHITE,true);
        playerState.setPadding(dp(11),dp(7),dp(11),dp(7));playerState.setBackground(shape(live?0xffa21d3b:0xff36235c,14,0));
        top.addView(playerState,new LinearLayout.LayoutParams(-2,-2));playerHeader.addView(top);
        stage.addView(playerHeader,new FrameLayout.LayoutParams(-1,-2,Gravity.TOP));
        buildOsd(stage);
        // The overlay follows Media3 controller visibility and does not
        // intercept touch/remote navigation when the controller is hidden.
        view.setControllerVisibilityListener((PlayerView.ControllerVisibilityListener) visibility->{
            int shown=visibility==View.VISIBLE?View.VISIBLE:View.GONE;
            if(playerHeader!=null)playerHeader.setVisibility(shown);
            if(osdBar!=null&&guidePanel!=null&&guidePanel.getVisibility()!=View.VISIBLE)
                osdBar.setVisibility(shown);
        });
        errorCard=new LinearLayout(this);errorCard.setOrientation(LinearLayout.VERTICAL);errorCard.setGravity(Gravity.CENTER);
        errorCard.setPadding(dp(22),dp(20),dp(22),dp(20));errorCard.setBackground(shape(0xf2191428,18,0xff5a467a));
        TextView headline=label("Transmissão indisponível",tv?22:18,Color.WHITE,true);
        headline.setGravity(Gravity.CENTER);errorCard.addView(headline);
        TextView detail=label("Não foi possível abrir esta fonte. Verifique a conexão ou tente novamente.",tv?16:14,0xffcfcae5,false);
        detail.setGravity(Gravity.CENTER);detail.setPadding(0,dp(8),0,dp(12));errorCard.addView(detail,new LinearLayout.LayoutParams(-1,-2));
        retryButton=action("Tentar novamente",true,()->{if(player!=null){failed=false;errorCard.setVisibility(View.GONE);player.prepare();player.play();view.requestFocus();view.showController();}});
        errorCard.addView(retryButton,new LinearLayout.LayoutParams(-1,dp(48)));
        Button goBack=action("Voltar ao catálogo",false,()->{publishProgress();finish();});
        LinearLayout.LayoutParams backParams=new LinearLayout.LayoutParams(-1,dp(48));backParams.topMargin=dp(8);errorCard.addView(goBack,backParams);
        FrameLayout.LayoutParams ep=new FrameLayout.LayoutParams(Math.max(dp(240),Math.min(dp(tv?560:400),getResources().getDisplayMetrics().widthPixels-dp(44))),-2,Gravity.CENTER);
        stage.addView(errorCard,ep);errorCard.setVisibility(View.GONE);
        return stage;
    }

    private GradientDrawable circle(boolean primary){
        GradientDrawable d=new GradientDrawable();d.setShape(GradientDrawable.OVAL);
        d.setColor(primary?0xff7951df:0xcc241f38);d.setStroke(dp(1),0xffae89f8);return d;
    }
    private Button circularTop(String symbol,String description,Runnable run){
        Button b=new Button(this);b.setText(symbol);b.setTextColor(Color.WHITE);
        b.setTextSize(20);b.setAllCaps(false);b.setBackground(circle(false));
        b.setContentDescription(description);b.setOnClickListener(v->run.run());return b;
    }
    private View circular(String symbol,String text,Runnable run){
        LinearLayout box=new LinearLayout(this);box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        Button b=new Button(this);b.setText(symbol);b.setTextColor(Color.WHITE);
        b.setTextSize(tv?22:19);b.setAllCaps(false);b.setBackground(circle(false));
        b.setContentDescription(text);b.setOnClickListener(v->run.run());
        box.addView(b,new LinearLayout.LayoutParams(dp(tv?62:54),dp(tv?62:54)));
        TextView caption=label(text,11,Color.WHITE,true);caption.setGravity(Gravity.CENTER);
        box.addView(caption);
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(dp(tv?86:72),-2);
        box.setLayoutParams(lp);return box;
    }
    private boolean pipSupported(){
        return Build.VERSION.SDK_INT>=26&&getPackageManager()
            .hasSystemFeature(android.content.pm.PackageManager.FEATURE_PICTURE_IN_PICTURE);
    }
    private void enterPip(){
        if(!pipSupported()){Toast.makeText(this,"PiP não disponível neste aparelho",Toast.LENGTH_SHORT).show();return;}
        try{
            PictureInPictureParams params=new PictureInPictureParams.Builder()
                .setAspectRatio(new Rational(16,9)).build();
            enterPictureInPictureMode(params);
        }catch(Exception e){Toast.makeText(this,"Não foi possível abrir o PiP",Toast.LENGTH_SHORT).show();}
    }
    @Override public void onPictureInPictureModeChanged(boolean inPip,Configuration config){
        super.onPictureInPictureModeChanged(inPip,config);
        int shown=inPip?View.GONE:View.VISIBLE;
        if(playerHeader!=null)playerHeader.setVisibility(shown);
        if(osdBar!=null)osdBar.setVisibility(shown);
        if(inPip)closePanels();
    }
    private void toggleFill(){
        fillScreen=!fillScreen;
        view.setResizeMode(fillScreen?AspectRatioFrameLayout.RESIZE_MODE_ZOOM
            :AspectRatioFrameLayout.RESIZE_MODE_FIT);
        if(fillButton!=null)fillButton.setContentDescription(fillScreen?"Preencher":"Inteira");
        Toast.makeText(this,fillScreen?"Preencher a tela":"Tela inteira (sem corte)",Toast.LENGTH_SHORT).show();
        view.showController();
    }
    private void buildOsd(FrameLayout stage){
        osdBar=new LinearLayout(this);osdBar.setOrientation(LinearLayout.VERTICAL);
        osdBar.setPadding(dp(tv?28:16),dp(10),dp(tv?28:16),dp(tv?54:48));
        GradientDrawable shade=new GradientDrawable(GradientDrawable.Orientation.BOTTOM_TOP,
            new int[]{0xf0080710,0xb00b0711,0x000b0711});
        osdBar.setBackground(shade);
        if(live){
            programTitle=label("Consultando programação…",tv?17:14,Color.WHITE,true);
            programTitle.setMaxLines(1);programTitle.setEllipsize(TextUtils.TruncateAt.END);
            osdBar.addView(programTitle);
            programBar=new android.widget.ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
            programBar.setMax(1000);programBar.setProgress(0);
            programBar.setProgressTintList(android.content.res.ColorStateList.valueOf(0xffa77bf8));
            osdBar.addView(programBar,new LinearLayout.LayoutParams(-1,dp(5)));
        }
        LinearLayout row=new LinearLayout(this);row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER);
        row.addView(circular("⏯","Pausar",this::togglePlay));
        if(!live){
            row.addView(circular("⏪","Voltar 10s",()->seek(false,0)));
            row.addView(circular("⏩","Avançar 10s",()->seek(true,0)));
        }
        row.addView(circular("⛶","Inteira",this::toggleFill));
        if(pipSupported())row.addView(circular("▣","PiP",this::enterPip));
        row.addView(circular("⚙","Qualidade",this::qualityDialog));
        if(live&&liveHolder!=null){
            row.addView(circular("☰","Guia",this::toggleGuide));
            row.addView(circular("▤","Programação",this::programDialog));
            row.addView(circular("‹","Canal −",()->zap(-1)));
            row.addView(circular("›","Canal +",()->zap(1)));
        }
        osdBar.addView(row);
        stage.addView(osdBar,new FrameLayout.LayoutParams(-1,-2,Gravity.BOTTOM));
        // Scrim: tapping the playing screen closes any floating panel,
        // same pattern as the live button. Only present while a panel is open.
        panelScrim=new View(this);panelScrim.setVisibility(View.GONE);
        panelScrim.setOnClickListener(v->closePanels());
        stage.addView(panelScrim,new FrameLayout.LayoutParams(-1,-1));
        guidePanel=new LinearLayout(this);guidePanel.setOrientation(LinearLayout.VERTICAL);
        guidePanel.setBackground(shape(0xf2191428,18,0xff5a467a));
        guidePanel.setPadding(dp(14),dp(12),dp(14),dp(12));
        guidePanel.setVisibility(View.GONE);
        int guideWidth=Math.min(dp(tv?380:320),
            getResources().getDisplayMetrics().widthPixels-dp(32));
        FrameLayout.LayoutParams gp=new FrameLayout.LayoutParams(guideWidth,-1,Gravity.END);
        gp.topMargin=dp(10);gp.bottomMargin=dp(10);gp.rightMargin=dp(10);
        stage.addView(guidePanel,gp);
    }
    private void closePanels(){
        if(guidePanel!=null)guidePanel.setVisibility(View.GONE);
        if(panelScrim!=null)panelScrim.setVisibility(View.GONE);
        if(osdBar!=null)osdBar.setVisibility(View.VISIBLE);
    }
    private void toggleGuide(){
        if(guidePanel==null||liveHolder==null)return;
        if(guidePanel.getVisibility()==View.VISIBLE){closePanels();return;}
        guidePanel.removeAllViews();
        guidePanel.addView(label("Guia de canais",tv?20:17,Color.WHITE,true));
        ScrollView scroll=new ScrollView(this);
        LinearLayout list=new LinearLayout(this);list.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(list);guidePanel.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        JSONArray channels=liveHolder.channels;
        for(int i=0;i<channels.length();i++){
            JSONObject channel=channels.optJSONObject(i);if(channel==null)continue;
            final int index=i;boolean watching=i==liveHolder.index;
            LinearLayout row=new LinearLayout(this);row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.CENTER_VERTICAL);row.setFocusable(true);row.setClickable(true);
            row.setFocusableInTouchMode(tv);row.setBackground(controlBackground(watching));
            row.setPadding(dp(12),dp(10),dp(12),dp(10));
            TextView name=label(channel.optString("name","Canal"),tv?16:14,Color.WHITE,watching);
            name.setMaxLines(1);name.setEllipsize(TextUtils.TruncateAt.END);
            row.addView(name,new LinearLayout.LayoutParams(0,-2,1));
            if(watching){
                TextView badge=label("ASSISTINDO",10,Color.WHITE,true);
                badge.setPadding(dp(7),dp(3),dp(7),dp(3));badge.setBackground(shape(0xffa21d3b,8,0));
                row.addView(badge);
            }
            row.setContentDescription(channel.optString("name","Canal")+(watching?" · assistindo":""));
            row.setOnClickListener(v->{closePanels();zapTo(index);});
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.bottomMargin=dp(6);
            list.addView(row,lp);
        }
        guidePanel.addView(action("Fechar guia",false,this::closePanels),
            new LinearLayout.LayoutParams(-1,dp(48)));
        panelScrim.setVisibility(View.VISIBLE);
        guidePanel.setVisibility(View.VISIBLE);
        if(osdBar!=null)osdBar.setVisibility(View.GONE);
    }
    private void zap(int delta){
        if(liveHolder==null)return;
        int next=NativeParity.zap(liveHolder.index,liveHolder.channels.length(),delta);
        if(next>=0)zapTo(next);
    }
    private void zapTo(int index){
        if(liveHolder==null||player==null||zapping||index==liveHolder.index)return;
        JSONObject item=liveHolder.channels.optJSONObject(index);if(item==null)return;
        zapping=true;
        final NativeLiveSession.Holder holder=liveHolder;
        io.submit(()->{
            try{
                String url=holder.api.authorize(holder.session,item);
                handler.post(()->{
                    zapping=false;
                    if(isFinishing()||player==null||liveHolder!=holder)return;
                    holder.index=index;
                    player.setMediaItem(MediaItem.fromUri(Uri.parse(url)));
                    player.prepare();player.play();
                    if(titleView!=null)titleView.setText(item.optString("name","Canal ao vivo"));
                    if(categoryView!=null)categoryView.setText(
                        item.optString("category_name",item.optString("group","")));
                    view.showController();refreshProgram();
                });
            }catch(Exception e){
                handler.post(()->{zapping=false;
                    Toast.makeText(this,"Etapa: troca de canal. Não foi possível abrir este canal; o atual continua tocando.",Toast.LENGTH_LONG).show();});
            }
        });
    }
    private void refreshProgram(){
        if(!live||liveHolder==null||liveHolder.current()==null)return;
        final NativeLiveSession.Holder holder=liveHolder;
        final JSONObject item=holder.current();
        io.submit(()->{
            try{
                JSONArray rows=holder.api.epg(holder.session,item);
                long now=System.currentTimeMillis()/1000;
                long[] starts=new long[rows.length()],ends=new long[rows.length()];
                for(int n=0;n<rows.length();n++){JSONObject r=rows.optJSONObject(n);
                    starts[n]=r==null?0:r.optLong("start",0);ends[n]=r==null?0:r.optLong("end",0);}
                int index=NativeParity.epgNowIndex(starts,ends,now);
                handler.post(()->{
                    if(isFinishing()||liveHolder!=holder||holder.current()!=item)return;
                    if(index>=0){
                        JSONObject cur=rows.optJSONObject(index);
                        programStart=starts[index];programEnd=ends[index];
                        if(programTitle!=null)programTitle.setText("AGORA · "+cur.optString("title"));
                        if(programBar!=null)programBar.setProgress((int)Math.round(
                            NativeParity.epgProgress(programStart,programEnd,now)*1000));
                    }else{
                        programStart=0;programEnd=0;
                        if(programTitle!=null)programTitle.setText("A lista não disponibilizou programação.");
                        if(programBar!=null)programBar.setProgress(0);
                    }
                });
            }catch(Exception e){
                handler.post(()->{if(programTitle!=null&&liveHolder==holder)
                    programTitle.setText("Programação indisponível no momento.");});
            }
        });
    }
    private void programDialog(){
        if(liveHolder==null||liveHolder.current()==null)return;
        final NativeLiveSession.Holder holder=liveHolder;
        final JSONObject item=holder.current();
        io.submit(()->{
            String body;
            try{
                JSONArray rows=holder.api.epg(holder.session,item);
                long now=System.currentTimeMillis()/1000;
                java.text.DateFormat clock=new java.text.SimpleDateFormat("HH:mm",
                    java.util.Locale.forLanguageTag("pt-BR"));
                StringBuilder text=new StringBuilder();
                for(int n=0;n<rows.length();n++){
                    JSONObject r=rows.optJSONObject(n);if(r==null)continue;
                    long start=r.optLong("start",0),end=r.optLong("end",0);
                    if(end>0&&end<now)continue;
                    if(r.optString("title").isEmpty())continue;
                    if(start>0)text.append(clock.format(new java.util.Date(start*1000))).append("  ");
                    if(start<=now&&end>now)text.append("AGORA · ");
                    text.append(r.optString("title")).append("\n\n");
                    if(text.length()>3000)break;
                }
                body=text.length()==0?"A lista não disponibilizou programação.":text.toString().trim();
            }catch(Exception e){body="Programação indisponível no momento.";}
            final String shown=body;
            handler.post(()->{if(isFinishing())return;
                new AlertDialog.Builder(this).setTitle("Programação · "+item.optString("name"))
                    .setMessage(shown).setPositiveButton("Fechar",null).show();});
        });
    }
    private void qualityDialog(){
        if(player==null||trackSelector==null)return;
        java.util.List<Integer> heights=new java.util.ArrayList<>();
        Tracks tracks=player.getCurrentTracks();
        for(Tracks.Group group:tracks.getGroups()){
            if(group.getType()!=C.TRACK_TYPE_VIDEO)continue;
            for(int i=0;i<group.length;i++){
                Format format=group.getTrackFormat(i);
                if(format.height>0)heights.add(format.height);
            }
        }
        int[] raw=new int[heights.size()];
        for(int i=0;i<heights.size();i++)raw[i]=heights.get(i);
        int[] options=NativeParity.qualityOptions(raw);
        String[] labels=new String[options.length+1];
        labels[0]="Automática (recomendada)";
        for(int i=0;i<options.length;i++)labels[i+1]=NativeParity.qualityLabel(options[i]);
        new AlertDialog.Builder(this).setTitle("Qualidade")
            .setItems(labels,(dialog,which)->{
                DefaultTrackSelector.Parameters.Builder params=trackSelector.buildUponParameters();
                if(which==0){
                    params.clearVideoSizeConstraints();
                    if(NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL))
                        params.setMaxVideoSize(1920,1080).setMaxVideoFrameRate(30);
                }else{
                    params.setMaxVideoSize(Integer.MAX_VALUE,options[which-1]);
                }
                trackSelector.setParameters(params);
                Toast.makeText(this,"Qualidade: "+labels[which],Toast.LENGTH_SHORT).show();
            }).setNegativeButton("Voltar",null).show();
    }

    private boolean isTv() {
        UiModeManager mode = (UiModeManager) getSystemService(Context.UI_MODE_SERVICE);
        return (mode != null && mode.getCurrentModeType() == Configuration.UI_MODE_TYPE_TELEVISION)
            || NativeDisplay.fire(Build.MANUFACTURER, Build.MODEL)
            || getPackageManager().hasSystemFeature("android.software.leanback");
    }

    private void hideBars() {
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            WindowInsetsController controller = getWindow().getInsetsController();
            if (controller != null) {
                controller.hide(WindowInsets.Type.systemBars());
                controller.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            }
        } else {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        }
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (focused && validSource) hideBars();
    }

    private void initialize() {
        if (!validSource || isFinishing() || player != null) return;
        failed = false;
        // Reject insecure HLS playlists/segments and downgrade redirects even
        // on API 22, where networkSecurityConfig is not available.
        DefaultHttpDataSource.Factory https = new DefaultHttpDataSource.Factory()
            .setAllowCrossProtocolRedirects(false).setConnectTimeoutMs(10000).setReadTimeoutMs(12000);
        ResolvingDataSource.Factory checked = new ResolvingDataSource.Factory(https, spec -> {
            if (!NativeMediaPolicy.https(spec.uri.toString())) throw new IOException("Transmissão não segura");
            return spec;
        });
        AudioAttributes audio = new AudioAttributes.Builder().setUsage(C.USAGE_MEDIA)
            .setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build();
        DefaultTrackSelector selector=new DefaultTrackSelector(this);trackSelector=selector;
        // First-generation AFTM officially supports up to 1080p30; prefer AVC
        // and never deliberately choose an out-of-bounds video rendition.
        if(NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL)){
            selector.setParameters(selector.buildUponParameters().setMaxVideoSize(1920,1080)
                .setMaxVideoFrameRate(30).setPreferredVideoMimeType(MimeTypes.VIDEO_H264)
                .setExceedVideoConstraintsIfNecessary(false).setExceedRendererCapabilitiesIfNecessary(false));
        }
        DataSource.Factory source=fixtureMedia==null?checked:new DefaultDataSource.Factory(this);
        player = new ExoPlayer.Builder(this).setTrackSelector(selector)
            .setMediaSourceFactory(new DefaultMediaSourceFactory(source))
            .setAudioAttributes(audio, true)
            .setHandleAudioBecomingNoisy(true)
            .setSeekBackIncrementMs(10000).setSeekForwardIncrementMs(10000).build();
        view.setPlayer(player);
        player.addListener(new Player.Listener() {
            @Override public void onPlayerError(PlaybackException error) {
                if (!failed) {
                    failed = true;
                    errorCard.setVisibility(View.VISIBLE);
                    view.showController();
                    if(tv)retryButton.requestFocus();
                }
            }
            @Override public void onPlaybackStateChanged(int state) {
                if(playerState==null)return;
                if(state==Player.STATE_BUFFERING)playerState.setText("CARREGANDO");
                else playerState.setText(live?"● AO VIVO":"CINEMA");
                if(state==Player.STATE_READY&&!failed&&errorCard!=null)errorCard.setVisibility(View.GONE);
            }
            @Override public void onPlayWhenReadyChanged(boolean playing, int reason) {
                // UI pause is an immediate cloud checkpoint, not only the timer.
                if (foreground && !playing && reason == Player.PLAY_WHEN_READY_CHANGE_REASON_USER_REQUEST)
                    publishProgress();
            }
        });
        MediaItem.Builder item = new MediaItem.Builder().setUri(Uri.parse(fixtureMedia==null?getIntent().getStringExtra("url"):fixtureMedia));
        String mime = NativeMediaPolicy.mime(getIntent().getStringExtra("mime"));
        if (mime != null) item.setMimeType(mime);
        player.setMediaItem(item.build());
        if (!live && saved > 0) player.seekTo(saved);
        player.setPlayWhenReady(false);
        player.prepare();
        if (tv) {
            view.requestFocus();
            view.showController();
        }
    }

    @Override protected void onStart() {
        super.onStart();
        if (Build.VERSION.SDK_INT > 23) initialize();
    }

    @Override protected void onResume() {
        super.onResume();
        if (Build.VERSION.SDK_INT <= 23) initialize();
        if (player == null) return;
        foreground = true;
        player.setPlayWhenReady(resumePlay);
        handler.removeCallbacks(checkpoint);
        handler.postDelayed(checkpoint, CHECKPOINT_MS);
    }

    @Override protected void onPause() {
        foreground = false;
        handler.removeCallbacks(checkpoint);
        boolean pip = Build.VERSION.SDK_INT >= 26 && isInPictureInPictureMode();
        if (player != null) {
            resumePlay = player.getPlayWhenReady();
            publishProgress();
            if (!pip) player.pause();
        }
        // Fire OS 5/API 22 has limited decoder resources. Release during
        // pause, not only Stop, following Media3's older-device lifecycle.
        if (Build.VERSION.SDK_INT <= 23) release();
        super.onPause();
    }

    @Override protected void onStop() {
        release();
        super.onStop();
    }

    private void release() {
        handler.removeCallbacks(checkpoint);
        if (player != null) {
            publishProgress();
            view.setPlayer(null);
            player.release();
            player = null;
        }
    }

    private void publishProgress() {
        if (player == null || live) return;
        long duration = player.getDuration();
        if (!NativeMediaPolicy.validProgress(live, player.isCurrentMediaItemSeekable(), duration)) return;
        saved = NativeMediaPolicy.position(player.getCurrentPosition(), duration);
        lastDuration = duration;
        // Activity result has only authorized playback position, never URL,
        // token or any provider credentials.
        Intent result = new Intent().putExtra("position_ms", saved).putExtra("duration_ms", lastDuration);
        setResult(Activity.RESULT_OK, result);
        long now = SystemClock.elapsedRealtime();
        if (progressReceiver != null && (saved != lastSentPosition || lastDuration != lastSentDuration
                || now - lastSentAt >= 1000L)) {
            lastSentPosition = saved; lastSentDuration = lastDuration; lastSentAt = now;
            Bundle progress = new Bundle();
            progress.putLong("position_ms", saved);
            progress.putLong("duration_ms", lastDuration);
            try { progressReceiver.send(Activity.RESULT_OK, progress); } catch (RuntimeException ignored) {}
        }
    }

    private void togglePlay() {
        if (player.getPlayWhenReady()) {
            player.pause();
        } else {
            if (failed) {
                failed = false;
                if(errorCard!=null)errorCard.setVisibility(View.GONE);
                player.prepare(); // User-initiated retry; never switches source.
            }
            player.play();
        }
        view.showController();
    }

    private void seek(boolean forward, int repeats) {
        long now = SystemClock.elapsedRealtime();
        if (repeats > 0 && now - lastSeekAt < 180L) return;
        lastSeekAt = now;
        if (!live && player.isCurrentMediaItemSeekable()) {
            if (forward) player.seekForward(); else player.seekBack();
        }
    }

    @Override public boolean dispatchKeyEvent(KeyEvent key) {
        if (player != null) {
            int code = key.getKeyCode(), repeats = key.getRepeatCount();
            boolean down = key.getAction() == KeyEvent.ACTION_DOWN;
            // A hidden-controller key-down may reveal the Media3 controller.
            // Consume its matching key-up rather than activating the now
            // focused button a second time.
            if (code == interceptedDpadKey) {
                if (!down) interceptedDpadKey = KeyEvent.KEYCODE_UNKNOWN;
                else if (code == KeyEvent.KEYCODE_DPAD_LEFT || code == KeyEvent.KEYCODE_DPAD_RIGHT)
                    seek(code == KeyEvent.KEYCODE_DPAD_RIGHT, repeats);
                return true;
            }
            switch (code) {
                case KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE:
                    if (down && repeats == 0) togglePlay();
                    return true;
                case KeyEvent.KEYCODE_MEDIA_PLAY:
                    if (down && repeats == 0 && !player.getPlayWhenReady()) togglePlay();
                    return true;
                case KeyEvent.KEYCODE_MEDIA_PAUSE:
                    if (down && repeats == 0 && player.getPlayWhenReady()) togglePlay();
                    return true;
                case KeyEvent.KEYCODE_CHANNEL_UP:
                    if(down&&repeats==0)zap(1);
                    return true;
                case KeyEvent.KEYCODE_CHANNEL_DOWN:
                    if(down&&repeats==0)zap(-1);
                    return true;
                case KeyEvent.KEYCODE_MEDIA_STOP:
                    if (down && repeats == 0) { publishProgress(); finish(); }
                    return true;
                case KeyEvent.KEYCODE_MEDIA_FAST_FORWARD:
                case KeyEvent.KEYCODE_MEDIA_REWIND:
                    if (down) seek(code == KeyEvent.KEYCODE_MEDIA_FAST_FORWARD, repeats);
                    return true;
                default:
                    if (live&&liveHolder!=null&&!view.isControllerFullyVisible()
                            &&(code==KeyEvent.KEYCODE_DPAD_UP||code==KeyEvent.KEYCODE_DPAD_DOWN)) {
                        if(down&&repeats==0)zap(code==KeyEvent.KEYCODE_DPAD_UP?1:-1);
                        return true;
                    }
                    if (tv && !view.isControllerFullyVisible()) {
                        if (code == KeyEvent.KEYCODE_DPAD_CENTER || code == KeyEvent.KEYCODE_ENTER) {
                            if (down && repeats == 0) { interceptedDpadKey = code; togglePlay(); }
                            return true;
                        }
                        if (!live && (code == KeyEvent.KEYCODE_DPAD_LEFT || code == KeyEvent.KEYCODE_DPAD_RIGHT)) {
                            if (down) { interceptedDpadKey = code; seek(code == KeyEvent.KEYCODE_DPAD_RIGHT, repeats); }
                            return true;
                        }
                    }
            }
        }
        return super.dispatchKeyEvent(key);
    }

    @Override public void onBackPressed() {
        if(guidePanel!=null&&guidePanel.getVisibility()==View.VISIBLE){closePanels();return;}
        publishProgress();
        super.onBackPressed();
    }

    @Override protected void onSaveInstanceState(Bundle out) {
        if (player != null && !live) {
            long duration = player.getDuration();
            if (NativeMediaPolicy.validProgress(false, player.isCurrentMediaItemSeekable(), duration)) {
                saved = NativeMediaPolicy.position(player.getCurrentPosition(), duration);
                lastDuration = duration;
            }
        }
        out.putLong("position", saved);
        out.putLong("duration", lastDuration);
        out.putBoolean("resume_play", foreground && player != null ? player.getPlayWhenReady() : resumePlay);
        super.onSaveInstanceState(out);
    }

    @Override protected void onDestroy() {
        handler.removeCallbacks(programTick);
        release();
        if(liveHolder!=null)NativeLiveSession.clear(liveHolder);
        liveHolder=null;
        io.shutdownNow();
        progressReceiver = null;
        super.onDestroy();
    }
}
