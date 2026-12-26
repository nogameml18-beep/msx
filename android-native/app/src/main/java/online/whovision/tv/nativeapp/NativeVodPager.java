package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
/** Cursor-backed data source. Keeps only loaded metadata, never creates one View per catalog item. */
final class NativeVodPager {
    final JSONArray items;
    private final boolean grouped;
    private boolean restartRequired;
    private final java.util.Set<String> groupKeys=new java.util.HashSet<>();
    private final java.util.TreeMap<Integer,Integer> pageOffsets=new java.util.TreeMap<>();
    private int next=-1, pending=-1,warmFirst=-1,warmCount=-1,warmSize=-1;
    NativeVodPager(JSONArray first,Object following){this(first,following,false);}
    NativeVodPager(JSONArray first,Object following,boolean grouped){
        this.grouped=grouped;items=new JSONArray();pageOffsets.put(0,0);add(first);next=cursor(following,0);
    }
    boolean groupedContract(){return grouped;}
    boolean sameContract(JSONObject page){return !restartRequired&&grouped==NativeVodGroups.supported(page);}
    private void add(JSONArray rows){
        if(rows==null)return;
        for(int i=0;i<rows.length();i++){
            JSONObject row=rows.optJSONObject(i);if(row==null)continue;
            if(grouped&&NativeVodGroups.grouped(row)&&!groupKeys.add(NativeVodGroups.presentationIdentity(row)))continue;
            items.put(row);
        }
    }
    /** Same authorized window: change only art fields of exact raw rows.
     * Never replace playback locators, reorder, drop rows or move cursors. */
    boolean mergeArtwork(JSONArray fresh){
        if(fresh==null)return false;
        java.util.Map<String,JSONObject> byRaw=new java.util.HashMap<>();
        for(int i=0;i<fresh.length();i++){
            JSONObject row=fresh.optJSONObject(i);String key=NativeVodGroups.rawIdentity(row);
            if(!key.isEmpty())byRaw.put(key,row);
        }
        boolean changed=false;
        String[][] roles={{"thumb","poster_thumb","poster_url","poster","cover","logo","tmdb_poster","snapshot_logo"},
            {"backdrop_thumb","backdrop_url","backdrop","tmdb_backdrop","snapshot_backdrop"}};
        for(int i=0;i<items.length();i++){
            JSONObject prior=items.optJSONObject(i),next=byRaw.get(NativeVodGroups.rawIdentity(prior));
            if(prior==null||next==null||prior.optBoolean("adult")!=next.optBoolean("adult"))continue;
            if(NativeVodGroups.grouped(prior)&&(!NativeVodGroups.grouped(next)||!NativeVodGroups.sameWork(prior,next)))continue;
            try{
                for(int r=0;r<roles.length;r++){
                    String verdictField=r==0?"poster_source":"backdrop_source";
                    String verdict=next.optString(verdictField,"");
                    if("none".equals(verdict)&&!next.optBoolean("artwork_pending")){
                        for(String field:roles[r])if(prior.has(field)){prior.remove(field);changed=true;}
                        if(!verdict.equals(prior.optString(verdictField))){prior.put(verdictField,verdict);changed=true;}
                        continue;
                    }
                    if("none".equals(verdict))continue;
                    boolean actual=false;
                    for(String field:roles[r]){
                        String value=next.optString(field,"").trim();
                        if(value.isEmpty()||"null".equals(value)||NativeArtwork.isPlaceholder(value))continue;
                        actual=true;
                        if(!value.equals(prior.optString(field))){prior.put(field,value);changed=true;}
                    }
                    if(actual){
                        for(String field:roles[r])if(!next.has(field)&&prior.has(field)){prior.remove(field);changed=true;}
                        if(!verdict.isEmpty()&&!verdict.equals(prior.optString(verdictField))){prior.put(verdictField,verdict);changed=true;}
                        else if(verdict.isEmpty()&&"none".equals(prior.optString(verdictField))){prior.remove(verdictField);changed=true;}
                    }
                }
            }catch(Exception ignored){}
        }
        return changed;
    }
    private static int cursor(Object value,int after){if(!(value instanceof Number))return -1;long n=((Number)value).longValue();return n>after&&n<=Integer.MAX_VALUE?(int)n:-1;}
    int take(){if(pending>=0||next<0)return -1;pending=next;return pending;}
    boolean append(int requested,JSONArray rows,Object following){
        if(requested!=pending||requested<0)return false;
        int start=items.length();add(rows);if(items.length()>start)pageOffsets.put(start,requested);
        next=cursor(following,requested);pending=-1;return true;
    }
    void fail(int requested){if(pending==requested)pending=-1;}
    void stop(int requested){if(pending==requested){pending=-1;next=-1;restartRequired=true;}}
    boolean more(){return next>=0;}
    int cursorForPosition(int position){java.util.Map.Entry<Integer,Integer> entry=pageOffsets.floorEntry(Math.max(0,position));return entry==null?0:entry.getValue();}
    /** 36-row API windows, three ahead at most. Scroll does not fetch the entire list. */
    boolean shouldWarm(int first,int visible){
        if(visible<=0)return false;
        if(warmSize==items.length()&&warmCount==visible&&Math.abs(first-warmFirst)<Math.max(1,visible/2))return false;
        warmFirst=first;warmCount=visible;warmSize=items.length();return true;
    }
    boolean shouldPrefetch(int first,int visible){
        return more()&&pending<0&&visible>0&&items.length()-(Math.max(0,first)+visible)<108;
    }
}
