package online.whovision.tv.nativeapp;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

/** Stable identifier for this app's Android install family, not a network MAC or credential. */
final class DeviceMac {
    private static final String NAMESPACE = "whovision-android-mac-v1:";
    private static final String HEX = "0123456789ABCDEF";

    private DeviceMac() {}

    static String fromAndroidId(String androidId) {
        if (androidId == null || androidId.trim().isEmpty()) return "";
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256")
                .digest((NAMESPACE + androidId).getBytes(StandardCharsets.UTF_8));
            digest[0] = (byte) ((digest[0] & 0xFE) | 0x02);
            StringBuilder mac = new StringBuilder(17);
            for (int n = 0; n < 6; n++) {
                if (n > 0) mac.append(':');
                int value = digest[n] & 0xFF;
                mac.append(HEX.charAt(value >>> 4)).append(HEX.charAt(value & 0x0F));
            }
            return mac.toString();
        } catch (NoSuchAlgorithmException impossible) {
            // Standard Android runtimes always provide SHA-256. An atypical
            // failure must not generate the same placeholder identity on all TVs.
            return "";
        }
    }
}
