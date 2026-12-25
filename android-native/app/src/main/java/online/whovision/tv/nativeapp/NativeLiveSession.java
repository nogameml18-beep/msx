package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

/**
 * In-process handoff for fullscreen playback (live guide/zapping/EPG and
 * VOD/live favourite + reload re-authorization, scoped to the profile).
 * The session token and channel list never travel in an Intent, are never
 * persisted, and are dropped when the player closes. Same process only:
 * if Android recreates the player alone, the holder is empty and the
 * player falls back to the single authorized stream from its Intent.
 *
 * H2 player front: this holder is also the player's only bridge back to
 * the catalogue data it was opened with. For VOD the catalogue installs a
 * single-item list (the movie/episode itself), so {@link Holder#current()}
 * is the playing item and {@code api.episodes(session, seriesRef)} /
 * {@code api.authorize(session, episode)} are reachable without leaving
 * the player. The pure H2 helpers (clock capsule, playback speeds, seek
 * steps, episode season/next resolution, related rows) live here so they
 * stay unit-testable without Android; nothing here invents metadata —
 * every row comes from the list payload itself.
 */
final class NativeLiveSession {
    static final class Holder {
        final NativeApi api;
        final NativeApi.Session session;
        JSONArray channels;
        JSONArray categories=new JSONArray();String category="",catKey="",categoryName="Todos";
        final String profile;
        int index;
        volatile boolean revoked;
        Holder(NativeApi api, NativeApi.Session session, JSONArray channels, int index,
               String profile) {
            this.api = api; this.session = session;
            this.channels = channels; this.index = index;
            this.profile = profile == null || profile.isEmpty() ? "principal" : profile;
        }
        JSONObject current() {
            return channels == null ? null : channels.optJSONObject(index);
        }
        /** Playing item (VOD single-item list, or current live channel). */
        JSONObject item() { return current(); }
        boolean isEpisode() {
            JSONObject item = current();
            return item != null && "episode".equals(item.optString("kind"));
        }
        /**
         * Swap the playing item in place (episode/related switch inside
         * the player) so favourite/reload/episodes keep acting on what is
         * actually on screen. Returns false when there is no slot to swap.
         */
        boolean replaceCurrent(JSONObject item) {
            if (item == null || channels == null
                    || index < 0 || index >= channels.length()) return false;
            try {
                channels.put(index, item);
                return channels.optJSONObject(index) == item;
            } catch (Exception invalid) {
                return false;
            }
        }
        /** Real related rows carried by the playing item payload, if any. */
        List<JSONObject> related() { return relatedItems(current()); }
    }

    private static volatile Holder holder;

    private NativeLiveSession() {}

    static void install(NativeApi api, NativeApi.Session session,
                        JSONArray channels, int index) {
        install(api, session, channels, index, "principal");
    }

    static void install(NativeApi api, NativeApi.Session session,
                        JSONArray channels, int index, String profile) {
        holder = (api == null || session == null || channels == null
                || channels.length() == 0) ? null
            : new Holder(api, session, channels,
                Math.max(0, Math.min(index, channels.length() - 1)), profile);
    }

    static void install(NativeApi api, NativeApi.Session session, JSONArray channels,int index,String profile,JSONArray categories,String category,String catKey,String name){
        install(api,session,channels,index,profile);
        Holder h=holder;if(h!=null){h.categories=categories==null?new JSONArray():categories;h.category=category==null?"":category;h.catKey=catKey==null?"":catKey;h.categoryName=name==null?"Todos":name;}
    }
    static Holder get() { return holder; }
    static void revoke(NativeApi.Session session){Holder h=holder;if(h!=null&&h.session==session)h.revoked=true;}

    static void clear(Holder expected) {
        if (holder == expected) holder = null;
    }

    // ---- H2: relógio + data da cápsula do OSD (pt-BR) ----
    static String clockTime(long millis) {
        return clockTime(millis, TimeZone.getDefault());
    }
    static String clockTime(long millis, TimeZone zone) {
        SimpleDateFormat format = new SimpleDateFormat("HH:mm", Locale.forLanguageTag("pt-BR"));
        format.setTimeZone(zone);
        return format.format(new Date(millis));
    }
    static String clockDate(long millis) {
        return clockDate(millis, TimeZone.getDefault());
    }
    static String clockDate(long millis, TimeZone zone) {
        SimpleDateFormat format = new SimpleDateFormat("EEE, d MMM",
            Locale.forLanguageTag("pt-BR"));
        format.setTimeZone(zone);
        // "qua., 24 dez." -> "qua, 24 dez" (compact capsule, no stray dots)
        return format.format(new Date(millis)).replace(".", "");
    }

    // ---- H2: velocidades de reprodução (VOD) ----
    static final float[] SPEEDS = {0.5f, 0.75f, 1f, 1.25f, 1.5f, 2f};

    static String speedLabel(float speed) {
        if (speed == Math.round(speed)) return Math.round(speed) + "×";
        String text = String.format(Locale.ROOT, "%.2f", speed);
        while (text.endsWith("0")) text = text.substring(0, text.length() - 1);
        return text.replace('.', ',') + "×";
    }
    /** Snap an arbitrary/restored speed to the nearest offered step. */
    static float nearestSpeed(float speed) {
        float best = 1f;
        for (float option : SPEEDS)
            if (Math.abs(option - speed) < Math.abs(best - speed)) best = option;
        return best;
    }

    // ---- H2: seek -/+ com aceleração ao segurar (D-pad/tecla mídia) ----
    /**
     * One seek step for a key event with {@code repeats} auto-repeats:
     * a tap is 10s; holding the key grows the step (20s, 30s, then 60s)
     * so crossing a film does not need dozens of presses. The player
     * throttles how often a step is applied while held.
     */
    static long seekStepMs(int repeats) {
        if (repeats <= 3) return 10000L;
        if (repeats <= 11) return 20000L;
        if (repeats <= 23) return 30000L;
        return 60000L;
    }
    /** Target position for a relative seek, clamped to the real duration. */
    static long seekTarget(long positionMs, long deltaMs, long durationMs) {
        long target = Math.max(0L, positionMs + deltaMs);
        if (durationMs > 0) target = Math.min(target, durationMs);
        return target;
    }
    /** Double-tap accumulation: consecutive same-side taps stack 10s each. */
    static long doubleTapStepMs(int consecutiveTaps) {
        return 10000L * Math.max(1, Math.min(consecutiveTaps, 6));
    }

    // ---- H2: episódios da temporada atual sem sair do player ----
    static int seasonOf(JSONObject item) {
        if (item == null) return -1;
        int season = item.optInt("season", item.optInt("season_number", -1));
        if (season >= 0) return season;
        try {
            return Integer.parseInt(item.optString("season",
                item.optString("season_number", "")).trim());
        } catch (NumberFormatException missing) {
            return -1;
        }
    }
    static int episodeOf(JSONObject item) {
        if (item == null) return -1;
        int episode = item.optInt("episode", item.optInt("episode_num", -1));
        if (episode >= 0) return episode;
        try {
            return Integer.parseInt(item.optString("episode",
                item.optString("episode_num", "")).trim());
        } catch (NumberFormatException missing) {
            return -1;
        }
    }
    /**
     * Reference {@code api.episodes()} needs to list the playing series:
     * Xtream resolves by series id (+category), the M3U catalogue anchors
     * on any episode row's seq and returns the whole series. Returns null
     * when the playing item carries neither (overlay then stays hidden
     * instead of guessing).
     */
    static JSONObject seriesRef(NativeApi.Session session, JSONObject item) {
        if (session == null || item == null
                || !"episode".equals(item.optString("kind"))) return null;
        if ("xtream".equals(session.mode)) {
            String seriesId = item.optString("series_id").trim();
            if (seriesId.isEmpty()) return null;
            return NativeApi.json("kind", "series",
                "category", item.optString("category"), "id", seriesId);
        }
        int seq = item.optInt("seq", -1);
        if (seq < 0) {
            try { seq = Integer.parseInt(item.optString("id", "").trim()); }
            catch (NumberFormatException missing) { return null; }
        }
        return NativeApi.json("kind", "series", "seq", seq);
    }
    /**
     * Normalize one fetched episode row into a playable item, mirroring
     * the catalogue: M3U rows arrive as kind=series with a playback seq,
     * Xtream rows as kind=episode that may lack category/series_id.
     * Returns a copy; the fetched payload is never mutated.
     */
    static JSONObject playableEpisode(JSONObject row, JSONObject current) {
        if (row == null) return null;
        try {
            JSONObject item = new JSONObject(row.toString());
            if (item.has("seq") && "series".equals(item.optString("kind")))
                item.put("kind", "episode");
            if (!"episode".equals(item.optString("kind"))) return null;
            if (current != null) {
                if (item.optString("series_id").trim().isEmpty()
                        && !current.optString("series_id").trim().isEmpty())
                    item.put("series_id", current.optString("series_id"));
                if (item.optString("category").trim().isEmpty()
                        && !current.optString("category").trim().isEmpty())
                    item.put("category", current.optString("category"));
            }
            return item;
        } catch (Exception invalid) {
            return null;
        }
    }
    /** True when a fetched row is the episode currently playing. */
    static boolean sameEpisode(JSONObject row, JSONObject current) {
        if (row == null || current == null) return false;
        for (String key : new String[]{"seq", "id"}) {
            String a = String.valueOf(row.opt(key)).trim();
            String b = String.valueOf(current.opt(key)).trim();
            if (!a.isEmpty() && !"null".equals(a) && a.equals(b)) return true;
        }
        int season = seasonOf(row), episode = episodeOf(row);
        return season >= 0 && episode >= 0
            && season == seasonOf(current) && episode == episodeOf(current);
    }
    /** All playable episodes from an episodes payload, season/episode order. */
    static List<JSONObject> sortedEpisodes(JSONArray rows, JSONObject current) {
        List<JSONObject> episodes = new ArrayList<>();
        if (rows != null) {
            for (int i = 0; i < rows.length(); i++) {
                JSONObject item = playableEpisode(rows.optJSONObject(i), current);
                if (item != null) episodes.add(item);
            }
        }
        Collections.sort(episodes, (a, b) -> {
            int seasonA = seasonOf(a), seasonB = seasonOf(b);
            if (seasonA != seasonB)
                return Integer.compare(seasonA < 0 ? Integer.MAX_VALUE : seasonA,
                    seasonB < 0 ? Integer.MAX_VALUE : seasonB);
            int episodeA = episodeOf(a), episodeB = episodeOf(b);
            return Integer.compare(episodeA < 0 ? Integer.MAX_VALUE : episodeA,
                episodeB < 0 ? Integer.MAX_VALUE : episodeB);
        });
        return episodes;
    }
    /**
     * Episodes of the season currently playing (the overlay scope). When
     * the playing season is unknown, every fetched episode is returned
     * rather than hiding real rows behind a guess.
     */
    static List<JSONObject> currentSeasonEpisodes(List<JSONObject> episodes,
                                                  JSONObject current) {
        List<JSONObject> season = new ArrayList<>();
        if (episodes == null) return season;
        int playing = seasonOf(current);
        if (playing < 0) {
            for (JSONObject episode : episodes)
                if (sameEpisode(episode, current)) { playing = seasonOf(episode); break; }
        }
        for (JSONObject episode : episodes)
            if (playing < 0 || seasonOf(episode) == playing) season.add(episode);
        return season;
    }
    /**
     * Next episode after the playing one in the full fetched order
     * (crosses into the next season when the current one ends), or null
     * at the end of the series / when the playing row is not in the list.
     */
    static JSONObject nextEpisode(List<JSONObject> episodes, JSONObject current) {
        if (episodes == null || current == null) return null;
        for (int i = 0; i < episodes.size(); i++)
            if (sameEpisode(episodes.get(i), current))
                return i + 1 < episodes.size() ? episodes.get(i + 1) : null;
        return null;
    }
    static String episodeLabel(JSONObject item) {
        if (item == null) return "Episódio";
        int episode = episodeOf(item);
        String name = item.optString("name", item.optString("title", "")).trim();
        if (name.isEmpty()) name = "Episódio";
        return episode >= 0 ? "E" + episode + " · " + name : name;
    }

    // ---- H2: relacionados, somente dado real do payload ----
    /**
     * Related titles only when the playing item's own payload carries
     * them (related/recommendations/similar rows with a real name and a
     * playable kind). The current catalogue payload has no such field, so
     * this is empty in practice and the player omits the button entirely
     * instead of inventing recommendations.
     */
    static List<JSONObject> relatedItems(JSONObject item) {
        List<JSONObject> related = new ArrayList<>();
        if (item == null) return related;
        for (String key : new String[]{"related", "recommendations", "similar"}) {
            JSONArray rows = item.optJSONArray(key);
            if (rows == null) continue;
            for (int i = 0; i < rows.length() && related.size() < 20; i++) {
                JSONObject row = rows.optJSONObject(i);
                if (row == null) continue;
                String kind = row.optString("kind");
                if (!"movie".equals(kind) && !"episode".equals(kind)) continue;
                if (row.optString("name", row.optString("title", "")).trim().isEmpty())
                    continue;
                if (sameEpisode(row, item)) continue;
                related.add(row);
            }
            if (!related.isEmpty()) break;
        }
        return related;
    }
}
