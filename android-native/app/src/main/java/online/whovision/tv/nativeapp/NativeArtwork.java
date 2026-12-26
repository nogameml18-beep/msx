package online.whovision.tv.nativeapp;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;

/**
 * Pure artwork selection policy (no Android/JSON types, JVM-testable).
 *
 * Rules from the owner, mirroring the server contract in
 * artwork_thumbs.py/home_curator.py:
 *  - Only real art from the list (TMDB only as the server-marked
 *    complement). Nothing invented, no placeholder, no episode still
 *    dressed as a poster, no logo stretched into a backdrop.
 *  - Wide slots (hero/continuar/detalhes) prefer a real landscape
 *    backdrop; the fallback is the real poster shown whole
 *    (FIT_CENTER in the UI), never cropped or displaced.
 *  - A broken/rejected source is not the end: the chain carries every
 *    real candidate in order and NativeImages retries the next one.
 *  - When the server verdict is *_source="none" (definitive absence /
 *    placeholder-only), stale alias fields must not resurrect art the
 *    backend already rejected.
 */
final class NativeArtwork {
    private NativeArtwork() {}

    enum Role { POSTER, BACKDROP, FEATURE, LOGO }
    static boolean wide(Role role){return role==Role.BACKDROP||role==Role.FEATURE;}

    // Same placeholder filenames the server rejects in
    // playlist_candidates(), plus the common CDN variants.
    private static final Pattern PLACEHOLDER = Pattern.compile(
        "(?i)^(?:no[-_ ]?(?:cover|poster|image|photo|artwork|picture)"
        + "|(?:poster|cover|image|photo)[-_ ]?(?:not[-_ ]?found|unavailable|missing)"
        + "|placeholder|default(?:[-_ ]?(?:cover|poster|image|thumb|thumbnail))?"
        + "|blank|transparent|missing(?:[-_ ]?(?:cover|poster|image))?"
        + "|sem[-_ ]?(?:capa|imagem)|coming[-_ ]?soon|image[-_ ]?coming)"
        + "(?:[-_ ]?[0-9]+)?(?:\\.[a-z0-9]+)?$");

    private static final Pattern GENERIC_ADULT_ART = Pattern.compile(
        "(?i)^(?:sex|xxx+|porn(?:o|ography)?|adult(?:o|a)?|18\\s*\\+|\\+\\s*18|18[-_ ]?(?:plus|anos)|adult[-_ ]?(?:only|content))"
        + "(?:[-_ ]?(?:poster|cover|logo|warning|image|placeholder))?(?:[-_ ]?[0-9]{1,3})?(?:\\.[a-z0-9]+)?$");

    // A new policy epoch and length-delimited fields prevent collisions across
    // lists, content variants and roles; the source verdict must also match.
    static String identity(String... parts) {
        StringBuilder key=new StringBuilder("wv-art-v2|");
        for(String part:parts){String value=part==null?"":part;key.append(value.length()).append(':').append(value);}
        return key.toString();
    }
    static String sourceIdentity(String item, List<String> sources) {
        if(item==null||item.isEmpty()||sources==null||sources.isEmpty())return "";
        List<String> values=new ArrayList<>();values.add(item);values.addAll(sources);
        return identity(values.toArray(new String[0]));
    }

    static boolean isPlaceholder(String url) {
        if (url == null) return true;
        String path = url.trim();
        int fragment=path.indexOf('#');if(fragment>=0)path=path.substring(0,fragment);
        int query = path.indexOf('?');
        if (query >= 0) path = path.substring(0, query);
        int slash = path.lastIndexOf('/');
        String name = slash >= 0 ? path.substring(slash + 1) : path;
        try { name = java.net.URLDecoder.decode(name, "UTF-8"); }
        catch (Exception ignored) {}
        return PLACEHOLDER.matcher(name).matches() || GENERIC_ADULT_ART.matcher(name).matches();
    }

    /**
     * Ordered real candidates for a slot. {@code fields} carries the
     * payload aliases (thumb/poster_url/poster/cover/logo/tmdb_poster,
     * backdrop_thumb/backdrop_url/backdrop/tmdb_backdrop,
     * snapshot_logo/snapshot_backdrop) plus the server verdicts
     * poster_source/backdrop_source when present.
     */
    static List<String> chain(boolean wide, Map<String, String> fields) {
        List<String> out = new ArrayList<>();
        if (fields == null) return out;
        boolean posterNone = "none".equals(fields.get("poster_source"));
        boolean backdropNone = "none".equals(fields.get("backdrop_source"));
        if (wide) {
            if (!backdropNone) {
                add(out, fields.get("backdrop_thumb"));
                add(out, fields.get("backdrop_url"));
                add(out, fields.get("backdrop"));
                add(out, fields.get("snapshot_backdrop"));
                add(out, fields.get("tmdb_backdrop"));
            }
            // Real poster as the wide fallback (whole, FIT_CENTER).
            // "logo" is deliberately absent here: a channel/title logo
            // is not a backdrop and looked displaced/ugly in the hero.
            if (!posterNone) {
                add(out, fields.get("thumb"));
                add(out, fields.get("poster_url"));
                add(out, fields.get("poster"));
                add(out, fields.get("tmdb_poster"));
            }
        } else {
            if (!posterNone) {
                add(out, fields.get("thumb"));
                add(out, fields.get("poster_url"));
                add(out, fields.get("poster"));
                add(out, fields.get("cover"));
                // In VOD payloads "logo" is the direct poster alias the
                // server already validated; snapshot_logo is the same
                // art from the home snapshot. Both stay behind the
                // dedicated poster fields.
                add(out, fields.get("snapshot_logo"));
                add(out, fields.get("logo"));
                add(out, fields.get("tmdb_poster"));
            }
        }
        return out;
    }

    /** Large features use the known high-resolution TMDB rendition of
     * the same server-proven field before an opaque thumbnail. Other
     * origins retain list precedence; portrait fallback remains last. */
    static List<String> featureChain(Map<String,String> fields){
        List<String> out=new ArrayList<>();
        if(fields==null)return out;
        if(!"none".equals(fields.get("backdrop_source"))){
            for(String key:new String[]{"backdrop_url","backdrop","tmdb_backdrop","snapshot_backdrop"}){
                String value=fields.get(key);
                if(value!=null&&value.startsWith("https://image.tmdb.org/t/p/"))add(out,value);
            }
            for(String key:new String[]{"backdrop_thumb","backdrop_url","backdrop","snapshot_backdrop","tmdb_backdrop"})add(out,fields.get(key));
        }
        if(!"none".equals(fields.get("poster_source"))){
            for(String key:new String[]{"poster_url","poster","tmdb_poster"}){
                String value=fields.get(key);
                if(value!=null&&value.startsWith("https://image.tmdb.org/t/p/"))add(out,value);
            }
            for(String key:new String[]{"thumb","poster_url","poster","tmdb_poster"})add(out,fields.get(key));
        }
        return out;
    }
    static boolean featureLandscape(int w,int h){return w>=640&&h>=360&&w>=h*1.25;}
    static boolean featurePortrait(int w,int h){return w>=320&&h>=480&&w<=h*1.08;}
    /** Live channel logo chain: logo first, never a VOD poster verdict. */
    static List<String> logoChain(Map<String, String> fields) {
        List<String> out = new ArrayList<>();
        if (fields == null) return out;
        add(out, fields.get("logo"));
        add(out, fields.get("thumb"));
        add(out, fields.get("snapshot_logo"));
        return out;
    }

    private static void add(List<String> out, String candidate) {
        if (candidate == null) return;
        String value = candidate.trim();
        if (value.isEmpty() || isPlaceholder(value)) return;
        if (!out.contains(value)) out.add(value);
    }

    /** Merge two chains (e.g. list item + details payload), order kept. */
    static List<String> merge(List<String> first, List<String> second) {
        List<String> out = new ArrayList<>();
        if (first != null) for (String v : first) add(out, v);
        if (second != null) for (String v : second) add(out, v);
        return out;
    }

    /**
     * Decoded-size verdict per role, mirroring the server floors
     * (poster source >= 64x96, landscape stills rejected as posters).
     * Backdrop accepts a portrait poster (the sanctioned fallback) but
     * rejects tiny art that would render as a blurry hero. Logos are
     * any real shape; only degenerate 1px/tracking art is rejected.
     */
    static boolean acceptable(Role role, int width, int height) {
        if (width <= 0 || height <= 0) return false;
        switch (role) {
            case POSTER:
                // Episode still / landscape logo in a 2:3 frame reads
                // as a displaced band; near-square real covers pass
                // (same 1.08 ratio the server uses for movie posters).
                return width >= 64 && height >= 96 && width <= height * 1.08;
            case FEATURE:
                return featureLandscape(width,height)||featurePortrait(width,height);
            case BACKDROP:
                return width >= 240 && height >= 135
                    || width >= 160 && height >= 240; // portrait poster fallback
            default: // LOGO
                return width >= 32 && height >= 16;
        }
    }

    /**
     * Same real TMDB image at the size the slot needs: w185/w342
     * posters blur in the Top 10 rail, w500/w780 backdrops blur in the
     * hero, and "original" routinely exceeds the byte cap and failed
     * outright. Only the size segment changes; the file is identical.
     */
    static String tmdbSized(String url, boolean wide) {
        if (url == null) return "";
        String marker = "https://image.tmdb.org/t/p/";
        if (!url.startsWith(marker)) return url;
        int slash = url.indexOf('/', marker.length());
        if (slash < 0) return url;
        String size = url.substring(marker.length(), slash);
        if (!size.matches("w[0-9]{2,4}|original")) return url;
        String wanted = wide ? "w1280" : "w500";
        if (wanted.equals(size)) return url;
        // Never downgrade a backdrop already at/above hero size, and
        // never upscale a poster past the rail's needs into "original".
        if (wide && ("w1280".equals(size))) return url;
        return marker + wanted + url.substring(slash);
    }

    /** Decode target per role: a 2560x1440 backdrop must not decode
     *  full-size into a 24MB RAM cache (it evicted every Top 10 cover
     *  and janked low-RAM TVs), and a poster never needs hero pixels. */
    static int[] decodeTarget(Role role, boolean lowRam) {
        switch (role) {
            case FEATURE:
            case BACKDROP: return lowRam ? new int[]{960, 540} : new int[]{1280, 720};
            case LOGO: return lowRam ? new int[]{320, 180} : new int[]{480, 270};
            default: return lowRam ? new int[]{384, 576} : new int[]{500, 750};
        }
    }

    /** Power-of-two sample: halve only while both dimensions still
     *  meet the target, so art is never decoded below display quality. */
    static int sampleSize(int width, int height, int targetWidth, int targetHeight) {
        int sample = 1;
        if (width <= 0 || height <= 0) return 1;
        while (width / (sample * 2) >= targetWidth
                && height / (sample * 2) >= targetHeight) sample *= 2;
        return sample;
    }

    /**
     * Bounded failure memo: a broken first source must not be retried
     * on every hero carousel tick / rail rebuild before the working
     * fallback paints. Failures expire so a recovered origin (or a
     * fresh ticket for the same slot) is tried again soon; the server
     * itself expires 404/502 artwork failures in seconds.
     */
    static final class FailureMemo {
        static final long TTL_MS = 12_000L;
        private static final int MAX_ENTRIES = 512;
        private final LinkedHashMap<String, Long> failed =
            new LinkedHashMap<String, Long>(64, 0.75f, true);

        synchronized void markFailed(String key, long nowMs) {
            if (key == null || key.isEmpty()) return;
            failed.put(key, nowMs);
            while (failed.size() > MAX_ENTRIES) {
                String eldest = failed.keySet().iterator().next();
                failed.remove(eldest);
            }
        }

        synchronized boolean isFailed(String key, long nowMs) {
            Long at = failed.get(key);
            if (at == null) return false;
            if (nowMs - at >= TTL_MS) { failed.remove(key); return false; }
            return true;
        }

        synchronized void clear() { failed.clear(); }
        synchronized int size() { return failed.size(); }
    }

    static String describe(Role role) {
        return role.name().toLowerCase(Locale.ROOT);
    }
}
