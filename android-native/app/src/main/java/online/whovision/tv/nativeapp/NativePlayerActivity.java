package online.whovision.tv.nativeapp;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.PictureInPictureParams;
import android.app.UiModeManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.ResultReceiver;
import android.os.SystemClock;
import android.text.TextUtils;
import android.util.Rational;
import android.view.GestureDetector;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.media3.common.AudioAttributes;
import androidx.media3.common.C;
import androidx.media3.common.Format;
import androidx.media3.common.MediaItem;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.common.TrackSelectionOverride;
import androidx.media3.common.Tracks;
import androidx.media3.common.VideoSize;
import androidx.media3.datasource.DataSource;
import androidx.media3.datasource.DefaultDataSource;
import androidx.media3.datasource.DefaultHttpDataSource;
import androidx.media3.datasource.ResolvingDataSource;
import androidx.media3.exoplayer.DefaultLoadControl;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector;
import androidx.media3.common.MimeTypes;
import androidx.media3.ui.AspectRatioFrameLayout;
import androidx.media3.ui.PlayerView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Native Media3 fullscreen player (VOD + live), single premium OSD.
 *
 * Layout contract (same target as Android-web/MSX fullscreen):
 *  - Opens IMMEDIATELY in landscape immersive fullscreen. The manifest pins
 *    landscape and onCreate re-asserts it before setContentView, so a
 *    portrait rotation-lock can never leave the film in a vertical
 *    letterbox. After the first landscape frame the orientation relaxes to
 *    sensor-landscape so the phone can flip to the other side.
 *  - ONE OSD only: the Media3 built-in controller is disabled
 *    (setUseController(false)); header (title/category + Inteira/PiP +
 *    state badge), programme bar (live) / seek bar (VOD) and the circular
 *    labelled button row are the only controls, so nothing duplicates,
 *    rotates or overlaps. Tapping the picture toggles the OSD, it
 *    auto-hides, and tapping the picture closes any floating panel.
 *  - Video keeps its real aspect (Inteira = FIT, no cut); Preencher = ZOOM
 *    is an explicit user choice. No invented metadata: programme, quality,
 *    audio and subtitle options come from the list/stream itself.
 *  - The AO VIVO/CINEMA badge never flickers: buffering is a separate
 *    loading chip with hysteresis (see NativeParity.loadingVisible).
 *  - Zapping keeps the current channel playing while the next one is
 *    authorized, keeps the last frame on reset, coalesces rapid zaps to
 *    the latest target and reuses a fresh authorized URL for the previous
 *    channel, so there is no premature detach or needless rebuffer.
 *  - PiP shows video only (OSD hidden before entering, real aspect ratio,
 *    source-rect hint); leaving PiP restores landscape + OSD, and closing
 *    the PiP window finishes the activity instead of leaving a broken
 *    window floating over the catalogue header.
 */
public final class NativePlayerActivity extends Activity {
    private static final long CHECKPOINT_MS = 15000L;
    private static final long OSD_TIMEOUT_MS = 4500L;
    private static final long AUTHORIZED_URL_TTL_MS = 90000L;
    // In-process debug instrumentation only. No Intent or network input can
    // enable local fixture playback, and release always enforces HTTPS.
    private static volatile boolean previewFixture;
    private static volatile String previewFixtureName="wv-player-fixture.mp4";
    static void installTestMedia(boolean enabled) {
        if(!BuildConfig.DEBUG)throw new SecurityException("Instrumentação restrita a debug");
        previewFixtureName="wv-player-fixture.mp4";previewFixture=enabled;
    }
    static void installTestMediaFile(String name){
        if(!BuildConfig.DEBUG||name==null||!name.matches("wv-tracks-[A-Za-z0-9_.-]+"))throw new SecurityException("Instrumentação restrita a debug");
        previewFixtureName=name;previewFixture=true;
    }
    private String fixtureMedia;
    private static volatile DataSource.Factory previewLiveTestSource,previewVodTestSource;
    static void installTestVodSource(DataSource.Factory factory){if(!BuildConfig.DEBUG)throw new SecurityException("Instrumentação restrita");previewVodTestSource=factory;}
    static void installTestLiveSource(DataSource.Factory factory){if(!BuildConfig.DEBUG)throw new SecurityException("Instrumentação restrita");previewLiveTestSource=factory;}
    private boolean vodRetryUsed,vodReloading,vodRejected;
    private long vodRetryNotBefore;
    private String vodTerminalDetail="";private int vodTerminalHttp;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private FrameLayout stage;private GestureDetector playerGestures;
    private PlayerView view;
    private final NativeSubtitleDataSource.Store authorizedSubtitles=new NativeSubtitleDataSource.Store();
    private LinearLayout playerHeader,errorCard,osdBar,guidePanel,loadingChip;
    private View panelScrim,audioBox,subtitleBox,combinedTracksBox,previousBox,qualityBox;
    private static final int TRACKS_COMBINED=-100, TRACKS_VARIANT_CONFIRM=-102, TRACKS_QUALITY=-103, TRACKS_LIVE_ZOOM=-104;
    private FrameLayout trackPanel;
    private Tracks trackPanelSnapshot;
    private androidx.media3.common.TrackSelectionParameters trackParamsSnapshot;
    private AudioSubtitleDialog audioSubtitleDialog;
    private Button trackCloseButton;
    private boolean trackInitialFocusPending;
    private MediaItem trackPanelMedia;
    private int trackPanelState,trackPanelGeneration,trackGestureEpoch;
    private boolean trackTouchSettling,trackRefreshDeferred;
    private InlineVariantLookup trackInlineDeferred;
    private int trackPanelType=TRACKS_COMBINED;
    private View trackReturnFocus;
    private final java.util.ArrayList<Button> trackFocusRows=new java.util.ArrayList<>();
    private final java.util.HashMap<View,Integer> trackAccessibility=new java.util.HashMap<>();
    private View episodesBox,nextBox,relatedBox,seekHint;
    private LinearLayout episodeActionPanel;
    private Button skipOpeningButton,nextEpisodeButton;
    private JSONObject nextEpisodeCandidate;
    private boolean manualOpeningUsed;
    private TextView playerState,programTitle,programNext,titleView,categoryView;
    private TextView errorDetail,timeNow,timeEnd,playCaption,favoriteCaption;
    private TextView clockTimeView,clockDateView,seekHintText;
    private Button retryButton,vodAlternativesButton,fillButton,playButton,favoriteButton,speedButton,guideButton;
    private final List<TextView> aspectCaptions=new ArrayList<>();
    private final List<Button> aspectButtons=new ArrayList<>();
    private ProgressBar programBar;
    private SeekBar seekBar;
    private ExoPlayer player;
    private DefaultTrackSelector trackSelector;
    private NativeLiveSession.Holder liveHolder;
    private NativePlayerPresence playerPresence;
    private final Map<Integer,JSONObject> selectedLiveSources=new HashMap<>();
    private QualitySwitch qualitySwitch;
    private android.app.Dialog liveQualityWindow;
    private long qualitySerial;
    private static final class QualitySwitch {
        final NativeLiveSession.Holder holder;final int index,generation;
        final JSONObject previous,candidate;
        final String previousOutput,engine,label,mediaId;
        String candidateUrl,candidateOutput;boolean rollback;
        QualitySwitch(NativeLiveSession.Holder holder,int index,int generation,JSONObject previous,JSONObject candidate,
                      String previousOutput,String engine,String label,String mediaId){
            this.holder=holder;this.index=index;this.generation=generation;this.previous=previous;this.candidate=candidate;
            this.previousOutput=previousOutput;this.engine=engine;this.label=label;this.mediaId=mediaId;
        }
    }
    private boolean qualityCurrent(QualitySwitch q){return q!=null&&qualitySwitch==q&&q.holder==liveHolder&&!q.holder.revoked&&q.index==q.holder.index&&q.generation==zapGeneration&&!isFinishing();}
    private void completeQuality(QualitySwitch q){
        if(!qualityCurrent(q)||q.candidateUrl==null)return;
        qualitySwitch=null;
        if(q.rollback){Toast.makeText(this,"Transmissão anterior retomada.",Toast.LENGTH_SHORT).show();return;}
        selectedLiveSources.put(q.index,q.candidate);cacheAuthorized(q.index,q.candidateUrl);
        android.util.Log.i("WhoVisionPlayback","stage=quality state=committed");
        Toast.makeText(this,"Fonte selecionada · "+q.label,Toast.LENGTH_SHORT).show();
    }
    private final Map<String,JSONArray> liveQualityCache=new HashMap<>();
    private JSONObject liveSource(int index,JSONObject fallback){JSONObject source=selectedLiveSources.get(index);return source==null?NativeLiveGroups.source(fallback):source;}
    private final ExecutorService io=Executors.newSingleThreadExecutor();private final ExecutorService guideWork=Executors.newFixedThreadPool(2);private java.util.concurrent.Future<?> guideTask;private int guideEpoch,guideCategoryIndex,guideIndexedCount=-1;private View guideClose;private JSONArray guideCategories=new JSONArray(),guideRows=new JSONArray();private android.widget.ListView guideList;private TextView guideTitle,guideCount;private NativeImages guideImages;
    private boolean fillScreen,osdVisible=true,wasInPip,pipEntering,favorite,favoriteBusy;
    private boolean adoptedPreview;
    private int presentationFrames;
    private NativeAlternateLiveEngine zoomAppliedEngine;
    private boolean zoomAppliedFill;
    private float zoomAppliedScale;
    private int zapGeneration,previousIndex=-1;
    private final Map<Integer,long[]> authorizedAt=new HashMap<>();
    private final Map<Integer,String> authorizedUrl=new HashMap<>();
    private long programStart,programEnd,bufferingSince,loadingShownSince;
    private NativePlaybackPrefs preferences;private long openingStarted;private boolean openingShown,marathonHandled;
    private final NativePlaybackTelemetry telemetry=new NativePlaybackTelemetry();
    private NativeRecoveryPolicy recovery;private String liveOutput="auto",activeLiveFormat="auto",activeEngine="exo",media3Buffer="normal",activeBuffer="normal";
    private boolean recovering;private int engineEpoch;private long liveAttemptStarted;
    private String liveTerminalDetail="";private boolean liveRejected;private long liveRetryNotBefore;
    private NativeAlternateLiveEngine alternate;private NativeAlternateLiveEngine.Snapshot alternateState;
    private boolean altClosing;private final java.util.ArrayList<Runnable> altCloseWaiters=new java.util.ArrayList<>();
    private ResultReceiver progressReceiver;
    private long saved, lastDuration, lastSeekAt, lastSentAt, lastSentPosition = -1, lastSentDuration;
    private int interceptedDpadKey = KeyEvent.KEYCODE_UNKNOWN;
    private boolean resumePlay = true, failed, live, tv, validSource, foreground, scrubbing, initializedOnce;
    // H2: velocidade VOD, episódios da série (cache da lista real),
    // troca de episódio/relacionado e acúmulo do duplo toque.
    private float playbackSpeed = 1f;
    private List<JSONObject> episodesCache;
    private boolean episodesLoading, episodesFailed;
    private String panelKind = "";
    // Réplica: temporada aberta no overlay (-2 = ainda não escolhida) e
    // aba/dados reais da Programação Hoje/Amanhã do canal atual.
    private int selectedSeason = -2;
    private int programDayOffset;
    private java.util.TreeMap<Integer,List<JSONObject>> programByDay;
    private boolean programLoading, programFailed;
    private int episodeGeneration;
    private int episodesRequest;
    private boolean episodeSwitchPending;
    private boolean progressSwitching,hasSwitchedVod;
    private long variantTicket;
    private JSONObject variantMenuAnchor,variantMenuPrevious,variantMenuCandidate;
    private NativeLiveSession.Holder variantMenuHolder;
    private int variantMenuGeneration;
    private NativeVodVariantSwitch.Resume variantRecommendation;
    private VariantChange variantChange;
    private boolean variantRestoreOnResume;
    private boolean variantPending(){return variantChange!=null&&variantChange.tx.pending();}
    private static final class VariantChange {
        final NativeLiveSession.Holder holder;
        final JSONObject previous, candidate;
        final NativeVodVariantSwitch tx;
        final DefaultTrackSelector.Parameters oldTracks;
        final boolean oldWasPlayable;
        String candidateUrl,rollbackUrl;
        NativeApi.LiveGrant candidateGrant,rollbackGrant;
        VariantChange(NativeLiveSession.Holder h,JSONObject p,JSONObject c,NativeVodVariantSwitch t,DefaultTrackSelector.Parameters tracks,boolean playable){
            holder=h;previous=p;candidate=c;tx=t;oldTracks=tracks;oldWasPlayable=playable;
        }
        String mediaId(){return "wv-variant:"+tx.ticket+
            (tx.phase()==NativeVodVariantSwitch.Phase.ROLLBACK_PREPARING?"-rollback":"-candidate");}
    }

    private long progressSequence;
    private long lastDoubleTapAt;
    private int doubleTapSide, doubleTapCount;
    private final Runnable hideSeekHint=new Runnable(){public void run(){
        if(seekHint!=null)seekHint.setVisibility(View.GONE);}};

    private final Runnable hideOsd=new Runnable(){public void run(){
        if(guidePanel!=null&&guidePanel.getVisibility()==View.VISIBLE)return;
        if(trackPanel!=null)return;
        if(episodeActionPanel!=null&&episodeActionPanel.hasFocus())return;
        if(player!=null&&!playingRequested()&&!failed)return; // paused: keep controls
        setOsdVisible(false);
    }};
    private final Runnable loadingTick=new Runnable(){public void run(){
        updateLoadingChip();handler.postDelayed(this,200);}};
    private final Runnable osdTick=new Runnable(){public void run(){
        updateClockCapsule();refreshOsdClock();handler.postDelayed(this,500);}};
    private final Runnable programTick=new Runnable(){public void run(){
        if(programBar!=null&&programEnd>programStart&&programStart>0)
            programBar.setProgress((int)Math.round(
                NativeParity.epgProgress(programStart,programEnd,System.currentTimeMillis()/1000)*1000));
        handler.postDelayed(this,30000);}};
    private final Runnable checkpoint = new Runnable() {
        @Override public void run() {
            boolean pip=pipPresenting();
            if ((!foreground&&!pip) || player == null) return;
            if(liveHolder!=null&&liveHolder.revoked){if(playerPresence!=null)playerPresence.stop();finish();return;}
            if (player.isPlaying()) publishProgress();
            if(live&&actuallyPlaying()&&telemetry.playingMs(SystemClock.elapsedRealtime())>=10000&&liveHolder!=null&&liveHolder.current()!=null){
                preferences.recordLiveOutcome(measuredDownloadBps(SystemClock.elapsedRealtime()),telemetry.stalls(),telemetry.openingMs());
                if(telemetry.stalls()==0)preferences.rememberLive(liveHolder.session.playlist,liveHolder.current().optString("media_format",""),activeEngine,"auto".equals(liveOutput)?"auto":activeLiveFormat);
            }
            observePlayerPresence();
            handler.postDelayed(this, CHECKPOINT_MS);
        }
    };

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        String raw = getIntent().getStringExtra("url");
        if(BuildConfig.DEBUG&&previewFixture){
            java.io.File file=new java.io.File(getCacheDir(),previewFixtureName);
            if(file.isFile())fixtureMedia=Uri.fromFile(file).toString();
        }
        validSource = fixtureMedia!=null||NativeMediaPolicy.https(raw);
        if (!validSource) {
            Toast.makeText(this, "Transmissão segura indisponível", Toast.LENGTH_LONG).show();
            finish();
            return;
        }
        live = getIntent().getBooleanExtra("live", false);
        liveHolder=NativeLiveSession.get();
        if(liveHolder!=null){if(liveHolder.revoked){finish();return;}liveHolder.activePlayer=true;}
        hasSwitchedVod=state!=null&&state.getBoolean("switched_vod",false);
        manualOpeningUsed=state!=null&&state.getBoolean("manual_opening_used",false);
        if(!live&&hasSwitchedVod&&liveHolder==null){
            // Cannot recreate a switched episode from the original Intent's
            // receiver alone. Its last authorized checkpoint is preserved.
            finish();return;
        }
        if(live&&liveHolder!=null){guideImages=new NativeImages(this);guideImages.scope(liveHolder.session.token+"|"+liveHolder.session.code+"|"+liveHolder.session.playlist);}
        preferences=new NativePlaybackPrefs(this,liveHolder==null?"preview":liveHolder.session.code,liveHolder==null?"principal":liveHolder.profile);
        fillScreen=live&&preferences.cover();
        tv = isTv();
        if(liveHolder!=null)playerPresence=NativePlayerPresence.create(liveHolder.api,liveHolder.session,tv,BuildConfig.VERSION_NAME,liveHolder.profile);
        // Horizontal IMEDIATO: force landscape before the first frame even
        // when the phone rotation is locked in portrait (sensorLandscape
        // alone could stay vertical). Once landscape, allow both sides.
        forceLandscape();
        saved = live ? 0 : Math.max(0L, getIntent().getLongExtra("resume_ms", 0L));
        if (state != null) {
            saved = live ? 0 : Math.max(0L, state.getLong("position", saved));
            lastDuration = Math.max(0L, state.getLong("duration", 0L));
            progressSequence=Math.max(0L,state.getLong("progress_sequence",0L));
            resumePlay = state.getBoolean("resume_play", true);
            fillScreen = state.getBoolean("fill_screen", false);
            playbackSpeed = NativeLiveSession.nearestSpeed(
                state.getFloat("playback_speed", 1f));
        }
        progressReceiver = getIntent().getParcelableExtra("progress_receiver");
        if(liveHolder!=null&&raw!=null)cacheAuthorized(liveHolder.index,raw);
        view = new PlayerView(this);
        view.setBackgroundColor(Color.BLACK);
        // Single OSD: Media3 controller OFF. The premium header/bar below
        // are the only controls (no duplicated/rotated Media3 controls).
        view.setUseController(false);
        view.setFocusable(true);
        view.setFocusableInTouchMode(tv);
        view.setShowBuffering(PlayerView.SHOW_BUFFERING_NEVER);
        // Keep the last frame while a zap/reload resets the surface instead
        // of detaching to a black letterbox.
        view.setKeepContentOnPlayerReset(true);
        view.setResizeMode(fillScreen?AspectRatioFrameLayout.RESIZE_MODE_ZOOM
            :AspectRatioFrameLayout.RESIZE_MODE_FIT);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setContentView(buildPremiumPlayer());
        if(live&&stage!=null)stage.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob)->{if(r-l!=or-ol||b-t!=ob-ot)applyLiveZoom();});
        applyLiveZoom();installTouchGestures();
        hideBars();
        refreshHeader();
        refreshProgram();
        refreshFavorite();
        refreshVodButtons();
        // Prefetch real da lista: overlay de episódios abre instantâneo e
        // o botão Próximo só aparece quando há próximo episódio de verdade.
        if(!live)loadEpisodes();
        handler.postDelayed(programTick,30000);
        handler.post(loadingTick);
        handler.post(osdTick);
        showOsd();
        relaxOrientationDelayed();
    }

    private void relaxOrientationDelayed(){
        if(tv)return;
        handler.postDelayed(()->{
            if(!isFinishing()&&getResources().getConfiguration().orientation
                    ==Configuration.ORIENTATION_LANDSCAPE
                    &&!(Build.VERSION.SDK_INT>=26&&isInPictureInPictureMode()))
                setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
        },1200);
    }
    private void forceLandscape(){
        if(getRequestedOrientation()!=ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE)
            setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE);
    }

    private ScrollView hiddenScroll(){ScrollView v=new ScrollView(this);v.setVerticalScrollBarEnabled(false);v.setHorizontalScrollBarEnabled(false);return v;}
    private HorizontalScrollView hiddenRail(){HorizontalScrollView v=new HorizontalScrollView(this);v.setHorizontalScrollBarEnabled(false);v.setVerticalScrollBarEnabled(false);return v;}
    private int dp(float n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private int landscapeWidthDp(){
        android.content.res.Configuration c=getResources().getConfiguration();
        return Math.max(c.screenWidthDp,c.screenHeightDp);}
    private GradientDrawable shape(int color,int radius,int border){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(radius));if(border!=0)d.setStroke(dp(2),border);return d;}
    private StateListDrawable controlBackground(boolean primary){
        StateListDrawable d=new StateListDrawable();
        d.addState(new int[]{android.R.attr.state_focused},shape(0xff5839a3,32,Color.WHITE));
        d.addState(new int[]{android.R.attr.state_pressed},shape(0xff704ac9,32,0xffd9c6ff));
        d.addState(new int[]{},shape(primary?0xff7951df:0xcc241f38,32,primary?0xffae89f8:0));
        return d;
    }
    private StateListDrawable circleBackground(){return circleBackground(false);}
    private StateListDrawable circleBackground(boolean primary){
        StateListDrawable d=new StateListDrawable();
        GradientDrawable focused=new GradientDrawable();focused.setShape(GradientDrawable.OVAL);
        focused.setColor(0xff5839a3);focused.setStroke(dp(3),Color.WHITE);
        GradientDrawable pressed=new GradientDrawable();pressed.setShape(GradientDrawable.OVAL);
        pressed.setColor(0xff704ac9);pressed.setStroke(dp(2),0xffd9c6ff);
        GradientDrawable normal=new GradientDrawable();normal.setShape(GradientDrawable.OVAL);
        normal.setColor(primary?0xff7644d7:0xcc241f38);normal.setStroke(dp(1),0xffae89f8);
        d.addState(new int[]{android.R.attr.state_focused},focused);
        d.addState(new int[]{android.R.attr.state_pressed},pressed);
        d.addState(new int[]{},normal);
        return d;
    }
    private TextView label(String text,int size,int color,boolean bold){
        TextView v=new TextView(this);v.setText(text);v.setTextSize(size);v.setTextColor(color);v.setTextIsSelectable(false);
        if(bold)v.setTypeface(Typeface.DEFAULT,Typeface.BOLD);return v;
    }
    private Button action(String title,boolean primary,Runnable run){
        Button button=new Button(this);button.setText(title);button.setTextColor(Color.WHITE);button.setAllCaps(false);button.setTextSize(tv?17:14);
        button.setMinimumHeight(dp(48));button.setMinHeight(dp(48));button.setPadding(dp(18),dp(8),dp(18),dp(8));
        button.setBackground(controlBackground(primary));button.setFocusable(true);
        button.setOnClickListener(v->{run.run();pokeOsd();});return button;
    }

    private FrameLayout buildPremiumPlayer(){
        stage=new FrameLayout(this);stage.setBackgroundColor(Color.BLACK);
        stage.addView(view,new FrameLayout.LayoutParams(-1,-1));
        // ---- Header: Voltar · título/categoria · Inteira · PiP · badge ----
        playerHeader=new LinearLayout(this);playerHeader.setOrientation(LinearLayout.VERTICAL);
        playerHeader.setPadding(dp(live?(tv?22:12):(tv?28:18)),dp(live?(tv?12:8):(tv?16:10)),dp(live?(tv?22:12):(tv?28:18)),dp(live?(tv?12:8):(tv?18:10)));
        playerHeader.setBackground(new GradientDrawable(
            GradientDrawable.Orientation.TOP_BOTTOM,new int[]{0xf0080710,0xb00b0711,0x000b0711}));
        LinearLayout top=new LinearLayout(this);top.setGravity(Gravity.CENTER_VERTICAL);
        // Mobile: só ícone (sem botão textual); TV mantém o rótulo p/ D-pad.
        Button back=action(tv?"‹  Voltar":"‹",false,()->{publishProgress();finish();});
        back.setContentDescription("Voltar ao catálogo");
        if(!tv)back.setTextSize(24);
        top.addView(back,new LinearLayout.LayoutParams(tv?-2:dp(52),dp(48)));
        LinearLayout titleBox=new LinearLayout(this);titleBox.setOrientation(LinearLayout.VERTICAL);
        titleBox.setPadding(dp(16),0,dp(10),0);
        String name=getIntent().getStringExtra("title");
        titleView=label(name==null||name.trim().isEmpty()?(live?"Canal ao vivo":"Reprodução"):name,
            tv?25:19,Color.WHITE,true);
        titleView.setMaxLines(1);titleView.setEllipsize(TextUtils.TruncateAt.END);
        titleBox.addView(titleView);
        String category=getIntent().getStringExtra("category");
        categoryView=label(category==null?"":category,tv?14:12,0xffcfcae5,false);
        categoryView.setMaxLines(1);categoryView.setEllipsize(TextUtils.TruncateAt.END);
        titleBox.addView(categoryView);
        top.addView(titleBox,new LinearLayout.LayoutParams(0,-2,1));
        // Marca WhoVision roxa (referência MaxPro), em fluxo: só onde
        // não aperta o título; nunca sobrepõe vídeo nem botão.
        if(NativeReplicaPlayer.showBrand(tv,landscapeWidthDp())&&(!live||tv||landscapeWidthDp()>=800)){
            TextView brand=label("WhoVision",tv?17:15,0xffcdafff,true);
            brand.setPadding(dp(12),dp(8),dp(12),dp(8));
            brand.setBackground(shape(0xcc2a1a4d,16,0xff7951df));
            brand.setContentDescription("WhoVision");
            LinearLayout.LayoutParams brandParams=
                new LinearLayout.LayoutParams(-2,-2);
            brandParams.rightMargin=dp(8);
            top.addView(brand,brandParams);
        }
        fillButton=circularTop("⛶",aspectLabel(),this::toggleFill);
        if(live)applyLiveIcon(fillButton,"zoom",48);
        aspectButtons.add(fillButton);
        top.addView(topPill(fillButton),new LinearLayout.LayoutParams(dp(live?58:64),-2));
        if(pipSupported()){
            Button pip=circularTop("▣","PiP",this::enterPip);
            if(live)applyLiveIcon(pip,"pip",48);
            top.addView(topPill(pip),new LinearLayout.LayoutParams(dp(live?58:64),-2));
        }
        // Badge is a constant state label; buffering never rewrites it.
        playerState=label(live?"● AO VIVO":"CINEMA",tv?13:11,Color.WHITE,true);
        playerState.setPadding(dp(11),dp(7),dp(11),dp(7));
        playerState.setBackground(shape(live?0xffa21d3b:0xff36235c,14,0));
        top.addView(playerState,new LinearLayout.LayoutParams(-2,-2));
        // Cápsula relógio + data (identidade roxa), atualizada no tick
        // do OSD; some junto com o OSD, sem cobrir o vídeo.
        LinearLayout clockCapsule=new LinearLayout(this);
        clockCapsule.setOrientation(LinearLayout.VERTICAL);
        clockCapsule.setGravity(Gravity.CENTER);
        clockCapsule.setPadding(dp(12),dp(5),dp(12),dp(5));
        clockCapsule.setBackground(shape(0xcc241f38,16,0xffae89f8));
        clockTimeView=label("",tv?17:15,Color.WHITE,true);
        clockTimeView.setGravity(Gravity.CENTER);
        clockDateView=label("",tv?11:10,0xffcdafff,false);
        clockDateView.setGravity(Gravity.CENTER);
        clockDateView.setMaxLines(1);
        clockCapsule.addView(clockTimeView);
        if(NativeFrenteC.showClockDate(tv,landscapeWidthDp()))
            clockCapsule.addView(clockDateView);
        LinearLayout.LayoutParams clockParams=new LinearLayout.LayoutParams(-2,-2);
        clockParams.leftMargin=dp(8);
        if(!live||NativeLivePresentation.showClock(tv,landscapeWidthDp()))top.addView(clockCapsule,clockParams);
        updateClockCapsule();
        playerHeader.addView(top);
        stage.addView(playerHeader,new FrameLayout.LayoutParams(-1,-2,Gravity.TOP));
        buildOsd(stage);
        buildLoadingChip(stage);
        // ---- Error card (real stage/cause, retry re-authorizes) ----
        errorCard=new LinearLayout(this);errorCard.setOrientation(LinearLayout.VERTICAL);
        errorCard.setGravity(Gravity.CENTER);
        errorCard.setPadding(dp(22),dp(20),dp(22),dp(20));
        errorCard.setBackground(shape(0xf2191428,18,0xff5a467a));
        TextView headline=label("Transmissão indisponível",tv?22:18,Color.WHITE,true);
        headline.setGravity(Gravity.CENTER);errorCard.addView(headline);
        errorDetail=label("Não foi possível abrir esta fonte.",tv?16:14,0xffcfcae5,false);
        errorDetail.setGravity(Gravity.CENTER);errorDetail.setPadding(0,dp(8),0,dp(12));
        errorCard.addView(errorDetail,new LinearLayout.LayoutParams(-1,-2));
        retryButton=action("Tentar novamente",true,this::reload);
        errorCard.addView(retryButton,new LinearLayout.LayoutParams(-1,dp(48)));
        if(!live){
            vodAlternativesButton=action("Ver outras fontes",false,()->trackDialog(TRACKS_QUALITY));vodAlternativesButton.setContentDescription("Ver outras fontes");
            LinearLayout.LayoutParams alternativeParams=new LinearLayout.LayoutParams(-1,dp(48));alternativeParams.topMargin=dp(8);
            errorCard.addView(vodAlternativesButton,alternativeParams);vodAlternativesButton.setVisibility(View.GONE);
        }
        Button goBack=action("Voltar ao catálogo",false,()->{publishProgress();finish();});
        LinearLayout.LayoutParams backParams=new LinearLayout.LayoutParams(-1,dp(48));
        backParams.topMargin=dp(8);errorCard.addView(goBack,backParams);
        int width=Math.max(dp(240),Math.min(dp(tv?560:440),
            getResources().getDisplayMetrics().widthPixels-dp(44)));
        stage.addView(errorCard,new FrameLayout.LayoutParams(width,-2,Gravity.CENTER));
        errorCard.setVisibility(View.GONE);
        return stage;
    }

    private View topPill(Button button){
        LinearLayout box=new LinearLayout(this);box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.addView(button,new LinearLayout.LayoutParams(dp(live?48:52),dp(live?48:52)));
        TextView caption=label(button.getContentDescription()==null?""
            :button.getContentDescription().toString(),11,Color.WHITE,true);
        caption.setGravity(Gravity.CENTER);
        if(aspectButtons.contains(button))aspectCaptions.add(caption);
        box.addView(caption);
        return box;
    }
    private Button circularTop(String symbol,String description,Runnable run){
        Button b=new Button(this);b.setText(symbol);b.setTextColor(Color.WHITE);
        b.setTextSize(20);b.setAllCaps(false);b.setBackground(circleBackground());
        b.setFocusable(true);b.setContentDescription(description);
        b.setOnClickListener(v->{run.run();pokeOsd();});return b;
    }
    private StateListDrawable liveControlBackground(){
        StateListDrawable d=new StateListDrawable();d.addState(new int[]{android.R.attr.state_focused},shape(0xff6744b8,14,Color.WHITE));
        d.addState(new int[]{android.R.attr.state_pressed},shape(0xff6744b8,14,0xffd9c6ff));d.addState(new int[]{},shape(0xdb20192e,14,0xff65518a));return d;
    }
    private void applyLiveIcon(Button b,String kind,int size){
        int inset=Math.max(0,(dp(size)-dp(tv?25:23))/2);
        android.graphics.drawable.LayerDrawable layer=new android.graphics.drawable.LayerDrawable(new android.graphics.drawable.Drawable[]{liveControlBackground(),new NativeWebIcon(kind,Color.WHITE)});
        layer.setLayerInset(1,inset,inset,inset,inset);b.setText("");b.setPadding(0,0,0,0);b.setBackground(layer);
    }
    private String liveControlIcon(String text){
        switch(text){case "Guia":return "guide";case "Favoritar":return "heart";case "Programação":return "program";case "Áudio":return "audio";case "Legenda":return "subtitle";case "Qualidade":return "settings";case "Recarregar":return "reload";case "Diagnóstico":return "info";default:return "";}
    }
    private View circular(String symbol,String text,Runnable run){
        return circular(symbol,text,run,null);
    }
    private View circular(String symbol,String text,Runnable run,Button[] buttonOut){
        LinearLayout box=new LinearLayout(this);box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        Button b=new Button(this);b.setText(symbol);b.setTextColor(Color.WHITE);
        b.setTextSize(tv?22:19);b.setAllCaps(false);b.setBackground(circleBackground());
        b.setFocusable(true);b.setContentDescription(text);
        b.setOnClickListener(v->{run.run();pokeOsd();});
        if(buttonOut!=null)buttonOut[0]=b;
        int circle=dp(live?NativeLivePresentation.circleDp(tv):NativeFrenteC.osdCircleDp(tv));
        if(live){String icon=liveControlIcon(text);if(!icon.isEmpty())applyLiveIcon(b,icon,NativeLivePresentation.circleDp(tv));}
        box.addView(b,new LinearLayout.LayoutParams(circle,circle));
        TextView caption=label(text,tv?11:10,Color.WHITE,true);caption.setGravity(Gravity.CENTER);
        caption.setMaxLines(1);caption.setEllipsize(TextUtils.TruncateAt.END);
        if("Zoom".equals(text))caption.setText(aspectLabel());
        if("Pausar".equals(text)||"Continuar".equals(text))playCaption=caption;
        if("Favoritar".equals(text))favoriteCaption=caption;
        if("Zoom".equals(text)||"Inteira".equals(text)||"Preencher".equals(text))aspectCaptions.add(caption);
        box.addView(caption);
        box.setLayoutParams(new LinearLayout.LayoutParams(
            dp(live?NativeLivePresentation.cellDp(tv):NativeFrenteC.osdCellWidthDp(tv)),-2));
        return box;
    }
    /** Draw real monochrome transport glyphs; platform emoji fonts cannot
     * introduce coloured boxes/tiny playback symbols on TV or phones. */
    private View circularIcon(String kind,String caption,Runnable run,Button[] output,boolean primary){
        Button[] holder=new Button[1];
        View control=circular("",caption,run,holder);
        applyCircleIcon(holder[0],kind,primary);
        if(output!=null)output[0]=holder[0];
        return control;
    }
    private void applyCircleIcon(Button button,String kind,boolean primary){
        int circle=dp(NativeFrenteC.osdCircleDp(tv));
        int inset=Math.max(0,(circle-dp(primary?28:25))/2);
        android.graphics.drawable.LayerDrawable layer=new android.graphics.drawable.LayerDrawable(
            new android.graphics.drawable.Drawable[]{circleBackground(primary),new NativeWebIcon(kind,Color.WHITE)});
        layer.setLayerInset(1,inset,inset,inset,inset);
        button.setPadding(0,0,0,0);button.setBackground(layer);
    }

    private String aspectLabel(){if(live&&preferences!=null){String mode=preferences.liveAspectMode();if("auto".equals(mode))return "Auto";if("manual".equals(mode))return "Zoom "+preferences.liveZoom()+"%";return "cover".equals(mode)?"Preencher":"Inteira";}return fillScreen?"Preencher":"Inteira";}

    private void buildOsd(FrameLayout stage){
        osdBar=new LinearLayout(this);osdBar.setOrientation(LinearLayout.VERTICAL);
        osdBar.setPadding(dp(live?(tv?22:12):(tv?28:16)),dp(live?8:12),dp(live?(tv?22:12):(tv?28:16)),dp(live?(tv?12:8):(tv?18:12)));
        osdBar.setBackground(new GradientDrawable(GradientDrawable.Orientation.BOTTOM_TOP,
            new int[]{0xf0080710,0xb00b0711,0x000b0711}));
        if(live){
            programTitle=label("Consultando programação…",tv?17:14,Color.WHITE,true);
            programTitle.setMaxLines(1);programTitle.setEllipsize(TextUtils.TruncateAt.END);
            osdBar.addView(programTitle);
            programNext=label("",tv?14:12,0xffcfcae5,false);
            programNext.setMaxLines(1);programNext.setEllipsize(TextUtils.TruncateAt.END);
            osdBar.addView(programNext);
            programBar=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);
            programBar.setMax(1000);programBar.setProgress(0);
            programBar.setProgressTintList(android.content.res.ColorStateList.valueOf(0xffa77bf8));
            LinearLayout.LayoutParams bp=new LinearLayout.LayoutParams(-1,dp(5));
            bp.topMargin=dp(4);bp.bottomMargin=dp(6);osdBar.addView(programBar,bp);
            programBar.setVisibility(View.GONE);programNext.setVisibility(View.GONE);
        }else{
            LinearLayout seekRow=new LinearLayout(this);
            seekRow.setGravity(Gravity.CENTER_VERTICAL);
            timeNow=label("0:00",tv?14:12,Color.WHITE,true);
            timeEnd=label("0:00",tv?14:12,0xffcfcae5,false);
            seekBar=new SeekBar(this);seekBar.setMax(1000);seekBar.setProgress(0);
            seekBar.setFocusable(true);seekBar.setContentDescription("Posição do vídeo");
            seekBar.setProgressTintList(android.content.res.ColorStateList.valueOf(0xffa77bf8));
            seekBar.setThumbTintList(android.content.res.ColorStateList.valueOf(0xffe3d2ff));
            seekBar.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
                public void onProgressChanged(SeekBar bar,int progress,boolean fromUser){
                    if(fromUser&&player!=null&&player.getDuration()>0){
                        // Tempo alvo do scrub, sem aplicar até soltar.
                        long target=player.getDuration()*progress/1000;
                        if(timeNow!=null)timeNow.setText(clock(target));
                        showSeekTarget(target,target-player.getCurrentPosition());
                    }
                }
                public void onStartTrackingTouch(SeekBar bar){scrubbing=true;handler.removeCallbacks(hideOsd);}
                public void onStopTrackingTouch(SeekBar bar){
                    scrubbing=false;
                    if(player!=null&&!variantPending()&&player.getDuration()>0
                            &&player.isCurrentMediaItemSeekable()){
                        long target=player.getDuration()*bar.getProgress()/1000;
                        player.seekTo(target);
                        showSeekTarget(target,0);
                        publishProgress();
                    }
                    pokeOsd();
                }
            });
            seekBar.setOnKeyListener((v,code,event)->{
                if(event.getAction()==KeyEvent.ACTION_DOWN
                        &&(code==KeyEvent.KEYCODE_DPAD_LEFT
                            ||code==KeyEvent.KEYCODE_DPAD_RIGHT)){
                    seek(code==KeyEvent.KEYCODE_DPAD_RIGHT,event.getRepeatCount());
                    pokeOsd();return true;
                }
                return false;
            });
            seekRow.addView(timeNow);
            LinearLayout.LayoutParams sp=new LinearLayout.LayoutParams(0,-2,1);
            sp.leftMargin=dp(10);sp.rightMargin=dp(10);seekRow.addView(seekBar,sp);
            seekRow.addView(timeEnd);
            osdBar.addView(seekRow);
        }
        // Circular labelled row, horizontally scrollable so buttons never
        // overlap on a small landscape phone; D-pad focus stays visible.
        HorizontalScrollView scroll=hiddenRail();
        scroll.setHorizontalScrollBarEnabled(false);
        LinearLayout row=new LinearLayout(this);row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER);
        // Frente C: ordem única do OSD (NativeFrenteC.osdActions).
        // Inteira/PiP ficam só no topo; embaixo, cada botão tem célula
        // própria em faixa rolável — nenhum rótulo encosta no vizinho.
        for(String osdAction:NativeFrenteC.osdActions(live,liveHolder!=null)){
            switch(osdAction){
                case "play": {
                    Button[] playOut=new Button[1];
                    row.addView(circularIcon("pause","Pausar",this::togglePlay,playOut,true));
                    playButton=playOut[0];break;}
                case "seek_back":
                    row.addView(circularIcon("rewind10",
                        NativeFrenteC.seekCaption(false,10),()->seek(false,0),null,false));
                    break;
                case "seek_forward":
                    row.addView(circularIcon("forward10",
                        NativeFrenteC.seekCaption(true,10),()->seek(true,0),null,false));
                    break;
                case "guide":
                    Button[] gOut=new Button[1];row.addView(circular("☰","Guia",this::toggleGuide,gOut));guideButton=gOut[0];
                    break;
                case "favorite": {
                    Button[] favOut=new Button[1];
                    row.addView(circular("♡","Favoritar",this::toggleFavorite,favOut));
                    favoriteButton=favOut[0];break;}
                case "program":
                    row.addView(circular("▤","Programação",this::toggleProgram));
                    break;
                case "previous":
                    previousBox=circular("↩","Anterior",this::zapPrevious);
                    previousBox.setVisibility(View.GONE);
                    row.addView(previousBox);break;
                case "channel_down":
                    row.addView(circular("‹","Canal −",()->zap(-1)));break;
                case "channel_up":
                    row.addView(circular("›","Canal +",()->zap(1)));break;
                case "episodes":
                    // Só com dado real da lista (refreshVodButtons decide).
                    episodesBox=circular("☰","Episódios",this::toggleEpisodes);
                    episodesBox.setVisibility(View.GONE);row.addView(episodesBox);
                    break;
                case "next":
                    nextBox=circular("⏭","Próximo",this::playNextEpisode);
                    nextBox.setVisibility(View.GONE);row.addView(nextBox);break;
                case "related":
                    relatedBox=circular("✦","Relacionados",this::toggleRelated);
                    relatedBox.setVisibility(View.GONE);row.addView(relatedBox);
                    break;
                case "audio":
                    audioBox=live?circular("♪","Áudio",()->trackDialog(C.TRACK_TYPE_AUDIO))
                        :circularIcon("audio","Áudio",()->trackDialog(C.TRACK_TYPE_AUDIO),null,false);
                    audioBox.setVisibility(View.GONE);row.addView(audioBox);break;
                case "subtitle":
                    subtitleBox=live?circular("CC","Legenda",()->trackDialog(C.TRACK_TYPE_TEXT))
                        :circularIcon("subtitle","Legendas",()->trackDialog(C.TRACK_TYPE_TEXT),null,false);
                    subtitleBox.setVisibility(live?View.GONE:View.VISIBLE);row.addView(subtitleBox);
                    break;
                case "tracks":
                    combinedTracksBox=circularIcon("subtitle","Áudios e legendas",()->trackDialog(TRACKS_COMBINED),null,false);
                    if(combinedTracksBox instanceof LinearLayout){
                        TextView tracksCaption=(TextView)((LinearLayout)combinedTracksBox).getChildAt(1);
                        tracksCaption.setMaxLines(2);tracksCaption.setEllipsize(null);
                        tracksCaption.setText("Áudios e\nlegendas");
                    }
                    row.addView(combinedTracksBox);break;
                case "speed": {
                    Button[] speedOut=new Button[1];
                    row.addView(circular(
                        NativeLiveSession.speedLabel(playbackSpeed),
                        "Velocidade",this::speedDialog,speedOut));
                    speedButton=speedOut[0];
                    if(speedButton!=null)speedButton.setTextSize(tv?17:14);
                    break;}
                case "quality":
                    qualityBox=circular("⚙","Qualidade",this::qualityDialog);row.addView(qualityBox);
                    break;
                case "reload":
                    row.addView(circular("↻","Recarregar",this::reload));break;
                case "diagnostic":
                    row.addView(circular("ⓘ","Diagnóstico",
                        this::diagnosticDialog));break;
                default:break;
            }
        }
        scroll.setFillViewport(true);scroll.addView(row,new HorizontalScrollView.LayoutParams(-2,-2));
        osdBar.addView(scroll,new LinearLayout.LayoutParams(-1,-2));
        stage.addView(osdBar,new FrameLayout.LayoutParams(-1,-2,Gravity.BOTTOM));
        buildEpisodeActions();
        // Scrim: tapping the playing screen closes any floating panel,
        // same pattern as the live button. Only present while a panel is open.
        panelScrim=new View(this);panelScrim.setVisibility(View.GONE);
        panelScrim.setOnClickListener(v->closePanels());
        stage.addView(panelScrim,new FrameLayout.LayoutParams(-1,-1));
        guidePanel=new LinearLayout(this);guidePanel.setOrientation(LinearLayout.VERTICAL);
        guidePanel.setBackground(shape(0xf2191428,18,0xff5a467a));
        guidePanel.setPadding(dp(14),dp(12),dp(14),dp(12));
        guidePanel.setVisibility(View.GONE);
        int guideWidth=dp(NativeFrenteC.sidePanelWidthDp(landscapeWidthDp(),tv));
        FrameLayout.LayoutParams gp=new FrameLayout.LayoutParams(guideWidth,-1,Gravity.END);
        gp.topMargin=dp(tv?96:82);gp.bottomMargin=dp(10);gp.rightMargin=dp(10);
        stage.addView(guidePanel,gp);
        Button closeGuide=action("‹",false,this::closePanels);closeGuide.setContentDescription("Fechar guia de canais");closeGuide.setVisibility(View.GONE);guideClose=closeGuide;
        FrameLayout.LayoutParams gc=new FrameLayout.LayoutParams(dp(48),dp(48),Gravity.TOP|Gravity.START);gc.leftMargin=dp(12);gc.topMargin=dp(10);stage.addView(closeGuide,gc);
        // Cápsula do tempo alvo do seek (scrub/duplo toque/D-pad): mostra
        // para onde vai antes/durante o salto, some sozinha.
        LinearLayout hint=new LinearLayout(this);
        hint.setOrientation(LinearLayout.HORIZONTAL);
        hint.setGravity(Gravity.CENTER_VERTICAL);
        hint.setPadding(dp(18),dp(10),dp(18),dp(10));
        hint.setBackground(shape(0xcc241f38,24,0xffae89f8));
        seekHintText=label("",tv?20:17,Color.WHITE,true);
        hint.addView(seekHintText);
        hint.setVisibility(View.GONE);
        seekHint=hint;
        FrameLayout.LayoutParams hp=new FrameLayout.LayoutParams(-2,-2,
            Gravity.CENTER_HORIZONTAL|Gravity.BOTTOM);
        hp.bottomMargin=dp(tv?150:126);
        stage.addView(hint,hp);
    }
    /** Contextual series controls, separate from the bottom transport row. */
    private void buildEpisodeActions(){
        if(live)return;
        episodeActionPanel=new LinearLayout(this);
        episodeActionPanel.setOrientation(LinearLayout.VERTICAL);
        episodeActionPanel.setGravity(Gravity.END);
        skipOpeningButton=action("Pular abertura",false,this::skipOpening);
        skipOpeningButton.setContentDescription("Pular abertura");
        skipOpeningButton.setVisibility(View.GONE);
        skipOpeningButton.setOnLongClickListener(v->{
            NativeEpisodeActions.Opening opening=currentOpening();
            if(opening==null||opening.exact)return false;
            chooseManualOpeningDuration();return true;
        });
        nextEpisodeButton=action("Próximo episódio  ›",true,this::playNextEpisode);
        nextEpisodeButton.setContentDescription("Próximo episódio");
        nextEpisodeButton.setVisibility(View.GONE);
        episodeActionPanel.addView(skipOpeningButton,new LinearLayout.LayoutParams(-2,-2));
        LinearLayout.LayoutParams nextParams=new LinearLayout.LayoutParams(-2,-2);
        nextParams.topMargin=dp(8);episodeActionPanel.addView(nextEpisodeButton,nextParams);
        episodeActionPanel.setVisibility(View.GONE);
        // Side invitation above the transport bar, with a stable position
        // while OSD visibility changes; never cover its controls.
        FrameLayout.LayoutParams panel=new FrameLayout.LayoutParams(-2,-2,Gravity.END|Gravity.BOTTOM);
        panel.rightMargin=dp(tv?32:18);panel.bottomMargin=dp(tv?150:126);
        stage.addView(episodeActionPanel,panel);
    }
    private NativeEpisodeActions.Opening currentOpening(){
        if(player==null||liveHolder==null||liveHolder.revoked||live||failed
                ||episodeSwitchPending||progressSwitching||vodReloading
                ||player.getPlaybackState()!=Player.STATE_READY)return null;
        JSONObject current=liveHolder.current();
        return NativeEpisodeActions.opening(current,player.getCurrentPosition(),
            player.getDuration(),player.isCurrentMediaItemSeekable(),preferences.skipOpeningSeconds(),manualOpeningUsed);
    }
    private void refreshEpisodeActions(){
        if(episodeActionPanel==null)return;
        boolean pip=pipPresenting();
        boolean available=foreground&&!pip&&!live&&!failed&&!vodReloading&&!episodeSwitchPending&&!progressSwitching&&!variantPending()
            &&player!=null&&(player.getPlaybackState()==Player.STATE_READY||player.getPlaybackState()==Player.STATE_ENDED)&&liveHolder!=null&&!liveHolder.revoked
            &&(guidePanel==null||guidePanel.getVisibility()!=View.VISIBLE);
        if(!available){episodeActionPanel.setVisibility(View.GONE);return;}
        NativeEpisodeActions.Opening opening=currentOpening();
        boolean next=NativeEpisodeActions.nextVisible(liveHolder.current(),nextEpisodeCandidate!=null
            &&(!nextEpisodeCandidate.optBoolean("adult")||liveHolder.session.parentalUnlocked()),
            player.getCurrentPosition(),player.getDuration(),player.getPlaybackState()==Player.STATE_ENDED);
        if(opening!=null&&!opening.label.equals(skipOpeningButton.getText().toString())){
            skipOpeningButton.setText(opening.label);
            skipOpeningButton.setContentDescription(opening.label+(opening.exact?"":" · avanço manual; mantenha pressionado para mudar duração"));
        }
        // Do not repeatedly request focus while the viewer watches; D-pad UP
        // can reach these contextual actions directly once they are visible.
        boolean losingFocus=(!next&&nextEpisodeButton.hasFocus())||(opening==null&&skipOpeningButton.hasFocus());
        skipOpeningButton.setVisibility(opening==null?View.GONE:View.VISIBLE);
        nextEpisodeButton.setVisibility(next?View.VISIBLE:View.GONE);
        episodeActionPanel.setVisibility(opening==null&&!next?View.GONE:View.VISIBLE);
        if(losingFocus&&tv){
            if(osdVisible&&playButton!=null)playButton.requestFocus();
            else if(view!=null)view.requestFocus();
        }
    }
    private void skipOpening(){
        if(variantPending())return;
        NativeEpisodeActions.Opening opening=currentOpening();
        if(opening==null)return;
        long delta=opening.target-player.getCurrentPosition();
        // Consume a manual invitation before invoking the seek, even if
        // Media3 updates its current position asynchronously. Exact markers
        // may still be offered again after a deliberate seek into the intro.
        if(!opening.exact)manualOpeningUsed=true;
        player.seekTo(opening.target);
        showSeekTarget(opening.target,delta);
        refreshOsdClock();
        publishProgress();
    }
    private void chooseManualOpeningDuration(){
        int[] options=NativeEpisodeActions.MANUAL_SECONDS;
        String[] labels=new String[options.length];
        int checked=0;
        for(int i=0;i<options.length;i++){
            labels[i]="Avançar "+options[i]+" segundos";
            if(options[i]==preferences.skipOpeningSeconds())checked=i;
        }
        new AlertDialog.Builder(this).setTitle("Escolha o avanço manual")
            .setSingleChoiceItems(labels,checked,(dialog,which)->{
                preferences.setSkipOpeningSeconds(options[which]);
                dialog.dismiss();refreshEpisodeActions();
            }).setNegativeButton("Cancelar",null).show();
    }
    private void showSeekHint(String text){
        if(pipPresenting())return;
        if(seekHint==null||seekHintText==null)return;
        seekHintText.setText(text);
        seekHint.setVisibility(View.VISIBLE);
        handler.removeCallbacks(hideSeekHint);
        handler.postDelayed(hideSeekHint,900);
    }
    private void showSeekTarget(long targetMs,long deltaMs){
        String delta=deltaMs==0?"":(deltaMs>0?"  +":"  −")
            +clock(Math.abs(deltaMs));
        showSeekHint((deltaMs<0?"⏪ ":"⏩ ")+clock(targetMs)+delta);
    }
    private void buildLoadingChip(FrameLayout stage){
        loadingChip=new LinearLayout(this);loadingChip.setOrientation(LinearLayout.HORIZONTAL);
        loadingChip.setGravity(Gravity.CENTER_VERTICAL);
        loadingChip.setPadding(dp(16),dp(10),dp(16),dp(10));
        loadingChip.setBackground(shape(0xcc191428,24,0xff5a467a));
        ProgressBar spinner=new ProgressBar(this);
        loadingChip.addView(spinner,new LinearLayout.LayoutParams(dp(26),dp(26)));
        TextView text=label("CARREGANDO",tv?14:12,Color.WHITE,true);
        text.setPadding(dp(10),0,0,0);loadingChip.addView(text);
        loadingChip.setVisibility(View.GONE);
        stage.addView(loadingChip,new FrameLayout.LayoutParams(-2,-2,Gravity.CENTER));
    }
    private void updateLoadingChip(){
        if(loadingChip==null)return;
        boolean buffering=!failed&&(recovering||(alternate!=null&&alternateState!=null
            ?alternateState.state==NativeAlternateLiveEngine.State.BUFFERING||alternateState.state==NativeAlternateLiveEngine.State.CONNECTING
            :player!=null&&player.getPlaybackState()==Player.STATE_BUFFERING));
        long now=SystemClock.elapsedRealtime();
        if(buffering&&bufferingSince==0)bufferingSince=now;
        if(!buffering)bufferingSince=0;
        boolean shown=loadingChip.getVisibility()==View.VISIBLE;
        boolean show=NativeParity.loadingVisible(buffering,
            bufferingSince==0?0:now-bufferingSince,shown,
            loadingShownSince==0?0:now-loadingShownSince);
        if(show&&!shown)loadingShownSince=now;
        if(!show)loadingShownSince=0;
        loadingChip.setVisibility(show&&!pipPresenting()?View.VISIBLE:View.GONE);
        if(live&&(foreground||pipPresenting())&&buffering&&!recovering&&bufferingSince>0&&now-bufferingSince>=("fast".equals(activeBuffer)?12000:20000)&&fixtureMedia==null)recoverLive(NativeRecoveryPolicy.Fault.WATCHDOG,0,true);
    }

    // ---- OSD visibility: tap toggles, auto-hide, panels close on tap ----
    private void setOsdVisible(boolean visible){
        if(pipPresenting())visible=false;
        osdVisible=visible;
        int shown=visible?View.VISIBLE:View.GONE;
        if(playerHeader!=null)playerHeader.setVisibility("guia".equals(panelKind)?View.GONE:shown);
        if(osdBar!=null&&(guidePanel==null
                ||guidePanel.getVisibility()!=View.VISIBLE))
            osdBar.setVisibility(shown);
        if(!visible&&getCurrentFocus()!=null)getCurrentFocus().clearFocus();
        if(visible){updateClockCapsule();refreshOsdClock();}
        else refreshEpisodeActions();
    }
    private void showOsd(){setOsdVisible(true);pokeOsd();}
    private void pokeOsd(){
        handler.removeCallbacks(hideOsd);
        if(osdVisible)handler.postDelayed(hideOsd,OSD_TIMEOUT_MS);
    }
    private void installTouchGestures(){
        playerGestures=new GestureDetector(this,
            new GestureDetector.SimpleOnGestureListener(){
                @Override public boolean onDown(MotionEvent e){return true;}
                @Override public boolean onSingleTapConfirmed(MotionEvent e){
                    if(guidePanel!=null&&guidePanel.getVisibility()==View.VISIBLE){
                        closePanels();return true;
                    }
                    if(osdVisible){handler.removeCallbacks(hideOsd);setOsdVisible(false);}
                    else showOsd();
                    return true;
                }
                @Override public boolean onDoubleTap(MotionEvent e){
                    if(live||player==null)return true;
                    int width=Math.max(1,view.getWidth());
                    if(e.getX()<width*0.38f)doubleTapSeek(false);
                    else if(e.getX()>width*0.62f)doubleTapSeek(true);
                    else{doubleTapCount=0;togglePlay();}
                    showOsd();return true;
                }
            });
        view.setOnTouchListener((v,event)->playerGestures.onTouchEvent(event));
    }
    private void updateClockCapsule(){
        if(clockTimeView==null||clockDateView==null)return;
        long now=System.currentTimeMillis();
        String time=NativeLiveSession.clockTime(now);
        if(!time.equals(clockTimeView.getText().toString()))
            clockTimeView.setText(time);
        String date=NativeLiveSession.clockDate(now);
        if(!date.equals(clockDateView.getText().toString()))
            clockDateView.setText(date);
        clockTimeView.setContentDescription("Agora são "+time+", "+date);
    }
    private void refreshOsdClock(){
        if(player==null)return;
        boolean playing=playingRequested();
        if(playCaption!=null)playCaption.setText(playing?"Pausar":"Continuar");
        if(playButton!=null){
            String caption=playing?"Pausar":"Continuar";
            if(!caption.contentEquals(playButton.getContentDescription())){
                playButton.setContentDescription(caption);
                applyCircleIcon(playButton,playing?"pause":"play",true);
            }
        }
        if(!live&&seekBar!=null&&!scrubbing){
            long duration=player.getDuration(),position=player.getCurrentPosition();
            if(duration>0){
                seekBar.setProgress((int)Math.min(1000,position*1000/duration));
                if(timeNow!=null)timeNow.setText(clock(position));
                if(timeEnd!=null)timeEnd.setText(clock(duration));
            }
        }
        refreshEpisodeActions();
    }
    private static String clock(long ms){
        long total=Math.max(0,ms/1000),h=total/3600,m=(total%3600)/60,s=total%60;
        return h>0?String.format(Locale.ROOT,"%d:%02d:%02d",h,m,s)
            :String.format(Locale.ROOT,"%d:%02d",m,s);
    }

    /**
     * Topo do OSD único: título + episódio/categoria reais do item que
     * está tocando (holder), sem duplicar o título na linha de baixo.
     */
    private void refreshHeader(){
        JSONObject item=liveHolder==null?null:liveHolder.current();
        String name=item==null?"":item.optString("name",
            item.optString("title","")).trim();
        if(live&&item!=null)name=NativeLiveGroups.name(item);
        if(name.isEmpty()){
            String extra=getIntent().getStringExtra("title");
            name=extra==null||extra.trim().isEmpty()
                ?(live?"Canal ao vivo":"Reprodução"):extra.trim();
        }
        if(titleView!=null)titleView.setText(name);
        String category=item==null?"":item.optString("category_name",
            item.optString("series_title",item.optString("group",""))).trim();
        if(category.isEmpty()){
            String extra=getIntent().getStringExtra("category");
            category=extra==null?"":extra.trim();
        }
        int season=item==null?-1:NativeLiveSession.seasonOf(item);
        int episode=item==null?-1:NativeLiveSession.episodeOf(item);
        String subtitle=NativeReplicaPlayer.headerSubtitle(
            name,category,season,episode);
        if(categoryView!=null){
            categoryView.setText(subtitle);
            categoryView.setVisibility(
                subtitle.isEmpty()?View.GONE:View.VISIBLE);
        }
    }
    private boolean pipPresenting(){return pipEntering||(Build.VERSION.SDK_INT>=26&&isInPictureInPictureMode());}
    private boolean pipSupported(){
        return Build.VERSION.SDK_INT>=26&&getPackageManager()
            .hasSystemFeature(android.content.pm.PackageManager.FEATURE_PICTURE_IN_PICTURE);
    }
    private PictureInPictureParams pipParams(){
        int w=16,h=9;
        if(alternate!=null&&alternateState!=null&&alternateState.width>0&&alternateState.height>0){w=alternateState.width;h=alternateState.height;}
        else if(player!=null){VideoSize size=player.getVideoSize();if(size.width>0&&size.height>0){w=Math.max(1,Math.round(size.width*size.pixelWidthHeightRatio));h=size.height;}}
        double ratio=NativeParity.pipAspect(w,h);
        PictureInPictureParams.Builder builder=new PictureInPictureParams.Builder().setAspectRatio(new Rational((int)Math.round(ratio*1000),1000));
        Rect hint=new Rect(),bounds=new Rect();View visible=alternate==null?(view==null?null:view.getVideoSurfaceView()):alternate.view();
        if(visible!=null&&visible.getGlobalVisibleRect(hint)&&stage!=null&&stage.getGlobalVisibleRect(bounds)&&hint.intersect(bounds))builder.setSourceRectHint(hint);
        if(Build.VERSION.SDK_INT>=31){builder.setAutoEnterEnabled(false);builder.setSeamlessResizeEnabled(true);}return builder.build();
    }
    private void hidePipChrome(){
        closeTrackPanel(false);closePanels();handler.removeCallbacks(hideOsd);setOsdVisible(false);
        if(loadingChip!=null)loadingChip.setVisibility(View.GONE);if(seekHint!=null)seekHint.setVisibility(View.GONE);
        if(episodeActionPanel!=null)episodeActionPanel.setVisibility(View.GONE);if(errorCard!=null)errorCard.setVisibility(View.GONE);
    }
    private void enterPip(){
        if(!pipSupported()){Toast.makeText(this,"Janela flutuante não disponível neste aparelho",Toast.LENGTH_SHORT).show();return;}
        if(player==null||pipPresenting())return;pipEntering=true;hidePipChrome();applyLiveZoom();
        try{if(!enterPictureInPictureMode(pipParams()))throw new IllegalStateException("PiP indisponível");}
        catch(Exception e){pipEntering=false;applyLiveZoom();if(failed&&errorCard!=null)errorCard.setVisibility(View.VISIBLE);showOsd();Toast.makeText(this,"Não foi possível abrir a janela flutuante",Toast.LENGTH_SHORT).show();}
    }
    @Override public void onPictureInPictureModeChanged(boolean inPip,Configuration config){
        super.onPictureInPictureModeChanged(inPip,config);pipEntering=false;
        if(inPip){wasInPip=true;hidePipChrome();applyLiveZoom();handler.removeCallbacks(checkpoint);handler.postDelayed(checkpoint,CHECKPOINT_MS);observePlayerPresence();}
        else{applyLiveZoom();if(isFinishing()||!foreground)return;forceLandscape();hideBars();if(failed&&errorCard!=null)errorCard.setVisibility(View.VISIBLE);showOsd();
            if(tv){if(playButton!=null)playButton.requestFocus();else if(guideButton!=null)guideButton.requestFocus();}}
    }
    private void applyLiveZoom(){
        if(!live||view==null||preferences==null)return;String mode=preferences.liveAspectMode();boolean pip=pipPresenting();
        int w=0,h=0;float pixel=1f;if(alternate!=null&&alternateState!=null){w=alternateState.width;h=alternateState.height;}
        else if(player!=null){VideoSize size=player.getVideoSize();w=size.width;h=size.height;pixel=size.pixelWidthHeightRatio;}
        int aw=stage==null?view.getWidth():stage.getWidth(),ah=stage==null?view.getHeight():stage.getHeight();
        fillScreen=NativeLivePresentation.cover(mode,pip,w,h,pixel,aw,ah);float zoom=NativeLivePresentation.scale(mode,preferences.liveZoom(),pip);
        view.setScaleX(zoom);view.setScaleY(zoom);view.setResizeMode(fillScreen?AspectRatioFrameLayout.RESIZE_MODE_ZOOM:AspectRatioFrameLayout.RESIZE_MODE_FIT);
        if(alternate!=null){if(alternate!=zoomAppliedEngine||zoomAppliedFill!=fillScreen||zoomAppliedScale!=zoom){
            alternate.setFill(fillScreen);alternate.view().setScaleX(zoom);alternate.view().setScaleY(zoom);zoomAppliedEngine=alternate;zoomAppliedFill=fillScreen;zoomAppliedScale=zoom;}
        }else zoomAppliedEngine=null;
        for(TextView caption:aspectCaptions)caption.setText(aspectLabel());for(Button button:aspectButtons)button.setContentDescription("Zoom do ao vivo · "+aspectLabel());
    }
    private void toggleFill(){
        if(live){trackDialog(TRACKS_LIVE_ZOOM);return;}
        fillScreen=!fillScreen;view.setResizeMode(fillScreen?AspectRatioFrameLayout.RESIZE_MODE_ZOOM:AspectRatioFrameLayout.RESIZE_MODE_FIT);
        for(TextView caption:aspectCaptions)caption.setText(aspectLabel());for(Button button:aspectButtons)button.setContentDescription(aspectLabel());showOsd();
    }
    private Button addLiveZoomSection(LinearLayout rows){
        rows.addView(label("Enquadramento sem deformar a imagem.",tv?15:13,0xffcfcae5,false));String selected=preferences.liveAspectMode();int current=preferences.liveZoom();Button preferred=null;
        String[] modes={"auto","contain","cover","manual","manual","manual","manual"};int[] zoom={100,100,100,110,120,130,150};
        String[] labels={"Automático (recomendado)","Imagem inteira · 100%","Preencher tela","Zoom 110%","Zoom 120%","Zoom 130%","Zoom 150%"};
        for(int i=0;i<modes.length;i++){String mode=modes[i];int value=zoom[i];boolean active=mode.equals(selected)&&(!"manual".equals(mode)||value==current);
            Button button=inlineVariantButton(labels[i],"Zoom: "+labels[i],active,()->{preferences.setLiveAspect(mode,value);applyLiveZoom();closeTrackPanel(true);showOsd();});
            rows.addView(button,new LinearLayout.LayoutParams(-1,-2));if(active)preferred=button;}
        return preferred;
    }
    /** Título do painel + fechar ✕ na mesma linha, sem sobrepor a lista. */
    private View panelHeader(String title){
        LinearLayout header=new LinearLayout(this);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.CENTER_VERTICAL);
        TextView label=label(title,tv?20:17,Color.WHITE,true);
        label.setMaxLines(1);label.setEllipsize(TextUtils.TruncateAt.END);
        header.addView(label,new LinearLayout.LayoutParams(0,-2,1));
        Button close=circularTop("✕","Fechar painel",this::closePanels);
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(dp(48),dp(48));
        lp.leftMargin=dp(10);header.addView(close,lp);
        LinearLayout.LayoutParams hp=new LinearLayout.LayoutParams(-1,-2);
        hp.bottomMargin=dp(10);header.setLayoutParams(hp);
        return header;
    }
    private void closePanels(){
        if("guia".equals(panelKind)){guideEpoch++;if(guideTask!=null){guideTask.cancel(true);guideTask=null;}}panelKind="";
        if(guidePanel!=null){guidePanel.setVisibility(View.GONE);FrameLayout.LayoutParams gp=(FrameLayout.LayoutParams)guidePanel.getLayoutParams();gp.topMargin=dp(tv?96:82);gp.bottomMargin=dp(10);guidePanel.setLayoutParams(gp);}
        if(guideClose!=null)guideClose.setVisibility(View.GONE);
        if(playerHeader!=null)playerHeader.setVisibility(osdVisible?View.VISIBLE:View.GONE);
        if(panelScrim!=null)panelScrim.setVisibility(View.GONE);
        if(osdBar!=null&&osdVisible)osdBar.setVisibility(View.VISIBLE);
        refreshEpisodeActions();pokeOsd();
    }
    private JSONArray availableGuideCategories(){
        JSONArray all=new JSONArray().put(NativeApi.json("id","","name","Todos","count",-1));
        if(liveHolder!=null)for(int n=0;n<liveHolder.categories.length();n++){JSONObject c=liveHolder.categories.optJSONObject(n);if(c!=null&&!NativeApi.categoryId(c).isEmpty()&&(liveHolder.session.parentalUnlocked()||!c.optBoolean("adult")))all.put(c);}
        return all;
    }
    private int chooseInitialGuideCategory(){
        if(liveHolder==null)return 0;
        for(int i=0;i<guideCategories.length();i++){JSONObject c=guideCategories.optJSONObject(i);if(c!=null&&NativeApi.categoryId(c).equals(liveHolder.category)&&c.optString("cat_key").equals(liveHolder.catKey))return i;}
        return 0;
    }
    private void toggleGuide(){
        if(guidePanel==null||liveHolder==null)return;
        if(guidePanel.getVisibility()==View.VISIBLE){closePanels();return;}
        panelKind="guia";guideCategories=availableGuideCategories();guideCategoryIndex=chooseInitialGuideCategory();guidePanel.removeAllViews();
        LinearLayout header=new LinearLayout(this);header.setOrientation(LinearLayout.HORIZONTAL);header.setGravity(Gravity.CENTER_VERTICAL);
        Button left=action("◀",false,()->cycleGuideCategory(-1));left.setContentDescription("Categoria anterior");
        header.addView(left,new LinearLayout.LayoutParams(dp(44),dp(44)));
        LinearLayout text=new LinearLayout(this);text.setOrientation(LinearLayout.VERTICAL);text.setPadding(dp(8),0,dp(5),0);
        guideTitle=label("Todos",tv?20:16,Color.WHITE,true);guideTitle.setSingleLine(true);guideTitle.setEllipsize(TextUtils.TruncateAt.END);text.addView(guideTitle);
        guideCount=label("",12,0xffc8b4e9,false);text.addView(guideCount);header.addView(text,new LinearLayout.LayoutParams(0,-2,1));
        Button right=action("▶",false,()->cycleGuideCategory(1));right.setContentDescription("Próxima categoria");header.addView(right,new LinearLayout.LayoutParams(dp(44),dp(44)));
        Button cats=action("Categorias",false,this::guideCategoryDialog);cats.setPadding(dp(8),0,dp(8),0);
        LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(-2,dp(44));cp.leftMargin=dp(5);header.addView(cats,cp);guidePanel.addView(header);
        View gap=new View(this);guidePanel.addView(gap,new LinearLayout.LayoutParams(1,dp(8)));
        guideList=new android.widget.ListView(this);guideList.setVerticalScrollBarEnabled(false);guideList.setDivider(null);guideList.setDividerHeight(dp(6));guideList.setSelector(shape(0x00000000,10,Color.WHITE));guideList.setDrawSelectorOnTop(tv);
        guideList.setAdapter(new android.widget.BaseAdapter(){
            public int getCount(){return guideRows.length();}
            public Object getItem(int n){return guideRows.optJSONObject(n);}
            public long getItemId(int n){return n;}
            public View getView(int n,View old,android.view.ViewGroup parent){
                JSONObject channel=guideRows.optJSONObject(n);boolean watching=NativeLiveGroups.sameStation(channel,liveHolder.current());
                LinearLayout row=new LinearLayout(NativePlayerActivity.this);row.setOrientation(LinearLayout.HORIZONTAL);row.setGravity(Gravity.CENTER_VERTICAL);row.setBackground(shape(watching?0xff34204f:0xe61d1928,10,watching?0xffab75f6:0xff40324f));row.setPadding(dp(8),dp(7),dp(8),dp(7));row.setMinimumHeight(dp(56));
                TextView number=label(String.format(Locale.ROOT,"%02d",n+1),14,0xffc9aaf2,false);number.setGravity(Gravity.CENTER);row.addView(number,new LinearLayout.LayoutParams(dp(31),-2));
                android.widget.ImageView logo=new android.widget.ImageView(NativePlayerActivity.this);logo.setScaleType(android.widget.ImageView.ScaleType.FIT_CENTER);logo.setBackground(shape(0xff241b33,7,0));row.addView(logo,new LinearLayout.LayoutParams(dp(44),dp(35)));
                if(channel!=null&&guideImages!=null){java.util.ArrayList<String> urls=new java.util.ArrayList<>();for(String field:new String[]{"logo","thumb","snapshot_logo","poster_url"})urls.add(channel.optString(field));guideImages.showCandidates(logo,urls,NativeArtwork.Role.LOGO,null,null,liveHolder.session.revision+"|"+channel.optString("kind")+"|"+channel.optString("category")+"|"+channel.optString("seq",channel.optString("id"))+"|poster");}
                TextView name=label(NativeLiveGroups.name(channel),tv?16:14,Color.WHITE,watching);name.setMaxLines(2);name.setEllipsize(TextUtils.TruncateAt.END);LinearLayout.LayoutParams np=new LinearLayout.LayoutParams(0,-2,1);np.leftMargin=dp(8);row.addView(name,np);
                if(watching){TextView badge=label("ASSISTINDO",10,0xffe2c2ff,true);badge.setPadding(dp(4),dp(2),dp(4),dp(2));row.addView(badge);}
                row.setContentDescription(NativeLiveGroups.name(channel)+(watching?" · assistindo":""));return row;
            }
        });
        guideList.setOnItemClickListener((parent,row,n,id)->selectGuideChannel(n));
        guidePanel.addView(guideList,new LinearLayout.LayoutParams(-1,0,1));
        panelScrim.setVisibility(View.VISIBLE);guidePanel.setVisibility(View.VISIBLE);if(osdBar!=null)osdBar.setVisibility(View.GONE);if(playerHeader!=null)playerHeader.setVisibility(View.GONE);if(guideClose!=null)guideClose.setVisibility(View.VISIBLE);handler.removeCallbacks(hideOsd);
        FrameLayout.LayoutParams gp=(FrameLayout.LayoutParams)guidePanel.getLayoutParams();gp.topMargin=dp(4);gp.bottomMargin=dp(4);guidePanel.setLayoutParams(gp);
        JSONArray snapshot=new JSONArray();for(int n=0;n<liveHolder.channels.length();n++)snapshot.put(liveHolder.channels.optJSONObject(n));
        guideRows=snapshot;guideIndexedCount=-1;updateGuideTitle(true);notifyGuide();
        if(tv)guideList.requestFocus();
        // A holder can contain only the first views loaded before fullscreen.
        // Always fetch the selected station index from the first cursor.
        if(guideCategories.length()==1){final NativeLiveSession.Holder h=liveHolder;guideWork.submit(()->{try{JSONArray result=h.api.liveCategories(h.session);handler.post(()->{if(liveHolder==h&&"guia".equals(panelKind)){h.categories=result;guideCategories=availableGuideCategories();openGuideCategory(chooseInitialGuideCategory(),true);}});}catch(Exception ignored){handler.post(()->{if(liveHolder==h&&"guia".equals(panelKind))openGuideCategory(0,true);});}});}
        else openGuideCategory(guideCategoryIndex,true);
    }
    private void notifyGuide(){if(guideList!=null&&guideList.getAdapter() instanceof android.widget.BaseAdapter)((android.widget.BaseAdapter)guideList.getAdapter()).notifyDataSetChanged();}
    private void updateGuideTitle(boolean loading){if(guideTitle==null)return;JSONObject c=guideCategories.optJSONObject(guideCategoryIndex);guideTitle.setText(c==null?"Todos":NativeApi.categoryName(c));int count=NativeLiveGroups.displayCount(guideIndexedCount,guideRows.length(),!loading);guideCount.setText(count>=0?String.format(java.util.Locale.forLanguageTag("pt-BR"),"%,d",count)+" canais":"Carregando canais…");}
    private void cycleGuideCategory(int direction){if(guideCategories.length()>1)openGuideCategory((guideCategoryIndex+direction+guideCategories.length())%guideCategories.length());}
    private void guideCategoryDialog(){
        if(guideCategories.length()==0)return;
        String[] names=new String[guideCategories.length()];for(int n=0;n<names.length;n++)names[n]=NativeApi.categoryName(guideCategories.optJSONObject(n));
        new AlertDialog.Builder(this).setTitle("Categorias do Ao vivo").setSingleChoiceItems(names,guideCategoryIndex,(dialog,n)->{dialog.dismiss();openGuideCategory(n);}).setNegativeButton("Voltar",null).show();
    }
    private void openGuideCategory(int selected){openGuideCategory(selected,false);}
    private void openGuideCategory(int selected,boolean keepSnapshot){
        if(liveHolder==null||!"guia".equals(panelKind)||selected<0||selected>=guideCategories.length())return;
        guideCategoryIndex=selected;final int epoch=++guideEpoch;if(guideTask!=null)guideTask.cancel(true);
        final JSONObject cat=guideCategories.optJSONObject(selected);final String id=NativeApi.categoryId(cat),key=cat.optString("cat_key");final NativeLiveSession.Holder h=liveHolder;
        final NativeLiveGroups groups=new NativeLiveGroups();guideIndexedCount=-1;if(!keepSnapshot)guideRows=groups.items;updateGuideTitle(true);notifyGuide();
        guideTask=guideWork.submit(()->{int cursor=0;java.util.HashSet<Integer> visited=new java.util.HashSet<>();
            while(!Thread.currentThread().isInterrupted()&&visited.add(cursor)){
                try{JSONObject page=h.api.live(h.session,id,key,cursor,"provider");final JSONArray rows=NativeApi.family(NativeApi.array(page,"items"),h.session.parentalUnlocked());final int indexed=NativeLiveGroups.indexedCount(page);final boolean first=cursor==0;Object next=page.opt("next");final boolean complete=!(next instanceof Number)||visited.contains(next instanceof Number?((Number)next).intValue():-1);
                    handler.post(()->{if(epoch!=guideEpoch||liveHolder!=h||!"guia".equals(panelKind))return;groups.add(rows);guideRows=groups.items;if(indexed>=0)guideIndexedCount=indexed;notifyGuide();updateGuideTitle(!complete);if(first&&guideList!=null)for(int n=0;n<guideRows.length();n++)if(NativeLiveGroups.sameStation(guideRows.optJSONObject(n),h.current())){guideList.setSelection(n);break;}});
                    if(complete)return;cursor=((Number)next).intValue();
                }catch(Exception error){handler.post(()->{if(epoch==guideEpoch&&"guia".equals(panelKind)&&guideCount!=null)guideCount.setText(error instanceof NativeApi.ApiError&&((NativeApi.ApiError)error).revisionConflict()?"Lista atualizada · volte à tela de canais":"Toque em Categorias para tentar novamente");});return;}
            }
        });
    }
    private void selectGuideChannel(int n){
        JSONObject item=guideRows.optJSONObject(n);if(item==null||liveHolder==null||player==null||liveThrottled())return;
        if(NativeLiveGroups.sameStation(item,liveHolder.current())){closePanels();return;}
        final NativeLiveSession.Holder h=liveHolder;final JSONObject cat=guideCategories.optJSONObject(guideCategoryIndex);
        if(qualitySwitch!=null){Toast.makeText(this,"Aguarde a troca atual.",Toast.LENGTH_SHORT).show();return;}
        final JSONArray selectedRows=guideRows;final int generation=++zapGeneration;final JSONObject source=NativeLiveGroups.source(item);
        closePanels();
        io.submit(()->{try{NativeApi.LiveGrant grant=h.api.authorizeInitial(h.session,source,liveOutput);String url=grant.url;handler.post(()->{
            if(generation!=zapGeneration||liveHolder!=h||player==null||isFinishing()||h.revoked)return;
            liveOutput=grant.output;if(grant.originalFallback)Toast.makeText(this,"Usando o formato original deste canal.",Toast.LENGTH_SHORT).show();h.channels=selectedRows;h.category=cat==null?"":NativeApi.categoryId(cat);h.catKey=cat==null?"":cat.optString("cat_key");h.categoryName=cat==null?"Todos":NativeApi.categoryName(cat);
            authorizedUrl.clear();authorizedAt.clear();selectedLiveSources.clear();h.index=n;applyZap(h,n,item,url,generation);previousIndex=-1;
        });}catch(Exception e){handler.post(()->{if(generation==zapGeneration&&!isFinishing())Toast.makeText(this,"Canal indisponível; a transmissão atual foi preservada.",Toast.LENGTH_LONG).show();});}});
    }

    // ---- H2: episódios/próximo/relacionados/velocidade (VOD) ----
    // Episódios vêm de api.episodes(session, seriesRef) e a troca usa
    // api.authorize(session, episódio), os mesmos caminhos do catálogo,
    // sem sair do player. Relacionados só existem se o payload do item
    // trouxer linhas reais; sem isso o botão nem aparece.
    private boolean episodesAvailable(){
        return !live&&liveHolder!=null&&!liveHolder.revoked
            &&NativeLiveSession.seriesRef(liveHolder.session,liveHolder.current())!=null;
    }
    private void refreshVodButtons(){
        if(episodesBox!=null)
            episodesBox.setVisibility(episodesAvailable()?View.VISIBLE:View.GONE);
        JSONObject next=episodesCache==null||!episodesAvailable()?null
            :NativeLiveSession.nextEpisode(episodesCache,liveHolder.current());
        nextEpisodeCandidate=next;
        if(nextBox!=null){
            nextBox.setVisibility(next!=null?View.VISIBLE:View.GONE);
            nextBox.setContentDescription(next==null?"Próximo episódio"
                :"Próximo episódio: "+NativeLiveSession.episodeLabel(next));
        }
        if(relatedBox!=null)
            relatedBox.setVisibility(!live&&liveHolder!=null
                &&!liveHolder.related().isEmpty()?View.VISIBLE:View.GONE);
        refreshEpisodeActions();
    }
    private void loadEpisodes(){
        if(!episodesAvailable()||episodesLoading)return;
        if(episodesCache!=null){refreshVodButtons();return;}
        final NativeLiveSession.Holder holder=liveHolder;
        final JSONObject current=holder.current();
        final JSONObject ref=NativeLiveSession.seriesRef(holder.session,current);
        final int request=++episodesRequest;
        episodesLoading=true;episodesFailed=false;
        io.submit(()->{
            try{
                JSONObject payload=holder.api.episodes(holder.session,ref);
                JSONArray rows=NativeApi.family(
                    NativeApi.array(payload,"episodes","items"),
                    holder.session.parentalUnlocked());
                List<JSONObject> episodes=
                    NativeLiveSession.sortedEpisodes(rows,current);
                handler.post(()->{
                    if(request!=episodesRequest)return;
                    episodesLoading=false;
                    if(isFinishing()||liveHolder!=holder||holder.revoked
                        ||!NativeLiveSession.sameEpisode(holder.current(),current))return;
                    episodesCache=episodes;
                    refreshVodButtons();
                    if(guidePanel!=null&&guidePanel.getVisibility()==View.VISIBLE
                            &&"episodios".equals(panelKind))
                        showEpisodesPanel();
                });
            }catch(Exception e){
                handler.post(()->{
                    if(request!=episodesRequest)return;
                    episodesLoading=false;episodesFailed=true;
                    if(isFinishing()||liveHolder!=holder||holder.revoked
                        ||!NativeLiveSession.sameEpisode(holder.current(),current))return;
                    refreshVodButtons();
                    if(guidePanel!=null&&guidePanel.getVisibility()==View.VISIBLE
                            &&"episodios".equals(panelKind))
                        showEpisodesPanel();
                });
            }
        });
    }
    private void openSidePanel(){
        panelScrim.setVisibility(View.VISIBLE);
        guidePanel.setVisibility(View.VISIBLE);
        if(osdBar!=null)osdBar.setVisibility(View.GONE);
        refreshEpisodeActions();handler.removeCallbacks(hideOsd);
    }
    private void toggleEpisodes(){
        if(guidePanel==null||!episodesAvailable())return;
        if(guidePanel.getVisibility()==View.VISIBLE){closePanels();return;}
        if(episodesCache==null)loadEpisodes();
        showEpisodesPanel();
        openSidePanel();
    }
    private void showEpisodesPanel(){
        if(guidePanel==null||liveHolder==null)return;
        panelKind="episodios";
        guidePanel.removeAllViews();
        JSONObject current=liveHolder.current();
        if(selectedSeason==-2)
            selectedSeason=NativeReplicaPlayer.defaultSeason(
                episodesCache,current);
        guidePanel.addView(panelHeader(selectedSeason>=0
            ?"Episódios · Temporada "+selectedSeason:"Episódios"));
        // Seletor de temporada (só temporadas reais da lista), sem sair
        // do player: chip focável p/ D-pad e tocável no mobile.
        List<Integer> seasons=NativeReplicaPlayer.seasonsOf(episodesCache);
        if(seasons.size()>1){
            HorizontalScrollView chipsScroll=hiddenRail();
            chipsScroll.setHorizontalScrollBarEnabled(false);
            LinearLayout chips=new LinearLayout(this);
            chips.setOrientation(LinearLayout.HORIZONTAL);
            for(int seasonOption:seasons){
                final int option=seasonOption;
                int count=NativeReplicaPlayer.episodesOfSeason(
                    episodesCache,option).size();
                Button chip=action(NativeReplicaPlayer.seasonChipLabel(
                    option,count),option==selectedSeason,()->{
                    selectedSeason=option;showEpisodesPanel();});
                chip.setContentDescription("Temporada "+option);
                LinearLayout.LayoutParams chipParams=
                    new LinearLayout.LayoutParams(-2,dp(44));
                chipParams.rightMargin=dp(8);
                chips.addView(chip,chipParams);
            }
            chipsScroll.addView(chips);
            LinearLayout.LayoutParams scrollParams=
                new LinearLayout.LayoutParams(-1,-2);
            scrollParams.bottomMargin=dp(10);
            guidePanel.addView(chipsScroll,scrollParams);
        }
        if(episodesCache==null){
            TextView state=label(episodesFailed
                ?"Etapa: episódios. Não foi possível consultar a lista agora."
                :"Consultando episódios da lista…",tv?15:13,0xffcfcae5,false);
            state.setPadding(0,dp(10),0,dp(10));
            guidePanel.addView(state);
            if(episodesFailed)
                guidePanel.addView(action("Tentar novamente",true,()->{
                    episodesFailed=false;showEpisodesPanel();loadEpisodes();}),
                    new LinearLayout.LayoutParams(-1,dp(48)));
        }else{
            List<JSONObject> rows=NativeReplicaPlayer
                .episodesOfSeason(episodesCache,selectedSeason);
            if(rows.isEmpty()){
                TextView state=label(selectedSeason>=0
                    ?"A lista não disponibilizou episódios da temporada "
                        +selectedSeason+"."
                    :"A lista não disponibilizou episódios desta temporada.",
                    tv?15:13,0xffcfcae5,false);
                state.setPadding(0,dp(10),0,dp(10));
                guidePanel.addView(state);
            }else{
                ScrollView scroll=hiddenScroll();
                LinearLayout list=new LinearLayout(this);
                list.setOrientation(LinearLayout.VERTICAL);
                scroll.addView(list);
                guidePanel.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
                View currentRow=null;
                for(JSONObject episode:rows){
                    boolean watching=NativeLiveSession.sameEpisode(episode,current);
                    View row=episodeRow(episode,watching,()->{
                        if(watching){closePanels();return;}
                        closePanels();switchToItem(episode);
                    });
                    if(watching)currentRow=row;
                    LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);
                    lp.bottomMargin=dp(6);list.addView(row,lp);
                }
                if(tv&&currentRow!=null){
                    final View focus=currentRow;
                    handler.post(()->focus.requestFocus());
                }
            }
        }
    }
    private View episodeRow(JSONObject episode,boolean watching,Runnable run){
        LinearLayout row=new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setFocusable(true);row.setClickable(true);
        row.setFocusableInTouchMode(tv);
        row.setBackground(controlBackground(watching));
        row.setPadding(dp(12),dp(10),dp(12),dp(10));
        LinearLayout copy=new LinearLayout(this);
        copy.setOrientation(LinearLayout.VERTICAL);
        TextView name=label(NativeLiveSession.episodeLabel(episode),
            tv?16:14,Color.WHITE,watching);
        name.setMaxLines(2);name.setEllipsize(TextUtils.TruncateAt.END);
        copy.addView(name);
        String meta=episode.optString("duration",
            episode.optString("runtime","")).trim();
        String plot=episode.optString("plot",
            episode.optString("overview","")).trim();
        if(!meta.isEmpty())copy.addView(label(meta,12,0xffcfcae5,false));
        if(!plot.isEmpty()){
            TextView synopsis=label(plot,12,0xffcfcae5,false);
            synopsis.setMaxLines(2);synopsis.setEllipsize(TextUtils.TruncateAt.END);
            copy.addView(synopsis);
        }
        row.addView(copy,new LinearLayout.LayoutParams(0,-2,1));
        if(watching){
            TextView badge=label("ASSISTINDO",10,Color.WHITE,true);
            badge.setPadding(dp(7),dp(3),dp(7),dp(3));
            badge.setBackground(shape(0xffa21d3b,8,0));
            row.addView(badge);
        }else{
            row.addView(label("▶",18,0xffcdafff,true));
        }
        row.setContentDescription(NativeLiveSession.episodeLabel(episode)
            +(watching?" · assistindo":""));
        row.setOnClickListener(v->run.run());
        return row;
    }
    private void playNextEpisode(){
        if(episodeSwitchPending||!episodesAvailable())return;
        if(episodesCache==null){loadEpisodes();return;}
        JSONObject next=NativeLiveSession.nextEpisode(
            episodesCache,liveHolder.current());
        if(next==null){
            Toast.makeText(this,"Não há próximo episódio nesta lista.",
                Toast.LENGTH_SHORT).show();
            refreshVodButtons();return;
        }
        if(next.optBoolean("adult")&&!liveHolder.session.parentalUnlocked()){
            Toast.makeText(this,"Conteúdo protegido.",Toast.LENGTH_SHORT).show();
            refreshEpisodeActions();return;
        }
        switchToItem(next);
    }
    private void toggleRelated(){
        if(guidePanel==null||liveHolder==null)return;
        if(guidePanel.getVisibility()==View.VISIBLE){closePanels();return;}
        List<JSONObject> related=liveHolder.related();
        if(related.isEmpty()){refreshVodButtons();return;}
        panelKind="relacionados";
        guidePanel.removeAllViews();
        guidePanel.addView(panelHeader("Relacionados"));
        ScrollView scroll=hiddenScroll();
        LinearLayout list=new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(list);
        guidePanel.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        View firstRow=null;
        for(JSONObject item:related){
            final JSONObject target=item;
            LinearLayout row=new LinearLayout(this);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setFocusable(true);row.setClickable(true);
            row.setFocusableInTouchMode(tv);
            row.setBackground(controlBackground(false));
            row.setPadding(dp(12),dp(10),dp(12),dp(10));
            LinearLayout copy=new LinearLayout(this);
            copy.setOrientation(LinearLayout.VERTICAL);
            TextView name=label(item.optString("name",item.optString("title")),
                tv?16:14,Color.WHITE,true);
            name.setMaxLines(2);name.setEllipsize(TextUtils.TruncateAt.END);
            copy.addView(name);
            copy.addView(label("episode".equals(item.optString("kind"))
                ?"Episódio":"Filme",12,0xffcfcae5,false));
            row.addView(copy,new LinearLayout.LayoutParams(0,-2,1));
            row.addView(label("▶",18,0xffcdafff,true));
            row.setContentDescription(name.getText());
            row.setOnClickListener(v->{closePanels();switchToItem(target);});
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);
            lp.bottomMargin=dp(6);list.addView(row,lp);
            if(firstRow==null)firstRow=row;
        }
        openSidePanel();
        if(tv&&firstRow!=null){
            final View focus=firstRow;
            handler.post(()->focus.requestFocus());
        }
    }
    /**
     * Switch only after the server authorizes the actual selected episode
     * in the current session. Publish the old title before replacing it;
     * progress results identify the real playback item after the switch.
     */
    private void switchToItem(JSONObject item){
        if(liveHolder==null||liveHolder.revoked||player==null||item==null
                ||vodReloading||episodeSwitchPending||variantPending())return;
        final NativeLiveSession.Holder holder=liveHolder;
        final JSONObject previous=holder.current();
        final int generation=++episodeGeneration;
        episodeSwitchPending=true;refreshEpisodeActions();
        Toast.makeText(this,"Abrindo "+NativeLiveSession.episodeLabel(item)+"…",
            Toast.LENGTH_SHORT).show();
        io.submit(()->{
            try{
                NativeApi.LiveGrant grant=holder.api.authorizeInitial(holder.session,item,"auto");
                handler.post(()->applySwitch(holder,previous,item,grant,generation));
            }catch(Exception e){
                handler.post(()->{
                    if(generation!=episodeGeneration||isFinishing()||liveHolder!=holder)return;
                    episodeSwitchPending=false;refreshEpisodeActions();
                    Toast.makeText(this,"Etapa: troca de episódio. Não foi "
                        +"possível abrir este título; o atual continua disponível.",
                        Toast.LENGTH_LONG).show();
                });
            }
        });
    }
    private void applySwitch(NativeLiveSession.Holder holder,JSONObject previous,JSONObject item,
                             NativeApi.LiveGrant grant,int generation){
        String url=grant.url;
        if(generation!=episodeGeneration||isFinishing()||player==null
                ||liveHolder!=holder)return;
        if(holder.revoked||holder.current()!=previous||!NativeMediaPolicy.https(url)){
            episodeSwitchPending=false;refreshEpisodeActions();return;
        }
        // Publish immediately while the holder and timeline still describe
        // the previous title. Never attach its position to the next item.
        publishProgress();
        progressSwitching=true;
        if(!holder.replaceCurrent(item)){
            progressSwitching=false;episodeSwitchPending=false;refreshEpisodeActions();
            Toast.makeText(this,"Etapa: troca de episódio. Título indisponível.",
                Toast.LENGTH_LONG).show();
            return;
        }
        // Keep consumption across source variants or a replay of this same
        // confirmed episode; a genuinely different item starts fresh.
        if(!NativeVodGroups.sameWork(previous,item)&&!NativeLiveSession.sameEpisode(previous,item))manualOpeningUsed=false;
        // Suppress stale callbacks while replacing the timeline; subsequent
        // checkpoints use the new current item and independent dedup state.
        lastSentPosition=-1;lastSentDuration=0;lastSentAt=0;lastDuration=0;
        vodRetryUsed=false;vodReloading=false;vodRejected=false;vodRetryNotBefore=0;vodTerminalDetail="";vodTerminalHttp=0;
        saved=0;failed=false;openingStarted=SystemClock.elapsedRealtime();openingShown=false;marathonHandled=false;telemetry.reset(openingStarted,"ExoPlayer","VOD");
        if(errorCard!=null)errorCard.setVisibility(View.GONE);
        cacheAuthorized(holder.index,url);holder.vodGrant=grant;
        hasSwitchedVod=true;
        getIntent().putExtra("url",url).putExtra("title",item.optString("name","Reprodução"));
        if(trackSelector!=null){
            String language=preferences.vodAudioLanguage();
            trackSelector.setParameters(applyVodSubtitlePreference(trackSelector.buildUponParameters().clearOverridesOfType(C.TRACK_TYPE_AUDIO)
                .setPreferredAudioLanguage(language.isEmpty()?null:language)));
        }
        player.setMediaItem(vodMediaItem(fixtureMedia==null?url:fixtureMedia,item,null),0L);
        player.setPlaybackSpeed(playbackSpeed);
        player.prepare();
        player.setPlayWhenReady(true);
        episodeSwitchPending=false;
        refreshHeader();
        selectedSeason=-2;
        // Ignore any late episode list from a previous playback item.
        episodesRequest++;episodesLoading=false;
        boolean sameSeries=false;
        if(episodesCache!=null)
            for(JSONObject episode:episodesCache)
                if(NativeLiveSession.sameEpisode(episode,item)){sameSeries=true;break;}
        if(!sameSeries){episodesCache=null;episodesFailed=false;}
        refreshVodButtons();refreshFavorite();showOsd();
        if(episodesAvailable()&&episodesCache==null)loadEpisodes();
        startInlineVariantLookup();
    }
    private NativeVodVariantSwitch.Checkpoint variantCheckpoint(){
        return new NativeVodVariantSwitch.Checkpoint(player.getCurrentPosition(),player.getDuration(),
            playbackSpeed,player.getPlayWhenReady());
    }
    private boolean variantCurrent(VariantChange change){
        return change!=null&&variantChange==change&&player!=null&&!isFinishing()&&
            liveHolder==change.holder&&!change.holder.revoked&&change.holder.current()==change.previous;
    }
    private static final class InlineVariantLookup {
        final NativeLiveSession.Holder holder;
        final JSONObject previous;
        final int generation;
        JSONObject anchor;
        JSONArray rows;
        boolean complete,inFlight;
        int attempts,errorStatus;
        long retryNotBefore;
        Runnable retry;
        InlineVariantLookup(NativeLiveSession.Holder h,JSONObject p,int g){holder=h;previous=p;generation=g;}
    }
    private final ExecutorService variantDiscovery=Executors.newSingleThreadExecutor();
    private java.util.concurrent.Future<?> variantDiscoveryTask;
    private InlineVariantLookup inlineVariantLookup;
    private LinearLayout inlineVariantRows;
    private final List<Button> inlineVariantButtons=new ArrayList<>();
    private boolean inlineVariantCurrent(InlineVariantLookup lookup){
        return lookup!=null&&lookup==inlineVariantLookup&&liveHolder==lookup.holder&&!lookup.holder.revoked&&
            lookup.holder.current()==lookup.previous&&lookup.generation==episodeGeneration&&!variantPending();
    }
    private void cancelVariantLookup(){
        if(inlineVariantLookup!=null&&inlineVariantLookup.retry!=null)handler.removeCallbacks(inlineVariantLookup.retry);
        inlineVariantLookup=null;
        if(variantDiscoveryTask!=null){variantDiscoveryTask.cancel(true);variantDiscoveryTask=null;}
    }
    private void startInlineVariantLookup(){
        if(live||vodRejected||variantPending()||episodeSwitchPending||isFinishing()||!foreground)return;
        if(inlineVariantCurrent(inlineVariantLookup)){
            InlineVariantLookup lookup=inlineVariantLookup;
            if(!lookup.complete&&!lookup.inFlight&&lookup.retry==null)requestInlineVariants(lookup);
            return;
        }
        final NativeLiveSession.Holder holder=liveHolder;
        if(holder==null||holder.revoked||holder.current()==null)return;
        JSONObject previous=holder.current();
        if(!NativeVodMenu.shouldLookup(previous.optString("kind"),NativeApi.vodRef(holder.session,previous),
                NativeVodGroups.grouped(previous),previous.optInt("variants_count",0)))return;
        cancelVariantLookup();
        InlineVariantLookup lookup=new InlineVariantLookup(holder,previous,episodeGeneration);
        inlineVariantLookup=lookup;requestInlineVariants(lookup);
    }
    private void requestInlineVariants(InlineVariantLookup lookup){
        lookup.retry=null;
        if(!inlineVariantCurrent(lookup)||!foreground||isFinishing()||lookup.inFlight||lookup.complete)return;
        lookup.attempts++;lookup.inFlight=true;
        variantDiscoveryTask=variantDiscovery.submit(()->{
            try{
                JSONObject response=lookup.holder.api.vodVariants(lookup.holder.session,lookup.previous);
                handler.post(()->{
                    if(!inlineVariantCurrent(lookup)||isFinishing())return;
                    lookup.inFlight=false;lookup.anchor=response.optJSONObject("anchor");lookup.rows=response.optJSONArray("items");
                    lookup.complete=true;lookup.errorStatus=0;
                    updateInlineVariantRows(lookup);refreshVodAlternativesAction();
                });
            }catch(Exception e){handler.post(()->{
                if(!inlineVariantCurrent(lookup)||isFinishing())return;
                lookup.inFlight=false;
                int status=e instanceof NativeApi.ApiError?((NativeApi.ApiError)e).status:
                    e instanceof java.net.SocketTimeoutException||e instanceof java.net.ConnectException||e instanceof java.net.UnknownHostException?0:400;
                long wait=e instanceof NativeApi.ApiError?((NativeApi.ApiError)e).retryAfterMs:0;
                lookup.errorStatus=status;
                if(status==429)lookup.retryNotBefore=SystemClock.elapsedRealtime()+(wait>0?wait:30000L);
                long delay=NativeVodMenu.retryDelay(status,wait,lookup.attempts);
                if(delay>=0){
                    lookup.retry=()->requestInlineVariants(lookup);handler.postDelayed(lookup.retry,delay);
                }else lookup.complete=true;
                updateInlineVariantRows(lookup);refreshVodAlternativesAction();
            });}
        });
    }
    private Button inlineVariantButton(String title,String description,boolean selected,Runnable run){
        Button b=action(title+(selected?"  ✓":""),selected,run);
        b.setAllCaps(false);b.setSingleLine(false);styleTrackRow(b,selected);
        b.setContentDescription(description+(selected?" · selecionada":""));
        return b;
    }
    private boolean hasVodAlternatives(InlineVariantLookup lookup){
        if(!inlineVariantCurrent(lookup)||!lookup.complete||lookup.anchor==null||lookup.rows==null)return false;
        String currentRef=NativeApi.vodRef(lookup.holder.session,lookup.previous);
        for(int i=0;i<lookup.rows.length();i++){
            JSONObject row=lookup.rows.optJSONObject(i);
            if(row!=null&&!currentRef.equals(NativeApi.vodRef(lookup.holder.session,row)))return true;
        }
        return false;
    }
    private void refreshVodAlternativesAction(){
        if(vodAlternativesButton==null)return;
        boolean available=failed&&NativeRecoveryPolicy.chooseVodAlternative(vodTerminalHttp)&&!vodRejected&&
            SystemClock.elapsedRealtime()>=vodRetryNotBefore&&hasVodAlternatives(inlineVariantLookup);
        vodAlternativesButton.setVisibility(available?View.VISIBLE:View.GONE);
    }
    private void drawInlineVariantRows(InlineVariantLookup lookup){
        if(inlineVariantRows==null)return;
        inlineVariantRows.removeAllViews();inlineVariantButtons.clear();
        if(!inlineVariantCurrent(lookup))return;
        boolean quality=trackPanelType==TRACKS_QUALITY;
        TextView heading=label(quality?"Fontes e qualidades da lista":"Versões da lista",tv?15:12,0xffc1a8ed,true);
        heading.setPadding(0,dp(8),0,dp(4));inlineVariantRows.addView(heading);
        if(!lookup.complete){
            TextView loading=label(lookup.errorStatus==429?"Aguardando limite de consulta…":"Identificando outras fontes…",12,0xffa89bbb,false);
            loading.setPadding(0,dp(6),0,dp(4));inlineVariantRows.addView(loading);return;
        }
        if(lookup.anchor==null||lookup.rows==null){
            inlineVariantRows.addView(label(NativeVodMenu.lookupFailure(lookup.errorStatus),tv?15:13,0xffcfcae5,false));
            if(NativeVodMenu.lookupRetryable(lookup.errorStatus)){
                Button retry=inlineVariantButton("Consultar novamente","Consultar versões novamente",false,()->{
                    if(!inlineVariantCurrent(lookup))return;
                    if(SystemClock.elapsedRealtime()<lookup.retryNotBefore){
                        Toast.makeText(this,"Aguarde o limite temporário da consulta.",Toast.LENGTH_SHORT).show();return;
                    }
                    cancelVariantLookup();startInlineVariantLookup();updateInlineVariantRows(inlineVariantLookup);
                });
                inlineVariantRows.addView(retry,new LinearLayout.LayoutParams(-1,-2));inlineVariantButtons.add(retry);
            }
            return;
        }
        String currentRef=NativeApi.vodRef(lookup.holder.session,lookup.previous);
        String currentTitle=NativeVodMenu.alternateLabel(quality,lookup.anchor.optString("variant_audio"),lookup.anchor.optString("variant_subtitles"),
            lookup.anchor.optString("variant_quality"),lookup.anchor.optString("name"));
        TextView selected=label(currentTitle+" · Fonte atual ✓",tv?15:13,0xffe1c7ff,true);
        selected.setContentDescription("Versão atual: "+currentTitle);inlineVariantRows.addView(selected,new LinearLayout.LayoutParams(-1,-2));
        java.util.Map<String,Integer> labels=new java.util.HashMap<>();
        int alternatives=0;
        for(int i=0;i<lookup.rows.length();i++){
            JSONObject row=lookup.rows.optJSONObject(i);
            if(row==null||currentRef.equals(NativeApi.vodRef(lookup.holder.session,row)))continue;
            String title=NativeVodMenu.alternateLabel(quality,row.optString("variant_audio"),row.optString("variant_subtitles"),
                row.optString("variant_quality"),row.optString("name"));
            int count=labels.containsKey(title)?labels.get(title)+1:1;labels.put(title,count);
            if(count>1)title+=" · Fonte "+count;
            Button b=inlineVariantButton(title,"Versão: "+title,false,()->{
                if(inlineVariantCurrent(lookup))confirmVodVariant(lookup.holder,lookup.previous,lookup.anchor,row);
            });
            inlineVariantRows.addView(b,new LinearLayout.LayoutParams(-1,-2));inlineVariantButtons.add(b);alternatives++;
        }
        if(alternatives==0)inlineVariantRows.addView(label("Nenhuma outra fonte autorizada foi encontrada nesta lista.",tv?15:13,0xffcfcae5,false));
    }
    private void registerTrackButton(Button button){
        if(button.getId()==View.NO_ID)button.setId(View.generateViewId());
        enableTrackRowFocus(button);
        button.setOnFocusChangeListener((v,focused)->{if(focused)v.post(()->{if(trackPanel!=null&&v.hasFocus())revealTrackRow(v);});});
    }
    private void updateInlineVariantRows(InlineVariantLookup lookup){
        if(trackPanel==null||(trackPanelType!=TRACKS_COMBINED&&trackPanelType!=TRACKS_QUALITY)||inlineVariantRows==null||
                !inlineVariantRows.isAttachedToWindow()||!inlineVariantCurrent(lookup))return;
        if(trackTouchSettling){trackInlineDeferred=lookup;return;}
        View focused=getCurrentFocus();String previousFocus=focused==null?"":String.valueOf(focused.getContentDescription());
        boolean focusInSection=inlineVariantButtons.contains(focused);
        trackFocusRows.removeAll(inlineVariantButtons);
        drawInlineVariantRows(lookup);
        int insert=Math.max(0,trackFocusRows.size()-1);
        for(Button button:inlineVariantButtons){registerTrackButton(button);trackFocusRows.add(insert++,button);}
        if(audioSubtitleDialog!=null)refreshTrackFocusLinks();
        // Do not rebuild the entire modal or move focus away from a real audio/subtitle choice.
        if(focusInSection){
            Button restore=null;
            for(Button b:inlineVariantButtons)if(previousFocus.equals(String.valueOf(b.getContentDescription())))restore=b;
            if(restore==null&&!inlineVariantButtons.isEmpty())restore=inlineVariantButtons.get(0);
            if(restore==null&&!trackFocusRows.isEmpty())restore=trackFocusRows.get(trackFocusRows.size()-1);
            if(restore!=null){restore.requestFocus();revealTrackRow(restore);}
        }
    }
    private Button addVodVariantSection(LinearLayout rows,int type){
        if(variantMenuHolder==null||liveHolder!=variantMenuHolder||liveHolder.revoked||
                liveHolder.current()!=variantMenuPrevious||variantMenuGeneration!=episodeGeneration||variantMenuCandidate==null)return null;
        String warning=failed?"A fonte anterior não está disponível. A nova versão será aberta do início.":variantRecommendation==NativeVodVariantSwitch.Resume.CONFIRM?
            "Os tempos podem variar entre edições.":"Esta edição tem duração diferente.";
        rows.addView(label(warning,14,0xffcfcae5,false));
        Button restart=inlineVariantButton("Do início","Versão: Do início",false,()->chooseVodVariant(NativeVodVariantSwitch.Resume.RESTART));
        rows.addView(restart,new LinearLayout.LayoutParams(-1,-2));
        if(variantRecommendation==NativeVodVariantSwitch.Resume.CONFIRM){
            Button resume=inlineVariantButton("Manter posição aproximada","Versão: Tentar posição atual",false,()->chooseVodVariant(NativeVodVariantSwitch.Resume.SAME_POSITION));
            rows.addView(resume,new LinearLayout.LayoutParams(-1,-2));return resume;
        }
        return restart;
    }
    private void chooseVodVariant(NativeVodVariantSwitch.Resume resume){
        if(variantMenuHolder==null||liveHolder!=variantMenuHolder||liveHolder.revoked||
                liveHolder.current()!=variantMenuPrevious||variantMenuGeneration!=episodeGeneration||variantMenuCandidate==null)return;
        beginVodVariant(variantMenuHolder,variantMenuPrevious,variantMenuCandidate,
            NativeApi.vodSource(variantMenuHolder.session,variantMenuAnchor),
            NativeApi.vodSource(variantMenuHolder.session,variantMenuCandidate),resume);
    }
    private void confirmVodVariant(NativeLiveSession.Holder holder,JSONObject previous,JSONObject anchor,JSONObject target){
        if(player==null||variantPending())return;
        NativeVodVariantSwitch.Source old=NativeApi.vodSource(holder.session,anchor),next=NativeApi.vodSource(holder.session,target);
        if(!old.sameWork(next)||old.sameSource(next))return;
        NativeVodVariantSwitch.Resume recommendation=failed?NativeVodVariantSwitch.Resume.RESTART:NativeVodVariantSwitch.recommendation(old,next,player.getDuration());
        if(recommendation==NativeVodVariantSwitch.Resume.SAME_POSITION){
            beginVodVariant(holder,previous,target,old,next,recommendation);return;
        }
        variantMenuHolder=holder;variantMenuPrevious=previous;variantMenuAnchor=anchor;
        variantMenuCandidate=target;variantRecommendation=recommendation;variantMenuGeneration=episodeGeneration;
        closeTrackPanel(false);trackDialog(TRACKS_VARIANT_CONFIRM);
    }
    private void beginVodVariant(NativeLiveSession.Holder holder,JSONObject previous,JSONObject candidate,
            NativeVodVariantSwitch.Source old,NativeVodVariantSwitch.Source target,NativeVodVariantSwitch.Resume choice){
        if(live||player==null||trackSelector==null||liveHolder!=holder||holder.revoked||holder.current()!=previous
                ||vodReloading||episodeSwitchPending||variantPending())return;
        if(vodRejected||SystemClock.elapsedRealtime()<vodRetryNotBefore){Toast.makeText(this,"Confirme o acesso ou aguarde o limite da fonte antes de trocar.",Toast.LENGTH_LONG).show();return;}
        final VariantChange change;
        try{
            NativeVodVariantSwitch tx=new NativeVodVariantSwitch(++variantTicket,old,target,choice,variantCheckpoint());
            change=new VariantChange(holder,previous,candidate,tx,trackSelector.getParameters(),!failed&&(openingShown||player.getPlaybackState()==Player.STATE_READY));
        }catch(IllegalArgumentException e){return;}
        variantChange=change;closeTrackPanel(true);refreshEpisodeActions();
        Toast.makeText(this,"Preparando versão…",Toast.LENGTH_SHORT).show();
        io.submit(()->{
            try{
                NativeApi.LiveGrant grant=holder.api.authorizeFreshVodGrant(holder.session,candidate);
                String url=grant.url;
                handler.post(()->{
                    if(!variantCurrent(change)||change.tx.phase()!=NativeVodVariantSwitch.Phase.AUTHORIZING)return;
                    if(!NativeMediaPolicy.https(url)){failVodVariant(change,403);return;}
                    publishProgress();
                    if(!change.tx.authorized(change.tx.ticket,change.tx.target,variantCheckpoint()))return;
                    progressSwitching=true;episodeGeneration++;change.candidateUrl=url;change.candidateGrant=grant;
                    if(errorCard!=null)errorCard.setVisibility(View.GONE);
                    prepareVodVariant(change,false);
                });
            }catch(Exception e){handler.post(()->{if(variantCurrent(change))failVodVariant(change,httpStatus(e),explicitRetryAfterMs(e));});}
        });
        handler.postDelayed(()->{if(variantCurrent(change)&&change.tx.phase()==NativeVodVariantSwitch.Phase.AUTHORIZING)failVodVariant(change,0);},15000);
    }
    private void prepareVodVariant(VariantChange change,boolean rollback){
        if(!variantCurrent(change))return;
        JSONObject row=rollback?change.previous:change.candidate;
        String url=rollback?change.rollbackUrl:change.candidateUrl;
        if(!NativeMediaPolicy.https(url)){failVodVariant(change,403);return;}
        player.setPlayWhenReady(false);
        if(rollback)trackSelector.setParameters(change.oldTracks);
        else {
            String language=preferences.vodAudioLanguage();
            DefaultTrackSelector.Parameters.Builder parameters=trackSelector.buildUponParameters()
                .clearOverridesOfType(C.TRACK_TYPE_AUDIO).clearOverridesOfType(C.TRACK_TYPE_TEXT)
                .clearOverridesOfType(C.TRACK_TYPE_VIDEO).clearVideoSizeConstraints()
                .setPreferredAudioLanguage(language.isEmpty()?null:language);
            if(NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL))parameters.setMaxVideoSize(1920,1080).setMaxVideoFrameRate(30);
            trackSelector.setParameters(applyVodSubtitlePreference(parameters));
        }
        telemetry.reset(SystemClock.elapsedRealtime(),"ExoPlayer","VOD");
        String id=change.mediaId();
        player.setMediaItem(vodMediaItem(url,row,null,rollback?change.rollbackGrant:change.candidateGrant).buildUpon().setMediaId(id).build(),change.tx.position());
        player.setPlaybackSpeed(change.tx.checkpoint().speed);
        player.prepare();
        handler.postDelayed(()->{
            if(variantCurrent(change)&&variantMediaMatches(change,id))failVodVariant(change,0);
        },20000);
        showOsd();
    }
    private boolean variantMediaMatches(VariantChange change,String id){
        MediaItem playing=player==null?null:player.getCurrentMediaItem();
        return variantCurrent(change)&&playing!=null&&id.equals(change.mediaId())&&id.equals(playing.mediaId);
    }
    private void variantReady(){
        VariantChange change=variantChange;
        if(!variantCurrent(change)||!variantMediaMatches(change,change.mediaId()))return;
        boolean rollback=change.tx.phase()==NativeVodVariantSwitch.Phase.ROLLBACK_PREPARING;
        NativeVodVariantSwitch.Source source=rollback?change.tx.old:change.tx.target;
        boolean complete=change.tx.ready(change.tx.ticket,source,player.getDuration(),
            player.getCurrentPosition(),player.isCurrentMediaItemSeekable());
        if(complete)finishVodVariant(change,rollback);
        else if(change.tx.phase()==NativeVodVariantSwitch.Phase.ROLLBACK_AUTHORIZING)rollbackVodVariant(change);
    }
    private void variantFrame(String mediaId){
        VariantChange change=variantChange;
        if(!variantMediaMatches(change,mediaId))return;
        boolean rollback=change.tx.phase()==NativeVodVariantSwitch.Phase.ROLLBACK_PREPARING;
        if(change.tx.rendered(change.tx.ticket,rollback?change.tx.old:change.tx.target))
            finishVodVariant(change,rollback);
    }
    private void finishVodVariant(VariantChange change,boolean rollback){
        if(!variantCurrent(change))return;
        if(!rollback&&!change.holder.replaceCurrent(change.candidate)){
            // An invalid holder is terminal; never attach candidate progress to old identity.
            finish();return;
        }
        String url=rollback?change.rollbackUrl:change.candidateUrl;
        JSONObject row=rollback?change.previous:change.candidate;
        cacheAuthorized(change.holder.index,url);change.holder.vodGrant=rollback?change.rollbackGrant:change.candidateGrant;
        getIntent().putExtra("url",url).putExtra("title",row.optString("name",getIntent().getStringExtra("title")));
        hasSwitchedVod=true;
        if(!rollback){episodesCache=null;episodesRequest++;episodesLoading=false;episodesFailed=false;selectedSeason=-2;}
        lastSentPosition=-1;lastSentDuration=0;lastSentAt=0;
        vodRetryUsed=false;vodRejected=false;vodTerminalDetail="";vodTerminalHttp=0;
        failed=false;progressSwitching=false;variantChange=null;
        if(errorCard!=null)errorCard.setVisibility(View.GONE);
        player.setPlaybackSpeed(change.tx.checkpoint().speed);
        player.setPlayWhenReady(foreground&&change.tx.checkpoint().play);
        refreshHeader();refreshVodButtons();refreshTrackButtons();refreshEpisodeActions();showOsd();
        if(!rollback&&episodesAvailable())loadEpisodes();
        startInlineVariantLookup();
        publishProgress();
        Toast.makeText(this,rollback?"A versão anterior foi restaurada.":"Versão selecionada.",Toast.LENGTH_SHORT).show();
    }
    private void failVodVariant(VariantChange change,int status){failVodVariant(change,status,0);}
    private void failVodVariant(VariantChange change,int status,long explicitWait){
        if(!variantCurrent(change))return;
        long wait=status==429&&explicitWait<=0?30000L:Math.max(0L,explicitWait);
        if(wait>0&&(status==429||NativeRecoveryPolicy.chooseVodAlternative(status))){
            vodRetryNotBefore=Math.max(vodRetryNotBefore,SystemClock.elapsedRealtime()+wait);
            handler.postDelayed(this::refreshVodAlternativesAction,wait);
        }
        NativeVodVariantSwitch.Phase phase=change.tx.phase();
        NativeVodVariantSwitch.Source actual=phase==NativeVodVariantSwitch.Phase.ROLLBACK_AUTHORIZING||
            phase==NativeVodVariantSwitch.Phase.ROLLBACK_PREPARING?change.tx.old:change.tx.target;
        if(!change.tx.failed(change.tx.ticket,actual))return;
        if(change.tx.phase()==NativeVodVariantSwitch.Phase.REJECTED&&status!=401&&status!=409){
            variantChange=null;refreshEpisodeActions();
            Toast.makeText(this,change.oldWasPlayable?"Versão indisponível; mantendo a fonte atual.":"A versão escolhida também está indisponível.",Toast.LENGTH_LONG).show();return;
        }
        if(change.tx.phase()==NativeVodVariantSwitch.Phase.ROLLBACK_AUTHORIZING&&status!=409&&change.oldWasPlayable&&status!=429&&wait<=0){
            rollbackVodVariant(change);return;
        }
        // An access denial/revision conflict cannot silently reuse an old URL.
        authorizedUrl.remove(change.holder.index);authorizedAt.remove(change.holder.index);
        if(!progressSwitching)publishProgress();
        NativeVodVariantSwitch.Checkpoint checkpoint=change.tx.checkpoint();
        saved=checkpoint.positionMs;lastDuration=Math.max(0,checkpoint.durationMs);resumePlay=checkpoint.play;variantRestoreOnResume=true;
        variantChange=null;
        progressSwitching=true;player.stop();player.clearMediaItems();
        terminalVod(change.oldWasPlayable?"Não foi possível confirmar a versão anterior. Volte ao catálogo para atualizar.":"A versão selecionada não conseguiu iniciar. Escolha outra fonte ou volte ao catálogo.",status,wait);
    }
    private void rollbackVodVariant(VariantChange change){
        if(!variantCurrent(change)||change.tx.phase()!=NativeVodVariantSwitch.Phase.ROLLBACK_AUTHORIZING)return;
        if(!change.oldWasPlayable){failVodVariant(change,0);return;}
        player.stop();
        io.submit(()->{
            try{
                NativeApi.LiveGrant grant=change.holder.api.authorizeFreshVodGrant(change.holder.session,change.previous);
                String url=grant.url;
                handler.post(()->{
                    if(!variantCurrent(change)||!change.tx.rollbackAuthorized(change.tx.ticket,change.tx.old))return;
                    change.rollbackUrl=url;change.rollbackGrant=grant;prepareVodVariant(change,true);
                });
            }catch(Exception e){handler.post(()->{if(variantCurrent(change))failVodVariant(change,httpStatus(e));});}
        });
        handler.postDelayed(()->{
            if(variantCurrent(change)&&change.tx.phase()==NativeVodVariantSwitch.Phase.ROLLBACK_AUTHORIZING)failVodVariant(change,0);
        },15000);
    }
    private void speedDialog(){
        if(player==null||variantPending())return;
        String[] labels=new String[NativeLiveSession.SPEEDS.length];
        for(int i=0;i<labels.length;i++){
            labels[i]=NativeLiveSession.speedLabel(NativeLiveSession.SPEEDS[i])
                +(NativeLiveSession.SPEEDS[i]==playbackSpeed?"  ✓":"");
        }
        new AlertDialog.Builder(this).setTitle("Velocidade de reprodução")
            .setItems(labels,(dialog,which)->{
                playbackSpeed=NativeLiveSession.SPEEDS[which];
                if(player!=null)player.setPlaybackSpeed(playbackSpeed);
                if(speedButton!=null)
                    speedButton.setText(NativeLiveSession.speedLabel(playbackSpeed));
                Toast.makeText(this,"Velocidade: "
                    +NativeLiveSession.speedLabel(playbackSpeed),
                    Toast.LENGTH_SHORT).show();
                pokeOsd();
            }).setNegativeButton("Voltar",null)
            .setOnDismissListener(d->showOsd()).show();
    }

    // ---- Zapping: current channel keeps playing while the next is
    // authorized; rapid zaps coalesce to the latest target; a fresh
    // authorized URL (previous channel) is reused without a round-trip. ----
    private void cacheAuthorized(int index,String url){
        if(index<0||url==null)return;
        authorizedUrl.put(index,url);
        authorizedAt.put(index,new long[]{SystemClock.elapsedRealtime()});
    }
    private String freshAuthorized(int index){
        String url=authorizedUrl.get(index);long[] at=authorizedAt.get(index);
        if(url==null||at==null)return null;
        return NativeParity.authorizedFresh(at[0],SystemClock.elapsedRealtime(),
            AUTHORIZED_URL_TTL_MS)?url:null;
    }
    private void zap(int delta){
        if(liveHolder==null)return;
        int base=zapPendingIndex>=0?zapPendingIndex:liveHolder.index;
        int next=NativeParity.zap(base,liveHolder.channels.length(),delta);
        if(next>=0)zapTo(next);
    }
    private int zapPendingIndex=-1;
    private void zapPrevious(){
        if(previousIndex>=0)zapTo(previousIndex);
    }
    private void zapTo(int index){
        if(liveHolder==null||player==null||index==liveHolder.index||liveThrottled())return;
        if(qualitySwitch!=null){Toast.makeText(this,"Aguarde a troca atual.",Toast.LENGTH_SHORT).show();return;}
        JSONObject item=liveHolder.channels.optJSONObject(index);if(item==null)return;
        final NativeLiveSession.Holder holder=liveHolder;
        final int generation=++zapGeneration;
        final JSONObject source=liveSource(index,item);
        zapPendingIndex=index;
        String cached=freshAuthorized(index);
        if(cached!=null){applyZap(holder,index,item,cached,generation);return;}
        io.submit(()->{
            if(generation!=zapGeneration)return; // superseded while queued
            try{
                NativeApi.LiveGrant grant=holder.api.authorizeInitial(holder.session,source,live?liveOutput:"auto");
                handler.post(()->{if(generation==zapGeneration&&holder==liveHolder&&!holder.revoked){liveOutput=grant.output;if(grant.originalFallback)Toast.makeText(this,"Usando o formato original deste canal.",Toast.LENGTH_SHORT).show();applyZap(holder,index,item,grant.url,generation);}});
            }catch(Exception e){
                handler.post(()->{
                    if(generation!=zapGeneration)return;
                    zapPendingIndex=-1;if(recovering){terminalLive("A troca de canal não pôde ser autorizada. Tente novamente.");return;}
                    Toast.makeText(this,"Etapa: troca de canal. Não foi possível abrir "
                        +"este canal; o atual continua tocando.",Toast.LENGTH_LONG).show();
                });
            }
        });
    }
    private void applyZap(NativeLiveSession.Holder holder,int index,JSONObject item,
                          String url,int generation){
        if(generation!=zapGeneration||isFinishing()||player==null||liveHolder!=holder||holder.revoked)return;
        zapPendingIndex=-1;
        previousIndex=holder.index;
        holder.index=index;
        resetVideoConstraints();cacheAuthorized(index,url);
        failed=false;
        if(errorCard!=null)errorCard.setVisibility(View.GONE);
        // Same player/track selector; setMediaItem on a prepared player
        // needs no extra prepare() (that reset the buffer). Last frame is
        // kept on screen by setKeepContentOnPlayerReset(true).
        beginLiveSource(url,liveOutput,false);
        refreshHeader();
        programByDay=null;programFailed=false;programDayOffset=0;
        if(previousBox!=null)previousBox.setVisibility(View.VISIBLE);
        showOsd();refreshProgram();refreshFavorite();
    }
    private void refreshProgram(){
        if(!live||liveHolder==null||liveHolder.current()==null)return;
        final NativeLiveSession.Holder holder=liveHolder;
        final JSONObject item=holder.current();
        final JSONObject epgSource=liveSource(holder.index,item);
        io.submit(()->{
            try{
                JSONArray rows=holder.api.epg(holder.session,epgSource);
                long now=System.currentTimeMillis()/1000;
                long[] starts=new long[rows.length()],ends=new long[rows.length()];
                for(int n=0;n<rows.length();n++){JSONObject r=rows.optJSONObject(n);
                    starts[n]=r==null?0:r.optLong("start",0);
                    ends[n]=r==null?0:r.optLong("end",0);}
                int index=NativeParity.epgNowIndex(starts,ends,now);
                handler.post(()->{
                    if(isFinishing()||liveHolder!=holder||holder.current()!=item)return;
                    if(index>=0){
                        JSONObject cur=rows.optJSONObject(index);
                        programStart=starts[index];programEnd=ends[index];
                        if(programTitle!=null)
                            programTitle.setText("AGORA · "+cur.optString("title"));
                        String next="";
                        for(int n=index+1;n<rows.length();n++){
                            JSONObject r=rows.optJSONObject(n);
                            if(r!=null&&!r.optString("title").isEmpty()){
                                next="A SEGUIR · "+r.optString("title");break;
                            }
                        }
                        if(programNext!=null){programNext.setText(next);programNext.setVisibility(next.isEmpty()?View.GONE:View.VISIBLE);}
                        if(programBar!=null)programBar.setVisibility(programEnd>programStart&&programStart>0?View.VISIBLE:View.GONE);
                        if(programBar!=null)programBar.setProgress((int)Math.round(
                            NativeParity.epgProgress(programStart,programEnd,now)*1000));
                    }else{
                        programStart=0;programEnd=0;
                        if(programTitle!=null)
                            programTitle.setText("A lista não disponibilizou programação.");
                        if(programNext!=null){programNext.setText("");programNext.setVisibility(View.GONE);}
                        if(programBar!=null){programBar.setProgress(0);programBar.setVisibility(View.GONE);}
                    }
                });
            }catch(Exception e){
                handler.post(()->{if(programTitle!=null&&liveHolder==holder&&holder.current()==item){programTitle.setText("Programação indisponível no momento.");programStart=0;programEnd=0;if(programNext!=null){programNext.setText("");programNext.setVisibility(View.GONE);}if(programBar!=null){programBar.setProgress(0);programBar.setVisibility(View.GONE);}}});
            }
        });
    }
    /**
     * Programação Hoje/Amanhã em overlay lateral (referência), EPG 100%
     * da lista via epgSchedule days[]; tocar no vídeo (scrim) ou Voltar
     * fecha, sem sair do fullscreen. Amanhã sem dado real mostra o
     * estado vazio honesto — grade nunca é inventada.
     */
    private void toggleProgram(){
        if(guidePanel==null||liveHolder==null||liveHolder.current()==null)return;
        if(guidePanel.getVisibility()==View.VISIBLE
                &&"programacao".equals(panelKind)){closePanels();return;}
        panelKind="programacao";
        showProgramPanel();
        openSidePanel();
        if(programByDay==null&&!programLoading)loadProgram();
    }
    private void loadProgram(){
        final NativeLiveSession.Holder holder=liveHolder;
        final JSONObject item=holder.current();
        programLoading=true;programFailed=false;
        io.submit(()->{
            try{
                JSONObject schedule=holder.api.epgSchedule(holder.session,liveSource(holder.index,item));
                JSONArray rows=NativeApi.array(schedule,"items","epg","programs");
                JSONArray days=NativeApi.array(schedule,"days");
                long now=System.currentTimeMillis()/1000;
                int zone=java.util.TimeZone.getDefault()
                    .getOffset(now*1000)/1000;
                java.util.TreeMap<Integer,List<JSONObject>> byDay=
                    NativeReplicaPlayer.programDays(days,rows,now,zone);
                handler.post(()->{
                    programLoading=false;
                    if(isFinishing()||liveHolder!=holder
                            ||holder.current()!=item)return;
                    programByDay=byDay;
                    if("programacao".equals(panelKind)
                            &&guidePanel.getVisibility()==View.VISIBLE)
                        showProgramPanel();
                });
            }catch(Exception e){
                handler.post(()->{
                    programLoading=false;programFailed=true;
                    if(isFinishing()||liveHolder!=holder)return;
                    if("programacao".equals(panelKind)
                            &&guidePanel.getVisibility()==View.VISIBLE)
                        showProgramPanel();
                });
            }
        });
    }
    private void showProgramPanel(){
        if(guidePanel==null||liveHolder==null)return;
        panelKind="programacao";
        guidePanel.removeAllViews();
        JSONObject item=liveHolder.current();
        guidePanel.addView(panelHeader("Programação · "
            +(item==null?"Canal":NativeLiveGroups.name(item))));
        // Abas Hoje/Amanhã (+ dias reais seguintes), focáveis no D-pad.
        List<Integer> tabs=NativeReplicaPlayer.programDayTabs(programByDay);
        if(!tabs.contains(programDayOffset))programDayOffset=0;
        HorizontalScrollView tabsScroll=hiddenRail();
        tabsScroll.setHorizontalScrollBarEnabled(false);
        LinearLayout tabRow=new LinearLayout(this);
        tabRow.setOrientation(LinearLayout.HORIZONTAL);
        long now=System.currentTimeMillis()/1000;
        java.text.DateFormat dayFormat=new java.text.SimpleDateFormat(
            "EEE, dd/MM",Locale.forLanguageTag("pt-BR"));
        View selectedTab=null;
        for(int offset:tabs){
            final int tab=offset;
            String label=NativeParity.epgDayLabel(offset,
                dayFormat.format(new java.util.Date(
                    (now+offset*86400L)*1000)));
            Button tabButton=action(label,tab==programDayOffset,()->{
                programDayOffset=tab;showProgramPanel();});
            LinearLayout.LayoutParams tabParams=
                new LinearLayout.LayoutParams(-2,dp(44));
            tabParams.rightMargin=dp(8);
            tabRow.addView(tabButton,tabParams);
            if(tab==programDayOffset)selectedTab=tabButton;
        }
        tabsScroll.addView(tabRow);
        LinearLayout.LayoutParams tabsParams=
            new LinearLayout.LayoutParams(-1,-2);
        tabsParams.bottomMargin=dp(10);
        guidePanel.addView(tabsScroll,tabsParams);
        if(programByDay==null){
            TextView state=label(programFailed
                ?"Etapa: programação. Não foi possível consultar a lista agora."
                :"Consultando programação da lista…",tv?15:13,0xffcfcae5,false);
            state.setPadding(0,dp(10),0,dp(10));
            guidePanel.addView(state);
            if(programFailed)
                guidePanel.addView(action("Tentar novamente",true,()->{
                    programFailed=false;showProgramPanel();loadProgram();}),
                    new LinearLayout.LayoutParams(-1,dp(48)));
            return;
        }
        List<JSONObject> rows=programByDay.get(programDayOffset);
        if(rows==null||rows.isEmpty()){
            TextView state=label(programDayOffset==1
                ?"A lista não disponibilizou a programação de amanhã "
                    +"para este canal."
                :"A lista não disponibilizou programação para este canal.",
                tv?15:13,0xffcfcae5,false);
            state.setPadding(0,dp(10),0,dp(10));
            guidePanel.addView(state);
            return;
        }
        ScrollView scroll=hiddenScroll();
        LinearLayout list=new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(list);
        guidePanel.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        java.text.DateFormat clock=new java.text.SimpleDateFormat(
            "HH:mm",Locale.forLanguageTag("pt-BR"));
        View nowRow=null;
        for(JSONObject row:rows){
            boolean onNow=NativeReplicaPlayer.isNow(row,now);
            LinearLayout card=new LinearLayout(this);
            card.setOrientation(LinearLayout.VERTICAL);
            card.setFocusable(true);card.setFocusableInTouchMode(tv);
            card.setBackground(controlBackground(onNow));
            card.setPadding(dp(12),dp(10),dp(12),dp(10));
            LinearLayout head=new LinearLayout(this);
            head.setOrientation(LinearLayout.HORIZONTAL);
            head.setGravity(Gravity.CENTER_VERTICAL);
            long start=row.optLong("start",0),end=row.optLong("end",0);
            String when=start>0?clock.format(new java.util.Date(start*1000))
                +(end>start?"–"+clock.format(new java.util.Date(end*1000)):"")
                :"";
            TextView title=label((when.isEmpty()?"":when+"  ")
                +row.optString("title"),tv?16:14,Color.WHITE,onNow);
            title.setMaxLines(2);title.setEllipsize(TextUtils.TruncateAt.END);
            head.addView(title,new LinearLayout.LayoutParams(0,-2,1));
            if(onNow){
                TextView badge=label("AGORA",10,Color.WHITE,true);
                badge.setPadding(dp(7),dp(3),dp(7),dp(3));
                badge.setBackground(shape(0xffa21d3b,8,0));
                head.addView(badge);nowRow=card;
            }
            card.addView(head);
            String plot=row.optString("description",
                row.optString("desc","")).trim();
            if(!plot.isEmpty()){
                TextView synopsis=label(plot,12,0xffcfcae5,false);
                synopsis.setMaxLines(2);
                synopsis.setEllipsize(TextUtils.TruncateAt.END);
                card.addView(synopsis);
            }
            if(onNow){
                ProgressBar bar=new ProgressBar(this,null,
                    android.R.attr.progressBarStyleHorizontal);
                bar.setMax(1000);
                bar.setProgress((int)Math.round(
                    NativeParity.epgProgress(start,end,now)*1000));
                bar.setProgressTintList(android.content.res.ColorStateList
                    .valueOf(0xffa77bf8));
                LinearLayout.LayoutParams barParams=
                    new LinearLayout.LayoutParams(-1,dp(5));
                barParams.topMargin=dp(8);
                card.addView(bar,barParams);
            }
            card.setContentDescription(row.optString("title")
                +(onNow?" · agora":""));
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);
            lp.bottomMargin=dp(6);
            list.addView(card,lp);
        }
        if(tv){
            final View focus=nowRow!=null?nowRow:selectedTab;
            if(focus!=null)handler.post(()->focus.requestFocus());
        }
    }
    // ---- Favoritar (real profile-cloud state, same flow as catalogue) ----
    private void refreshFavorite(){
        // VOD no longer exposes this control. Keep favourites in catalogue
        // and live; do not query profile cloud unnecessarily on VOD playback.
        if(!live||liveHolder==null||liveHolder.current()==null)return;
        final NativeLiveSession.Holder holder=liveHolder;
        final JSONObject item=holder.current();
        io.submit(()->{
            try{
                NativeProfiles profiles=new NativeProfiles(
                    holder.api.profileCloud(holder.session,null));
                boolean on=profiles.favorite(holder.session,holder.profile,item);
                handler.post(()->{
                    if(isFinishing()||liveHolder!=holder||holder.current()!=item)return;
                    favorite=on;paintFavorite();
                });
            }catch(Exception ignored){}
        });
    }
    private void paintFavorite(){
        if(favoriteCaption!=null)
            favoriteCaption.setText(favorite?"Favorito":"Favoritar");
        if(favoriteButton!=null){
            if(live)applyLiveIcon(favoriteButton,favorite?"heart_on":"heart",NativeLivePresentation.circleDp(tv));else favoriteButton.setText(favorite?"♥":"♡");
            favoriteButton.setContentDescription(favorite?"Remover favorito":"Favoritar");
        }
    }
    private void toggleFavorite(){
        if(!live||liveHolder==null||liveHolder.current()==null||favoriteBusy)return;
        favoriteBusy=true;
        final NativeLiveSession.Holder holder=liveHolder;
        final JSONObject item=holder.current();
        io.submit(()->{
            try{
                NativeProfiles current=new NativeProfiles(
                    holder.api.profileCloud(holder.session,null));
                boolean on=!current.favorite(holder.session,holder.profile,item);
                JSONObject response=holder.api.profileCloud(holder.session,
                    current.change(holder.session,"favorite",holder.profile,item,on));
                NativeProfiles.requireNoConflict(response);
                handler.post(()->{
                    favoriteBusy=false;
                    if(isFinishing())return;
                    if(holder.current()==item){favorite=on;paintFavorite();}
                    Toast.makeText(this,on?"Adicionado aos favoritos"
                        :"Removido dos favoritos",Toast.LENGTH_SHORT).show();
                });
            }catch(Exception e){
                handler.post(()->{favoriteBusy=false;
                    if(!isFinishing())Toast.makeText(this,
                        "Etapa: favoritar. Não foi possível sincronizar o favorito.",
                        Toast.LENGTH_LONG).show();});
            }
        });
    }
    // ---- Recarregar: fresh authorized URL (expired links recover),
    // VOD position preserved; without a session holder, plain re-prepare. ----
    private void reload(){reload(false);}
    private void reload(boolean automatic){
        if(variantPending())return;
        if(qualitySwitch!=null){Toast.makeText(this,"Aguarde a troca atual.",Toast.LENGTH_SHORT).show();return;}
        if(player==null)return;
        if(live){if(liveThrottled()||liveRejected){if(liveRejected)Toast.makeText(this,"A fonte recusou o acesso. Volte ao catálogo para confirmar a lista.",Toast.LENGTH_LONG).show();return;}liveTerminalDetail="";}
        if(!live){
            if(vodReloading)return;
            if(vodRejected||SystemClock.elapsedRealtime()<vodRetryNotBefore){Toast.makeText(this,vodRejected?"A fonte recusou o acesso. Volte ao catálogo para confirmar a lista.":"Aguarde o limite temporário da fonte antes de tentar novamente.",Toast.LENGTH_LONG).show();return;}
            if(!automatic)vodRetryUsed=false;
            vodTerminalDetail="";vodTerminalHttp=0;
        }
        engineEpoch++;final int reloadMark=++zapGeneration;recovering=false;failed=false;
        if(errorCard!=null)errorCard.setVisibility(View.GONE);
        final long position=live?0:Math.max(0,player.getMediaItemCount()==0?saved:player.getCurrentPosition());
        final boolean requestedPlay=live|| (variantRestoreOnResume?resumePlay:player.getPlayWhenReady());
        if(liveHolder==null||liveHolder.current()==null||fixtureMedia!=null){
            player.prepare();player.setPlayWhenReady(live||requestedPlay);showOsd();return;
        }
        final NativeLiveSession.Holder holder=liveHolder;
        final JSONObject item=holder.current();
        final int index=holder.index;
        final JSONObject source=live?liveSource(index,item):item;final int episodeMark=episodeGeneration;
        if(!live)vodReloading=true;
        authorizedUrl.remove(index);authorizedAt.remove(index);
        Toast.makeText(this,"Recarregando transmissão…",Toast.LENGTH_SHORT).show();
        io.submit(()->{
            try{
                NativeApi.LiveGrant grant=live?holder.api.authorizeInitial(holder.session,source,liveOutput):holder.api.authorizeFreshVodGrant(holder.session,source);String url=grant.url;
                handler.post(()->{
                    if(isFinishing()||player==null||liveHolder!=holder||holder.index!=index||holder.revoked||reloadMark!=zapGeneration||episodeMark!=episodeGeneration||(!live&&holder.current()!=item))return;
                    vodReloading=false;liveOutput=grant.output;if(grant.originalFallback)Toast.makeText(this,"Usando o formato original deste canal.",Toast.LENGTH_SHORT).show();
                    cacheAuthorized(index,url);
                    if(live)beginLiveSource(url,liveOutput,false);
                    else{holder.vodGrant=grant;telemetry.reset(SystemClock.elapsedRealtime(),"ExoPlayer","VOD");player.setMediaItem(vodMediaItem(url,source,null));if(position>0)player.seekTo(position);player.prepare();player.setPlayWhenReady(foreground&&requestedPlay);variantRestoreOnResume=false;}
                    showOsd();refreshProgram();
                });
            }catch(Exception e){
                final LiveGrantIssue issue=live?inspectLiveGrantIssue(holder,e):null;
                handler.post(()->{
                    if(isFinishing()||player==null||reloadMark!=zapGeneration||episodeMark!=episodeGeneration||(!live&&holder.current()!=item))return;
                    vodReloading=false;int status=httpStatus(e);
                    if(live){if(issue!=null)terminalLive(issue.detail,issue.status,0);else terminalLive("Autorização · "+NativeRecoveryPolicy.liveFailureText(status,"GRANT_FAILED"),status,explicitRetryAfterMs(e));}
                    else{boolean revision=e instanceof NativeApi.ApiError&&((NativeApi.ApiError)e).revisionConflict();
                        // Never prepare the old media item after rejected authorization.
                        terminalVod(revision?"A lista mudou. Volte ao catálogo para atualizar antes de assistir.":status>0?"Autorização da lista · "+NativeRecoveryPolicy.vodHttpMessage(status):"Não foi possível confirmar a autorização da lista.",revision?409:status,status==429?retryAfterMs(e):explicitRetryAfterMs(e));}
                });
            }
        });
    }
    private void resetVideoConstraints(){
        if(trackSelector==null)return;
        DefaultTrackSelector.Parameters.Builder p=trackSelector.buildUponParameters();p.clearVideoSizeConstraints().clearOverridesOfType(C.TRACK_TYPE_VIDEO);
        if(NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL))p.setMaxVideoSize(1920,1080).setMaxVideoFrameRate(30);
        trackSelector.setParameters(p);
    }
    /** Source quality variants are distinct authorized streams, not fabricated Media3 tracks. */
    private void switchLiveQuality(JSONObject source,String name){
        if(!live||liveHolder==null||source==null||player==null||liveThrottled()||liveRejected)return;
        if(qualitySwitch!=null){Toast.makeText(this,"Aguarde a troca atual.",Toast.LENGTH_SHORT).show();return;}
        final NativeLiveSession.Holder holder=liveHolder;final int index=holder.index;
        JSONObject previous=liveSource(index,holder.current());
        if(!NativeLiveGroups.sameStation(holder.current(),source)||previous==null)return;
        final int generation=++zapGeneration;zapPendingIndex=-1;
        final QualitySwitch q=new QualitySwitch(holder,index,generation,previous,source,liveOutput,
            activeEngine,name,"wv-quality-"+(++qualitySerial));
        qualitySwitch=q;
        android.util.Log.i("WhoVisionPlayback","stage=quality state=authorizing");
        io.submit(()->{
            try{
                String url=holder.api.authorize(holder.session,source,q.previousOutput);
                handler.post(()->{
                    if(!qualityCurrent(q)||player==null)return;
                    q.candidateUrl=url;q.candidateOutput=q.previousOutput;
                    android.util.Log.i("WhoVisionPlayback","stage=quality state=opening");
                    resetVideoConstraints();failed=false;
                    if(errorCard!=null)errorCard.setVisibility(View.GONE);
                    // Use the same active engine, and commit only on evidence from the new source.
                    startQualityCandidate(q,url,q.previousOutput);
                    handler.postDelayed(()->{if(qualityCurrent(q)&&!q.rollback)failQuality(q,0,0);},12000L);
                    showOsd();
                });
            }catch(Exception error){handler.post(()->{
                if(!qualityCurrent(q))return;
                qualitySwitch=null;
                // No new media was opened. Administrative denials remain terminal;
                // provider throttling protects future requests without reopening another URL.
                int status=httpStatus(error);
                if(status==401||status==403||status==406||status==409){terminalLive("Autorização da lista recusada.",status,0);return;}
                if(status==429){liveRetryNotBefore=SystemClock.elapsedRealtime()+retryAfterMs(error);}
                Toast.makeText(this,"Fonte indisponível; mantendo a transmissão atual.",Toast.LENGTH_LONG).show();
            });}
        });
    }
    private void startQualityCandidate(QualitySwitch q,String url,String output){
        liveOutput=output;
        String hint=NativeRecoveryPolicy.detectFormat(url,q.candidate.optString("media_format"));
        recovery=new NativeRecoveryPolicy(true,"xtream".equals(q.holder.session.mode),fixtureMedia==null,fixtureMedia==null,q.engine,output,hint);
        telemetry.reset(SystemClock.elapsedRealtime(),engineName(),formatName());
        openingStarted=SystemClock.elapsedRealtime();openingShown=false;recovering=false;failed=false;bufferingSince=0;
        startLiveCandidate(url,new NativeRecoveryPolicy.Candidate(q.engine,output),true);
    }
    private void failQuality(QualitySwitch q,int http,long delay){
        if(!qualityCurrent(q))return;
        // Never retry through another source when the provider or device denies access.
        if(q.rollback||NativeRecoveryPolicy.denied(http)||http==409||delay>0){
            qualitySwitch=null;terminalLive("Fonte indisponível · "+NativeRecoveryPolicy.liveFailureText(http,"QUALITY"),http,delay);return;
        }
        q.rollback=true;q.candidateUrl=null;engineEpoch++;
        android.util.Log.i("WhoVisionPlayback","stage=quality state=rollback");
        if(player!=null){player.pause();player.stop();}
        closeAlternate(()->{
            if(!qualityCurrent(q))return;
            // One bounded restoration, never a cascade across engines or channels.
            String previousUrl=freshAuthorized(q.index);
            if(previousUrl!=null){restoreQuality(q,previousUrl,q.previousOutput);return;}
            io.submit(()->{try{
                String url=q.holder.api.authorize(q.holder.session,q.previous,q.previousOutput);
                handler.post(()->{if(qualityCurrent(q))restoreQuality(q,url,q.previousOutput);});
            }catch(Exception error){handler.post(()->{
                if(!qualityCurrent(q))return;
                qualitySwitch=null;terminalLive("Não foi possível retomar a fonte anterior.",httpStatus(error),explicitRetryAfterMs(error));
            });}});
        });
        handler.postDelayed(()->{if(qualityCurrent(q))failQuality(q,0,0);},12000L);
    }
    private void restoreQuality(QualitySwitch q,String url,String output){
        q.candidateUrl=url;q.candidateOutput=output;
        cacheAuthorized(q.index,url);resetVideoConstraints();liveOutput=output;
        String hint=NativeRecoveryPolicy.detectFormat(url,q.previous.optString("media_format"));
        recovery=new NativeRecoveryPolicy(true,"xtream".equals(q.holder.session.mode),fixtureMedia==null,fixtureMedia==null,q.engine,output,hint);
        telemetry.reset(SystemClock.elapsedRealtime(),engineName(),formatName());
        openingStarted=SystemClock.elapsedRealtime();openingShown=false;recovering=false;failed=false;
        startLiveCandidate(url,new NativeRecoveryPolicy.Candidate(q.engine,output),false);
    }
    private void qualityDialog(){
        if(player==null||trackSelector==null||variantPending())return;
        if(live){liveQualityDialog();return;}
        trackDialog(TRACKS_QUALITY);
    }
    private String measuredQuality(Format format){
        if(format==null||format.height<=0)return "";
        String hdr="video/dolby-vision".equals(format.sampleMimeType)?"Dolby Vision":
            format.colorInfo!=null&&format.colorInfo.colorTransfer==C.COLOR_TRANSFER_ST2084?"HDR":
            format.colorInfo!=null&&format.colorInfo.colorTransfer==C.COLOR_TRANSFER_HLG?"HLG":"";
        return NativeVodMenu.measuredResolution(format.width,format.height)+(hdr.isEmpty()?"":" · "+hdr);
    }
    private Button addVodQualitySection(LinearLayout rows){
        if(player==null||trackSelector==null)return null;
        final ExoPlayer source=player;final DefaultTrackSelector selector=trackSelector;
        final MediaItem item=source.getCurrentMediaItem();final int generation=episodeGeneration;
        String measured=measuredQuality(source.getVideoFormat());
        if(!measured.isEmpty())rows.addView(label("Agora · "+measured,tv?15:13,0xffc1a8ed,false));
        boolean autoSelected=true;
        for(TrackSelectionOverride override:source.getTrackSelectionParameters().overrides.values())
            if(override.getType()==C.TRACK_TYPE_VIDEO)autoSelected=false;
        Button auto=inlineVariantButton("Automática","Qualidade: Automática",autoSelected,()->{
            if(trackSourceUnchanged(source,selector,item,generation))resetVideoConstraints();closeTrackPanel(true);
        });
        rows.addView(auto,new LinearLayout.LayoutParams(-1,-2));
        java.util.Map<String,TrackChoice> choices=new java.util.LinkedHashMap<>();
        for(Tracks.Group group:source.getCurrentTracks().getGroups()){
            if(group.getType()!=C.TRACK_TYPE_VIDEO)continue;
            for(int i=0;i<group.length;i++){
                Format f=group.getTrackFormat(i);if(!group.isTrackSupported(i)||f.height<=0)continue;
                if(NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL)&&(f.height>1080||f.width>1920||f.frameRate>30))continue;
                String title=measuredQuality(f);
                TrackChoice previous=choices.get(title);
                TrackChoice candidate=new TrackChoice(group,i,1,C.TRACK_TYPE_VIDEO);
                if(previous==null||candidate.selected&&!previous.selected||!previous.selected&&f.bitrate>previous.group.getTrackFormat(previous.index).bitrate)choices.put(title,candidate);
            }
        }
        java.util.List<java.util.Map.Entry<String,TrackChoice>> ordered=new ArrayList<>(choices.entrySet());
        java.util.Collections.sort(ordered,(a,b)->Integer.compare(b.getValue().group.getTrackFormat(b.getValue().index).height,a.getValue().group.getTrackFormat(a.getValue().index).height));
        Button preferred=auto;
        for(java.util.Map.Entry<String,TrackChoice> option:ordered){
            TrackChoice choice=option.getValue();String title=option.getKey();
            Button button=inlineVariantButton(title,"Qualidade: "+title,!autoSelected&&choice.selected,()->{
                if(trackSourceUnchanged(source,selector,item,generation)){
                    for(Tracks.Group group:source.getCurrentTracks().getGroups())if(group.getType()==C.TRACK_TYPE_VIDEO&&group.getMediaTrackGroup().equals(choice.group.getMediaTrackGroup())&&choice.index<group.length&&group.isTrackSupported(choice.index)){
                        selector.setParameters(selector.buildUponParameters().clearVideoSizeConstraints().clearOverridesOfType(C.TRACK_TYPE_VIDEO).setOverrideForType(new TrackSelectionOverride(group.getMediaTrackGroup(),choice.index)));break;
                    }
                }
                closeTrackPanel(true);
            });
            rows.addView(button,new LinearLayout.LayoutParams(-1,-2));if(!autoSelected&&choice.selected)preferred=button;
        }
        return preferred;
    }
    /** Live quality is a separate provider channel, never a guessed resolution or forced HLS track. */
    private void liveQualityDialog(){
        if(liveQualityWindow!=null&&liveQualityWindow.isShowing())return;
        if(liveHolder==null||liveHolder.current()==null){Toast.makeText(this,"Nenhuma fonte alternativa disponível.",Toast.LENGTH_SHORT).show();return;}
        final NativeLiveSession.Holder h=liveHolder;final int index=h.index;final JSONObject item=h.current();
        final JSONObject current=liveSource(index,item);
        final java.util.LinkedHashMap<String,JSONObject> choices=new java.util.LinkedHashMap<>();
        final String cacheKey=h.session.playlist+"|"+h.session.revision+"|"+NativeLiveGroups.baseKey(item);
        JSONArray cached=liveQualityCache.get(cacheKey);
        JSONArray initial=NativeLiveGroups.variants(item);for(int i=0;i<initial.length();i++){JSONObject row=initial.optJSONObject(i);if(row!=null)choices.put(NativeLiveGroups.identity(row),row);}
        if(current!=null)choices.put(NativeLiveGroups.identity(current),current);
        if(cached!=null)for(int i=0;i<cached.length();i++){JSONObject row=cached.optJSONObject(i);if(row!=null&&NativeLiveGroups.sameStation(item,row))choices.put(NativeLiveGroups.identity(row),row);}
        android.app.Dialog dialog=new android.app.Dialog(this);dialog.requestWindowFeature(android.view.Window.FEATURE_NO_TITLE);
        LinearLayout panel=new LinearLayout(this);panel.setOrientation(LinearLayout.VERTICAL);panel.setPadding(dp(18),dp(14),dp(18),dp(14));panel.setBackground(shape(0xff181320,18,0xff503c69));
        panel.addView(label("Selecionar qualidade",tv?24:21,Color.WHITE,true));
        String measured="";
        if(alternate==null&&player!=null){VideoSize size=player.getVideoSize();if(size.width>0&&size.height>0)measured=size.width+"×"+size.height;}
        else if(alternateState!=null&&alternateState.width>0&&alternateState.height>0)measured=alternateState.width+"×"+alternateState.height;
        TextView status=label(measured.isEmpty()?"Consultando fontes disponíveis na lista…":"Reprodução atual: "+measured,13,0xffcfcae5,false);panel.addView(status);
        ScrollView scroll=hiddenScroll();LinearLayout rows=new LinearLayout(this);rows.setOrientation(LinearLayout.VERTICAL);scroll.addView(rows);panel.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        // Adaptive qualities are actual supported Media3 tracks in the current stream.
        java.util.TreeMap<Integer,TrackSelectionOverride> adaptive=new java.util.TreeMap<>(java.util.Collections.reverseOrder());
        final java.util.HashSet<Integer> selectedHeights=new java.util.HashSet<>();
        if(alternate==null)for(Tracks.Group group:player.getCurrentTracks().getGroups()){
            if(group.getType()!=C.TRACK_TYPE_VIDEO)continue;
            for(int j=0;j<group.length;j++){
                Format f=group.getTrackFormat(j);
                if(group.isTrackSelected(j))selectedHeights.add(f.height);
                if(f.height>0&&group.isTrackSupported(j)&&(!NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL)||f.height<=1080)&&!adaptive.containsKey(f.height))
                    adaptive.put(f.height,new TrackSelectionOverride(group.getMediaTrackGroup(),j));
            }
        }
        if(adaptive.size()>1){
            rows.addView(label("Resoluções desta transmissão",14,0xffcfcae5,true));
            rows.addView(action("Automática",false,()->{dialog.dismiss();trackSelector.setParameters(trackSelector.buildUponParameters().clearOverridesOfType(C.TRACK_TYPE_VIDEO));showOsd();}),new LinearLayout.LayoutParams(-1,dp(48)));
            for(Map.Entry<Integer,TrackSelectionOverride> entry:adaptive.entrySet()){
                final int height=entry.getKey();final TrackSelectionOverride choice=entry.getValue();
                rows.addView(action(NativeParity.qualityLabel(height)+" · transmissão"+(selectedHeights.contains(height)?"  ✓":""),selectedHeights.contains(height),()->{dialog.dismiss();trackSelector.setParameters(trackSelector.buildUponParameters().setOverrideForType(choice));showOsd();}),new LinearLayout.LayoutParams(-1,dp(48)));
            }
        }
        rows.addView(label("Fontes da lista",14,0xffcfcae5,true));
        final java.util.HashSet<String> shownRefs=new java.util.HashSet<>();
        final Button[] currentButton={null};
        Runnable draw=()->{
            Map<String,Integer> positions=new HashMap<>();
            for(JSONObject source:choices.values()){
                String identity=NativeLiveGroups.identity(source);
                String title=NativeLiveGroups.choiceLabel(source);
                int position=positions.containsKey(title)?positions.get(title)+1:1;positions.put(title,position);
                if(!shownRefs.add(identity))continue;
                if(position>1)title+=" · "+position;
                final String shown=title;boolean active=current!=null&&identity.equals(NativeLiveGroups.identity(current));
                Button button=action(shown+(active?"  ✓":""),active,()->{dialog.dismiss();if(!active||player==null||failed)switchLiveQuality(source,shown);});
                if(tv)enableTrackRowFocus(button);else button.setFocusableInTouchMode(false);
                String declared=NativeLiveGroups.quality(source).toUpperCase(Locale.ROOT);
                boolean unsupported=NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL)&&
                    (declared.matches(".*(?:UHD|4K|QHD|2160|1440|H265|HD265).*"));
                if(unsupported&&!active){button.setEnabled(false);button.setText(shown+" · incompatível");}
                button.setContentDescription(shown+(active?" · selecionada":unsupported?" · incompatível":""));
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,dp(48));lp.bottomMargin=dp(5);rows.addView(button,lp);
                if(active)currentButton[0]=button;
            }
        };
        draw.run();panel.addView(action("Voltar",false,dialog::dismiss),new LinearLayout.LayoutParams(-1,dp(48)));
        liveQualityWindow=dialog;
        dialog.setContentView(panel);dialog.setOnDismissListener(d->{if(liveQualityWindow==dialog)liveQualityWindow=null;showOsd();});dialog.show();if(dialog.getWindow()!=null){dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);dialog.getWindow().setLayout(Math.min(dp(520),getResources().getDisplayMetrics().widthPixels-dp(32)),Math.min(dp(420),getResources().getDisplayMetrics().heightPixels-dp(32)));}
        if(tv&&currentButton[0]!=null)currentButton[0].requestFocus();
        if(cached!=null)return;
        guideWork.submit(()->{try{JSONArray found=h.api.liveVariants(h.session,item);handler.post(()->{if(liveHolder!=h||h.index!=index||h.revoked)return;
            if(liveQualityCache.size()>=64)liveQualityCache.clear();liveQualityCache.put(cacheKey,found);
            if(!dialog.isShowing())return;
            for(int i=0;i<found.length();i++){JSONObject row=found.optJSONObject(i);if(row!=null&&NativeLiveGroups.sameStation(item,row))choices.put(NativeLiveGroups.identity(row),row);}status.setText(choices.size()+" fontes da lista");draw.run();});
        }catch(Exception e){handler.post(()->{if(dialog.isShowing())status.setText("Fontes carregadas · "+choices.size());});}});
    }
    // ---- Audio/subtitle: actual Media3 tracks, not catalogue guesses. ----
    private static final class TrackChoice {
        final Tracks.Group group;final int index,ordinal;
        final String label;final boolean selected,supported;
        TrackChoice(Tracks.Group group,int index,int ordinal,int type){
            this.group=group;this.index=index;this.ordinal=ordinal;
            Format format=group.getTrackFormat(index);
            label=NativeTrackLabels.label(format.label,format.language,format.channelCount,type==C.TRACK_TYPE_AUDIO,ordinal);
            selected=group.isTrackSelected(index);supported=group.isTrackSupported(index);
        }
    }
    private List<TrackChoice> currentChoices(Player source,int type){
        List<TrackChoice> choices=new ArrayList<>();
        if(source!=null)for(Tracks.Group group:source.getCurrentTracks().getGroups()){
            if(group.getType()!=type)continue;
            for(int i=0;i<group.length;i++)choices.add(new TrackChoice(group,i,choices.size()+1,type));
        }
        return choices;
    }
    private void refreshTrackButtons(){
        if(!live){
            // Keep discovery available even for hard-coded subtitles or single
            // audio streams. Only actual Media3 choices appear in the menu.
            if(combinedTracksBox!=null)combinedTracksBox.setVisibility(View.VISIBLE);
            return;
        }
        // Preserve live controls and alternative engine behaviour.
        int audio=0,text=0;
        if(player!=null&&alternate==null)for(Tracks.Group group:player.getCurrentTracks().getGroups()){
            if(group.getType()==C.TRACK_TYPE_AUDIO)audio+=group.length;
            if(group.getType()==C.TRACK_TYPE_TEXT)text+=group.length;
        }
        if(audioBox!=null)audioBox.setVisibility(audio>1?View.VISIBLE:View.GONE);
        if(subtitleBox!=null)subtitleBox.setVisibility(text>0?View.VISIBLE:View.GONE);
    }
    private void styleTrackRow(Button button,boolean selected){
        StateListDrawable d=new StateListDrawable();
        d.addState(new int[]{android.R.attr.state_focused},shape(0xff543793,9,Color.WHITE));
        d.addState(new int[]{android.R.attr.state_pressed},shape(0xff7147bd,9,0xffbf9cff));
        d.addState(new int[]{},shape(selected?0xff3c2868:0xff201a2d,9,selected?0xffa777ff:0));
        button.setBackground(d);button.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);button.setTextSize(tv?16:13);
        button.setPadding(dp(12),dp(5),dp(12),dp(5));button.setMinimumHeight(dp(48));button.setMinHeight(dp(48));
    }
    private void collectTrackButtons(View node){
        if(node instanceof Button&&node.isEnabled()){Button button=(Button)node;registerTrackButton(button);trackFocusRows.add(button);}
        else if(node instanceof android.view.ViewGroup){android.view.ViewGroup group=(android.view.ViewGroup)node;for(int i=0;i<group.getChildCount();i++)collectTrackButtons(group.getChildAt(i));}
    }
    private Button addTrackRow(LinearLayout rows,String title,boolean selected,boolean enabled,boolean audio,Runnable action){
        Button button=action(title+(selected?"  ✓":""),selected,action);
        button.setAllCaps(false);button.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);
        button.setContentDescription((audio?"Áudio: ":"Legendas: ")+title+(selected?" · selecionada":"")+(enabled?"":" · incompatível"));
        button.setEnabled(enabled);button.setFocusable(enabled);
        styleTrackRow(button,selected);button.setSingleLine(false);
        if(!enabled)button.setAlpha(.55f);
        button.setId(View.generateViewId());
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);
        lp.bottomMargin=dp(4);rows.addView(button,lp);return button;
    }
    private boolean trackSourceUnchanged(ExoPlayer source,DefaultTrackSelector selector,MediaItem item,int generation){
        return player==source&&source!=null&&trackSelector==selector&&selector!=null&&
            generation==episodeGeneration&&java.util.Objects.equals(item,source.getCurrentMediaItem());
    }
    private DefaultTrackSelector.Parameters.Builder applyVodSubtitlePreference(DefaultTrackSelector.Parameters.Builder params){
        String mode=preferences.vodSubtitleMode();
        String language=NativeVodMenu.subtitleLanguage(mode,Locale.getDefault().toLanguageTag());
        return params.clearOverridesOfType(C.TRACK_TYPE_TEXT).setTrackTypeDisabled(C.TRACK_TYPE_TEXT,"off".equals(mode))
            .setPreferredTextLanguage(language.isEmpty()?null:language);
    }
    private void chooseTrack(ExoPlayer source,DefaultTrackSelector selector,MediaItem item,int generation,
                             int type,TrackChoice choice,boolean off){
        if(!trackSourceUnchanged(source,selector,item,generation)){
            Toast.makeText(this,"A reprodução mudou. Abra as faixas novamente.",Toast.LENGTH_SHORT).show();return;
        }
        Tracks.Group active=null;
        if(choice!=null){
            for(Tracks.Group group:source.getCurrentTracks().getGroups())
                if(group.getType()==type&&group.getMediaTrackGroup().equals(choice.group.getMediaTrackGroup())&&
                    choice.index<group.length&&group.isTrackSupported(choice.index)){active=group;break;}
            if(active==null){
                Toast.makeText(this,"Esta faixa não está mais disponível.",Toast.LENGTH_SHORT).show();return;
            }
        }
        DefaultTrackSelector.Parameters.Builder params=selector.buildUponParameters();
        params.clearOverridesOfType(type);
        params.setTrackTypeDisabled(type,off);
        if(active!=null)params.setOverrideForType(new TrackSelectionOverride(active.getMediaTrackGroup(),choice.index));
        if(!live&&type==C.TRACK_TYPE_AUDIO){
            String language=active==null?"":NativeTrackLabels.preferenceLanguage(active.getTrackFormat(choice.index).language);
            preferences.rememberVodAudioLanguage(language);
            params.setPreferredAudioLanguage(language.isEmpty()?null:language);
        }
        if(!live&&type==C.TRACK_TYPE_TEXT){
            String mode=off?"off":active==null?"auto":NativeTrackLabels.preferenceLanguage(active.getTrackFormat(choice.index).language);
            preferences.rememberVodSubtitleMode(mode);
            String language=NativeVodMenu.subtitleLanguage(mode,Locale.getDefault().toLanguageTag());
            params.setPreferredTextLanguage(language.isEmpty()?null:language);
        }
        selector.setParameters(params);
        // No premature success: reopening uses onTracksChanged / the real
        // selected tracks even if a decoder or a source subsequently fails.
    }
    private void chooseNativeVodTrack(ExoPlayer source,DefaultTrackSelector selector,MediaItem item,int generation,
                                      int type,MediaTrackHelper.Choice choice,boolean off){
        if(live||!trackSourceUnchanged(source,selector,item,generation)||variantPending()||episodeSwitchPending||vodReloading){
            Toast.makeText(this,"A reprodução mudou. Abra as faixas novamente.",Toast.LENGTH_SHORT).show();return;
        }
        String mode=off?"off":choice==null?(type==C.TRACK_TYPE_TEXT?"auto":""):
            NativeTrackLabels.preferenceLanguage(choice.getKey().getFormat().language);
        String language=type==C.TRACK_TYPE_AUDIO?mode:NativeVodMenu.subtitleLanguage(mode,Locale.getDefault().toLanguageTag());
        DefaultTrackSelector.Parameters.Builder params=selector.buildUponParameters();
        if(!TrackSelectionManager.configure(params,source.getCurrentTracks(),type,choice,off,language.isEmpty()?null:language)){
            Toast.makeText(this,"Esta faixa não está mais disponível.",Toast.LENGTH_SHORT).show();return;
        }
        if(type==C.TRACK_TYPE_AUDIO)preferences.rememberVodAudioLanguage(mode);
        else preferences.rememberVodSubtitleMode(mode);
        selector.setParameters(params);
        // Model the actual player parameters and renderer-selected tracks, not the clicked row.
        refreshOpenTrackPanel();
    }
    private List<AudioSubtitleDialog.Row> nativeVodRows(int type,ExoPlayer source,DefaultTrackSelector selector,MediaItem item,int generation){
        List<AudioSubtitleDialog.Row> rows=new ArrayList<>();
        if(source==null||selector==null)return rows;
        final boolean audio=type==C.TRACK_TYPE_AUDIO;
        Tracks tracks=source.getCurrentTracks();
        androidx.media3.common.TrackSelectionParameters parameters=source.getTrackSelectionParameters();
        List<MediaTrackHelper.Choice> choices=MediaTrackHelper.choices(tracks,type);
        boolean anySelected=false,anySupported=false;int supported=0;
        for(MediaTrackHelper.Choice choice:choices){anySelected|=choice.getSelected();anySupported|=choice.getSupported();if(choice.getSupported())supported++;}
        boolean override=false;
        for(TrackSelectionOverride o:parameters.overrides.values())if(o.getType()==type){override=true;break;}
        if(audio&&supported>1)rows.add(new AudioSubtitleDialog.Row("audio-auto","Automático",!override&&!anySelected,true,
            ()->chooseNativeVodTrack(source,selector,item,generation,type,null,false)));
        if(!audio){
            // Even without selectable text, an explicit Off is an actual and durable player setting.
            boolean disabled=TrackSelectionManager.disabled(parameters,tracks);
            rows.add(new AudioSubtitleDialog.Row("text-off","Desligadas",disabled,true,
                ()->chooseNativeVodTrack(source,selector,item,generation,type,null,true)));
            if(anySupported)rows.add(new AudioSubtitleDialog.Row("text-auto","Automáticas",
                !override&&!disabled&&!anySelected&&"auto".equals(preferences.vodSubtitleMode()),true,
                ()->chooseNativeVodTrack(source,selector,item,generation,type,null,false)));
        }
        for(MediaTrackHelper.Choice choice:choices){
            String title=choice.getTitle()+(choice.getSupported()?"":" · Incompatível");
            rows.add(new AudioSubtitleDialog.Row(choice.getKey(),title,choice.getSelected(),choice.getSupported(),
                ()->chooseNativeVodTrack(source,selector,item,generation,type,choice,false)));
        }
        return rows;
    }
    private String nativeVodTrackHint(ExoPlayer source,int type){
        boolean audio=type==C.TRACK_TYPE_AUDIO;
        if(source==null||source.getPlaybackState()==Player.STATE_IDLE||
            source.getPlaybackState()==Player.STATE_BUFFERING&&source.getCurrentTracks().isEmpty())return "Identificando…";
        List<MediaTrackHelper.Choice> choices=MediaTrackHelper.choices(source.getCurrentTracks(),type);
        int supported=0;for(MediaTrackHelper.Choice choice:choices)if(choice.getSupported())supported++;
        if(audio)return supported==1?"Apenas 1 faixa de áudio disponível":supported==0?
            (choices.isEmpty()?"Indisponível":"Sem faixa compatível"):"";
        if(supported>0)return "";
        if(!choices.isEmpty())return "Sem faixa compatível";
        JSONObject current=liveHolder==null?null:liveHolder.current();
        return current!=null&&"legendado".equals(current.optString("variant_subtitles"))?
            "Legenda possivelmente incorporada":"Sem legendas selecionáveis";
    }
    private void renderNativeVodTrackRows(ExoPlayer source,DefaultTrackSelector selector,MediaItem item,int generation){
        if(audioSubtitleDialog==null)return;
        audioSubtitleDialog.update(nativeVodRows(C.TRACK_TYPE_AUDIO,source,selector,item,generation),
            nativeVodRows(C.TRACK_TYPE_TEXT,source,selector,item,generation),
            nativeVodTrackHint(source,C.TRACK_TYPE_AUDIO),nativeVodTrackHint(source,C.TRACK_TYPE_TEXT));
    }
    private void refreshTrackFocusLinks(){
        if(audioSubtitleDialog==null||trackCloseButton==null)return;
        Button after=inlineVariantButtons.isEmpty()?trackCloseButton:inlineVariantButtons.get(0);
        audioSubtitleDialog.linkFocus(after);
    }
    private void onNativeTrackRowsChanged(){
        if(audioSubtitleDialog==null||trackPanel==null||!audioSubtitleDialog.getView().isAttachedToWindow())return;
        if(trackTouchSettling){handler.postDelayed(this::onNativeTrackRowsChanged,50);return;}
        trackFocusRows.clear();collectTrackButtons(trackPanel);refreshTrackFocusLinks();
        if(trackInitialFocusPending){
            Button preferred=audioSubtitleDialog.preferredButton();
            if(preferred!=null){trackInitialFocusPending=false;preferred.setFocusableInTouchMode(true);preferred.requestFocus();revealTrackRow(preferred);}
        }
    }
    View trackDialogDecorForTest(){
        return trackPanel;
    }
    private void trackDialog(int type){
        if(stage==null||trackPanel!=null||variantPending()||pipPresenting())return;
        final boolean combined=type==TRACKS_COMBINED;
        final boolean variants=type==TRACKS_VARIANT_CONFIRM;
        final boolean quality=type==TRACKS_QUALITY;
        final boolean zoom=type==TRACKS_LIVE_ZOOM;
        final boolean audio=type==C.TRACK_TYPE_AUDIO;
        trackPanelType=type;
        trackReturnFocus=zoom?fillButton:quality?qualityBox:(combined||variants)?combinedTracksBox:audio?audioBox:subtitleBox;
        final ExoPlayer source=player;final DefaultTrackSelector selector=trackSelector;
        final MediaItem item=source==null?null:source.getCurrentMediaItem();
        final int generation=episodeGeneration;
        trackPanelSnapshot=source==null?null:source.getCurrentTracks();
        trackParamsSnapshot=source==null?null:source.getTrackSelectionParameters();
        trackPanelMedia=item;trackPanelGeneration=generation;trackPanelState=source==null?Player.STATE_IDLE:source.getPlaybackState();
        LinearLayout panel=new LinearLayout(this);panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(18),dp(16),dp(18),dp(14));panel.setBackground(shape(0xff181320,18,0xff503c69));
        panel.addView(label(zoom?"Zoom do ao vivo":variants?"Trocar edição":quality?"Qualidade":combined?"Áudios e legendas":audio?"Áudio":"Legendas",tv?24:20,Color.WHITE,true));
        ScrollView scroll=hiddenScroll();scroll.setFillViewport(false);
        LinearLayout rows=new LinearLayout(this);rows.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(rows);panel.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        Button preferred;
        if(combined&&!live){
            audioSubtitleDialog=new AudioSubtitleDialog(this,tv,this::onNativeTrackRowsChanged);
            rows.addView(audioSubtitleDialog.getView(),new LinearLayout.LayoutParams(-1,-2));
            renderNativeVodTrackRows(source,selector,item,generation);
            trackInitialFocusPending=true;preferred=null;
        }else if(combined){
            LinearLayout columns=new LinearLayout(this);columns.setOrientation(LinearLayout.HORIZONTAL);
            LinearLayout audioRows=new LinearLayout(this),textRows=new LinearLayout(this);
            audioRows.setOrientation(LinearLayout.VERTICAL);textRows.setOrientation(LinearLayout.VERTICAL);
            LinearLayout.LayoutParams left=new LinearLayout.LayoutParams(0,-2,1f);left.rightMargin=dp(16);
            columns.addView(audioRows,left);columns.addView(textRows,new LinearLayout.LayoutParams(0,-2,1f));
            rows.addView(columns,new LinearLayout.LayoutParams(-1,-2));
            preferred=addTrackSection(audioRows,C.TRACK_TYPE_AUDIO,source,selector,item,generation,true);
            Button textPreferred=addTrackSection(textRows,C.TRACK_TYPE_TEXT,source,selector,item,generation,true);
            if(preferred==null)preferred=textPreferred;
        }else preferred=zoom?addLiveZoomSection(rows):quality?addVodQualitySection(rows):variants?addVodVariantSection(rows,type):addTrackSection(rows,type,source,selector,item,generation,false);
        if(combined||quality){
            inlineVariantRows=new LinearLayout(this);inlineVariantRows.setOrientation(LinearLayout.VERTICAL);
            rows.addView(inlineVariantRows,new LinearLayout.LayoutParams(-1,-2));
            startInlineVariantLookup();drawInlineVariantRows(inlineVariantLookup);
        }
        Button close=inlineVariantButton("Concluir","Voltar",false,()->closeTrackPanel(true));
        trackCloseButton=close;if(close.getId()==View.NO_ID)close.setId(View.generateViewId());
        LinearLayout.LayoutParams closeParams=new LinearLayout.LayoutParams(dp(tv?150:120),dp(tv?44:38));closeParams.gravity=Gravity.END;
        panel.addView(close,closeParams);
        trackFocusRows.clear();collectTrackButtons(rows);
        enableTrackRowFocus(close);trackFocusRows.add(close);
        // Keep the menu inside the existing immersive player window.
        // A separately measured Dialog can shift under rotation/system bars.
        final FrameLayout overlay=new FrameLayout(this){
            @Override public boolean dispatchTouchEvent(MotionEvent event){
                int action=event.getActionMasked();
                if(action==MotionEvent.ACTION_DOWN){trackGestureEpoch++;trackTouchSettling=true;}
                boolean handled=super.dispatchTouchEvent(event);
                if(action==MotionEvent.ACTION_UP||action==MotionEvent.ACTION_CANCEL||action==MotionEvent.ACTION_DOWN&&!handled){
                    final int epoch=trackGestureEpoch;
                    // View posts its OnClick callback during super.dispatchTouchEvent.
                    // Flush after that callback, not before it can be removed by a
                    // Media3 refresh or a variant lookup changing the row hierarchy.
                    post(()->{
                        if(trackPanel!=this||trackGestureEpoch!=epoch)return;
                        trackTouchSettling=false;
                        InlineVariantLookup inline=trackInlineDeferred;trackInlineDeferred=null;
                        if(inline!=null)updateInlineVariantRows(inline);
                        if(trackRefreshDeferred){trackRefreshDeferred=false;refreshOpenTrackPanel();}
                    });
                }
                return handled;
            }
            @Override protected void onMeasure(int w,int h){
                FrameLayout.LayoutParams lp=(FrameLayout.LayoutParams)panel.getLayoutParams();
                int maxW=Math.max(1,View.MeasureSpec.getSize(w)-dp(24));
                lp.width=Math.min(dp(combined?660:460),maxW);
                int rowCount=audioSubtitleDialog!=null?audioSubtitleDialog.getRowCount()+inlineVariantButtons.size():trackFocusRows.size()-1;
                int visibleRows=combined?Math.max(3,Math.min(6,(rowCount+1)/2+1)):Math.max(2,Math.min(7,rowCount));
                lp.height=Math.min(dp(100+visibleRows*52),Math.max(1,View.MeasureSpec.getSize(h)-dp(16)));
                super.onMeasure(w,h);
            }
        };
        overlay.setBackgroundColor(0xc9000000);
        overlay.setClickable(true);overlay.setOnClickListener(v->closeTrackPanel(true));
        overlay.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        panel.setClickable(true);panel.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        overlay.addView(panel,new FrameLayout.LayoutParams(1,1,Gravity.CENTER));
        trackPanel=overlay;trackAccessibility.clear();
        for(int i=0;i<stage.getChildCount();i++){
            View sibling=stage.getChildAt(i);
            trackAccessibility.put(sibling,sibling.getImportantForAccessibility());
            sibling.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        }
        stage.addView(overlay,new FrameLayout.LayoutParams(-1,-1));overlay.bringToFront();
        handler.removeCallbacks(hideOsd);
        Button initial=preferred!=null?preferred:trackFocusRows.get(0);
        initial.requestFocus();
        overlay.post(()->{
            if(trackPanel==overlay){
                if(audioSubtitleDialog!=null)onNativeTrackRowsChanged();
                if(audioSubtitleDialog==null||trackInitialFocusPending){initial.requestFocus();revealTrackRow(initial);}
            }
        });
    }
    private Button addTrackSection(LinearLayout rows,int type,ExoPlayer source,DefaultTrackSelector selector,MediaItem item,int generation,boolean heading){
        final boolean audio=type==C.TRACK_TYPE_AUDIO;
        final List<TrackChoice> choices=currentChoices(source,type);
        if(heading){
            TextView section=label(audio?"Áudios":"Legendas",tv?19:16,0xffe1c7ff,true);
            section.setPadding(0,dp(10),0,dp(4));rows.addView(section);
        }
        boolean anySupported=false,anySelected=false;int supported=0;
        for(TrackChoice choice:choices){anySupported|=choice.supported;anySelected|=choice.selected;if(choice.supported)supported++;}
        boolean waiting=source==null||source.getPlaybackState()==Player.STATE_IDLE||
            (source.getPlaybackState()==Player.STATE_BUFFERING&&source.getCurrentTracks().isEmpty());
        if(choices.isEmpty()||!anySupported){
            String hint=waiting?"Identificando…":!choices.isEmpty()?"Sem faixa compatível":audio?"Indisponível":"Sem legendas selecionáveis";
            JSONObject current=liveHolder==null?null:liveHolder.current();
            if(!audio&&!waiting&&current!=null&&"legendado".equals(current.optString("variant_subtitles")))hint="Legenda possivelmente incorporada";
            TextView status=label(hint,tv?15:13,0xffb6abc9,false);status.setPadding(0,dp(6),0,dp(6));rows.addView(status);
        }
        Button preferred=null;
        if(audio&&supported>1)addTrackRow(rows,"Automático",false,true,true,()->{chooseTrack(source,selector,item,generation,type,null,false);closeTrackPanel(true);});
        if(!audio&&anySupported){
            Button off=addTrackRow(rows,"Desligadas",!anySelected,true,false,()->{chooseTrack(source,selector,item,generation,type,null,true);closeTrackPanel(true);});
            if(!anySelected)preferred=off;
            if(!live)addTrackRow(rows,"Automáticas","auto".equals(preferences.vodSubtitleMode())&&anySelected,true,false,()->{chooseTrack(source,selector,item,generation,type,null,false);closeTrackPanel(true);});
        }
        Map<String,Integer> counts=new HashMap<>();
        for(TrackChoice choice:choices)counts.put(choice.label,counts.containsKey(choice.label)?counts.get(choice.label)+1:1);
        for(TrackChoice choice:choices){
            String title=NativeTrackLabels.disambiguate(choice.label,choice.ordinal,counts.get(choice.label)>1);
            if(!choice.supported)title+=" · Incompatível";
            Button button=addTrackRow(rows,title,choice.selected,choice.supported,audio,()->{
                chooseTrack(source,selector,item,generation,type,choice,false);closeTrackPanel(true);
            });
            if(choice.selected&&choice.supported)preferred=button;
        }
        return preferred;
    }
    private boolean trackPanelChanged(){
        if(player==null)return trackPanelSnapshot!=null;
        Tracks actual=player.getCurrentTracks();
        return !java.util.Objects.equals(trackPanelSnapshot,actual)
            ||!java.util.Objects.equals(trackParamsSnapshot,player.getTrackSelectionParameters())
            ||!java.util.Objects.equals(trackPanelMedia,player.getCurrentMediaItem())
            ||episodeGeneration!=trackPanelGeneration
            ||(actual.isEmpty()&&player.getPlaybackState()!=trackPanelState);
    }
    private void refreshOpenTrackPanel(){
        final FrameLayout open=trackPanel;
        if(open==null||trackPanelType==TRACKS_VARIANT_CONFIRM||trackPanelType==TRACKS_LIVE_ZOOM||!trackPanelChanged())return;
        if(trackTouchSettling){trackRefreshDeferred=true;return;}
        final int type=trackPanelType;
        handler.post(()->{
            // A track/READY callback can coincide with ACTION_UP. Android
            // dispatches the ordinary button click asynchronously: don't
            // detach that button until the gesture's posted click settles.
            if(trackPanel!=open||isFinishing()||!trackPanelChanged())return;
            if(trackTouchSettling){trackRefreshDeferred=true;return;}
            if(audioSubtitleDialog!=null&&player!=null&&trackSelector!=null&&
                    episodeGeneration==trackPanelGeneration&&java.util.Objects.equals(trackPanelMedia,player.getCurrentMediaItem())){
                trackPanelSnapshot=player.getCurrentTracks();trackParamsSnapshot=player.getTrackSelectionParameters();trackPanelState=player.getPlaybackState();
                renderNativeVodTrackRows(player,trackSelector,trackPanelMedia,trackPanelGeneration);return;
            }
            View focused=getCurrentFocus();String wanted=focused==null?"":String.valueOf(focused.getContentDescription()).replace(" · selecionada","");
            closeTrackPanel(false);trackDialog(type);
            final FrameLayout replacement=trackPanel;
            if(replacement!=null&&!wanted.isEmpty())replacement.post(()->{
                if(trackPanel!=replacement)return;
                for(Button b:trackFocusRows)if(wanted.equals(String.valueOf(b.getContentDescription()).replace(" · selecionada",""))){b.requestFocus();revealTrackRow(b);break;}
            });
        });
    }
    private void closeTrackPanel(boolean restoreFocus){
        if(trackPanel==null)return;
        FrameLayout old=trackPanel;trackPanel=null;
        trackGestureEpoch++;trackTouchSettling=false;trackRefreshDeferred=false;trackInlineDeferred=null;
        trackPanelSnapshot=null;trackPanelMedia=null;trackParamsSnapshot=null;
        audioSubtitleDialog=null;trackCloseButton=null;trackInitialFocusPending=false;
        inlineVariantRows=null;inlineVariantButtons.clear();
        if(stage!=null)stage.removeView(old);
        for(java.util.Map.Entry<View,Integer> entry:trackAccessibility.entrySet())
            entry.getKey().setImportantForAccessibility(entry.getValue());
        trackAccessibility.clear();trackFocusRows.clear();
        View control=trackReturnFocus;trackReturnFocus=null;
        if(!restoreFocus||isFinishing())return;
        showOsd();
        if(tv&&control instanceof LinearLayout&&((LinearLayout)control).getChildCount()>0)
            ((LinearLayout)control).getChildAt(0).requestFocus();
        else if(tv&&control!=null)control.requestFocus();
    }
    // AOSP View.onTouchEvent suppresses the first tap on an unfocused
    // focusable-in-touch-mode View when ACTION_UP acquires focus. Leave
    // unfocused touchscreen targets in standard Button touch mode; remote
    // navigation explicitly re-enables focus before moving to each row.
    private void enableTrackRowFocus(Button button){
        button.setFocusableInTouchMode(true);
        button.setOnTouchListener((v,event)->{
            if(event.getActionMasked()==MotionEvent.ACTION_DOWN&&!v.isFocused()&&v.isFocusableInTouchMode())
                v.setFocusableInTouchMode(false);
            // Do not consume DOWN/MOVE/UP or CANCEL: ScrollView and Button
            // keep normal drag cancellation, click and accessibility rules.
            return false;
        });
    }
    void revealTrackRow(View target){
        if(target==null||target.getWidth()<=0||target.getHeight()<=0)return;
        target.requestRectangleOnScreen(new android.graphics.Rect(0,0,target.getWidth(),target.getHeight()),true);
        for(android.view.ViewParent parent=target.getParent();parent instanceof View;parent=parent.getParent()){
            if(parent instanceof ScrollView){
                ScrollView scroll=(ScrollView)parent;
                android.graphics.Rect r=new android.graphics.Rect(0,0,target.getWidth(),target.getHeight());
                scroll.offsetDescendantRectToMyCoords(target,r);
                int y=scroll.getScrollY(),top=y+scroll.getPaddingTop(),bottom=y+scroll.getHeight()-scroll.getPaddingBottom();
                if(r.bottom>bottom)scroll.scrollTo(0,y+r.bottom-bottom);
                else if(r.top<top)scroll.scrollTo(0,y+r.top-top);
                break;
            }
        }
    }
    private TextView diagnosticFact(LinearLayout parent,String key){
        LinearLayout row=new LinearLayout(this);row.setOrientation(LinearLayout.HORIZONTAL);row.setGravity(Gravity.CENTER_VERTICAL);row.setPadding(dp(10),dp(7),dp(10),dp(7));row.setBackground(shape(0xcc211a30,8,0xff3e3150));
        row.addView(label(key,tv?14:12,0xffbfb3d1,false),new LinearLayout.LayoutParams(0,-2,1));
        TextView detail=label("—",tv?15:13,Color.WHITE,true);detail.setGravity(Gravity.END);detail.setMaxLines(3);row.addView(detail,new LinearLayout.LayoutParams(0,-2,1.35f));
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.bottomMargin=dp(3);parent.addView(row,lp);return detail;
    }
    private String engineName(){return "vlc".equals(activeEngine)?"VLC":"web".equals(activeEngine)?"Web":"ExoPlayer";}
    private String formatName(){return "auto".equals(activeLiveFormat)?"Origem":NativeRecoveryPolicy.formatLabel(activeLiveFormat);}
    private long measuredDownloadBps(long now){if(alternate==null)return telemetry.downloadBps(now);long bytes=alternate.snapshot().downloadBps;return bytes>0?bytes*8:-1;}
    private String rateLabel(long value){return value<=0?"—":value>=1000000?String.format(Locale.forLanguageTag("pt-BR"),"%.1f Mbps",value/1000000d):Math.round(value/1000d)+" kbps";}
    private String safeDiagnostic(String value){return value==null||value.trim().isEmpty()?"—":value;}
    private String measuredState(){
        if(recovering)return "Reconectando";
        if(failed)return "Indisponível";
        if(alternate!=null&&alternateState!=null)return alternateState.state==NativeAlternateLiveEngine.State.PLAYING?"Reproduzindo":alternateState.state==NativeAlternateLiveEngine.State.PAUSED?"Pausado":alternateState.state==NativeAlternateLiveEngine.State.ERROR?"Indisponível":"Carregando";
        return player==null?"Iniciando":player.getPlaybackState()==Player.STATE_READY?(player.isPlaying()?"Reproduzindo":"Pausado"):player.getPlaybackState()==Player.STATE_BUFFERING?"Carregando":player.getPlaybackState()==Player.STATE_ENDED?"Terminado":"Iniciando";
    }
    private String diagnosticTracks(int type){
        if(player==null||alternate!=null)return "—";
        int total=0,supported=0,selected=0;
        for(Tracks.Group group:player.getCurrentTracks().getGroups())if(group.getType()==type)
            for(int i=0;i<group.length;i++){total++;if(group.isTrackSupported(i))supported++;if(group.isTrackSelected(i))selected++;}
        return total+" detectadas · "+supported+" compatíveis · "+selected+" selecionadas";
    }
    private void diagnosticDialog(){
        android.app.Dialog dialog=new android.app.Dialog(this);dialog.requestWindowFeature(android.view.Window.FEATURE_NO_TITLE);
        LinearLayout panel=new LinearLayout(this);panel.setOrientation(LinearLayout.VERTICAL);panel.setPadding(dp(14),dp(12),dp(14),dp(12));panel.setBackground(shape(0xf2181320,18,0xff604582));
        panel.addView(label("Diagnóstico",tv?23:21,Color.WHITE,true));
        // Keep engine metadata truthful. The app uses Media3 by default, alternate surface only when selected.
        panel.addView(label("Informações reais da transmissão · WhoVision Media3 / alternativas",11,0xffbfb3d1,false));
        ScrollView scroll=hiddenScroll();LinearLayout rows=new LinearLayout(this);rows.setOrientation(LinearLayout.VERTICAL);rows.setPadding(0,dp(9),0,dp(4));scroll.addView(rows);panel.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        String[] keys={"Player","Estado","Vídeo","Áudio","Faixas de áudio","Faixas de legenda","Taxa do vídeo","Download agora","Buffer à frente","Travamentos","Quadros perdidos","Reconexões","Tentativas","Servidor lembrado","Tempo de abertura","Tocando há","Buffer","Tela","Aspecto"};
        java.util.LinkedHashMap<String,TextView> fields=new java.util.LinkedHashMap<>();for(String key:keys)fields.put(key,diagnosticFact(rows,key));
        Runnable update=new Runnable(){public void run(){if(!dialog.isShowing()||isFinishing())return;long now=SystemClock.elapsedRealtime();
            fields.get("Player").setText(engineName()+" · "+(live?formatName():"VOD"));fields.get("Estado").setText(measuredState());
            String videoLabel="—",audioLabel="—",videoRate="—",ahead="—";
            if(alternate!=null&&alternateState!=null){if(alternateState.width>0&&alternateState.height>0)videoLabel=alternateState.width+" × "+alternateState.height;if(alternateState.bufferSeconds>=0)ahead=String.format(Locale.forLanguageTag("pt-BR"),"%.1f s",alternateState.bufferSeconds);}
            else if(player!=null){VideoSize size=player.getVideoSize();Format v=player.getVideoFormat(),a=player.getAudioFormat();
                if(size.width>0&&size.height>0)videoLabel=size.width+" × "+size.height;
                if(v!=null){if(v.codecs!=null)videoLabel=(videoLabel.equals("—")?"":videoLabel+" · ")+v.codecs;if(v.frameRate>0)videoLabel+=" · "+Math.round(v.frameRate)+" fps";videoRate=rateLabel(v.bitrate);}
                if(a!=null)audioLabel=safeDiagnostic(a.language)+(a.codecs==null?"":" · "+a.codecs);
                if(player.getPlaybackState()!=Player.STATE_IDLE)ahead=Math.max(0,player.getTotalBufferedDuration()/1000)+" s";
            }
            fields.get("Vídeo").setText(videoLabel);fields.get("Áudio").setText(audioLabel);fields.get("Faixas de áudio").setText(diagnosticTracks(C.TRACK_TYPE_AUDIO));fields.get("Faixas de legenda").setText(diagnosticTracks(C.TRACK_TYPE_TEXT));fields.get("Taxa do vídeo").setText(videoRate);
            fields.get("Download agora").setText(rateLabel(measuredDownloadBps(now)));fields.get("Buffer à frente").setText(ahead);
            fields.get("Travamentos").setText(String.valueOf(telemetry.stalls()));fields.get("Quadros perdidos").setText(alternate==null?String.valueOf(telemetry.droppedFrames()):alternateState!=null&&alternateState.lostFrames>=0?String.valueOf(alternateState.lostFrames):"—");
            fields.get("Reconexões").setText(telemetry.reconnects()+" · vigia "+telemetry.watchdogs());fields.get("Tentativas").setText(telemetry.attemptLog());
            String memory=liveHolder==null?"":preferences.rememberedLive(liveHolder.session.playlist,liveHolder.current()==null?"":liveHolder.current().optString("media_format",""));
            fields.get("Servidor lembrado").setText(memory.isEmpty()?"—":memory.replace("exo","ExoPlayer").replace("vlc","VLC").replace("web","Web").replace("m3u8","HLS").replace("ts","TS").replace("|"," · "));
            fields.get("Tempo de abertura").setText(telemetry.openingMs()<0?"—":String.format(Locale.forLanguageTag("pt-BR"),"%.1f s",telemetry.openingMs()/1000d));
            fields.get("Tocando há").setText(clock(telemetry.playingMs(now)));fields.get("Buffer").setText(NativePlaybackPrefs.label(activeBuffer));
            android.util.DisplayMetrics dm=getResources().getDisplayMetrics();fields.get("Tela").setText(dm.widthPixels+" × "+dm.heightPixels+" @"+String.format(Locale.ROOT,"%.2f",dm.density));
            fields.get("Aspecto").setText(aspectLabel()+(live?" · "+preferences.liveZoom()+"%":""));handler.postDelayed(this,1000);
        }};
        Button close=action("Fechar",true,dialog::dismiss);panel.addView(close,new LinearLayout.LayoutParams(-1,dp(44)));dialog.setContentView(panel);dialog.setOnDismissListener(d->{handler.removeCallbacks(update);showOsd();});dialog.show();
        if(dialog.getWindow()!=null){dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
            int width=getResources().getDisplayMetrics().widthPixels,height=getResources().getDisplayMetrics().heightPixels;
            dialog.getWindow().setLayout(Math.min(dp(tv?420:375),Math.max(dp(240),width*45/100)),Math.max(dp(225),height-dp(24)));dialog.getWindow().setGravity(Gravity.END|Gravity.CENTER_VERTICAL);}
        update.run();if(tv)close.requestFocus();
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
                controller.setSystemBarsBehavior(
                    WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            }
        } else {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        }
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (focused && validSource
                && !(Build.VERSION.SDK_INT>=26&&isInPictureInPictureMode())) hideBars();
    }

    private boolean actuallyPlaying(){return alternate!=null?alternateState!=null&&alternateState.state==NativeAlternateLiveEngine.State.PLAYING:player!=null&&player.isPlaying();}
    private boolean playingRequested(){return alternate!=null?alternateState==null||alternateState.state!=NativeAlternateLiveEngine.State.PAUSED&&alternateState.state!=NativeAlternateLiveEngine.State.ERROR&&alternateState.state!=NativeAlternateLiveEngine.State.ENDED:player!=null&&player.getPlayWhenReady();}
    private String requestedOutput(){
        if(!live||liveHolder==null||!"xtream".equals(liveHolder.session.mode))return "auto";
        return NativeRecoveryPolicy.normalize(getIntent().getStringExtra("live_output"));
    }
    private String sourceHint(){JSONObject source=qualityCurrent(qualitySwitch)&&qualitySwitch.candidateUrl!=null?(qualitySwitch.rollback?qualitySwitch.previous:qualitySwitch.candidate):liveHolder==null?null:liveSource(liveHolder.index,liveHolder.current());return source==null?"":source.optString("media_format");}
    private String recoveryEngine(){
        if(fixtureMedia!=null)return "exo";String engine=preferences.liveEngine();
        if("auto".equals(engine)&&liveHolder!=null&&liveHolder.current()!=null){
            String memory=preferences.rememberedLive(liveHolder.session.playlist,liveHolder.current().optString("media_format",""));
            if(memory.startsWith("vlc|"))return "vlc";if(memory.startsWith("web|"))return "web";
        }return engine;
    }
    private void recordFrame(){
        long now=SystemClock.elapsedRealtime();if(!telemetry.frame(now))return;
        openingShown=true;telemetry.state(now,false,actuallyPlaying());
        if(preferences.timing())Toast.makeText(this,String.format(Locale.forLanguageTag("pt-BR"),"Aberto em %.1f s",telemetry.openingMs()/1000d),Toast.LENGTH_SHORT).show();
    }
    private MediaItem vodMediaItem(String url,JSONObject source,String explicitMime){
        NativeApi.LiveGrant grant=liveHolder!=null&&!liveHolder.revoked&&liveHolder.current()==source?liveHolder.vodGrant:null;
        return vodMediaItem(url,source,explicitMime,grant);
    }
    private MediaItem vodMediaItem(String url,JSONObject source,String explicitMime,NativeApi.LiveGrant grant){
        String mime=NativeMediaPolicy.vodMime(url,explicitMime,source==null?null:source.optString("mime"),
            source==null?null:source.optString("container_extension"));
        MediaItem.Builder item=new MediaItem.Builder().setUri(Uri.parse(url));
        if(mime!=null)item.setMimeType(mime);
        // Media3's default sidecar merging does not support multi-period DASH.
        // Never guess period count; DASH manifest text tracks still work normally.
        if(grant!=null&&url.equals(grant.url)&&(!"application/dash+xml".equals(mime)||grant.singlePeriodDash))
            item.setSubtitleConfigurations(authorizedSubtitles.configurations(grant.subtitles));
        return item.build();
    }
    private MediaItem mediaItem(String url,String format){
        MediaItem.Builder b=new MediaItem.Builder().setUri(Uri.parse(url));if(qualityCurrent(qualitySwitch)&&qualitySwitch.candidateUrl!=null)b.setMediaId(qualitySwitch.mediaId+(qualitySwitch.rollback?"-rollback":""));if("m3u8".equals(format))b.setMimeType(MimeTypes.APPLICATION_M3U8);else if("ts".equals(format))b.setMimeType("video/mp2t");return b.build();
    }
    private void closeAlternate(Runnable completion){
        NativeAlternateLiveEngine old=alternate;alternate=null;alternateState=null;
        if(old==null){if(altClosing)altCloseWaiters.add(completion);else completion.run();return;}
        altClosing=true;altCloseWaiters.add(completion);View oldView=old.view();if(stage!=null)stage.removeView(oldView);
        old.close(()->{altClosing=false;java.util.ArrayList<Runnable> queued=new java.util.ArrayList<>(altCloseWaiters);altCloseWaiters.clear();for(Runnable next:queued)next.run();});
    }
    /** Same already-authorized MediaItem and decoder; no prepare or seek. */
    private void adoptLiveSurface(String url,String output){
        boolean xtream=liveHolder!=null&&"xtream".equals(liveHolder.session.mode);
        activeLiveFormat=NativeRecoveryPolicy.detectFormat(url,sourceHint());
        recovery=new NativeRecoveryPolicy(true,xtream,true,true,recoveryEngine(),output,activeLiveFormat);
        NativeRecoveryPolicy.Candidate candidate=recovery.current();activeEngine=candidate.engine;liveOutput=candidate.format;
        telemetry.reset(SystemClock.elapsedRealtime(),engineName(),formatName());
        openingStarted=SystemClock.elapsedRealtime();liveAttemptStarted=openingStarted;bufferingSince=0;
        failed=false;recovering=false;view.setVisibility(View.VISIBLE);applyLiveZoom();refreshTrackButtons();refreshOsdClock();
    }
    private void beginLiveSource(String url,String output,boolean first){
        qualitySwitch=null;
        liveTerminalDetail="";liveRejected=false;liveRetryNotBefore=0;setResult(Activity.RESULT_CANCELED);
        if(liveHolder!=null){liveHolder.suppressPreview=false;liveHolder.previewRetryNotBefore=0;}
        boolean xtream=liveHolder!=null&&"xtream".equals(liveHolder.session.mode);
        String hint=fixtureMedia==null?NativeRecoveryPolicy.detectFormat(url,sourceHint()):"auto";
        recovery=new NativeRecoveryPolicy(true,xtream,fixtureMedia==null,fixtureMedia==null,recoveryEngine(),output,hint);
        NativeRecoveryPolicy.Candidate candidate=recovery.current();
        activeEngine=candidate.engine;liveOutput=candidate.format;activeLiveFormat=hint;
        telemetry.reset(SystemClock.elapsedRealtime(),engineName(),formatName());
        openingStarted=SystemClock.elapsedRealtime();openingShown=false;recovering=false;failed=false;bufferingSince=0;
        startLiveCandidate(url,candidate,true);
    }
    private void startLiveCandidate(String url,NativeRecoveryPolicy.Candidate candidate,boolean first){
        int epoch=++engineEpoch;activeEngine=candidate.engine;liveOutput=candidate.format;
        activeLiveFormat=fixtureMedia==null?NativeRecoveryPolicy.detectFormat(url,"auto".equals(candidate.format)?sourceHint():candidate.format):"auto";
        liveAttemptStarted=SystemClock.elapsedRealtime();bufferingSince=liveAttemptStarted;failed=false;recovering=false;
        if(errorCard!=null)errorCard.setVisibility(View.GONE);
        // Ordinary Media3-to-Media3 zaps reuse the prepared player and
        // retain the last frame. Release the decoder only for a real engine switch.
        if(player!=null&&!"exo".equals(candidate.engine)){player.stop();player.clearMediaItems();}
        closeAlternate(()->{
            if(epoch!=engineEpoch||isFinishing()||player==null)return;
            if("exo".equals(candidate.engine)){
                activeBuffer=media3Buffer;view.setVisibility(View.VISIBLE);applyLiveZoom();player.setMediaItem(mediaItem(url,activeLiveFormat));if(player.getPlaybackState()==Player.STATE_IDLE)player.prepare();player.setPlayWhenReady(foreground||resumePlay);return;
            }
            view.setVisibility(View.INVISIBLE);
            try{
                alternate=NativeAlternateLiveEngine.create(this,candidate.engine);if(alternate==null)throw new IllegalStateException("Motor indisponível");
                final NativeAlternateLiveEngine engine=alternate;stage.addView(engine.view(),1,new FrameLayout.LayoutParams(-1,-1));engine.view().setFocusable(true);engine.view().setOnTouchListener((v,event)->playerGestures!=null&&playerGestures.onTouchEvent(event));applyLiveZoom();
                activeBuffer=preferences.effective(true);int[] durations=NativePlaybackPrefs.durations(activeBuffer,true);
                engine.open(url,"m3u8".equals(activeLiveFormat)?"hls":activeLiveFormat,durations[2],event->{
                    if(epoch!=engineEpoch||alternate!=engine||isFinishing())return;
                    alternateState=event;applyLiveZoom();
                    if(event.format!=null&&!"auto".equals(NativeRecoveryPolicy.normalize(event.format)))activeLiveFormat=NativeRecoveryPolicy.normalize(event.format);
                    boolean b=event.state==NativeAlternateLiveEngine.State.BUFFERING||event.state==NativeAlternateLiveEngine.State.CONNECTING;
                    boolean playing=event.state==NativeAlternateLiveEngine.State.PLAYING;
                    if(playing){recordFrame();if(event.displayedFrames>0)completeQuality(qualitySwitch);}telemetry.state(SystemClock.elapsedRealtime(),b,playing);updateLoadingChip();refreshOsdClock();observePlayerPresence();
                    if(event.state==NativeAlternateLiveEngine.State.ERROR||event.state==NativeAlternateLiveEngine.State.ENDED){
                        if("TLS".equals(event.errorCode)||"UNSAFE_URL".equals(event.errorCode)){terminalLive("A origem não é HTTPS segura. Não será tentada por outro motor.",403,0);return;}
                        String cause=event.state==NativeAlternateLiveEngine.State.ENDED?"SOURCE_ENDED":event.errorCode;
                        recoverLive(event.state==NativeAlternateLiveEngine.State.ENDED||event.httpStatus>0||"NETWORK".equals(event.errorCode)?NativeRecoveryPolicy.Fault.NETWORK:NativeRecoveryPolicy.Fault.DECODE,event.httpStatus,false,cause,event.retryAfterSeconds*1000L);
                    }
                });
                if(audioBox!=null)audioBox.setVisibility(View.GONE);if(subtitleBox!=null)subtitleBox.setVisibility(View.GONE);
            }catch(LinkageError|RuntimeException error){recoverLive(NativeRecoveryPolicy.Fault.DECODE,0,false);}
        });
    }
    private int httpStatus(Throwable error){for(Throwable cause=error;cause!=null;cause=cause.getCause()){
        if(cause instanceof androidx.media3.datasource.HttpDataSource.InvalidResponseCodeException)
            return ((androidx.media3.datasource.HttpDataSource.InvalidResponseCodeException)cause).responseCode;
        if(cause instanceof NativeApi.ApiError){NativeApi.ApiError e=(NativeApi.ApiError)cause;return NativeRecoveryPolicy.denied(e.upstream)?e.upstream:e.status;}
    }return 0;}
    private long retryAfterMs(Throwable error){long wait=explicitRetryAfterMs(error);return wait>0?wait:30000L;}
    private long explicitRetryAfterMs(Throwable error){
        for(Throwable cause=error;cause!=null;cause=cause.getCause()){
            if(cause instanceof NativeApi.ApiError)return ((NativeApi.ApiError)cause).retryAfterMs;
            if(cause instanceof androidx.media3.datasource.HttpDataSource.InvalidResponseCodeException){
                java.util.Map<String,java.util.List<String>> fields=((androidx.media3.datasource.HttpDataSource.InvalidResponseCodeException)cause).headerFields;
                if(fields!=null)for(java.util.Map.Entry<String,java.util.List<String>> h:fields.entrySet())
                    if("retry-after".equalsIgnoreCase(h.getKey())&&h.getValue()!=null&&!h.getValue().isEmpty())
                        return NativeRecoveryPolicy.vodRetryDelayMs(h.getValue().get(0));
            }
        }return 0L;
    }
    private void terminalVod(String detail,int status,long delay){
        vodReloading=false;failed=true;vodTerminalDetail=detail;vodTerminalHttp=status;vodRejected=status==401||status==403||status==406||status==409;
        if(status==429||delay>0&&NativeRecoveryPolicy.chooseVodAlternative(status)){
            vodRetryNotBefore=SystemClock.elapsedRealtime()+Math.max(0L,delay);
            handler.postDelayed(this::refreshVodAlternativesAction,Math.max(0L,delay));
        }
        if(loadingChip!=null)loadingChip.setVisibility(View.GONE);
        if(playerPresence!=null)playerPresence.stop();
        if(errorDetail!=null)errorDetail.setText(detail);
        if(errorCard!=null)errorCard.setVisibility(pipPresenting()?View.GONE:View.VISIBLE);
        if(!live){if(vodRejected)cancelVariantLookup();else if(NativeRecoveryPolicy.chooseVodAlternative(status))startInlineVariantLookup();refreshVodAlternativesAction();}
        showOsd();if(tv&&retryButton!=null)retryButton.requestFocus();
    }
    private static final class LiveGrantIssue {
        final int status;final String detail;
        LiveGrantIssue(int status,String detail){this.status=status;this.detail=detail;}
    }
    // Worker thread only. A 404 from an older backend can be a stale
    // revision. Revalidate once, without using old seq against a new list.
    private LiveGrantIssue inspectLiveGrantIssue(NativeLiveSession.Holder holder,Exception error){
        if(!(error instanceof NativeApi.ApiError))return null;
        NativeApi.ApiError e=(NativeApi.ApiError)error;
        if(e.status!=404&&!e.revisionConflict())return null;
        try{
            boolean changed=holder.api.playbackRevisionChanged(holder.session,DeviceMac.resolve(this));
            if(changed||e.revisionConflict())return new LiveGrantIssue(409,"A lista mudou. Volte ao catálogo atualizado e escolha o canal novamente.");
            return new LiveGrantIssue(404,"O canal não está disponível na lista selecionada. Volte ao catálogo.");
        }catch(NativeApi.ApiError validation){return new LiveGrantIssue(validation.status,"Não foi possível confirmar a lista. HTTP "+validation.status+". Volte ao catálogo.");}
        catch(Exception validation){return new LiveGrantIssue(409,"Não foi possível confirmar a revisão da lista. Volte ao catálogo.");}
    }
    private boolean liveThrottled(){if(SystemClock.elapsedRealtime()<liveRetryNotBefore){Toast.makeText(this,"Aguarde o limite temporário da fonte antes de trocar ou tentar novamente.",Toast.LENGTH_LONG).show();return true;}return false;}
    private void terminalLive(String detail){terminalLive(detail,0,0);}
    private void terminalLive(String detail,int status,long delay){
        qualitySwitch=null;
        liveTerminalDetail=detail;liveRejected=status==401||status==403||status==406||status==409;
        if(status==429||delay>0)liveRetryNotBefore=SystemClock.elapsedRealtime()+(delay>0?delay:30000L);
        if(liveHolder!=null){authorizedUrl.remove(liveHolder.index);authorizedAt.remove(liveHolder.index);}
        if(status==409||liveRejected||liveRetryNotBefore>SystemClock.elapsedRealtime()){
            if(liveHolder!=null){liveHolder.suppressPreview=true;liveHolder.previewRetryNotBefore=liveRetryNotBefore;}
            setResult(Activity.RESULT_CANCELED,new Intent()
                .putExtra("catalog_revision_changed",status==409).putExtra("live_suppress_preview",true).putExtra("live_retry_not_before",liveRetryNotBefore));
        }
        recovering=false;failed=true;if(loadingChip!=null)loadingChip.setVisibility(View.GONE);
        if(playerPresence!=null)playerPresence.stop();
        if(alternate!=null)closeAlternate(()->{});if(player!=null){player.pause();player.stop();player.clearMediaItems();}
        if(errorDetail!=null)errorDetail.setText(detail);if(errorCard!=null)errorCard.setVisibility(pipPresenting()?View.GONE:View.VISIBLE);view.setVisibility(View.VISIBLE);showOsd();
        if(tv&&retryButton!=null)retryButton.requestFocus();
    }
    private void recoverLive(NativeRecoveryPolicy.Fault fault,int http,boolean watchdog){recoverLive(fault,http,watchdog,watchdog?"WATCHDOG":"ENGINE_ERROR",0);}
    private void recoverLive(NativeRecoveryPolicy.Fault fault,int http,boolean watchdog,String cause,long retryDelay){
        if(qualityCurrent(qualitySwitch)&&qualitySwitch.candidateUrl!=null){failQuality(qualitySwitch,http,retryDelay);return;}
        if(qualityCurrent(qualitySwitch))qualitySwitch=null;
        if(!live||recovering||failed||recovery==null||liveHolder==null||liveHolder.revoked||fixtureMedia!=null||isFinishing())return;
        String diagnostic=NativeRecoveryPolicy.liveFailureText(http,cause);
        android.util.Log.w("WhoVisionPlayback","stage=live engine="+engineName()+" http="+http+" fault="+fault+" cause="+(cause!=null&&cause.matches("[A-Z][A-Z0-9_]{0,70}")?cause:"UNKNOWN"));
        if(retryDelay>0&&(http==429||http==503)){terminalLive(engineName()+" · "+diagnostic,http,retryDelay);return;}
        NativeRecoveryPolicy.Candidate next=recovery.failure(fault,http);
        if(next==null){terminalLive(engineName()+" · "+diagnostic,http,http==429?30000L:0);return;}
        final NativeLiveSession.Holder holder=liveHolder;final int index=holder.index;final JSONObject item=liveSource(index,holder.current());
        final int mark=++engineEpoch, selection=zapGeneration;recovering=true;bufferingSince=0;
        telemetry.retry(SystemClock.elapsedRealtime(),"exo".equals(next.engine)?"ExoPlayer":next.engine.toUpperCase(Locale.ROOT),NativeRecoveryPolicy.formatLabel(next.format),watchdog);
        Toast.makeText(this,"Reconectando · "+("exo".equals(next.engine)?"ExoPlayer":next.engine.toUpperCase(Locale.ROOT))+" · "+NativeRecoveryPolicy.formatLabel(next.format),Toast.LENGTH_SHORT).show();
        if(playerPresence!=null)playerPresence.stop();if(player!=null){player.stop();player.clearMediaItems();}
        closeAlternate(()->handler.postDelayed(()->{if(mark!=engineEpoch||isFinishing()||holder.revoked)return;
            io.submit(()->{try{
                String url=holder.api.authorize(holder.session,item,next.format);
                handler.post(()->{if(mark!=engineEpoch||selection!=zapGeneration||holder!=liveHolder||index!=holder.index||isFinishing()||holder.revoked)return;cacheAuthorized(index,url);startLiveCandidate(url,next,false);});
            }catch(Exception e){final LiveGrantIssue issue=inspectLiveGrantIssue(holder,e);handler.post(()->{if(mark!=engineEpoch||selection!=zapGeneration||holder!=liveHolder||index!=holder.index||isFinishing())return;recovering=false;int status=httpStatus(e);if(issue!=null){terminalLive(issue.detail,issue.status,0);}else recoverLive(NativeRecoveryPolicy.Fault.NETWORK,status,false,"GRANT_FAILED",explicitRetryAfterMs(e));});}});
        },fault==NativeRecoveryPolicy.Fault.NETWORK?850:250));
    }

    private void initialize() {
        if (!validSource || isFinishing() || player != null) return;
        failed = false;openingStarted=SystemClock.elapsedRealtime();openingShown=false;marathonHandled=false;
        // Reject insecure HLS playlists/segments and downgrade redirects even
        // on API 22, where networkSecurityConfig is not available.
        DefaultHttpDataSource.Factory https = new DefaultHttpDataSource.Factory()
            .setAllowCrossProtocolRedirects(false)
            .setConnectTimeoutMs(10000).setReadTimeoutMs(12000);
        ResolvingDataSource.Factory checked = new ResolvingDataSource.Factory(https, spec -> {
            if (!NativeMediaPolicy.https(spec.uri.toString()))
                throw new IOException("Transmissão não segura");
            return spec;
        });
        AudioAttributes audio = new AudioAttributes.Builder().setUsage(C.USAGE_MEDIA)
            .setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build();
        NativeEmbeddedLive.Handoff handoff=live?NativeLiveSession.claimPreview(liveHolder):null;
        boolean transferred=handoff!=null&&NativeLivePresentation.acceptsHandoff(recoveryEngine(),"")&&handoff.matches(getIntent().getStringExtra("url"))&&handoff.claim(view);
        if(handoff!=null&&!transferred)handoff.discard();
        DefaultTrackSelector selector=transferred?handoff.selector:new DefaultTrackSelector(this);trackSelector=selector;
        // First-generation AFTM officially supports up to 1080p30; prefer AVC
        // and never deliberately choose an out-of-bounds video rendition.
        if(!transferred&&NativeDisplay.firstGenFire(Build.MANUFACTURER,Build.MODEL)){
            selector.setParameters(selector.buildUponParameters().setMaxVideoSize(1920,1080)
                .setMaxVideoFrameRate(30).setPreferredVideoMimeType(MimeTypes.VIDEO_H264)
                .setExceedVideoConstraintsIfNecessary(false)
                .setExceedRendererCapabilitiesIfNecessary(false));
        }
        if(!live){
            String language=preferences.vodAudioLanguage();
            selector.setParameters(applyVodSubtitlePreference(selector.buildUponParameters().setPreferredAudioLanguage(language.isEmpty()?null:language)));
        }
        // Buffer tuned per kind: live starts fast on zap but holds enough to
        // avoid rebuffer flicker; VOD buffers deeper for stable seek/resume.
        media3Buffer=transferred?handoff.bufferProfile:preferences.effective(live);activeBuffer=media3Buffer;int[] buffer=NativePlaybackPrefs.durations(media3Buffer,live);
        DefaultLoadControl loadControl=new DefaultLoadControl.Builder()
            .setBufferDurationsMs(buffer[0],buffer[1],buffer[2],buffer[3])
            .setPrioritizeTimeOverSizeThresholds(true)
            .build();
        DataSource.Factory source=fixtureMedia==null?checked:new DefaultDataSource.Factory(this);
        if(BuildConfig.DEBUG&&previewLiveTestSource!=null&&live)source=previewLiveTestSource;
        if(BuildConfig.DEBUG&&previewVodTestSource!=null&&!live)source=previewVodTestSource;
        if(!live)source=authorizedSubtitles.wrap(source);
        player = transferred?handoff.player:new ExoPlayer.Builder(this,new androidx.media3.exoplayer.DefaultRenderersFactory(this).setEnableDecoderFallback(true)).setTrackSelector(selector)
            .setLoadControl(loadControl)
            .setMediaSourceFactory(new DefaultMediaSourceFactory(source))
            .setAudioAttributes(audio, true)
            .setHandleAudioBecomingNoisy(true)
            .setSeekBackIncrementMs(10000).setSeekForwardIncrementMs(10000).build();
        if(!transferred)view.setPlayer(player);adoptedPreview=transferred;
        player.addAnalyticsListener(new androidx.media3.exoplayer.analytics.AnalyticsListener(){
            @Override public void onRenderedFirstFrame(EventTime e,Object output,long renderTimeMs){if(alternate==null){
                presentationFrames++;recordFrame();
                if(!live&&variantPending()&&e.windowIndex>=0&&e.windowIndex<e.timeline.getWindowCount()){
                    androidx.media3.common.Timeline.Window w=e.timeline.getWindow(e.windowIndex,new androidx.media3.common.Timeline.Window());
                    variantFrame(w.mediaItem.mediaId);
                }
                QualitySwitch q=qualitySwitch;
                if(qualityCurrent(q)&&q.candidateUrl!=null&&e.windowIndex>=0&&e.windowIndex<e.timeline.getWindowCount()){
                    androidx.media3.common.Timeline.Window w=e.timeline.getWindow(e.windowIndex,new androidx.media3.common.Timeline.Window());
                    if((q.mediaId+(q.rollback?"-rollback":"")).equals(w.mediaItem.mediaId))completeQuality(q);
                }
            }}
            @Override public void onBandwidthEstimate(EventTime e,int elapsedMs,long bytes,long bitrate){if(alternate==null)telemetry.transfer(SystemClock.elapsedRealtime(),bytes,elapsedMs);}
            @Override public void onDroppedVideoFrames(EventTime e,int count,long elapsedMs){if(alternate==null)telemetry.dropped(count);}
        });
        player.addListener(new Player.Listener() {
            @Override public void onPlayerError(PlaybackException error) {
                if(alternate!=null||recovering||vodReloading)return;
                if(variantPending()){
                    if(variantChange.tx.phase()!=NativeVodVariantSwitch.Phase.AUTHORIZING){
                        if(variantMediaMatches(variantChange,variantChange.mediaId()))failVodVariant(variantChange,httpStatus(error),explicitRetryAfterMs(error));
                        return;
                    }
                    variantChange=null;refreshEpisodeActions();
                }
                if(qualityCurrent(qualitySwitch)&&qualitySwitch.candidateUrl!=null){failQuality(qualitySwitch,httpStatus(error),explicitRetryAfterMs(error));return;}
                if(live&&fixtureMedia==null&&liveHolder!=null&&!failed){int http=httpStatus(error);NativeRecoveryPolicy.Fault f=error.errorCode>=2000&&error.errorCode<3000?NativeRecoveryPolicy.Fault.NETWORK:NativeRecoveryPolicy.Fault.DECODE;
                    boolean unsafe="ERROR_CODE_IO_CLEARTEXT_NOT_PERMITTED".equals(error.getErrorCodeName());for(Throwable cause=error;cause!=null;cause=cause.getCause())if(cause instanceof javax.net.ssl.SSLException)unsafe=true;
                    if(unsafe){terminalLive("A origem não é HTTPS segura. Não será tentada por outro motor.",403,0);return;}
                    recoverLive(f,http,false,error.getErrorCodeName(),explicitRetryAfterMs(error));return;}
                if (!failed) {
                    int status=httpStatus(error);
                    android.util.Log.w("WhoVisionPlayback","stage=media http="+status+" code="+error.getErrorCodeName());
                    if(!live&&fixtureMedia==null&&liveHolder!=null&&!liveHolder.revoked
                            &&NativeRecoveryPolicy.retryVodHttp(status,vodRetryUsed,explicitRetryAfterMs(error))){
                        vodRetryUsed=true;reload(true);return;
                    }
                    terminalVod(status>0?"Etapa: reprodução · "+NativeRecoveryPolicy.vodHttpMessage(status):
                        "Etapa: reprodução · "+error.getErrorCodeName()+". Não foi possível abrir esta fonte.",status,status==429?retryAfterMs(error):explicitRetryAfterMs(error));
                }
            }
            @Override public void onPlaybackStateChanged(int state) {
                if(state==Player.STATE_READY)refreshOpenTrackPanel();
                // Badge stays AO VIVO/CINEMA; buffering only drives the
                // hysteresis loading chip (no CARREGANDO/AO VIVO flicker).
                if(state==Player.STATE_READY){
                    if(variantPending())variantReady();
                    if(!variantPending()&&!failed)progressSwitching=false;
                    if(!failed&&errorCard!=null)errorCard.setVisibility(View.GONE);
                }
                if(alternate==null)telemetry.state(SystemClock.elapsedRealtime(),state==Player.STATE_BUFFERING&&player.getPlayWhenReady(),player.isPlaying());
                if(state==Player.STATE_ENDED&&live&&alternate==null&&!recovering&&!failed&&fixtureMedia==null&&liveHolder!=null){recoverLive(NativeRecoveryPolicy.Fault.NETWORK,0,false,"SOURCE_ENDED",0);return;}
                if(state==Player.STATE_ENDED&&!live&&!variantPending()&&!marathonHandled&&preferences.marathon()&&episodesCache!=null&&liveHolder!=null){
                    JSONObject next=NativeLiveSession.nextEpisode(episodesCache,liveHolder.current());
                    if(next!=null){marathonHandled=true;publishProgress();handler.post(()->{if(!isFinishing()&&player!=null&&player.getPlaybackState()==Player.STATE_ENDED)playNextEpisode();});}
                }
                updateLoadingChip();refreshOsdClock();observePlayerPresence();
            }
            @Override public void onIsPlayingChanged(boolean isPlaying){if(alternate==null)telemetry.state(SystemClock.elapsedRealtime(),player.getPlaybackState()==Player.STATE_BUFFERING&&player.getPlayWhenReady(),isPlaying);observePlayerPresence();}
            @Override public void onTracksChanged(Tracks tracks) {
                refreshTrackButtons();refreshOpenTrackPanel();
            }
            @Override public void onTrackSelectionParametersChanged(androidx.media3.common.TrackSelectionParameters parameters){
                if(audioSubtitleDialog!=null)refreshOpenTrackPanel();
            }
            @Override public void onVideoSizeChanged(VideoSize size) {
                if(live)applyLiveZoom();
                if(pipPresenting()&&Build.VERSION.SDK_INT>=26){
                    try{setPictureInPictureParams(pipParams());}
                    catch(Exception ignored){}
                }
            }
            @Override public void onPlayWhenReadyChanged(boolean playing, int reason) {
                // UI pause is an immediate cloud checkpoint, not only the timer.
                if (foreground && !playing
                        && reason == Player.PLAY_WHEN_READY_CHANGE_REASON_USER_REQUEST)
                    publishProgress();
                refreshOsdClock();
                if(playing)pokeOsd();else{showOsd();}
            }
        });
        if(live&&!liveTerminalDetail.isEmpty()){failed=true;if(errorDetail!=null)errorDetail.setText(liveTerminalDetail);if(errorCard!=null)errorCard.setVisibility(pipPresenting()?View.GONE:View.VISIBLE);showOsd();return;}
        // A terminal refusal or throttle persists over Activity Stop/Start;
        // do not silently reopen the previously rejected source.
        if(!live&&!vodTerminalDetail.isEmpty()){
            terminalVod(vodTerminalDetail,vodTerminalHttp,Math.max(0L,vodRetryNotBefore-SystemClock.elapsedRealtime()));
            return;
        }
        // On process-local restart while a previous grant was invalidated,
        // request a new valid grant before the old Intent URI can be prepared.
        if(initializedOnce&&liveHolder!=null&&fixtureMedia==null&&freshAuthorized(liveHolder.index)==null){
            reload();return;
        }
        String startUrl=fixtureMedia;
        if(startUrl==null&&liveHolder!=null)startUrl=freshAuthorized(liveHolder.index);
        if(startUrl==null)startUrl=getIntent().getStringExtra("url");
        if(live&&transferred){adoptLiveSurface(startUrl,requestedOutput());}
        else if(live){beginLiveSource(startUrl,requestedOutput(),true);}
        else{
            activeEngine="exo";activeLiveFormat="auto";telemetry.reset(SystemClock.elapsedRealtime(),"ExoPlayer","VOD");
            player.setMediaItem(vodMediaItem(startUrl,liveHolder==null?null:liveHolder.current(),getIntent().getStringExtra("mime")));player.setPlaybackSpeed(playbackSpeed);
            if(saved>0)player.seekTo(saved);player.setPlayWhenReady(false);player.prepare();
        }
        // Returning after Stop with an expired authorized URL: re-authorize
        // instead of replaying a dead link (position is preserved).
        if(initializedOnce&&liveHolder!=null&&fixtureMedia==null
                &&freshAuthorized(liveHolder.index)==null)reload();
        initializedOnce=true;
        if (tv) {
            showOsd();
            if(playButton!=null)playButton.requestFocus();
        }
    }

    @Override protected void onStart() {
        super.onStart();
        if (Build.VERSION.SDK_INT > 23) initialize();
    }

    @Override protected void onResume() {
        super.onResume();
        if (Build.VERSION.SDK_INT <= 23) initialize();
        boolean pip=pipPresenting();
        if(!pip){wasInPip=false;forceLandscape();hideBars();relaxOrientationDelayed();}
        if (player == null) return;
        foreground = true;
        startInlineVariantLookup();
        if(alternate!=null){if(resumePlay)alternate.resume();else alternate.pause();}else player.setPlayWhenReady(resumePlay);
        observePlayerPresence();
        handler.removeCallbacks(checkpoint);
        handler.postDelayed(checkpoint, CHECKPOINT_MS);
        if(!pip){applyLiveZoom();if(failed&&errorCard!=null)errorCard.setVisibility(View.VISIBLE);showOsd();}
    }

    @Override protected void onPause() {
        if(liveQualityWindow!=null){android.app.Dialog dialog=liveQualityWindow;liveQualityWindow=null;dialog.setOnDismissListener(null);dialog.dismiss();}
        closeTrackPanel(false);foreground = false;
        handler.removeCallbacks(checkpoint);
        boolean pip=pipPresenting();
        if (player != null) {
            resumePlay=variantPending()&&progressSwitching?variantChange.tx.checkpoint().play:playingRequested();
            publishProgress();
            if(!pip){if(alternate!=null)alternate.pause();else player.pause();telemetry.state(SystemClock.elapsedRealtime(),false,false);}
        }
        if(!pip&&playerPresence!=null)playerPresence.stop();
        if(pip){handler.postDelayed(checkpoint,CHECKPOINT_MS);hidePipChrome();observePlayerPresence();}
        // Fire OS 5/API 22 has limited decoder resources. Release during
        // pause, not only Stop, following Media3's older-device lifecycle.
        if (Build.VERSION.SDK_INT <= 23) release();
        super.onPause();
    }

    @Override protected void onStop() {
        // Android pauses a VISIBLE PiP Activity, it does not stop it.
        // A shell dismissal invokes onStop before the pinned-mode field
        // is necessarily updated; isInPictureInPictureMode() may still
        // report true here. Always release an invisible decoder.
        final boolean stoppedPip=wasInPip||pipPresenting();
        pipEntering=false;
        release();
        super.onStop();
        if(stoppedPip&&!isChangingConfigurations()){
            // Only after the decoder is released, retire this exact owner.
            // A stopped pinned task must not retain the catalogue's guard
            // while Android completes its asynchronous task removal.
            if(!isFinishing())finish();
            NativeLiveSession.Holder stopped=liveHolder;
            if(stopped!=null){liveHolder=null;NativeLiveSession.clear(stopped);}
        }
    }

    private void observePlayerPresence(){
        if(playerPresence==null||player==null||liveHolder==null)return;
        boolean pip=pipPresenting();
        if((!foreground&&!pip)||failed||recovering||vodReloading||(!live&&progressSwitching)){playerPresence.stop();return;}
        String state;
        if(alternate!=null){if(alternateState==null||alternateState.state==NativeAlternateLiveEngine.State.ERROR||alternateState.state==NativeAlternateLiveEngine.State.ENDED||alternateState.state==NativeAlternateLiveEngine.State.CLOSED){playerPresence.stop();return;}
            state=actuallyPlaying()?"playing":alternateState.state==NativeAlternateLiveEngine.State.PAUSED?"paused":"buffering";
        }else{if(player.getPlaybackState()==Player.STATE_ENDED||player.getPlaybackState()==Player.STATE_IDLE){playerPresence.stop();return;}state=player.isPlaying()?"playing":player.getPlaybackState()==Player.STATE_BUFFERING?"buffering":"paused";}
        long pos=live?-1:Math.max(0,player.getCurrentPosition()),duration=live?-1:player.getDuration();
        playerPresence.observe(live?NativePlayerPresence.Surface.FULLSCREEN:NativePlayerPresence.Surface.VOD,liveHolder.current(),state,pos,duration>0?duration:-1);
    }
    private void release() {
        closeTrackPanel(false);cancelVariantLookup();
        handler.removeCallbacks(checkpoint);engineEpoch++;recovering=false;closeAlternate(()->{});
        qualitySwitch=null;zapGeneration++;if(!live){episodeGeneration++;episodeSwitchPending=false;vodReloading=false;}
        if(playerPresence!=null)playerPresence.stop();
        if (player != null) {
            if(variantChange!=null){
                if(progressSwitching){NativeVodVariantSwitch.Checkpoint cp=variantChange.tx.checkpoint();saved=cp.positionMs;lastDuration=cp.durationMs;resumePlay=cp.play;
                    authorizedUrl.remove(variantChange.holder.index);authorizedAt.remove(variantChange.holder.index);variantRestoreOnResume=true;}
                variantChange=null;
            }
            publishProgress();
            view.setPlayer(null);
            player.release();
            player = null;
            authorizedSubtitles.clear();
        }
        progressSwitching=false;
    }

    private void publishProgress() {
        if(player==null||live||progressSwitching||liveHolder!=null&&liveHolder.revoked)return;
        long duration=player.getDuration();
        if(!NativeMediaPolicy.validProgress(live,player.isCurrentMediaItemSeekable(),duration))return;
        JSONObject actual=liveHolder==null?null:NativeLiveSession.progressItem(liveHolder.session,liveHolder.current());
        // Process-local holder may be absent after process recreation:
        // the original receiver identity is the only permitted fallback.
        // If a holder exists but cannot produce a canonical identity, fail closed.
        if(liveHolder!=null&&actual==null)return;
        saved=NativeMediaPolicy.position(player.getCurrentPosition(),duration);
        lastDuration=duration;
        long sequence=++progressSequence;
        Intent result=new Intent().putExtra("position_ms",saved)
            .putExtra("duration_ms",lastDuration).putExtra("progress_sequence",sequence);
        if(actual!=null)result.putExtra("playing_item",actual.toString());
        setResult(Activity.RESULT_OK,result);
        long now=SystemClock.elapsedRealtime();
        if(progressReceiver!=null&&(saved!=lastSentPosition||lastDuration!=lastSentDuration||now-lastSentAt>=1000L)){
            lastSentPosition=saved;lastSentDuration=lastDuration;lastSentAt=now;
            Bundle progress=new Bundle();
            progress.putLong("position_ms",saved);
            progress.putLong("duration_ms",lastDuration);
            progress.putLong("progress_sequence",sequence);
            if(actual!=null)progress.putString("playing_item",actual.toString());
            try{progressReceiver.send(Activity.RESULT_OK,progress);}
            catch(RuntimeException ignored){}
        }
    }

    private void togglePlay() {
        if(player==null||variantPending())return;
        if(alternate!=null){if(playingRequested())alternate.pause();else if(failed)reload();else alternate.resume();showOsd();return;}
        if (player.getPlayWhenReady()) {
            player.pause();
        } else {
            if (failed) { reload(); return; }
            player.play();
        }
        showOsd();
    }

    private void seek(boolean forward, int repeats) {
        if(variantPending())return;
        long now = SystemClock.elapsedRealtime();
        if (repeats > 0 && now - lastSeekAt < 180L) return;
        lastSeekAt = now;
        // Segurar D-pad/tecla de mídia acelera o passo (10s -> 60s);
        // toque simples continua sendo o salto de 10s de sempre.
        long step = NativeLiveSession.seekStepMs(repeats);
        seekBy(forward ? step : -step);
    }
    private void doubleTapSeek(boolean forward){
        long now=SystemClock.elapsedRealtime();
        int side=forward?1:-1;
        // Duplo toque repetido do mesmo lado acumula: +10s, +20s, +30s…
        if(side==doubleTapSide&&now-lastDoubleTapAt<900L)doubleTapCount++;
        else doubleTapCount=1;
        doubleTapSide=side;lastDoubleTapAt=now;
        long step=NativeLiveSession.doubleTapStepMs(doubleTapCount);
        seekBy(forward?step:-step);
    }
    private void seekBy(long deltaMs){
        if(player==null||live||!player.isCurrentMediaItemSeekable())return;
        long duration=player.getDuration();
        if(duration>0){
            long target=NativeLiveSession.seekTarget(
                player.getCurrentPosition(),deltaMs,duration);
            player.seekTo(target);
            showSeekTarget(target,deltaMs);
        }else if(deltaMs>0)player.seekForward();
        else player.seekBack();
        refreshOsdClock();
    }

    @Override public boolean dispatchKeyEvent(KeyEvent key) {
        if(trackPanel!=null){
            int code=key.getKeyCode();boolean down=key.getAction()==KeyEvent.ACTION_DOWN;
            if(code==KeyEvent.KEYCODE_BACK||code==KeyEvent.KEYCODE_ESCAPE){
                if(!down)closeTrackPanel(true);return true;
            }
            int count=trackFocusRows.size();
            if(count==0)return true;
            int current=trackFocusRows.indexOf(getCurrentFocus());
            if(audioSubtitleDialog!=null&&audioSubtitleDialog.contains(getCurrentFocus())&&
                (code==KeyEvent.KEYCODE_DPAD_LEFT||code==KeyEvent.KEYCODE_DPAD_RIGHT||code==KeyEvent.KEYCODE_DPAD_UP||code==KeyEvent.KEYCODE_DPAD_DOWN)){
                if(down){View focused=getCurrentFocus();int id=code==KeyEvent.KEYCODE_DPAD_LEFT?focused.getNextFocusLeftId():
                    code==KeyEvent.KEYCODE_DPAD_RIGHT?focused.getNextFocusRightId():code==KeyEvent.KEYCODE_DPAD_UP?focused.getNextFocusUpId():focused.getNextFocusDownId();
                    View next=id==View.NO_ID?null:trackPanel.findViewById(id);
                    if(next instanceof Button&&next.isEnabled()){next.setFocusableInTouchMode(true);next.requestFocus();revealTrackRow(next);}
                }return true;
            }
            if(audioSubtitleDialog!=null&&code==KeyEvent.KEYCODE_DPAD_UP&&getCurrentFocus()!=null&&
                (getCurrentFocus()==trackCloseButton||!inlineVariantButtons.isEmpty()&&getCurrentFocus()==inlineVariantButtons.get(0))){
                if(down){int id=getCurrentFocus().getNextFocusUpId();View next=id==View.NO_ID?null:trackPanel.findViewById(id);
                    if(next instanceof Button&&next.isEnabled()){next.setFocusableInTouchMode(true);next.requestFocus();revealTrackRow(next);return true;}}
            }
            if(code==KeyEvent.KEYCODE_DPAD_LEFT||code==KeyEvent.KEYCODE_DPAD_RIGHT){
                if(down&&getCurrentFocus()!=null){
                    View target=android.view.FocusFinder.getInstance().findNextFocus(trackPanel,getCurrentFocus(),code==KeyEvent.KEYCODE_DPAD_LEFT?View.FOCUS_LEFT:View.FOCUS_RIGHT);
                    if(target instanceof Button&&trackFocusRows.contains(target)){target.setFocusableInTouchMode(true);target.requestFocus();revealTrackRow(target);}
                }
                return true;
            }
            if(code==KeyEvent.KEYCODE_DPAD_UP||code==KeyEvent.KEYCODE_DPAD_DOWN||code==KeyEvent.KEYCODE_TAB){
                if(down){
                    int delta=(code==KeyEvent.KEYCODE_DPAD_UP||(code==KeyEvent.KEYCODE_TAB&&key.isShiftPressed()))?-1:1;
                    Button target=trackFocusRows.get(current<0?0:(current+delta+count)%count);
                    target.setFocusableInTouchMode(true);target.requestFocus();revealTrackRow(target);
                }
                return true;
            }
            if(code==KeyEvent.KEYCODE_DPAD_CENTER||code==KeyEvent.KEYCODE_ENTER||code==KeyEvent.KEYCODE_NUMPAD_ENTER){
                if(down&&key.getRepeatCount()==0){interceptedDpadKey=code;trackFocusRows.get(current<0?0:current).performClick();}
                return true;
            }
            return true;
        }
        if (player != null) {
            int code = key.getKeyCode(), repeats = key.getRepeatCount();
            boolean down = key.getAction() == KeyEvent.ACTION_DOWN;
            if("guia".equals(panelKind)&&guideList!=null&&guideList.hasFocus()&&(code==KeyEvent.KEYCODE_DPAD_LEFT||code==KeyEvent.KEYCODE_DPAD_RIGHT)){if(down&&repeats==0)cycleGuideCategory(code==KeyEvent.KEYCODE_DPAD_LEFT?-1:1);return true;}
            if(down&&(code==KeyEvent.KEYCODE_DPAD_LEFT||code==KeyEvent.KEYCODE_DPAD_RIGHT
                    ||code==KeyEvent.KEYCODE_DPAD_UP||code==KeyEvent.KEYCODE_DPAD_DOWN
                    ||code==KeyEvent.KEYCODE_DPAD_CENTER))pokeOsd();
            // A hidden-OSD key-down may reveal the OSD. Consume its matching
            // key-up rather than activating the now focused button twice.
            if (code == interceptedDpadKey) {
                if (!down) interceptedDpadKey = KeyEvent.KEYCODE_UNKNOWN;
                else if (code == KeyEvent.KEYCODE_DPAD_LEFT
                        || code == KeyEvent.KEYCODE_DPAD_RIGHT)
                    seek(code == KeyEvent.KEYCODE_DPAD_RIGHT, repeats);
                return true;
            }
            switch (code) {
                case KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE:
                    if (down && repeats == 0) togglePlay();
                    return true;
                case KeyEvent.KEYCODE_MEDIA_PLAY:
                    if (down && repeats == 0 && !playingRequested()) togglePlay();
                    return true;
                case KeyEvent.KEYCODE_MEDIA_PAUSE:
                    if (down && repeats == 0 && playingRequested()) togglePlay();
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
                    if (live&&liveHolder!=null&&!osdVisible
                            &&(code==KeyEvent.KEYCODE_DPAD_UP
                                ||code==KeyEvent.KEYCODE_DPAD_DOWN)) {
                        if(down&&repeats==0)zap(code==KeyEvent.KEYCODE_DPAD_UP?1:-1);
                        return true;
                    }
                    if (!osdVisible&&(code==KeyEvent.KEYCODE_DPAD_UP
                            ||code==KeyEvent.KEYCODE_DPAD_DOWN
                            ||code==KeyEvent.KEYCODE_DPAD_LEFT
                            ||code==KeyEvent.KEYCODE_DPAD_RIGHT
                            ||code==KeyEvent.KEYCODE_DPAD_CENTER
                            ||code==KeyEvent.KEYCODE_ENTER)) {
                        if(down&&repeats==0){
                            interceptedDpadKey=code;
                            if(tv&&(code==KeyEvent.KEYCODE_DPAD_CENTER
                                    ||code==KeyEvent.KEYCODE_ENTER))togglePlay();
                            else{
                                showOsd();
                                if(tv){
                                    if(code==KeyEvent.KEYCODE_DPAD_UP&&episodeActionPanel!=null
                                        &&episodeActionPanel.getVisibility()==View.VISIBLE){
                                        if(nextEpisodeButton.getVisibility()==View.VISIBLE)nextEpisodeButton.requestFocus();
                                        else if(skipOpeningButton.getVisibility()==View.VISIBLE)skipOpeningButton.requestFocus();
                                    }else if(playButton!=null)playButton.requestFocus();
                                    else if(guideButton!=null)guideButton.requestFocus();
                                }
                                if(!live&&(code==KeyEvent.KEYCODE_DPAD_LEFT
                                        ||code==KeyEvent.KEYCODE_DPAD_RIGHT))
                                    seek(code==KeyEvent.KEYCODE_DPAD_RIGHT,repeats);
                            }
                        }
                        return true;
                    }
            }
        }
        return super.dispatchKeyEvent(key);
    }

    @Override public void onBackPressed() {
        if(trackPanel!=null){closeTrackPanel(true);return;}
        if(guidePanel!=null&&guidePanel.getVisibility()==View.VISIBLE){
            closePanels();return;
        }
        if(osdVisible&&tv){handler.removeCallbacks(hideOsd);setOsdVisible(false);return;}
        publishProgress();
        super.onBackPressed();
    }

    @Override protected void onSaveInstanceState(Bundle out) {
        if (player != null && !live && !progressSwitching) {
            long duration = player.getDuration();
            if (NativeMediaPolicy.validProgress(false,
                    player.isCurrentMediaItemSeekable(), duration)) {
                saved = NativeMediaPolicy.position(player.getCurrentPosition(), duration);
                lastDuration = duration;
            }
        }
        out.putLong("position", saved);
        out.putLong("duration", lastDuration);
        out.putLong("progress_sequence",progressSequence);
        out.putBoolean("switched_vod",hasSwitchedVod);
        out.putBoolean("manual_opening_used",manualOpeningUsed);
        out.putBoolean("resume_play",
            variantPending()&&progressSwitching?variantChange.tx.checkpoint().play:foreground && player != null ? playingRequested() : resumePlay);
        out.putBoolean("fill_screen", fillScreen);
        out.putFloat("playback_speed", playbackSpeed);
        super.onSaveInstanceState(out);
    }

    @Override protected void onDestroy() {
        if(liveQualityWindow!=null){android.app.Dialog dialog=liveQualityWindow;liveQualityWindow=null;dialog.setOnDismissListener(null);dialog.dismiss();}
        handler.removeCallbacksAndMessages(null);
        release();
        if(playerPresence!=null){playerPresence.close();playerPresence=null;}
        if(liveHolder!=null){if(!isFinishing())liveHolder.onReleased=null;NativeLiveSession.clear(liveHolder);}
        liveHolder=null;
        if(guideTask!=null)guideTask.cancel(true);guideWork.shutdownNow();variantDiscovery.shutdownNow();if(guideImages!=null)guideImages.close();io.shutdownNow();
        progressReceiver = null;
        super.onDestroy();
    }
}
