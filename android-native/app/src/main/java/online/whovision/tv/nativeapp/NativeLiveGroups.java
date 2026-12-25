package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Groups authorized provider rows; never invents a stream or changes its reference. */
final class NativeLiveGroups {
    private static final String TECH="(?:FULL[\\s-]*HD|ULTRA[\\s-]*HD|(?:2160|1440|1080|720|576|540|480|360|240)\\s*[PI]|(?:4K|UHD|QHD|FHD|HD|SD)(?:26[45]|[1-9][0-9]?|[¹²³⁴⁵⁶⁷⁸⁹])?|H[. -]?26[45]|HEVC|AVC|(?:24|25|30|50|60)\\s*FPS|BACKUP|ALT)";
    private static final Pattern TAIL=Pattern.compile("(?iu)(?:^|[\\s|:/._-]+)("+TECH+")(?:\\s*[*★☆]+)?$");
    private static final Pattern LEAD=Pattern.compile("(?iu)^("+TECH+")(?=$|[\\s|:/,._+\\-])");
    private static final Pattern WRAP=Pattern.compile("(?:\\[([^\\[\\]]+)\\]|\\(([^()]+)\\))(?:\\s*[*★☆]+)?$");
    private final LinkedHashMap<String,JSONObject> groups=new LinkedHashMap<>();
    final JSONArray items=new JSONArray();
    private static final class Parsed {String base;final java.util.ArrayList<String> tags=new java.util.ArrayList<>();}
    private static void tag(Parsed q,String value){
        String t=value.toUpperCase(Locale.ROOT).replaceAll("[.\\s-]","");
        if("FULLHD".equals(t))t="FHD";else if("ULTRAHD".equals(t))t="UHD";else if("HEVC".equals(t))t="H265";else if("AVC".equals(t))t="H264";
        for(int i=0;i<9;i++)t=t.replace("¹²³⁴⁵⁶⁷⁸⁹".substring(i,i+1),String.valueOf(i+1));
        if(!q.tags.contains(t))q.tags.add(0,t);
    }
    private static Parsed parse(String input){
        Parsed q=new Parsed();String source=input==null?"":input.trim().replaceAll("\\s+"," "),base=source;
        while(!base.isEmpty()){
            Matcher w=WRAP.matcher(base);
            if(w.find()){
                String inner=(w.group(1)==null?w.group(2):w.group(1)).trim();
                java.util.ArrayList<String> pieces=new java.util.ArrayList<>();
                while(!inner.isEmpty()){Matcher lead=LEAD.matcher(inner);if(!lead.find())break;pieces.add(lead.group(1));inner=inner.substring(lead.end()).replaceFirst("^[\\s|:/,._+\\-]+","");}
                if(inner.isEmpty()&&!pieces.isEmpty()){for(int k=pieces.size()-1;k>=0;k--)tag(q,pieces.get(k));base=base.substring(0,w.start()).replaceFirst("[\\s|:/._-]+$","");continue;}
            }
            Matcher tail=TAIL.matcher(base);if(!tail.find())break;
            tag(q,tail.group(1));base=base.substring(0,tail.start()).replaceFirst("[\\s|:/._-]+$","");
        }
        // Accept leading technical labels only when explicitly separated or bracketed.
        Matcher prefix=Pattern.compile("(?iu)^\\s*(?:\\[("+TECH+")\\]|\\(("+TECH+")\\)|("+TECH+")\\s*[|:·-])\\s*").matcher(base);
        if(prefix.find()){for(int i=1;i<=3;i++)if(prefix.group(i)!=null){tag(q,prefix.group(i));break;}base=base.substring(prefix.end()).trim();}
        q.base=base.isEmpty()?source:base;return q;
    }
    static String quality(JSONObject item){if(item==null)return "Sem rótulo";Parsed q=parse(item.optString("name",""));return q.tags.isEmpty()?"Sem rótulo":androidTextJoin(q.tags);}
    static String choiceLabel(JSONObject item){
        String declared=quality(item);
        return "Sem rótulo".equals(declared)?"Fonte · resolução não informada":declared+" · lista";
    }
    private static String androidTextJoin(java.util.List<String> labels){StringBuilder s=new StringBuilder();for(String l:labels){if(s.length()>0)s.append(" · ");s.append(l);}return s.toString();}
    static String name(JSONObject item){if(item==null)return "Canal";return parse(item.optString("_wv_channel_name",item.optString("name","Canal"))).base;}
    static String baseKey(JSONObject item){
        String station=item.optString("station_key","").trim();
        String raw=station.isEmpty()?name(item):station;
        if(station.isEmpty()){
            String cat=item.optString("category_name",item.optString("category","")).toUpperCase(Locale.ROOT).replaceAll("[\\s|:/_-]+"," ").trim();
            if(cat.matches(".*(?:^| )AO VIVO(?: |$).*"))raw=raw.replaceFirst("(?iu) AO VIVO$","");
            if(cat.matches("PREMIERE CLUBES(?: AO VIVO)?")&&raw.matches("(?iu)PREMIERE [0-9]+"))raw+=" CLUBES";
        }
        return java.text.Normalizer.normalize(raw,java.text.Normalizer.Form.NFC).replaceAll("\\s+"," ").toLowerCase(Locale.ROOT).replaceAll("(^|[^a-z0-9])0+(\\d+)(?=$|[^a-z0-9])","$1$2");
    }
    static String key(JSONObject item){return baseKey(item);}
    static boolean sameStation(JSONObject a,JSONObject b){return a!=null&&b!=null&&baseKey(a).equals(baseKey(b));
    }
    static String identity(JSONObject row){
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
    /** Server live index count represents distinct stations, not source variants or loaded rows. */
    static int indexedCount(JSONObject page){return page!=null&&page.optBoolean("live_index",false)?Math.max(-1,page.optInt("count",-1)):-1;}
    static int displayCount(int indexed,int loaded,boolean complete){return indexed>=0?indexed:complete?Math.max(0,loaded):-1;}
    static JSONObject source(JSONObject item){JSONArray a=variants(item);JSONObject first=a.optJSONObject(0);return first==null?item:first;}
}
