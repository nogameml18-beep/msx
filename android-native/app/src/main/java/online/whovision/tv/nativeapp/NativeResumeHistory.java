package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
import org.json.JSONException;
import java.io.IOException;
import java.util.LinkedHashMap;
import java.util.ArrayList;
import java.util.Collections;

/**
 * Actual playback observations, immediately visible in the current authorized
 * session while the normal cloud checkpoint is pending. Never synthesize a
 * server key or timestamp, persist a credential, or change the cloud snapshot.
 */
final class NativeResumeHistory {
    private NativeApi.Session session;
    private String account="";
    private long parentalGeneration;
    private final LinkedHashMap<String,Chain> entries=new LinkedHashMap<>();

    private static final class Chain {
        final String profile;
        volatile NativeProfiles committed; // our previous successful serialized write
        long committedOrdinal;
        volatile boolean active=true;
        Entry latest;
        boolean pending,failed;
        Chain(String profile){this.profile=profile;}
        synchronized void confirm(Entry e,NativeProfiles accepted) {
            if(e.ordinal>=committedOrdinal){committed=accepted;committedOrdinal=e.ordinal;}
        }
    }

    static final class Entry {
        final NativeApi.Session session;
        final String profile;
        final NativeProfiles base;
        final JSONObject item,value;
        final long position,duration,ordinal;
        final boolean completed;
        private final Chain chain;
        Entry(NativeApi.Session session,String profile,NativeProfiles base,JSONObject item,
              long position,long duration,boolean completed,Chain chain,long ordinal) {
            this.session=session;this.profile=profile;this.base=base;this.item=item;
            this.position=position;this.duration=duration;this.completed=completed;this.chain=chain;this.ordinal=ordinal;
            int season=item.optInt("season",item.optInt("season_number",item.optInt("_season",0)));
            int episode=item.optInt("episode",item.optInt("episode_num",item.optInt("_episode",0)));
            value=NativeApi.json("position",position/1000.0,"duration",duration/1000.0,"completed",completed,
                "season",season>0&&episode>0?season:null,"episode",season>0&&episode>0?episode:null);
        }
        boolean active(){return chain.active;}
        /** Use only the UI's server snapshot or an acknowledged preceding write
         * from this same chain. A conflict with a remote writer still rejects. */
        JSONObject change() throws Exception {
            if(!active())throw new IOException("Sessão de reprodução encerrada");
            NativeProfiles snapshot=base;
            NativeProfiles previous=chain.committed;
            if(previous!=null&&base.account.equals(previous.account)) {
                JSONObject old=base.matching(session,"progress",profile,item);
                JSONObject own=previous.matching(session,"progress",profile,item);
                if(own!=null&&(old==null||own.optLong("updated_at")>=old.optLong("updated_at")))snapshot=previous;
            }
            return snapshot.change(session,"progress",profile,item,value);
        }
        boolean confirmedBy(NativeProfiles accepted) {
            if(accepted==null||!accepted.account.equals(base.account))return false;
            try {
                JSONObject r=accepted.matching(session,"progress",profile,item);
                JSONObject v=r==null?null:r.optJSONObject("value");
                return v!=null&&v.optBoolean("completed")==completed
                    &&Math.abs(v.optDouble("position",-100)-position/1000.0)<.01
                    &&Math.abs(v.optDouble("duration",-100)-duration/1000.0)<.01;
            }catch(Exception e){return false;}
        }
        /** Called on the serialized write worker, before the next write
         * constructs a request, not after the UI callback. */
        void confirmOnWorker(NativeProfiles accepted){if(confirmedBy(accepted))chain.confirm(this,accepted);}
    }

    void clear(){
        for(Chain c:entries.values())c.active=false;
        entries.clear();session=null;account="";parentalGeneration=0;
    }
    private boolean scope(NativeApi.Session s,NativeProfiles cloud) {
        if(s==null||cloud==null){clear();return false;}
        if(s!=session||!cloud.account.equals(account)||s.parentalGeneration!=parentalGeneration){
            clear();session=s;account=cloud.account;parentalGeneration=s.parentalGeneration;
        }
        return true;
    }
    private String key(NativeApi.Session s,String profile,JSONObject item) throws IOException {
        return profile+"|"+NativeProfiles.ref(s,item).toString();
    }
    static JSONObject playbackItem(JSONObject item) throws JSONException {
        JSONObject copy=new JSONObject();
        // Only display metadata and the canonical playback reference.
        for(String k:new String[]{"kind","seq","category","id","series_id","name","title","series_name","series_title","adult","year",
            "season","episode","season_number","episode_num","_season","_episode",
            "category_name","group","thumb","poster_thumb","poster_url","poster","logo","cover","tmdb_poster",
            "backdrop_thumb","backdrop_url","backdrop","tmdb_backdrop","snapshot_logo","snapshot_backdrop","poster_source","backdrop_source"}) {
            if(item.has(k)&&!item.isNull(k))copy.put(k,item.get(k));
        }
        if(copy.optString("name").trim().isEmpty()){
            String title=copy.optString("title",copy.optString("series_name",copy.optString("series_title")));
            if(!title.trim().isEmpty())copy.put("name",title);
        }
        return NativeVodGroups.copyVerifiedFields(item,copy);
    }
    static JSONObject reportedItem(NativeApi.Session session,JSONObject original,JSONObject report)throws Exception {
        JSONObject actual=playbackItem(report);
        JSONObject ref=NativeProfiles.ref(session,actual);
        if(!actual.optString("kind").matches("movie|episode"))throw new IOException("Referência de reprodução inválida");
        if(original!=null&&ref.toString().equals(NativeProfiles.ref(session,original).toString())){
            JSONObject prior=playbackItem(original);
            for(java.util.Iterator<String> fields=prior.keys();fields.hasNext();){
                String field=fields.next();
                if("adult".equals(field))continue;
                if(!actual.has(field)||actual.isNull(field)||actual.optString(field).trim().isEmpty())
                    actual.put(field,prior.get(field));
            }
            if(prior.optBoolean("adult"))actual.put("adult",true);
        }
        NativeProfiles.ref(session,actual);
        return NativeVodGroups.keepPlaybackGroup(original,report,actual);
    }
    Entry record(NativeApi.Session s,String profile,NativeProfiles cloud,JSONObject item,long position,long duration){
        if(!scope(s,cloud)||!cloud.names.containsKey(profile)||item==null||position<3000
            ||duration<3000||position-duration>5000||!item.optString("kind").matches("movie|episode"))return null;
        position=Math.min(position,duration);
        try {
            String key=key(s,profile,item);
            boolean completed=position>=duration-20000&&position>duration*.90;
            Chain chain=entries.get(key);
            if(chain!=null&&!chain.failed&&chain.latest!=null&&chain.latest.duration==duration
                &&chain.latest.completed==completed&&Math.abs(position-chain.latest.position)<1000
                &&(chain.pending||chain.latest.confirmedBy(cloud)))return null;
            if(chain==null)chain=new Chain(profile);
            Entry entry=new Entry(s,profile,cloud,playbackItem(item),position,duration,completed,chain,
                chain.latest==null?1:chain.latest.ordinal+1);
            chain.latest=entry;chain.pending=true;chain.failed=false;
            entries.remove(key);entries.put(key,chain);
            // Only the current activity's recent items are needed; cap
            // acknowledged metadata, never evict a pending observation.
            if(entries.size()>160) {
                java.util.Iterator<Chain> iterator=entries.values().iterator();
                while(entries.size()>160&&iterator.hasNext()){
                    Chain old=iterator.next();
                    if(!old.pending){old.active=false;iterator.remove();}
                }
            }
            return entry;
        }catch(Exception invalid){return null;}
    }
    void acknowledge(Entry e,NativeProfiles accepted) {
        if(e==null||!e.active()||!e.confirmedBy(accepted))return;
        e.confirmOnWorker(accepted);
        if(e.chain.latest==e){e.chain.pending=false;e.chain.failed=false;}
    }
    void reject(Entry e) {
        if(e==null||!e.active()||e.chain.latest!=e)return;
        e.chain.latest=null;e.chain.pending=false;e.chain.failed=false;
    }
    boolean isLatestPending(Entry e){return e!=null&&e.active()&&e.chain.latest==e&&e.chain.pending;}
    void failed(Entry e){if(isLatestPending(e))e.chain.failed=true;}
    void remove(NativeApi.Session s,String profile,NativeProfiles cloud,JSONObject item){
        if(!scope(s,cloud))return;
        try{Chain chain=entries.remove(key(s,profile,item));if(chain!=null)chain.active=false;}catch(IOException ignored){}
    }
    private boolean allowed(NativeApi.Session s,JSONObject item){return item!=null&&(!item.optBoolean("adult")||s.parentalUnlocked());}
    private JSONObject decorate(JSONObject cloudItem,JSONObject localItem) {
        try{
            JSONObject result=new JSONObject(cloudItem.toString());
            if(localItem==null)return result;
            for(java.util.Iterator<String> fields=localItem.keys();fields.hasNext();) {
                String k=fields.next();
                if("adult".equals(k))continue; // never relax/override server classification
                if(k.startsWith("_"))continue;
                if((!result.has(k)||result.isNull(k)||result.optString(k).trim().isEmpty())&&!localItem.isNull(k))
                    result.put(k,localItem.get(k));
            }
            if(localItem.optBoolean("adult"))result.put("adult",true);
            NativeVodGroups.copyVerifiedFields(localItem,result);
            if(!result.optString("name").trim().isEmpty())result.put("_locally_played",true);
            return result;
        }catch(Exception ignored){return cloudItem;}
    }
    private JSONObject row(Entry e) throws JSONException {
        JSONObject r=new JSONObject(e.item.toString());
        r.put("_position",e.position/1000.0);r.put("_duration",e.duration/1000.0);
        if(e.value.optInt("season",0)>0)r.put("_season",e.value.optInt("season"));
        if(e.value.optInt("episode",0)>0)r.put("_episode",e.value.optInt("episode"));
        if(!r.optString("name").trim().isEmpty())r.put("_locally_played",true);
        return r;
    }
    JSONArray rows(NativeApi.Session s,String profile,NativeProfiles cloud) {
        JSONArray result=new JSONArray();
        if(!scope(s,cloud)||!cloud.names.containsKey(profile))return result;
        ArrayList<Chain> recent=new ArrayList<>(entries.values());
        Collections.reverse(recent);
        for(Chain chain:recent) {
            Entry e=chain.latest;
            if(e==null||!chain.pending||!chain.profile.equals(profile)||e.completed||!allowed(s,e.item))continue;
            try{result.put(row(e));}catch(JSONException ignored){}
        }
        JSONArray remote=cloud.items("progress",profile,s.parentalUnlocked());
        for(int i=0;i<remote.length();i++) {
            JSONObject item=remote.optJSONObject(i);
            if(!allowed(s,item))continue;
            try{
                Chain chain=entries.get(key(s,profile,item));
                if(chain!=null&&chain.pending)continue; // including completed local tombstone
                JSONObject merged=chain==null||chain.latest==null?item:decorate(item,chain.latest.item);
                if(allowed(s,merged))result.put(merged);
            }catch(IOException invalid){/* no invalid reference in a resume rail */}
        }
        return NativeVodGroups.distinctResume(result);
    }
    long resume(NativeApi.Session s,String profile,NativeProfiles cloud,JSONObject item)throws IOException{
        if(!scope(s,cloud)||!cloud.names.containsKey(profile)||!allowed(s,item))return 0;
        Chain chain=entries.get(key(s,profile,item));
        if(chain!=null&&chain.pending&&chain.latest!=null)
            return chain.latest.completed?0:chain.latest.position;
        return cloud.resume(s,profile,item);
    }
    /** Actual played title may temporarily lack artwork: keep its real title
     * and position visible, never pretend an arbitrary image is its cover. */
    static boolean visible(JSONObject row,String art) {
        return row!=null&&(NativeParity.continueCardVisible(row.optString("name"),art)
            ||(!row.optString("name").trim().isEmpty()&&(row.optBoolean("_locally_played")
                ||(row.optDouble("_position",0)>0&&row.optDouble("_duration",0)>=row.optDouble("_position",0)))));
    }
}
