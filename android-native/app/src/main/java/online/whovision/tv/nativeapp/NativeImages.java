package online.whovision.tv.nativeapp;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.util.LruCache;
import android.widget.ImageView;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.concurrent.*;

/** Bounds queues, payload and decoded pixels; disk only real trusted artwork. */
final class NativeImages {
    private final File cache;private final ThreadPoolExecutor io=new ThreadPoolExecutor(3,3,0,TimeUnit.MILLISECONDS,new ArrayBlockingQueue<>(72),new ThreadPoolExecutor.DiscardPolicy());
    private final LruCache<String,Bitmap> ram=new LruCache<String,Bitmap>(6*1024*1024){@Override protected int sizeOf(String k,Bitmap v){return v.getByteCount();}};
    private volatile String scope="";
    NativeImages(Context c){cache=new File(c.getCacheDir(),"wv-native-art");cache.mkdirs();}
    void scope(String value){if(!value.equals(scope)){boolean invalidate=!scope.isEmpty();scope=value;ram.evictAll();io.getQueue().clear();if(invalidate)synchronized(cache){File[] files=cache.listFiles();if(files!=null)for(File f:files)f.delete();}}}
    void clear(){scope("");synchronized(cache){File[] files=cache.listFiles();if(files!=null)for(File f:files)f.delete();}}
    void close(){scope("");io.shutdownNow();}
    static String allowed(String candidate){try{if(candidate.startsWith("/api/device/artwork-thumb/"))candidate=NativeApi.ORIGIN+candidate;URI u=new URI(candidate);if(!"https".equals(u.getScheme())||u.getUserInfo()!=null||u.getFragment()!=null||(u.getPort()!=-1&&u.getPort()!=443)||u.getQuery()!=null)return "";if("tv.whovision.online".equals(u.getHost())&&u.getPath().matches("/api/device/artwork-thumb/[A-Za-z0-9_-]{32}"))return u.toString();if("image.tmdb.org".equals(u.getHost())&&u.getPath().matches("/t/p/(?:w[0-9]{2,4}|original)/[A-Za-z0-9_.-]{3,150}"))return u.toString();}catch(Exception bad){}return "";}
    void show(ImageView image,String candidate){String src=allowed(candidate),session=scope;String key=hash(session+"|"+src);image.setTag(key);image.setImageDrawable(null);if(src.isEmpty()||session.isEmpty())return;Bitmap known=ram.get(key);if(known!=null){image.setImageBitmap(known);return;}io.execute(()->{if(!session.equals(scope))return;Bitmap bitmap=load(key,src,session);if(bitmap!=null&&session.equals(scope)){ram.put(key,bitmap);image.post(()->{if(key.equals(image.getTag())&&session.equals(scope))image.setImageBitmap(bitmap);});}});}
    private Bitmap load(String key,String src,String session){File f=new File(cache,key);byte[] data=null;synchronized(cache){if(f.exists())try{data=read(new FileInputStream(f));f.setLastModified(System.currentTimeMillis());}catch(IOException ignored){f.delete();}}
        try{if(data==null){HttpURLConnection c=(HttpURLConnection)new URL(src).openConnection();try{c.setInstanceFollowRedirects(false);c.setConnectTimeout(6500);c.setReadTimeout(8500);if(c.getResponseCode()!=200||c.getContentLength()>524288)return null;data=read(c.getInputStream());}finally{c.disconnect();}}
            BitmapFactory.Options o=new BitmapFactory.Options();o.inJustDecodeBounds=true;BitmapFactory.decodeByteArray(data,0,data.length,o);if(o.outWidth<=0||o.outHeight<=0||((long)o.outWidth)*o.outHeight>24000000)return null;o.inSampleSize=1;while(o.outWidth/o.inSampleSize>600||o.outHeight/o.inSampleSize>900)o.inSampleSize*=2;o.inJustDecodeBounds=false;Bitmap b=BitmapFactory.decodeByteArray(data,0,data.length,o);if(b!=null&&session.equals(scope))synchronized(cache){if(!f.exists()){try(FileOutputStream out=new FileOutputStream(f)){out.write(data);}trim();}}return b;
        }catch(Exception ignored){return null;}}
    private void trim(){File[] files=cache.listFiles();if(files==null)return;Arrays.sort(files,(a,b)->Long.compare(a.lastModified(),b.lastModified()));long total=0;for(File f:files)total+=f.length();for(File f:files){if(total<=8*1024*1024)break;total-=f.length();f.delete();}}
    private static byte[] read(InputStream input)throws IOException{try(InputStream in=input;ByteArrayOutputStream out=new ByteArrayOutputStream()){byte[] b=new byte[8192];int n;while((n=in.read(b))>=0){if(out.size()+n>524288)throw new IOException("Imagem excede limite");out.write(b,0,n);}return out.toByteArray();}}
    private static String hash(String text){try{byte[] d=MessageDigest.getInstance("SHA-256").digest(text.getBytes(StandardCharsets.UTF_8));StringBuilder s=new StringBuilder();for(byte b:d)s.append(String.format(java.util.Locale.US,"%02x",b&255));return s.toString();}catch(Exception ex){throw new IllegalStateException(ex);}}
}
