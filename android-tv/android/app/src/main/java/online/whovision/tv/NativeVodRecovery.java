package online.whovision.tv;

/** Bounded VOD recovery that does not depend on a provider URL or UI state. */
final class NativeVodRecovery {
    static final int NONE = 0, LOWER = 1, RESTART = 2;
    static final int DECODER = 1, STALL = 2;
    private static final long DROPS_WINDOW_MS = 10_000L;
    static final long STALL_MS = 6500L;

    static final class Buffer {
        final int min, max, play, rebuffer, back, bytes;
        Buffer(int min, int max, int play, int rebuffer, int back, int mb) {
            this.min = min;
            this.max = max;
            this.play = play;
            this.rebuffer = rebuffer;
            this.back = back;
            this.bytes = mb * 1024 * 1024;
        }
    }

    static Buffer buffer(boolean limited, boolean live) {
        if (live) return new Buffer(6_000, 18_000, 1_000, 2_000, 0, limited ? 16 : 24);
        return limited ? new Buffer(10_000, 26_000, 1_800, 3_500, 0, 24)
            : new Buffer(15_000, 40_000, 2_000, 4_500, 3_000, 48);
    }

    static boolean exceedsFullHd(int width, int height) {
        return width > 1920 || height > 1080;
    }

    static long resumePosition(long position, long knownDuration) {
        long value = Math.max(0, position);
        // Do not land at/after the duration boundary and falsely report completion.
        return knownDuration > 0 ? Math.min(value, Math.max(0, knownDuration - 1L)) : value;
    }

    private boolean lowered, restarted;
    private long lastBurstAt = -1;

    NativeVodRecovery() {}

    NativeVodRecovery(boolean lowered, boolean restarted) {
        this.lowered = lowered;
        this.restarted = restarted;
    }

    boolean lowered() { return lowered; }
    boolean restarted() { return restarted; }

    void clearDropWindow() { lastBurstAt = -1; }

    boolean severeDrops(int count, long elapsed, long now) {
        if (count < 24 || elapsed <= 0 || elapsed > 4_000) return false;
        boolean repeated = lastBurstAt >= 0 && now - lastBurstAt <= DROPS_WINDOW_MS;
        lastBurstAt = now;
        return repeated;
    }

    int next(int reason, boolean uhd, boolean lowerAvailable) {
        if (!uhd && !(lowered && reason == DECODER)) return NONE;
        if (lowerAvailable && !lowered) {
            lowered = true;
            clearDropWindow();
            return LOWER;
        }
        // On a fixed UHD stream a seek/reinitialization can recover a bad surface
        // or transient decoder state, but a CPU decoder is not a new quality.
        if (!restarted) {
            restarted = true;
            clearDropWindow();
            return RESTART;
        }
        return NONE;
    }
}
