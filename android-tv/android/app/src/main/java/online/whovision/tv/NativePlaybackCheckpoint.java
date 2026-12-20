package online.whovision.tv;

import java.util.regex.Pattern;

/** Player telemetry only: no media URL, account, credential, or identity. */
final class NativePlaybackCheckpoint {
    static final long INTERVAL_MS = 15_000L;
    private static final long MAX_DURATION_MS = 7L * 24 * 60 * 60 * 1000;
    private static final Pattern SESSION = Pattern.compile("[0-9a-f]{32}");

    private long lastAt = -1, lastPosition = -1, lastDuration = -1;

    static boolean validSession(Object id) {
        return id instanceof String && SESSION.matcher((String) id).matches();
    }

    private static boolean validSample(long position, long duration) {
        // A missing/live timeline must not overwrite a persisted VOD checkpoint.
        return position > 0 && position < duration && duration <= MAX_DURATION_MS;
    }

    boolean record(long now, long position, long duration, boolean immediate) {
        if (!validSample(position, duration) || position == lastPosition && duration == lastDuration
                || !immediate && lastAt >= 0 && now - lastAt < INTERVAL_MS) return false;
        lastAt = now;
        lastPosition = position;
        lastDuration = duration;
        return true;
    }

    static String message(String session, long position, long duration) {
        if (!validSession(session) || !validSample(position, duration)) return null;
        return "{\"checkpoint\":{\"sessionId\":\"" + session + "\",\"positionMs\":" + position
            + ",\"durationMs\":" + duration + ",\"ended\":false}}";
    }
}
