package online.whovision.tv;

final class PlayerPresentationPolicy {
    private PlayerPresentationPolicy() {}

    static boolean canReveal(boolean resizable, boolean pip, boolean landscape, int width, int height) {
        return width > 0 && height > 0 && (resizable || pip || (landscape && width >= height));
    }

    static boolean showSpinner(boolean loading, boolean retainedFrame) {
        return loading && !retainedFrame;
    }

    static int safeSpan(int size, int leading, int trailing) {
        return Math.max(0, size - Math.max(0, leading) - Math.max(0, trailing));
    }
}
