package online.whovision.tv.nativeapp;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.widget.Toast;
import androidx.core.content.FileProvider;
import org.json.JSONObject;
import java.io.*;
import java.net.URL;
import java.security.MessageDigest;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.net.ssl.HttpsURLConnection;

/** Optional preview5 updater. A valid installed-device session gates both
 * metadata and APK delivery; the Android installer still asks for consent. */
final class NativeUpdater {
    static final String METADATA=NativeUpdatePolicy.METADATA;
    static final long MAX_BYTES=NativeUpdatePolicy.MAX_BYTES;
    interface TokenSource { String current(); }
    interface PromptPermission { boolean ready(); }
    private final Activity activity;
    private final TokenSource tokens;private final PromptPermission prompt;
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private final Handler main=new Handler(Looper.getMainLooper());
    private boolean checking,busy,foreground,awaitingPermission,installing,pausedForInstaller;
    private volatile boolean closed,downloadCancelled;
    private File pending;private String pendingOwner="";
    private ProgressDialog progress;
    private AlertDialog offerDialog;
    private Update deferred,shownOffer;
    private String deferredOwner="",shownOwner="";
    private int autoRetries;
    private final Runnable retry=()->check(false);
    private static final class Update {
        final int code;final long size;final String name,url,sha,signer,notes;
        Update(JSONObject o){code=o.optInt("versionCode");name=o.optString("versionName");
            url=o.optString("apkUrl");sha=o.optString("sha256");signer=o.optString("signerSha256");size=o.optLong("sizeBytes");notes=o.optString("changelog");
        }
    }
    NativeUpdater(Activity a,TokenSource source){this(a,source,()->true);}
    NativeUpdater(Activity a,TokenSource source,PromptPermission allowed){activity=a;tokens=source;prompt=allowed;}
    static boolean allowedUrl(String url){return NativeUpdatePolicy.allowedApk(url);}
    static boolean validOffer(JSONObject o,String pkg,int installed,String signer){return NativeUpdatePolicy.validOffer(o,pkg,installed,signer);}
    private String token(){String t=tokens.current();return t==null?"":t;}
    private boolean owner(String expected){return !expected.isEmpty()&&expected.equals(token());}
    private HttpsURLConnection connection(String url,String bearer,Update update,String signer)throws Exception{
        boolean metadata=update==null;
        if(bearer==null||bearer.isEmpty()||bearer.length()>4096||bearer.indexOf('\r')>=0||bearer.indexOf('\n')>=0)
            throw new SecurityException("Sessão indisponível");
        if(metadata?!url.equals(METADATA):!allowedUrl(url))throw new SecurityException("Origem inválida");
        HttpsURLConnection c=(HttpsURLConnection)new URL(url).openConnection();
        c.setInstanceFollowRedirects(false);c.setConnectTimeout(7000);c.setReadTimeout(15000);c.setUseCaches(false);
        c.setRequestProperty("Accept",metadata?"application/json":"application/vnd.android.package-archive");
        // No redirect is accepted; neither session token nor private release
        // authorization ever leaves this exact HTTPS origin.
        try{
            if(metadata){
                byte[] body=NativeApi.json("token",bearer,"packageName",NativeUpdatePolicy.PACKAGE,
                    "installedVersionCode",BuildConfig.VERSION_CODE,"signerSha256",signer).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
                c.setRequestMethod("POST");c.setDoOutput(true);c.setRequestProperty("Content-Type","application/json");
                c.setFixedLengthStreamingMode(body.length);
                try(OutputStream out=c.getOutputStream()){out.write(body);}
            }else{
                c.setRequestProperty("Authorization","Bearer "+bearer);
                c.setRequestProperty("X-WV-Package",NativeUpdatePolicy.PACKAGE);
                c.setRequestProperty("X-WV-Installed-Version-Code",String.valueOf(BuildConfig.VERSION_CODE));
                c.setRequestProperty("X-WV-Release-SHA256",update.sha);
                c.setRequestProperty("X-WV-Signer-SHA256",signer);
            }
            int status=c.getResponseCode();
            if(status==200)return c;
            if(status==401||status==403||status==404||status==409||status==429)throw new SecurityException("Oferta privada indisponível");
            throw new IOException("HTTP "+status);
        }catch(Exception e){c.disconnect();throw e;}
    }
    @SuppressWarnings("deprecation") private String installedSigner()throws Exception{
        PackageInfo info=activity.getPackageManager().getPackageInfo(activity.getPackageName(),signatureFlags());
        return NativeUpdatePolicy.signerSha(certificates(signatures(info)));
    }
    void check(boolean manual){
        if(closed)return;
        if(!BuildConfig.DEBUG||!NativeUpdatePolicy.PACKAGE.equals(activity.getPackageName())){
            if(manual)toast("Atualizações da versão de loja são gerenciadas pela loja de aplicativos.");return;
        }
        final String bearer=token();
        if(bearer.isEmpty()){if(manual)toast("Conecte sua conta para verificar atualizações privadas.");return;}
        if(checking||busy||offerDialog!=null)return;
        if(manual){main.removeCallbacks(retry);autoRetries=0;}
        checking=true;
        worker.submit(()->{Update offer=null;boolean reached=false,retryable=false;
            try{
                String signer=installedSigner();if(signer.isEmpty())throw new SecurityException();
                HttpsURLConnection c=connection(METADATA,bearer,null,signer);
                String raw;
                try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                    byte[] buf=new byte[4096];int n;while((n=in.read(buf))!=-1){if(closed||out.size()+n>65536)throw new IOException();out.write(buf,0,n);}raw=out.toString("UTF-8");
                }finally{c.disconnect();}
                JSONObject o=new JSONObject(raw);reached=true;
                if(validOffer(o,activity.getPackageName(),BuildConfig.VERSION_CODE,signer))offer=new Update(o);
            }catch(SecurityException unavailable){/* never retry access denial */}
            catch(Exception e){retryable=true;}
            final Update update=offer;final boolean success=reached,again=retryable;
            main.post(()->{
                checking=false;if(closed||activity.isFinishing()||!owner(bearer))return;
                if(update==null){
                    if(manual)toast(success?"Nenhuma atualização compatível disponível.":"Canal privado de atualização indisponível.");
                    else if(again&&autoRetries<2){autoRetries++;main.removeCallbacks(retry);main.postDelayed(retry,autoRetries==1?15000L:45000L);}
                    return;
                }
                autoRetries=0;
                acceptOffer(update,bearer,manual);
            });
        });
    }
    private void acceptOffer(Update update,String bearer,boolean manual){
        int declined=activity.getSharedPreferences("wv_native_update",Activity.MODE_PRIVATE).getInt("declined",0);
        if(!owner(bearer)||!NativeUpdatePolicy.shouldOffer(update.code,declined,manual))return;
        deferred=update;deferredOwner=bearer;showDeferred();
    }
    // In-process instrumentation only; no Intents or external fixture switch.
    void offerFixture(JSONObject json)throws Exception{
        if(!BuildConfig.DEBUG)throw new SecurityException("Fixture restrita");
        if(validOffer(json,activity.getPackageName(),BuildConfig.VERSION_CODE,installedSigner()))
            acceptOffer(new Update(json),token(),false);
    }
    void showWhenReady(){if(!prompt.ready())deferOpenOffer();else{if(pending!=null&&!installing&&!awaitingPermission)install();showDeferred();}}
    private void deferOpenOffer(){
        if(offerDialog==null)return;
        if(!busy&&shownOffer!=null&&owner(shownOwner)){deferred=shownOffer;deferredOwner=shownOwner;}
        offerDialog.dismiss(); // not a user decline
    }
    private void showDeferred(){
        if(closed||!foreground||!prompt.ready()||busy||offerDialog!=null||deferred==null||activity.isFinishing())return;
        Update offer=deferred;String bearer=deferredOwner;
        deferred=null;deferredOwner="";
        if(!owner(bearer))return;
        final String notes=offer.notes.length()>1200?offer.notes.substring(0,1200):offer.notes;
        final Runnable decline=()->activity.getSharedPreferences("wv_native_update",Activity.MODE_PRIVATE).edit().putInt("declined",offer.code).apply();
        AlertDialog d=new AlertDialog.Builder(activity).setTitle("Nova versão do WhoVision")
            .setMessage("Versão "+offer.name+" disponível.\n"+(notes.isEmpty()?"Atualize sem perder seus dados.":notes))
            .setPositiveButton("Atualizar agora",(dialog,w)->{if(owner(bearer))download(offer,bearer);})
            .setNegativeButton("Continuar",(dialog,w)->decline.run()).setOnCancelListener(dialog->decline.run()).create();
        d.setOnDismissListener(dialog->{if(offerDialog==d){offerDialog=null;shownOffer=null;shownOwner="";}});
        offerDialog=d;shownOffer=offer;shownOwner=bearer;d.show();
    }
    private void download(Update update,String bearer){
        if(busy||closed||!owner(bearer))return;busy=true;downloadCancelled=false;
        progress=new ProgressDialog(activity);progress.setTitle("Atualizando WhoVision");
        progress.setMessage("Baixando e verificando a assinatura…");progress.setProgressStyle(ProgressDialog.STYLE_HORIZONTAL);
        progress.setMax(100);progress.setCancelable(true);progress.setOnCancelListener(d->downloadCancelled=true);progress.show();
        worker.submit(()->{File file=null;
            try{
                File dir=new File(activity.getCacheDir(),"native-updates");if(!dir.isDirectory()&&!dir.mkdirs())throw new IOException();
                File[] old=dir.listFiles();if(old!=null)for(File f:old)if(f.isFile()&&f.getName().matches("wv-.*\\.apk"))f.delete();
                file=File.createTempFile("wv-",".apk",dir);MessageDigest digest=MessageDigest.getInstance("SHA-256");
                String signer=installedSigner();if(!update.signer.equals(signer))throw new SecurityException();
                HttpsURLConnection c=connection(update.url,bearer,update,signer);
                try(InputStream in=c.getInputStream();FileOutputStream out=new FileOutputStream(file)){
                    long total=0;long size=c.getContentLength();if(size>MAX_BYTES||size>0&&size!=update.size||dir.getUsableSpace()<update.size+8L*1024*1024)throw new IOException();
                    byte[] b=new byte[65536];int n,last=-1;
                    while((n=in.read(b))!=-1){
                        if(closed||downloadCancelled||(total+=n)>MAX_BYTES||total>update.size)throw new IOException();
                        out.write(b,0,n);digest.update(b,0,n);
                        if(size>0){final int pct=(int)Math.min(99,total*100/size);if(pct!=last){last=pct;main.post(()->{if(progress!=null)progress.setProgress(pct);});}}
                    }
                    if(total!=update.size||(size>0&&total!=size))throw new IOException();
                }finally{c.disconnect();}
                if(!NativeUpdatePolicy.matchesSha(update.sha,digest.digest()))throw new SecurityException();
                verify(file,update.code);
                final File signed=file;main.post(()->{
                    if(closed||downloadCancelled||activity.isFinishing()||!owner(bearer)){signed.delete();clear();return;}
                    pending=signed;pendingOwner=bearer;dismissProgress();
                    if(foreground)install(); // if backgrounded, defer to onResume
                });
            }catch(Exception e){if(file!=null)file.delete();main.post(()->{
                    dismissProgress();busy=false;
                    if(!closed&&!downloadCancelled&&foreground)toast(e instanceof SecurityException?"A versão ou assinatura não corresponde ao aplicativo instalado.":"Não foi possível baixar a atualização. Tente novamente.");
                });}
        });
    }
    @SuppressWarnings("deprecation") private static int signatureFlags(){
        return Build.VERSION.SDK_INT>=28?PackageManager.GET_SIGNING_CERTIFICATES:PackageManager.GET_SIGNATURES;
    }
    @SuppressWarnings("deprecation") private static Signature[] signatures(PackageInfo info){
        if(Build.VERSION.SDK_INT>=28)return info.signingInfo==null?null:info.signingInfo.getApkContentsSigners();
        return info.signatures;
    }
    @SuppressWarnings("deprecation") private static long version(PackageInfo info){
        return Build.VERSION.SDK_INT>=28?info.getLongVersionCode():info.versionCode;
    }
    private static byte[][] certificates(Signature[] signatures){
        if(signatures==null)return null;
        byte[][] out=new byte[signatures.length][];
        for(int i=0;i<signatures.length;i++)out[i]=signatures[i]==null?null:signatures[i].toByteArray();
        return out;
    }
    @SuppressWarnings("deprecation") private void verify(File file,int expected)throws Exception{
        PackageManager pm=activity.getPackageManager();
        PackageInfo current=pm.getPackageInfo(activity.getPackageName(),signatureFlags());
        PackageInfo apk=pm.getPackageArchiveInfo(file.getAbsolutePath(),signatureFlags());
        if(apk==null||!NativeUpdatePolicy.sameArchive(current.packageName,version(current),expected,
          apk.packageName,version(apk),certificates(signatures(current)),certificates(signatures(apk))))throw new SecurityException("Assinatura incompatível");
    }
    private void install(){
        if(pending==null||closed||!foreground||!prompt.ready())return;
        if(!owner(pendingOwner)){clear();return;}
        try{
            if(Build.VERSION.SDK_INT>=26&&!activity.getPackageManager().canRequestPackageInstalls()){
                awaitingPermission=true;activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,Uri.parse("package:"+activity.getPackageName())));return;
            }
            awaitingPermission=false;installing=true;pausedForInstaller=false;
            Uri uri=FileProvider.getUriForFile(activity,activity.getPackageName()+".nativeupdates",pending);
            activity.startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(uri,"application/vnd.android.package-archive").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
        }catch(Exception e){clear();toast("O instalador do Android não está disponível.");}
    }
    void pause(){foreground=false;deferOpenOffer();if(installing||awaitingPermission)pausedForInstaller=true;}
    void resume(){
        foreground=true;
        if(awaitingPermission&&pausedForInstaller){
            awaitingPermission=false;pausedForInstaller=false;if(Build.VERSION.SDK_INT<26||activity.getPackageManager().canRequestPackageInstalls())install();
            else{clear();toast("Instalação não autorizada. Sua versão atual continua intacta.");}
        }else if(installing&&pausedForInstaller)clear();
        else if(pending!=null&&!installing&&!awaitingPermission)install();
        showDeferred();
    }
    private void toast(String message){if(!closed&&!activity.isFinishing())Toast.makeText(activity,message,Toast.LENGTH_LONG).show();}
    private void dismissProgress(){if(progress!=null){progress.dismiss();progress=null;}}
    private void clear(){if(pending!=null)pending.delete();pending=null;pendingOwner="";busy=false;installing=false;awaitingPermission=false;pausedForInstaller=false;dismissProgress();}
    void close(){
        closed=true;worker.shutdownNow();main.removeCallbacks(retry);deferred=null;deferredOwner="";
        if(offerDialog!=null){offerDialog.dismiss();offerDialog=null;}dismissProgress();
        // The OS installer may still be reading a granted URI. Cache files
        // are cleaned on the next explicit download, not mid-install.
        if(!installing&&pending!=null)pending.delete();
    }
}
