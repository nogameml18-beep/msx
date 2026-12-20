package online.whovision.tv;

import static org.junit.Assert.*;
import org.junit.Test;

public class LiveOverlayPolicyTest {
    @Test public void validatesEpgWindowAndClampsProgress() {
        assertEquals(-1, LiveOverlayPolicy.progress(0, 100, 50));
        assertEquals(-1, LiveOverlayPolicy.progress(100, 100, 150));
        assertEquals(0, LiveOverlayPolicy.progress(100, 300, 50));
        assertEquals(50, LiveOverlayPolicy.progress(100, 300, 200));
        assertEquals(100, LiveOverlayPolicy.progress(100, 300, 350));
    }
    @Test public void limitsLabelsAndKeepsDiagnosticsFreeOfMediaUrls() {
        assertEquals("Programa Atual", LiveOverlayPolicy.label(" Programa\nAtual "));
        assertEquals(160, LiveOverlayPolicy.label("x".repeat(240)).length());
        assertEquals("Media3 · Reconectando", LiveOverlayPolicy.status(true, false, false, false));
        assertEquals("Media3 · Falha de reprodução", LiveOverlayPolicy.status(false, true, false, false));
    }
}
