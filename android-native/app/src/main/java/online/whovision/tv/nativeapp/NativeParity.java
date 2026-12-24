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

    // ---- Player OSD / PiP / zapping ----
    /**
     * Loading-chip hysteresis: show only after 700ms of continuous
     * buffering (short live rebuffers never flash CARREGANDO over the
     * AO VIVO badge) and keep it at least 900ms once shown.
     */
    static boolean loadingVisible(boolean buffering, long bufferingMs,
                                  boolean shown, long shownMs) {
        if (shown) return buffering || shownMs < 900;
        return buffering && bufferingMs >= 700;
    }

    /** PiP aspect ratio from the real video size, clamped to Android's
     *  allowed 0.42..2.39 range; 16:9 when the size is unknown. */
    static double pipAspect(int width, int height) {
        if (width <= 0 || height <= 0) return 16.0 / 9.0;
        double ratio = (double) width / (double) height;
        return Math.max(0.42, Math.min(2.39, ratio));
    }

    /** An authorized stream URL may be reused (previous-channel zap,
     *  player re-init) only while it is still fresh. */
    static boolean authorizedFresh(long authorizedAtMs, long nowMs, long ttlMs) {
        return authorizedAtMs > 0 && nowMs >= authorizedAtMs
            && nowMs - authorizedAtMs < ttlMs;
    }

    // ---- Home composition ----
    /** Home: real Hero + Top 10 Filmes + Top 10 Séries (+ real Continue).
     *  Live channels and extra shelves never enter the Home. */
    static boolean homeSectionAllowed(String section, boolean hasRealProgress) {
        if ("hero".equals(section)) return true;
        if ("top10_movie".equals(section) || "top10_series".equals(section)) return true;
        if ("continue".equals(section)) return hasRealProgress;
        return false;
    }

    /** catalog/home fast path: a cold/refreshing payload is a promise, not
     *  an empty catalogue. The web client drops its cache and retries in
     *  this state; the native client must do the same instead of caching
     *  an empty Top 10 Séries rail for minutes. */
    static boolean homeNeedsRetry(boolean refreshing, String cache, int rankedCount) {
        if ("cold".equals(cache)) return true;
        return refreshing && rankedCount == 0;
    }

    /** Continue watching only with a real cover and a real title; a bare
     *  profile reference (kind+seq/id, no name/art) must never render as
     *  a black empty card. */
    static boolean continueCardVisible(String name, String allowedArt) {
        return name != null && !name.trim().isEmpty()
            && allowedArt != null && !allowedArt.isEmpty();
    }

    // ---- Navigation: 5 destinations, all visible, never a cut label ----
    /** Captura de referência: Início/Ao vivo/Filmes/Séries/Futebol sempre
     *  visíveis na barra inferior (mobile) ou na fileira do topo
     *  sobre o hero (TV). "Minha lista" saiu da barra: continua aba
     *  real pelo avatar e pelas Configurações. Só o destino ativo
     *  ganha o pill roxo. Geometria: root com 14dp de cada lado +
     *  container da nav com 2dp de cada lado, sem margens entre
     *  itens. */
    static final int NAV_COUNT = 5;
    static int navItemWidthDp(int widthDp, boolean tv) {
        return Math.max(0, (widthDp - 28 - 4) / NAV_COUNT);
    }
    /** Mobile stacks icon over label; TV keeps icon+label on one line
     *  because each top item is far wider. */
    static boolean navStacked(int widthDp, boolean tv) { return !tv; }
    static int navLabelSp(int widthDp, boolean tv) {
        if (tv) return 15;
        return widthDp >= 700 ? 12 : widthDp >= 380 ? 11 : 10;
    }
    /** Display label: single line, never cut ("Futebol" é o maior). */
    static String navDisplayLabel(String label, boolean tv) {
        return label == null ? "" : label;
    }
    /** Conservative fit check for the longest label ("Futebol",
     *  7 glyphs; on TV plus icon). 0.62em average glyph for bold
     *  Roboto + padding. */
    static boolean navLabelFits(int widthDp, boolean tv) {
        int labelSp = navLabelSp(widthDp, tv);
        double needed = "Futebol".length() * labelSp * 0.62 + 4;
        if (tv) needed += 22; // icon + gap on the same line
        return needed <= navItemWidthDp(widthDp, tv);
    }
    /** The nav never scrolls: every destination is on screen. */
    static boolean navScrollable(int widthDp, boolean tv) { return false; }
    /** All 5 items fit the inner width with a real touch target. */
    static boolean navAllVisible(int widthDp, boolean tv) {
        return NAV_COUNT * navItemWidthDp(widthDp, tv) <= widthDp - 28
            && navItemWidthDp(widthDp, tv) >= 44;
    }

    // ---- Header geometry: logo esquerda, busca + avatar direita ----
    /** Reference header (Frente A): logomarca a esquerda, busca e
     *  avatar a direita; relogio+data so na TV, Configuracoes no menu
     *  do avatar. Sem relogio/botao extra no celular, a logo volta a
     *  ser grande sem cortar em 320dp. */
    static int headerLogoSp(int widthDp, boolean tv) {
        if (tv) return 32;
        return widthDp < 350 ? 22 : widthDp < 430 ? 24 : 28;
    }
    static int headerButtonDp(int widthDp, boolean tv) {
        if (tv) return 56;
        return widthDp < 350 ? 40 : 44;
    }
    /** Clock only on TV; 0 on mobile (never squeezed beside the logo). */
    static int headerClockWidthDp(int widthDp, boolean tv) {
        return tv ? 190 : 0;
    }
    /** Conservative header fit: logo estimate (9 glyphs, 0.62em) +
     *  clock (TV) + 2 buttons (busca/avatar) + gaps inside the 28dp
     *  root padding. */
    static boolean headerFits(int widthDp, boolean tv) {
        double logo = 9 * headerLogoSp(widthDp, tv) * 0.62;
        double total = logo + headerClockWidthDp(widthDp, tv)
            + 2.0 * headerButtonDp(widthDp, tv) + (tv ? 12 : 6);
        return total <= widthDp - 28;
    }

    // ---- Hero geometry: full-bleed do topo até o Continuar ----
    /** Hero height: no celular retrato a arte ocupa do topo até o
     *  Continuar aparecer logo abaixo (~0.74 da altura, título/ações/
     *  dots na faixa inferior sobre o scrim); deitado/TV limitado
     *  pela altura para a primeira rail espiar sem comer a tela. */
    static int heroHeightDp(int widthDp, int heightDp, boolean tv) {
        if (tv) {
            int byHeight = heightDp > 0 ? (int) Math.round(heightDp * 0.78) : 460;
            return Math.max(340, Math.min(620, byHeight));
        }
        if (heightDp > 0 && widthDp > heightDp) { // celular deitado
            return Math.max(290, Math.min(400, (int) Math.round(heightDp * 0.86)));
        }
        int byWidth = (int) Math.round(widthDp * 1.5);
        int capped = Math.max(400, Math.min(600, byWidth));
        if (heightDp > 0) capped = Math.min(capped,
            Math.max(380, (int) Math.round(heightDp * 0.74)));
        return capped;
    }

    /** Caixa da arte do hero: full-bleed, a altura inteira do hero
     *  (backdrop preenche; capa 2:3 de reserva fica inteira dentro
     *  dela via FIT_CENTER no chamador, sem recorte). */
    static int heroArtHeightDp(int widthDp, int heightDp, boolean tv) {
        return heroHeightDp(widthDp, heightDp, tv);
    }

    /** Caixa da arte do hero SEM crop e sem deslocamento (v18):
     *  backdrop real (16:9) em caixa full-bleed de largura total e
     *  altura 16:9 ancorada no topo — FIT_CENTER mostra a arte
     *  INTEIRA, nada cortado nas laterais como o CENTER_CROP fazia
     *  no retrato. Sem backdrop, a capa 2:3 usa a mesma caixa e
     *  também entra inteira. Nunca passa da altura do hero. */
    static int heroArtBoxHeightDp(int widthDp, int heroHeightDp) {
        int byAspect = (int) Math.round(Math.max(widthDp, 280) * 9.0 / 16.0);
        return Math.max(1, Math.min(Math.max(heroHeightDp, 1), byAspect));
    }

    // ---- Details synopsis: never an infinite "carregando" ----
    static final long DETAILS_TIMEOUT_MS = 9000L;
    /** loading | ready | retry — after the timeout the UI must offer a
     *  retry instead of spinning forever (a queued/stuck request on a
     *  shared single-thread executor used to do exactly that). */
    static String detailsState(long startedMs, long nowMs, boolean loaded, boolean failed) {
        if (loaded) return "ready";
        if (failed || nowMs - startedMs >= DETAILS_TIMEOUT_MS) return "retry";
        return "loading";
    }
    /** First real synopsis among the known fields; empty when the list
     *  simply has none (the UI then says so, never invents one). */
    static String detailSynopsis(String... candidates) {
        if (candidates != null) for (String c : candidates) {
            if (c != null && !c.trim().isEmpty()) {
                String t = c.trim();
                return t.length() > 1800 ? t.substring(0, 1800) : t;
            }
        }
        return "";
    }

    // ---- Catalog loading: never infinite, cause + retry ----
    // A catalog request gets one automatic retry on a transient failure
    // (network/timeout/429/5xx); after that the screen must show the real
    // cause with a retry button instead of spinning forever. The watchdog
    // in the Activity bounds the total wait even if bytes trickle in
    // (the socket read timeout alone only bounds inactivity).
    static final long CATALOG_WATCHDOG_MS = 20000L;
    // Fresh window: reopening inside it paints from the persistent
    // cache with ZERO catalog requests (no full re-sync). Past it, the
    // cached screen still paints instantly and only a quiet background
    // refresh (home + first pages, keyed by playlist revision) runs;
    // a new revision is a cache miss and syncs as first time.
    static final long CATALOG_STALE_MS = 15L * 60L * 1000L;
    static final int SYNC_STEPS = 4;

    /** Real first-sync stage label; percent comes from steps done. */
    static String syncStageLabel(int step, String detail) {
        int shown = Math.max(1, Math.min(SYNC_STEPS, step));
        String base;
        switch (shown) {
            case 1: base = "Confirmando licença e lista"; break;
            case 2: base = "Baixando destaques (Top 10 filmes e séries)"; break;
            case 3: base = "Organizando categorias e primeiras páginas"; break;
            default: base = "Preparando capas"; break;
        }
        String extra = detail == null ? "" : detail.trim();
        return "Etapa " + shown + " de " + SYNC_STEPS + " · " + base
            + (extra.isEmpty() ? "…" : " · " + extra);
    }

    /** Determinate percent from completed real steps (never invented). */
    static int syncPercent(int stepsDone) {
        return Math.max(0, Math.min(100, stepsDone * 100 / SYNC_STEPS));
    }

    /** Background cover walker bounds: resume per revision, stop at the
     *  real end of the catalog, never hammer after failures. */
    static boolean warmWalkContinue(int pagesDone, int failures, boolean hasNext) {
        return hasNext && failures < 3 && pagesDone < 600;
    }

    static boolean catalogShouldRetry(int attempt, int httpStatus, boolean ioFailure) {
        if (attempt >= 1) return false;
        return ioFailure || httpStatus == 408 || httpStatus == 429 || httpStatus >= 500;
    }

    /** Stage + real cause for a failed catalog load; never generic. */
    static String catalogFailure(String familyLabel, int httpStatus, String serverMessage,
                                 boolean timedOut) {
        String stage = "Etapa: catálogo de " + familyLabel + ". ";
        if (timedOut) return stage + "O servidor demorou mais de "
            + (CATALOG_WATCHDOG_MS / 1000) + "s para responder (tempo esgotado). "
            + "Confira a conexão e toque em Tentar novamente.";
        String msg = serverMessage == null ? "" : serverMessage.trim();
        if (httpStatus == 429) return stage
            + "Muitas consultas agora (HTTP 429). Aguarde alguns segundos e tente novamente.";
        if (httpStatus == 409) return stage
            + (msg.isEmpty() ? "A lista foi alterada no servidor." : msg)
            + " Toque em Tentar novamente para abrir o catálogo atual.";
        if (httpStatus >= 500) return stage + "O servidor falhou ao montar o catálogo (HTTP "
            + httpStatus + ")" + (msg.isEmpty() ? "" : ": " + msg)
            + ". Toque em Tentar novamente.";
        if (httpStatus > 0) return stage + "Consulta recusada (HTTP " + httpStatus + ")"
            + (msg.isEmpty() ? "" : ": " + msg) + ". Toque em Tentar novamente.";
        return stage + "Sem resposta do servidor (rede indisponível ou conexão interrompida). "
            + "Confira a internet e toque em Tentar novamente.";
    }

    /** Cached page is shown instantly; refresh in background once stale. */
    static boolean catalogStale(long cachedAtMs, long nowMs) {
        return cachedAtMs <= 0 || nowMs - cachedAtMs > CATALOG_STALE_MS;
    }

    // ---- Live card / preview: title once, no duplicate small label ----
    /** Secondary label only when it adds information (category != name). */
    static String liveSecondaryLabel(String name, String category) {
        String n = name == null ? "" : name.trim();
        String c = category == null ? "" : category.trim();
        if (c.isEmpty()) return "";
        String foldN = java.text.Normalizer.normalize(n, java.text.Normalizer.Form.NFD)
            .replaceAll("\\p{M}", "").toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]", "");
        String foldC = java.text.Normalizer.normalize(c, java.text.Normalizer.Form.NFD)
            .replaceAll("\\p{M}", "").toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]", "");
        return foldC.equals(foldN) ? "" : c;
    }

    /** 0 = today .. 7 = today+7, -1 = outside the guide window, in the
     *  device zone. The backend accepts days=1..7 (today + up to 6 more
     *  calendar days in days[]); the client groups whatever real rows
     *  arrive by this offset and only renders days that exist. */
    static int epgDayOffset(long startSec, long nowSec, int zoneOffsetSec) {
        if (startSec <= 0) return -1;
        long day = Math.floorDiv(startSec + zoneOffsetSec, 86400L);
        long today = Math.floorDiv(nowSec + zoneOffsetSec, 86400L);
        long diff = day - today;
        return diff >= 0 && diff <= 7 ? (int) diff : -1;
    }

    /** Day heading: Hoje/Amanhã, then the real weekday/date the caller
     *  formatted from the programme epoch (never an invented date). */
    static String epgDayLabel(int offset, String formattedDate) {
        if (offset == 0) return "Hoje";
        if (offset == 1) return "Amanhã";
        return formattedDate == null ? "" : formattedDate.trim();
    }

    // ---- Organizar (sort): only orders the backend really accepts ----
    /** Verified against the server in this repo (do not invent values):
     *  catalog/vod-browse (Filmes/Séries, M3U and Xtream) accepts
     *  az/za/recent/year/rating — there is no "provider" order there,
     *  so Padrão is the current default az and is labelled as such.
     *  xtream/page (Ao vivo Xtream) accepts provider/az/za and rejects
     *  recent for live; az/za need a selected category there.
     *  catalog/page (Ao vivo M3U) has no order parameter at all: the
     *  list order is the only order, offered honestly as Padrão. */
    static String[][] sortOptions(String family, String mode) {
        if ("movie".equals(family) || "series".equals(family)) {
            return new String[][]{
                {"az", "Padrão (A–Z)"}, {"za", "Z–A"}, {"recent", "Recentes"}};
        }
        if ("live".equals(family) || "sport".equals(family)) {
            if ("xtream".equals(mode)) {
                return new String[][]{
                    {"provider", "Padrão"}, {"az", "A–Z"}, {"za", "Z–A"}};
            }
            return new String[][]{{"provider", "Padrão (ordem da lista)"}};
        }
        return new String[][]{{"az", "Padrão (A–Z)"}};
    }
    static String defaultOrder(String family, String mode) {
        return sortOptions(family, mode)[0][0];
    }
    /** Sanitize a stored/chosen order to one the backend accepts here. */
    static String validOrder(String family, String mode, String order) {
        for (String[] option : sortOptions(family, mode)) {
            if (option[0].equals(order)) return order;
        }
        return defaultOrder(family, mode);
    }
    static String sortLabel(String family, String mode, String order) {
        for (String[] option : sortOptions(family, mode)) {
            if (option[0].equals(order)) return option[1];
        }
        return sortOptions(family, mode)[0][1];
    }

    // ---- Hero carousel (real Top 10 / hero_candidates only) ----
    /** Badge da captura a partir do rank real do Top 10 ("TOP 1 DA
     *  SEMANA"); rank 0 = candidato fora do Top 10, sem badge — o
     *  chip Filme/Série ao lado é quem rotula o tipo. */
    static String heroBadge(int rank, boolean series) {
        return rank >= 1 && rank <= 10 ? "TOP " + rank + " DA SEMANA" : "";
    }
    /** Next carousel index with wrap-around; -1 when empty. */
    static int heroNext(int current, int count, int delta) {
        if (count <= 0) return -1;
        int next = (current + delta) % count;
        return next < 0 ? next + count : next;
    }
    /** Swipe horizontal no hero: esquerda avança (+1), direita volta
     *  (-1); gesto curto ou predominantemente vertical não troca
     *  (a rolagem da página continua dona do gesto). */
    static int heroSwipeDelta(double dxDp, double dyDp) {
        if (Math.abs(dxDp) < 56 || Math.abs(dxDp) <= Math.abs(dyDp)) return 0;
        return dxDp < 0 ? 1 : -1;
    }

    // ---- Continue watching labels (real progress only) ----
    /** "Faltam 42 min" / "Faltam 1 h 05 min"; empty when the remaining
     *  time is unknown or already finished. */
    static String continueRemainingLabel(double positionSec, double durationSec) {
        if (durationSec <= 0 || positionSec < 0) return "";
        long remaining = Math.round(durationSec - positionSec);
        if (remaining <= 0) return "";
        long minutes = Math.max(1, (remaining + 59) / 60);
        if (minutes < 60) return "Faltam " + minutes + " min";
        return "Faltam " + (minutes / 60) + " h "
            + String.format(Locale.ROOT, "%02d", minutes % 60) + " min";
    }
    /** "T2:E5" only when both numbers are real; empty otherwise. */
    static String episodeLabel(int season, int episode) {
        return season > 0 && episode > 0 ? "T" + season + ":E" + episode : "";
    }

    // ---- Trailer: only a real https field, never an invented button ----
    /** First candidate that is a plain https URL without credentials.
     *  The current metadata payload has no trailer field, so this
     *  returns empty and the UI shows no trailer button. */
    static String trailerUrl(String... candidates) {
        if (candidates != null) for (String candidate : candidates) {
            if (candidate == null) continue;
            String url = candidate.trim();
            if (!url.startsWith("https://") || url.length() > 2048) continue;
            String rest = url.substring("https://".length());
            if (rest.isEmpty() || rest.contains("@") || rest.contains(" ")
                    || rest.contains("\n") || !rest.contains(".")) continue;
            return url;
        }
        return "";
    }
}
