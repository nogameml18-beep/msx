package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import java.nio.ByteBuffer;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;

/** Optional HTTPS subtitle resources from the authorized VOD PLAY response only.
 * Never load a raw catalogue/Intent URL or guess a sidecar based on a title.
 * Download before constructing the merged media source, so a failed sidecar
 * is omitted rather than becoming a fatal ExoPlayer media-source error.
 */
final class NativeSubtitleSources {
    static final int MAX_TRACKS=8,MAX_BYTES=1024*1024;
    static final String VTT="text/vtt", SRT="application/x-subrip";
    interface Fetch {byte[] read(String url,long deadlineNanos)throws IOException;}
    static final class Ref {
        final String url,mime,language,label;
        Ref(String url,String mime,String language,String label){this.url=url;this.mime=mime;this.language=language;this.label=label;}
    }
    static final class Prepared {
        final String mime,language,label; final byte[] bytes;
        Prepared(String mime,String language,String label,byte[] bytes){
            this.mime=mime;this.language=language;this.label=label;this.bytes=bytes.clone();
        }
    }
    private NativeSubtitleSources(){}
    static List<Ref> fromGrant(JSONObject grant){
        if(grant==null)return Collections.emptyList();
        JSONArray rows=grant.optJSONArray("subtitle_tracks");
        if(rows==null)return Collections.emptyList();
        ArrayList<Ref> result=new ArrayList<>();HashSet<String> seen=new HashSet<>();
        for(int i=0;i<Math.min(rows.length(),MAX_TRACKS*4)&&result.size()<MAX_TRACKS;i++){
            JSONObject row=rows.optJSONObject(i); if(row==null)continue;
            String url=row.optString("url"),mime=mime(url,row.optString("mime"));
            if(!NativeMediaPolicy.https(url)||mime==null)continue;
            // Same URL with different unverified labels cannot invent multiple tracks.
            if(!seen.add(url))continue;
            String language=NativeTrackLabels.preferenceLanguage(row.optString("language"));
            String label=row.optString("label","").replaceAll("[\\p{Cntrl}\\p{Cf}]"," ").trim();
            if(label.length()>80)label=label.substring(0,80);
            if(label.contains("://")||label.contains("?")||label.contains("@"))label="";
            result.add(new Ref(url,mime,language,label));
        }
        return Collections.unmodifiableList(result);
    }
    private static String mime(String url,String declared){
        String ex=null;
        try{String path=new URI(url).getPath().toLowerCase(Locale.US);
            if(path.endsWith(".vtt"))ex=VTT;else if(path.endsWith(".srt"))ex=SRT;
        }catch(Exception ignored){}
        String explicit=declared==null?"":declared.trim().toLowerCase(Locale.US);
        if(explicit.equals("srt")||explicit.equals("text/srt")||explicit.equals("application/srt"))explicit=SRT;
        if(explicit.equals("vtt")||explicit.equals("application/vtt"))explicit=VTT;
        if(!explicit.isEmpty()&&!VTT.equals(explicit)&&!SRT.equals(explicit))return null;
        if(ex!=null&&!explicit.isEmpty()&&!ex.equals(explicit))return null;
        return explicit.isEmpty()?ex:explicit;
    }
    static List<Prepared> prepare(JSONObject grant){return prepare(grant,NativeSubtitleSources::fetchHttps,2_000_000_000L);}
    static List<Prepared> prepare(JSONObject grant,Fetch fetch,long budgetNanos){
        List<Ref> refs=fromGrant(grant);if(refs.isEmpty()||budgetNanos<=0)return Collections.emptyList();
        final long deadline=System.nanoTime()+budgetNanos;
        ArrayList<Prepared> ready=new ArrayList<>();
        for(Ref ref:refs){
            if(Thread.currentThread().isInterrupted()||System.nanoTime()>=deadline)break;
            try{byte[] bytes=fetch.read(ref.url,deadline);
                if(valid(ref.mime,bytes))ready.add(new Prepared(ref.mime,ref.language,ref.label,bytes));
            }catch(IOException|RuntimeException unavailable){/* optional subtitle never blocks the authorized video */}
        }
        return Collections.unmodifiableList(ready);
    }
    private static byte[] fetchHttps(String url,long deadline)throws IOException{
        if(!NativeMediaPolicy.https(url))throw new IOException("Legenda sem HTTPS");
        final HttpURLConnection c=(HttpURLConnection)new URL(url).openConnection();
        try{
            c.setInstanceFollowRedirects(false);c.setUseCaches(false);
            c.setConnectTimeout(timeout(deadline));c.setReadTimeout(timeout(deadline));
            c.setRequestProperty("Accept","text/vtt, application/x-subrip, text/plain");
            if(c.getResponseCode()!=200||c.getContentLength()>MAX_BYTES)throw new IOException("Legenda indisponível");
            try(InputStream in=c.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buffer=new byte[8192];int n;
                while((n=in.read(buffer))!=-1){
                    if(Thread.currentThread().isInterrupted()||System.nanoTime()>=deadline||out.size()+n>MAX_BYTES)
                        throw new IOException("Limite de legenda");
                    out.write(buffer,0,n);c.setReadTimeout(timeout(deadline));
                }
                return out.toByteArray();
            }
        }finally{c.disconnect();}
    }
    private static int timeout(long deadline)throws IOException{
        long remaining=(deadline-System.nanoTime())/1_000_000L;
        if(remaining<=0)throw new IOException("Tempo de legenda");
        return (int)Math.max(1,Math.min(remaining,900));
    }
    static boolean valid(String mime,byte[] bytes){
        if(bytes==null||bytes.length==0||bytes.length>MAX_BYTES||(!VTT.equals(mime)&&!SRT.equals(mime)))return false;
        try{
            String content=StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(bytes)).toString();
            if(content.startsWith("\uFEFF"))content=content.substring(1);
            if(content.indexOf('\u0000')>=0||!content.contains("-->"))return false;
            if(VTT.equals(mime)){
                if(!content.startsWith("WEBVTT")||(content.length()>6&&!Character.isWhitespace(content.charAt(6))))return false;
                return java.util.regex.Pattern.compile("(?m)^(?:[0-9]{2,}:)?[0-5][0-9]:[0-5][0-9]\\.[0-9]{3}[ \\t]+-->[ \\t]+(?:[0-9]{2,}:)?[0-5][0-9]:[0-5][0-9]\\.[0-9]{3}(?:[ \\t]+[^\\r\\n]*)?\\r?$").matcher(content).find();
            }
            return java.util.regex.Pattern.compile("(?m)^[0-9]+[ \\t]*\\r?\\n[0-9]{1,2}:[0-5][0-9]:[0-5][0-9][,.][0-9]{3}[ \\t]+-->[ \\t]+[0-9]{1,2}:[0-5][0-9]:[0-5][0-9][,.][0-9]{3}(?:[ \\t]+[^\\r\\n]*)?\\r?$").matcher(content).find();
        }catch(Exception invalid){return false;}
    }
}
