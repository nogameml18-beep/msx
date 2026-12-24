package online.whovision.tv.nativeapp;

import org.junit.Test;
import static org.junit.Assert.*;
import org.json.JSONObject;
import java.util.Arrays;
import java.util.HashSet;

/** OTA nativo: contrato, canais, verificacao e falha sem tocar o app. */
public class NativeOtaTest {
    private static final String SHA = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    private static final String SIG = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    private static final String PREVIEW = "online.whovision.tv.nativepreview2";
    private static final String STABLE = "online.whovision.tv";

    private JSONObject release(String channel, String pkg) {
        try {
            return new JSONObject()
                .put("available", true).put("updateAvailable", true)
                .put("latestVersionCode", 22).put("latestVersionName", "2.0.9")
                .put("apkUrl", "https://example.invalid/whovision.apk")
                .put("sha256", SHA).put("notes", "Correcoes").put("mandatory", false)
                .put("channel", channel).put("packageName", pkg)
                .put("sizeBytes", 1234567L).put("signatureSha256", SIG);
        } catch (Exception e) { throw new AssertionError(e); }
    }

    @Test public void canalPadraoSeguePacoteInstalado() {
        assertEquals("preview", NativeOtaPolicy.defaultChannel(PREVIEW));
        assertEquals("preview", NativeOtaPolicy.defaultChannel("online.whovision.tv.nativepreview3"));
        assertEquals("stable", NativeOtaPolicy.defaultChannel(STABLE));
        assertEquals("stable", NativeOtaPolicy.normalizeChannel("lixo", STABLE));
        assertEquals("preview", NativeOtaPolicy.normalizeChannel("preview", STABLE));
    }

    @Test public void aceitaReleaseDoMesmoCanalEPacote() {
        NativeOtaPolicy.Release r = NativeOtaPolicy.parse(
            release("preview", PREVIEW), 21, PREVIEW, "preview");
        assertNotNull(r);
        assertEquals(22, r.versionCode);
        assertEquals(SHA, r.sha256);
        assertFalse(r.mandatory);
    }

    @Test public void recusaCanalOuPacoteTrocado() {
        // Estavel nao atualiza previa e vice-versa: prompt condenado a
        // falhar no Android nunca e oferecido.
        assertNull(NativeOtaPolicy.parse(release("stable", STABLE), 21, PREVIEW, "preview"));
        assertNull(NativeOtaPolicy.parse(release("preview", PREVIEW), 21, STABLE, "stable"));
        assertNull(NativeOtaPolicy.parse(release("preview", PREVIEW), 21, PREVIEW, "stable"));
    }

    @Test public void legadoSoValeParaEstavel() throws Exception {
        JSONObject legacy = release("stable", STABLE);
        legacy.remove("channel"); legacy.remove("packageName");
        legacy.remove("sizeBytes"); legacy.remove("signatureSha256");
        assertNotNull(NativeOtaPolicy.parse(legacy, 10, STABLE, "stable"));
        assertNull(NativeOtaPolicy.parse(legacy, 21, PREVIEW, "preview"));
    }

    @Test public void recusaSemShaDowngradeEUrlInsegura() throws Exception {
        JSONObject noSha = release("preview", PREVIEW); noSha.put("sha256", "");
        assertNull(NativeOtaPolicy.parse(noSha, 21, PREVIEW, "preview"));
        JSONObject same = release("preview", PREVIEW); same.put("latestVersionCode", 21);
        assertNull(NativeOtaPolicy.parse(same, 21, PREVIEW, "preview"));
        JSONObject lower = release("preview", PREVIEW); lower.put("latestVersionCode", 20);
        assertNull(NativeOtaPolicy.parse(lower, 21, PREVIEW, "preview"));
        for (String bad : new String[]{
                "http://example.invalid/a.apk",
                "https://user@example.invalid/a.apk",
                "https://example.invalid/a.apk#frag",
                "https://example.invalid:8443/a.apk",
                "javascript:alert(1)"}) {
            JSONObject r = release("preview", PREVIEW); r.put("apkUrl", bad);
            assertNull(bad, NativeOtaPolicy.parse(r, 21, PREVIEW, "preview"));
        }
        JSONObject unavailable = release("preview", PREVIEW);
        unavailable.put("updateAvailable", false);
        assertNull(NativeOtaPolicy.parse(unavailable, 21, PREVIEW, "preview"));
    }

    @Test public void arquivoSoComMesmoPacoteCodigoEAssinatura() {
        NativeOtaPolicy.Release r = NativeOtaPolicy.parse(
            release("preview", PREVIEW), 21, PREVIEW, "preview");
        HashSet<String> sig = new HashSet<String>(Arrays.asList(SIG));
        assertTrue(NativeOtaPolicy.archiveAcceptable(PREVIEW, 22, sig, PREVIEW, 21, sig, r));
        assertFalse(NativeOtaPolicy.archiveAcceptable(STABLE, 22, sig, PREVIEW, 21, sig, r));
        assertFalse(NativeOtaPolicy.archiveAcceptable(PREVIEW, 23, sig, PREVIEW, 21, sig, r));
        assertFalse(NativeOtaPolicy.archiveAcceptable(PREVIEW, 21, sig, PREVIEW, 21, sig, r));
        HashSet<String> other = new HashSet<String>(Arrays.asList(SHA));
        assertFalse(NativeOtaPolicy.archiveAcceptable(PREVIEW, 22, other, PREVIEW, 21, sig, r));
        assertFalse(NativeOtaPolicy.archiveAcceptable(PREVIEW, 22,
            new HashSet<String>(), PREVIEW, 21, sig, r));
    }

    @Test public void throttleSnoozeEProgresso() {
        assertTrue(NativeOtaPolicy.shouldCheck(0, 1000, false));
        assertFalse(NativeOtaPolicy.shouldCheck(1000, 1000 + 60000, false));
        assertTrue(NativeOtaPolicy.shouldCheck(1000, 1000 + 16 * 60000, false));
        assertTrue(NativeOtaPolicy.shouldCheck(1000, 1000, true));
        assertFalse(NativeOtaPolicy.shouldPrompt(22, 22, 5000, 1000, false));
        assertTrue(NativeOtaPolicy.shouldPrompt(22, 22, 5000, 6000, false));
        assertTrue(NativeOtaPolicy.shouldPrompt(22, 22, 5000, 1000, true));
        assertEquals(-1, NativeOtaPolicy.progressPercent(10, 0));
        assertEquals(0, NativeOtaPolicy.progressPercent(0, 100));
        assertEquals(50, NativeOtaPolicy.progressPercent(50, 100));
        assertEquals(100, NativeOtaPolicy.progressPercent(100, 100));
    }

    @Test public void permissaoEFalhaMantemAppAtual() {
        assertFalse(NativeOtaPolicy.installPermissionNeeded(22, false));
        assertTrue(NativeOtaPolicy.installPermissionNeeded(26, false));
        assertFalse(NativeOtaPolicy.installPermissionNeeded(36, true));
        for (String stage : new String[]{"sha", "archive", "install", "space", "download"})
            assertTrue(stage, NativeOtaPolicy.failureMessage(stage).contains("mantido"));
        assertTrue(NativeOtaPolicy.shaMatches(SHA, SHA.toUpperCase()));
        assertFalse(NativeOtaPolicy.shaMatches(SHA, SIG));
        assertFalse(NativeOtaPolicy.shaMatches("", SHA));
    }
}
