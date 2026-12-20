package online.whovision.tv;

final class PlaybackPolicy {
    private PlaybackPolicy() {}

    static boolean validHeader(String value) {
        return value != null && !value.isEmpty() && value.length() <= 2048
            && value.chars().allMatch(c -> c >= 32 && c < 127);
    }

    static long retryDelay(boolean live, int attempts) {
        return live && attempts < 3 ? 1000L << attempts : 0;
    }

    static long seek(long current, long duration, int direction) {
        long target = Math.max(0, current + direction * 10000L);
        return duration > 0 ? Math.min(target, duration) : target;
    }
}
