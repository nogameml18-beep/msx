package online.whovision.tv;

import org.junit.Test;
import static org.junit.Assert.*;

public class PlayerDiagnosticPolicyTest {
    @Test public void formatsMeasuredPlayback() {
        String text = PlayerDiagnosticPolicy.report(500, 1200, 1920, 1080, "application/x-mpegURL", 0);
        assertTrue(text.contains("HLS"));
        assertTrue(text.contains("500 ms"));
        assertTrue(text.contains("1200 ms"));
        assertTrue(text.contains("1920 × 1080"));
    }

    @Test public void unavailableOrUntrustedValuesDoNotLeak() {
        String text = PlayerDiagnosticPolicy.report(-1, -1, 0, 0, "https://invalid/?token=secret", 4003);
        assertTrue(text.contains("Não disponível"));
        assertTrue(text.contains("Buffer: 0 ms"));
        assertTrue(text.contains("4003"));
        assertFalse(text.contains("secret"));
    }
}
