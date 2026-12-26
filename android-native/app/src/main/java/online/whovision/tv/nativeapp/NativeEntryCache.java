package online.whovision.tv.nativeapp;
import android.content.Context;
import android.content.SharedPreferences;
import org.json.JSONArray;
import org.json.JSONObject;

/** Bounded metadata/guide cache. Never stores a play URL, password or session token. */
final class NativeEntryCache {
    private final SharedPreferences prefs,epgPrefs;
    NativeEntryCache(Context context){prefs=context.getSharedPreferences("wv_entry_metadata",Context.MODE_PRIVATE);epgPrefs=context.getSharedPreferences("wv_entry_epg",Context.MODE_PRIVATE);}
    private SharedPreferences cache(String type){return "epg".equals(type)?epgPrefs:prefs;}
    private String key(NativeApi.Session s,JSONObject item,String type){return key(s,item,type,s.parentalUnlocked());}
    private String key(NativeApi.Session s,JSONObject item,String type,boolean unlocked){
        return NativeArtwork.identity(s.code,s.playlist,s.mode,s.revision,unlocked?"u":"f",("meta".equals(type)?"meta-v2":type),item.optString("kind"),item.optString("category"),item.optString("seq",item.optString("id")),item.optString("title",item.optString("name")),item.optString("year"));
    }
    synchronized JSONObject get(NativeApi.Session s,JSONObject item,String type,long ttl){
        try{
            String scopedKey=key(s,item,type);
            JSONObject envelope=new JSONObject(cache(type).getString(scopedKey,prefs.getString(scopedKey,"{}")));
            return System.currentTimeMillis()-envelope.optLong("at",0)<=ttl?envelope.optJSONObject("data"):null;
        }catch(Exception ignored){return null;}
    }
    synchronized void put(NativeApi.Session s,JSONObject item,String type,JSONObject data){
        put(s,item,type,data,System.currentTimeMillis());
    }
    synchronized void put(NativeApi.Session s,JSONObject item,String type,JSONObject data,long requestAt){
        putScoped(s,item,type,data,requestAt,s.parentalUnlocked());
    }
    synchronized void putScoped(NativeApi.Session s,JSONObject item,String type,JSONObject data,long requestAt,boolean expectedUnlocked){
        // The key is pinned before a worker can cross a PIN expiry boundary.
        if(s.parentalUnlocked()!=expectedUnlocked)return;
        String pinned=key(s,item,type,expectedUnlocked);
        if(data==null||"epg".equals(type)&&!NativeEntrySyncPlan.guideReady(data))return;
        try{
            if("meta".equals(type)){
                JSONObject existing=new JSONObject(prefs.getString(pinned,"{}"));
                JSONObject prior=existing.optJSONObject("data");
                long previousAt=existing.optLong("requestAt",0);
                // An older prewarm must not replace a newer interactive response.
                if(prior!=null&&previousAt>requestAt){data=NativeDetailMetadata.merge(data,prior);requestAt=previousAt;}
                else data=NativeDetailMetadata.merge(prior,data);
            }
            if("epg".equals(type)){
                JSONObject previous=new JSONObject(epgPrefs.getString(pinned,"{}"));
                if(previous.optLong("requestAt",0)>requestAt)return;
            }
            JSONObject safe="epg".equals(type)?guide(data):meta(data);
            if(safe.length()==0)return;
            JSONObject envelope=NativeApi.json("at",System.currentTimeMillis(),"requestAt",requestAt,"data",safe);
            String raw=envelope.toString();boolean epg="epg".equals(type);if(raw.length()>(epg?262144:65536))return;
            // EPG schedules are larger than a synopsis. Keep their bounded
            // cache separate so warming a guide cannot evict title artwork.
            SharedPreferences target=cache(type);SharedPreferences.Editor editor=target.edit();
            java.util.Map<String,?> entries=target.getAll();if(entries.size()>=(epg?16:96)){
                String oldest=null;long time=Long.MAX_VALUE;
                for(java.util.Map.Entry<String,?> entry:entries.entrySet())try{long t=new JSONObject(String.valueOf(entry.getValue())).optLong("at",0);if(t<time){time=t;oldest=entry.getKey();}}catch(Exception ignored){}
                if(oldest!=null)editor.remove(oldest);
            }
            editor.putString(pinned,raw).apply();
        }catch(Exception ignored){}
    }
    private static JSONObject meta(JSONObject data)throws Exception{
        JSONObject out=new JSONObject();
        for(String k:new String[]{"title","name","overview","plot","synopsis","year","genre","genres","rating","vote_average","duration","runtime","release_date","certification","classification","director","actors","tmdb_id","poster","backdrop","poster_url","backdrop_url","thumb","poster_thumb","backdrop_thumb","logo","cover","poster_source","backdrop_source","category_name"}){
            Object v=data.opt(k);if(k.equals("poster")||k.equals("backdrop")||k.equals("logo")||k.equals("cover")||k.endsWith("_url")||k.endsWith("thumb")){String safe=NativeImages.allowed(String.valueOf(v));if(!safe.isEmpty())out.put(k,safe);}else if(v instanceof String||v instanceof Number||v instanceof Boolean)out.put(k,v);
        }
        Object cast=data.opt("cast");if(cast instanceof String)out.put("cast",cast);
        else if(cast instanceof JSONArray){JSONArray safe=new JSONArray(),rows=(JSONArray)cast;for(int i=0;i<Math.min(rows.length(),30);i++){JSONObject p=rows.optJSONObject(i);if(p!=null)safe.put(NativeApi.json("name",p.optString("name"),"character",p.optString("character"),"photo",NativeImages.allowed(p.optString("photo"))));else if(rows.opt(i) instanceof String)safe.put(rows.optString(i));}out.put("cast",safe);}
        return out;
    }
    private static JSONArray programs(JSONArray rows){
        JSONArray out=new JSONArray();if(rows==null)return out;
        for(int i=0;i<Math.min(rows.length(),1000);i++){JSONObject p=rows.optJSONObject(i);if(NativeEntrySyncPlan.validProgramme(p))out.put(NativeApi.json("title",p.optString("title"),"start",p.optLong("start"),"end",p.optLong("end"),"description",p.optString("description")));}return out;
    }
    private static JSONObject guide(JSONObject data)throws Exception{
        JSONArray rows=NativeEntrySyncPlan.programmes(data),days=NativeApi.array(data,"days"),safeDays=new JSONArray();
        for(int i=0;i<Math.min(days.length(),7);i++){JSONObject d=days.optJSONObject(i);if(d!=null)safeDays.put(NativeApi.json("offset",d.optInt("offset"),"date",d.optString("date"),"programs",programs(NativeEntrySyncPlan.programmes(d))));}
        return NativeApi.json("programs",programs(rows),"days",safeDays);
    }
    synchronized void clear(){prefs.edit().clear().apply();epgPrefs.edit().clear().apply();}
}
