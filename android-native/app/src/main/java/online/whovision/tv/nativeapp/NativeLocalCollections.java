package online.whovision.tv.nativeapp;
import android.content.Context;
import android.content.SharedPreferences;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.Map;

/** Same local, revision/profile-scoped watch-later and recent-live lists as
 * /tv. Stores only a canonical reference and safe display metadata, never
 * bearer, provider URL, user/password, playback grant or artwork URL. */
final class NativeLocalCollections {
    private final SharedPreferences prefs;
    NativeLocalCollections(Context context){prefs=context.getSharedPreferences("wv_local_collections",Context.MODE_PRIVATE);}
    private String key(NativeApi.Session s,String profile,String kind){
        return s.code+"|"+s.revision+"|"+profile+"|"+kind;
    }
    JSONArray items(NativeApi.Session s,String profile,String kind){
        if(s==null)return new JSONArray();
        try{return NativeApi.family(new JSONArray(prefs.getString(key(s,profile,kind),"[]")),s.parentalUnlocked());}
        catch(Exception e){return new JSONArray();}
    }
    private static String identity(NativeApi.Session s,JSONObject item){
        try{return NativeProfiles.ref(s,item).toString();}catch(Exception e){return "";}
    }
    private static JSONObject safe(NativeApi.Session s,JSONObject item)throws Exception{
        JSONObject out=NativeProfiles.ref(s,item);
        for(String field:new String[]{"name","group","category_name","year","adult","season","episode"}){
            if(item.has(field)){Object value=item.opt(field);if(value instanceof String||value instanceof Boolean||value instanceof Number)out.put(field,value);}
        }
        return out;
    }
    boolean contains(NativeApi.Session s,String profile,String kind,JSONObject item){
        String id=identity(s,item);if(id.isEmpty())return false;
        JSONArray rows=items(s,profile,kind);
        for(int i=0;i<rows.length();i++){JSONObject row=rows.optJSONObject(i);if(row!=null&&identity(s,row).equals(id))return true;}
        return false;
    }
    boolean toggleLater(NativeApi.Session s,String profile,JSONObject item)throws Exception{
        String kind=item.optString("kind");
        if(!"movie".equals(kind)&&!"series".equals(kind))throw new java.io.IOException("Minha lista aceita filmes e séries");
        return change(s,profile,"later",item,true,100);
    }
    void recent(NativeApi.Session s,String profile,JSONObject item)throws Exception{
        if("live".equals(item.optString("kind")))change(s,profile,"recent_live",item,false,40);
    }
    private synchronized boolean change(NativeApi.Session s,String profile,String kind,JSONObject item,boolean toggle,int limit)throws Exception{
        String id=identity(s,item);if(id.isEmpty())throw new java.io.IOException("Referência indisponível");
        String scope=key(s,profile,kind);
        // Read original snapshot without dropping hidden adult records; they
        // stay inaccessible until the server grants access.
        JSONArray current;try{current=new JSONArray(prefs.getString(scope,"[]"));}catch(Exception e){current=new JSONArray();}
        boolean present=false;
        JSONArray keep=new JSONArray();
        for(int i=0;i<current.length();i++){JSONObject row=current.optJSONObject(i);if(row==null)continue;
            String raw;
            try{JSONObject ref=new JSONObject(row.toString());for(String field:new String[]{"name","group","category_name","year","adult","season","episode"})ref.remove(field);raw=ref.toString();}
            catch(Exception e){continue;}
            if(raw.equals(id)){present=true;continue;}keep.put(row);
        }
        JSONArray next=new JSONArray();
        if(!toggle||!present){if(toggle&&keep.length()>=limit)throw new java.io.IOException("Limite de 100 títulos");next.put(safe(s,item));}
        for(int i=0;i<keep.length()&&next.length()<limit;i++)next.put(keep.opt(i));
        SharedPreferences.Editor edit=prefs.edit().putString(scope,next.toString());
        Map<String,?> all=prefs.getAll();
        if(all.size()>32){int remove=all.size()-32;for(String k:all.keySet())if(remove>0&&!k.equals(scope)){edit.remove(k);remove--;}}
        if(!edit.commit())throw new java.io.IOException("Não foi possível guardar a lista");
        return !toggle||!present;
    }
}
