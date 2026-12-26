package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
import java.util.HashSet;
import java.util.Set;

/** Identity granted by the revision-bound server, never guessed from a title. */
final class NativeVodGroups {
    private static final String MARK="_wv_grouped";
    private NativeVodGroups(){}
    private static boolean hex(String value){return value!=null&&value.matches("[0-9a-f]{64}");}
    static boolean supported(JSONObject payload){return payload!=null&&Boolean.TRUE.equals(payload.opt("vod_groups"));}
    private static String id(JSONObject row,String key){
        Object value=row.opt(key);
        if(value==null||value==JSONObject.NULL)return "";
        return String.valueOf(value).trim();
    }
    private static boolean rawNumber(String raw){return raw.matches("[0-9]{1,18}")&&!raw.matches("0+");}
    static String rawIdentity(JSONObject row){
        if(row==null)return "";
        String kind=id(row,"kind"),seq=id(row,"seq"),category=id(row,"category"),ident=id(row,"id");
        if(rawNumber(seq))return NativeArtwork.identity("raw",kind,"m3u",seq);
        // Category, series ID and kind are part of the actual raw locator.
        if(!category.isEmpty()&&!ident.isEmpty())return NativeArtwork.identity("raw",kind,"xtream",category,ident,id(row,"series_id"));
        return "";
    }
    static boolean validGroupFields(JSONObject row){
        if(row==null||!hex(id(row,"work_key")))return false;
        String kind=id(row,"kind");
        if(!kind.matches("movie|series|episode"))return false;
        boolean m3u=rawNumber(id(row,"seq"));
        if(!m3u&&(!rawNumber(id(row,"category"))||!rawNumber(id(row,"id"))))return false;
        if("episode".equals(kind)){
            if(!hex(id(row,"episode_key")))return false;
            if(!m3u&&!rawNumber(id(row,"series_id")))return false;
        }
        return true;
    }
    static boolean grouped(JSONObject row){return row!=null&&Boolean.TRUE.equals(row.opt(MARK))&&validGroupFields(row);}
    /** Only a confirmed grouped response may carry canonical display keys. */
    static JSONObject confirm(JSONObject payload){
        if(payload==null)return new JSONObject();
        boolean enabled=supported(payload);
        for(String field:new String[]{"items","episodes"}){
            JSONArray a=payload.optJSONArray(field);if(a==null)continue;
            for(int i=0;i<a.length();i++){
                JSONObject row=a.optJSONObject(i);if(row==null)continue;
                row.remove(MARK);
                if(enabled&&validGroupFields(row)){
                    try{row.put(MARK,true);}catch(Exception ignored){}
                }else for(String key:new String[]{"work_key","episode_key","variants_count","variant_quality","variant_audio","variant_subtitles","alignment"})row.remove(key);
            }
        }
        return payload;
    }
    static String presentationIdentity(JSONObject row){
        if(grouped(row)){
            String kind=id(row,"kind");
            return NativeArtwork.identity("group",kind,"episode".equals(kind)?id(row,"episode_key"):id(row,"work_key"));
        }
        return rawIdentity(row);
    }
    /** Artwork/title decoration across variants only with a verified work.
     * Raw references remain distinct for playback and cloud mutations. */
    static boolean sameWork(JSONObject a,JSONObject b){
        if(a==null||b==null)return false;
        String ak=id(a,"kind"),bk=id(b,"kind");
        if(grouped(a)&&grouped(b)){
            if(ak.equals(bk))return presentationIdentity(a).equals(presentationIdentity(b));
            if("episode".equals(ak)&&"series".equals(bk)||"series".equals(ak)&&"episode".equals(bk))
                return id(a,"work_key").equals(id(b,"work_key"));
            return false;
        }
        String x=rawIdentity(a),y=rawIdentity(b);
        if(!x.isEmpty()&&x.equals(y))return true;
        // Legacy episode decoration: exact raw series relationship only.
        if("series".equals(ak)&&"episode".equals(bk))return sameWork(b,a);
        if("episode".equals(ak)&&"series".equals(bk)){
            String seq=id(a,"seq");
            if(rawNumber(seq))return seq.equals(id(b,"seq"));
            return !id(a,"series_id").isEmpty()&&id(a,"series_id").equals(id(b,"id"))
                &&id(a,"category").equals(id(b,"category"));
        }
        return false;
    }
    static int variants(JSONObject row){
        if(!grouped(row))return 0;
        Object raw=row.opt("variants_count");
        if(!(raw instanceof Number))return 0;
        double n=((Number)raw).doubleValue();
        return n>=1&&n<=Integer.MAX_VALUE&&n==Math.floor(n)?(int)n:0;
    }
    static String countLabel(JSONObject row){int n=variants(row);return n>1?n+" versões":"";}
    static String variantLabel(JSONObject row){
        if(!grouped(row))return "";
        StringBuilder out=new StringBuilder();
        String q=id(row,"variant_quality"),audio=id(row,"variant_audio"),sub=id(row,"variant_subtitles");
        if(q.matches("SD|HD|Full HD|4K"))append(out,q);
        if("dublado".equals(audio))append(out,"Dublado");
        else if("dual".equals(audio))append(out,"Áudio dual");
        else if("original".equals(audio))append(out,"Original");
        if("legendado".equals(sub))append(out,"Legendado");
        String count=countLabel(row);if(!count.isEmpty())append(out,count);
        return out.toString();
    }
    private static void append(StringBuilder out,String label){if(out.length()>0)out.append(" · ");out.append(label);}
    /** Defensive visual dedup only after confirmed group identity; legacy
     * rows pass untouched and displayed counts remain server values. */
    static JSONArray distinctGroups(JSONArray rows){
        JSONArray out=new JSONArray();Set<String> seen=new HashSet<>();
        if(rows==null)return out;
        for(int i=0;i<rows.length();i++){JSONObject row=rows.optJSONObject(i);if(row==null)continue;
            if(!grouped(row)||seen.add(presentationIdentity(row)))out.put(row);}
        return out;
    }
    /** Resume display only: exact raw duplicates and proven work/episode
     * identities may collapse, but no guessed title equality or cloud write. */
    static JSONArray distinctResume(JSONArray rows){
        JSONArray result=new JSONArray();if(rows==null)return result;
        java.util.Map<String,String> proven=new java.util.HashMap<>();Set<String> conflict=new HashSet<>();
        for(int i=0;i<rows.length();i++){
            JSONObject row=rows.optJSONObject(i);if(!grouped(row))continue;
            String raw=rawIdentity(row),group=presentationIdentity(row),old=proven.put(raw,group);
            if(old!=null&&!old.equals(group))conflict.add(raw);
        }
        Set<String> rawSeen=new HashSet<>(),groups=new HashSet<>();
        for(int i=0;i<rows.length();i++){
            JSONObject row=rows.optJSONObject(i);if(row==null)continue;
            String raw=rawIdentity(row),group=conflict.contains(raw)?null:proven.get(raw);
            if(!raw.isEmpty()&&!rawSeen.add(raw))continue;
            if(group!=null&&!groups.add(group))continue;
            result.put(row); // newest exact progress row wins; references untouched
        }
        return result;
    }
    /** The internal player reports the actual validated source after a switch.
     * Only retain its group when it agrees with the original confirmed work
     * and, for episodes, the same confirmed episode. No timing transfer. */
    static JSONObject keepPlaybackGroup(JSONObject original,JSONObject report,JSONObject target){
        if(grouped(report))return copyVerifiedFields(report,target);
        if(!grouped(original)||!validGroupFields(report)||!rawIdentity(report).equals(rawIdentity(target))
                ||!id(original,"kind").equals(id(report,"kind"))||!id(original,"work_key").equals(id(report,"work_key"))
                ||("episode".equals(id(original,"kind"))&&!id(original,"episode_key").equals(id(report,"episode_key"))))return target;
        try{JSONObject checked=new JSONObject(report.toString()).put(MARK,true);return copyVerifiedFields(checked,target);}catch(Exception ignored){return target;}
    }
    static JSONObject copyVerifiedFields(JSONObject source,JSONObject target){
        if(source==null||target==null||!grouped(source)||!rawIdentity(source).equals(rawIdentity(target)))return target;
        try{
            for(String key:new String[]{"work_key","episode_key","variants_count","variant_quality","variant_audio","variant_subtitles","duration_ms","alignment",MARK})
                if(source.has(key)&&!source.isNull(key))target.put(key,source.opt(key));
        }catch(Exception ignored){}
        return target;
    }
}
