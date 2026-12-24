package online.whovision.tv.nativeapp;

import static org.junit.Assert.*;
import org.junit.Test;

/** MAC fixo: mesmo aparelho, mesmo MAC entre atualizacoes e reinstalacoes. */
public class DeviceMacTest {
    private static final DeviceMac.Generator NEVER = new DeviceMac.Generator() {
        public String generate() { throw new AssertionError("nao deveria gerar"); }
    };
    private static final DeviceMac.Generator FIXED = new DeviceMac.Generator() {
        public String generate() { return "02:11:22:33:44:55"; }
    };

    @Test public void storedMacAlwaysWins() {
        // Atualizacao/troca de lista: o MAC gravado nunca muda, mesmo se
        // o ANDROID_ID mudar (chave nova, firmware, etc.).
        assertEquals("62:58:DA:FB:88:5F",
            DeviceMac.choose("62:58:da:fb:88:5f", "abcdef0123456789", NEVER));
    }

    @Test public void reinstallWithSameKeyRegeneratesSameMac() {
        String first = DeviceMac.choose("", "abcdef0123456789", NEVER);
        String again = DeviceMac.choose(null, "ABCDEF0123456789", NEVER);
        assertEquals(first, again);
        assertEquals(2, Integer.parseInt(first.substring(0, 2), 16) & 3);
    }

    @Test public void unusableAndroidIdFallsBackToPersistedGenerated() {
        assertEquals("02:11:22:33:44:55", DeviceMac.choose("", null, FIXED));
        assertEquals("02:11:22:33:44:55", DeviceMac.choose("", "", FIXED));
        assertEquals("02:11:22:33:44:55",
            DeviceMac.choose("", "9774d56d682e549c", FIXED));
        assertEquals("02:11:22:33:44:55",
            DeviceMac.choose("", "0000000000000000", FIXED));
    }

    @Test public void invalidStoredMacIsIgnored() {
        assertEquals("02:11:22:33:44:55",
            DeviceMac.choose("nao-e-mac", null, FIXED));
        assertEquals("02:11:22:33:44:55",
            DeviceMac.choose("02:00:00:00:00:00", null, FIXED));
        // MAC global/multicast nunca e identidade WhoVision.
        assertEquals("02:11:22:33:44:55",
            DeviceMac.choose("00:11:22:33:44:55", null, FIXED));
    }

    @Test public void randomMacIsLocalUnicastAndValid() {
        for (int i = 0; i < 50; i++) {
            String mac = DeviceMac.randomMac();
            assertEquals(mac, DeviceMac.normalizeMac(mac));
            assertNotEquals("02:00:00:00:00:00", mac);
        }
    }
}
