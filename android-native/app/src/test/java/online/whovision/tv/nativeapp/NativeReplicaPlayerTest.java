package online.whovision.tv.nativeapp;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;

import java.util.Arrays;
import java.util.List;
import java.util.TreeMap;

/** Frente C réplica: marca, episódio/categoria, temporadas, Hoje/Amanhã. */
public class NativeReplicaPlayerTest {
    private static JSONObject ep(int season, int episode) throws Exception {
        return new JSONObject().put("kind", "episode")
                .put("season", season).put("episode", episode)
                .put("name", "Capítulo " + episode);
    }

    @Test public void brandOnlyWhereTitleKeepsRoom() {
        assertTrue(NativeReplicaPlayer.showBrand(true, 960));
        assertTrue(NativeReplicaPlayer.showBrand(false, 800));
        assertFalse(NativeReplicaPlayer.showBrand(false, 600));
    }

    @Test public void headerSubtitleEpisodeAndCategoryWithoutDuplication() {
        assertEquals("T2:E5  ·  Séries",
                NativeReplicaPlayer.headerSubtitle("Nome", "Séries", 2, 5));
        assertEquals("Filmes",
                NativeReplicaPlayer.headerSubtitle("Nome", "Filmes", -1, -1));
        assertEquals("", NativeReplicaPlayer.headerSubtitle("Nome", "Nome", -1, -1));
        assertEquals("T1:E1",
                NativeReplicaPlayer.headerSubtitle("Nome", "", 1, 1));
        assertEquals("", NativeReplicaPlayer.headerSubtitle(null, null, -1, -1));
    }

    @Test public void seasonSelectorUsesOnlyRealSeasons() throws Exception {
        List<JSONObject> episodes = Arrays.asList(
                ep(2, 1), ep(1, 2), ep(1, 1), ep(2, 2));
        assertEquals(Arrays.asList(1, 2),
                NativeReplicaPlayer.seasonsOf(episodes));
        assertEquals(2, NativeReplicaPlayer.defaultSeason(episodes, ep(2, 2)));
        assertEquals(1, NativeReplicaPlayer.defaultSeason(episodes, ep(9, 9)));
        assertEquals(-1, NativeReplicaPlayer.defaultSeason(null, null));
        assertEquals(2, NativeReplicaPlayer.episodesOfSeason(episodes, 1).size());
        assertEquals(0, NativeReplicaPlayer.episodesOfSeason(episodes, 3).size());
        assertEquals(4, NativeReplicaPlayer.episodesOfSeason(episodes, -1).size());
        assertEquals("T2 · 2", NativeReplicaPlayer.seasonChipLabel(2, 2));
    }

    private static JSONObject program(String title, long start, long end)
            throws Exception {
        return new JSONObject().put("title", title)
                .put("start", start).put("end", end);
    }

    @Test public void programDaysTodayTomorrowFromRealDays() throws Exception {
        long now = 1_700_000_000L;
        JSONArray days = new JSONArray()
                .put(new JSONObject().put("offset", 0).put("programs",
                        new JSONArray()
                                .put(program("Terminado", now - 7200, now - 3600))
                                .put(program("Agora", now - 600, now + 600))))
                .put(new JSONObject().put("offset", 1).put("programs",
                        new JSONArray()
                                .put(program("Amanhã cedo", now + 90000, now + 93600))))
                .put(new JSONObject().put("offset", 3).put("programs",
                        new JSONArray()
                                .put(program("Depois", now + 3 * 86400, now + 3 * 86400 + 3600))));
        TreeMap<Integer, List<JSONObject>> byDay =
                NativeReplicaPlayer.programDays(days, null, now, 0);
        assertEquals(1, byDay.get(0).size());
        assertEquals("Agora", byDay.get(0).get(0).optString("title"));
        assertEquals(1, byDay.get(1).size());
        assertEquals(Arrays.asList(0, 1, 3),
                NativeReplicaPlayer.programDayTabs(byDay));
        assertTrue(NativeReplicaPlayer.isNow(byDay.get(0).get(0), now));
        assertFalse(NativeReplicaPlayer.isNow(byDay.get(1).get(0), now));
    }

    @Test public void programTabsAlwaysTodayTomorrowEvenWithoutData()
            throws Exception {
        TreeMap<Integer, List<JSONObject>> empty =
                NativeReplicaPlayer.programDays(null, new JSONArray(), 1000, 0);
        assertTrue(empty.isEmpty());
        assertEquals(Arrays.asList(0, 1),
                NativeReplicaPlayer.programDayTabs(empty));
        // Linhas planas sem título ou terminadas nunca viram grade.
        JSONArray flat = new JSONArray()
                .put(program("", 2000, 3000))
                .put(program("Velho", 10, 20));
        assertTrue(NativeReplicaPlayer.programDays(null, flat, 1000, 0).isEmpty());
    }
}
