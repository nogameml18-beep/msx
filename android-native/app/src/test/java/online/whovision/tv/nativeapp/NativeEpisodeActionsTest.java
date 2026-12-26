package online.whovision.tv.nativeapp;

import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;

/** Pure timing policy: never invent marker data or advance automatically. */
public class NativeEpisodeActionsTest {
    private final long duration=24*60_000L;
    private JSONObject episode() throws Exception {
        return new JSONObject("{\"kind\":\"episode\",\"seq\":42}");
    }

    @Test public void exactMarkerSkipsOnlyWhenWithinEpisodeOpening() throws Exception {
        JSONObject item=episode().put("intro_start_ms",20000L).put("intro_end_ms",95000L);
        assertNull(NativeEpisodeActions.opening(item,10000,duration,true,60));
        NativeEpisodeActions.Opening target=NativeEpisodeActions.opening(item,30000,duration,true,60);
        assertNotNull(target);
        assertTrue(target.exact);
        assertEquals(95000,target.target);
        assertEquals("Pular abertura",target.label);
        assertNull(NativeEpisodeActions.opening(item,95000,duration,true,60));
    }

    @Test public void missingOrMalformedMarkersNeverClaimAnExactBoundary() throws Exception {
        JSONObject item=episode();
        NativeEpisodeActions.Opening fallback=NativeEpisodeActions.opening(item,15000,duration,true,60);
        assertNotNull(fallback);
        assertFalse(fallback.exact);
        assertEquals(75000,fallback.target);
        assertEquals("Avançar 60s",fallback.label);
        assertFalse(fallback.label.contains("abertura"));
        item.put("intro_start_ms",80000).put("intro_end_ms",20000);
        assertFalse(NativeEpisodeActions.opening(item,15000,duration,true,90).exact);
        item.put("intro_start_ms","0").put("intro_end_ms","70000");
        assertFalse(NativeEpisodeActions.opening(item,15000,duration,true,90).exact);
        assertNull(NativeEpisodeActions.opening(item,10*60000,duration,true,60));
        assertNull(NativeEpisodeActions.opening(item,0,0,true,60));
        assertNull(NativeEpisodeActions.opening(item,0,duration,false,60));
    }

    @Test public void manualSkipNeverRunsIntoEndAndNeverAppearsForMovies() throws Exception {
        JSONObject item=episode();
        assertNull(NativeEpisodeActions.opening(item,0,50000,true,60));
        assertNull(NativeEpisodeActions.opening(item,10000,80000,true,60));
        assertNull(NativeEpisodeActions.opening(item.put("kind","movie"),10000,duration,true,60));
        assertEquals(60,NativeEpisodeActions.manualSeconds(333));
        assertEquals(90,NativeEpisodeActions.manualSeconds(90));
    }

    @Test public void nextPromptIsNearEndOnlyAndRequiresKnownDuration() throws Exception {
        assertFalse(NativeEpisodeActions.nextVisible(episode(),true,40000,duration,false));
        assertTrue(NativeEpisodeActions.nextVisible(episode(),true,duration-30000,duration,false));
        assertTrue(NativeEpisodeActions.nextVisible(episode(),true,duration,duration,true));
        assertFalse(NativeEpisodeActions.nextVisible(episode(),false,duration,duration,true));
        assertFalse(NativeEpisodeActions.nextVisible(episode(),true,30,0,false));
        assertFalse(NativeEpisodeActions.nextVisible(episode().put("kind","movie"),true,duration,duration,true));
    }

    @Test public void unknownOpeningIsManualOnceAndEarlyOnly() throws Exception {
        long observedDuration=36*60_000L+16_000;
        JSONObject item=episode();
        NativeEpisodeActions.Opening advance=NativeEpisodeActions.opening(item,67_000,observedDuration,true,60,false);
        assertNotNull(advance);assertFalse(advance.exact);
        assertEquals(127_000,advance.target);
        assertEquals("Avançar 60s",advance.label);
        // Once used, the invitation stays hidden even if the viewer rewinds.
        assertNull(NativeEpisodeActions.opening(item,67_000,observedDuration,true,60,true));
        assertNull(NativeEpisodeActions.opening(item,0,observedDuration,true,60,true));
        assertNull(NativeEpisodeActions.opening(item,90_000,observedDuration,true,60,false));
        // Only a real supplied interval can display the exact opening text,
        // including after a prior manual jump. A different episode starts
        // with its own fresh manual-used flag (Activity resets on switch).
        JSONObject exact=episode().put("intro_start_ms",20_000L).put("intro_end_ms",95_000L);
        assertTrue(NativeEpisodeActions.opening(exact,50_000,observedDuration,true,60,true).exact);
        assertNotNull(NativeEpisodeActions.opening(episode(),20_000,observedDuration,true,60,false));
    }

    @Test public void threeMinuteNearEndInvitationMatchesPhysicalObservation() throws Exception {
        long observedDuration=36*60_000L+16_000;
        long observedPosition=34*60_000L+7_000;
        assertTrue(NativeEpisodeActions.nextVisible(episode(),true,observedPosition,observedDuration,false));
        assertFalse(NativeEpisodeActions.nextVisible(episode(),true,observedDuration-180_001,observedDuration,false));
        assertTrue(NativeEpisodeActions.nextVisible(episode(),true,observedDuration-180_000,observedDuration,false));
        // No logical next episode means no invitation at any time.
        assertFalse(NativeEpisodeActions.nextVisible(episode(),false,observedPosition,observedDuration,false));
        assertFalse(NativeEpisodeActions.nextVisible(episode(),false,observedDuration,observedDuration,true));
        // Short episodes use their own proportional window.
        assertFalse(NativeEpisodeActions.nextVisible(episode(),true,107_999,120_000,false));
        assertTrue(NativeEpisodeActions.nextVisible(episode(),true,108_000,120_000,false));
        // Unknown duration cannot pretend to locate credits, but an actual
        // Media3 ENDED state can invite the real successor.
        assertFalse(NativeEpisodeActions.nextVisible(episode(),true,30_000,-9223372036854775807L,false));
        assertTrue(NativeEpisodeActions.nextVisible(episode(),true,30_000,-9223372036854775807L,true));
    }

    @Test public void realCreditsMarkerTakesPrecedenceOverRelativeWindow() throws Exception {
        long d=36*60_000L+16_000;
        JSONObject item=episode().put("credits_start_ms",32*60_000L);
        assertFalse(NativeEpisodeActions.nextVisible(item,true,32*60_000L-1,d,false));
        assertTrue(NativeEpisodeActions.nextVisible(item,true,32*60_000L,d,false));
        item.put("credits_start_ms",d-10_000);
        assertFalse(NativeEpisodeActions.nextVisible(item,true,d-30_000,d,false));
        assertTrue(NativeEpisodeActions.nextVisible(item,true,d-10_000,d,false));
        // Invalid/ambiguous markers fall back to the generic end window.
        item.put("credits_start_ms","1900000").put("outro_start_ms",5000);
        assertFalse(NativeEpisodeActions.nextVisible(item,true,d-180_001,d,false));
        assertTrue(NativeEpisodeActions.nextVisible(item,true,d-180_000,d,false));
    }
}
