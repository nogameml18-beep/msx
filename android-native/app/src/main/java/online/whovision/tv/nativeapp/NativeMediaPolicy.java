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
            || "video/webm".equals(type) || "video/x-matroska".equals(type)) return type;
        return null;
    }
    static long position(long candidate, long duration) {
        return duration > 0 ? Math.max(0L, Math.min(candidate, duration)) : Math.max(0L, candidate);
    }
    static boolean validProgress(boolean live, boolean seekable, long duration) {
        return !live && seekable && duration > 0;
    }
}
