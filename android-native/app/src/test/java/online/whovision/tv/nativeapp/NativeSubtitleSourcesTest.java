package online.whovision.tv.nativeapp;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.io.IOException;
import java.util.ArrayList;
import static org.junit.Assert.*;

public class NativeSubtitleSourcesTest {
    private static JSONObject json(Object... flat){
        JSONObject obj=new JSONObject();try{for(int i=0;i<flat.length;i+=2)obj.put(String.valueOf(flat[i]),flat[i+1]);return obj;}
        catch(Exception e){throw new AssertionError(e);}
    }
    private static JSONObject row(String url,String mime,String language){return json("url",url,"mime",mime,"language",language);}
    @Test public void onlyGrantHttpsAndRecognizedTypesAreAccepted(){
        JSONObject grant=json("subtitle_tracks",new JSONArray()
            .put(row("https://provider.invalid/sub.vtt?secret=fixture","text/vtt","pt-BR"))
            .put(row("https://provider.invalid/sub.vtt?secret=fixture","text/vtt","en"))
            .put(row("http://provider.invalid/sub.srt","application/x-subrip","en"))
            .put(row("https://user:secret@provider.invalid/sub.srt","application/x-subrip","en"))
            .put(row("https://provider.invalid/file.exe","application/octet-stream","en"))
            .put(row("https://provider.invalid/other.srt","text/vtt","en"))
            .put(row("https://provider.invalid/opaque","application/x-subrip","eng")));
        List<NativeSubtitleSources.Ref> refs=NativeSubtitleSources.fromGrant(grant);
        assertEquals(2,refs.size());
        assertEquals("pt-BR",refs.get(0).language);
        assertEquals(NativeSubtitleSources.VTT,refs.get(0).mime);
        assertEquals(NativeSubtitleSources.SRT,refs.get(1).mime);
        assertEquals(0,NativeSubtitleSources.fromGrant(json("subtitle_url","https://provider.invalid/sub.vtt")).size());
    }
    @Test public void invalidAndFailedSourcesAreOmittedWithoutFailingVideoGrant(){
        JSONObject grant=json("subtitle_tracks",new JSONArray()
            .put(row("https://provider.invalid/bad.srt","","eng"))
            .put(row("https://provider.invalid/missing.vtt","","eng"))
            .put(row("https://provider.invalid/good.srt","","pt"))
            .put(row("https://provider.invalid/good.vtt","","en")));
        List<String> requests=new ArrayList<>();
        List<NativeSubtitleSources.Prepared> ready=NativeSubtitleSources.prepare(grant,(url,deadline)->{
            requests.add(url);
            if(url.contains("missing"))throw new IOException("fixture");
            if(url.contains("bad"))return "<html>login</html>".getBytes(StandardCharsets.UTF_8);
            return (url.endsWith(".vtt")?"WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nFixture\n":
                "1\n00:00:01,000 --> 00:00:03,000\nFixture\n").getBytes(StandardCharsets.UTF_8);
        },1_000_000_000L);
        assertEquals(4,requests.size());
        assertEquals(2,ready.size());
        assertEquals("pt",ready.get(0).language);
        assertEquals("en",ready.get(1).language);
        assertFalse(NativeSubtitleSources.valid(NativeSubtitleSources.VTT,new byte[NativeSubtitleSources.MAX_BYTES+1]));
    }
    @Test public void malformedCueTimestampsAreNotAdvertised(){
        assertFalse(NativeSubtitleSources.valid(NativeSubtitleSources.VTT,
            "WEBVTT\n\nword --> another\nInvalid\n".getBytes(StandardCharsets.UTF_8)));
        assertFalse(NativeSubtitleSources.valid(NativeSubtitleSources.SRT,
            "1\n00:00:01,000 --> invalid\nBroken\n".getBytes(StandardCharsets.UTF_8)));
    }
    @Test public void dashMimeIsExplicitAndQueryIsNotAFormatHint(){
        assertEquals("application/dash+xml",NativeMediaPolicy.vodMime("https://provider.invalid/movie.mpd"));
        assertEquals("application/dash+xml",NativeMediaPolicy.vodMime("https://provider.invalid/opaque","application/dash+xml"));
        assertNull(NativeMediaPolicy.vodMime("https://provider.invalid/movie?fake=track.mpd"));
    }
}
