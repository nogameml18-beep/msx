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
    NativeProfiles(JSONObject response)throws IOException {
        account=response.optString("account");
        if(!account.matches("[a-f0-9]{32}"))throw new IOException("Conta inválida");
        records=NativeApi.array(response,"records");
        names.put("principal","Principal");
        for(int i=0;i<records.length();i++){JSONObject r=records.optJSONObject(i);if(r==null||!"profile".equals(r.optString("kind")))continue;
            String id=r.optString("profile");JSONObject value=r.optJSONObject("value");
            if(!id.matches("[a-z0-9_-]{1,60}"))continue;
            if(value==null){if(!id.equals("principal"))names.remove(id);continue;}
            String name=value.optString("name");if(!name.isEmpty()&&name.length()<=24)names.put(id,name);
        }
    }
    static JSONObject ref(NativeApi.Session s,JSONObject item)throws IOException {
        String kind=item.optString("kind");if(item.optBoolean("adult")||!kind.matches("movie|series|episode|live"))throw new IOException("Referência inválida");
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
    JSONArray items(String kind,String profile){JSONArray rows=new JSONArray();for(int i=0;i<records.length();i++){JSONObject r=records.optJSONObject(i);if(r==null||!kind.equals(r.optString("kind"))||!profile.equals(r.optString("profile")))continue;JSONObject item=r.optJSONObject("item");if(item==null||item.optBoolean("adult"))continue;if("favorite".equals(kind)&&!r.optBoolean("value"))continue;
        if("progress".equals(kind)){JSONObject v=r.optJSONObject("value");if(v==null||v.optBoolean("completed")||v.optDouble("position",0)<3)continue;}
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
    static void requireNoConflict(JSONObject response)throws IOException{
        if(NativeApi.array(response,"conflicts").length()>0)throw new IOException("Dados mudaram em outro aparelho. Atualize o perfil.");
    }
}
