package online.whovision.tv.nativeapp;

import org.junit.Test;
import static org.junit.Assert.*;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.Arrays;
import java.util.List;

public class NativeParityTest {
    private static final String TOKEN = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQ";
    private static final String MAC = "02:01:02:03:04:05";

    @Test public void providerUnavailablePreservesPasswordWithStageAndCause() {
        NativeParity.LoginFailure f = NativeParity.loginFailure(
            503, "", "upstream_406", 406, "");
        assertEquals("unavailable", f.kind);
        assertFalse(f.clearPassword);
        assertTrue(f.message.contains("406"));
        assertTrue(f.message.contains("Etapa:"));
        assertTrue(f.message.contains("Não foi recusa da sua senha"));
        // Network failure (no HTTP status) also preserves.
        assertFalse(NativeParity.loginFailure(0, "", "", 0, "").clearPassword);
        assertFalse(NativeParity.loginFailure(429, "", "upstream_429", 429, "").clearPassword);
        assertFalse(NativeParity.loginFailure(403, "", "account_inactive", 0, "").clearPassword);
    }

    @Test public void providerRefusalClearsPasswordAndFocusesIt() {
        NativeParity.LoginFailure f = NativeParity.loginFailure(
            401, "", "unauthorized", 401, "credenciais recusadas");
        assertEquals("refused", f.kind);
        assertTrue(f.clearPassword);
        assertEquals("password", f.focus);
    }

    @Test public void providerLoginReadyDirectBindsNewDeviceByMac() throws Exception {
        NativeApi api = new NativeApi((path, body, bearer) -> {
            assertEquals("/api/device/provider/connect", path);
            assertEquals(MAC, body.getString("native_mac"));
            assertEquals("1234", body.getString("provider"));
            assertFalse(body.has("token"));
            return NativeApi.json("state", "ready", "token", TOKEN, "code", "0123456789");
        });
        assertEquals(TOKEN, api.providerLogin(MAC, "1234", "usuario-fixture", "senha-fixture", null));
    }

    @Test public void providerLoginImportPollsAndClaimsSession() throws Exception {
        final int[] calls = {0};
        NativeApi api = new NativeApi((path, body, bearer) -> {
            calls[0]++;
            switch (calls[0]) {
                case 1:
                    assertEquals("/api/device/provider/connect", path);
                    return NativeApi.json("id", "0123456789abcdef0123456789abcdef",
                        "playlist", "0123456789:0123456789abcdef0123456789abcdef",
                        "claim_proof", "proof-fixture");
                case 2:
                    assertEquals("/api/device/provider/status", path);
                    assertEquals("proof-fixture", body.getString("claim_proof"));
                    assertEquals(MAC, body.getString("native_mac"));
                    return NativeApi.json("state", "ready", "count", 42);
                case 3:
                    assertEquals("/api/android/device/session", path);
                    assertEquals("claim", body.getString("action"));
                    assertEquals("proof-fixture", body.getString("proof"));
                    return NativeApi.json("token", TOKEN, "code", "0123456789", "mac", MAC);
                default:
                    fail("unexpected request");
                    return null;
            }
        });
        List<String> stages = new java.util.ArrayList<>();
        assertEquals(TOKEN, api.providerLogin(MAC, "1234", "u", "p", stages::add));
        assertEquals(3, calls[0]);
        assertTrue(stages.toString().contains("importação"));
    }

    @Test public void providerLoginFailureCarriesCause() throws Exception {
        NativeApi api = new NativeApi((path, body, bearer) -> {
            throw new NativeApi.ApiError(503, "", "upstream_406",
                "O provedor recusou a requisição", 406);
        });
        try {
            api.providerLogin(MAC, "1234", "u", "p", null);
            fail("406 accepted");
        } catch (NativeApi.ApiError e) {
            assertFalse(e.loginFailure().clearPassword);
            assertTrue(e.loginFailure().message.contains("406"));
        }
    }

    @Test public void parentalUnlockGrantIsMemoryOnlyAndInjected() throws Exception {
        JSONObject status = NativeApi.json("status", "active", "catalog_v3", true,
            "revision", "rev-fixture", "catalog_mode", "m3u",
            "code", "0123456789", "expires", 1900000000L);
        NativeApi.Session session = new NativeApi.Session(TOKEN, status);
        assertTrue(session.parentalFilter());
        final int[] calls = {0};
        NativeApi api = new NativeApi((path, body, bearer) -> {
            calls[0]++;
            if (calls[0] == 1) {
                assertEquals("/api/device/parental", path);
                assertEquals("unlock", body.getString("action"));
                assertEquals("rev-fixture", body.getString("version"));
                return NativeApi.json("configured", true, "enabled", true,
                    "grant", TOKEN, "expires_in", 300);
            }
            assertEquals("/api/device/catalog/page", path);
            assertEquals(TOKEN, body.getString("parental_grant"));
            assertFalse(body.getBoolean("parental_filter"));
            return NativeApi.json("items", new JSONArray());
        });
        api.parental(session, "unlock", "1234", null);
        assertTrue(session.parentalUnlocked());
        assertFalse(session.parentalFilter());
        api.live(session, "cat", "key", 0);
        session.clearParentalGrant();
        assertTrue(session.parentalFilter());
    }

    @Test public void homeOnlyTop10AndRealContinue() {
        assertTrue(NativeParity.homeSectionAllowed("top10_movie", false));
        assertTrue(NativeParity.homeSectionAllowed("top10_series", false));
        assertFalse(NativeParity.homeSectionAllowed("continue", false));
        assertTrue(NativeParity.homeSectionAllowed("continue", true));
        assertFalse(NativeParity.homeSectionAllowed("live", true));
        assertFalse(NativeParity.homeSectionAllowed("hero", true));
        assertFalse(NativeParity.homeSectionAllowed("favorites", true));
    }

    @Test public void epgNowProgressAndZapWrap() {
        long[] starts = {100, 200, 300};
        long[] ends = {200, 300, 400};
        assertEquals(1, NativeParity.epgNowIndex(starts, ends, 250));
        assertEquals(-1, NativeParity.epgNowIndex(starts, ends, 50));
        assertEquals(0.5, NativeParity.epgProgress(200, 300, 250), 0.001);
        assertEquals(0.0, NativeParity.epgProgress(0, 0, 250), 0.001);
        assertEquals(0, NativeParity.zap(2, 3, 1));
        assertEquals(2, NativeParity.zap(0, 3, -1));
        assertEquals(-1, NativeParity.zap(0, 0, 1));
        assertEquals(0.25, NativeParity.progressFraction(30, 120), 0.001);
    }

    @Test public void qualityOptionsDistinctDescendingAndWarmupDedup() {
        assertArrayEquals(new int[]{1080, 720, 480},
            NativeParity.qualityOptions(new int[]{720, 1080, 720, 480, 0}));
        assertEquals("Automática", NativeParity.qualityLabel(0));
        assertTrue(NativeParity.qualityLabel(1080).contains("Full HD"));
        assertEquals(Arrays.asList("a", "b"),
            NativeParity.warmupOrder(Arrays.asList("a", "", "b", "a", null)));
    }

    @Test public void adultFamilyOnlyWhenUnlocked() throws Exception {
        JSONArray rows = new JSONArray()
            .put(NativeApi.json("name", "Livre"))
            .put(NativeApi.json("name", "Restrito", "adult", true));
        assertEquals(1, NativeApi.family(rows).length());
        assertEquals(2, NativeApi.family(rows, true).length());
    }
}
