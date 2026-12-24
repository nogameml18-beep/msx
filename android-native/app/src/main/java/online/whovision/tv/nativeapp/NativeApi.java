package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
import org.json.JSONException;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.regex.Pattern;

/** JSON-only, same WhoVision backend contract. Never prints auth or media URLs. */
final class NativeApi {
    static final String ORIGIN = "https://tv.whovision.online";
    static final Pattern BEARER = Pattern.compile("[A-Za-z0-9_-]{43}");
    interface Transport { JSONObject call(String path, JSONObject body, String bearer) throws Exception; }
    static final class ApiError extends IOException {
        final int status; final String state,errorCode;
        ApiError(int status,String state){this(status,state,"");}
        ApiError(int status,String state,String errorCode){super("Consulta indisponível ("+status+").");this.status=status;this.state=state;this.errorCode=errorCode;}
    }
    static JSONObject json(Object... pairs) {
        JSONObject o=new JSONObject();try {for(int i=0;i<pairs.length;i+=2) if(pairs[i+1]!=null)o.put((String)pairs[i],pairs[i+1]);} catch(JSONException invalid){throw new IllegalArgumentException("Dados inválidos",invalid);} return o;
    }
    private final Transport transport;
    NativeApi(){this(NativeApi::http);}
    NativeApi(Transport t){transport=t;}
    static String httpMethod(String path,JSONObject data){
        if(data==null)return "GET";
        return path.startsWith("/api/device/profile-cloud?version=")?"PUT":"POST";
    }
    private static JSONObject http(String path,JSONObject data,String bearer)throws Exception {
        if(!path.startsWith("/api/") || path.startsWith("//") || path.contains("\n") || path.contains(".."))throw new IOException("Rota inválida");
        HttpURLConnection c=(HttpURLConnection)new URL(ORIGIN+path).openConnection();
        try {
            c.setInstanceFollowRedirects(false);c.setConnectTimeout(8000);c.setReadTimeout(13000);c.setUseCaches(false);
            c.setRequestProperty("Accept","application/json");c.setRequestProperty("Cache-Control","no-store");
            if(bearer!=null)c.setRequestProperty("Authorization","Bearer "+bearer);
            if(data!=null){c.setRequestMethod(httpMethod(path,data));c.setRequestProperty("Origin",ORIGIN);c.setRequestProperty("Content-Type","application/json; charset=utf-8");c.setDoOutput(true);byte[] buf=data.toString().getBytes(StandardCharsets.UTF_8);c.setFixedLengthStreamingMode(buf.length);try(OutputStream out=c.getOutputStream()){out.write(buf);}}
            int status=c.getResponseCode();boolean ok=status>=200&&status<300;
            InputStream input=ok?c.getInputStream():c.getErrorStream();
            if(input==null)throw new ApiError(status,"");
            String raw;try(InputStream in=input;ByteArrayOutputStream out=new ByteArrayOutputStream()) {byte[] b=new byte[8192];int n;while((n=in.read(b))>=0){if(out.size()+n>2*1024*1024)throw new IOException("Resposta grande demais");out.write(b,0,n);}raw=new String(out.toByteArray(),StandardCharsets.UTF_8);}
            if(!ok){String state="",code="";try{JSONObject error=new JSONObject(raw);state=error.optString("state");code=error.optString("error_code");}catch(JSONException ignored){}throw new ApiError(status,state,code);}
            if(raw.trim().startsWith("["))return json("items",new JSONArray(raw));
            return new JSONObject(raw);
        } finally {c.disconnect();}
    }
    static final class Session {
        final String token, revision, mode, code, playlist;
        final long expires;
        Session(String token, JSONObject status) throws IOException {
            if(!BEARER.matcher(token).matches())throw new ApiError(401,"invalid");if(!"active".equals(status.optString("status")))throw new ApiError(403,status.optString("status","blocked"));
            if(!status.optBoolean("catalog_v3") || status.optBoolean("playlist_detached") || status.optString("revision").isEmpty())throw new ApiError(409,"waiting");
            String m=status.optString("catalog_mode");if(!m.equals("xtream")&&!m.equals("m3u"))throw new IOException("Catálogo incompatível");
            this.token=token;this.revision=status.optString("revision");this.mode=m;this.code=status.optString("code");this.playlist=status.optString("playlist_id");this.expires=status.optLong("expires");
        }
    }
    Session status(String mac,String token)throws Exception {return status(mac,token,true);}
    Session status(String mac,String token,boolean warm)throws Exception {
        JSONObject s=transport.call("/api/device/status",json("token",token,"native_mac",mac,"catalog",false,"supports_v3",true,"supports_xtream",true,"entry_diagnostics",true,"home_warmup",warm),null);
        return new Session(token,s);
    }
    Session open(String mac)throws Exception {
        if(mac==null||!mac.matches("(?:[A-F0-9]{2}:){5}[A-F0-9]{2}"))throw new IOException("MAC fixo indisponível");
        JSONObject result=transport.call("/api/android/device/session",json("action","open","native_mac",mac),null);
        String token=result.optString("token");
        if(!BEARER.matcher(token).matches()||!mac.equalsIgnoreCase(result.optString("mac"))||!result.optString("code").matches("[A-F0-9]{10}"))throw new IOException("Sessão inválida");
        return status(mac,token);
    }
    JSONObject call(Session s,String path,Object... args)throws Exception {
        JSONObject body=json(args);body.put("token",s.token);body.put("version",s.revision);
        return transport.call("/api/device/"+path,body,null);
    }
    static boolean playlistId(Session s,String id){
        return id!=null&&s.code.matches("[A-F0-9]{10}")&&(id.equals(s.code)||id.matches(java.util.regex.Pattern.quote(s.code)+":[0-9a-f]{32}"));
    }
    JSONArray playlists(Session s)throws Exception {
        JSONArray rows=array(transport.call("/api/device/playlists",json("token",s.token),null),"items"),result=new JSONArray();
        for(int n=0;n<rows.length();n++){JSONObject row=rows.optJSONObject(n);if(row!=null&&row.optBoolean("ready")&&playlistId(s,row.optString("id"))&&!row.optString("name").isEmpty())result.put(row);}
        return result;
    }
    void selectPlaylist(Session s,String id)throws Exception {
        if(!playlistId(s,id))throw new IOException("Lista não vinculada");
        transport.call("/api/device/playlists/select",json("token",s.token,"playlist",id),null);
    }
    JSONObject refreshPlaylist(Session s,String id)throws Exception {
        if(!playlistId(s,id)||!s.playlist.isEmpty()&&!id.equals(s.playlist))throw new IOException("Lista alterada");
        return transport.call("/api/device/playlists/refresh",json("token",s.token,"playlist",id,"revision",s.revision),null);
    }
    JSONObject playlistRefreshStatus(Session s,String id,String job)throws Exception {
        if(!playlistId(s,id)||job==null||!job.matches("[a-zA-Z0-9_-]{1,80}"))throw new IOException("Atualização inválida");
        return transport.call("/api/device/playlists/refresh-status",json("token",s.token,"playlist",id,"id",job),null);
    }
    JSONObject parental(Session s,String action,String pin,String newPin)throws Exception {
        if(!action.matches("status|setup|enable|disable|change|lock"))throw new IOException("Ação de proteção inválida");
        boolean requiresPin=action.matches("setup|enable|disable|change");
        if(requiresPin&&(pin==null||!pin.matches("[0-9]{4}"))||action.equals("change")&&(newPin==null||!newPin.matches("[0-9]{4}")))throw new IOException("Informe quatro números");
        JSONObject result=transport.call("/api/device/parental",json("token",s.token,"action",action,"pin",requiresPin?pin:null,"new_pin",action.equals("change")?newPin:null),null);
        if(!(result.opt("configured") instanceof Boolean)||!(result.opt("enabled") instanceof Boolean))throw new IOException("Resposta da proteção inválida");
        return result;
    }
    JSONObject recoveryPrepare(Session s,String mac)throws Exception {
        if(mac==null||!mac.matches("(?:[A-F0-9]{2}:){5}[A-F0-9]{2}"))throw new IOException("MAC indisponível");
        JSONObject result=transport.call("/api/android/device/recovery",json("action","prepare","native_mac",mac,"token",s.token),null);
        if(!result.optString("recovery_code").matches("[A-Z2-7]{4}(?:-[A-Z2-7]{4}){3}")||result.optLong("expires_at",0)<=System.currentTimeMillis()/1000)throw new IOException("Resposta de recuperação inválida");
        return result;
    }
    String recoveryRestore(String mac,String code)throws Exception {
        if(mac==null||!mac.matches("(?:[A-F0-9]{2}:){5}[A-F0-9]{2}")||code==null||!code.toUpperCase(java.util.Locale.US).replaceAll("[-\\s]","").matches("[A-Z2-7]{16}"))throw new IOException("Código inválido");
        JSONObject result=transport.call("/api/android/device/recovery",json("action","restore","native_mac",mac,"recovery_code",code),null);
        String token=result.optString("token");if(!BEARER.matcher(token).matches()||!mac.equalsIgnoreCase(result.optString("mac"))||!result.optString("code").matches("[A-F0-9]{10}"))throw new IOException("Resposta de recuperação inválida");
        return token;
    }
    JSONObject metadata(Session s,JSONObject item)throws Exception {
        String kind=item.optString("kind");
        if(item.optBoolean("adult")||!kind.matches("movie|series"))throw new IOException("Detalhes indisponíveis");
        JSONObject ref=NativeProfiles.ref(s,item);
        return call(s,kind.equals("series")?"msx/series/details":"movie/details",
            "seq",s.mode.equals("m3u")?ref.optInt("seq"):null,
            "category",s.mode.equals("xtream")?ref.optString("category"):null,
            "id",s.mode.equals("xtream")?ref.optString("id"):null,"parental_filter",true);
    }
    JSONArray search(Session s,String kind,String term)throws Exception {
        String query=term==null?"":term.trim();if(query.isEmpty()||query.length()>180||!kind.matches("movie|series|live"))throw new IOException("Busca inválida");
        if("live".equals(kind)){
            if(s.mode.equals("xtream"))return family(array(call(s,"xtream/search","kind","live","query",query,"limit",36,"parental_filter",true,"artwork_thumbs",true),"items"));
            return family(array(call(s,"catalog/page","kind","live","query",query,"limit",36,"parental_filter",true,"artwork_thumbs",true),"items"));
        }
        return family(array(vod(s,kind,"","",query,0),"items"));
    }
    JSONObject profileCloud(Session s,JSONObject changes)throws Exception {
        if(!s.revision.matches("[a-f0-9]{32}|[a-f0-9]{64}"))throw new IOException("Revisão incompatível");
        return transport.call("/api/device/profile-cloud?version="+s.revision,changes,s.token);
    }
    JSONObject profilePresence(Session s,String profile,String instance,String action)throws Exception {
        return transport.call("/api/device/profile-cloud/presence",json("version",s.revision,"profile",profile,"session",instance,"action",action),s.token);
    }
    JSONArray epg(Session s,JSONObject item)throws Exception {
        JSONObject result=s.mode.equals("xtream")?call(s,"xtream/epg","kind","live","category",item.optString("category"),"id",item.optString("id"),"day",true):
            call(s,"catalog/epg","seq",item.optInt("seq",-1),"day",true);
        return array(result,"items","epg","programs");
    }
    JSONObject home(Session s,String kind)throws Exception {return call(s,"catalog/home","kind",kind,"home_fast",true,"artwork_thumbs",true,"parental_filter",true);}
    JSONObject vod(Session s,String kind,String category,String catKey,String query,int after)throws Exception {
        if(!kind.equals("movie")&&!kind.equals("series"))throw new IOException("Tipo inválido");
        return call(s,"catalog/vod-browse","kind",kind,"category",emptyToNull(category),"cat_key",emptyToNull(catKey),"query",query,"offset",Math.max(0,after),"order","az","limit",36,"artwork_thumbs",true,"category_keys",true,"parental_filter",true);
    }
    JSONObject live(Session s,String category,String catKey,int after)throws Exception {
        String path=s.mode.equals("xtream")?"xtream/page":"catalog/page";
        return call(s,path,"kind","live","category",emptyToNull(category),"cat_key",emptyToNull(catKey),"after",Math.max(0,after),"limit",36,"live_index",true,"artwork_thumbs",true,"parental_filter",true);
    }
    JSONArray liveCategories(Session s)throws Exception {
        if(s.mode.equals("xtream")){JSONObject d=call(s,"xtream/categories","kind","live","category_keys",true,"parental_filter",true);return array(d,"categories","items");}
        JSONArray rows=array(call(s,"catalog/summary","parental_filter",true,"category_keys",true),"groups","items"),out=new JSONArray();
        for(int n=0;n<rows.length();n++){JSONObject r=rows.optJSONObject(n);if(r!=null&&"live".equals(r.optString("kind"))&&!r.optBoolean("adult"))out.put(r);}return out;
    }
    static String categoryId(JSONObject category){return category.optString("id",category.optString("category_id",category.optString("category")));}
    static String categoryName(JSONObject category){return category.optString("name",category.optString("category_name",category.optString("category","Categoria")));}
    static JSONArray sportsCategories(JSONArray groups){
        JSONArray result=new JSONArray();for(int n=0;n<groups.length();n++){
            JSONObject group=groups.optJSONObject(n);if(group==null||group.optBoolean("adult")||categoryId(group).isEmpty())continue;
            String name=java.text.Normalizer.normalize(categoryName(group),java.text.Normalizer.Form.NFD).replaceAll("\\p{M}","").toLowerCase(java.util.Locale.ROOT);
            if(name.matches(".*(?:futebol|esport|sport|premiere|jogos|nba|espn|soccer).*"))result.put(group);
        }return result;
    }
    JSONObject sports(Session s,String category,String key,int after)throws Exception{
        JSONArray groups=sportsCategories(liveCategories(s));JSONObject choice=null;
        for(int n=0;n<groups.length();n++){JSONObject group=groups.optJSONObject(n);if(group!=null&&categoryId(group).equals(category)&&group.optString("cat_key").equals(key)){choice=group;break;}}
        if(choice==null&&groups.length()>0){choice=groups.optJSONObject(0);after=0;}
        if(choice==null)return json("categories",groups,"items",new JSONArray(),"count",0);
        JSONObject result=live(s,categoryId(choice),choice.optString("cat_key"),after);
        result.put("categories",groups);result.put("sports_category",choice);return result;
    }
    JSONObject episodes(Session s,JSONObject item)throws Exception {
        if(s.mode.equals("xtream")){JSONObject d=call(s,"xtream/resolve","kind","series","category",item.optString("category"),"id",item.optString("id"),"artwork_thumbs",true);String grant=d.optString("token");if(grant.isEmpty())throw new IOException("Temporadas indisponíveis");return call(s,"xtream/episodes","item_token",grant,"artwork_thumbs",true);}
        return call(s,"catalog/episodes","seq",item.optInt("seq",-1),"artwork_thumbs",true);
    }
    String authorize(Session s,JSONObject item)throws Exception {
        String kind=item.optString("kind");if(item.optBoolean("adult"))throw new IOException("Conteúdo restrito");if(!kind.equals("movie")&&!kind.equals("live")&&!kind.equals("episode"))throw new IOException("Selecione um título reproduzível");
        JSONObject r;
        if(s.mode.equals("xtream")){
            String grant=item.optString("token");if(grant.isEmpty())grant=item.optString("item_token");
            if(grant.isEmpty()&&kind.equals("episode")){
                JSONObject series=json("category",item.optString("category"),"id",item.optString("series_id"));
                JSONArray es=array(episodes(s,series),"episodes","items");
                for(int n=0;n<es.length();n++){JSONObject ep=es.optJSONObject(n);if(ep!=null&&item.optString("id").equals(ep.optString("id"))){grant=ep.optString("token",ep.optString("item_token"));break;}}
            }else if(grant.isEmpty())grant=call(s,"xtream/resolve","kind",kind,"category",item.optString("category"),"id",item.optString("id")).optString("token");
            if(grant.isEmpty())throw new IOException("Não foi possível autorizar o título");
            r=call(s,"xtream/play","item_token",grant,"category",item.optString("category"),"relay_hls",false,"tv_relay",false,"live_open",kind.equals("live"));
        }else{int seq=item.optInt("seq",-1);if(seq<0)throw new IOException("Título sem identificador");r=call(s,"catalog/play","seq",seq,"relay_hls",false,"tv_relay",false,"live_open",kind.equals("live"));}
        String url=r.optString("url");if(url.isEmpty())url=r.optString("hls_url");if(url.startsWith("/"))url=ORIGIN+url;
        if(!NativeMediaPolicy.https(url))throw new IOException("Fonte segura HTTPS indisponível");return url;
    }
    static JSONArray family(JSONArray rows){JSONArray result=new JSONArray();for(int i=0;i<rows.length();i++){JSONObject o=rows.optJSONObject(i);if(o!=null&&!o.optBoolean("adult"))result.put(o);}return result;}
    static JSONArray ranked(JSONObject payload,String shelf){JSONArray all=family(array(payload,"items"));JSONObject shelves=payload.optJSONObject("shelves");JSONArray refs=shelves==null?null:shelves.optJSONArray(shelf),out=new JSONArray();if(refs==null)return out;for(int i=0;i<refs.length();i++){String id=refs.optString(i);for(int j=0;j<all.length();j++){JSONObject r=all.optJSONObject(j);if(r!=null&&id.equals(r.optString("id",r.optString("seq")))){out.put(r);break;}}}return out;}
    static JSONArray array(JSONObject data,String... names){for(String name:names){JSONArray a=data.optJSONArray(name);if(a!=null)return a;}return new JSONArray();}
    private static String emptyToNull(String s){return s==null||s.isEmpty()?null:s;}
}
