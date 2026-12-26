package online.whovision.tv.nativeapp;

import android.app.ActivityManager;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.util.LruCache;
import android.widget.ImageView;
import android.view.View;

import java.io.*;
import java.lang.ref.WeakReference;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.Locale;
import java.util.concurrent.*;

/** Bounded, session-scoped real artwork; never holds a recycled view or Activity alive. */
final class NativeImages {
    interface TestArtwork { Bitmap draw(String url); }
    private static volatile TestArtwork testArtwork;
    static void installTestArtwork(TestArtwork source){
        if(!BuildConfig.DEBUG)throw new SecurityException("Imagens de fixture restritas a debug");
        testArtwork=source;
    }
    private static final Object FILE_LOCK = new Object();
    private static final int MAX_BYTES = 8 * 1024 * 1024;
    private final long diskLimit;
    private static long writesSinceTrim=0;
    private static final long MAX_PIXELS = 24_000_000L;
    private static final String MARKER = ".scope";

    private static final class Scope {
        final String hash;
        Scope(String hash) { this.hash = hash; }
    }

    private final File cache;
    private final ThreadPoolExecutor io,visibleIo;
    private final java.util.concurrent.ConcurrentHashMap<String,java.util.concurrent.FutureTask<Bitmap>> flights=new java.util.concurrent.ConcurrentHashMap<>();
    private final LruCache<String, Bitmap> ram;
    private final java.util.Set<String> warmQueued=java.util.Collections.newSetFromMap(new ConcurrentHashMap<String,Boolean>());
    private final NativeArtwork.FailureMemo failures=new NativeArtwork.FailureMemo();
    private final int decodeWidth, decodeHeight;
    private volatile Scope active;
    private boolean closed;

    NativeImages(Context context) {
        cache = new File(context.getCacheDir(), "wv-native-art");
        cache.mkdirs();
        ActivityManager manager = (ActivityManager) context.getSystemService(Context.ACTIVITY_SERVICE);
        boolean lowRam = (manager != null && manager.isLowRamDevice())
            || Runtime.getRuntime().maxMemory() <= 128L * 1024L * 1024L;
        decodeWidth = lowRam ? 500 : 780;
        decodeHeight = lowRam ? 750 : 1170;
        int workers = lowRam ? 2 : 3;diskLimit=(lowRam?96L:256L)*1024*1024;
        int visibleWorkers=lowRam?2:6;
        visibleIo=new ThreadPoolExecutor(visibleWorkers,visibleWorkers,0,TimeUnit.MILLISECONDS,new ArrayBlockingQueue<>(256),new ThreadPoolExecutor.AbortPolicy());
        // Warm-up must queue every cover of the page/home, not silently
        // discard past a tiny queue: deep bounded queue, oldest scope
        // jobs are dropped on scope switch instead.
        io = new ThreadPoolExecutor(workers, workers, 0, TimeUnit.MILLISECONDS,
            new ArrayBlockingQueue<>(192), new ThreadPoolExecutor.AbortPolicy());
        ram = new LruCache<String, Bitmap>((lowRam ? 12 : 36) * 1024 * 1024) {
            @Override protected int sizeOf(String key, Bitmap bitmap) { return bitmap.getByteCount(); }
        };
    }

    synchronized void scope(String value) {
        if (closed) return;
        if (value == null || value.isEmpty()) { clear(); return; }
        String marker = hash(value);
        if (active != null && marker.equals(active.hash)) return;
        // Each scope switch gets a unique object even if A -> B -> A, so
        // a stale in-flight request cannot paint or repopulate the new cache.
        active = new Scope(marker);
        ram.evictAll();failures.clear();
        io.getQueue().clear();visibleIo.getQueue().clear();warmQueued.clear();
        synchronized (FILE_LOCK) {
            if (!marker.equals(readMarker())) {
                eraseDisk();
                cache.mkdirs();
                try (FileOutputStream out = new FileOutputStream(new File(cache, MARKER))) {
                    out.write(marker.getBytes(StandardCharsets.US_ASCII));
                } catch (IOException ignored) {}
            }
        }
    }

    synchronized void clear() {
        active = null;
        ram.evictAll();
        io.getQueue().clear();visibleIo.getQueue().clear();warmQueued.clear();
        synchronized (FILE_LOCK) { eraseDisk(); }
    }

    synchronized void close() {
        // Normal lifecycle destruction stops jobs but preserves a disk cache
        // for the same authorized scope on next launch. A new scope or
        // explicit logout clears it instead.
        closed = true;
        active = null;
        ram.evictAll();
        io.getQueue().clear();visibleIo.getQueue().clear();warmQueued.clear();
        io.shutdownNow();visibleIo.shutdownNow();
    }

    static String allowed(String candidate) {
        try {
            if (candidate == null || candidate.length() > 2048 || NativeArtwork.isPlaceholder(candidate)) return "";
            if (candidate.startsWith("/api/device/artwork-thumb/")) candidate = NativeApi.ORIGIN + candidate;
            URI uri = new URI(candidate);
            if (!"https".equalsIgnoreCase(uri.getScheme()) || uri.getRawUserInfo() != null
                || uri.getRawFragment() != null || (uri.getPort() != -1 && uri.getPort() != 443)
                || uri.getRawQuery() != null) return "";
            String path = uri.getRawPath();
            if (path == null) return "";
            if ("tv.whovision.online".equalsIgnoreCase(uri.getHost())
                && path.matches("/api/device/artwork-thumb/[A-Za-z0-9_-]{32}")) return uri.toString();
            if ("image.tmdb.org".equalsIgnoreCase(uri.getHost())
                && path.matches("/t/p/(?:[wh][0-9]{2,4}|original)/[A-Za-z0-9_.-]{3,150}")) return uri.toString();
            // Mirror server-approved public static image namespaces only (never raw credentials or streams).
            String host=uri.getHost();if(host!=null&&host.matches("(?i)(?:[a-z0-9-]+\\.)+[a-z][a-z0-9-]+")&&!host.endsWith(".local")&&!host.endsWith(".internal")&&uri.getPort()==-1&&path.matches("(?i)/(?:[^/]+/){0,4}(?:art|artwork|assets|covers?|images?|posters?|static|thumbs?|uploads?)/(?:[^/]+/){0,3}[^/]+\\.(?:jpe?g|png|webp|avif)$")){boolean safe=true;for(String part:path.substring(1).split("/"))if(!part.matches("[A-Za-z0-9_.-]{1,160}")||part.equals(".")||part.equals("..")||part.matches("(?i)live|movie|series|play|stream|get|token|api|playlist|m3u|xtream|auth")){safe=false;break;}if(safe)return uri.toString();}
        } catch (Exception ignored) {}
        return "";
    }

    static String allowed(String candidate,boolean wide){
        String real=allowed(candidate);return real.isEmpty()?"":allowed(NativeArtwork.tmdbSized(real,wide));
    }
    void show(ImageView image,String candidate){show(image,candidate,null);}
    void show(ImageView image,String candidate,Runnable loaded){
        showCandidates(image,java.util.Collections.singletonList(candidate),null,loaded);
    }
    /** Every candidate belongs to the server/list, not an invented poster.
     * Try cached real art immediately and move to next authorized source
     * on decoder/network/role failure. Skip temporarily failed origins. */
    void showCandidates(ImageView image,java.util.List<String> candidates,NativeArtwork.Role role,Runnable loaded){showCandidates(image,candidates,role,loaded,null,null);}
    void showCandidates(ImageView image,java.util.List<String> candidates,NativeArtwork.Role role,Runnable loaded,Runnable failed,String stableIdentity){
        Scope scope=active;image.setImageDrawable(null);
        java.util.List<String> urls=new java.util.ArrayList<>();
        if(candidates!=null)for(String c:candidates){String real=role==null?allowed(c):allowed(c,NativeArtwork.wide(role));if(!real.isEmpty()&&!urls.contains(real))urls.add(real);}
        String sourceIdentity=NativeArtwork.sourceIdentity(stableIdentity,urls);
        String stable=scope==null||sourceIdentity.isEmpty()?"":hash(NativeArtwork.identity(scope.hash,"item",sourceIdentity,String.valueOf(role)));
        String request=scope==null?"":hash(scope.hash+"|"+urls.toString()+"|"+role+"|"+stable+"|"+System.nanoTime());
        image.setTag(request);if(scope==null)return;
        final boolean feature=role==NativeArtwork.Role.FEATURE;
        Bitmap known=stable.isEmpty()?null:ram.get(stable);
        boolean previewPainted=false;
        if(known!=null&&(role==null||NativeArtwork.acceptable(role,known.getWidth(),known.getHeight()))){
            image.setImageBitmap(known);if(loaded!=null)loaded.run();
            if(!feature||NativeArtwork.featureLandscape(known.getWidth(),known.getHeight())||urls.size()==1)return;
            previewPainted=true;
        }
        boolean onlyFixtures=!urls.isEmpty();
        for(String src:urls){
            if(!(BuildConfig.DEBUG&&testArtwork!=null&&src.contains("/wv_fixture_")))onlyFixtures=false;
            if(BuildConfig.DEBUG&&testArtwork!=null&&src.startsWith("https://image.tmdb.org/t/p/")&&src.contains("/wv_fixture_")){
                Bitmap fixture=testArtwork.draw(src);if(fixture!=null&&(role==null||NativeArtwork.acceptable(role,fixture.getWidth(),fixture.getHeight()))){
                    if(!feature||NativeArtwork.featureLandscape(fixture.getWidth(),fixture.getHeight())){image.setImageBitmap(fixture);if(loaded!=null)loaded.run();return;}
                    if(!previewPainted){image.setImageBitmap(fixture);if(loaded!=null)loaded.run();previewPainted=true;}
                }
            }
            known=ram.get(hash(scope.hash+"|"+src));
            if(known!=null&&scope==active&&(role==null||NativeArtwork.acceptable(role,known.getWidth(),known.getHeight()))){
                if(!feature||NativeArtwork.featureLandscape(known.getWidth(),known.getHeight())){
                    if(!stable.isEmpty())ram.put(stable,known);image.setImageBitmap(known);if(loaded!=null)loaded.run();return;
                }
                if(!previewPainted){image.setImageBitmap(known);if(loaded!=null)loaded.run();previewPainted=true;}
            }
        }
        if(onlyFixtures){if(!previewPainted&&failed!=null)failed.run();return;}
        final boolean initialPreview=previewPainted;
        WeakReference<ImageView> target=new WeakReference<>(image);
        Runnable job=()->{
            if(!validTarget(target,request,scope))return;
            Bitmap cached=stable.isEmpty()?null:readStable(stable,scope);
            boolean portraitPainted=initialPreview;
            if(cached!=null&&(role==null||NativeArtwork.acceptable(role,cached.getWidth(),cached.getHeight()))){
                ram.put(stable,cached);
                if(!feature||NativeArtwork.featureLandscape(cached.getWidth(),cached.getHeight())){deliver(target,request,scope,cached,loaded);return;}
                if(!portraitPainted){deliver(target,request,scope,cached,loaded);portraitPainted=true;}
            }
            for(String src:urls){
                if(!validTarget(target,request,scope))return;
                String key=hash(scope.hash+"|"+src),failureKey=key+"|"+String.valueOf(role);
                if(failures.isFailed(failureKey,System.currentTimeMillis()))continue;
                Bitmap bitmap=ram.get(key);if(bitmap==null)bitmap=loadShared(key,src,scope);
                if(bitmap==null||(role!=null&&!NativeArtwork.acceptable(role,bitmap.getWidth(),bitmap.getHeight()))){
                    if(scope==active)failures.markFailed(failureKey,System.currentTimeMillis());continue;}
                synchronized(this){if(scope!=active)return;ram.put(key,bitmap);}
                if(feature&&!NativeArtwork.featureLandscape(bitmap.getWidth(),bitmap.getHeight())){
                    if(!portraitPainted){synchronized(this){if(scope!=active)return;if(!stable.isEmpty())ram.put(stable,bitmap);}deliver(target,request,scope,bitmap,loaded);portraitPainted=true;}
                    continue; // Visible real portrait is good, but a real landscape can still upgrade this slot.
                }
                synchronized(this){if(scope!=active)return;if(!stable.isEmpty())ram.put(stable,bitmap);}
                deliver(target,request,scope,bitmap,loaded);
                return; // Source bytes already persisted under the scoped URL.
            }
            if(!portraitPainted&&failed!=null)deliver(target,request,scope,null,failed);
        };
        // GridView may bind a new child before attachment; only cancel on an
        // actual detach/rebind, not while constructing its first frame.
        image.addOnAttachStateChangeListener(new View.OnAttachStateChangeListener(){
            public void onViewAttachedToWindow(View v){}
            public void onViewDetachedFromWindow(View v){
                v.removeOnAttachStateChangeListener(this);
                visibleIo.remove(job);
                if(request.equals(v.getTag()))v.setTag(null);
            }
        });
        enqueueVisible(job,target,request,scope,failed,0);
    }
    private boolean validTarget(WeakReference<ImageView> ref,String request,Scope scope){
        ImageView view=ref.get();return view!=null&&scope==active&&request.equals(view.getTag());
    }
    private void enqueueVisible(Runnable job,WeakReference<ImageView> target,String request,Scope scope,Runnable failed,int retry){
        if(!validTarget(target,request,scope)||closed)return;
        try{visibleIo.execute(job);}catch(RejectedExecutionException saturated){
            ImageView view=target.get();
            if(view!=null&&retry<2)view.postDelayed(()->enqueueVisible(job,target,request,scope,failed,retry+1),200L*(retry+1));
            else if(failed!=null)deliver(target,request,scope,null,failed);
        }
    }
    private void deliver(WeakReference<ImageView> ref,String request,Scope scope,Bitmap bitmap,Runnable action){
        ImageView current=ref.get();if(current!=null)current.post(()->{ImageView v=ref.get();if(v!=null&&scope==active&&request.equals(v.getTag())){if(bitmap!=null)v.setImageBitmap(bitmap);if(action!=null)action.run();}});
    }
    private Bitmap readStable(String key,Scope scope){try{byte[] bytes;synchronized(FILE_LOCK){if(scope!=active||!scope.hash.equals(readMarker()))return null;File f=new File(cache,key);if(!f.isFile())return null;f.setLastModified(System.currentTimeMillis());bytes=read(new FileInputStream(f));}return decode(bytes);}catch(Exception ignored){return null;}}
    private void saveStable(String key,Bitmap bitmap,Scope scope,boolean logo){
        try{if(scope!=active)return;ByteArrayOutputStream bytes=new ByteArrayOutputStream();bitmap.compress(logo?Bitmap.CompressFormat.PNG:Bitmap.CompressFormat.JPEG,92,bytes);if(bytes.size()>MAX_BYTES)return;synchronized(FILE_LOCK){if(scope!=active||!scope.hash.equals(readMarker())||cache.getUsableSpace()<32L*1024*1024)return;File f=new File(cache,key);if(f.isFile())return;try(FileOutputStream out=new FileOutputStream(f)){bytes.writeTo(out);}trimAfterWrite(bytes.size());}}catch(Exception ignored){}
    }
    /** Queue every cover (deduped) so the next open is instant. */
    void warm(java.util.List<String> candidates){warm(active,candidates);}
    void warmForScope(String expected,java.util.List<String> candidates){
        Scope scope=active;if(scope==null||!scope.hash.equals(hash(expected)))return;
        warm(scope,candidates);
    }
    private void warm(Scope scope,java.util.List<String> candidates) {
        if (scope == null || candidates == null) return;
        for (String candidate : NativeParity.warmupOrder(candidates)) {
            String src = allowed(candidate);
            if (src.isEmpty()) continue;
            if(BuildConfig.DEBUG&&testArtwork!=null&&src.contains("/wv_fixture_"))continue;
            String key = hash(scope.hash + "|" + src);
            if (ram.get(key) != null || failures.isFailed(key+"|warm",System.currentTimeMillis()) || !warmQueued.add(key)) continue;
            try{io.execute(() -> {
                try{
                    if (scope != active) return;
                    Bitmap bitmap = loadShared(key, src, scope);
                    synchronized (this) {
                        if (scope == active) {
                            if(bitmap != null)ram.put(key,bitmap);
                            else failures.markFailed(key+"|warm",System.currentTimeMillis());
                        }
                    }
                }finally{warmQueued.remove(key);}
            });}catch(RejectedExecutionException saturated){warmQueued.remove(key);}
        }
    }

    /** Prepare a bounded set of visible covers; return only successful loads before the wait budget. */
    int warmInitial(java.util.List<String> candidates,long budgetMs){
        Scope scope=active;if(scope==null||closed)return 0;
        java.util.LinkedHashSet<String> urls=new java.util.LinkedHashSet<>();
        if(candidates!=null)for(String candidate:candidates){String src=allowed(candidate);if(!src.isEmpty()&&urls.size()<28)urls.add(src);}
        java.util.concurrent.CountDownLatch done=new java.util.concurrent.CountDownLatch(urls.size());
        java.util.concurrent.atomic.AtomicInteger success=new java.util.concurrent.atomic.AtomicInteger();
        for(String src:urls){
            String key=hash(scope.hash+"|"+src);if(ram.get(key)!=null){success.incrementAndGet();done.countDown();continue;}
            if(BuildConfig.DEBUG&&testArtwork!=null&&src.contains("/wv_fixture_")){Bitmap b=testArtwork.draw(src);if(b!=null&&scope==active){ram.put(key,b);success.incrementAndGet();}done.countDown();continue;}
            try{visibleIo.execute(()->{try{if(scope!=active)return;Bitmap b=loadShared(key,src,scope);if(b!=null&&scope==active){ram.put(key,b);success.incrementAndGet();}}finally{done.countDown();}});}catch(java.util.concurrent.RejectedExecutionException ignored){done.countDown();}
        }
        try{done.await(Math.max(1,budgetMs),java.util.concurrent.TimeUnit.MILLISECONDS);}catch(InterruptedException interrupted){Thread.currentThread().interrupt();}
        return success.get();
    }

    /** A warm target is a real role-specific card, not a guessed URL. */
    static final class WarmTarget {
        final java.util.List<String> candidates;final NativeArtwork.Role role;
        WarmTarget(java.util.List<String> urls,NativeArtwork.Role role){candidates=urls;this.role=role;}
    }
    int warmInitialTargets(java.util.List<WarmTarget> targets,String expected,long budgetMs){
        Scope scope=active;if(scope==null||closed||!scope.hash.equals(hash(expected))||targets==null||targets.isEmpty())return 0;
        int count=Math.min(NativeEntrySyncPlan.MAX_ART,targets.size());
        CountDownLatch done=new CountDownLatch(count);
        java.util.concurrent.atomic.AtomicInteger success=new java.util.concurrent.atomic.AtomicInteger();
        for(int n=0;n<count;n++){
            WarmTarget target=targets.get(n);
            try{visibleIo.execute(()->{
                try{
                    if(scope!=active||target==null||target.candidates==null)return;
                    for(String candidate:target.candidates){
                        if(scope!=active||Thread.currentThread().isInterrupted())return;
                        String src=allowed(candidate,NativeArtwork.wide(target.role));if(src.isEmpty())continue;
                        String key=hash(scope.hash+"|"+src),failureKey=key+"|"+String.valueOf(target.role);
                        if(failures.isFailed(failureKey,System.currentTimeMillis()))continue;
                        Bitmap bitmap=ram.get(key);
                        if(bitmap==null&&BuildConfig.DEBUG&&testArtwork!=null&&src.contains("/wv_fixture_"))bitmap=testArtwork.draw(src);
                        if(bitmap==null)bitmap=loadShared(key,src,scope);
                        if(bitmap!=null&&scope==active&&NativeArtwork.acceptable(target.role,bitmap.getWidth(),bitmap.getHeight())){
                            ram.put(key,bitmap);success.incrementAndGet();return;
                        }
                        if(scope==active)failures.markFailed(failureKey,System.currentTimeMillis());
                    }
                }finally{done.countDown();}
            });}catch(RejectedExecutionException ignored){done.countDown();}
        }
        try{done.await(Math.max(1,budgetMs),TimeUnit.MILLISECONDS);}catch(InterruptedException stop){Thread.currentThread().interrupt();}
        return success.get();
    }

    /** Visible and prefetch workers share one network/decode per scoped URL. */
    private Bitmap loadShared(String key,String src,Scope scope){
        if(scope!=active||Thread.currentThread().isInterrupted())return null;Bitmap cached=ram.get(key);if(cached!=null)return cached;
        java.util.concurrent.FutureTask<Bitmap> mine=new java.util.concurrent.FutureTask<>(()->{Bitmap value=load(key,src,scope);if(value!=null&&scope==active)ram.put(key,value);return value;});
        java.util.concurrent.FutureTask<Bitmap> existing=flights.putIfAbsent(key,mine);java.util.concurrent.FutureTask<Bitmap> task=existing==null?mine:existing;
        try{if(existing==null)mine.run();return task.get();}catch(InterruptedException e){Thread.currentThread().interrupt();return null;}catch(Exception ignored){return null;}finally{if(existing==null)flights.remove(key,mine);}
    }
    private Bitmap load(String key, String src, Scope scope) {
        File f = new File(cache, key);
        byte[] data = null;
        synchronized (FILE_LOCK) {
            if (scope != active) return null;
            if (scope.hash.equals(readMarker()) && f.isFile()) {
                try {
                    data = read(new FileInputStream(f));
                    f.setLastModified(System.currentTimeMillis());
                } catch (IOException ignored) { f.delete(); }
            }
        }
        if (data != null) {
            Bitmap cached = decode(data);
            if (cached != null) return cached;
            synchronized (FILE_LOCK) {
                if (scope == active && scope.hash.equals(readMarker())) f.delete();
            }
        }
        if (scope != active || Thread.currentThread().isInterrupted()) return null;
        try {
            URL url=new URL(src);
            for(int hop=0;hop<3;hop++){
                if(allowed(url.toExternalForm()).isEmpty()||!publicImageHost(url.getHost()))return null;
                HttpURLConnection connection=(HttpURLConnection)url.openConnection();
                try{
                    connection.setInstanceFollowRedirects(false);connection.setUseCaches(false);connection.setConnectTimeout(6500);connection.setReadTimeout(15000);connection.setRequestProperty("Accept","image/*");
                    int status=connection.getResponseCode();
                    if(status==301||status==302||status==303||status==307||status==308){String location=connection.getHeaderField("Location");if(location==null)return null;url=new URL(url,location);continue;}
                    if(status!=200||connection.getContentLength()>MAX_BYTES)return null;
                    data=read(connection.getInputStream());break;
                }finally{connection.disconnect();}
            }
            if(data==null)return null;
            if (scope != active) return null;
            Bitmap bitmap = decode(data);
            if (bitmap != null) {
                synchronized (FILE_LOCK) {
                    if (scope == active && scope.hash.equals(readMarker()) && !f.exists() && cache.getUsableSpace()>32L*1024*1024) {
                        try (FileOutputStream out = new FileOutputStream(f)) { out.write(data); }
                        catch (IOException ignored) { f.delete(); }
                        trimAfterWrite(data.length);
                    }
                }
            }
            return bitmap;
        } catch (Exception ignored) { return null; }
    }

    private static boolean publicImageHost(String host){
        if("tv.whovision.online".equalsIgnoreCase(host)||"image.tmdb.org".equalsIgnoreCase(host))return true;
        try{for(InetAddress ip:InetAddress.getAllByName(host)){
            byte[] a=ip.getAddress();int first=a[0]&255;
            if(ip.isAnyLocalAddress()||ip.isLoopbackAddress()||ip.isLinkLocalAddress()||ip.isSiteLocalAddress()||ip.isMulticastAddress()||(a.length==16&&(first&254)==252)||(a.length==4&&(first==0||first==100&&(a[1]&255)>=64&&(a[1]&255)<=127||first>=224)))return false;
        }return true;}catch(Exception ignored){return false;}
    }
    private Bitmap decode(byte[] data) {
        try {
            BitmapFactory.Options options = new BitmapFactory.Options();
            options.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(data, 0, data.length, options);
            if (options.outWidth <= 0 || options.outHeight <= 0
                || (long) options.outWidth * options.outHeight > MAX_PIXELS) return null;
            options.inSampleSize = 1;
            // Halve only while the result still meets the target size, so
            // a cover is never decoded below display quality.
            while (options.outWidth / (options.inSampleSize * 2) >= decodeWidth
                && options.outHeight / (options.inSampleSize * 2) >= decodeHeight)
                options.inSampleSize *= 2;
            options.inJustDecodeBounds = false;
            return BitmapFactory.decodeByteArray(data, 0, data.length, options);
        } catch (RuntimeException | OutOfMemoryError ignored) { return null; }
    }

    /** The marker contains only a cryptographic scope digest, not any token. */
    private String readMarker() {
        File marker = new File(cache, MARKER);
        if (!marker.isFile() || marker.length() != 64) return "";
        try (InputStream in = new FileInputStream(marker)) {
            byte[] value = new byte[64];
            int offset = 0;
            while (offset < value.length) {
                int count = in.read(value, offset, value.length - offset);
                if (count <= 0) return "";
                offset += count;
            }
            return new String(value, StandardCharsets.US_ASCII);
        } catch (IOException ignored) { return ""; }
    }

    private void eraseDisk() {
        writesSinceTrim=0;
        File[] files = cache.listFiles();
        if (files != null) for (File f : files) if (f.isFile()) f.delete();
    }

    private void trimAfterWrite(long bytes){writesSinceTrim+=bytes;if(writesSinceTrim>=4L*1024*1024||cache.getUsableSpace()<48L*1024*1024){writesSinceTrim=0;trim();}}
    private void trim() {
        File[] files = cache.listFiles(f -> f.isFile() && !MARKER.equals(f.getName()));
        if (files == null) return;
        Arrays.sort(files, (a,b) -> Long.compare(a.lastModified(), b.lastModified()));
        long total = 0;
        for (File f : files) total += f.length();
        for (File f : files) {
            if (total <= diskLimit) break;
            long bytes = f.length();
            if (f.delete()) total -= bytes;
        }
    }

    private static byte[] read(InputStream input) throws IOException {
        try (InputStream in = input; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] bytes = new byte[8192];
            int count;
            while ((count = in.read(bytes)) >= 0) {
                if (Thread.currentThread().isInterrupted()) throw new IOException("Consulta encerrada");
                if (out.size() + count > MAX_BYTES) throw new IOException("Imagem excede limite");
                out.write(bytes, 0, count);
            }
            return out.toByteArray();
        }
    }

    private static String hash(String text) {
        try {
            byte[] value = MessageDigest.getInstance("SHA-256").digest(text.getBytes(StandardCharsets.UTF_8));
            StringBuilder result = new StringBuilder(64);
            for (byte b : value) result.append(String.format(Locale.US, "%02x", b & 255));
            return result.toString();
        } catch (Exception ex) { throw new IllegalStateException(ex); }
    }
}
