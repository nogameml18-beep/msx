package online.whovision.tv.nativeapp;

import java.net.URI;
import java.util.Locale;

/** Pure policy for media URL validation, positioning, and optional MIME hints. */
final class NativeMediaPolicy {
    private NativeMediaPolicy() {}
    static boolean https(String raw) {
        if (raw == null || raw.isEmpty() || raw.length() > 8192) return false;
        try {
            URI uri = new URI(raw);
            return "https".equalsIgnoreCase(uri.getScheme()) && !uri.isOpaque()
                && uri.getHost() != null && !uri.getHost().isEmpty()
                && uri.getRawUserInfo() == null && uri.getRawFragment() == null
                && uri.getPort() <= 65535 && uri.getPort() != 0;
        } catch (Exception ignored) { return false; }
    }
    static String mime(String raw) {
        if (raw == null) return null;
        String type = raw.trim().toLowerCase(Locale.US);
        if ("application/x-mpegurl".equals(type) || "application/vnd.apple.mpegurl".equals(type)
            || "audio/mpegurl".equals(type)) return "application/x-mpegURL";
        if ("video/mp2t".equals(type) || "video/mp4".equals(type)
            || "application/dash+xml".equals(type) || "video/webm".equals(type) || "video/x-matroska".equals(type)
            || "video/x-msvideo".equals(type) || "video/quicktime".equals(type)) return type;
        return null;
    }
    /** Prefer an explicit URL path extension, then verified format metadata.
     * Query strings are not format declarations and may contain credentials.
     * An unrecognized format deliberately falls back to Media3 sniffing. */
    static String vodMime(String url,String... hints) {
        if(url!=null)try {
            String path=new URI(url).getPath();
            if(path!=null){
                int dot=path.lastIndexOf('.');
                if(dot>=0){String known=extensionMime(path.substring(dot+1));if(known!=null)return known;}
            }
        }catch(Exception ignored){}
        if(hints!=null)for(String hint:hints){
            String known=mime(hint);if(known==null)known=extensionMime(hint);
            if(known!=null)return known;
        }
        return null;
    }
    private static String extensionMime(String raw){
        if(raw==null)return null;
        switch(raw.trim().toLowerCase(Locale.US)){
            case "m3u8":case "hls":return "application/x-mpegURL";
            case "mpd":case "dash":return "application/dash+xml";
            case "ts":case "mpegts":case "mp2t":return "video/mp2t";
            case "mp4":case "m4v":return "video/mp4";
            case "mkv":case "matroska":return "video/x-matroska";
            case "webm":return "video/webm";
            case "avi":return "video/x-msvideo";
            case "mov":return "video/quicktime";
            default:return null;
        }
    }
    static long position(long candidate, long duration) {
        return duration > 0 ? Math.max(0L, Math.min(candidate, duration)) : Math.max(0L, candidate);
    }
    static boolean validProgress(boolean live, boolean seekable, long duration) {
        return !live && seekable && duration > 0;
    }
}
