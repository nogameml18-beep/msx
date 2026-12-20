package online.whovision.tv;

import org.junit.Test;
import static org.junit.Assert.*;

public class PlaybackPolicyTest {
    @Test public void retriesOnlyLiveAndStopsAfterThree() {
        assertEquals(0, PlaybackPolicy.retryDelay(false,0));
        assertEquals(1000, PlaybackPolicy.retryDelay(true,0));
        assertEquals(4000, PlaybackPolicy.retryDelay(true,2));
        assertEquals(0, PlaybackPolicy.retryDelay(true,3));
    }

    @Test public void seeksTenSecondsInsideTimeline() {
        assertEquals(0, PlaybackPolicy.seek(9000,60000,-1));
        assertEquals(21000, PlaybackPolicy.seek(11000,60000,1));
        assertEquals(60000, PlaybackPolicy.seek(58000,60000,1));
    }

    @Test public void rejectsInjectedOrMissingHeaders() {
        assertTrue(PlaybackPolicy.validHeader("WhoVision/1.0"));
        assertFalse(PlaybackPolicy.validHeader(null));
        assertFalse(PlaybackPolicy.validHeader("x\r\nCookie: secret"));
    }
}
