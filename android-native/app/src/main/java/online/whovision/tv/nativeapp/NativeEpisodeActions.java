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
            this.label=exact?"Pular abertura":"Avançar "+seconds+"s";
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
        return opening(item,position,duration,seekable,requestedSeconds,false);
    }
    static Opening opening(JSONObject item,long position,long duration,boolean seekable,int requestedSeconds,boolean manualUsed){
        if(!episode(item)||!seekable||duration<=0||position<0||position>=duration)return null;
        long from=marker(item,"intro_start_ms"),to=marker(item,"intro_end_ms");
        // A real opening must be a nonempty interval within the first half
        // of the episode, leaving playable content after it.
        if(from>=0&&to>from&&to<=duration/2){
            return position>=from&&position<to?new Opening(to,true,0):null;
        }
        // No exact markers: this is merely an explicit relative seek, not
        // a detected opening. Offer it once in a short early window. The
        // caller remembers use across seeks and source variants.
        int seconds=manualSeconds(requestedSeconds);
        long step=seconds*1000L;
        if(manualUsed||position>=Math.min(90000L,duration/10)||duration-position<=step+30000L)return null;
        return new Opening(position+step,false,seconds);
    }
    static boolean nextVisible(JSONObject item,boolean realNext,long position,long duration,boolean ended){
        if(!episode(item)||!realNext)return false;
        // Media3 ending is evidence in its own right, even if the stream
        // never exposed a duration. Otherwise unknown timing stays hidden.
        if(ended)return true;
        if(duration<=0||position<0)return false;
        // Honor an actual millisecond credits/outro marker only when it
        // describes the final half of this episode. No guessed per-title
        // timecodes or server/provider calls to detect credits.
        long credits=marker(item,"credits_start_ms");
        if(credits<duration/2||credits>=duration)
            credits=marker(item,"outro_start_ms");
        if(credits>=duration/2&&credits<duration)return position>=credits;
        // No marker: a general near-end invitation, not a claim that
        // credits have started. Cap at three minutes and 10% for short
        // episodes, keeping the button out of the main part of a show.
        long window=Math.min(180000L,Math.max(1L,duration/10));
        return position>=duration-window;
    }
}
