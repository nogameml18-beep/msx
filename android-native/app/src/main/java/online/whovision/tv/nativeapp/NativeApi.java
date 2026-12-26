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
        final int status; final String state,errorCode,serverMessage;final int upstream;
        // Activation diagnostics (counts only, never credentials): lets the
        // login screen tell the truth about a linked/indexing playlist.
        String playlistStatus="",catalogState="";long itemsCount=0;boolean playlistLinked=false,playlistDetached=false;long retryAfterMs=0;
        ApiError withPlaylist(JSONObject status){
            playlistStatus=status.optString("playlist_status");catalogState=status.optString("catalog_state");
            playlistDetached=status.optBoolean("playlist_detached")||"detached".equals(catalogState);
            itemsCount=status.optLong("items_count");
            playlistLinked=status.optBoolean("playlist_linked")||itemsCount>0
                ||"ready_partial".equals(playlistStatus)||"ready_complete".equals(playlistStatus);
            return this;}
        ApiError(int status,String state){this(status,state,"","",0);}
        ApiError(int status,String state,String errorCode){this(status,state,errorCode,"",0);}
        ApiError(int status,String state,String errorCode,String serverMessage,int upstream){
            super(serverMessage==null||serverMessage.isEmpty()?"Consulta indisponível ("+status+").":serverMessage);
            this.status=status;this.state=state;this.errorCode=errorCode;
            this.serverMessage=serverMessage==null?"":serverMessage;this.upstream=upstream;}
        boolean revisionConflict(){String m=java.text.Normalizer.normalize(serverMessage,java.text.Normalizer.Form.NFD).replaceAll("\\p{M}","").toLowerCase(java.util.Locale.ROOT);return (status==400||status==409)&&(m.contains("lista alterada")||m.contains("atualize o catalogo")||"revision_conflict".equals(errorCode));}
        boolean authenticatedCatalogueWait(){return status==409&&!playlistDetached&&(revisionConflict()||"waiting".equals(state)&&(playlistLinked||"loading".equals(catalogState)||"validating".equals(playlistStatus)||"importing".equals(playlistStatus)||"preparing".equals(playlistStatus)));}
        NativeParity.LoginFailure loginFailure(){
            return NativeParity.loginFailure(status,state,errorCode,upstream,serverMessage);}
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
            c.setInstanceFollowRedirects(false);boolean presence=path.equals("/api/device/player-presence");c.setConnectTimeout(presence?3000:8000);c.setReadTimeout(presence?3000:path.equals("/api/device/provider/connect")?45000:13000);c.setUseCaches(false);
            c.setRequestProperty("Accept","application/json");c.setRequestProperty("Cache-Control","no-store");
            if(bearer!=null)c.setRequestProperty("Authorization","Bearer "+bearer);
            if(data!=null){c.setRequestMethod(httpMethod(path,data));c.setRequestProperty("Origin",ORIGIN);c.setRequestProperty("Content-Type","application/json; charset=utf-8");c.setDoOutput(true);byte[] buf=data.toString().getBytes(StandardCharsets.UTF_8);c.setFixedLengthStreamingMode(buf.length);try(OutputStream out=c.getOutputStream()){out.write(buf);}}
            int status=c.getResponseCode();boolean ok=status>=200&&status<300;
            InputStream input=ok?c.getInputStream():c.getErrorStream();
            if(input==null){ApiError failure=new ApiError(status,"");String wait=c.getHeaderField("Retry-After");if(wait!=null)failure.retryAfterMs=NativeRecoveryPolicy.vodRetryDelayMs(wait);throw failure;}
            String raw;try(InputStream in=input;ByteArrayOutputStream out=new ByteArrayOutputStream()) {byte[] b=new byte[8192];int n;while((n=in.read(b))>=0){if(out.size()+n>2*1024*1024)throw new IOException("Resposta grande demais");out.write(b,0,n);}raw=new String(out.toByteArray(),StandardCharsets.UTF_8);}
            if(!ok){String state="",code="",message="";int upstream=0;long delay=0;try{JSONObject error=new JSONObject(raw);state=error.optString("state");code=error.optString("error_code");message=error.optString("error",error.optString("message"));upstream=error.optInt("failure_http_status",error.optInt("http_status",0));delay=Math.max(0L,Math.min(Long.MAX_VALUE/2,error.optLong("retry_after_ms",0)));}catch(JSONException ignored){}ApiError failure=new ApiError(status,state,code,message,upstream);String wait=c.getHeaderField("Retry-After");failure.retryAfterMs=wait==null?delay:Math.max(delay,NativeRecoveryPolicy.vodRetryDelayMs(wait));throw failure;}
            if(raw.trim().startsWith("["))return json("items",new JSONArray(raw));
            return new JSONObject(raw);
        } finally {c.disconnect();}
    }
    static final class Session {
        final String token, revision, mode, code, playlist;
        volatile String playlistStatus, listExpiry, brandName;
        volatile long expires, itemsCount, deviceRevision, parentalGeneration;
        // Parental unlock grant: memory only, revision-bound on the server,
        // never persisted or logged. Expires with the server TTL.
        private volatile String parentalGrant="";private volatile long parentalGrantUntil=0;
        void setParentalGrant(String grant,long ttlSeconds){
            parentalGrant=grant!=null&&BEARER.matcher(grant).matches()?grant:"";
            parentalGrantUntil=parentalGrant.isEmpty()?0:System.currentTimeMillis()+Math.max(0,ttlSeconds)*1000L;}
        void clearParentalGrant(){parentalGrant="";parentalGrantUntil=0;}
        boolean parentalUnlocked(){
            if(parentalGrant.isEmpty()||System.currentTimeMillis()>=parentalGrantUntil){clearParentalGrant();return false;}
            return true;}
        String parentalGrant(){return parentalUnlocked()?parentalGrant:"";}
        boolean parentalFilter(){return !parentalUnlocked();}
        Session(String token, JSONObject status) throws IOException {
            if(!BEARER.matcher(token).matches())throw new ApiError(401,"invalid");if(!"active".equals(status.optString("status")))throw new ApiError(403,status.optString("status","blocked")).withPlaylist(status);
            if(!status.optBoolean("catalog_v3") || status.optBoolean("playlist_detached") || status.optString("revision").isEmpty())throw new ApiError(409,"waiting").withPlaylist(status);
            String m=status.optString("catalog_mode");if(!m.equals("xtream")&&!m.equals("m3u"))throw new IOException("Catálogo incompatível");
            this.token=token;this.revision=status.optString("revision");this.mode=m;this.code=status.optString("code");this.playlist=status.optString("playlist_id");this.expires=status.optLong("expires");this.playlistStatus=status.optString("playlist_status","");this.itemsCount=status.optLong("items_count",0);this.listExpiry=status.optString("playlist_exp_date","");
            brandName=status.optString("brand_name","WhoVision");if(brandName.trim().isEmpty())brandName="WhoVision";
            deviceRevision=status.optLong("device_revision",0);parentalGeneration=status.optLong("parental_generation",0);
        }
        /** Keep in-flight callbacks bound to the same authorized Session when only admin metadata changed. */
        boolean updateMetadataFrom(Session next){
            if(next==null||!token.equals(next.token)||!code.equals(next.code)||!revision.equals(next.revision)||!mode.equals(next.mode)||!playlist.equals(next.playlist))return false;
            if(parentalGeneration!=next.parentalGeneration)clearParentalGrant();
            expires=next.expires;itemsCount=next.itemsCount;playlistStatus=next.playlistStatus;
            if(!next.listExpiry.isEmpty())listExpiry=next.listExpiry;
            brandName=next.brandName;deviceRevision=next.deviceRevision;parentalGeneration=next.parentalGeneration;
            return true;
        }
    }
    Session status(String mac,String token)throws Exception {return status(mac,token,true);}
    Session status(String mac,String token,boolean warm)throws Exception {return status(mac,token,warm,null,null);}
    Session status(String mac,String token,boolean warm,String platform,String appVersion)throws Exception {
        // Report the actually installed build in the authenticated heartbeat,
        // before a catalogue or profile needs to be ready.
        JSONObject s=transport.call("/api/device/status",json("token",token,"native_mac",mac,"catalog",false,"supports_v3",true,"supports_xtream",true,"entry_diagnostics",true,"home_warmup",warm,"platform",platform,"app_version",appVersion,"auto_refresh",appVersion==null?null:true),null);
        return new Session(token,s);
    }
    /** A previous catalogue/play 404 can mean a retired revision on older
     * servers. Revalidate identity once; never replay a numeric seq in a
     * different revision, even when its value happens to exist there. */
    boolean playbackRevisionChanged(Session old,String mac)throws Exception {
        Session next=status(mac,old.token,false);
        return !old.code.equals(next.code)||!old.playlist.equals(next.playlist)||!old.mode.equals(next.mode)||!old.revision.equals(next.revision);
    }
    Session open(String mac)throws Exception {return status(mac,openToken(mac));}
    String openToken(String mac)throws Exception {return openToken(mac,null);}
    String openToken(String mac,String installationProof)throws Exception {
        if(mac==null||!mac.matches("(?:[A-F0-9]{2}:){5}[A-F0-9]{2}"))throw new IOException("MAC fixo indisponível");
        if(installationProof!=null&&!BEARER.matcher(installationProof).matches())throw new IOException("Chave do aparelho indisponível");
        JSONObject result=transport.call("/api/android/device/session",json("action","open","native_mac",mac,"installation_proof",installationProof),null);
        String token=result.optString("token");
        if(!BEARER.matcher(token).matches()||!mac.equalsIgnoreCase(result.optString("mac"))||!result.optString("code").matches("[A-F0-9]{10}"))throw new IOException("Sessão inválida");
        return token;
    }
    /** Read-only availability probe. The subsequent open rechecks all authorization. */
    void checkInstallation(String mac,String proof)throws Exception {
        if(proof==null||!BEARER.matcher(proof).matches())throw new IOException("Chave do aparelho indisponível");
        JSONObject response=transport.call("/api/android/device/session",json("action","check","native_mac",mac,"installation_proof",proof),null);
        if(!"ready".equals(response.optString("state")))throw new ApiError(409,response.optString("state","waiting"));
    }
    void bindInstallation(String mac,String bearer,String proof)throws Exception {
        if(!BEARER.matcher(bearer).matches()||!BEARER.matcher(proof).matches())throw new IOException("Chave do aparelho inválida");
        JSONObject response=transport.call("/api/android/device/session",json("action","bind_installation","native_mac",mac,"token",bearer,"installation_proof",proof),null);
        if(!response.optBoolean("ok"))throw new IOException("Vínculo não confirmado");
    }
    JSONObject call(Session s,String path,Object... args)throws Exception {
        JSONObject body=json(args);body.put("token",s.token);body.put("version",s.revision);
        String grant=s.parentalGrant();
        if(!grant.isEmpty()&&!path.equals("catalog/home")&&!path.equals("catalog/summary"))
            body.put("parental_grant",grant);
        return transport.call("/api/device/"+path,body,null);
    }
    interface StageListener{void stage(String text);}
    /**
     * Provider login parity (código do provedor + usuário + senha).
     * New device: the fixed MAC identifies the device and the provider
     * credential proves the licence; the server binds/activates it with no
     * panel pre-registration. Import is polled with the one-time claim
     * proof, then the session is claimed. Returns the session token.
     * The password is only sent in this call and never stored.
     */
    String providerLogin(String mac,String provider,String username,String password,
                         StageListener listener)throws Exception{
        if(mac==null||!mac.matches("(?:[A-F0-9]{2}:){5}[A-F0-9]{2}"))throw new IOException("MAC fixo indisponível");
        String code=provider==null?"":provider.trim();
        if(code.isEmpty())throw new ApiError(400,"","", "Informe o código do provedor ou o DNS da sua lista.",0);
        if(username==null||username.trim().isEmpty())throw new ApiError(400,"","","Informe o usuário da sua lista.",0);
        if(password==null||password.isEmpty())throw new ApiError(400,"","","Informe a senha da sua lista.",0);
        long deadline=System.currentTimeMillis()+180000L;
        while(true){
            if(listener!=null)listener.stage("Etapa: verificando servidores do provedor…");
            JSONObject job;
            try{
                job=transport.call("/api/device/provider/connect",
                    json("native_mac",mac,"provider",code,"username",username,"password",password),null);
            }catch(ApiError e){
                // Panel import still running: wait and retry with the same
                // data instead of trapping the user in a generic message.
                if(e.status==409&&"importing".equals(e.state)&&System.currentTimeMillis()<deadline){
                    if(listener!=null)listener.stage("Etapa: importação da lista. Sua lista já está sendo importada. Aguardando…");
                    Thread.sleep(5000);continue;
                }
                throw e;
            }
            String ready=job.optString("token");
            if("ready".equals(job.optString("state"))&&BEARER.matcher(ready).matches())return ready;
            String id=job.optString("id"),proof=job.optString("claim_proof");
            if(!id.matches("[a-f0-9]{32}")||proof.isEmpty())
                throw new ApiError(502,"","","O servidor não confirmou a conexão com o provedor.",0);
            while(System.currentTimeMillis()<deadline){
                if(listener!=null)listener.stage("Etapa: importação da lista. Sincronizando sua lista…");
                Thread.sleep(2000);
                JSONObject poll=transport.call("/api/device/provider/status",
                    json("native_mac",mac,"claim_proof",proof,"id",id,"playlist",job.optString("playlist")),null);
                String state=poll.optString("state");
                if("ready".equals(state)){
                    if(listener!=null)listener.stage("Etapa: ativando este aparelho…");
                    JSONObject claimed=transport.call("/api/android/device/session",
                        json("action","claim","native_mac",mac,"job",id,"proof",proof),null);
                    String token=claimed.optString("token");
                    if(!BEARER.matcher(token).matches())
                        throw new ApiError(502,"","","Sessão não confirmada após a importação.",0);
                    return token;
                }
                if("failed".equals(state)){
                    throw new ApiError(poll.optInt("failure_http_status",poll.optInt("http_status",0)),
                        "failed",poll.optString("error_code","import_failed"),
                        poll.optString("message"),poll.optInt("failure_http_status",0));
                }
                if(!"queued".equals(state)&&!"running".equals(state))
                    throw new ApiError(502,state,"","Estado inesperado da importação: "+state,0);
            }
            throw new ApiError(408,"importing","temporary",
                "A lista ainda está sendo preparada. Ela abre sozinha quando terminar; os dados foram mantidos para tentar novamente sem redigitar.",0);
        }
    }
    static boolean playlistId(Session s,String id){
        return id!=null&&s.code.matches("[A-F0-9]{10}")&&(id.equals(s.code)||id.matches(java.util.regex.Pattern.quote(s.code)+":[0-9a-f]{32}"));
    }
    void detachPlaylist(Session s)throws Exception {
        JSONObject result=transport.call("/api/device/playlists/detach",json("token",s.token),null);
        if(!result.optBoolean("ok"))throw new IOException("Desvinculação não confirmada");
    }
    void reportNativePlatform(Session s,String mac,boolean tv,String version)throws Exception{
        if(!mac.matches("(?:[A-F0-9]{2}:){5}[A-F0-9]{2}")||!s.code.matches("[A-F0-9]{10}"))return;
        String path="/api/device/bootstrap?mac="+mac+"&native_mac="+mac+"&device_id="+s.code+
            "&platform="+(tv?"android_tv":"android_mobile")+"&version="+URLEncoder.encode(version,"UTF-8");
        transport.call(path,null,s.token);
    }
    String playlistExpiry(Session s,String mac)throws Exception{
        JSONObject result=transport.call("/api/device/status",json("token",s.token,"native_mac",mac,
            "supports_v3",true,"supports_xtream",true,"playlist_expiry",true),null);
        if(!s.revision.equals(result.optString("revision")))return "";
        return result.optString("playlist_exp_date","");
    }
    double[] networkProbe(Session s)throws Exception{
        long started=System.nanoTime();HttpURLConnection conn=(HttpURLConnection)new URL(ORIGIN+"/api/device/network-probe").openConnection();
        try{conn.setInstanceFollowRedirects(false);conn.setConnectTimeout(4500);conn.setReadTimeout(4500);
            conn.setRequestProperty("Authorization","Bearer "+s.token);conn.setRequestProperty("Cache-Control","no-store");
            if(conn.getResponseCode()!=200)throw new IOException("Medição indisponível");
            double rtt=(System.nanoTime()-started)/1e6;int bytes=0;
            try(InputStream in=conn.getInputStream()){byte[] block=new byte[8192];int n;while((n=in.read(block))!=-1){bytes+=n;if(bytes>96*1024)throw new IOException("Medição inválida");}}
            if(bytes!=96*1024)throw new IOException("Medição incompleta");
            return new double[]{bytes*8.0/Math.max(1,(System.nanoTime()-started)/1e6)/1000.0,rtt};
        }finally{conn.disconnect();}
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
        if(!action.matches("status|setup|enable|disable|change|lock|unlock"))throw new IOException("Ação de proteção inválida");
        boolean requiresPin=action.matches("setup|enable|disable|change|unlock");
        if(requiresPin&&(pin==null||!pin.matches("[0-9]{4}"))||action.equals("change")&&(newPin==null||!newPin.matches("[0-9]{4}")))throw new IOException("Informe quatro números");
        JSONObject body=json("token",s.token,"action",action,"pin",requiresPin?pin:null,"new_pin",action.equals("change")?newPin:null);
        if(action.equals("unlock"))body.put("version",s.revision);
        JSONObject result=transport.call("/api/device/parental",body,null);
        if(!(result.opt("configured") instanceof Boolean)||!(result.opt("enabled") instanceof Boolean))throw new IOException("Resposta da proteção inválida");
        if(action.equals("unlock"))s.setParentalGrant(result.optString("grant"),result.optLong("expires_in",300));
        if(action.equals("lock")||action.equals("disable")||action.equals("change"))s.clearParentalGrant();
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
        if((item.optBoolean("adult")&&s.parentalFilter())||!kind.matches("movie|series"))throw new IOException("Detalhes indisponíveis");
        JSONObject ref=NativeProfiles.ref(s,item);
        return call(s,kind.equals("series")?"msx/series/details":"movie/details",
            "seq",s.mode.equals("m3u")?ref.optInt("seq"):null,
            "category",s.mode.equals("xtream")?ref.optString("category"):null,
            "id",s.mode.equals("xtream")?ref.optString("id"):null,"parental_filter",s.parentalFilter());
    }
    /** The web catalog has a dedicated fast poster endpoint (96/min), not full cast/details (32/min). */
    JSONObject posterArtwork(Session s,JSONObject item,boolean wide)throws Exception{
        String kind=item.optString("kind");if((item.optBoolean("adult")&&s.parentalFilter())||!kind.matches("movie|series"))throw new IOException("Arte indisponível");
        JSONObject ref=NativeProfiles.ref(s,item);
        return call(s,kind.equals("series")?"msx/series/details":"movie/details","seq",s.mode.equals("m3u")?ref.optInt("seq"):null,"category",s.mode.equals("xtream")?ref.optString("category"):null,"id",s.mode.equals("xtream")?ref.optString("id"):null,"artwork_only",true,"hero_artwork",wide?true:null,"premium_artwork",true,"parental_filter",s.parentalFilter());
    }
    /** One authorized search page. Keep the actual backend cursor and total rather than
     * inventing counts from the first window. M3U and Xtream have different live cursors. */
    JSONObject searchPage(Session s,String kind,String term,Object cursor)throws Exception {
        String query=term==null?"":term.trim();if(query.isEmpty()||query.length()>180||!kind.matches("movie|series|live"))throw new IOException("Busca inválida");
        JSONObject page;
        if("live".equals(kind)){
            if(s.mode.equals("xtream")){
                if(cursor!=null&&!(cursor instanceof JSONObject))throw new IOException("Cursor de busca inválido");
                page=call(s,"xtream/search","kind","live","query",query,"cursor",cursor,"limit",36,"parental_filter",s.parentalFilter(),"artwork_thumbs",true);
            }else{
                if(cursor!=null&&!(cursor instanceof Number))throw new IOException("Cursor de busca inválido");
                page=call(s,"catalog/page","kind","live","query",query,"after",cursor==null?0:Math.max(0,((Number)cursor).intValue()),"limit",36,"parental_filter",s.parentalFilter(),"artwork_thumbs",true);
            }
        }else{
            if(cursor!=null&&!(cursor instanceof Number))throw new IOException("Cursor de busca inválido");
            page=vod(s,kind,"","",query,cursor==null?0:Math.max(0,((Number)cursor).intValue()));
        }
        page.put("items",family(array(page,"items"),!s.parentalFilter()));
        return page;
    }
    JSONArray search(Session s,String kind,String term)throws Exception {
        return array(searchPage(s,kind,term,null),"items");
    }
    JSONObject profileCloud(Session s,JSONObject changes)throws Exception {
        if(!s.revision.matches("[a-f0-9]{32}|[a-f0-9]{64}"))throw new IOException("Revisão incompatível");
        return transport.call("/api/device/profile-cloud?version="+s.revision,changes,s.token);
    }
    boolean playerPresence(Session s,JSONObject payload)throws Exception {
        return transport.call("/api/device/player-presence",payload,s.token).optBoolean("ok");
    }
    JSONObject profilePresence(Session s,String profile,String instance,String action)throws Exception {
        return transport.call("/api/device/profile-cloud/presence",json("version",s.revision,"profile",profile,"session",instance,"action",action),s.token);
    }
    JSONArray epg(Session s,JSONObject item)throws Exception {
        return array(epgSchedule(s,item),"items","epg","programs");
    }
    /** Full guide window the backend really supports: days is clamped
     *  server-side to 1..7 calendar days (today + up to 6), returned as
     *  days[] with offset/date/programs only for days that have real
     *  programmes (plus today). Top-level programs stays today, so the
     *  player/preview contract above is unchanged. Timezone/offset are
     *  the device zone so day boundaries match the viewer. */
    JSONObject epgSchedule(Session s,JSONObject item)throws Exception {
        java.util.TimeZone zone=java.util.TimeZone.getDefault();
        int offsetMinutes=zone.getOffset(System.currentTimeMillis())/60000;
        if(s.mode.equals("xtream"))return call(s,"xtream/epg","kind","live","category",item.optString("category"),"id",item.optString("id"),"day",true,"days",7,"timezone",zone.getID(),"offset_minutes",offsetMinutes);
        return call(s,"catalog/epg","seq",item.optInt("seq",-1),"day",true,"days",7,"timezone",zone.getID(),"offset_minutes",offsetMinutes);
    }
    /** Opt-in only: old servers keep legacy rows. Never downgrade a license,
     * PIN, revision, rate-limit or upstream denial to another request. */
    private JSONObject groupedVodCall(Session s,String path,Object... args)throws Exception {
        return groupedVodCallWithCategory(s,path,null,args);
    }
    private JSONObject groupedVodCallWithCategory(Session s,String path,String category,Object... args)throws Exception {
        int extra=category==null?2:4;
        Object[] grouped=java.util.Arrays.copyOf(args,args.length+extra);
        grouped[args.length]="vod_groups";grouped[args.length+1]=true;
        if(category!=null){grouped[args.length+2]="category";grouped[args.length+3]=category;}
        JSONObject payload;
        try{payload=call(s,path,grouped);}
        catch(ApiError error){
            boolean pending=error.status==503&&("vod_groups_pending".equals(error.state)||"vod_groups_pending".equals(error.errorCode));
            String denial=java.text.Normalizer.normalize(error.state+" "+error.errorCode+" "+error.serverMessage,java.text.Normalizer.Form.NFD)
                .replaceAll("\\p{M}","").toLowerCase(java.util.Locale.ROOT);
            boolean refused=denial.matches("(?s).*(parental|\\bpin\\b|senha|credencial|bloquead|restrit|proibid|licenca|unauthoriz|forbidden|access denied|autorizacao negada|nao autorizado).*");
            if((!pending&&error.status!=400&&error.status!=422)||error.revisionConflict()||error.upstream!=0||refused)throw error;
            payload=call(s,path,args);
            // The server is preparing a real index. Keep the old, authorized
            // rows functional and retry from offset zero, never pretend grouped.
            if(pending){payload.put("vod_groups_pending",true);payload.put("refreshing",true);}
        }
        if((NativeVodGroups.supported(payload)||payload.has("version")&&!payload.isNull("version"))&&!s.revision.equals(payload.optString("version")))
            throw new ApiError(409,"","revision_conflict");
        return NativeVodGroups.confirm(payload);
    }
    JSONObject home(Session s,String kind)throws Exception {return groupedVodCall(s,"catalog/home","kind",kind,"home_fast",true,"artwork_thumbs",true,"premium_artwork",true,"parental_filter",true);}
    /** Use authorized, already indexed catalogue rows, never another
     * playlist, when editorial Home generation has not returned titles yet. */
    JSONObject homeFallback(Session s,String kind)throws Exception{
        if(!kind.equals("movie")&&!kind.equals("series"))throw new IOException("Tipo inválido");
        JSONObject page=groupedVodCall(s,"catalog/vod-browse","kind",kind,"query","","offset",0,"order","recent",
            "limit",36,"artwork_thumbs",true,"category_keys",true,"parental_filter",true);
        Object revision=page.opt("version");
        if(revision!=null&&!s.revision.equals(String.valueOf(revision)))throw new ApiError(409,"","revision_conflict");
        JSONArray rows=ranked(page,"top",kind);
        return json("items",rows,"version",page.opt("version"),"vod_groups",NativeVodGroups.supported(page)?true:null,"vod_groups_pending",page.optBoolean("vod_groups_pending")?true:null,"refreshing",true,"cache","stale");
    }
    static JSONObject retainPopulatedHome(JSONObject next,JSONObject prior,String kind){
        if(prior!=null&&next.optBoolean("vod_groups_pending")&&NativeVodGroups.supported(prior)
                &&prior.optString("version").equals(next.optString("version"))&&ranked(prior,"top",kind).length()>0)
            return json("items",array(prior,"items"),"shelves",prior.optJSONObject("shelves"),"version",prior.opt("version"),"vod_groups",true,"vod_groups_pending",true,"refreshing",true,"hero_refreshing",next.optBoolean("hero_refreshing")||prior.optBoolean("hero_refreshing"),"artwork_refreshing",next.optBoolean("artwork_refreshing")||prior.optBoolean("artwork_refreshing"),"cache","stale");
        if(ranked(next,"top",kind).length()>0||prior==null||ranked(prior,"top",kind).length()==0)return next;
        return json("items",array(prior,"items"),"shelves",prior.optJSONObject("shelves"),"version",prior.opt("version"),"vod_groups",NativeVodGroups.supported(prior)?true:null,"refreshing",true,"hero_refreshing",next.optBoolean("hero_refreshing")||prior.optBoolean("hero_refreshing"),"artwork_refreshing",next.optBoolean("artwork_refreshing")||prior.optBoolean("artwork_refreshing"),"cache","stale");
    }
    JSONObject vod(Session s,String kind,String category,String catKey,String query,int after)throws Exception {
        return vod(s,kind,category,catKey,query,after,"az");
    }
    /** Order values verified in the server: vod-browse accepts
     *  az/za/recent (also year/rating, not offered in the UI). */
    JSONObject vod(Session s,String kind,String category,String catKey,String query,int after,String order)throws Exception {
        if(!kind.equals("movie")&&!kind.equals("series"))throw new IOException("Tipo inválido");
        if(!order.matches("az|za|recent"))throw new IOException("Ordenação inválida");
        return groupedVodCall(s,"catalog/vod-browse","kind",kind,"category",emptyToNull(category),"cat_key",emptyToNull(catKey),"query",query,"offset",Math.max(0,after),"order",order,"limit",36,"artwork_thumbs",true,"premium_artwork",true,"category_keys",true,"parental_filter",s.parentalFilter());
    }
    JSONObject live(Session s,String category,String catKey,int after)throws Exception {
        return live(s,category,catKey,after,"provider");
    }
    /** Ao vivo order: xtream/page accepts provider/az/za (recent is
     *  rejected for live server-side; az/za need a selected category).
     *  catalog/page (M3U) has no order parameter, so none is sent and
     *  the list order is preserved. */
    JSONObject live(Session s,String category,String catKey,int after,String order)throws Exception {
        if(!order.matches("provider|az|za"))throw new IOException("Ordenação inválida");
        if(s.mode.equals("xtream"))
            return call(s,"xtream/page","kind","live","category",emptyToNull(category),"cat_key",emptyToNull(catKey),"after",Math.max(0,after),"limit",36,"order",order,"live_index",true,"artwork_thumbs",true,"parental_filter",s.parentalFilter());
        return call(s,"catalog/page","kind","live","category",emptyToNull(category),"cat_key",emptyToNull(catKey),"after",Math.max(0,after),"limit",36,"live_index",true,"artwork_thumbs",true,"parental_filter",s.parentalFilter());
    }
    /** Fresh artwork for the exact existing playback reference; never accept raw URL from devices. */
    JSONObject artwork(Session s,JSONObject item)throws Exception {
        String kind=item.optString("kind");
        if(!kind.matches("movie|series|live")||item.optBoolean("adult")&&s.parentalFilter())throw new IOException("Arte indisponível");
        if("xtream".equals(s.mode)){
            JSONObject resolved=call(s,"xtream/resolve","kind",kind,"category",item.optString("category"),"id",item.optString("id"),"artwork",true,"artwork_thumbs",true,"parental_filter",s.parentalFilter());
            JSONObject row=resolved.optJSONObject("item");return row==null?resolved:row;
        }
        int seq=item.optInt("seq",-1);if(seq<0)throw new IOException("Referência indisponível");
        JSONObject page=call(s,"catalog/page","after",Math.max(0,seq-1),"limit",1,"artwork_thumbs",true,"parental_filter",s.parentalFilter());
        JSONArray rows=array(page,"items");
        for(int n=0;n<rows.length();n++){JSONObject row=rows.optJSONObject(n);if(row!=null&&row.optInt("seq",-1)==seq)return row;}
        return new JSONObject();
    }
    /** Query real raw source rows (rather than only the station-window variant cap). */
    JSONArray liveVariants(Session s,JSONObject item)throws Exception{
        String base=NativeLiveGroups.name(item);if(base.isEmpty()||base.length()>180)return new JSONArray();
        JSONArray out=new JSONArray();java.util.HashSet<String> refs=new java.util.HashSet<>(),cursors=new java.util.HashSet<>();
        Object cursor="xtream".equals(s.mode)?null:0;
        for(int n=0;n<8;n++){
            JSONObject page;
            if("xtream".equals(s.mode))page=call(s,"xtream/search","kind","live","query",base,"cursor",cursor,"limit",100,"parental_filter",s.parentalFilter(),"artwork_thumbs",true);
            else page=call(s,"catalog/page","kind","live","query",base,"after",cursor,"limit",100,"parental_filter",s.parentalFilter(),"artwork_thumbs",true);
            JSONArray rows=family(array(page,"items"),s.parentalUnlocked());
            for(int j=0;j<rows.length();j++){JSONObject row=rows.optJSONObject(j);if(row!=null&&"live".equals(row.optString("kind"))&&NativeLiveGroups.sameStation(item,row)&&refs.add(NativeLiveGroups.identity(row)))out.put(row);}
            Object next=page.opt("next");if(next==null||next==JSONObject.NULL)next=page.opt("cursor");
            if(next==null||next==JSONObject.NULL)break;
            String fingerprint;
            if("xtream".equals(s.mode)&&next instanceof JSONObject){
                JSONObject position=(JSONObject)next;
                int kind=position.optInt("kind",-1),category=position.optInt("category",-1),offset=position.optInt("offset",-1);
                if(kind<0||category<0||offset<0)break;
                fingerprint=kind+":"+category+":"+offset;
            }else if(!"xtream".equals(s.mode)&&next instanceof Number){fingerprint=String.valueOf(next);}
            else break;
            if(!cursors.add(fingerprint))break;cursor=next;
        }return out;
    }
    JSONArray liveCategories(Session s)throws Exception {
        if(s.mode.equals("xtream")){JSONObject d=call(s,"xtream/categories","kind","live","category_keys",true,"parental_filter",s.parentalFilter());return array(d,"categories","items");}
        JSONArray rows=array(call(s,"catalog/summary","parental_filter",s.parentalFilter(),"category_keys",true),"groups","items"),out=new JSONArray();
        for(int n=0;n<rows.length();n++){JSONObject r=rows.optJSONObject(n);if(r!=null&&"live".equals(r.optString("kind"))&&(s.parentalUnlocked()||!r.optBoolean("adult")))out.put(r);}return out;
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
        return sports(s,category,key,after,"provider");
    }
    JSONObject sports(Session s,String category,String key,int after,String order)throws Exception{
        JSONArray groups=sportsCategories(liveCategories(s));JSONObject choice=null;
        for(int n=0;n<groups.length();n++){JSONObject group=groups.optJSONObject(n);if(group!=null&&categoryId(group).equals(category)&&group.optString("cat_key").equals(key)){choice=group;break;}}
        if(choice==null&&groups.length()>0){choice=groups.optJSONObject(0);after=0;}
        if(choice==null)return json("categories",groups,"items",new JSONArray(),"count",0);
        JSONObject result=live(s,categoryId(choice),choice.optString("cat_key"),after,order);
        result.put("categories",groups);result.put("sports_category",choice);return result;
    }
    JSONObject episodes(Session s,JSONObject item)throws Exception {
        if(s.mode.equals("xtream")){JSONObject d=call(s,"xtream/resolve","kind","series","category",item.optString("category"),"id",item.optString("id"),"artwork_thumbs",true);String grant=d.optString("token");if(grant.isEmpty())throw new IOException("Temporadas indisponíveis");return groupedVodCallWithCategory(s,"xtream/episodes",item.optString("category"),"item_token",grant,"artwork_thumbs",true);}
        return groupedVodCall(s,"catalog/episodes","seq",item.optInt("seq",-1),"artwork_thumbs",true);
    }
    /** Variant rows are catalogue references, never playable grants. */
    static String vodRef(Session s,JSONObject item){
        if(item==null)return "";
        if("m3u".equals(s.mode)){int seq=item.optInt("seq",-1);return seq<0?"":"m3u:"+seq;}
        String category=item.optString("category"),id=item.optString("id"),series=item.optString("series_id");
        if(category.isEmpty()||id.isEmpty()||("episode".equals(item.optString("kind"))&&series.isEmpty()))return "";
        return "xtream:"+json("category",category,"id",id,"series_id",series).toString();
    }
    static NativeVodVariantSwitch.Source vodSource(Session s,JSONObject item){
        String alignment=item.optString("alignment");
        NativeVodVariantSwitch.Alignment align="exact".equalsIgnoreCase(alignment)?NativeVodVariantSwitch.Alignment.EXACT:
            "distinct".equalsIgnoreCase(alignment)?NativeVodVariantSwitch.Alignment.DISTINCT:NativeVodVariantSwitch.Alignment.UNKNOWN;
        return new NativeVodVariantSwitch.Source(s.revision,item.optString("work_key"),item.optString("episode_key"),
            item.optString("kind"),vodRef(s,item),item.optLong("duration_ms",-1),align);
    }
    JSONObject vodVariants(Session s,JSONObject item)throws Exception {
        String kind=item.optString("kind");
        if(!"movie".equals(kind)&&!"episode".equals(kind))throw new IOException("Título inválido");
        String ref=vodRef(s,item);if(ref.isEmpty())throw new IOException("Título sem identificação");
        JSONArray rows=new JSONArray();JSONObject anchor=null;java.util.HashSet<String> seen=new java.util.HashSet<>();
        int offset=0;boolean exhausted=false;
        for(int page=0;page<5;page++){
            JSONObject response=call(s,"catalog/vod-variants","kind",kind,
                "seq","m3u".equals(s.mode)?item.optInt("seq",-1):null,
                "category","xtream".equals(s.mode)?item.optString("category"):null,
                "id","xtream".equals(s.mode)?item.optString("id"):null,
                "series_id","xtream".equals(s.mode)&&"episode".equals(kind)?item.optString("series_id"):null,
                "parental_filter",s.parentalFilter(),"offset",offset,"limit",100);
            if(!response.optBoolean("vod_groups")||!s.revision.equals(response.optString("version")))
                throw new IOException("Versões indisponíveis nesta revisão");
            JSONObject candidateAnchor=response.optJSONObject("anchor");
            if(candidateAnchor==null||!ref.equals(vodRef(s,candidateAnchor))||
                    !kind.equals(candidateAnchor.optString("kind"))||!vodSource(s,candidateAnchor).valid()||
                    !candidateAnchor.optString("work_key").matches("[a-f0-9]{64}")||
                    ("episode".equals(kind)&&!candidateAnchor.optString("episode_key").matches("[a-f0-9]{64}"))||
                    !response.optString("work_key").equals(candidateAnchor.optString("work_key"))||
                    ("episode".equals(kind)&&!response.optString("episode_key").equals(candidateAnchor.optString("episode_key")))||
                    (candidateAnchor.optBoolean("adult")&&s.parentalFilter()))
                throw new IOException("Identidade do título alterada");
            if(anchor==null)anchor=candidateAnchor;
            if(!vodSource(s,anchor).sameSource(vodSource(s,candidateAnchor)))throw new IOException("Identidade do título alterada");
            JSONArray items=array(response,"items");
            for(int i=0;i<items.length();i++){
                JSONObject row=items.optJSONObject(i);
                if(row!=null&&(!row.optBoolean("adult")||!s.parentalFilter())&&
                    vodSource(s,anchor).sameWork(vodSource(s,row))&&seen.add(vodRef(s,row)))rows.put(row);
            }
            if(response.has("next")&&response.isNull("next")){exhausted=true;break;}
            int next=response.optInt("next",-1);if(next<=offset)break;offset=next;
        }
        // Only strictly validated same-work rows may keep presentation identity.
        // If the server explicitly exhausted pagination, the unique count is
        // the actual accessible sources (including the anchor), not a guess.
        if(anchor!=null&&exhausted){int count=seen.size()+(seen.contains(vodRef(s,anchor))?0:1);
            anchor.put("variants_count",count);for(int i=0;i<rows.length();i++)rows.optJSONObject(i).put("variants_count",count);}
        NativeVodGroups.confirm(json("vod_groups",true,"items",new JSONArray().put(anchor)));
        return NativeVodGroups.confirm(json("vod_groups",true,"anchor",anchor,"items",rows));
    }
    /** Target a single real episode; never depend on the grouped representative or first page. */
    private String resolveEpisodeGrant(Session s,JSONObject item)throws Exception {
        JSONObject series=call(s,"xtream/resolve","kind","series","category",item.optString("category"),
            "id",item.optString("series_id"),"artwork_thumbs",true);
        String seriesGrant=series.optString("token");
        if(seriesGrant.isEmpty())throw new IOException("Temporada indisponível");
        JSONArray es=array(call(s,"xtream/episodes","item_token",seriesGrant,
            "episode_id",item.optString("id"),"artwork_thumbs",true),"episodes","items");
        for(int n=0;n<es.length();n++){
            JSONObject ep=es.optJSONObject(n);
            if(ep!=null&&item.optString("id").equals(ep.optString("id")))
                return ep.optString("token",ep.optString("item_token"));
        }
        return "";
    }
    static final class LiveGrant {
        final String url,output;final boolean originalFallback,singlePeriodDash;
        final java.util.List<NativeSubtitleSources.Prepared> subtitles;
        LiveGrant(String url,String output,boolean fallback){this(url,output,fallback,java.util.Collections.emptyList(),false);}
        LiveGrant(String url,String output,boolean fallback,java.util.List<NativeSubtitleSources.Prepared> subtitles,boolean singlePeriodDash){
            this.url=url;this.output=output;this.originalFallback=fallback;
            this.subtitles=java.util.Collections.unmodifiableList(new java.util.ArrayList<>(subtitles));
            this.singlePeriodDash=singlePeriodDash;
        }
    }
    LiveGrant authorizeInitial(Session s,JSONObject item,String preferred)throws Exception{
        boolean live="live".equals(item.optString("kind"));String output=live&&"xtream".equals(s.mode)?NativeRecoveryPolicy.normalize(preferred):"auto";
        try{return authorizeGrant(s,item,output,false);}
        catch(ApiError e){
            // A provider's unsupported output can fall back to the original format.
            // Never retry an administrative refusal, revision conflict or rate limit.
            if(!live||"auto".equals(output)||e.revisionConflict()||NativeRecoveryPolicy.denied(e.upstream)||!(e.status==400||e.status==404||e.status==415||e.status==422))throw e;
            return authorizeGrant(s,item,"auto",true);
        }
    }
    /** Re-resolve the exact previously authorized VOD raw reference. An expired
     * Xtream grant from a catalogue row is not a fresh grant. */
    String authorizeFreshVod(Session s,JSONObject item)throws Exception {return authorizeFreshVodGrant(s,item).url;}
    LiveGrant authorizeFreshVodGrant(Session s,JSONObject item)throws Exception {
        if(item==null||(!"movie".equals(item.optString("kind"))&&!"episode".equals(item.optString("kind")))
                ||vodRef(s,item).isEmpty())throw new IOException("Referência VOD inválida");
        JSONObject ref=new JSONObject(item.toString());
        ref.remove("token");ref.remove("item_token");
        return authorizeGrant(s,ref,"auto",false);
    }
    String authorize(Session s,JSONObject item)throws Exception {return authorize(s,item,"auto");}
    String authorize(Session s,JSONObject item,String format)throws Exception {return authorizeGrant(s,item,format,false).url;}
    private LiveGrant authorizeGrant(Session s,JSONObject item,String format,boolean fallback)throws Exception {
        String kind=item.optString("kind");if(item.optBoolean("adult")&&s.parentalFilter())throw new IOException("Conteúdo restrito");if(!kind.equals("movie")&&!kind.equals("live")&&!kind.equals("episode"))throw new IOException("Selecione um título reproduzível");
        JSONObject r;
        if(s.mode.equals("xtream")){
            String grant=item.optString("token");if(grant.isEmpty())grant=item.optString("item_token");
            if(grant.isEmpty()&&kind.equals("episode")){
                grant=resolveEpisodeGrant(s,item);
            }else if(grant.isEmpty())grant=call(s,"xtream/resolve","kind",kind,"category",item.optString("category"),"id",item.optString("id")).optString("token");
            if(grant.isEmpty())throw new IOException("Não foi possível autorizar o título");
            String output=NativeRecoveryPolicy.normalize(format);
            r=call(s,"xtream/play","item_token",grant,"category",item.optString("category"),"relay_hls",false,"tv_relay",false,"live_open",kind.equals("live"),"live_output",kind.equals("live")&&!"auto".equals(output)?output:null);
        }else{int seq=item.optInt("seq",-1);if(seq<0)throw new IOException("Título sem identificador");r=call(s,"catalog/play","seq",seq,"relay_hls",false,"tv_relay",false,"live_open",kind.equals("live"));}
        String url=r.optString("url");if(url.isEmpty())url=r.optString("hls_url");if(url.startsWith("/"))url=ORIGIN+url;
        if(!NativeMediaPolicy.https(url))throw new IOException("Fonte segura HTTPS indisponível");
        // Optional tracks belong exclusively to the freshly authorized PLAY response.
        boolean live="live".equals(kind);
        String output=live&&"xtream".equals(s.mode)?NativeRecoveryPolicy.normalize(format):"auto";
        boolean singlePeriodDash=!live&&r.optInt("dash_period_count",-1)==1;
        return new LiveGrant(url,output,fallback,live?java.util.Collections.emptyList():NativeSubtitleSources.prepare(r),singlePeriodDash);
    }
    static JSONArray family(JSONArray rows){return family(rows,false);}
    static JSONArray family(JSONArray rows,boolean allowAdult){JSONArray result=new JSONArray();for(int i=0;i<rows.length();i++){JSONObject o=rows.optJSONObject(i);if(o!=null&&(allowAdult||!o.optBoolean("adult")))result.put(o);}return result;}
    /** Identity of a home row as the backend shelves reference it
     *  (item_identity: id when present, else seq). An empty-string id must
     *  not shadow the seq — grouped M3U series rows can carry id:"" with a
     *  real seq, and matching only optString("id",seq) made the whole
     *  Top 10 Séries rail vanish while Filmes rendered. */
    static String homeIdentity(JSONObject row){
        if(row==null)return "";
        for(String key:new String[]{"id","seq","series_id"}){
            Object value=row.opt(key);
            if(value==null||value==JSONObject.NULL)continue;
            String text=String.valueOf(value).trim();
            if(!text.isEmpty()&&!"null".equals(text))return text;
        }
        return "";
    }
    static JSONArray ranked(JSONObject payload,String shelf){return ranked(payload,shelf,"");}
    static JSONArray ranked(JSONObject payload,String shelf,String kind){
        JSONArray all=family(array(payload,"items"));
        JSONObject shelves=payload.optJSONObject("shelves");
        JSONArray refs=shelves==null?null:shelves.optJSONArray(shelf);
        JSONArray out=new JSONArray();
        java.util.Set<String> seen=new java.util.HashSet<>();
        if(refs!=null)for(int i=0;i<refs.length()&&out.length()<10;i++){
            String ref=refs.optString(i).trim();if(ref.isEmpty())continue;
            for(int j=0;j<all.length();j++){
                JSONObject r=all.optJSONObject(j);if(r==null)continue;
                if(!kind.isEmpty()&&!r.optString("kind").isEmpty()
                        &&!kind.equals(r.optString("kind")))continue;
                // Match the reference against every real identity field,
                // not only the first non-empty one.
                boolean match=false;
                for(String key:new String[]{"id","seq","series_id"}){
                    Object value=r.opt(key);
                    if(value!=null&&value!=JSONObject.NULL
                            &&ref.equals(String.valueOf(value).trim())){match=true;break;}
                }
                if(match&&seen.add(NativeVodGroups.presentationIdentity(r).isEmpty()?homeIdentity(r):NativeVodGroups.presentationIdentity(r))){out.put(r);break;}
            }
        }
        if(out.length()==0&&"top".equals(shelf)){
            // Shelves missing/unmatched but the payload carries real rows
            // of this kind: show the first real titles in catalogue order
            // rather than an empty rail. Nothing is invented — these are
            // the authorized items the backend just sent.
            for(int j=0;j<all.length()&&out.length()<10;j++){
                JSONObject r=all.optJSONObject(j);if(r==null)continue;
                if(!kind.isEmpty()&&!kind.equals(r.optString("kind")))continue;
                String identity=NativeVodGroups.presentationIdentity(r).isEmpty()?homeIdentity(r):NativeVodGroups.presentationIdentity(r);
                if(identity.isEmpty()||r.optString("name").trim().isEmpty())continue;
                if(seen.add(identity))out.put(r);
            }
        }
        return out;
    }
    static JSONArray array(JSONObject data,String... names){for(String name:names){JSONArray a=data.optJSONArray(name);if(a!=null)return a;}return new JSONArray();}
    private static String emptyToNull(String s){return s==null||s.isEmpty()?null:s;}
}
