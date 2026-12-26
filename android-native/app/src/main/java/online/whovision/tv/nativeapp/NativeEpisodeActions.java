package online.whovision.tv.nativeapp;

import org.json.JSONObject;

/** Only real per-episode positions are exact markers; fallback is a disclosed manual seek. */
final class NativeEpisodeActions {
    private NativeEpisodeActions() {}
    static final int[] MANUAL_SECONDS={30,60,90,120};
    static int manualSeconds(int seconds){
        for(int candidate:MANUAL_SECONDS)if(candidate==seconds)return candidate;
        return 60;
    }
    static final class Opening {
        final long target;
        final boolean exact;
        final String label;
        Opening(long target,boolean exact,int seconds){
            this.target=target;this.exact=exact;
            this.label=exact?"Pular abertura":"Pular abertura · +"+seconds+"s manual";
        }
    }
    private static boolean episode(JSONObject item){
        return item!=null&&"episode".equals(item.optString("kind"));
    }
    /** Only explicit finite integer millisecond values, never ambiguous seconds, names or guesses. */
    private static long marker(JSONObject item,String field){
        Object raw=item.opt(field);
        if(!(raw instanceof Number))return -1;
        double value=((Number)raw).doubleValue();
        if(Double.isNaN(value)||Double.isInfinite(value)||value<0||value!=Math.floor(value)||value>Long.MAX_VALUE)return -1;
        return ((Number)raw).longValue();
    }
    static Opening opening(JSONObject item,long position,long duration,boolean seekable,int requestedSeconds){
        if(!episode(item)||!seekable||duration<=0||position<0||position>=duration)return null;
        long from=marker(item,"intro_start_ms"),to=marker(item,"intro_end_ms");
        // A real opening must be a nonempty interval within the first half
        // of the episode, leaving playable content after it.
        if(from>=0&&to>from&&to<=duration/2){
            return position>=from&&position<to?new Opening(to,true,0):null;
        }
        // No exact markers: never seek automatically. Offer a clearly
        // labelled, user-selected relative jump only near the beginning.
        int seconds=manualSeconds(requestedSeconds);
        long step=seconds*1000L;
        if(position>=Math.min(240000L,duration/4)||duration-position<=step+30000L)return null;
        return new Opening(position+step,false,seconds);
    }
    static boolean nextVisible(JSONObject item,boolean realNext,long position,long duration,boolean ended){
        if(!episode(item)||!realNext||duration<=0||position<0)return false;
        // Known remaining time, not a fabricated credits marker.
        long window=Math.min(90000L,Math.max(5000L,duration/10));
        window=Math.min(window,Math.max(1L,duration/4));
        return ended||position>=duration-window;
    }
}
