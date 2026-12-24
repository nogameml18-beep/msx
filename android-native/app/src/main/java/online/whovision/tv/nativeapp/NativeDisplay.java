package online.whovision.tv.nativeapp;

import java.util.Locale;

/** Pure design policy shared by touch, tablet, TV and low-memory Fire OS. */
final class NativeDisplay {
    private NativeDisplay() {}
    static int columns(int widthDp, boolean tv) {
        // The smallest split-screen phone remains usable; normal 320dp+
        // phones use the same three columns as WhoVision Cinema.
        if (tv) return widthDp >= 1350 ? 7 : widthDp >= 930 ? 6 : widthDp >= 480 ? 4 : 3;
        return widthDp >= 1050 ? 6 : widthDp >= 700 ? 5 : widthDp >= 500 ? 4 : widthDp >= 300 ? 3 : 2;
    }
    static int posterHeight(int width) {
        // Avoid integer overflow even if a transient layout reports an
        // invalid or extremely large measured size.
        return (int) Math.max(1L, Math.min(Integer.MAX_VALUE, ((long) width * 3L + 1L) / 2L));
    }
    /** Reserved column for the hollow Top 10 rank. The number lives only
     *  inside this column (clipped), beside the poster — never over the
     *  cover or the title, including rank 10 and while scrolling. */
    static int rankColumnDp(int rank, int widthDp, boolean tv) {
        int base = tv ? (widthDp >= 1300 ? 62 : 52) : (widthDp < 350 ? 34 : widthDp < 500 ? 38 : 44);
        return rank >= 10 ? base + (tv ? 22 : 14) : base;
    }
    static boolean firstGenFire(String manufacturer,String model) {
        return fire(manufacturer,model)&&"AFTM".equalsIgnoreCase(model.trim());
    }
    static boolean fire(String manufacturer, String model) {
        return manufacturer != null && "Amazon".equalsIgnoreCase(manufacturer.trim())
            && model != null && model.trim().toUpperCase(Locale.US).startsWith("AFT");
    }
}
