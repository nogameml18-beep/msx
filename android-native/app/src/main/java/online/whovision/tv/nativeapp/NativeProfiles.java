package online.whovision.tv.nativeapp;
import org.json.*;
import java.io.IOException;
import java.util.LinkedHashMap;
import java.util.Map;

/** Canonical, revision-scoped profile records. No guessed IDs or blind overwrites. */
final class NativeProfiles {
    final String account;
    final JSONArray records;
    final Map<String,String> names=new LinkedHashMap<>();
    final Map<String,Integer> avatars=new LinkedHashMap<>();
    NativeProfiles(JSONObject response)throws IOException {
        account=response.optString("account");
        if(!account.matches("[a-f0-9]{32}"))throw new IOException("Conta inválida");
        records=NativeApi.array(response,"records");
        names.put("principal","Principal");avatars.put("principal",0);
        for(int i=0;i<records.length();i++){JSONObject r=records.optJSONObject(i);if(r==null||!"profile".equals(r.optString("kind")))continue;
            String id=r.optString("profile");JSONObject value=r.optJSONObject("value");
            if(!id.matches("[a-z0-9_-]{1,60}"))continue;
            if(value==null){if(!id.equals("principal")){names.remove(id);avatars.remove(id);}continue;}
            String name=value.optString("name");if(!name.isEmpty()&&name.length()<=24){names.put(id,name);avatars.put(id,Math.max(0,Math.min(31,value.optInt("avatar",0))));}
        }
    }
    /** Only profile records: safe local cache for instant picker reopen. */
    JSONArray profileOnlyRecords(){
        JSONArray rows=new JSONArray();
        for(int i=0;i<records.length();i++){JSONObject r=records.optJSONObject(i);
            if(r!=null&&"profile".equals(r.optString("kind")))rows.put(r);}
        return rows;
    }
    /** Local cache for instant reopen: profiles + Continue/favorites so
     *  the Home paints complete from disk. Adult-item records are never
     *  persisted; the cloud refresh right after choosing replaces this
     *  snapshot with the authoritative records. */
    JSONArray cacheRecords(){
        JSONArray rows=new JSONArray();
        for(int i=0;i<records.length();i++){JSONObject r=records.optJSONObject(i);
            if(r==null)continue;
            JSONObject item=r.optJSONObject("item");
            if(item!=null&&item.optBoolean("adult"))continue;
            rows.put(r);}
        return rows;
    }
    static JSONObject ref(NativeApi.Session s,JSONObject item)throws IOException {
        String kind=item.optString("kind");if((item.optBoolean("adult")&&s.parentalFilter())||!kind.matches("movie|series|episode|live"))throw new IOException("Referência inválida");
        if(s.mode.equals("m3u")){int seq=item.optInt("seq",-1);if(seq<=0)throw new IOException("Título sem referência");return NativeApi.json("kind",kind,"seq",seq);}
        String cat=item.optString("category"),id=item.optString("id"),series=item.optString("series_id");
        if(!cat.matches("[0-9]{1,18}")||!id.matches("[0-9]{1,18}")||(kind.equals("episode")&&!series.matches("[0-9]{1,18}")))throw new IOException("Título sem referência");
        return NativeApi.json("kind",kind,"category",cat,"id",id,"series_id",kind.equals("episode")?series:null);
    }
    JSONObject matching(NativeApi.Session s,String type,String profile,JSONObject item)throws IOException {
        JSONObject target=ref(s,item);
        for(int i=0;i<records.length();i++){
            JSONObject r=records.optJSONObject(i);
            if(r==null||!type.equals(r.optString("kind"))||!profile.equals(r.optString("profile")))continue;
            JSONObject candidate=r.optJSONObject("item");if(candidate==null)continue;
            try{JSONObject other=ref(s,candidate);if(target.toString().equals(other.toString()))return r;}catch(IOException ignored){}
        }
        return null;
    }
    JSONArray items(String kind,String profile){return items(kind,profile,false);}
    JSONArray items(String kind,String profile,boolean allowAdult){JSONArray rows=new JSONArray();for(int i=0;i<records.length();i++){JSONObject r=records.optJSONObject(i);if(r==null||!kind.equals(r.optString("kind"))||!profile.equals(r.optString("profile")))continue;JSONObject item=r.optJSONObject("item");if(item==null||(item.optBoolean("adult")&&!allowAdult))continue;if("favorite".equals(kind)&&!r.optBoolean("value"))continue;
        if("progress".equals(kind)){JSONObject v=r.optJSONObject("value");if(v==null||v.optBoolean("completed")||v.optDouble("position",0)<3)continue;
            try{JSONObject copy=new JSONObject(item.toString());copy.put("_position",v.optDouble("position",0));copy.put("_duration",v.optDouble("duration",0));if(v.optInt("season",0)>0)copy.put("_season",v.optInt("season"));if(v.optInt("episode",0)>0)copy.put("_episode",v.optInt("episode"));rows.put(copy);continue;}catch(JSONException ignored){continue;}}
        rows.put(item);
    }return rows;}
    boolean favorite(NativeApi.Session s,String profile,JSONObject item)throws IOException{JSONObject r=matching(s,"favorite",profile,item);return r!=null&&r.optBoolean("value");}
    long resume(NativeApi.Session s,String profile,JSONObject item)throws IOException{JSONObject r=matching(s,"progress",profile,item);JSONObject v=r==null?null:r.optJSONObject("value");return v==null||v.optBoolean("completed")?0:(long)(Math.max(0,v.optDouble("position",0))*1000);}
    JSONObject change(NativeApi.Session s,String type,String profile,JSONObject item,Object value)throws Exception{
        if(!names.containsKey(profile))throw new IOException("Perfil indisponível");
        JSONObject r=matching(s,type,profile,item);
        JSONObject op=NativeApi.json("kind",type,"profile",profile,"key",r==null?"":r.optString("key"),"value",value,"base_updated_at",r==null?JSONObject.NULL:r.optLong("updated_at"),"item",ref(s,item));
        return NativeApi.json("version",s.revision,"account",account,"changes",new JSONArray().put(op));
    }
    JSONObject profileChange(NativeApi.Session s,String id,String name,int avatar,boolean delete)throws IOException{
        if(id==null||!id.matches("[a-z0-9_-]{1,60}")||delete&&("principal".equals(id)||!names.containsKey(id)))throw new IOException("Perfil inválido");
        String cleaned=name==null?"":name.trim();
        if(!delete&&(cleaned.isEmpty()||cleaned.length()>24||avatar<0||avatar>31))throw new IOException("Nome ou avatar inválido");
        if(!delete&&!names.containsKey(id)&&names.size()>=5)throw new IOException("Limite de cinco perfis");
        JSONObject old=null;
        for(int i=0;i<records.length();i++){JSONObject row=records.optJSONObject(i);if(row!=null&&"profile".equals(row.optString("kind"))&&id.equals(row.optString("profile"))){old=row;break;}}
        if(!names.containsKey(id)&&old!=null)throw new IOException("Identificador de perfil já usado");
        JSONObject op=NativeApi.json("kind","profile","profile",id,"key","","value",delete?JSONObject.NULL:NativeApi.json("name",cleaned,"avatar",avatar),
            "base_updated_at",old==null?JSONObject.NULL:old.optLong("updated_at"));
        return NativeApi.json("version",s.revision,"account",account,"changes",new JSONArray().put(op));
    }
    static void requireNoConflict(JSONObject response)throws IOException{
        if(NativeApi.array(response,"conflicts").length()>0)throw new IOException("Dados mudaram em outro aparelho. Atualize o perfil.");
    }
}
