package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Groups authorized provider rows; never invents a stream or changes its reference. */
final class NativeLiveGroups {
    private static final Pattern QUALITY=Pattern.compile("(?iu)(?:[\\s|_·:/-]+|\\s*\\[|\\s*\\()((?:4K|UHD|FHD|FULL\\s*HD|HD|SD|(?:2160|1080|720|576|480|360)[PI]?))(?:\\s*[\\])])?\\s*$");
    private static final Pattern PREFIX=Pattern.compile("(?iu)^\\s*(?:\\[(4K|UHD|FHD|FULL\\s*HD|HD|SD|1080P|720P)\\]|\\((4K|UHD|FHD|FULL\\s*HD|HD|SD|1080P|720P)\\)|(4K|UHD|FHD|FULL\\s*HD|HD|SD|1080P|720P)\\s*[|:·-])\\s*");
    private final LinkedHashMap<String,JSONObject> groups=new LinkedHashMap<>();
    final JSONArray items=new JSONArray();
    static String quality(JSONObject item){
        String raw=item.optString("name","").trim();Matcher m=QUALITY.matcher(raw);String value=null;if(m.find())value=m.group(1);else{Matcher prefix=PREFIX.matcher(raw);if(prefix.find())for(int i=1;i<=3;i++)if(prefix.group(i)!=null){value=prefix.group(i);break;}}if(value==null)return "Original";
        String q=value.toUpperCase(Locale.ROOT).replaceAll("\\s+","");
        if(q.equals("4K")||q.equals("UHD")||q.startsWith("2160"))return "4K / UHD";
        if(q.equals("FHD")||q.equals("FULLHD")||q.startsWith("1080"))return "Full HD";
        if(q.equals("HD")||q.startsWith("720"))return "HD";
        if(q.equals("SD")||q.startsWith("576")||q.startsWith("480"))return "SD";
        return q;
    }
    static String name(JSONObject item){
        if(item==null)return "Canal";
        String n=item.optString("_wv_channel_name",item.optString("name","Canal")).trim();
        n=PREFIX.matcher(n).replaceFirst("");Matcher m=QUALITY.matcher(n);while(m.find()){n=n.substring(0,m.start()).trim();m=QUALITY.matcher(n);}
        return n.isEmpty()?item.optString("name","Canal"):n;
    }
    static String key(JSONObject item){
        String category=item.optString("category_name",item.optString("group",item.optString("category","")));
        return category.trim().toLowerCase(Locale.ROOT)+"|"+name(item).replaceAll("\\s+"," ").toLowerCase(Locale.ROOT);
    }
    private static String identity(JSONObject row){
        return row.has("seq")?"m:"+row.optString("seq"):"x:"+row.optString("category")+":"+row.optString("id");
    }
    static JSONArray variants(JSONObject item){
        if(item==null)return new JSONArray();
        JSONArray a=item.optJSONArray("_wv_variants");
        return a==null?new JSONArray().put(item):a;
    }
    void add(JSONArray rows){
        if(rows==null)return;
        for(int i=0;i<rows.length();i++){
            JSONObject row=rows.optJSONObject(i);if(row==null||!"live".equals(row.optString("kind")))continue;
            String key=key(row);JSONObject parent=groups.get(key);
            if(parent==null){
                try{
                    parent=new JSONObject(row.toString());parent.remove("_wv_variants");
                    parent.put("_wv_channel_name",name(row));parent.put("_wv_variants",new JSONArray());
                    groups.put(key,parent);items.put(parent);
                }catch(Exception invalid){continue;}
            }
            JSONArray sources=parent.optJSONArray("_wv_variants");
            String ref=identity(row);boolean duplicate=false;
            for(int j=0;j<sources.length();j++)if(ref.equals(identity(sources.optJSONObject(j)))){duplicate=true;break;}
            if(!duplicate){sources.put(row);for(String field:new String[]{"thumb","logo","poster","poster_url","cover","snapshot_logo","tvg_logo","epg_now","epg_next","epg_start","epg_end"})try{if(parent.optString(field,"").isEmpty()&&row.has(field))parent.put(field,row.opt(field));}catch(Exception ignored){}}
        }
    }
    static JSONObject source(JSONObject item){JSONArray a=variants(item);JSONObject first=a.optJSONObject(0);return first==null?item:first;}
}
