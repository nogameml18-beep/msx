package online.whovision.tv;

import java.util.Locale;

/** Presentation rules only. The Media3 engine and playback policy remain independent. */
final class PlayerOverlayPolicy {
    static final int CHROME_TIMEOUT_MS = 3500, CHROME_FADE_MS = 200, UNLOCK_TIMEOUT_MS = 3000;
    private PlayerOverlayPolicy() {}

    static boolean canHide(boolean playing, boolean dragging, boolean dialog, boolean locked) {
        return playing && !dragging && !dialog && !locked;
    }

    static int doubleTapDirection(float x, int width, boolean live, boolean locked, boolean seekable) {
        if (live || locked || !seekable || width <= 0 || x < 0 || x >= width) return 0;
        return x < width / 2f ? -1 : 1;
    }

    static int percent(long millis, long duration) {
        if (duration <= 0 || millis <= 0) return 0;
        if (millis >= duration) return 1000;
        return (int)(1000.0 * millis / duration);
    }

    static long position(long duration, int progress) {
        if (duration <= 0) return 0;
        int p = Math.max(0, Math.min(1000, progress));
        return duration / 1000 * p + duration % 1000 * p / 1000;
    }

    static String clock(long millis) {
        if (millis < 0) return "";
        long seconds = millis / 1000;
        return seconds >= 3600 ? String.format(Locale.ROOT, "%d:%02d:%02d", seconds / 3600, seconds / 60 % 60, seconds % 60)
            : String.format(Locale.ROOT, "%d:%02d", seconds / 60, seconds % 60);
    }

    static Geometry geometry(int safeHeightDp, boolean tv) {
        boolean compact = safeHeightDp < 285;
        return compact ? new Geometry(48, 48, 52, 104, 6, 18)
            : tv ? new Geometry(72, 56, 65, 119, 12, 36)
            : new Geometry(64, 48, 58, 115, 8, 22);
    }

    static final class Geometry {
        final int playDp, sideDp, headerDp, bottomDp, verticalDp, horizontalDp;
        int center(int safeHeightDp, boolean live) {
            return center(safeHeightDp, live, false);
        }
        int center(int safeHeightDp, boolean live, boolean guide) {
            int half = playDp / 2, floor = live ? (guide ? 115 : 63) + verticalDp : bottomDp;
            int minimum = headerDp + half;
            int maximum = safeHeightDp - floor - half;
            if (maximum < minimum) return safeHeightDp / 2;
            return Math.max(minimum, Math.min(maximum, safeHeightDp / 2));
        }
        Geometry(int playDp, int sideDp, int headerDp, int bottomDp, int verticalDp, int horizontalDp) {
            this.playDp = playDp;
            this.sideDp = sideDp;
            this.headerDp = headerDp;
            this.bottomDp = bottomDp;
            this.verticalDp = verticalDp;
            this.horizontalDp = horizontalDp;
        }
    }
}
