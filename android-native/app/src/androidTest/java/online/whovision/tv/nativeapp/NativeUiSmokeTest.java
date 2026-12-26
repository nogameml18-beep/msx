package online.whovision.tv.nativeapp;

import android.app.Instrumentation;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Rect;

import android.view.View;
import android.view.ViewGroup;
import android.widget.GridView;
import android.widget.TextView;
import android.webkit.WebView;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import androidx.test.uiautomator.By;
import androidx.test.uiautomator.UiDevice;
import androidx.test.uiautomator.UiObject2;
import androidx.test.uiautomator.Until;
import android.app.UiModeManager;
import java.util.concurrent.atomic.AtomicReference;
import org.json.*;
import org.junit.*;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;

/**
 * Executes the actual Activity, layout, category selector and catalogue using
 * a debug-only in-process fixture. No production session, artwork or playback.
 * Device profiles are configured by the emulator job.
 */
@RunWith(AndroidJUnit4.class)
public final class NativeUiSmokeTest {
    private static final String TOKEN="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
    private static final String REV="0123456789abcdef0123456789abcdef";
    private static final String ACCOUNT="fedcba9876543210fedcba9876543210";
    private Instrumentation instrumentation;
    private Context target;
    private UiDevice ui;
    private NativeMainActivity activity;
    @Rule public final org.junit.rules.TestName testName=new org.junit.rules.TestName();
    private final AtomicReference<Throwable> failure=new AtomicReference<>();
    // A real entitlement has a fixed expiry timestamp. Returning now+2 days
    // on every status refresh simulated a new expiry every second and reopened
    // the legitimate notice on return from PiP, despite acknowledging it.
    private final long fixtureClock=System.currentTimeMillis()/1000L;
    private final long fixtureLicenseExpiry=fixtureClock+2*86400L;
    private final long fixtureListExpiry=fixtureClock+3*86400L;
    private volatile String chosenCategory="";
    private volatile String activeRevision=REV;
    private volatile boolean staleRejected=false;
    private final java.util.concurrent.atomic.AtomicInteger macOpens=new java.util.concurrent.atomic.AtomicInteger(),statusChecks=new java.util.concurrent.atomic.AtomicInteger();
    private final java.util.concurrent.atomic.AtomicInteger startupCatalogRequests=new java.util.concurrent.atomic.AtomicInteger();
    private volatile boolean temporaryProfileWaitSent=false;
    private volatile boolean stalePresenceRejected=false;
    private volatile boolean claimedFreshProfile=false;
    private final java.util.concurrent.atomic.AtomicInteger artworkRequests=new java.util.concurrent.atomic.AtomicInteger();
    private volatile String lastFixtureRoute="";
    private volatile String fixtureInstallationProof="";
    private volatile boolean holdActivationCheck,slowStartupStatus,holdPartialIndex,holdLivePage;
    private final java.util.concurrent.atomic.AtomicInteger failedLivePages=new java.util.concurrent.atomic.AtomicInteger();
    private final java.util.concurrent.atomic.AtomicInteger startupStatusFailure=new java.util.concurrent.atomic.AtomicInteger();
    private final java.util.concurrent.atomic.AtomicInteger catalogWhilePartial=new java.util.concurrent.atomic.AtomicInteger();
    private volatile boolean updatedHome;
    private volatile boolean holdResumeWrite;
    private final java.util.concurrent.atomic.AtomicInteger detailFixtureAttempts=new java.util.concurrent.atomic.AtomicInteger();
    private final java.util.concurrent.atomic.AtomicInteger liveGrants=new java.util.concurrent.atomic.AtomicInteger(),liveMediaOpens=new java.util.concurrent.atomic.AtomicInteger();
    private final java.util.concurrent.CountDownLatch resumeWriteStarted=new java.util.concurrent.CountDownLatch(1);
    private final java.util.concurrent.CountDownLatch resumeWriteRelease=new java.util.concurrent.CountDownLatch(1);
    private final java.util.List<Long> heldCheckTimes=java.util.Collections.synchronizedList(new java.util.ArrayList<>());

    @Before public void setup() {
        instrumentation=InstrumentationRegistry.getInstrumentation();
        target=instrumentation.getTargetContext();
        ui=UiDevice.getInstance(instrumentation);
        new NativeTokenStore(target).clear();
        // Reset notice history once between independent synthetic tests.
        target.getSharedPreferences("wv_expiry_notice",Context.MODE_PRIVATE).edit().clear().commit();
        NativeImages.installTestArtwork(url->{
            boolean wide=url.contains("wide");int w=wide?960:480,h=wide?540:720;
            android.graphics.Bitmap bitmap=android.graphics.Bitmap.createBitmap(w,h,android.graphics.Bitmap.Config.ARGB_8888);
            android.graphics.Canvas canvas=new android.graphics.Canvas(bitmap);
            android.graphics.Paint brush=new android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG);
            int hue=Math.abs(url.hashCode())%360;brush.setColor(android.graphics.Color.HSVToColor(new float[]{hue,.52f,.75f}));canvas.drawRect(0,0,w,h,brush);
            brush.setColor(0x90202034);canvas.drawCircle(w*.70f,h*.30f,w*.30f,brush);canvas.drawRect(0,h*.72f,w,h,brush);
            brush.setColor(android.graphics.Color.WHITE);brush.setTextSize(wide?26:18);brush.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
            canvas.drawText("WHOVISION",w*.08f,h*.82f,brush);brush.setTextSize(13);canvas.drawText("FIXTURE",w*.08f,h*.90f,brush);return bitmap;
        });
        NativeMainActivity.installTestTransport((path,body,bearer)->{
            try{return fixture(path,body,bearer);}catch(NativeApi.ApiError expected){throw expected;}catch(Throwable error){failure.compareAndSet(null,error);throw new java.io.IOException("Fixture contract error",error);}
        });
        Intent launch=new Intent(target,NativeMainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK);
        boolean isolateScrollFixture=android.os.Build.VERSION.SDK_INT>=29
            &&"tablet".equals(InstrumentationRegistry.getArguments().getString("wvExpectedShape",""))
            &&"backgroundHomeRefreshKeepsVerticalPosition".equals(testName.getMethodName());
        if(isolateScrollFixture){
            // This test starts with a real authentication/catalogue request,
            // but does not test video. Skip using the normal Activity Back
            // action after onCreate and before onResume allocates a decoder.
            // The dedicated startup and every other journey keep actual video.
            android.app.Application app=(android.app.Application)target.getApplicationContext();
            java.util.concurrent.atomic.AtomicBoolean skipped=new java.util.concurrent.atomic.AtomicBoolean();
            android.app.Application.ActivityLifecycleCallbacks isolate=new android.app.Application.ActivityLifecycleCallbacks(){
                @Override public void onActivityCreated(android.app.Activity a,android.os.Bundle state){}
                @Override public void onActivityStarted(android.app.Activity a){}
                @Override public void onActivityResumed(android.app.Activity a){}
                @Override public void onActivityPaused(android.app.Activity a){}
                @Override public void onActivityStopped(android.app.Activity a){}
                @Override public void onActivitySaveInstanceState(android.app.Activity a,android.os.Bundle state){}
                @Override public void onActivityDestroyed(android.app.Activity a){}
                @Override public void onActivityPostCreated(android.app.Activity a,android.os.Bundle state){
                    if(a.getClass()!=NativeMainActivity.class||skipped.get())return;
                    try{
                        java.lang.reflect.Field field=NativeMainActivity.class.getDeclaredField("startupIntro");
                        field.setAccessible(true);NativeStartupIntro intro=(NativeStartupIntro)field.get(a);
                        assertNotNull("Normal startup has begun",intro);
                        assertFalse("Isolate before allocating a video decoder",intro.isPlaying());
                        assertFalse("No intro frame should precede the scroll test",intro.hasFirstFrame());
                        a.onBackPressed();
                        assertNull("Normal startup skip completed",field.get(a));
                        skipped.set(true);
                        android.util.Log.i("WV_UiFixture","Tablet background Home scroll isolated before intro decoder; normal auth retained");
                    }catch(ReflectiveOperationException e){throw new AssertionError(e);}
                }
            };
            instrumentation.runOnMainSync(()->app.registerActivityLifecycleCallbacks(isolate));
            try{activity=(NativeMainActivity)instrumentation.startActivitySync(launch);}
            finally{instrumentation.runOnMainSync(()->app.unregisterActivityLifecycleCallbacks(isolate));}
            assertTrue("Scroll fixture used the normal startup skip before resume",skipped.get());
        }else{
            activity=(NativeMainActivity)instrumentation.startActivitySync(launch);
            // Skip the intro for unrelated catalogue tests so the brief waiting
            // state remains observable; the dedicated test below plays it fully.
            if(ui.wait(Until.hasObject(By.desc("Abertura WhoVision, toque ou OK para pular")),2500))ui.pressBack();
        }
    }

    @After public void teardown() {
        resumeWriteRelease.countDown();
        if(activity!=null)instrumentation.runOnMainSync(activity::finish);
        instrumentation.waitForIdleSync();
        NativeMainActivity.installTestTransport(null);NativeImages.installTestArtwork(null);NativeEmbeddedLive.installTestSource(null);NativePlayerActivity.installTestLiveSource(null);
        new NativeTokenStore(target).clear();
    }

    @Test public void premiumOtaShowsOneRealPercentThenVerificationAndReady()throws Exception{
        final java.util.concurrent.atomic.AtomicReference<NativeUpdateDialog> shown=new java.util.concurrent.atomic.AtomicReference<>();
        try{
            instrumentation.runOnMainSync(()->{
                NativeUpdateDialog card=new NativeUpdateDialog(activity,NativeUpdatePresentation.Stage.DOWNLOAD,
                    "2.0.25","2.0.26",100000000,null,null,null,"Cancelar",null,null);
                shown.set(card);card.show();card.update(NativeUpdatePresentation.Stage.DOWNLOAD,68000000,100000000);
            });
            assertTrue(ui.wait(Until.hasObject(By.text("Baixando atualização")),5000));
            assertEquals("Exactly one genuine percentage",1,ui.findObjects(By.text("68%")).size());
            UiObject2 value=ui.findObject(By.text("68%"));assertNotNull(value);
            android.graphics.Rect bounds=value.getVisibleBounds();
            assertTrue("Download value fits screen",bounds.width()>0&&bounds.height()>0&&bounds.left>=0&&bounds.top>=0&&
                bounds.right<=ui.getDisplayWidth()&&bounds.bottom<=ui.getDisplayHeight());
            instrumentation.runOnMainSync(()->shown.get().update(NativeUpdatePresentation.Stage.VERIFY,100000000,100000000));
            assertTrue(ui.wait(Until.hasObject(By.text("Verificando segurança")),5000));
            assertFalse(ui.hasObject(By.text("68%")));assertFalse(ui.hasObject(By.text("100%")));
            instrumentation.runOnMainSync(()->{
                shown.get().dialog.dismiss();
                NativeUpdateDialog card=new NativeUpdateDialog(activity,NativeUpdatePresentation.Stage.READY,
                    "2.0.25","2.0.26",100000000,null,null,null,"Continuar",null,null);
                shown.set(card);card.show();
            });
            assertTrue(ui.wait(Until.hasObject(By.text("Atualização pronta")),5000));
            assertTrue(ui.hasObject(By.textContains("assinatura verificados")));
            assertFalse(ui.hasObject(By.text("100%")));
        }finally{
            if(shown.get()!=null)instrumentation.runOnMainSync(()->shown.get().dialog.dismiss());
        }
    }

    @Test public void privateOtaPromptIsOptionalAndDeclineIsPerVersion()throws Exception{
        android.content.SharedPreferences prefs=target.getSharedPreferences("wv_native_update",Context.MODE_PRIVATE);
        prefs.edit().clear().commit();
        int flags=android.os.Build.VERSION.SDK_INT>=28?android.content.pm.PackageManager.GET_SIGNING_CERTIFICATES:android.content.pm.PackageManager.GET_SIGNATURES;
        android.content.pm.PackageInfo installed=target.getPackageManager().getPackageInfo(target.getPackageName(),flags);
        android.content.pm.Signature[] signatures=android.os.Build.VERSION.SDK_INT>=28?installed.signingInfo.getApkContentsSigners():installed.signatures;
        byte[][] certs=new byte[signatures.length][];
        for(int n=0;n<certs.length;n++)certs[n]=signatures[n].toByteArray();
        String signer=NativeUpdatePolicy.signerSha(certs);
        int next=BuildConfig.VERSION_CODE+1;
        JSONObject offer=NativeApi.json("channel",NativeUpdatePolicy.CHANNEL,"packageName",target.getPackageName(),
            "versionCode",next,"versionName","2.0.99-native-preview-debug","apkUrl",NativeUpdatePolicy.APK,
            "sha256","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "signerSha256",signer,"sizeBytes",1024,"available",true,"updateAvailable",true,"mandatory",false);
        AtomicReference<NativeUpdater> ref=new AtomicReference<>();
        java.util.concurrent.atomic.AtomicBoolean safeScreen=new java.util.concurrent.atomic.AtomicBoolean(false);
        try{
            instrumentation.runOnMainSync(()->{
                NativeUpdater updater=new NativeUpdater(activity,()->TOKEN,safeScreen::get);ref.set(updater);
                updater.pause();
                try{updater.offerFixture(offer);}catch(Exception e){throw new AssertionError(e);}
            });
            assertFalse("Never pop a dialog in background",ui.hasObject(By.text("Nova versão do WhoVision")));
            instrumentation.runOnMainSync(()->ref.get().resume());
            assertFalse("No modal while embedded video is active",ui.hasObject(By.text("Nova versão do WhoVision")));
            instrumentation.runOnMainSync(()->{safeScreen.set(true);ref.get().showWhenReady();});
            assertTrue(ui.wait(Until.hasObject(By.text("Nova versão do WhoVision")),5000));
            instrumentation.runOnMainSync(()->{safeScreen.set(false);ref.get().showWhenReady();});
            assertTrue(ui.wait(Until.gone(By.text("Nova versão do WhoVision")),5000));
            assertEquals(0,prefs.getInt("declined",0));
            instrumentation.runOnMainSync(()->{safeScreen.set(true);ref.get().showWhenReady();});
            assertTrue(ui.wait(Until.hasObject(By.text("Nova versão do WhoVision")),5000));
            assertTrue(ui.hasObject(By.textContains("2.0.99")));
            assertFalse("Build suffix is display-only",ui.hasObject(By.textContains("2.0.99-native-preview-debug")));
            assertEquals("2.0.99-native-preview-debug",offer.optString("versionName"));
            UiObject2 positive=ui.findObject(By.res("android","button1")),negative=ui.findObject(By.res("android","button2"));
            assertNotNull(positive);assertNotNull(negative);
            assertTrue("Atualizar agora".equalsIgnoreCase(positive.getText()));
            assertTrue("Continuar".equalsIgnoreCase(negative.getText()));negative.click();
            assertTrue(ui.wait(Until.gone(By.text("Nova versão do WhoVision")),5000));
            assertEquals(next,prefs.getInt("declined",-1));
            instrumentation.runOnMainSync(()->{try{ref.get().offerFixture(offer);}catch(Exception e){throw new AssertionError(e);}});
            assertFalse("Same declined version must not pop up",ui.hasObject(By.text("Nova versão do WhoVision")));
            JSONObject newer=new JSONObject(offer.toString()).put("versionCode",next+1);
            instrumentation.runOnMainSync(()->{try{ref.get().offerFixture(newer);}catch(Exception e){throw new AssertionError(e);}});
            assertTrue("Different version is offered",ui.wait(Until.hasObject(By.text("Nova versão do WhoVision")),5000));
        }finally{
            if(ref.get()!=null)instrumentation.runOnMainSync(()->ref.get().close());
            prefs.edit().clear().commit();
        }
    }

    private JSONObject row(String kind,int seq,String name) {
        return NativeApi.json("kind",kind,"seq",seq,"id",String.valueOf(seq),"name",name,"category","ação|test","year","2026","adult",false,
            "thumb","https://image.tmdb.org/t/p/w342/wv_fixture_"+kind+"_"+seq+".jpg",
            "backdrop","https://image.tmdb.org/t/p/w780/wv_fixture_wide_"+kind+"_"+seq+".jpg");
    }
    private JSONArray rows(String kind) {
        JSONArray a=new JSONArray();
        for(int i=1;i<=12;i++)a.put(row(kind,i,kind.equals("movie")?"Filme de teste "+i:kind.equals("series")?"Série de teste "+i:"Canal de teste "+i));
        return a;
    }
    private JSONObject fixture(String path,JSONObject b,String bearer) throws Exception {
        lastFixtureRoute=path;
        if(path.startsWith("/api/device/catalog/")){startupCatalogRequests.incrementAndGet();if(holdPartialIndex&&b!=null&&activeRevision.equals(b.optString("version")))catalogWhilePartial.incrementAndGet();}
        if(path.equals("/api/android/device/session")){
            assertNotNull(b);String proof=b.optString("installation_proof");
            assertTrue("Installation proof must be present",NativeApi.BEARER.matcher(proof).matches());
            if("check".equals(b.optString("action"))){
                if(holdActivationCheck){heldCheckTimes.add(android.os.SystemClock.elapsedRealtime());throw new NativeApi.ApiError(409,"session_active");}
                return NativeApi.json("state","ready");
            }
            if("bind_installation".equals(b.optString("action"))){
                assertEquals(TOKEN,b.optString("token"));assertEquals(fixtureInstallationProof,proof);
                return NativeApi.json("ok",true);
            }
            assertEquals("open",b.optString("action"));
            if(macOpens.incrementAndGet()==1)fixtureInstallationProof=proof;
            else if(!fixtureInstallationProof.equals(proof))throw new NativeApi.ApiError(409,"session_active");
            return NativeApi.json("token",TOKEN,"mac",b.getString("native_mac"),"code","ABCDEF1234");
        }
        if(path.equals("/api/device/status")){
            int injected=startupStatusFailure.getAndSet(0);
            if(injected!=0)throw new NativeApi.ApiError(injected,"");
            if(slowStartupStatus)Thread.sleep(1800L);
            assertEquals(TOKEN,b.optString("token"));
            if(statusChecks.get()==0){
                assertEquals(BuildConfig.VERSION_NAME,b.optString("app_version"));
                assertTrue("The platform must report an authenticated installed version",
                    "android_mobile".equals(b.optString("platform"))||"android_tv".equals(b.optString("platform")));
            }
            boolean first=statusChecks.incrementAndGet()==1;
            if(first||stalePresenceRejected&&!temporaryProfileWaitSent){if(!first)temporaryProfileWaitSent=true;
                return NativeApi.json("status","active","catalog_v3",false,"catalog_state","loading","playlist_linked",true,"playlist_status","importing","code","ABCDEF1234","expires",fixtureLicenseExpiry);}
            return NativeApi.json("status","active","catalog_v3",true,"revision",activeRevision,"catalog_mode","m3u","code","ABCDEF1234","expires",fixtureLicenseExpiry,"playlist_status",holdPartialIndex?"ready_partial":"ready_complete","items_count",holdPartialIndex?330477:14,"playlist_exp_date",String.valueOf(fixtureListExpiry));
        }
        if(path.equals("/api/device/player-presence")){assertEquals(TOKEN,bearer);assertFalse(b.has("token"));return NativeApi.json("ok",true);}
        if(path.startsWith("/api/device/profile-cloud")){
            assertEquals(TOKEN,bearer);
            if(path.endsWith("/presence")){
                if(!activeRevision.equals(b.optString("version"))){stalePresenceRejected=true;throw new NativeApi.ApiError(409,"","","Lista alterada; atualize o catálogo",0);}
                if("claim".equals(b.optString("action")))claimedFreshProfile=true;
                return NativeApi.json("active",true,"in_use",false);
            }
            JSONArray profileRows=new JSONArray().put(NativeApi.json("kind","profile","profile","principal","key","","value",NativeApi.json("name","Principal","avatar",1),"updated_at",100));
            if(holdResumeWrite&&b!=null&&b.optJSONArray("changes")!=null) {
                JSONObject change=b.getJSONArray("changes").getJSONObject(0);
                assertEquals("progress",change.getString("kind"));assertEquals("principal",change.getString("profile"));
                assertEquals(99,change.getJSONObject("item").getInt("seq"));
                assertEquals(24.5,change.getJSONObject("value").getDouble("position"),.001);
                resumeWriteStarted.countDown();
                assertTrue("Release the held progress write after checking immediate UI",resumeWriteRelease.await(15,java.util.concurrent.TimeUnit.SECONDS));
                profileRows.put(NativeApi.json("kind","progress","profile","principal","key","fixture-progress-99",
                    "item",change.getJSONObject("item"),"value",change.getJSONObject("value"),"updated_at",101));
            }
            return NativeApi.json("account",ACCOUNT,"records",profileRows,"conflicts",new JSONArray());
        }
        assertNotNull(b);assertEquals(TOKEN,b.optString("token"));if(!activeRevision.equals(b.optString("version"))){staleRejected=true;throw new NativeApi.ApiError(400,"","","Lista alterada; atualize o catálogo",0);}
        if(path.equals("/api/device/catalog/home")){
            JSONArray data=rows(b.optString("kind"));
            if(updatedHome)for(int i=0;i<data.length();i++)data.getJSONObject(i).put("name","Atualizado "+data.getJSONObject(i).optString("name"));
            return NativeApi.json("items",data,"shelves",NativeApi.json("top",new JSONArray().put("1").put("2").put("3"),"hero_candidates",new JSONArray().put("1")));
        }
        if(path.equals("/api/device/catalog/vod-browse")){
            String kind=b.optString("kind");
            if("Busca teste".equalsIgnoreCase(b.optString("query"))){if("movie".equals(kind))Thread.sleep(700);return NativeApi.json("total",1,"items",new JSONArray().put(row(kind,99,"movie".equals(kind)?"Filme Encontrado":"Série Encontrada")));}
            JSONArray groups=new JSONArray().put(NativeApi.json("id","ação|test","name","Ação","count",12,"cat_key","chave-categoria"));
            for(int i=1;i<=23;i++)groups.put(NativeApi.json("id","category"+i,"name","Categoria teste "+i,"count",12,"cat_key","chave"+i));
            String category=b.optString("category","");int offset=b.optInt("offset",0);if(offset==0)chosenCategory=category;
            if(category.isEmpty()&&offset==12)return NativeApi.json("total",16,"catalog_total",288,"categories",groups,"next",14,"items",new JSONArray().put(row(kind,13,("movie".equals(kind)?"Filme":"Série")+" de teste 13")).put(row(kind,14,("movie".equals(kind)?"Filme":"Série")+" de teste 14")));
            if(category.isEmpty()&&offset==14)return NativeApi.json("total",16,"catalog_total",288,"categories",groups,"items",new JSONArray().put(row(kind,15,("movie".equals(kind)?"Filme":"Série")+" de teste 15")).put(row(kind,16,("movie".equals(kind)?"Filme":"Série")+" de teste 16")));
            JSONArray items=rows(kind);if("series".equals(kind)){JSONObject missing=items.optJSONObject(0);missing.remove("thumb");missing.remove("backdrop");missing.put("poster_source","none");missing.put("artwork_pending",true);}
            return NativeApi.json("total",category.isEmpty()?16:12,"catalog_total",288,"categories",groups,"items",items,"next",category.isEmpty()?12:null);
        }
        if(path.equals("/api/device/catalog/summary"))return NativeApi.json("groups",new JSONArray().put(NativeApi.json("kind","live","id","ação|test","name","Ação","count",12,"cat_key","chave-categoria")).put(NativeApi.json("kind","live","id","esportes","name","Futebol e esportes","count",1,"cat_key","esportes-real")));
        if(path.equals("/api/device/catalog/page")){if(holdLivePage&&"live".equals(b.optString("kind"))){failedLivePages.incrementAndGet();throw new NativeApi.ApiError(500,"");}if("Busca teste".equalsIgnoreCase(b.optString("query")))return NativeApi.json("items",new JSONArray().put(row("live",91,"Canal Encontrado HD")).put(row("live",92,"Canal Encontrado FHD")));if("esportes".equals(b.optString("category")))return NativeApi.json("count",1,"items",new JSONArray().put(row("live",42,"Canal esportivo de teste")));if(b.optInt("after",0)==12)return NativeApi.json("total",14,"count",2,"items",new JSONArray().put(row("live",101,"Canal de teste 1 HD")).put(row("live",13,"Canal de teste 13")));JSONArray first=rows("live");first.put(0,row("live",1,"Canal de teste 1 UHD"));return NativeApi.json("total",14,"count",12,"next",12,"items",first);}
        if(path.equals("/api/device/catalog/play")&&NativeEmbeddedLive.hasTestSource()){liveGrants.incrementAndGet();return NativeApi.json("url","https://fixture.invalid/live/presentation.mp4");}
        if(path.equals("/api/device/catalog/epg"))return NativeApi.json("programs",new JSONArray().put(NativeApi.json("title","Guia de teste","start",1700000000,"end",4102444800L)));
        if(path.equals("/api/device/movie/details")||path.equals("/api/device/msx/series/details")){if(b.optBoolean("artwork_only")){artworkRequests.incrementAndGet();return NativeApi.json("poster","https://image.tmdb.org/t/p/w342/wv_fixture_recovered_series.jpg","poster_source","tmdb_fallback");}if(b.optInt("seq")==998){
            int attempt=detailFixtureAttempts.incrementAndGet();
            if(attempt==2)return NativeApi.json("overview","Sinopse real recuperada","cast","[{\"name\":\"Ator real\"}]");
            return NativeApi.json("overview","","cast",new JSONArray());
        }return NativeApi.json("overview","Sinopse de teste autorizada");}
        if(path.equals("/api/device/catalog/episodes"))return NativeApi.json("episodes",new JSONArray().put(NativeApi.json("kind","series","seq",23,"name","Episódio de teste","season",1,"episode",1)));
        throw new AssertionError("Unexpected fixture route: "+path);
    }

    private void screenshot(String label) {
        instrumentation.waitForIdleSync();
        assertTrue("safe screenshot label",label.matches("[a-z]+"));
        // Gradle uninstalls the test application before returning. The shell
        // capture survives that uninstall, including on API22 where UTP
        // does not supply an additionalTestOutputDir. Fixture data only.
        try (java.io.InputStream out=new android.os.ParcelFileDescriptor.AutoCloseInputStream(
                instrumentation.getUiAutomation().executeShellCommand("screencap -p /data/local/tmp/wv-native-ui-"+label+".png"))) {
            byte[] buffer=new byte[1024];while(out.read(buffer)!=-1){}
        } catch(java.io.IOException e){throw new AssertionError("Screenshot capture failed",e);}
    }

    private boolean remoteDevice(){return "tv".equals(InstrumentationRegistry.getArguments().getString("wvExpectedShape",""))||target.getPackageManager().hasSystemFeature("android.software.leanback");}
    private void clickText(String value) {
        UiObject2 object=ui.wait(Until.findObject(By.textContains(value)),12000);
        assertNotNull("UI element not visible: "+value,object);
        object.click();
    }
    private void focusRemoteButton(String label,boolean prefix){
        // Use accessibility focus only to establish the test's starting
        // control; selection is a real remote CENTER key, never a tap.
        android.view.accessibility.AccessibilityNodeInfo root=instrumentation.getUiAutomation().getRootInActiveWindow();
        assertNotNull("Active window",root);
        boolean focused=false;
        try{
            for(android.view.accessibility.AccessibilityNodeInfo node:root.findAccessibilityNodeInfosByText(label)){
                try{String name=node.getText()!=null?node.getText().toString():node.getContentDescription()==null?"":node.getContentDescription().toString();if(
                    (prefix?name.startsWith(label):name.contains(label))&&node.isFocusable()&&node.isEnabled()){
                    focused=node.isFocused()||node.performAction(android.view.accessibility.AccessibilityNodeInfo.ACTION_FOCUS);
                    if(focused)break;
                }}finally{node.recycle();}
            }
        }finally{root.recycle();}
        assertTrue("Remote control must focus "+label,focused);
        assertFocusedRemoteControl(label,prefix);
    }
    private void assertFocusedRemoteControl(String label,boolean prefix){
        boolean text=ui.wait(Until.hasObject(prefix?By.textStartsWith(label).focused(true):By.textContains(label).focused(true)),1500);
        boolean desc=text||ui.wait(Until.hasObject(prefix?By.descStartsWith(label).focused(true):By.descContains(label).focused(true)),2500);
        assertTrue("Expected real focused control "+label,desc);
    }
    private void activateRemoteButton(String label,boolean prefix){
        focusRemoteButton(label,prefix);
        assertTrue("Remote CENTER "+label,ui.pressDPadCenter());
        instrumentation.waitForIdleSync();
    }
    private void activateTab(String label){
        if(!remoteDevice()){clickText(label);return;}
        // The actual Activity's nav receives remote events. Other reset
        // points establish focus without invoking click or changing tab.
        activateRemoteButton(label,false);
    }
    private GridView findGrid(View v) {
        assertFalse("WebView must never render native UI",v instanceof WebView);
        if(v instanceof TextView)assertFalse("Text is selectable in native UI",((TextView)v).isTextSelectable());
        if(v instanceof GridView)return (GridView)v;
        if(v instanceof ViewGroup)for(int i=0;i<((ViewGroup)v).getChildCount();i++){
            GridView grid=findGrid(((ViewGroup)v).getChildAt(i));if(grid!=null)return grid;
        }
        return null;
    }
    private void awaitGrid(String stage) {
        // Home and Films deliberately share real title names. Waiting only
        // for "Filme de teste 1" can match the previous Home while the
        // legacy TV is still processing the navigation click.
        final long deadline=android.os.SystemClock.elapsedRealtime()+12000;
        final boolean[] ready={false};
        do {
            instrumentation.runOnMainSync(()->{
                GridView g=findGrid(activity.getWindow().getDecorView());
                ready[0]=g!=null&&g.getCount()>0&&g.getWidth()>0&&g.getHeight()>0&&g.getChildCount()>0;
            });
            if(ready[0])return;
            android.os.SystemClock.sleep(75);
        }while(android.os.SystemClock.elapsedRealtime()<deadline);
        assertTrue("Native grid must actually mount after "+stage+"; last fixture route="+lastFixtureRoute,ready[0]);
    }
    private void assertGrid() {
        awaitGrid("navigation");
        instrumentation.runOnMainSync(()->{
            GridView g=findGrid(activity.getWindow().getDecorView());
            assertNotNull("Native GridView required",g);
            int dp=activity.getResources().getConfiguration().screenWidthDp;
            UiModeManager mode=(UiModeManager)activity.getSystemService(Context.UI_MODE_SERVICE);
            boolean tv=(mode!=null&&mode.getCurrentModeType()==Configuration.UI_MODE_TYPE_TELEVISION)||activity.getPackageManager().hasSystemFeature("android.software.leanback");
            int content=tv?dp-28-(NativeReplicaB.useSidebar(true,dp)?NativeReplicaB.sidebarWidthDp(dp)+10:0):dp;
            assertEquals("Same responsive column rule as Web",NativeWebLayout.catalogColumns(content,tv),g.getNumColumns());
            assertTrue("Grid is visible",g.getWidth()>0&&g.getHeight()>0);
            assertTrue("Items present",g.getCount()>0);
            Rect bounds=new Rect();assertTrue(g.getGlobalVisibleRect(bounds));
            assertTrue("Grid lies inside content",bounds.width()<=ui.getDisplayWidth()&&bounds.height()<=ui.getDisplayHeight());
            View first=g.getChildAt(0);
            if(first instanceof ViewGroup&&((ViewGroup)first).getChildCount()>=2){
                View poster=((ViewGroup)first).getChildAt(0),caption=((ViewGroup)first).getChildAt(1);
                assertTrue("Visible 2:3 poster",poster.getWidth()>0&&Math.abs(poster.getHeight()-poster.getWidth()*1.5f)<=2);
                assertTrue("Caption is below real cover",caption.getTop()>=poster.getBottom()&&caption.getHeight()>0);
            }
        });
    }

    private void assertGridSelection(int expected,String reason){
        instrumentation.runOnMainSync(()->{
            GridView g=findGrid(activity.getWindow().getDecorView());
            assertNotNull(g);assertTrue(reason+" (focus="+g.hasFocus()+", selected="+g.getSelectedItemPosition()+")",
                g.hasFocus()&&g.getSelectedItemPosition()==expected);
        });
    }

    private NativeHeroSwipe findHero(View v){if(v instanceof NativeHeroSwipe)return (NativeHeroSwipe)v;if(v instanceof ViewGroup){ViewGroup group=(ViewGroup)v;for(int i=0;i<group.getChildCount();i++){NativeHeroSwipe h=findHero(group.getChildAt(i));if(h!=null)return h;}}return null;}
    @Test public void authorizedNativeJourney() throws Exception {
        // The opening window has a dark background before Activity content is drawn.
        android.util.TypedValue splash=new android.util.TypedValue();instrumentation.runOnMainSync(()->{int attr=android.os.Build.VERSION.SDK_INT>=31?android.R.attr.windowSplashScreenBackground:android.R.attr.windowBackground;assertTrue(activity.getTheme().resolveAttribute(attr,splash,true));assertEquals(0xff09090e,splash.data);});
        // On startup the actual cloud profile dialog appears from fixture.
        String expectedShape=InstrumentationRegistry.getArguments().getString("wvExpectedShape","");
        assertTrue("MAC claimed once and temporary first status shows synchronization",ui.wait(Until.hasObject(By.text("Atualizando sua lista")),12000));
        boolean pickerReady=ui.wait(Until.hasObject(By.text("Quem está assistindo?")),28000);
        assertEquals("Do not lose the granted bearer or reopen the MAC",1,macOpens.get());assertTrue(statusChecks.get()>=2);
        screenshot("profile");
        assertTrue("Profile picker after authorized startup; route="+lastFixtureRoute+"; fixture error="+failure.get()+"; foreground="+ui.getCurrentPackageName(),pickerReady);
        assertTrue("Initial profile fetched",ui.wait(Until.hasObject(By.text("Principal")),12000));
        // Simulate panel publishing a new revision while the picker is open.
        // The first click must transparently revalidate and claim the new revision.
        activeRevision="11111111111111111111111111111111";
        clickText("Principal");
        assertTrue("Real subscription expiry notice",ui.wait(Until.hasObject(By.text("Validade da assinatura")),12000));clickText("Entendi");
        assertTrue("Stale presence must have been refused",stalePresenceRejected);
        assertTrue("Must really claim profile on fresh revision",claimedFreshProfile);
        assertTrue("Active revision refresh returned temporary waiting",temporaryProfileWaitSent);
        assertEquals("Profile recovery retained installation proof",1,macOpens.get());
        boolean railVisible=ui.wait(Until.hasObject(By.text("TOP 10 FILMES")),5000);
        if(!railVisible&&!remoteDevice()){
            // The requested taller hero can place the first rail below the fold
            // on short phones; verify it is reachable by actual vertical scrolling.
            assertTrue("Premium hero must be rendered",ui.wait(Until.hasObject(By.descStartsWith("Assistir")),12000));
            screenshot("home");
            int w=ui.getDisplayWidth(),h=ui.getDisplayHeight();
            assertTrue(ui.swipe(w/2,h*76/100,w/2,h*32/100,25));
            railVisible=ui.wait(Until.hasObject(By.text("TOP 10 FILMES")),8000);
            assertTrue(ui.swipe(w/2,h*32/100,w/2,h*76/100,28));
        }
        assertTrue("Home rail not rendered or reachable below the feature",railVisible);
        if("tv".equals(expectedShape))assertTrue("TV profile must render in landscape",ui.getDisplayWidth()>ui.getDisplayHeight());
        assertTrue("Hero action with real fixture artwork",ui.wait(Until.hasObject(By.descStartsWith("Assistir")),12000));
        screenshot("home");
        if(!remoteDevice()){
            final Rect r=new Rect();final String[] before={""};instrumentation.runOnMainSync(()->{NativeHeroSwipe h=findHero(activity.getWindow().getDecorView());assertNotNull(h);assertTrue(h.getGlobalVisibleRect(r));before[0]=h.getContentDescription().toString();});
            int y=r.top+r.height()/3;assertTrue(ui.swipe(r.left+r.width()*4/5,y,r.left+r.width()/5,y,18));
            instrumentation.waitForIdleSync();instrumentation.runOnMainSync(()->{NativeHeroSwipe h=findHero(activity.getWindow().getDecorView());assertNotNull(h);assertNotEquals("Horizontal swipe must change selected hero",before[0],h.getContentDescription().toString());});
        }
        if(!remoteDevice()){
            UiObject2 search=ui.wait(Until.findObject(By.desc("Buscar em todo o catálogo")),5000);assertNotNull(search);search.click();
            UiObject2 field=ui.wait(Until.findObject(By.desc("Pesquisar filme, série ou canal")),5000);assertNotNull(field);field.setText("Busca teste");
            assertTrue("Series results appear from typing, without pressing a button",ui.wait(Until.hasObject(By.text("Séries 1")),8000));
            assertTrue("Movie filter shows backend total",ui.wait(Until.hasObject(By.text("Filmes 1")),8000));
            assertTrue("Live quality variants count as one station",ui.wait(Until.hasObject(By.text("Ao vivo 1")),8000));
            clickText("Filmes 1");assertTrue(ui.wait(Until.hasObject(By.text("Filme Encontrado")),8000));screenshot("search");
            UiObject2 closeSearch=ui.wait(Until.findObject(By.desc("Voltar da pesquisa")),4000);assertNotNull(closeSearch);closeSearch.click();
            search=ui.wait(Until.findObject(By.desc("Buscar em todo o catálogo")),5000);assertNotNull(search);search.click();
            assertTrue("Recent query is retained for this profile",ui.wait(Until.hasObject(By.textContains("Busca teste")),5000));
            closeSearch=ui.wait(Until.findObject(By.desc("Voltar da pesquisa")),4000);assertNotNull(closeSearch);closeSearch.click();
        }
        if(remoteDevice()){
            activateRemoteButton("Buscar em todo o catálogo",false);
            UiObject2 field=ui.wait(Until.findObject(By.desc("Pesquisar filme, série ou canal")),5000);assertNotNull(field);field.setText("Busca teste");
            assertTrue("TV search responds to typed text",ui.wait(Until.hasObject(By.text("Séries 1")),10000));
            assertTrue(ui.wait(Until.hasObject(By.text("Filmes 1")),8000));
            activateRemoteButton("Filmes 1",false);assertTrue(ui.wait(Until.hasObject(By.text("Filme Encontrado")),8000));screenshot("search");
            activateRemoteButton("Voltar da pesquisa",false);
            focusRemoteButton("Início",false);
            assertTrue(ui.pressDPadRight()); assertFocusedRemoteControl("Ao vivo",false);
            assertTrue(ui.pressDPadRight()); assertFocusedRemoteControl("Filmes",false);
            assertTrue("Open Filmes with real remote CENTER",ui.pressDPadCenter());
        }else clickText("Filmes");
        assertTrue("Film grid not rendered",ui.wait(Until.hasObject(By.text("Filme de teste 1")),12000));
        assertGrid();
        assertFalse("Movie catalog hides global header",ui.hasObject(By.desc("Configurações")));
        assertFalse("No explicit previous/next buttons",ui.hasObject(By.text("Próxima →"))||ui.hasObject(By.text("← Anterior")));
        final int[] continuous={0};long pageDeadline=android.os.SystemClock.elapsedRealtime()+10000;
        do{instrumentation.runOnMainSync(()->{GridView g=findGrid(activity.getWindow().getDecorView());if(g!=null){continuous[0]=g.getCount();if(continuous[0]>=14&&continuous[0]<16)g.setSelection(continuous[0]-1);}});if(continuous[0]>=16)break;android.os.SystemClock.sleep(90);}while(android.os.SystemClock.elapsedRealtime()<pageDeadline);
        assertEquals("Continuous catalog loads all real cursor chunks",16,continuous[0]);
        instrumentation.runOnMainSync(()->{GridView g=findGrid(activity.getWindow().getDecorView());if(g!=null)g.setSelection(0);});
        screenshot("films");
        if(remoteDevice()){
            instrumentation.runOnMainSync(()->{
                GridView g=findGrid(activity.getWindow().getDecorView());
                g.requestFocus();g.setSelection(0);
            });
            // Movement is verified by real UiAutomator D-pad events, not by
            // calling the grid's movement policy or forcing selection after.
            ui.pressDPadRight();instrumentation.waitForIdleSync();
            assertGridSelection(1,"D-pad should navigate the native poster grid");
            int[] columns={0};
            instrumentation.runOnMainSync(()->columns[0]=findGrid(activity.getWindow().getDecorView()).getNumColumns());
            ui.pressDPadDown();instrumentation.waitForIdleSync();
            assertGridSelection(1+columns[0],"D-pad down should preserve the poster column");
            ui.pressDPadLeft();instrumentation.waitForIdleSync();
            assertGridSelection(columns[0],"D-pad left should select the preceding title");
            ui.pressDPadUp();instrumentation.waitForIdleSync();
            assertGridSelection(0,"D-pad up should restore the first poster");
            ui.pressDPadCenter();
            assertTrue("D-pad OK should open the focused movie details",ui.wait(Until.hasObject(By.textContains("Assistir")),12000));
            assertTrue("D-pad OK should open the exact first movie",ui.wait(Until.hasObject(By.text("Filme de teste 1")),12000));
            ui.pressBack();
            awaitGrid("details back");
        }
        if(remoteDevice()&&NativeReplicaB.useSidebar(true,activity.getResources().getConfiguration().screenWidthDp)){
            UiObject2 action=ui.wait(Until.findObject(By.textStartsWith("Ação")),12000);assertNotNull("TV sidebar",action);screenshot("categories");
            activateRemoteButton("Ação",true);
        }else{
            UiObject2 category=ui.wait(Until.findObject(By.descStartsWith("Categoria:")),12000);
            assertNotNull("Native Web-style category trigger absent",category);
            category.click();
            UiObject2 action=ui.wait(Until.findObject(By.text("Ação")),12000);assertNotNull("Native category list absent",action);
            screenshot("categories");
            UiObject2 filter=ui.wait(Until.findObject(By.clazz("android.widget.EditText")),4000);assertNotNull(filter);
            filter.setText("Categoria teste 23");
            assertTrue("Last real category remains searchable without More",ui.wait(Until.hasObject(By.text("Categoria teste 23")),4000));
            filter.setText("");action=ui.wait(Until.findObject(By.text("Ação")),4000);assertNotNull(action);action.click();
        }
        assertTrue("Film grid unavailable after category",ui.wait(Until.hasObject(By.text("Filme de teste 1")),12000));
        long categoryDeadline=android.os.SystemClock.elapsedRealtime()+12000;
        while(!"ação|test".equals(chosenCategory)&&android.os.SystemClock.elapsedRealtime()<categoryDeadline)android.os.SystemClock.sleep(75);
        assertEquals("ação|test",chosenCategory);
        assertGrid();
        if(remoteDevice()){
            instrumentation.runOnMainSync(()->{GridView g=findGrid(activity.getWindow().getDecorView());assertNotNull(g);g.requestFocus();g.setSelection(0);});
            assertTrue(ui.pressDPadCenter());
        }else clickText("Filme de teste 1");
        assertTrue("Native details action absent",ui.wait(Until.hasObject(By.textContains("Assistir")),12000));
        assertTrue("Separate Minha lista action",ui.wait(Until.hasObject(By.text("Minha lista")),4000));
        screenshot("details");
        if(remoteDevice())activateRemoteButton("Minha lista",true);else clickText("Minha lista");
        assertTrue("Local list action is functional",ui.wait(Until.hasObject(By.text("Na minha lista")),6000));
        ui.pressBack();
        activateTab("Séries");
        assertTrue("Series grid not rendered",ui.wait(Until.hasObject(By.text("Série de teste 1")),12000));
        assertGrid();assertFalse("Series hides global header",ui.hasObject(By.desc("Configurações")));assertFalse(ui.hasObject(By.text("Próxima →")));
        long artDeadline=android.os.SystemClock.elapsedRealtime()+7000;while(artworkRequests.get()==0&&android.os.SystemClock.elapsedRealtime()<artDeadline)android.os.SystemClock.sleep(100);
        assertTrue("A capa faltante da série usa a rota dedicada em vez de detalhes completos",artworkRequests.get()>0);
        screenshot("series");
        installLivePresentationFixture();
        activateTab("Ao vivo");
        assertTrue("Live grid not rendered",ui.wait(Until.hasObject(By.text("Canal de teste 1")),12000));assertFalse("Live tab hides global header",ui.hasObject(By.desc("Configurações")));
        long until=android.os.SystemClock.elapsedRealtime()+10000;final int[] liveCount={0};
        do{instrumentation.runOnMainSync(()->{GridView g=findGrid(activity.getWindow().getDecorView());if(g!=null)liveCount[0]=g.getCount();});if(liveCount[0]==13)break;android.os.SystemClock.sleep(100);}while(android.os.SystemClock.elapsedRealtime()<until);
        assertEquals("All live pages, one row for both quality sources",13,liveCount[0]);
        assertFalse("No live next-page button",ui.hasObject(By.text("Próxima →")));assertFalse("No large live guide button",ui.hasObject(By.text("Programação")));
        screenshot("live");
        verifyLivePresentationHandoff();
        NativeEmbeddedLive.installTestSource(null);NativePlayerActivity.installTestLiveSource(null);
        activeRevision="fedcba9876543210fedcba9876543210";
        activateTab("Futebol");
        assertTrue("Sports catalog not rendered",ui.wait(Until.hasObject(By.text("Canal esportivo de teste")),12000));
        assertTrue("A revisão antiga foi recusada e a nova foi recuperada sem reiniciar o app",staleRejected);
        assertFalse(ui.hasObject(By.text("Tentar novamente")));
        screenshot("sports");
        UiObject2 settings=ui.wait(Until.findObject(By.desc("Configurações")),6000);
        assertNotNull("Direct settings shortcut",settings);
        if(remoteDevice())activateRemoteButton("Configurações",false);else settings.click();
        assertTrue("Web subscription card",ui.wait(Until.hasObject(By.text("ASSINATURA")),6000));
        screenshot("settings");ui.pressBack();
        // Controlled fixture: no real account, no real stream.
        assertNull("Unhandled fixture contract",failure.get());
    }
    private void installLivePresentationFixture()throws Exception{
        final byte[] bytes;
        try(java.io.InputStream in=instrumentation.getContext().getAssets().open("wv-vod-tracks-fixture.mp4");java.io.ByteArrayOutputStream out=new java.io.ByteArrayOutputStream()){
            byte[] buffer=new byte[4096];int n;while((n=in.read(buffer))!=-1)out.write(buffer,0,n);bytes=out.toByteArray();
        }
        androidx.media3.datasource.DataSource.Factory source=()->new androidx.media3.datasource.DataSource(){
            private androidx.media3.datasource.ByteArrayDataSource delegate;
            public void addTransferListener(androidx.media3.datasource.TransferListener listener){}
            public long open(androidx.media3.datasource.DataSpec spec)throws java.io.IOException{
                if(spec.position==0)liveMediaOpens.incrementAndGet();delegate=new androidx.media3.datasource.ByteArrayDataSource(bytes);return delegate.open(spec);
            }
            public int read(byte[] b,int offset,int length)throws java.io.IOException{return delegate==null?-1:delegate.read(b,offset,length);}
            public android.net.Uri getUri(){return delegate==null?null:delegate.getUri();}
            public void close()throws java.io.IOException{if(delegate!=null){delegate.close();delegate=null;}}
        };
        NativeEmbeddedLive.installTestSource(source);NativePlayerActivity.installTestLiveSource(source);
    }
    private static androidx.media3.ui.PlayerView presentationView(Object host,String name)throws ReflectiveOperationException{
        java.lang.reflect.Field f=host.getClass().getDeclaredField(name);f.setAccessible(true);return (androidx.media3.ui.PlayerView)f.get(host);
    }
    private boolean awaitPresentation(long timeout,java.util.concurrent.Callable<Boolean> condition){
        long end=android.os.SystemClock.elapsedRealtime()+timeout;final boolean[] ready={false};
        do{instrumentation.runOnMainSync(()->{try{ready[0]=condition.call();}catch(Exception e){throw new AssertionError(e);}});
            if(ready[0])return true;android.os.SystemClock.sleep(100);
        }while(android.os.SystemClock.elapsedRealtime()<end);return false;
    }
    private static View presentationControl(View root,String prefix){
        if(root==null)return null;CharSequence description=root.getContentDescription();
        if(description!=null&&description.toString().startsWith(prefix))return root;
        if(root instanceof ViewGroup){ViewGroup group=(ViewGroup)root;for(int n=0;n<group.getChildCount();n++){View target=presentationControl(group.getChildAt(n),prefix);if(target!=null)return target;}}
        return null;
    }
    private void selectPresentationControl(NativePlayerActivity screen,String prefix){
        assertTrue("Actual visible live control: "+prefix,awaitPresentation(8000,()->{
            View target=presentationControl(screen.getWindow().getDecorView(),prefix);
            if(target==null||!target.isShown()||!target.isEnabled()||target.getHeight()<=0){
                if(screen.trackDialogDecorForTest()==null){screen.dispatchKeyEvent(new android.view.KeyEvent(android.view.KeyEvent.ACTION_DOWN,android.view.KeyEvent.KEYCODE_DPAD_LEFT));screen.dispatchKeyEvent(new android.view.KeyEvent(android.view.KeyEvent.ACTION_UP,android.view.KeyEvent.KEYCODE_DPAD_LEFT));}
                return false;
            }
            android.graphics.Rect rect=new android.graphics.Rect();if(!target.getGlobalVisibleRect(rect)||rect.height()<target.getHeight()-2){screen.revealTrackRow(target);return false;}
            if(remoteDevice()){if(!target.requestFocus()&&!target.hasFocus())return false;boolean down=screen.dispatchKeyEvent(new android.view.KeyEvent(android.view.KeyEvent.ACTION_DOWN,android.view.KeyEvent.KEYCODE_DPAD_CENTER));
                boolean up=screen.dispatchKeyEvent(new android.view.KeyEvent(android.view.KeyEvent.ACTION_UP,android.view.KeyEvent.KEYCODE_DPAD_CENTER));return down||up;}
            return target.performAccessibilityAction(android.view.accessibility.AccessibilityNodeInfo.ACTION_CLICK,null);
        }));
    }
    /** Exercise the actual Android Shell PiP dismissal, not Activity.finish()
     * on the separately pinned task (which bypasses Shell's focus handback). */
    private void dismissPinnedWindow(NativePlayerActivity screen)throws Exception{
        if(remoteDevice()){
            assertTrue("Open system PiP menu with remote",ui.pressKeyCode(android.view.KeyEvent.KEYCODE_WINDOW));
        }else{
            AtomicReference<android.graphics.Rect> bounds=new AtomicReference<>();
            assertTrue("Actual pinned window bounds",awaitPresentation(5000,()->{
                if(!screen.isInPictureInPictureMode())return false;
                android.graphics.Rect b;
                if(android.os.Build.VERSION.SDK_INT>=30)b=new android.graphics.Rect(screen.getWindowManager().getCurrentWindowMetrics().getBounds());
                else{View decor=screen.getWindow().getDecorView();int[] at=new int[2];decor.getLocationOnScreen(at);b=new android.graphics.Rect(at[0],at[1],at[0]+decor.getWidth(),at[1]+decor.getHeight());}
                int w=ui.getDisplayWidth(),h=ui.getDisplayHeight();
                if(b.width()<=0||b.height()<=0||b.width()>=w||b.height()>=h||b.left<0||b.top<0||b.right>w||b.bottom>h)return false;
                bounds.set(b);return true;
            }));
            android.graphics.Rect b=bounds.get();
            assertTrue("Tap actual pinned window",ui.click(b.centerX(),b.centerY()));
        }
        UiObject2 close=ui.wait(Until.findObject(By.res("com.android.systemui","dismiss")),5000);
        if(close==null)close=ui.wait(Until.findObject(By.pkg("com.android.systemui").descContains("Close")),2500);
        if(close==null)close=ui.wait(Until.findObject(By.pkg("com.android.systemui").text("Close")),1500);
        assertNotNull("Actual system PiP close control",close);
        screenshot("livepipmenu");close.click();
        assertTrue("Shell closes actual pinned Activity",awaitPresentation(10000,()->!screen.isInPictureInPictureMode()&&(screen.isFinishing()||screen.isDestroyed())));
    }
    private void verifyLivePresentationHandoff()throws Exception{
        AtomicReference<androidx.media3.common.Player> original=new AtomicReference<>();AtomicReference<androidx.media3.common.MediaItem> item=new AtomicReference<>();
        assertTrue("Native catalogue preview renders synthetic source",awaitPresentation(18000,()->{
            androidx.media3.ui.PlayerView preview=presentationView(activity,"liveMiniPlayer");androidx.media3.common.Player player=preview==null?null:preview.getPlayer();
            if(player==null||!player.isPlaying()||player.getPlaybackState()!=androidx.media3.common.Player.STATE_READY||player.getVideoSize().height<=0)return false;
            java.lang.reflect.Field embedded=NativeMainActivity.class.getDeclaredField("embeddedLive");embedded.setAccessible(true);
            if(!((NativeEmbeddedLive)embedded.get(activity)).ready())return false;
            original.set(player);item.set(player.getCurrentMediaItem());return true;
        }));
        final int grants=liveGrants.get(),opens=liveMediaOpens.get();assertTrue(grants>0&&opens>0);
        Instrumentation.ActivityMonitor monitor=instrumentation.addMonitor(NativePlayerActivity.class.getName(),null,false);
        NativePlayerActivity fullscreen=null;
        try{
            if(remoteDevice())activateRemoteButton("Abrir canal em tela cheia",false);
            else{UiObject2 expand=ui.wait(Until.findObject(By.desc("Abrir canal em tela cheia")),5000);assertNotNull(expand);expand.click();}
            fullscreen=(NativePlayerActivity)instrumentation.waitForMonitorWithTimeout(monitor,12000);assertNotNull("Actual fullscreen Activity opened",fullscreen);
            final NativePlayerActivity screen=fullscreen;java.lang.reflect.Field frames=NativePlayerActivity.class.getDeclaredField("presentationFrames");frames.setAccessible(true);
            assertTrue("Same Media3, same MediaItem, new actual surface frame",awaitPresentation(12000,()->{
                androidx.media3.ui.PlayerView full=presentationView(screen,"view"),mini=presentationView(activity,"liveMiniPlayer");
                return full.getPlayer()==original.get()&&item.get().equals(full.getPlayer().getCurrentMediaItem())&&(mini==null||mini.getPlayer()==null)
                    &&frames.getInt(screen)>0&&full.getPlayer().isPlaying();
            }));
            assertEquals("No extra grant for fullscreen",grants,liveGrants.get());assertEquals("No new source open",opens,liveMediaOpens.get());
            assertTrue("Premium chrome visible",awaitPresentation(5000,()->{
                View zoom=presentationControl(screen.getWindow().getDecorView(),"Zoom do ao vivo");if(zoom!=null&&zoom.isShown())return true;
                screen.dispatchKeyEvent(new android.view.KeyEvent(android.view.KeyEvent.ACTION_DOWN,android.view.KeyEvent.KEYCODE_DPAD_LEFT));
                screen.dispatchKeyEvent(new android.view.KeyEvent(android.view.KeyEvent.ACTION_UP,android.view.KeyEvent.KEYCODE_DPAD_LEFT));return false;
            }));
            screenshot("livefullscreen");selectPresentationControl(screen,"Zoom do ao vivo");
            assertTrue("Premium in-stage zoom selector",awaitPresentation(5000,()->screen.trackDialogDecorForTest()!=null));
            screenshot("livezoom");selectPresentationControl(screen,"Zoom: Zoom 120%");
            assertTrue("Actual zoom without resetting MediaItem or decoder",awaitPresentation(5000,()->{
                androidx.media3.ui.PlayerView full=presentationView(screen,"view");
                return full.getPlayer()==original.get()&&Math.abs(full.getScaleX()-1.2f)<.01f&&Math.abs(full.getScaleY()-1.2f)<.01f&&item.get().equals(full.getPlayer().getCurrentMediaItem());
            }));
            assertEquals(grants,liveGrants.get());assertEquals(opens,liveMediaOpens.get());
            boolean pip=android.os.Build.VERSION.SDK_INT>=26&&target.getPackageManager().hasSystemFeature(android.content.pm.PackageManager.FEATURE_PICTURE_IN_PICTURE);
            if(pip){
                selectPresentationControl(screen,"PiP");
                assertTrue("System PiP keeps sole player and no app chrome",awaitPresentation(10000,()->{
                    if(!screen.isInPictureInPictureMode())return false;
                    androidx.media3.ui.PlayerView full=presentationView(screen,"view"),mini=presentationView(activity,"liveMiniPlayer");
                    for(String field:new String[]{"playerHeader","osdBar","loadingChip","errorCard","guidePanel"}){java.lang.reflect.Field f=NativePlayerActivity.class.getDeclaredField(field);f.setAccessible(true);View chrome=(View)f.get(screen);if(chrome!=null&&chrome.isShown())return false;}
                    return full.getPlayer()==original.get()&&original.get().isPlaying()&&Math.abs(full.getScaleX()-1f)<.01f&&(mini==null||mini.getPlayer()==null)&&NativeLiveSession.presentationActive();
                }));
                assertEquals("No duplicate preview grant in PiP",grants,liveGrants.get());assertEquals(opens,liveMediaOpens.get());
                // Wait until the OS PiP window transition settles before recording proof.
                android.os.SystemClock.sleep(650);
                assertTrue("PiP remains active after system transition",awaitPresentation(4000,()->screen.isInPictureInPictureMode()&&original.get().isPlaying()&&NativeLiveSession.presentationActive()));
                assertEquals(grants,liveGrants.get());assertEquals(opens,liveMediaOpens.get());screenshot("livepip");
                dismissPinnedWindow(screen);
            }else{
                instrumentation.runOnMainSync(()->assertNull("Unsupported device has no PiP control",presentationControl(screen.getWindow().getDecorView(),"PiP")));
                instrumentation.runOnMainSync(screen::finish);
            }
            AtomicReference<String> restoreState=new AtomicReference<>("");
            boolean restored=awaitPresentation(15000,()->{
                androidx.media3.ui.PlayerView preview=presentationView(activity,"liveMiniPlayer");
                java.lang.reflect.Field foreground=NativeMainActivity.class.getDeclaredField("foreground");foreground.setAccessible(true);
                java.lang.reflect.Field selected=NativeMainActivity.class.getDeclaredField("livePreviewItem");selected.setAccessible(true);
                java.lang.reflect.Field playing=NativeMainActivity.class.getDeclaredField("playing");playing.setAccessible(true);
                androidx.media3.common.Player resumed=preview==null?null:preview.getPlayer();
                restoreState.set("owner="+NativeLiveSession.presentationActive()+", foreground="+foreground.getBoolean(activity)+", selected="+(selected.get(activity)!=null)+", playing="+(playing.get(activity)!=null)+", preview="+(resumed==null?"null":resumed.getPlaybackState())+", grants="+liveGrants.get()+", opens="+liveMediaOpens.get());
                return !NativeLiveSession.presentationActive()&&resumed!=null&&resumed!=original.get()&&resumed.isPlaying();
            });
            assertTrue("Catalogue restores preview only after fullscreen owner closes: "+restoreState.get(),restored);
            // Decoder restoration alone does not certify a user-visible catalogue.
            // Wait for the actual Activity window to be focused after PiP/rotation.
            boolean focusRestored=awaitPresentation(10000,()->activity.hasWindowFocus()&&!activity.isFinishing()&&activity.getWindow().getDecorView().isShown());
            screenshot("livereturn");
            assertTrue("Catalogue window regained focus; active package="+ui.getCurrentPackageName(),focusRestored);
            assertFalse("Acknowledged unchanged expiry must not reopen on PiP return",ui.hasObject(By.text("Validade da assinatura")));
            ui.waitForIdle(2000);
        }finally{instrumentation.removeMonitor(monitor);if(fullscreen!=null){final NativePlayerActivity closing=fullscreen;instrumentation.runOnMainSync(()->{if(!closing.isFinishing())closing.finish();});}}
    }
    @Test public void reopenedActivityRecoversWithDurableInstallationProof() {
        assertTrue(ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        assertEquals(1,macOpens.get());
        NativeTokenStore fresh=new NativeTokenStore(target);
        assertEquals(TOKEN,fresh.read());
        assertEquals(fixtureInstallationProof,fresh.installationProof());
        instrumentation.runOnMainSync(activity::finish);
        instrumentation.waitForIdleSync();
        slowStartupStatus=true;
        activity=(NativeMainActivity)instrumentation.startActivitySync(new Intent(target,NativeMainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK));
        instrumentation.runOnMainSync(()->assertNull("Authorized startup must not inflate the login form while status is pending",
            findEdit(activity.getWindow().getDecorView())));
        assertTrue("Normal reopening retains the bearer",ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        slowStartupStatus=false;
        assertEquals(1,macOpens.get());
        instrumentation.runOnMainSync(activity::finish);
        instrumentation.waitForIdleSync();
        fresh.discardBearer();
        assertEquals("",new NativeTokenStore(target).read());
        assertEquals(fixtureInstallationProof,new NativeTokenStore(target).installationProof());
        activity=(NativeMainActivity)instrumentation.startActivitySync(new Intent(target,NativeMainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK));
        assertTrue("Authorized device reopens without portal or credentials",
            ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        assertEquals(2,macOpens.get());
        assertEquals(TOKEN,new NativeTokenStore(target).read());
        assertNull("Fixture transport must accept recovery",failure.get());
    }

    @Test public void activationPollRechecksClaimedSessionUntilServerAllowsIt() {
        assertTrue(ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        assertEquals(1,macOpens.get());
        instrumentation.runOnMainSync(activity::finish);
        instrumentation.waitForIdleSync();
        new NativeTokenStore(target).discardBearer();
        heldCheckTimes.clear();holdActivationCheck=true;
        activity=(NativeMainActivity)instrumentation.startActivitySync(new Intent(target,NativeMainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK));
        long end=android.os.SystemClock.elapsedRealtime()+18000;
        while(heldCheckTimes.size()<2&&android.os.SystemClock.elapsedRealtime()<end)android.os.SystemClock.sleep(100);
        assertTrue("A claimed session must still be checked twice without touching the form",heldCheckTimes.size()>=2);
        long elapsed=heldCheckTimes.get(1)-heldCheckTimes.get(0);
        assertTrue("Poll should occur roughly every five seconds: "+elapsed,elapsed>=4900&&elapsed<=9500);
        assertEquals("No bearer issuance while server denies",1,macOpens.get());
        holdActivationCheck=false;
        assertTrue("Server grant must open the profile picker without any action",
            ui.wait(Until.hasObject(By.text("Quem está assistindo?")),20000));
        assertEquals(2,macOpens.get());assertNull(failure.get());
    }

    @Test public void transientRejectionAfterProofClaimRecoversAutomatically() {
        assertTrue(ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        NativeTokenStore saved=new NativeTokenStore(target);
        String durableProof=saved.installationProof();
        instrumentation.runOnMainSync(activity::finish);instrumentation.waitForIdleSync();
        saved.discardBearer();startupStatusFailure.set(401);
        activity=(NativeMainActivity)instrumentation.startActivitySync(new Intent(target,NativeMainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK));
        assertTrue("A 401 between claim and first authenticated status must not strand the existing installation",
            ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        assertEquals("Only one new claim per polling attempt",3,macOpens.get());
        assertEquals(durableProof,new NativeTokenStore(target).installationProof());
        assertEquals(TOKEN,new NativeTokenStore(target).read());assertNull(failure.get());
    }
    @Test public void temporaryForbiddenStatusRetriesWithoutDiscardingBearer() {
        assertTrue(ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        instrumentation.runOnMainSync(activity::finish);instrumentation.waitForIdleSync();
        startupStatusFailure.set(403);
        activity=(NativeMainActivity)instrumentation.startActivitySync(new Intent(target,NativeMainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK));
        assertTrue("Transient status rejection must recheck, not strand a valid bearer at login",
            ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        assertEquals("No token rotation when the previous bearer may still be valid",1,macOpens.get());
        assertEquals(TOKEN,new NativeTokenStore(target).read());assertNull(failure.get());
    }

    @Test public void returningEntryDoesNotOpenProfileWhileLiveCatalogueReturns500() {
        assertTrue(ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        instrumentation.runOnMainSync(activity::finish);instrumentation.waitForIdleSync();
        holdLivePage=true;
        activity=(NativeMainActivity)instrumentation.startActivitySync(new Intent(target,NativeMainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK));
        try{
            assertTrue(ui.wait(Until.hasObject(By.text("Sincronizando seu conteúdo")),17000));
            long deadline=android.os.SystemClock.elapsedRealtime()+22000;
            while(failedLivePages.get()<3&&android.os.SystemClock.elapsedRealtime()<deadline)android.os.SystemClock.sleep(100);
            assertTrue("Automatic retry of failed Live/Sport page",failedLivePages.get()>=3);
            assertFalse("Never enter profile/Home on stale cache while required page fails",ui.hasObject(By.text("Quem está assistindo?")));
            assertFalse(ui.hasObject(By.text("TOP 10 FILMES")));
        }finally{holdLivePage=false;}
        assertTrue("Ready pages allow automatic entrance",ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        assertEquals(1,macOpens.get());assertNull(failure.get());
    }

    @Test public void newRevisionWaitsForCompleteIndexDespiteWarmPreviousCache()throws Exception{
        assertTrue(ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        instrumentation.runOnMainSync(activity::finish);instrumentation.waitForIdleSync();
        activeRevision="1123456789abcdef0123456789abcdef";holdPartialIndex=true;
        activity=(NativeMainActivity)instrumentation.startActivitySync(new Intent(target,NativeMainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK));
        if(ui.wait(Until.hasObject(By.desc("Abertura WhoVision, toque ou OK para pular")),2500))ui.pressBack();
        try{
            assertTrue(ui.wait(Until.hasObject(By.text("Sincronizando seu conteúdo")),12000));
            assertTrue(ui.wait(Until.hasObject(By.textContains("aguardando conclusão")),10000));
            assertFalse(ui.hasObject(By.text("Quem está assistindo?")));
            assertEquals("Do not fetch uncatalogued rows on a partial revision",0,catalogWhilePartial.get());
        }finally{holdPartialIndex=false;}
        assertTrue("Complete revision opens automatically",ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        assertEquals("Reconnection uses the existing grant",1,macOpens.get());assertNull(failure.get());
    }

    @Test public void startupIntroPlaysLocallyWithAudioAndEntersWithoutClick() throws Exception {
        assertTrue(ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        instrumentation.runOnMainSync(activity::finish);
        instrumentation.waitForIdleSync();
        // Verify each of the four supplied, offline layouts with original audio before
        // launching the intro, so media probing cannot contend with playback.
        assertEquals(R.raw.wv_startup_intro_portrait,NativeStartupIntro.resourceForLayout(390,844,false));
        assertEquals(R.raw.wv_startup_intro_short_landscape,NativeStartupIntro.resourceForLayout(844,390,false));
        assertEquals(R.raw.wv_startup_intro,NativeStartupIntro.resourceForLayout(960,540,true));
        assertEquals(R.raw.wv_startup_intro_square,NativeStartupIntro.resourceForLayout(700,720,false));
        assertEquals(R.raw.wv_startup_intro_square,NativeStartupIntro.resourceForLayout(800,800,false));
        int[][] layouts={{R.raw.wv_startup_intro,1280,720},{R.raw.wv_startup_intro_portrait,540,1170},
            {R.raw.wv_startup_intro_short_landscape,960,540},{R.raw.wv_startup_intro_square,720,720}};
        for(int[] layout:layouts){
            android.media.MediaMetadataRetriever probe=new android.media.MediaMetadataRetriever();
            try(android.content.res.AssetFileDescriptor f=target.getResources().openRawResourceFd(layout[0])){
                probe.setDataSource(f.getFileDescriptor(),f.getStartOffset(),f.getLength());
                assertEquals("yes",probe.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_HAS_VIDEO));
                assertEquals("Original audio track is required","yes",probe.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO));
                long duration=Long.parseLong(probe.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_DURATION));
                assertTrue("Short opening, complete sequence",duration>=5900&&duration<=6600);
                assertEquals("Correct width",layout[1],Integer.parseInt(probe.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)));
                assertEquals("Correct height",layout[2],Integer.parseInt(probe.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)));
            }finally{probe.release();}
        }
        int previousChecks=statusChecks.get(), previousCatalog=startupCatalogRequests.get();
        activity=(NativeMainActivity)instrumentation.startActivitySync(new Intent(target,NativeMainActivity.class)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK));
        assertTrue("Opening video is displayed",ui.wait(Until.hasObject(By.desc("Abertura WhoVision, toque ou OK para pular")),5000));
        int orientation=activity.getResources().getConfiguration().orientation;
        int expectedResource=NativeStartupIntro.resourceForActivity(activity);
        instrumentation.runOnMainSync(()->{try{
            java.lang.reflect.Field f=NativeMainActivity.class.getDeclaredField("startupIntro");f.setAccessible(true);
            NativeStartupIntro intro=(NativeStartupIntro)f.get(activity);assertNotNull(intro);assertEquals(expectedResource,intro.resourceId());
        }catch(ReflectiveOperationException e){throw new AssertionError(e);}});
        long started=android.os.SystemClock.elapsedRealtime(),deadline=started+8000;
        final int[] position={0};final boolean[] playing={false},firstFrame={false};
        while(android.os.SystemClock.elapsedRealtime()<deadline){
            instrumentation.runOnMainSync(()->{try{
                java.lang.reflect.Field f=NativeMainActivity.class.getDeclaredField("startupIntro");f.setAccessible(true);
                NativeStartupIntro intro=(NativeStartupIntro)f.get(activity);
                if(intro!=null){position[0]=intro.position();playing[0]=intro.isPlaying();firstFrame[0]=intro.hasFirstFrame();}
            }catch(ReflectiveOperationException e){throw new AssertionError(e);}});
            if(position[0]>4750&&playing[0]&&statusChecks.get()>previousChecks&&startupCatalogRequests.get()>previousCatalog)break;
            android.os.SystemClock.sleep(100);
        }
        assertTrue("Real video progresses to the branding sequence",playing[0]&&position[0]>4750);
        assertTrue("Hardware video produced its first frame",firstFrame[0]);
        assertTrue("Authentication continues while the intro is visible",statusChecks.get()>previousChecks);
        assertTrue("Authorized catalogue requests begin while the intro plays on a returning device",startupCatalogRequests.get()>previousCatalog);
        assertFalse("No profile/login layout is exposed during the opening",ui.hasObject(By.text("Quem está assistindo?")));
        assertFalse(ui.hasObject(By.text("Entrar")));
        screenshot("startupintro");
        assertTrue("Intro finishes without a click",ui.wait(Until.hasObject(By.text("Quem está assistindo?")),18000));
        assertFalse(ui.hasObject(By.desc("Abertura WhoVision, toque ou OK para pular")));
        assertEquals("Device orientation must not change",orientation,activity.getResources().getConfiguration().orientation);
        assertEquals(1,macOpens.get());assertNull(failure.get());
    }
    @Test public void backgroundHomeRefreshKeepsVerticalPosition() throws Exception {
        assertTrue(ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        clickText("Principal");
        if(ui.wait(Until.hasObject(By.text("Validade da assinatura")),10000))clickText("Entendi");
        assertTrue(ui.wait(Until.hasObject(By.descStartsWith("Assistir")),15000));
        instrumentation.waitForIdleSync();
        final int[] offset={0};
        instrumentation.runOnMainSync(()->{try{
            android.widget.ScrollView scroll=homeScroll();
            int maximum=Math.max(0,scroll.getChildAt(0).getHeight()-scroll.getHeight());
            if(!remoteDevice()&&"phone".equals(InstrumentationRegistry.getArguments().getString("wvExpectedShape","")))
                assertTrue("Phone Home must be scrollable",maximum>0);
            scroll.scrollTo(0,maximum);offset[0]=scroll.getScrollY();
            updatedHome=true;
            java.lang.reflect.Field timestamp=NativeMainActivity.class.getDeclaredField("cachedHomeAt");
            timestamp.setAccessible(true);timestamp.setLong(activity,0L);
            java.lang.reflect.Method load=NativeMainActivity.class.getDeclaredMethod("load");
            load.setAccessible(true);load.invoke(activity);
        }catch(ReflectiveOperationException e){throw new AssertionError(e);}});
        long deadline=android.os.SystemClock.elapsedRealtime()+15000;
        boolean updated=false;
        while(android.os.SystemClock.elapsedRealtime()<deadline&&!updated){
            final boolean[] ready={false};
            instrumentation.runOnMainSync(()->{try{
                java.lang.reflect.Field field=NativeMainActivity.class.getDeclaredField("cachedHome");
                field.setAccessible(true);JSONObject[] payload=(JSONObject[])field.get(activity);
                ready[0]=payload!=null&&payload[0].toString().contains("Atualizado Filme");
            }catch(ReflectiveOperationException e){throw new AssertionError(e);}});
            updated=ready[0];if(!updated)android.os.SystemClock.sleep(100);
        }
        assertTrue("Actual quiet HTTP refresh updated the Home data",updated);
        instrumentation.waitForIdleSync();
        android.os.SystemClock.sleep(350);
        instrumentation.runOnMainSync(()->{try{
            android.widget.ScrollView scroll=homeScroll();
            int max=Math.max(0,scroll.getChildAt(0).getHeight()-scroll.getHeight());
            assertEquals("Home refresh must not jump to the top",Math.min(offset[0],max),scroll.getScrollY());
        }catch(ReflectiveOperationException e){throw new AssertionError(e);}});
        assertNull(failure.get());
    }
    private android.widget.ScrollView homeScroll() throws ReflectiveOperationException {
        java.lang.reflect.Field field=NativeMainActivity.class.getDeclaredField("mainArea");
        field.setAccessible(true);ViewGroup area=(ViewGroup)field.get(activity);
        assertNotNull(area);assertTrue(area.getChildAt(0) instanceof android.widget.ScrollView);
        return (android.widget.ScrollView)area.getChildAt(0);
    }
    @Test public void exitingVodShowsContinueBeforeCloudAcknowledgement() throws Exception {
        assertTrue(ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        clickText("Principal");
        if(ui.wait(Until.hasObject(By.text("Validade da assinatura")),10000))clickText("Entendi");
        assertTrue("Home fully loaded before player return",ui.wait(Until.hasObject(By.descStartsWith("Assistir")),15000));

        // Exercise the actual Activity result boundary using an authorized
        // fixture item. No real media or network is involved. The fake cloud
        // write deliberately blocks, proving Home doesn't require its ACK.
        JSONObject watched=row("movie",99,"Filme retornado");
        holdResumeWrite=true;
        try {
            instrumentation.runOnMainSync(()->{
                try {
                    java.lang.reflect.Field session=NativeMainActivity.class.getDeclaredField("session");
                    session.setAccessible(true);
                    java.lang.reflect.Field playing=NativeMainActivity.class.getDeclaredField("playing");
                    playing.setAccessible(true);playing.set(activity,watched);
                    java.lang.reflect.Field playingSession=NativeMainActivity.class.getDeclaredField("playingSession");
                    playingSession.setAccessible(true);playingSession.set(activity,session.get(activity));
                    java.lang.reflect.Field profile=NativeMainActivity.class.getDeclaredField("playingProfile");
                    profile.setAccessible(true);profile.set(activity,"principal");
                    Intent result=new Intent().putExtra("position_ms",24500L).putExtra("duration_ms",180000L)
                        .putExtra("progress_sequence",1L).putExtra("playing_item",watched.toString());
                    activity.onActivityResult(77,android.app.Activity.RESULT_OK,result);
                    assertTrue("Continue card exists immediately after result, before cloud can complete",
                        containsResumeCard(activity.getWindow().getDecorView(),"Filme retornado"));
                }catch(ReflectiveOperationException e){throw new AssertionError(e);}
            });
            assertTrue("Actual profile checkpoint was submitted",resumeWriteStarted.await(10,java.util.concurrent.TimeUnit.SECONDS));
            instrumentation.runOnMainSync(()->assertTrue("Card remains while cloud request is deliberately blocked",
                containsResumeCard(activity.getWindow().getDecorView(),"Filme retornado")));
        } finally {resumeWriteRelease.countDown();}
        assertNull(failure.get());
    }
    private boolean containsResumeCard(View view,String title){
        CharSequence desc=view.getContentDescription();
        if(desc!=null&&desc.toString().startsWith("Continuar assistindo: "+title))return true;
        if(view instanceof ViewGroup)for(int i=0;i<((ViewGroup)view).getChildCount();i++)
            if(containsResumeCard(((ViewGroup)view).getChildAt(i),title))return true;
        return false;
    }
    private boolean detailTextVisible(String text){
        for(int i=0;i<5;i++){
            if(ui.wait(Until.hasObject(By.text(text)),1600))return true;
            ui.swipe(ui.getDisplayWidth()/2,ui.getDisplayHeight()*3/4,
                     ui.getDisplayWidth()/2,ui.getDisplayHeight()/3,22);
        }
        return ui.hasObject(By.text(text));
    }

    @Test public void detailsNeverRenderEmptyCastAndKeepRecoveredMetadata() throws Exception {
        Assume.assumeFalse(remoteDevice());
        assertTrue(ui.wait(Until.hasObject(By.text("Quem está assistindo?")),35000));
        clickText("Principal");
        if(ui.wait(Until.hasObject(By.text("Validade da assinatura")),10000))clickText("Entendi");
        assertTrue(ui.wait(Until.hasObject(By.descStartsWith("Assistir")),15000));
        JSONObject title=row("movie",998,"Filme exclusivo de metadados");
        title.put("overview","Sinopse preservada do catálogo");
        java.lang.reflect.Method details=NativeMainActivity.class.getDeclaredMethod("details",JSONObject.class);
        details.setAccessible(true);
        Runnable open=()->{try{details.invoke(activity,title);}catch(Exception error){throw new AssertionError(error);}};
        instrumentation.runOnMainSync(open);
        assertTrue(detailTextVisible("Sinopse preservada do catálogo"));
        assertTrue(detailTextVisible("Tentar carregar a sinopse novamente"));
        assertFalse(ui.hasObject(By.text("[]")));
        assertFalse(ui.hasObject(By.text("ELENCO")));
        clickText("Tentar carregar a sinopse novamente");
        assertTrue(detailTextVisible("Sinopse real recuperada"));
        assertTrue(detailTextVisible("Ator real"));
        ui.pressBack();instrumentation.waitForIdleSync();
        instrumentation.runOnMainSync(open);
        // Third response is empty: previous real synopsis/cast remain visible.
        assertTrue(detailTextVisible("Sinopse real recuperada"));
        assertTrue(detailTextVisible("Ator real"));
        assertFalse(ui.hasObject(By.text("[]")));
        assertNull(failure.get());
    }

    @Test public void premiumActivationShowsOnlyLoginAndMacAndPreservesDraft() throws Exception {
        assertTrue(ui.wait(Until.hasObject(By.text("Quem está assistindo?")),28000));
        instrumentation.runOnMainSync(()->{try{
            java.lang.reflect.Method show=NativeMainActivity.class.getDeclaredMethod("showActivation",String.class);
            show.setAccessible(true);show.invoke(activity,"Verificando acesso autorizado…");
            android.widget.EditText input=findEdit(activity.getWindow().getDecorView());assertNotNull(input);
            input.setText("fixture-preservado");
            java.lang.reflect.Field ticker=NativeMainActivity.class.getDeclaredField("clockTick");ticker.setAccessible(true);
            ((Runnable)ticker.get(activity)).run();
            assertSame("Automatic checks do not recreate input",input,findEdit(activity.getWindow().getDecorView()));
            assertEquals("fixture-preservado",input.getText().toString());
        }catch(ReflectiveOperationException e){throw new AssertionError(e);}});
        assertTrue(ui.wait(Until.hasObject(By.text("WhoVision")),5000));
        assertTrue(ui.hasObject(By.desc("Provedor ou código do provedor")));
        assertTrue(ui.hasObject(By.desc("Usuário da lista")));
        assertTrue(ui.hasObject(By.desc("Senha da lista")));
        assertTrue(ui.hasObject(By.text("Entrar")));
        assertTrue(ui.hasObject(By.descStartsWith("MAC fixo deste aparelho:")));
        assertFalse(ui.hasObject(By.text("Vincule sua lista")));
        assertFalse(ui.hasObject(By.text("Senha do MAC")));
        assertFalse(ui.hasObject(By.text("Tentar novamente")));
        assertFalse(ui.hasObject(By.text("Recuperar acesso")));
        assertFalse(ui.hasObject(By.desc("Relógio e data da ativação")));
        assertFalse(ui.hasObject(By.textContains("Verificando acesso autorizado")));
        UiObject2 logo=ui.findObject(By.text("WhoVision"));assertNotNull(logo);
        assertTrue("Logo must be horizontally centered",
            Math.abs(logo.getVisibleBounds().centerX()-ui.getDisplayWidth()/2)<ui.getDisplayWidth()/12);
        instrumentation.runOnMainSync(()->{
            View decor=activity.getWindow().getDecorView();
            TextView toggle=(TextView)findDescription(decor,"Mostrar ou ocultar senha");
            View password=findDescription(decor,"Senha da lista");
            assertNotNull(toggle);assertNotNull(password);
            assertEquals("Password and visibility button share the same top",password.getTop(),toggle.getTop());
            assertEquals("Password and visibility button share the same height",password.getHeight(),toggle.getHeight());
            assertEquals("Visibility label stays on one line",1,toggle.getLayout().getLineCount());
            float available=toggle.getWidth()-toggle.getCompoundPaddingLeft()-toggle.getCompoundPaddingRight();
            assertTrue("Mostrar fits without clipping",toggle.getPaint().measureText("Mostrar")<=available);
            assertTrue("Ocultar fits without clipping",toggle.getPaint().measureText("Ocultar")<=available);
        });
        screenshot("premiumlogin");
        UiObject2 mac=ui.findObject(By.descStartsWith("MAC fixo deste aparelho:"));assertNotNull(mac);
        mac.longClick();
        assertTrue("Recovery remains available without a permanent button",ui.wait(Until.hasObject(By.text("Recuperar acesso")),5000));
        ui.pressBack();
    }
    private View findDescription(View v,String description){
        if(description.contentEquals(v.getContentDescription()==null?"":v.getContentDescription()))return v;
        if(v instanceof ViewGroup)for(int i=0;i<((ViewGroup)v).getChildCount();i++){
            View found=findDescription(((ViewGroup)v).getChildAt(i),description);if(found!=null)return found;
        }
        return null;
    }
    private android.widget.EditText findEdit(View v){
        if(v instanceof android.widget.EditText)return (android.widget.EditText)v;
        if(v instanceof ViewGroup)for(int i=0;i<((ViewGroup)v).getChildCount();i++){android.widget.EditText e=findEdit(((ViewGroup)v).getChildAt(i));if(e!=null)return e;}
        return null;
    }
}
