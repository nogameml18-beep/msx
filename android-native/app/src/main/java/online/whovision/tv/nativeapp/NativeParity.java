package online.whovision.tv.nativeapp;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;

/**
 * Pure parity policy shared by the native screens and unit tests.
 * Mirrors the current MSX/Android-web behaviour; no Android types here so
 * every rule is testable on the JVM (and mirrored by ci/check_parity.py).
 */
final class NativeParity {
    private NativeParity() {}

    // ---- Provider login failure (same rule as wvProviderLoginFailure) ----
    // The password leaves the masked field only on success or when the
    // provider actually refused the credential. Unavailability (HTTP 406
    // WAF/profile, 403, 404, 429, 5xx, DNS/TLS, timeout, import failure)
    // does not prove a wrong password, so the typed data is preserved for
    // a retry without retyping on a remote. It is never persisted.
    static final class LoginFailure {
        final String kind;        // refused | inactive | unavailable | other
        final boolean clearPassword;
        final String focus;       // provider | username | password | submit
        final String message;     // stage + real cause, never generic
        LoginFailure(String kind, boolean clear, String focus, String message) {
            this.kind = kind; this.clearPassword = clear;
            this.focus = focus; this.message = message;
        }
    }

    private static boolean oneOf(String value, String... options) {
        for (String option : options) if (option.equals(value)) return true;
        return false;
    }

    static LoginFailure loginFailure(int http, String state, String errorCode,
                                     int upstream, String serverMessage) {
        String code = errorCode == null ? "" : errorCode;
        String msg = serverMessage == null ? "" : serverMessage.trim();
        String low = msg.toLowerCase(Locale.ROOT);
        if ("unauthorized".equals(code) || "upstream_401".equals(code)
                || (http == 401 && (low.contains("recusad") || low.contains("credencia")
                        || low.contains("usuário ou senha") || low.contains("usuario ou senha")))) {
            return new LoginFailure("refused", true, "password",
                "Etapa: validação no provedor. O provedor recusou o usuário ou a senha. "
                + "Confira as credenciais, corrija a senha e tente novamente.");
        }
        if ("account_inactive".equals(code)) {
            return new LoginFailure("inactive", false, "submit",
                "Etapa: validação no provedor. Sua conta no provedor está vencida ou inativa. "
                + "Fale com quem vendeu a lista; os dados foram mantidos para tentar "
                + "novamente após a renovação.");
        }
        if (oneOf(code, "provider_unavailable", "temporary", "upstream_403",
                    "upstream_404", "upstream_406", "upstream_429", "upstream_5xx",
                    "timeout", "dns", "ssl", "connection", "host_busy", "incomplete",
                    "unsupported_encoding", "api_unsupported", "import_failed",
                    "empty_catalog")
                || http == 403 || http == 404 || http == 406 || http == 408 || http == 429 || http >= 500 || http == 0) {
            String detail;
            if ("upstream_429".equals(code) || http == 429) {
                detail = "O provedor limitou as tentativas agora (HTTP 429). Aguarde um pouco. ";
            } else if (!msg.isEmpty() && !low.startsWith("não foi possível")
                    && !low.startsWith("falha") && !low.startsWith("consulta excedeu")
                    && !low.startsWith("operação")) {
                detail = msg.replaceAll("\\.+$", "") + ". ";
                if ((http == 406 || upstream == 406 || "upstream_406".equals(code))
                        && !detail.contains("406")) {
                    detail = detail.replaceAll("\\. $", " (HTTP 406). ");
                }
            } else {
                detail = "O provedor está indisponível agora"
                    + ((http == 406 || upstream == 406 || "upstream_406".equals(code))
                        ? " (HTTP 406)" : "") + ". ";
            }
            return new LoginFailure("unavailable", false, "submit",
                "Etapa: conexão/importação da lista. " + detail
                + "Não foi recusa da sua senha: os dados foram mantidos — "
                + "tente novamente sem redigitar.");
        }
        String focus = (low.contains("código do provedor") || low.contains("codigo do provedor")
                || low.contains("dns")) ? "provider"
            : low.contains("informe o usuário") || low.contains("informe o usuario") ? "username"
            : low.contains("informe a senha") ? "password" : "submit";
        String stage = "screen_limit".equals(state) ? "Etapa: limite de telas. "
            : "expired".equals(state) ? "Etapa: licença do aparelho. "
            : "blocked".equals(state) ? "Etapa: licença do aparelho. "
            : "pending".equals(state) ? "Etapa: ativação do aparelho. "
            : "importing".equals(state) ? "Etapa: importação da lista. "
            : "Etapa: conexão ao provedor. ";
        return new LoginFailure("other", false, focus,
            stage + (msg.isEmpty()
                ? "Não foi possível conectar. Os dados foram mantidos — tente novamente."
                : msg));
    }

    // ---- EPG (100% from the list; nothing invented) ----
    /** Index of the programme on air at {@code nowSec}, or -1. */
    static int epgNowIndex(long[] starts, long[] ends, long nowSec) {
        for (int i = 0; i < starts.length; i++) {
            if (starts[i] > 0 && starts[i] <= nowSec && ends[i] > nowSec) return i;
        }
        return -1;
    }

    /** 0..1 progress through the current programme; 0 when unknown. */
    static double epgProgress(long start, long end, long nowSec) {
        if (start <= 0 || end <= start) return 0;
        if (nowSec <= start) return 0;
        if (nowSec >= end) return 1;
        return (double) (nowSec - start) / (double) (end - start);
    }

    // ---- Continue watching / progress ----
    static double progressFraction(double positionSec, double durationSec) {
        if (durationSec <= 0 || positionSec <= 0) return 0;
        return Math.min(1.0, positionSec / durationSec);
    }

    // ---- Live zapping ----
    /** Next channel index with wrap-around; -1 when the list is empty. */
    static int zap(int current, int count, int delta) {
        if (count <= 0) return -1;
        int next = (current + delta) % count;
        return next < 0 ? next + count : next;
    }

    // ---- Quality labels (real rendition heights only) ----
    static String qualityLabel(int height) {
        if (height <= 0) return "Automática";
        if (height >= 2160) return height + "p (4K)";
        if (height >= 1080) return height + "p (Full HD)";
        if (height >= 720) return height + "p (HD)";
        return height + "p";
    }

    /** Distinct heights, highest first, for the quality picker. */
    static int[] qualityOptions(int[] heights) {
        LinkedHashSet<Integer> seen = new LinkedHashSet<>();
        for (int h : heights) if (h > 0) seen.add(h);
        List<Integer> list = new ArrayList<>(seen);
        java.util.Collections.sort(list, (a, b) -> Integer.compare(b, a));
        int[] out = new int[list.size()];
        for (int i = 0; i < list.size(); i++) out[i] = list.get(i);
        return out;
    }

    // ---- Artwork warm-up ----
    /** Dedup preserving order, dropping blanks; every cover is queued. */
    static List<String> warmupOrder(List<String> urls) {
        LinkedHashSet<String> seen = new LinkedHashSet<>();
        if (urls != null) for (String url : urls) {
            if (url != null && !url.trim().isEmpty()) seen.add(url);
        }
        return new ArrayList<>(seen);
    }

    // ---- Home composition ----
    /** Home is only Top 10 Filmes + Top 10 Séries (+ real Continue). */
    static boolean homeSectionAllowed(String section, boolean hasRealProgress) {
        if ("top10_movie".equals(section) || "top10_series".equals(section)) return true;
        if ("continue".equals(section)) return hasRealProgress;
        return false;
    }
}
