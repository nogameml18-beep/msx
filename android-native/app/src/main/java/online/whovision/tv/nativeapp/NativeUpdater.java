package online.whovision.tv.nativeapp;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.widget.Toast;
import androidx.core.content.FileProvider;
import org.json.JSONObject;
import java.io.*;
import java.net.URL;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.net.ssl.HttpsURLConnection;

/** Native-only opt-in preview updater. Production AAB never requests unknown-source installs. */
final class NativeUpdater {
    static final String METADATA="https://tv.whovision.online/api/android/native/version";
    static final long MAX_BYTES=100L*1024*1024;
    private final Activity activity;
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private boolean checking,busy,closed,awaitingPermission,installing;
    private File pending;
    private ProgressDialog progress;
    private static final class Update {
        final int code;final String name,url,sha,notes;
        Update(int c,String n,String u,String s,String x){code=c;name=n;url=u;sha=s;notes=x;}
    }
    NativeUpdater(Activity a){activity=a;}
    static boolean allowedUrl(String url){
        try{URL u=new URL(url);String h=u.getHost().toLowerCase(Locale.ROOT);
            return "https".equals(u.getProtocol())&&u.getUserInfo()==null&&u.getRef()==null&&(u.getPort()==-1||u.getPort()==443)
                &&(h.equals("tv.whovision.online")||h.equals("github.com")||h.equals("release-assets.githubusercontent.com")||h.equals("objects.githubusercontent.com"));
        }catch(Exception e){return false;}
    }
    static boolean validOffer(JSONObject o,String pkg,int installed){
        return o!=null&&"native-preview".equals(o.optString("channel"))&&pkg.equals(o.optString("packageName"))&&o.optInt("versionCode")>installed&&
            o.optString("sha256").matches("(?i)[a-f0-9]{64}")&&allowedUrl(o.optString("apkUrl"));
    }
    private HttpsURLConnection connection(String url)throws Exception{
        URL current=new URL(url);
        for(int n=0;n<6;n++){
            if(!allowedUrl(current.toString()))throw new SecurityException("Origem inválida");
            HttpsURLConnection c=(HttpsURLConnection)current.openConnection();c.setInstanceFollowRedirects(false);c.setConnectTimeout(7000);c.setReadTimeout(15000);c.setUseCaches(false);
            int status=c.getResponseCode();if(status==200)return c;
            if(status==301||status==302||status==303||status==307||status==308){String where=c.getHeaderField("Location");c.disconnect();if(where==null)throw new IOException();current=new URL(current,where);}else{c.disconnect();throw new IOException("HTTP "+status);}
        }throw new IOException();
    }
    void check(boolean manual){
        if(closed)return;
        if(!BuildConfig.DEBUG){if(manual)Toast.makeText(activity,"Atualizações da versão de loja são gerenciadas pela loja de aplicativos.",Toast.LENGTH_LONG).show();return;}
        if(checking||busy)return;checking=true;
        worker.submit(()->{Update offer=null;boolean available=false;
            try{String url=METADATA+"?packageName="+java.net.URLEncoder.encode(activity.getPackageName(),"UTF-8")+"&versionCode="+BuildConfig.VERSION_CODE;
                HttpsURLConnection c=connection(url);String raw;
                try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){byte[] buf=new byte[4096];int n;while((n=in.read(buf))!=-1){if(out.size()+n>65536)throw new IOException();out.write(buf,0,n);}raw=out.toString("UTF-8");}finally{c.disconnect();}
                JSONObject o=new JSONObject(raw);available=true;if(validOffer(o,activity.getPackageName(),BuildConfig.VERSION_CODE))offer=new Update(o.optInt("versionCode"),o.optString("versionName"),o.optString("apkUrl"),o.optString("sha256").toLowerCase(Locale.ROOT),o.optString("changelog"));
            }catch(Exception ignored){}
            final Update update=offer;final boolean reached=available;
            activity.runOnUiThread(()->{checking=false;if(closed||activity.isFinishing())return;
                if(update==null){if(manual)Toast.makeText(activity,reached?"Nenhuma atualização compatível disponível.":"Canal de atualização ainda indisponível.",Toast.LENGTH_LONG).show();return;}
                new AlertDialog.Builder(activity).setTitle("Nova versão do WhoVision")
                    .setMessage("Versão "+update.name+" disponível.\n"+(update.notes.isEmpty()?"Atualize sem perder seus dados.":update.notes))
                    .setPositiveButton("Atualizar agora",(d,w)->download(update)).setNegativeButton("Agora não",null).show();});
        });
    }
    private void download(Update update){
        if(busy||closed)return;busy=true;
        progress=new ProgressDialog(activity);progress.setTitle("Atualizando WhoVision");progress.setMessage("Baixando e verificando a assinatura…");progress.setProgressStyle(ProgressDialog.STYLE_HORIZONTAL);progress.setMax(100);progress.setCancelable(false);progress.show();
        worker.submit(()->{File file=null;
            try{File dir=new File(activity.getCacheDir(),"native-updates");if(!dir.isDirectory()&&!dir.mkdirs())throw new IOException();File[] old=dir.listFiles();if(old!=null)for(File f:old)if(f.isFile())f.delete();
                file=File.createTempFile("wv-",".apk",dir);MessageDigest digest=MessageDigest.getInstance("SHA-256");HttpsURLConnection c=connection(update.url);
                try(InputStream in=c.getInputStream();FileOutputStream out=new FileOutputStream(file)){long total=0;long size=c.getContentLength();if(size>MAX_BYTES)throw new IOException();byte[] b=new byte[65536];int n,last=-1;
                    while((n=in.read(b))!=-1){if(closed||(total+=n)>MAX_BYTES)throw new IOException();out.write(b,0,n);digest.update(b,0,n);if(size>0){final int pct=(int)Math.min(99,total*100/size);if(pct!=last){last=pct;activity.runOnUiThread(()->{if(progress!=null)progress.setProgress(pct);});}}}
                    if(total==0||(size>0&&total!=size))throw new IOException();
                }finally{c.disconnect();}
                StringBuilder hex=new StringBuilder();for(byte b:digest.digest())hex.append(String.format(Locale.ROOT,"%02x",b&255));if(!update.sha.equals(hex.toString()))throw new SecurityException();
                verify(file,update.code);final File signed=file;activity.runOnUiThread(()->{if(closed||activity.isFinishing()){signed.delete();return;}pending=signed;dismissProgress();install();});
            }catch(Exception e){if(file!=null)file.delete();activity.runOnUiThread(()->{dismissProgress();busy=false;if(!closed)Toast.makeText(activity,e instanceof SecurityException?"A versão ou assinatura não corresponde ao aplicativo instalado.":"Não foi possível baixar a atualização.",Toast.LENGTH_LONG).show();});}
        });
    }
    @SuppressWarnings("deprecation") private void verify(File file,int expected)throws Exception{
        PackageManager pm=activity.getPackageManager();PackageInfo current=pm.getPackageInfo(activity.getPackageName(),PackageManager.GET_SIGNATURES);
        PackageInfo apk=pm.getPackageArchiveInfo(file.getAbsolutePath(),PackageManager.GET_SIGNATURES);
        if(apk==null||!current.packageName.equals(apk.packageName)||apk.versionCode!=expected||apk.versionCode<=current.versionCode||current.signatures==null||current.signatures.length==0||!Arrays.equals(current.signatures,apk.signatures))throw new SecurityException("Assinatura incompatível");
    }
    private void install(){
        if(pending==null||closed)return;
        try{
            if(Build.VERSION.SDK_INT>=26&&!activity.getPackageManager().canRequestPackageInstalls()){
                awaitingPermission=true;activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,Uri.parse("package:"+activity.getPackageName())));return;
            }
            awaitingPermission=false;installing=true;
            Uri uri=FileProvider.getUriForFile(activity,activity.getPackageName()+".nativeupdates",pending);
            activity.startActivity(new Intent(Intent.ACTION_VIEW).setDataAndType(uri,"application/vnd.android.package-archive").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
        }catch(Exception e){clear();Toast.makeText(activity,"O instalador do Android não está disponível.",Toast.LENGTH_LONG).show();}
    }
    void resume(){
        if(awaitingPermission){awaitingPermission=false;if(Build.VERSION.SDK_INT<26||activity.getPackageManager().canRequestPackageInstalls())install();else{clear();Toast.makeText(activity,"Instalação não autorizada. Sua versão atual continua intacta.",Toast.LENGTH_LONG).show();}}
        else if(installing)clear();
    }
    private void dismissProgress(){if(progress!=null){progress.dismiss();progress=null;}}
    private void clear(){if(pending!=null)pending.delete();pending=null;busy=false;installing=false;awaitingPermission=false;dismissProgress();}
    void close(){closed=true;worker.shutdownNow();dismissProgress();}
}
