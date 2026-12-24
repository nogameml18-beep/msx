package online.whovision.tv.nativeapp;

import android.content.Context;
import android.content.SharedPreferences;
import android.provider.Settings;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.util.Locale;

/**
 * MAC fixo do aparelho: o mesmo identificador entre atualizacoes,
 * reinstalacoes com a mesma chave de assinatura e trocas rapidas de
 * lista/vinculo no painel. Nao e um MAC de rede nem uma credencial.
 *
 * Estrategia (sem IMEI/serial, conforme privacidade da Play):
 * 1. Um MAC ja gravado neste aparelho sempre vence. Ele vive num arquivo
 *    de preferencias proprio, que logout/limpeza de sessao nunca apaga,
 *    entao atualizar o app ou trocar de lista nao muda o MAC.
 * 2. Na primeira instalacao o MAC deriva do ANDROID_ID normalizado.
 *    Desde o Android 8 o ANDROID_ID e escopado por usuario + aparelho +
 *    chave de assinatura (nao pelo pacote): previa e oficial assinados
 *    com a mesma chave geram o mesmo MAC, e reinstalar com a mesma chave
 *    regenera o mesmo MAC mesmo sem dados locais.
 * 3. Sem ANDROID_ID utilizavel (alguns Fire TV/TV antigos, emuladores
 *    com o id conhecido), gera um MAC local aleatorio uma unica vez e
 *    persiste; ele sobrevive a atualizacoes enquanto os dados do app
 *    existirem.
 *
 * Limite honesto: desinstalar + limpar dados + chave de assinatura
 * diferente (ou reset de fabrica) pode gerar outro MAC. Nesse caso o
 * vinculo se refaz em segundos pelo login com codigo do provedor +
 * usuario + senha (o servidor revincula a conta) ou pelo codigo de
 * recuperacao, sem perder lista/licenca no painel.
 */
final class DeviceMac {
    private static final String NAMESPACE = "whovision-android-mac-v1:";
    private static final String HEX = "0123456789ABCDEF";
    private static final String PREF = "wv_device_identity";
    private static final String KEY_MAC = "fixed_mac";
    private static final String KEY_SOURCE = "fixed_mac_source";
    /** ANDROID_ID duplicado conhecido de emuladores antigos. */
    private static final String KNOWN_BAD_ID = "9774d56d682e549c";

    interface Generator { String generate(); }

    private DeviceMac() {}

    /** Resolve (e fixa) o MAC deste aparelho. Nunca retorna vazio. */
    static String resolve(Context context) {
        SharedPreferences prefs = context.getSharedPreferences(PREF, Context.MODE_PRIVATE);
        String stored;
        try {
            stored = normalizeMac(prefs.getString(KEY_MAC, ""));
        } catch (Exception corrupted) {
            stored = "";
        }
        String androidId = null;
        try {
            androidId = Settings.Secure.getString(
                context.getContentResolver(), Settings.Secure.ANDROID_ID);
        } catch (Exception ignored) {
            // Alguns firmwares de TV lancam ao ler ANDROID_ID; o fallback
            // persistido abaixo mantem a identidade estavel.
        }
        String mac = choose(stored, androidId, new Generator() { public String generate() { return randomMac(); } });
        if (!mac.equals(stored)) {
            // commit (nao apply): se o processo morrer logo apos a
            // primeira resolucao, o MAC gerado nao pode mudar na
            // proxima abertura.
            prefs.edit()
                .putString(KEY_MAC, mac)
                .putString(KEY_SOURCE, usableAndroidId(androidId) ? "android_id" : "generated")
                .commit();
        }
        return mac;
    }

    /**
     * Regra pura de escolha, testavel sem Android: gravado vence;
     * senao deriva do ANDROID_ID; senao gera uma vez.
     */
    static String choose(String stored, String androidId, Generator generate) {
        String fixed = normalizeMac(stored);
        if (!fixed.isEmpty()) return fixed;
        String derived = fromAndroidId(androidId);
        if (!derived.isEmpty()) return derived;
        String generated = normalizeMac(generate.generate());
        return generated.isEmpty() ? randomMac() : generated;
    }

    static boolean usableAndroidId(String androidId) {
        if (androidId == null) return false;
        String id = androidId.trim().toLowerCase(Locale.US);
        if (id.length() < 8 || KNOWN_BAD_ID.equals(id)) return false;
        boolean allZero = true;
        for (int i = 0; i < id.length(); i++) {
            char c = id.charAt(i);
            if (c != '0') allZero = false;
            boolean ok = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'z')
                || c == '-' || c == '_';
            if (!ok) return false;
        }
        return !allZero;
    }

    static String fromAndroidId(String androidId) {
        if (!usableAndroidId(androidId)) return "";
        // Normalizado: caixa/espacos nao podem gerar MACs diferentes.
        String id = androidId.trim().toLowerCase(Locale.US);
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256")
                .digest((NAMESPACE + id).getBytes(StandardCharsets.UTF_8));
            return format(digest);
        } catch (NoSuchAlgorithmException impossible) {
            // Standard Android runtimes always provide SHA-256. An atypical
            // failure must not generate the same placeholder identity on all TVs.
            return "";
        }
    }

    static String randomMac() {
        byte[] bytes = new byte[6];
        new SecureRandom().nextBytes(bytes);
        return format(bytes);
    }

    /** MAC localmente administrado e unicast (bits 0x02), como o servidor exige. */
    private static String format(byte[] bytes) {
        byte[] copy = bytes.clone();
        copy[0] = (byte) ((copy[0] & 0xFE) | 0x02);
        StringBuilder mac = new StringBuilder(17);
        for (int n = 0; n < 6; n++) {
            if (n > 0) mac.append(':');
            int value = copy[n] & 0xFF;
            mac.append(HEX.charAt(value >>> 4)).append(HEX.charAt(value & 0x0F));
        }
        String result = mac.toString();
        // 02:00:00:00:00:00 e rejeitado pelo servidor; nunca emitir.
        return "02:00:00:00:00:00".equals(result) ? "02:00:00:00:00:01" : result;
    }

    /** Aceita so MAC local valido; qualquer outra coisa vira vazio. */
    static String normalizeMac(String value) {
        if (value == null) return "";
        String mac = value.trim().toUpperCase(Locale.US);
        if (!mac.matches("(?:[A-F0-9]{2}:){5}[A-F0-9]{2}")) return "";
        int first = Integer.parseInt(mac.substring(0, 2), 16);
        if ((first & 3) != 2 || "02:00:00:00:00:00".equals(mac)) return "";
        return mac;
    }
}
