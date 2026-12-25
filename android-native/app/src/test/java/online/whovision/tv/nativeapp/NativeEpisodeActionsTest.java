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
        assertTrue(fallback.label.contains("+60s"));
        assertTrue(fallback.label.contains("manual"));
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
}
