package online.whovision.tv;

/** Live guide presentation uses wall-clock time, never position in the stream. */
final class LiveOverlayPolicy {
    private LiveOverlayPolicy() {}

    static int progress(long startMs, long endMs, long nowMs) {
        if (startMs <= 0 || endMs <= startMs) return -1;
        if (nowMs <= startMs) return 0;
        if (nowMs >= endMs) return 100;
        return (int) (100d * (nowMs - startMs) / (endMs - startMs));
    }

    static String label(String value) {
        if (value == null) return "";
        String text = value.replaceAll("[\\p{Cc}\\s]+", " ").trim();
        return text.length() > 160 ? text.substring(0, 160) : text;
    }

    static String status(boolean reconnecting, boolean failed, boolean playing, boolean buffering) {
        return "Media3 · " + (failed ? "Falha de reprodução" : reconnecting ? "Reconectando"
            : playing ? "Reproduzindo" : buffering ? "Carregando" : "Pausado");
    }
}
