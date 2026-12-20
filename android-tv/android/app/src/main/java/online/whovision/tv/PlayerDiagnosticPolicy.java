package online.whovision.tv;

final class PlayerDiagnosticPolicy {
    static String label(String mime) {
        if ("application/x-mpegURL".equalsIgnoreCase(mime) ||
            "application/vnd.apple.mpegurl".equalsIgnoreCase(mime)) return "HLS";
        if ("application/dash+xml".equalsIgnoreCase(mime)) return "DASH";
        if ("video/mp4".equalsIgnoreCase(mime)) return "MP4";
        if ("video/x-matroska".equalsIgnoreCase(mime)) return "MKV";
        if ("video/mp2t".equalsIgnoreCase(mime)) return "MPEG-TS";
        return "Não informado";
    }

    static String report(long first, long buffer, int width, int height, String mime, int error) {
        return "Motor: Media3\nFormato: " + label(mime) +
            "\nPrimeiro quadro: " + (first < 0 ? "Não disponível" : first + " ms") +
            "\nBuffer: " + Math.max(0, buffer) + " ms" +
            (width > 0 && height > 0 ? "\nVídeo: " + width + " × " + height : "") +
            (error == 0 ? "" : "\nCódigo: " + error);
    }
}
