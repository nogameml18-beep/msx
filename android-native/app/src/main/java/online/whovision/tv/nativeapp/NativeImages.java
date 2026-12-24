package online.whovision.tv.nativeapp;

import android.app.ActivityManager;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.util.LruCache;
import android.widget.ImageView;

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
    private static final int MAX_BYTES = 1536 * 1024;
    private static final int DISK_BYTES = 48 * 1024 * 1024;
    private static final long MAX_PIXELS = 24_000_000L;
    private static final String MARKER = ".scope";

    private static final class Scope {
        final String hash;
        Scope(String hash) { this.hash = hash; }
    }

    private final File cache;
    private final ThreadPoolExecutor io;
    private final LruCache<String, Bitmap> ram;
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
        int workers = lowRam ? 2 : 4;
        // Warm-up must queue every cover of the page/home, not silently
        // discard past a tiny queue: deep bounded queue, oldest scope
        // jobs are dropped on scope switch instead.
        io = new ThreadPoolExecutor(workers, workers, 0, TimeUnit.MILLISECONDS,
            new ArrayBlockingQueue<>(2048), new ThreadPoolExecutor.DiscardOldestPolicy());
        ram = new LruCache<String, Bitmap>((lowRam ? 10 : 24) * 1024 * 1024) {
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
        io.getQueue().clear();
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
        io.getQueue().clear();
        synchronized (FILE_LOCK) { eraseDisk(); }
    }

    synchronized void close() {
        // Normal lifecycle destruction stops jobs but preserves a disk cache
        // for the same authorized scope on next launch. A new scope or
        // explicit logout clears it instead.
        closed = true;
        active = null;
        ram.evictAll();
        io.getQueue().clear();
        io.shutdownNow();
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
                && path.matches("/t/p/(?:w[0-9]{2,4}|original)/[A-Za-z0-9_.-]{3,150}")) return uri.toString();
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
    void showCandidates(ImageView image,java.util.List<String> candidates,NativeArtwork.Role role,Runnable loaded){
        Scope scope=active;image.setImageDrawable(null);
        java.util.List<String> urls=new java.util.ArrayList<>();
        if(candidates!=null)for(String c:candidates){String real=role==null?allowed(c):allowed(c,role==NativeArtwork.Role.BACKDROP);if(!real.isEmpty()&&!urls.contains(real))urls.add(real);}
        String request=scope==null?"":hash(scope.hash+"|"+urls.toString()+"|"+String.valueOf(role));
        image.setTag(request);if(scope==null||urls.isEmpty())return;
        for(String src:urls){
            if(BuildConfig.DEBUG&&testArtwork!=null&&src.startsWith("https://image.tmdb.org/t/p/")&&src.contains("/wv_fixture_")){
                Bitmap fixture=testArtwork.draw(src);if(fixture!=null){image.setImageBitmap(fixture);if(loaded!=null)loaded.run();return;}
            }
            Bitmap known=ram.get(hash(scope.hash+"|"+src));
            if(known!=null&&scope==active&&(role==null||NativeArtwork.acceptable(role,known.getWidth(),known.getHeight()))){
                image.setImageBitmap(known);if(loaded!=null)loaded.run();return;
            }
        }
        WeakReference<ImageView> target=new WeakReference<>(image);
        io.execute(()->{
            for(String src:urls){
                if(scope!=active||target.get()==null)return;
                String key=hash(scope.hash+"|"+src),failureKey=key+"|"+String.valueOf(role);
                if(failures.isFailed(failureKey,System.currentTimeMillis()))continue;
                Bitmap bitmap=ram.get(key);
                if(bitmap==null)bitmap=load(key,src,scope);
                if(bitmap==null||(role!=null&&!NativeArtwork.acceptable(role,bitmap.getWidth(),bitmap.getHeight()))){
                    if(scope==active)failures.markFailed(failureKey,System.currentTimeMillis());continue;
                }
                synchronized(this){if(scope!=active)return;ram.put(key,bitmap);}
                final Bitmap result=bitmap;ImageView current=target.get();
                if(current!=null)current.post(()->{ImageView view=target.get();if(view!=null&&request.equals(view.getTag())&&scope==active){view.setImageBitmap(result);if(loaded!=null)loaded.run();}});
                return;
            }
        });
    }

    /** Queue every cover (deduped) so the next open is instant. */
    void warm(java.util.List<String> candidates) {
        Scope scope = active;
        if (scope == null || candidates == null) return;
        for (String candidate : NativeParity.warmupOrder(candidates)) {
            String src = allowed(candidate);
            if (src.isEmpty()) continue;
            if(BuildConfig.DEBUG&&testArtwork!=null&&src.contains("/wv_fixture_"))continue;
            String key = hash(scope.hash + "|" + src);
            if (ram.get(key) != null) continue;
            io.execute(() -> {
                if (scope != active) return;
                Bitmap bitmap = load(key, src, scope);
                synchronized (this) {
                    if (bitmap != null && scope == active) ram.put(key, bitmap);
                }
            });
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
            try{io.execute(()->{try{if(scope!=active)return;Bitmap b=load(key,src,scope);if(b!=null&&scope==active){ram.put(key,b);success.incrementAndGet();}}finally{done.countDown();}});}catch(java.util.concurrent.RejectedExecutionException ignored){done.countDown();}
        }
        try{done.await(Math.max(1,budgetMs),java.util.concurrent.TimeUnit.MILLISECONDS);}catch(InterruptedException interrupted){Thread.currentThread().interrupt();}
        return success.get();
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
            HttpURLConnection connection = (HttpURLConnection) new URL(src).openConnection();
            try {
                connection.setInstanceFollowRedirects(false);
                connection.setUseCaches(false);
                connection.setConnectTimeout(6500);
                connection.setReadTimeout(8500);
                connection.setRequestProperty("Accept", "image/*");
                if (connection.getResponseCode() != 200 || connection.getContentLength() > MAX_BYTES) return null;
                data = read(connection.getInputStream());
            } finally { connection.disconnect(); }
            if (scope != active) return null;
            Bitmap bitmap = decode(data);
            if (bitmap != null) {
                synchronized (FILE_LOCK) {
                    if (scope == active && scope.hash.equals(readMarker()) && !f.exists()) {
                        try (FileOutputStream out = new FileOutputStream(f)) { out.write(data); }
                        catch (IOException ignored) { f.delete(); }
                        trim();
                    }
                }
            }
            return bitmap;
        } catch (Exception ignored) { return null; }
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
        File[] files = cache.listFiles();
        if (files != null) for (File f : files) if (f.isFile()) f.delete();
    }

    private void trim() {
        File[] files = cache.listFiles(f -> f.isFile() && !MARKER.equals(f.getName()));
        if (files == null) return;
        Arrays.sort(files, (a,b) -> Long.compare(a.lastModified(), b.lastModified()));
        long total = 0;
        for (File f : files) total += f.length();
        for (File f : files) {
            if (total <= DISK_BYTES) break;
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
