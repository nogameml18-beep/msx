package online.whovision.tv;

import org.junit.Test;
import static org.junit.Assert.*;

public class NativeVodRecoveryTest {
    @Test public void limitsBufferWithAnExplicitByteBudgetAndNoLowRamBackBuffer() {
        NativeVodRecovery.Buffer low = NativeVodRecovery.buffer(true, false);
        NativeVodRecovery.Buffer normal = NativeVodRecovery.buffer(false, false);
        NativeVodRecovery.Buffer live = NativeVodRecovery.buffer(true, true);
        assertTrue(low.max < normal.max);
        assertTrue(low.bytes < normal.bytes);
        assertEquals(0, low.back);
        assertEquals(0, live.back);
        assertTrue(low.play <= low.rebuffer && low.rebuffer <= low.min && low.min <= low.max);
    }

    @Test public void neverLoopsTheSameFixedSourceAndDoesNotDowngradeHd() {
        NativeVodRecovery fixed = new NativeVodRecovery();
        assertEquals(NativeVodRecovery.NONE, fixed.next(NativeVodRecovery.STALL, false, false));
        assertEquals(NativeVodRecovery.RESTART, fixed.next(NativeVodRecovery.DECODER, true, false));
        assertEquals(NativeVodRecovery.NONE, fixed.next(NativeVodRecovery.DECODER, true, false));
    }

    @Test public void triesAnAvailableLowerTrackFirstAndPersistsTheAttemptBudget() {
        NativeVodRecovery policy = new NativeVodRecovery();
        assertEquals(NativeVodRecovery.LOWER, policy.next(NativeVodRecovery.STALL, true, true));
        policy = new NativeVodRecovery(policy.lowered(), policy.restarted());
        assertEquals(NativeVodRecovery.RESTART, policy.next(NativeVodRecovery.DECODER, false, true));
        assertEquals(NativeVodRecovery.NONE, policy.next(NativeVodRecovery.DECODER, false, true));
    }

    @Test public void rejectsIsolatedOrSlowDropBurstsAndAvoidsFalseTitleCompletion() {
        NativeVodRecovery policy = new NativeVodRecovery();
        assertFalse(policy.severeDrops(60, 6500, 10000));
        assertFalse(policy.severeDrops(50, 1500, 12000));
        assertTrue(policy.severeDrops(50, 1500, 14000));
        policy.clearDropWindow();
        assertFalse(policy.severeDrops(50, 1500, 15000));
        assertEquals(120_000, NativeVodRecovery.resumePosition(120_000, 250_000));
        assertEquals(249_999, NativeVodRecovery.resumePosition(250_000, 250_000));
        assertEquals(0, NativeVodRecovery.resumePosition(-2, -1));
        assertTrue(NativeVodRecovery.exceedsFullHd(3824, 1584));
    }

    @Test public void printsOnlyKnownTechnicalValuesNeverProviderStrings() {
        String result = PlayerDiagnosticPolicy.nativeReport(415, 2500, 3824, 1584,
            "video/hevc", "c2.android.hevc.decoder", true, 50, 1, 0);
        assertTrue(result.contains("HEVC"));
        assertTrue(result.contains("HDR"));
        assertTrue(result.contains("c2.android.hevc.decoder"));
        assertTrue(result.contains("Descartados: 50"));
        result = PlayerDiagnosticPolicy.nativeReport(-1, 0, 0, 0, "https://example.invalid/token",
            "OMX.vendor.secret://password", false, 0, 0, 4003);
        assertFalse(result.contains("secret"));
        assertFalse(result.contains("password"));
        assertFalse(result.contains("token"));
    }
}
