package online.whovision.tv.nativeapp;

import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;

/** Normalize actual details payloads, retaining known facts during partial refreshes. */
final class NativeDetailMetadata {
    private NativeDetailMetadata() {}
    static String fact(Object raw) {
        if (!(raw instanceof String) && !(raw instanceof Number)) return "";
        String value=String.valueOf(raw).trim();
        String lower=value.toLowerCase(java.util.Locale.ROOT);
        if (lower.matches("null|none|undefined|n/a|n/d|sem sinopse[.!]?|sinopse não (?:disponível|disponibilizada nesta lista)[.!]?")
                ||value.matches("[\\s\\p{Punct}\\p{P}]+")) return "";
        return value;
    }
    static String synopsis(JSONObject item) {
        if(item==null)return "";
        return NativeParity.detailSynopsis(fact(item.opt("overview")),fact(item.opt("plot")),
                fact(item.opt("synopsis")),fact(item.opt("snapshot_plot")));
    }
    private static Object decodePeople(Object value) {
        if(value instanceof String){String raw=((String)value).trim();
            if(raw.startsWith("[")||raw.startsWith("{")){
                try{return new JSONArray(raw);}catch(Exception ignored){return null;}
            }
        }
        return value;
    }
    private static List<String[]> people(Object raw) {
        Object value=decodePeople(raw);List<String[]> result=new ArrayList<>();
        if(value instanceof JSONArray){JSONArray rows=(JSONArray)value;
            for(int i=0;i<Math.min(rows.length(),30);i++){
                Object person=rows.opt(i);
                if(person instanceof JSONObject){JSONObject p=(JSONObject)person;
                    String photo=fact(p.opt("photo"));if(photo.isEmpty())photo=fact(p.opt("profile_url"));
                    result.add(new String[]{fact(p.opt("name")),fact(p.opt("character")),photo});
                }else if(person instanceof String)result.add(new String[]{fact(person),"",""});
            }
        }else if(value instanceof String){
            for(String part:((String)value).split("[,;|]"))result.add(new String[]{fact(part),"",""});
        }
        for(java.util.Iterator<String[]> it=result.iterator();it.hasNext();){String[] person=it.next();if(person[0].isEmpty()||!person[0].matches("(?s).*\\p{L}.*"))it.remove();}
        return NativeFrenteC.cleanCast(result,24);
    }
    static List<String[]> cast(JSONObject source) {
        if(source==null)return new ArrayList<>();
        List<String[]> result=people(source.opt("cast"));
        return result.isEmpty()?people(source.opt("actors")):result;
    }
    private static String listText(Object object){
        Object value=decodePeople(object);if(value instanceof JSONArray){
            List<String> names=new ArrayList<>();JSONArray a=(JSONArray)value;
            for(int i=0;i<Math.min(a.length(),24);i++){Object row=a.opt(i);String name=fact(row instanceof JSONObject?((JSONObject)row).opt("name"):row);if(!name.isEmpty())names.add(name);}
            return androidFreeJoin(names);
        }
        return fact(value);
    }
    private static String androidFreeJoin(List<String> list){StringBuilder out=new StringBuilder();for(String value:list){if(out.length()>0)out.append(", ");out.append(value);}return out.toString();}
    private static void put(JSONObject out,String key,Object value){try{out.put(key,value);}catch(Exception ignored){}}
    static JSONObject merge(JSONObject previous,JSONObject fresh) {
        JSONObject out=new JSONObject();
        // Only canonical textual values survive an empty/partial update. Other
        // response fields (artwork verdicts, related rows) keep latest semantics.
        if(previous!=null)for(java.util.Iterator<String> it=previous.keys();it.hasNext();){String k=it.next();put(out,k,previous.opt(k));}
        if(fresh!=null)for(java.util.Iterator<String> it=fresh.keys();it.hasNext();){String k=it.next();Object value=fresh.opt(k);if(value!=null&&value!=JSONObject.NULL)put(out,k,value);}
        String plot=synopsis(fresh);if(plot.isEmpty())plot=synopsis(previous);
        put(out,"overview",plot);
        // Canonical synopsis prevents blank aliases replacing valid cached facts.
        List<String[]> cast=cast(fresh);List<String[]> priorCast=cast(previous);
        if(cast.isEmpty())cast=priorCast;
        else for(String[] person:cast)for(String[] before:priorCast)if(person[0].equalsIgnoreCase(before[0])){
            if(person[1].isEmpty())person[1]=before[1];
            if(person[2].isEmpty())person[2]=before[2];
            break;
        }
        JSONArray people=new JSONArray();for(String[] row:cast){JSONObject p=new JSONObject();put(p,"name",row[0]);put(p,"character",row[1]);put(p,"photo",row[2]);people.put(p);}put(out,"cast",people);
        for(String key:new String[]{"title","name","year","rating","category_name","category","duration","runtime","genre","director"}){
            String next=fresh==null?"":fact(fresh.opt(key));String old=previous==null?"":fact(previous.opt(key));
            Object chosen=!next.isEmpty()?fresh.opt(key):!old.isEmpty()?previous.opt(key):"";
            if(!fact(chosen).isEmpty())put(out,key,chosen);
        }
        for(String[] alias:new String[][]{{"director","directors"},{"genre","genres"},{"duration","runtime_minutes"}}){
            String next=fresh==null?"":fact(fresh.opt(alias[0]));if(next.isEmpty()&&fresh!=null)next=listText(fresh.opt(alias[1]));
            if(next.isEmpty()&&previous!=null){next=fact(previous.opt(alias[0]));if(next.isEmpty())next=listText(previous.opt(alias[1]));}
            if(!next.isEmpty())put(out,alias[0],next);
        }
        // Cache/merge never resurrects a revoked artwork source.
        if(fresh!=null)for(String[] role:new String[][]{{"poster_source","poster","poster_url","thumb","cover","logo","snapshot_logo","tmdb_poster"},{"backdrop_source","backdrop","backdrop_url","backdrop_thumb","snapshot_backdrop","tmdb_backdrop"}}){
            if("none".equals(fresh.optString(role[0])))for(int i=1;i<role.length;i++)out.remove(role[i]);
        }
        return out;
    }
}
