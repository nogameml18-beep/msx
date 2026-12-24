package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * In-process handoff for fullscreen playback (live guide/zapping/EPG and
 * VOD/live favourite + reload re-authorization, scoped to the profile).
 * The session token and channel list never travel in an Intent, are never
 * persisted, and are dropped when the player closes. Same process only:
 * if Android recreates the player alone, the holder is empty and the
 * player falls back to the single authorized stream from its Intent.
 */
final class NativeLiveSession {
    static final class Holder {
        final NativeApi api;
        final NativeApi.Session session;
        final JSONArray channels;
        final String profile;
        int index;
        Holder(NativeApi api, NativeApi.Session session, JSONArray channels, int index,
               String profile) {
            this.api = api; this.session = session;
            this.channels = channels; this.index = index;
            this.profile = profile == null || profile.isEmpty() ? "principal" : profile;
        }
        JSONObject current() {
            return channels == null ? null : channels.optJSONObject(index);
        }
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

    static Holder get() { return holder; }

    static void clear(Holder expected) {
        if (holder == expected) holder = null;
    }
}
