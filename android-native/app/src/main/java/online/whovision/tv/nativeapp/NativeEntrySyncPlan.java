package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Cold-entry readiness, bounded by actual first-screen work, not catalog size. */
final class NativeEntrySyncPlan {
    static final long PAGE_WAIT_MS=40000L, WARM_WAIT_MS=40000L, INDEX_POLL_WINDOW_MS=60000L;
    static final int MAX_DETAILS=12, MAX_GUIDES=4, MAX_ART=44;
    static boolean complete(String status){return "ready_complete".equals(status)||"ready".equals(status)||"complete".equals(status);}
    static String stamp(String account,String playlist,String revision,String mode,String profile,boolean unlocked){
        return NativeArtwork.identity("entry-v2",account,playlist,revision,mode,profile,unlocked?"u":"f");
    }
    static boolean reuse(String status,boolean marker,JSONObject movie,JSONObject series,JSONObject live,JSONObject[] home){
        return complete(status)&&marker&&coherent(new JSONObject[]{movie,series,live},home);
    }
    static boolean pageReady(JSONObject p){
        if(p==null||p.optBoolean("_error")||p.optBoolean("refreshing"))return false;
        JSONArray a=p.optJSONArray("items");
        return a!=null&&(a.length()>0||p.has("total")&&p.optLong("total",-1)==0||p.has("count")&&p.optLong("count",-1)==0&&!p.has("total"));
    }
    static boolean homeReady(JSONObject p){
        if(p==null||p.optBoolean("_error")||p.optJSONArray("items")==null)return false;
        return p.optJSONArray("items").length()>0||!p.optBoolean("refreshing")&&!"cold".equals(p.optString("cache"))&&!"pending".equals(p.optString("cache"));
    }
    // Entry is stricter than a background repaint: stale/pending results
    // can be displayed only after a genuinely ready start, never to open it.
    static boolean entryPageReady(JSONObject page){
        return pageReady(page)&&!page.optBoolean("vod_groups_pending")&&page.optJSONArray("categories")!=null;
    }
    static boolean entryHomeReady(JSONObject page){
        return homeReady(page)&&!page.optBoolean("refreshing")&&!page.optBoolean("vod_groups_pending")
            &&!"cold".equals(page.optString("cache"))&&!"pending".equals(page.optString("cache"))&&!"stale".equals(page.optString("cache"));
    }
    static boolean entryMetadataResolved(JSONObject data){
        return data!=null&&!data.optBoolean("_error")&&!data.optBoolean("metadata_pending")
            &&!data.optBoolean("metadata_refreshing")&&!data.optBoolean("refreshing");
    }
    static boolean entryArtworkResolved(JSONObject data){
        return data!=null&&!data.optBoolean("_error")&&!data.optBoolean("artwork_pending")
            &&!data.optBoolean("artwork_refreshing")&&!data.optBoolean("poster_pending")&&!data.optBoolean("backdrop_pending");
    }
    static boolean entryGuideResolved(JSONObject data){
        return data!=null&&!data.optBoolean("_error")&&!data.optBoolean("refreshing")
          &&!data.optBoolean("epg_pending")&&(data.optJSONArray("programs")!=null
          ||data.optJSONArray("items")!=null||data.optJSONArray("epg")!=null||data.optJSONArray("days")!=null);
    }
    static boolean homeReady(JSONObject[] h){return h!=null&&h.length==2&&homeReady(h[0])&&homeReady(h[1]);}
    static boolean coherent(JSONObject[] pages,JSONObject[] home){
        if(pages==null||pages.length!=3||!pageReady(pages[0])||!pageReady(pages[1])||!pageReady(pages[2])||!homeReady(home))return false;
        for(int i=0;i<2;i++)if(NativeApi.array(pages[i],"items").length()>0&&NativeApi.ranked(home[i],"top",i==0?"movie":"series").length()==0)return false;
        return true;
    }
    /** Caller supplies prior only after matching the authorized revision/profile/policy. */
    static JSONObject preferHome(JSONObject fresh,JSONObject prior,String kind){
        if(prior==null)return fresh;
        if(fresh==null)fresh=NativeApi.json("items",new JSONArray(),"_error",true);
        return NativeApi.retainPopulatedHome(fresh,prior,kind);
    }
    static boolean validProgramme(JSONObject row){
        if(row==null)return false;
        String title=row.optString("title","").trim();
        long start=row.optLong("start",0),end=row.optLong("end",0);
        return !title.isEmpty()&&!"-".equals(title)&&!"null".equalsIgnoreCase(title)&&!"[]".equals(title)&&start>0&&end>start;
    }
    static JSONArray programmes(JSONObject source){
        if(source==null)return new JSONArray();
        for(String key:new String[]{"programs","items","epg"}){
            JSONArray rows=source.optJSONArray(key);if(rows==null)continue;
            for(int i=0;i<rows.length();i++)if(validProgramme(rows.optJSONObject(i)))return rows;
        }
        return new JSONArray();
    }
    static boolean guideReady(JSONObject data){
        if(data==null)return false;
        if(programmes(data).length()>0)return true;
        JSONArray days=NativeApi.array(data,"days");
        for(int i=0;i<days.length();i++){JSONArray rows=programmes(days.optJSONObject(i));if(rows.length()>0)return true;}
        return false;
    }
    static boolean synopsisReady(JSONObject data){return !NativeDetailMetadata.synopsis(data).isEmpty();}
    static boolean detailsReady(JSONObject data){return synopsisReady(data)&&!NativeDetailMetadata.cast(data).isEmpty();}
    static final class Art {
        final JSONObject item;final boolean wide;
        Art(JSONObject item,boolean wide){this.item=item;this.wide=wide;}
    }
    final List<JSONObject> details=new ArrayList<>(),guides=new ArrayList<>();
    final List<Art> art=new ArrayList<>();
    private final Map<String,JSONObject> detailKeys=new LinkedHashMap<>(),guideKeys=new LinkedHashMap<>();
    private final Map<String,Art> artKeys=new LinkedHashMap<>();
    private static String itemKey(JSONObject row){
        return NativeArtwork.identity(row.optString("kind"),row.optString("series_key"),row.optString("category"),
            row.optString("seq",row.optString("id")),row.optString("name"),row.optString("year"));
    }
    private void detail(JSONObject r){if(r!=null&&detailKeys.size()<MAX_DETAILS)detailKeys.put(itemKey(r),r);}
    private void guide(JSONObject r){if(r!=null&&guideKeys.size()<MAX_GUIDES)guideKeys.put(itemKey(r),r);}
    private void artwork(JSONObject r,boolean wide){if(r!=null&&artKeys.size()<MAX_ART)artKeys.put(itemKey(r)+(wide?"|wide":"|poster"),new Art(r,wide));}
    static NativeEntrySyncPlan build(JSONObject[] first,JSONObject[] home,int cardWindow){
        NativeEntrySyncPlan out=new NativeEntrySyncPlan();
        // Screen order: hero/ranks first, then initial film/series grids and live logos.
        if(home!=null)for(int i=0;i<2;i++){
            if(home[i]==null)continue;String kind=i==0?"movie":"series";JSONArray rows=NativeApi.ranked(home[i],"top",kind);
            for(int n=0;n<Math.min(5,rows.length());n++){
                JSONObject r=rows.optJSONObject(n);out.artwork(r,false);
                if(n<2)out.artwork(r,true);if(n<3)out.detail(r);
            }
        }
        if(first!=null)for(int i=0;i<3;i++){
            JSONArray rows=first[i]==null?new JSONArray():NativeApi.array(first[i],"items");
            int window=Math.min(rows.length(),i==2?Math.min(6,cardWindow):cardWindow);
            for(int n=0;n<window;n++){
                JSONObject r=rows.optJSONObject(n);out.artwork(r,false);
                if(i<2&&n<3)out.detail(r);else if(i==2&&n<MAX_GUIDES)out.guide(r);
            }
        }
        out.art.addAll(out.artKeys.values());out.details.addAll(out.detailKeys.values());out.guides.addAll(out.guideKeys.values());
        return out;
    }
}
