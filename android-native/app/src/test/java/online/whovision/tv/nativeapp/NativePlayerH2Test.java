package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;

import java.util.Calendar;
import java.util.List;
import java.util.TimeZone;

import static org.junit.Assert.*;

/**
 * H2 player front (mobile + TV): clock capsule, playback speeds, seek
 * steps, in-player episode season/next resolution and related rows.
 * Pure holder helpers only — no Android, no invented metadata.
 */
public class NativePlayerH2Test {

    private static JSONObject json(String raw) throws Exception {
        return new JSONObject(raw);
    }

    private static NativeApi.Session session(String mode) throws Exception {
        StringBuilder token = new StringBuilder();
        for (int i = 0; i < 43; i++) token.append('A');
        JSONObject status = new JSONObject()
            .put("status", "active")
            .put("catalog_v3", true)
            .put("revision", "rev1")
            .put("catalog_mode", mode);
        return new NativeApi.Session(token.toString(), status);
    }

    @Test public void clockCapsuleFormatsTimeAndDatePtBr() {
        TimeZone zone = TimeZone.getTimeZone("America/Bahia");
        Calendar when = Calendar.getInstance(zone);
        when.set(2026, Calendar.DECEMBER, 24, 0, 31, 0);
        when.set(Calendar.MILLISECOND, 0);
        assertEquals("00:31", NativeLiveSession.clockTime(when.getTimeInMillis(), zone));
        String date = NativeLiveSession.clockDate(when.getTimeInMillis(), zone);
        assertTrue(date, date.contains("24"));
        assertTrue(date, date.toLowerCase().contains("dez"));
        assertFalse(date, date.contains("."));
    }

    @Test public void speedsAreTheSixOfferedSteps() {
        assertArrayEquals(new float[]{0.5f, 0.75f, 1f, 1.25f, 1.5f, 2f},
            NativeLiveSession.SPEEDS, 0.001f);
        assertEquals("0,5×", NativeLiveSession.speedLabel(0.5f));
        assertEquals("0,75×", NativeLiveSession.speedLabel(0.75f));
        assertEquals("1×", NativeLiveSession.speedLabel(1f));
        assertEquals("1,25×", NativeLiveSession.speedLabel(1.25f));
        assertEquals("1,5×", NativeLiveSession.speedLabel(1.5f));
        assertEquals("2×", NativeLiveSession.speedLabel(2f));
        assertEquals(1f, NativeLiveSession.nearestSpeed(1.1f), 0.001f);
        assertEquals(2f, NativeLiveSession.nearestSpeed(9f), 0.001f);
        assertEquals(0.5f, NativeLiveSession.nearestSpeed(0f), 0.001f);
    }

    @Test public void seekTapIsTenSecondsAndHoldAccelerates() {
        assertEquals(10000L, NativeLiveSession.seekStepMs(0));
        assertEquals(10000L, NativeLiveSession.seekStepMs(3));
        assertEquals(20000L, NativeLiveSession.seekStepMs(4));
        assertEquals(20000L, NativeLiveSession.seekStepMs(11));
        assertEquals(30000L, NativeLiveSession.seekStepMs(12));
        assertEquals(30000L, NativeLiveSession.seekStepMs(23));
        assertEquals(60000L, NativeLiveSession.seekStepMs(24));
        assertEquals(60000L, NativeLiveSession.seekStepMs(200));
    }

    @Test public void seekTargetClampsToRealDuration() {
        assertEquals(70000L, NativeLiveSession.seekTarget(60000, 10000, 3600000));
        assertEquals(0L, NativeLiveSession.seekTarget(5000, -10000, 3600000));
        assertEquals(3600000L, NativeLiveSession.seekTarget(3595000, 60000, 3600000));
        // Unknown duration: only the lower bound is known.
        assertEquals(70000L, NativeLiveSession.seekTarget(60000, 10000, 0));
        assertEquals(10000L, NativeLiveSession.doubleTapStepMs(1));
        assertEquals(30000L, NativeLiveSession.doubleTapStepMs(3));
        assertEquals(60000L, NativeLiveSession.doubleTapStepMs(99));
    }

    @Test public void seriesRefUsesSeriesIdOnXtreamAndSeqOnCatalog() throws Exception {
        JSONObject episode = json("{\"kind\":\"episode\",\"id\":\"91\","
            + "\"series_id\":\"8\",\"category\":\"2\",\"season\":\"1\",\"episode\":\"3\"}");
        JSONObject xtream = NativeLiveSession.seriesRef(session("xtream"), episode);
        assertNotNull(xtream);
        assertEquals("8", xtream.optString("id"));
        assertEquals("2", xtream.optString("category"));

        JSONObject catalogEpisode = json("{\"kind\":\"episode\",\"seq\":1234,"
            + "\"season\":\"2\",\"episode\":\"1\"}");
        JSONObject catalog = NativeLiveSession.seriesRef(session("m3u"), catalogEpisode);
        assertNotNull(catalog);
        assertEquals(1234, catalog.optInt("seq"));

        // No series identity / not an episode: no guessing, overlay hides.
        assertNull(NativeLiveSession.seriesRef(session("xtream"),
            json("{\"kind\":\"episode\",\"id\":\"91\"}")));
        assertNull(NativeLiveSession.seriesRef(session("m3u"),
            json("{\"kind\":\"movie\",\"seq\":7}")));
        assertNull(NativeLiveSession.seriesRef(null, episode));
    }

    @Test public void episodesSortFilterCurrentSeasonAndFindNext() throws Exception {
        JSONObject current = json("{\"kind\":\"episode\",\"id\":\"12\","
            + "\"series_id\":\"8\",\"category\":\"2\",\"season\":\"1\",\"episode\":\"2\","
            + "\"name\":\"Meio\"}");
        JSONArray rows = new JSONArray()
            .put(json("{\"kind\":\"episode\",\"id\":\"21\",\"series_id\":\"8\","
                + "\"season\":\"2\",\"episode\":\"1\",\"name\":\"Nova temporada\"}"))
            .put(json("{\"kind\":\"episode\",\"id\":\"13\",\"series_id\":\"8\","
                + "\"season\":\"1\",\"episode\":\"3\",\"name\":\"Seguinte\"}"))
            .put(json("{\"kind\":\"episode\",\"id\":\"11\",\"series_id\":\"8\","
                + "\"season\":\"1\",\"episode\":\"1\",\"name\":\"Começo\"}"))
            .put(json("{\"kind\":\"episode\",\"id\":\"12\",\"series_id\":\"8\","
                + "\"season\":\"1\",\"episode\":\"2\",\"name\":\"Meio\"}"))
            .put(json("{\"kind\":\"movie\",\"id\":\"99\",\"name\":\"Não é episódio\"}"));
        List<JSONObject> episodes = NativeLiveSession.sortedEpisodes(rows, current);
        assertEquals(4, episodes.size());
        assertEquals("11", episodes.get(0).optString("id"));
        // Category inherited from the playing item for authorization.
        assertEquals("2", episodes.get(0).optString("category"));

        List<JSONObject> season = NativeLiveSession
            .currentSeasonEpisodes(episodes, current);
        assertEquals(3, season.size());
        for (JSONObject episode : season)
            assertEquals(1, NativeLiveSession.seasonOf(episode));

        JSONObject next = NativeLiveSession.nextEpisode(episodes, current);
        assertNotNull(next);
        assertEquals("13", next.optString("id"));
        assertEquals("E3 · Seguinte", NativeLiveSession.episodeLabel(next));

        // Next crosses the season boundary, then ends at the series end.
        JSONObject lastOfSeason = season.get(2);
        JSONObject crossed = NativeLiveSession.nextEpisode(episodes, lastOfSeason);
        assertNotNull(crossed);
        assertEquals("21", crossed.optString("id"));
        assertNull(NativeLiveSession.nextEpisode(episodes, crossed));
        assertTrue(NativeLiveSession.sameEpisode(season.get(1), current));
        assertFalse(NativeLiveSession.sameEpisode(season.get(0), current));
    }

    @Test public void catalogEpisodeRowsBecomePlayableEpisodes() throws Exception {
        JSONObject current = json("{\"kind\":\"episode\",\"seq\":50,"
            + "\"season\":\"1\",\"episode\":\"1\",\"name\":\"Um\"}");
        JSONArray rows = new JSONArray()
            .put(json("{\"kind\":\"series\",\"seq\":50,\"id\":50,\"category\":\"3\","
                + "\"season\":\"1\",\"episode\":\"1\",\"name\":\"Um\"}"))
            .put(json("{\"kind\":\"series\",\"seq\":51,\"id\":51,\"category\":\"3\","
                + "\"season\":\"1\",\"episode\":\"2\",\"name\":\"Dois\"}"));
        List<JSONObject> episodes = NativeLiveSession.sortedEpisodes(rows, current);
        assertEquals(2, episodes.size());
        assertEquals("episode", episodes.get(1).optString("kind"));
        assertEquals(51, episodes.get(1).optInt("seq"));
        JSONObject next = NativeLiveSession.nextEpisode(episodes, current);
        assertNotNull(next);
        assertEquals(51, next.optInt("seq"));
        // Fetched payload itself is never mutated.
        assertEquals("series", rows.optJSONObject(1).optString("kind"));
    }

    @Test public void nextRejectsDuplicateForeignAndUnknownOrderRows() throws Exception {
        JSONObject current=json("{\"kind\":\"episode\",\"id\":\"12\",\"category\":\"2\",\"series_id\":\"8\",\"season\":1,\"episode\":2}");
        JSONObject duplicate=json("{\"kind\":\"episode\",\"id\":\"99\",\"series_id\":\"8\",\"season\":1,\"episode\":2}");
        JSONObject foreign=json("{\"kind\":\"episode\",\"id\":\"12\",\"series_id\":\"9\",\"season\":1,\"episode\":2}");
        JSONObject next=json("{\"kind\":\"episode\",\"id\":\"21\",\"series_id\":\"8\",\"season\":2,\"episode\":1}");
        List<JSONObject> rows=NativeLiveSession.sortedEpisodes(new JSONArray()
            .put(current).put(duplicate).put(current).put(foreign).put(next)
            .put(json("{\"kind\":\"episode\",\"id\":\"999\",\"series_id\":\"8\"}")),current);
        assertFalse(NativeLiveSession.sameEpisode(duplicate,current));
        assertFalse(NativeLiveSession.sameEpisode(foreign,current));
        assertEquals("21",NativeLiveSession.nextEpisode(rows,current).optString("id"));
        assertNull(NativeLiveSession.nextEpisode(rows,next));
    }

    @Test public void progressSnapshotOnlyContainsAuthorizedCanonicalIdentityAndSafeDisplayFields() throws Exception {
        JSONObject item=json("{\"kind\":\"episode\",\"seq\":42,\"name\":\"Episode fixture\",\"season\":2,\"episode\":4,\"token\":\"secret\",\"url\":\"https://provider.example/private\",\"thumb\":\"https://provider.example/secret?password=x\"}");
        JSONObject copy=NativeLiveSession.progressItem(session("m3u"),item);
        assertNotNull(copy);
        assertEquals(42,copy.getInt("seq"));
        assertEquals(4,copy.getInt("episode"));
        assertFalse(copy.has("token"));
        assertFalse(copy.has("url"));
        assertFalse(copy.has("thumb"));
        assertNull(NativeLiveSession.progressItem(session("m3u"),json("{\"kind\":\"episode\",\"name\":\"missing seq\"}")));
    }

    @Test public void relatedOnlyFromRealPayloadRows() throws Exception {
        // Current catalogue payload: no related field -> empty, no button.
        assertTrue(NativeLiveSession.relatedItems(
            json("{\"kind\":\"movie\",\"name\":\"Filme\"}")).isEmpty());
        assertTrue(NativeLiveSession.relatedItems(null).isEmpty());

        JSONObject item = json("{\"kind\":\"movie\",\"id\":\"1\",\"name\":\"Filme\","
            + "\"related\":["
            + "{\"kind\":\"movie\",\"id\":\"2\",\"name\":\"Outro filme\"},"
            + "{\"kind\":\"live\",\"id\":\"3\",\"name\":\"Canal\"},"
            + "{\"kind\":\"movie\",\"id\":\"4\",\"name\":\"\"},"
            + "{\"kind\":\"movie\",\"id\":\"1\",\"name\":\"Ele mesmo\"}]}");
        List<JSONObject> related = NativeLiveSession.relatedItems(item);
        assertEquals(1, related.size());
        assertEquals("Outro filme", related.get(0).optString("name"));
    }

    @Test public void holderSwapKeepsPlayerOnTheNewEpisode() throws Exception {
        JSONObject first = json("{\"kind\":\"episode\",\"id\":\"11\","
            + "\"series_id\":\"8\",\"season\":\"1\",\"episode\":\"1\",\"name\":\"Um\"}");
        JSONObject second = json("{\"kind\":\"episode\",\"id\":\"12\","
            + "\"series_id\":\"8\",\"season\":\"1\",\"episode\":\"2\",\"name\":\"Dois\"}");
        NativeLiveSession.install(new NativeApi(), session("xtream"),
            new JSONArray().put(first), 0, "principal");
        try {
            NativeLiveSession.Holder holder = NativeLiveSession.get();
            assertNotNull(holder);
            assertTrue(holder.isEpisode());
            assertSame(first, holder.item());
            assertTrue(holder.replaceCurrent(second));
            assertSame(second, holder.current());
            assertFalse(holder.replaceCurrent(null));
        } finally {
            NativeLiveSession.clear(NativeLiveSession.get());
        }
        assertNull(NativeLiveSession.get());
    }
}
