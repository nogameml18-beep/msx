package online.whovision.tv;

import org.junit.Test;
import static org.junit.Assert.*;

public class NativePlaybackCheckpointTest {
    private static final String KEY = "09acd842c9074a4ab77a42a38d96035c";

    @Test public void admitsOnlyAnOpaque32CharacterLowerHexSession() {
        assertTrue(NativePlaybackCheckpoint.validSession(KEY));
        assertFalse(NativePlaybackCheckpoint.validSession(KEY.toUpperCase(java.util.Locale.ROOT)));
        assertFalse(NativePlaybackCheckpoint.validSession(null));
        assertFalse(NativePlaybackCheckpoint.validSession("09acd842"));
        assertFalse(NativePlaybackCheckpoint.validSession(KEY + "\n"));
        assertFalse(NativePlaybackCheckpoint.validSession("https://private.example/movie"));
    }

    @Test public void allowsValidPeriodicAndImmediatePauseWithoutDuplicates() {
        NativePlaybackCheckpoint policy = new NativePlaybackCheckpoint();
        assertTrue(policy.record(15000, 14990, 300000, false));
        assertFalse(policy.record(20000, 20000, 300000, false));
        assertTrue(policy.record(20000, 20000, 300000, true));
        assertFalse(policy.record(20001, 20000, 300000, true));
        assertFalse(policy.record(31000, 31000, 300000, false));
        assertTrue(policy.record(35000, 35000, 300000, false));
        assertTrue(policy.record(35200, 7000, 300000, true)); // deliberate seek backward
    }

    @Test public void invalidTimelinesAreNotPersistedAndFinalStateUsesExistingClose() {
        NativePlaybackCheckpoint policy = new NativePlaybackCheckpoint();
        assertFalse(policy.record(15000, 0, 120000, true));
        assertFalse(policy.record(15000, 10000, -1, true));
        assertFalse(policy.record(15000, 120001, 120000, true));
        assertFalse(policy.record(15000, 120000, 120000, true));
        assertTrue(policy.record(15000, 10000, 120000, false));
        assertEquals("{\"checkpoint\":{\"sessionId\":\"" + KEY +
            "\",\"positionMs\":10000,\"durationMs\":120000,\"ended\":false}}",
            NativePlaybackCheckpoint.message(KEY, 10000, 120000));
        assertNull(NativePlaybackCheckpoint.message("https://private.example/secret", 10000, 120000));
    }
}
