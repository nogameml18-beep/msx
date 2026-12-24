package online.whovision.tv.nativeapp;

import org.json.JSONObject;
import java.net.URI;
import java.util.Locale;
import java.util.Set;
import java.util.TreeSet;

/**
 * Regras puras do OTA nativo (sem Android, testavel na JVM).
 *
 * Contrato com o servidor (GET /api/android/version):
 *   ?versionCode=<instalado>&channel=stable|preview&packageName=<pacote>
 * Resposta: available, updateAvailable, latestVersionCode,
 * latestVersionName, apkUrl (https), sha256 (obrigatorio, 64 hex),
 * notes/changelog, mandatory e, no contrato novo, channel,
 * packageName, sizeBytes e signatureSha256.
 *
 * Compatibilidade: a resposta legada (sem channel/packageName) so e
 * aceita para o canal estavel no pacote estavel, que era o alvo dela.
 * Previa sem channel/packageName nao recebe oferta: baixar o APK
 * estavel num pacote de previa nunca instalaria por cima (pacote e
 * assinatura diferentes) e so geraria prompt em loop.
 *
 * Nada aqui instala: quem decide e o Android, com confirmacao do
 * usuario. Falha em qualquer etapa mantem o app atual intacto;
 * downgrade/rollback forcado nunca e tentado.
 */
final class NativeOtaPolicy {
    static final String CHANNEL_STABLE = "stable";
    static final String CHANNEL_PREVIEW = "preview";
    static final String STABLE_PACKAGE = "online.whovision.tv";
    static final long MAX_CODE = 2100000000L;
    static final long MAX_APK_BYTES = 512L * 1024 * 1024;
    static final long CHECK_MIN_INTERVAL_MS = 15L * 60 * 1000;
    static final long BACKGROUND_INTERVAL_MS = 6L * 60 * 60 * 1000;
    static final long SNOOZE_MS = 24L * 60 * 60 * 1000;

    private NativeOtaPolicy() {}

    static final class Release {
        final long versionCode;
        final String versionName, apkUrl, sha256, notes, channel, packageName, signatureSha256;
        final long sizeBytes;
        final boolean mandatory;
        Release(long code, String name, String url, String sha, String notes,
                String channel, String pkg, long size, String sig, boolean mandatory) {
            this.versionCode = code; this.versionName = name; this.apkUrl = url;
            this.sha256 = sha; this.notes = notes; this.channel = channel;
            this.packageName = pkg; this.sizeBytes = size;
            this.signatureSha256 = sig; this.mandatory = mandatory;
        }
    }

    /** Canal padrao pelo pacote instalado: previa so atualiza previa. */
    static String defaultChannel(String packageName) {
        return packageName != null && packageName.startsWith(STABLE_PACKAGE + ".nativepreview")
            ? CHANNEL_PREVIEW : CHANNEL_STABLE;
    }

    static String normalizeChannel(String value, String packageName) {
        if (CHANNEL_STABLE.equals(value) || CHANNEL_PREVIEW.equals(value)) return value;
        return defaultChannel(packageName);
    }

    static String channelLabel(String channel) {
        return CHANNEL_PREVIEW.equals(channel) ? "Prévia" : "Estável";
    }

    /**
     * Release valida e maior que a instalada, ou null (sem oferta).
     * Qualquer campo fora do contrato = null, nunca oferta parcial:
     * sem sha256 nao baixa, sem pacote compativel nao baixa.
     */
    static Release parse(JSONObject data, long installedCode, String installedPackage, String channel) {
        if (data == null || installedPackage == null || installedPackage.isEmpty()) return null;
        String wanted = normalizeChannel(channel, installedPackage);
        if (!data.optBoolean("available", false)) return null;
        if (!data.optBoolean("updateAvailable", false)) return null;
        long code = data.optLong("latestVersionCode", 0);
        if (code <= installedCode || code > MAX_CODE) return null;
        String name = data.optString("latestVersionName", "").trim();
        if (!name.matches("[A-Za-z0-9._-]{1,80}")) return null;
        String url = data.optString("apkUrl", "").trim();
        if (!httpsUrl(url)) return null;
        String sha = normalizeSha(data.optString("sha256", ""));
        if (sha.isEmpty()) return null;
        String respChannel = data.optString("channel", "").trim();
        String respPackage = data.optString("packageName", "").trim();
        if (respChannel.isEmpty() && respPackage.isEmpty()) {
            // Legado: so estavel no pacote estavel (alvo historico dele).
            if (!CHANNEL_STABLE.equals(wanted) || !STABLE_PACKAGE.equals(installedPackage)) return null;
            respChannel = CHANNEL_STABLE; respPackage = installedPackage;
        } else {
            if (!wanted.equals(respChannel)) return null;
            if (!installedPackage.equals(respPackage)) return null;
        }
        long size = data.optLong("sizeBytes", 0);
        if (size < 0 || size > MAX_APK_BYTES) return null;
        String sig = data.optString("signatureSha256", "").trim();
        if (!sig.isEmpty()) {
            sig = normalizeSha(sig);
            if (sig.isEmpty()) return null;
        }
        String notes = data.optString("notes", data.optString("changelog", ""));
        if (notes.length() > 4000) notes = notes.substring(0, 4000);
        return new Release(code, name, url, sha, notes.trim(), respChannel, respPackage,
            size, sig, data.optBoolean("mandatory", false));
    }

    static boolean httpsUrl(String value) {
        if (value == null || value.length() > 4096) return false;
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (c <= 0x20 || c == 0x7f || c == '\\') return false;
        }
        try {
            URI uri = new URI(value);
            return "https".equalsIgnoreCase(uri.getScheme())
                && uri.getHost() != null && !uri.getHost().isEmpty()
                && uri.getUserInfo() == null && uri.getFragment() == null
                && (uri.getPort() == -1 || uri.getPort() == 443);
        } catch (Exception invalid) {
            return false;
        }
    }

    /** SHA-256 hex normalizado (minusculo, sem separadores) ou vazio. */
    static String normalizeSha(String value) {
        if (value == null) return "";
        String clean = value.trim().replace(":", "").replace(" ", "").toLowerCase(Locale.US);
        return clean.matches("[0-9a-f]{64}") ? clean : "";
    }

    static boolean shaMatches(String expected, String actual) {
        String a = normalizeSha(expected), b = normalizeSha(actual);
        if (a.isEmpty() || b.isEmpty()) return false;
        int diff = 0;
        for (int i = 0; i < a.length(); i++) diff |= a.charAt(i) ^ b.charAt(i);
        return diff == 0;
    }

    /**
     * Arquivo baixado so pode ir ao instalador se for o mesmo pacote,
     * o versionCode exato anunciado, maior que o instalado, e assinado
     * pelo(s) mesmo(s) certificado(s) do app atual. Assinatura igual e
     * o que o Android exige para atualizar por cima; conferir antes
     * evita prompt condenado a falhar e qualquer troca de origem.
     */
    static boolean archiveAcceptable(String archivePackage, long archiveCode,
                                     Set<String> archiveSigners, String installedPackage,
                                     long installedCode, Set<String> installedSigners,
                                     Release release) {
        if (release == null) return false;
        if (!installedPackage.equals(archivePackage)) return false;
        if (archiveCode != release.versionCode || archiveCode <= installedCode) return false;
        Set<String> a = normalizeSigners(archiveSigners);
        Set<String> b = normalizeSigners(installedSigners);
        if (a.isEmpty() || !a.equals(b)) return false;
        if (!release.signatureSha256.isEmpty() && !a.contains(release.signatureSha256)) return false;
        return true;
    }

    static Set<String> normalizeSigners(Set<String> signers) {
        Set<String> out = new TreeSet<String>();
        if (signers != null) for (String s : signers) {
            String n = normalizeSha(s);
            if (!n.isEmpty()) out.add(n);
        }
        return out;
    }

    /** Abrir/retomar verifica com throttle; manual sempre; fundo a cada 6h. */
    static boolean shouldCheck(long lastCheckMs, long nowMs, boolean manual) {
        if (manual) return true;
        if (lastCheckMs <= 0) return true;
        return nowMs - lastCheckMs >= CHECK_MIN_INTERVAL_MS;
    }

    /** Prompt automatico: uma vez por versao, snooze 24h; obrigatoria repete. */
    static boolean shouldPrompt(long code, long promptedCode, long snoozedUntilMs,
                                long nowMs, boolean mandatory) {
        if (mandatory) return true;
        if (code == promptedCode && nowMs < snoozedUntilMs) return false;
        return true;
    }

    /** -1 = indeterminado (sem tamanho confiavel), senao 0..100. */
    static int progressPercent(long done, long total) {
        if (total <= 0) return -1;
        if (done <= 0) return 0;
        if (done >= total) return 100;
        return (int) Math.min(99, done * 100 / total);
    }

    /** Android 8+ exige permissao por fonte; abaixo disso o prompt do sistema basta. */
    static boolean installPermissionNeeded(int sdkInt, boolean canRequestInstalls) {
        return sdkInt >= 26 && !canRequestInstalls;
    }

    static String failureMessage(String stage) {
        if ("sha".equals(stage) || "archive".equals(stage) || "signature".equals(stage))
            return "O pacote da atualização não pôde ser verificado. O aplicativo atual foi mantido.";
        if ("permission".equals(stage))
            return "Autorize instalar atualizações pelo WhoVision nas configurações do Android e volte ao aplicativo.";
        if ("install".equals(stage))
            return "A instalação não foi concluída. O aplicativo atual foi mantido e você pode tentar novamente.";
        if ("space".equals(stage))
            return "Espaço insuficiente para baixar a atualização. O aplicativo atual foi mantido.";
        return "Não foi possível baixar a atualização. Confira a conexão e tente novamente. O aplicativo atual foi mantido.";
    }
}
