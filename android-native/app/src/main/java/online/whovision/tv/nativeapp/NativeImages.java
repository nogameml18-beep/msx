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
    private final boolean lowRam;
    private final NativeArtwork.FailureMemo failures = new NativeArtwork.FailureMemo();
    private volatile Scope active;
    private boolean closed;

    NativeImages(Context context) {
        cache = new File(context.getCacheDir(), "wv-native-art");
        cache.mkdirs();
        ActivityManager manager = (ActivityManager) context.getSystemService(Context.ACTIVITY_SERVICE);
        lowRam = (manager != null && manager.isLowRamDevice())
            || Runtime.getRuntime().maxMemory() <= 128L * 1024L * 1024L;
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
        failures.clear();
        ram.evictAll();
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
        failures.clear();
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

    static String allowed(String candidate) { return allowed(candidate, false); }

    /** Allowlist unchanged (scoped artwork ticket or TMDB CDN); the
     *  TMDB size segment is normalized to the slot so a w185 poster /
     *  w780 backdrop is not shown blurry and an "original" does not
     *  blow the byte cap and vanish. Same real file, right size. */
    static String allowed(String candidate, boolean wide) {
        try {
            if (candidate == null || candidate.length() > 2048
                || NativeArtwork.isPlaceholder(candidate)) return "";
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
                && path.matches("/t/p/(?:w[0-9]{2,4}|original)/[A-Za-z0-9_.-]{3,150}"))
                return NativeArtwork.tmdbSized(uri.toString(), wide);
        } catch (Exception ignored) {}
        return "";
    }

    void show(ImageView image, String candidate) {
        show(image, java.util.Collections.singletonList(candidate),
            NativeArtwork.Role.POSTER);
    }

    /**
     * Show the first real candidate that actually loads and fits the
     * role. A broken URL, a placeholder, a tiny image or an episode
     * still in a poster slot falls through to the next real source
     * (backdrop -> poster whole, poster -> next alias/TMDB complement)
     * instead of leaving a blank/displaced card. A RAM hit anywhere in
     * the chain paints instantly, so a known-broken first source never
     * delays the working fallback on hero/rail rebuilds.
     */
    void show(ImageView image, java.util.List<String> chain, NativeArtwork.Role role) {
        Scope scope = active;
        java.util.List<String> sources = sources(chain, role);
        String tag = scope == null ? "" : hash(scope.hash + "|" + role + "|" + sources);
        image.setTag(tag);
        image.setImageDrawable(null);
        if (scope == null || sources.isEmpty()) return;
        for (String src : sources) {
            Bitmap known = ram.get(ramKey(scope, role, src));
            if (known != null && scope == active) {
                image.setImageBitmap(known);
                return;
            }
        }
        WeakReference<ImageView> target = new WeakReference<>(image);
        io.execute(() -> {
            if (scope != active || target.get() == null) return;
            Bitmap bitmap = resolve(sources, role, scope);
            if (bitmap == null || scope != active) return;
            ImageView current = target.get();
            if (current != null) current.post(() -> {
                ImageView view = target.get();
                if (view != null && tag.equals(view.getTag()) && scope == active)
                    view.setImageBitmap(bitmap);
            });
        });
    }

    /** Queue every cover chain (deduped) so the next open is instant.
     *  One job per title walks its chain until a real source loads,
     *  warming the fallback too when the first source is broken. */
    void warmChains(java.util.List<java.util.List<String>> chains, NativeArtwork.Role role) {
        Scope scope = active;
        if (scope == null || chains == null) return;
        java.util.Set<String> seen = new java.util.LinkedHashSet<>();
        for (java.util.List<String> chain : chains) {
            java.util.List<String> sources = sources(chain, role);
            if (sources.isEmpty() || !seen.add(sources.toString())) continue;
            boolean warm = false;
            for (String src : sources)
                if (ram.get(ramKey(scope, role, src)) != null) { warm = true; break; }
            if (warm) continue;
            io.execute(() -> {
                if (scope == active) resolve(sources, role, scope);
            });
        }
    }

    void warm(java.util.List<String> candidates) {
        if (candidates == null) return;
        java.util.List<java.util.List<String>> chains = new java.util.ArrayList<>();
        for (String candidate : NativeParity.warmupOrder(candidates))
            chains.add(java.util.Collections.singletonList(candidate));
        warmChains(chains, NativeArtwork.Role.POSTER);
    }

    private java.util.List<String> sources(java.util.List<String> chain,
                                           NativeArtwork.Role role) {
        java.util.List<String> out = new java.util.ArrayList<>();
        if (chain != null) for (String candidate : chain) {
            String src = allowed(candidate, role == NativeArtwork.Role.BACKDROP);
            if (!src.isEmpty() && !out.contains(src)) out.add(src);
        }
        return out;
    }

    private String ramKey(Scope scope, NativeArtwork.Role role, String src) {
        return hash(scope.hash + "|" + role + "|" + src);
    }

    private Bitmap resolve(java.util.List<String> sources, NativeArtwork.Role role,
                           Scope scope) {
        long now = System.currentTimeMillis();
        for (String src : sources) {
            if (scope != active || Thread.currentThread().isInterrupted()) return null;
            String key = ramKey(scope, role, src);
            Bitmap known = ram.get(key);
            if (known != null) return known;
            if (failures.isFailed(key, now)) continue;
            Bitmap bitmap = load(hash(scope.hash + "|" + src), src, scope, role);
            if (bitmap != null) {
                synchronized (this) {
                    if (scope == active) ram.put(key, bitmap);
                }
                return scope == active ? bitmap : null;
            }
            // Broken/rejected source: remember briefly and try the
            // next real candidate in this same pass.
            failures.markFailed(key, System.currentTimeMillis());
        }
        return null;
    }

    private Bitmap load(String key, String src, Scope scope, NativeArtwork.Role role) {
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
            boolean[] rejected = {false};
            Bitmap cached = decode(data, role, rejected);
            if (cached != null) return cached;
            // Valid image, wrong shape/size for this role: the same
            // bytes may serve another role, and re-downloading them
            // changes nothing. Only undecodable bytes are evicted.
            if (rejected[0]) return null;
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
            Bitmap bitmap = decode(data, role, new boolean[1]);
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

    private Bitmap decode(byte[] data, NativeArtwork.Role role, boolean[] rejected) {
        try {
            BitmapFactory.Options options = new BitmapFactory.Options();
            options.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(data, 0, data.length, options);
            if (options.outWidth <= 0 || options.outHeight <= 0
                || (long) options.outWidth * options.outHeight > MAX_PIXELS) return null;
            if (!NativeArtwork.acceptable(role, options.outWidth, options.outHeight)) {
                rejected[0] = true;
                return null;
            }
            int[] target = NativeArtwork.decodeTarget(role, lowRam);
            options.inSampleSize = NativeArtwork.sampleSize(
                options.outWidth, options.outHeight, target[0], target[1]);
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
