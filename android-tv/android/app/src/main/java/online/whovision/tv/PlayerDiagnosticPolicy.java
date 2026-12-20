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

    static String videoMime(String mime) {
        if ("video/hevc".equals(mime)) return "HEVC (video/hevc)";
        if ("video/avc".equals(mime)) return "H.264 (video/avc)";
        if ("video/dolby-vision".equals(mime)) return "Dolby Vision (video/dolby-vision)";
        if ("video/av01".equals(mime)) return "AV1 (video/av01)";
        if ("video/x-vnd.on2.vp9".equals(mime)) return "VP9 (video/x-vnd.on2.vp9)";
        if ("video/mpeg2".equals(mime)) return "MPEG-2 (video/mpeg2)";
        return "Não informado";
    }

    static String decoder(String name) {
        if (name == null || !name.matches("(?i)(?:omx|c2)\\.[a-z0-9_.-]{1,90}")) return "Não informado";
        return name;
    }

    static String nativeReport(long first, long buffer, int width, int height, String mime,
                               String decoderName, boolean hdr, long dropped, int recoveries, int error) {
        return "Motor: Media3\nMIME: " + videoMime(mime) + (hdr ? " · HDR" : "") +
            "\nPrimeiro quadro: " + (first < 0 ? "Não disponível" : first + " ms") +
            "\nBuffer: " + Math.max(0, buffer) + " ms" +
            (width > 0 && height > 0 ? "\nVídeo: " + width + " × " + height : "") +
            "\nDecoder: " + decoder(decoderName) +
            "\nDescartados: " + Math.max(0, dropped) +
            " · Recuperações: " + Math.max(0, recoveries) +
            (error == 0 ? "" : "\nCódigo: " + error);
    }

    static String report(long first, long buffer, int width, int height, String mime, int error) {
        return "Motor: Media3\nFormato: " + label(mime) +
            "\nPrimeiro quadro: " + (first < 0 ? "Não disponível" : first + " ms") +
            "\nBuffer: " + Math.max(0, buffer) + " ms" +
            (width > 0 && height > 0 ? "\nVídeo: " + width + " × " + height : "") +
            (error == 0 ? "" : "\nCódigo: " + error);
    }
}
