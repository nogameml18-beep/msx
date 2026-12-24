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
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Locale;
import java.util.concurrent.*;

/** Bounded, session-scoped real artwork; never holds a recycled view or Activity alive. */
final class NativeImages {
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
    private final int decodeWidth, decodeHeight;
    private volatile Scope active;
    private boolean closed;
    // Uma busca por capa: show()+warm() da mesma URL juntam-se ao
    // mesmo job (antes baixavam/decodificavam em duplicado, e a
    // fila DiscardOldest descartava jobs em silencio).
    private final Map<String, List<Waiter>> inFlight = new HashMap<>();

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
            new ArrayBlockingQueue<>(2048), new ThreadPoolExecutor.AbortPolicy());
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
        ram.evictAll();
        inFlight.clear();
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
        inFlight.clear();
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
        inFlight.clear();
        io.getQueue().clear();
        io.shutdownNow();
    }

    static String allowed(String candidate) {
        try {
            if (candidate == null || candidate.length() > 2048) return "";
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

    private static final class Waiter {
        final WeakReference<ImageView> view; final String tag; final Runnable onFailure;
        Waiter(ImageView view, String tag, Runnable onFailure) {
            this.view = new WeakReference<>(view); this.tag = tag; this.onFailure = onFailure;
        }
    }

    void show(ImageView image, String candidate) {
        java.util.List<String> one = new ArrayList<>();
        one.add(candidate);
        show(image, one);
    }

    /** Capa com cadeia de reserva: se a primeira URL real falhar
     *  (404/timeout/decode), tenta a proxima em vez de deixar o
     *  card preto para sempre. Nada ficticio: so URLs do payload. */
    void show(ImageView image, java.util.List<String> candidates) {
        Scope scope = active;
        java.util.List<String> srcs = new ArrayList<>();
        if (candidates != null) for (String candidate : candidates) {
            String src = allowed(candidate);
            if (!src.isEmpty() && !srcs.contains(src)) srcs.add(src);
        }
        String tag = scope == null ? "" : hash(scope.hash + "|" + srcs);
        image.setTag(tag);
        image.setImageDrawable(null);
        if (scope == null || srcs.isEmpty()) return;
        for (String src : srcs) {
            Bitmap known = ram.get(hash(scope.hash + "|" + src));
            if (known != null && scope == active) {
                image.setImageBitmap(known);
                return;
            }
        }
        showAttempt(image, srcs, 0, scope, tag);
    }

    private void showAttempt(ImageView image, java.util.List<String> srcs,
            int index, Scope scope, String tag) {
        if (index >= srcs.size() || scope != active) return;
        String src = srcs.get(index);
        String key = hash(scope.hash + "|" + src);
        enqueue(key, src, scope, new Waiter(image, tag,
            () -> showAttempt(image, srcs, index + 1, scope, tag)));
    }

    /** Queue every cover (deduped) so the next open is instant. */
    void warm(java.util.List<String> candidates) {
        Scope scope = active;
        if (scope == null || candidates == null) return;
        for (String candidate : NativeParity.warmupOrder(candidates)) {
            String src = allowed(candidate);
            if (src.isEmpty()) continue;
            String key = hash(scope.hash + "|" + src);
            if (ram.get(key) != null) continue;
            enqueue(key, src, scope, null);
        }
    }

    private void enqueue(String key, String src, Scope scope, Waiter waiter) {
        final List<Waiter> mine;
        synchronized (this) {
            // Apos close() (onDestroy) callbacks tardios nao podem
            // lancar RejectedExecutionException e derrubar o app.
            if (closed || scope != active) return;
            List<Waiter> waiters = inFlight.get(key);
            if (waiters != null) {
                if (waiter != null) waiters.add(waiter);
                return;
            }
            waiters = new ArrayList<>();
            if (waiter != null) waiters.add(waiter);
            inFlight.put(key, waiters);
            mine = waiters;
        }
        try {
            io.execute(() -> {
                Bitmap bitmap = null;
                try {
                    if (scope == active) bitmap = load(key, src, scope);
                } finally {
                    List<Waiter> done;
                    synchronized (this) {
                        // So remove a propria lista: A->B->A reusa a
                        // chave e o job velho nao pode roubar os
                        // waiters do job novo.
                        done = inFlight.get(key) == mine ? inFlight.remove(key) : mine;
                        if (bitmap != null && scope == active) ram.put(key, bitmap);
                    }
                    if (done != null) for (Waiter target : done) {
                        ImageView view = target.view.get();
                        if (view == null) continue;
                        if (bitmap != null && scope == active) {
                            final Bitmap ready = bitmap;
                            view.post(() -> {
                                ImageView current = target.view.get();
                                if (current != null && target.tag.equals(current.getTag())
                                        && scope == active) current.setImageBitmap(ready);
                            });
                        } else if (target.onFailure != null && scope == active
                                && target.tag.equals(view.getTag())) {
                            target.onFailure.run();
                        }
                    }
                }
            });
        } catch (RejectedExecutionException full) {
            // Fila cheia/fechada: libera a chave para a proxima
            // abertura tentar de novo, sem crash nem capa presa.
            synchronized (this) { if (inFlight.get(key) == mine) inFlight.remove(key); }
            if (waiter != null && waiter.onFailure != null) waiter.onFailure.run();
        }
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
        long total = 0;
        for (File f : files) total += f.length();
        // Ordenar a cada capa gravada (sob FILE_LOCK) custava
        // O(n log n) por imagem e serializava todas as capas.
        if (total <= DISK_BYTES) return;
        Arrays.sort(files, (a,b) -> Long.compare(a.lastModified(), b.lastModified()));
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
