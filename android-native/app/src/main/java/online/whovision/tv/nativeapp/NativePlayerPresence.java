package online.whovision.tv.nativeapp;

import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;

/**
 * Presença do player nativo para o Monitoramento do painel WhoVision.
 *
 * <p>Problema que isto resolve: o app nativo só enviava a presença de
 * perfil (a cada 45 s); sem heartbeat do player, o painel mostrava
 * "0 assistindo" mesmo com o canal tocando em tela cheia. Esta classe
 * envia {@code POST /api/device/player-presence} a cada 15 s enquanto
 * algo reproduz, com a surface real:
 * <ul>
 *   <li>{@link Surface#PREVIEW} — prévia ao vivo encaixada;</li>
 *   <li>{@link Surface#FULLSCREEN} — ao vivo em tela cheia;</li>
 *   <li>{@link Surface#VOD} — filme/série/episódio.</li>
 * </ul>
 *
 * <p>Contrato de segurança: o corpo nunca leva URL de stream, usuário,
 * senha nem token da lista — só título/tipo/categoria/perfil/plataforma/
 * versão/surface/posição. O token do aparelho vai apenas no cabeçalho
 * {@code Authorization: Bearer}, fornecido pelo chamador a cada envio
 * (sessão rotacionada é respeitada). Falha de rede é silenciosa: presença
 * é telemetria e nunca pode travar nem derrubar a reprodução.
 *
 * <p>Integração (próximo APK; esta fonte não gera APK sozinha):
 * <pre>
 *   NativePlayerPresence presence = new NativePlayerPresence(
 *       new NativePlayerPresence.HttpTransport(apiBaseUrl),
 *       () -> session == null ? null : session.token,
 *       tv ? "android_tv" : "android_mobile", BuildConfig.VERSION_NAME);
 *   presence.setProfile(profile);
 *   // ao abrir o player (live em tela cheia ou VOD):
 *   presence.start(live ? Surface.FULLSCREEN : Surface.VOD,
 *       item.optString("kind"), item.optString("name"), seriesTitle,
 *       season, episode, category);
 *   // prévia de vídeo encaixada, quando existir: Surface.PREVIEW;
 *   // promover prévia -> tela cheia: presence.setSurface(FULLSCREEN)
 *   //   (mesma sessão, tempo assistindo não reinicia no servidor);
 *   // pausar/retomar: presence.setState("paused"/"playing", posMs, durMs);
 *   // fechar o player, trocar de perfil ou logout: presence.stop();
 *   // onDestroy: presence.close();
 * </pre>
 */
final class NativePlayerPresence {
    static final String PATH = "/api/device/player-presence";
    static final long HEARTBEAT_SECONDS = 15L;

    enum Surface {
        PREVIEW("preview"),
        FULLSCREEN("fullscreen"),
        VOD("vod");

        final String wire;

        Surface(String wire) {
            this.wire = wire;
        }
    }

    /** Transporte injetável: devolve true se o servidor aceitou (2xx). */
    interface Transport {
        boolean post(String path, String bearerToken, String jsonBody);
    }

    /** Token atual do aparelho; null quando não há sessão. */
    interface TokenSupplier {
        String token();
    }

    private final Transport transport;
    private final TokenSupplier tokens;
    private final String platform;
    private final String appVersion;
    private final String session =
            UUID.randomUUID().toString().replace("-", "");
    private final ScheduledExecutorService scheduler =
            Executors.newSingleThreadScheduledExecutor(runnable -> {
                Thread thread = new Thread(runnable, "wv-player-presence");
                thread.setDaemon(true);
                return thread;
            });

    private ScheduledFuture<?> ticker;
    private String profile = "principal";
    private Surface surface;
    private String state = "idle";
    private String kind;
    private String title;
    private String seriesTitle;
    private int season;
    private int episode;
    private String category;
    private long positionMs = -1L;
    private long durationMs = -1L;
    private boolean closed;

    NativePlayerPresence(Transport transport, TokenSupplier tokens,
                         String platform, String appVersion) {
        this.transport = transport;
        this.tokens = tokens;
        this.platform = platform;
        this.appVersion = appVersion;
    }

    synchronized void setProfile(String profile) {
        if (profile != null && !profile.trim().isEmpty()) {
            this.profile = profile.trim();
        }
    }

    /** Começa (ou troca) o conteúdo em reprodução e avisa já. */
    synchronized void start(Surface surface, String kind, String title,
                            String seriesTitle, int season, int episode,
                            String category) {
        if (closed || title == null || title.trim().isEmpty()) {
            return;
        }
        this.surface = surface == null
                ? ("live".equals(kind) ? Surface.FULLSCREEN : Surface.VOD)
                : surface;
        this.kind = kind;
        this.title = title.trim();
        this.seriesTitle = seriesTitle;
        this.season = season;
        this.episode = episode;
        this.category = category;
        this.state = "playing";
        this.positionMs = -1L;
        this.durationMs = -1L;
        ensureTickerLocked();
        beatLocked();
    }

    /** Prévia <-> tela cheia do mesmo canal: mesma sessão, aviso já. */
    synchronized void setSurface(Surface surface) {
        if (closed || surface == null || title == null) {
            return;
        }
        this.surface = surface;
        beatLocked();
    }

    /** playing/paused/buffering com posição real do player (ms). */
    synchronized void setState(String state, long positionMs,
                               long durationMs) {
        if (closed || title == null || state == null) {
            return;
        }
        this.state = state;
        this.positionMs = positionMs;
        this.durationMs = durationMs;
        beatLocked();
    }

    /** Parou de reproduzir: avisa o servidor e para o heartbeat. */
    synchronized void stop() {
        if (title == null) {
            return;
        }
        title = null;
        state = "idle";
        if (ticker != null) {
            ticker.cancel(false);
            ticker = null;
        }
        send(payload(session, "stop", "idle", profile, platform,
                appVersion, surface, null, null, null, 0, 0, null, -1L, -1L));
    }

    synchronized void close() {
        if (closed) {
            return;
        }
        stop();
        closed = true;
        scheduler.shutdown();
    }

    private void ensureTickerLocked() {
        if (ticker == null || ticker.isCancelled() || ticker.isDone()) {
            ticker = scheduler.scheduleAtFixedRate(() -> {
                synchronized (NativePlayerPresence.this) {
                    if (!closed && title != null) {
                        beatLocked();
                    }
                }
            }, HEARTBEAT_SECONDS, HEARTBEAT_SECONDS, TimeUnit.SECONDS);
        }
    }

    private void beatLocked() {
        send(payload(session, "heartbeat", state, profile, platform,
                appVersion, surface, kind, title, seriesTitle, season,
                episode, category, positionMs, durationMs));
    }

    private void send(String jsonBody) {
        final String token;
        try {
            token = tokens == null ? null : tokens.token();
        } catch (RuntimeException ignored) {
            return;
        }
        if (token == null || token.isEmpty() || transport == null) {
            return;
        }
        // Fora da thread de UI e sem bloquear quem chamou: o ticker já
        // roda em thread própria; start/stop disparam em thread curta.
        try {
            scheduler.execute(() -> {
                try {
                    transport.post(PATH, token, jsonBody);
                } catch (RuntimeException ignored) {
                    // Presença é telemetria: falha silenciosa, próximo
                    // heartbeat tenta de novo e o TTL do servidor limpa.
                }
            });
        } catch (RuntimeException ignored) {
            // Scheduler encerrado no close(): nada a enviar.
        }
    }

    /**
     * Corpo do heartbeat. Sem URL, sem credencial, sem token: só o que o
     * painel exibe. Campos ausentes são omitidos, nunca inventados.
     */
    static String payload(String session, String action, String state,
                          String profile, String platform, String appVersion,
                          Surface surface, String kind, String title,
                          String seriesTitle, int season, int episode,
                          String category, long positionMs, long durationMs) {
        StringBuilder out = new StringBuilder(256);
        out.append('{');
        field(out, "session", session, true);
        field(out, "action", action, false);
        field(out, "state", state, false);
        if (profile != null) {
            field(out, "profile", profile, false);
        }
        if (platform != null) {
            field(out, "platform", platform, false);
        }
        if (appVersion != null) {
            field(out, "app_version", appVersion, false);
        }
        if (surface != null) {
            field(out, "surface", surface.wire, false);
        }
        if (title != null) {
            out.append(",\"content\":{");
            boolean first = true;
            if (kind != null) {
                field(out, "kind", kind, true);
                first = false;
            }
            field(out, "title", title, first);
            if (seriesTitle != null && !seriesTitle.trim().isEmpty()) {
                field(out, "series_title", seriesTitle.trim(), false);
            }
            if (season > 0) {
                out.append(",\"season\":").append(season);
            }
            if (episode > 0) {
                out.append(",\"episode\":").append(episode);
            }
            if (category != null && !category.trim().isEmpty()) {
                field(out, "category", category.trim(), false);
            }
            out.append('}');
        }
        if (positionMs >= 0) {
            out.append(",\"position_seconds\":")
                    .append(positionMs / 1000L);
        }
        if (durationMs > 0) {
            out.append(",\"duration_seconds\":")
                    .append(durationMs / 1000L);
        }
        out.append('}');
        return out.toString();
    }

    private static void field(StringBuilder out, String name, String value,
                              boolean first) {
        if (!first) {
            out.append(',');
        }
        out.append('"').append(name).append("\":\"")
                .append(escape(value == null ? "" : value)).append('"');
    }

    private static String escape(String value) {
        StringBuilder out = new StringBuilder(value.length() + 8);
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            switch (c) {
                case '"':
                    out.append("\\\"");
                    break;
                case '\\':
                    out.append("\\\\");
                    break;
                case '\n':
                    out.append("\\n");
                    break;
                case '\r':
                    out.append("\\r");
                    break;
                case '\t':
                    out.append("\\t");
                    break;
                default:
                    if (c < 0x20) {
                        out.append(String.format("\\u%04x", (int) c));
                    } else {
                        out.append(c);
                    }
            }
        }
        return out.toString();
    }

    /** Transporte HTTP real, com a mesma base da API do app. */
    static final class HttpTransport implements Transport {
        private final String baseUrl;

        HttpTransport(String baseUrl) {
            this.baseUrl = baseUrl == null ? ""
                    : baseUrl.replaceAll("/+$", "");
        }

        @Override
        public boolean post(String path, String bearerToken,
                            String jsonBody) {
            HttpURLConnection connection = null;
            try {
                connection = (HttpURLConnection)
                        new URL(baseUrl + path).openConnection();
                connection.setRequestMethod("POST");
                connection.setConnectTimeout(5000);
                connection.setReadTimeout(5000);
                connection.setDoOutput(true);
                connection.setRequestProperty("Authorization",
                        "Bearer " + bearerToken);
                connection.setRequestProperty("Content-Type",
                        "application/json; charset=utf-8");
                byte[] body = jsonBody.getBytes(StandardCharsets.UTF_8);
                connection.setFixedLengthStreamingMode(body.length);
                try (OutputStream stream = connection.getOutputStream()) {
                    stream.write(body);
                }
                int status = connection.getResponseCode();
                return status >= 200 && status < 300;
            } catch (Exception ignored) {
                return false;
            } finally {
                if (connection != null) {
                    connection.disconnect();
                }
            }
        }
    }
}
