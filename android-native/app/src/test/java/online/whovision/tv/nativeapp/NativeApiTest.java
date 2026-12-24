package online.whovision.tv.nativeapp;
import org.junit.Test;
import static org.junit.Assert.*;
import org.json.*;

public class NativeApiTest {
    private static final String TOKEN="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
    private static final String MAC="02:01:02:03:04:05";
    private JSONObject status(String mode){return NativeApi.json("status","active","catalog_v3",true,"revision","rev-fixture","catalog_mode",mode,"code","0123456789","expires",1900000000L);}
    @Test public void activationAndBrowseKeepExactAuthorizedIdentity() throws Exception {
        final int[] calls={0};NativeApi api=new NativeApi((path,body,bearer)->{calls[0]++;switch(calls[0]){case 1:assertEquals("/api/android/device/session",path);assertEquals("open",body.getString("action"));assertEquals(MAC,body.getString("native_mac"));return NativeApi.json("token",TOKEN,"code","0123456789","mac",MAC);case 2:assertEquals("/api/device/status",path);assertEquals(TOKEN,body.getString("token"));assertTrue(body.getBoolean("home_warmup"));return status("xtream");case 3:assertEquals("/api/device/catalog/vod-browse",path);assertEquals("rev-fixture",body.getString("version"));assertEquals("| Filmes / + &",body.getString("category"));assertEquals("opaque-category",body.getString("cat_key"));assertTrue(body.getBoolean("parental_filter"));assertTrue(body.getBoolean("category_keys"));assertEquals(36,body.getInt("limit"));return NativeApi.json("items",new JSONArray());default:fail("unexpected request");return null;}});NativeApi.Session s=api.open(MAC);api.vod(s,"movie","| Filmes / + &","opaque-category","",0);assertEquals(3,calls[0]);
    }
    @Test public void refusesPendingOrDetachedAndBadMac() throws Exception {
        String[] denied={"blocked","pending","expired"};for(String s:denied)try{new NativeApi.Session(TOKEN,NativeApi.json("status",s,"catalog_v3",true,"revision","r","catalog_mode","m3u"));fail(s);}catch(java.io.IOException expected){}
        try{new NativeApi.Session(TOKEN,NativeApi.json("status","active","catalog_v3",true,"revision","r","catalog_mode","m3u","playlist_detached",true));fail("detached accepted");}catch(java.io.IOException expected){}
        try{new NativeApi((p,b,t)->{fail("bad identity sent");return null;}).open("bad");fail("bad MAC");}catch(java.io.IOException expected){}
    }
    @Test public void pendingWithLinkedPlaylistCarriesDiagnostics() throws Exception {
        try{new NativeApi.Session(TOKEN,NativeApi.json("status","pending","playlist_linked",true,
            "playlist_status","ready_partial","items_count",115000));fail("pending accepted");}
        catch(NativeApi.ApiError e){
            assertEquals("pending",e.state);assertTrue(e.playlistLinked);
            assertEquals("ready_partial",e.playlistStatus);assertEquals(115000,e.itemsCount);}
        try{new NativeApi.Session(TOKEN,NativeApi.json("status","active","catalog_v3",false));
            fail("waiting accepted");}
        catch(NativeApi.ApiError e){assertEquals("waiting",e.state);assertFalse(e.playlistLinked);}
    }
    @Test public void choosesOnlyRealRankedReferences() throws Exception {
        JSONArray rows=new JSONArray().put(NativeApi.json("id","2","name","Second")).put(NativeApi.json("id","1","name","First")).put(NativeApi.json("id","3","adult",true));JSONObject payload=NativeApi.json("items",rows,"shelves",NativeApi.json("top",new JSONArray().put("1").put("3").put("2").put("missing")));
        JSONArray ranked=NativeApi.ranked(payload,"top");assertEquals(2,ranked.length());assertEquals("First",ranked.getJSONObject(0).getString("name"));assertEquals("Second",ranked.getJSONObject(1).getString("name"));assertEquals(0,NativeApi.ranked(payload,"hero_candidates").length());
    }
    @Test public void rankedMatchesSeqWhenSeriesIdIsEmpty() throws Exception {
        // Grouped M3U series: id:"" with a real seq. Matching only
        // optString("id", seq) returned "" and emptied Top 10 Séries.
        JSONArray rows=new JSONArray()
            .put(NativeApi.json("kind","series","id","","seq",42,"name","Série Real"))
            .put(NativeApi.json("kind","series","id",77,"seq",43,"name","Outra Série"))
            .put(NativeApi.json("kind","movie","seq",44,"name","Filme"));
        JSONObject payload=NativeApi.json("items",rows,"shelves",
            NativeApi.json("top",new JSONArray().put("42").put("77")));
        JSONArray ranked=NativeApi.ranked(payload,"top","series");
        assertEquals(2,ranked.length());
        assertEquals("Série Real",ranked.getJSONObject(0).getString("name"));
        assertEquals("Outra Série",ranked.getJSONObject(1).getString("name"));
    }
    @Test public void rankedFallsBackToRealRowsWhenShelvesMissing() throws Exception {
        JSONArray rows=new JSONArray()
            .put(NativeApi.json("kind","movie","seq",1,"name","Filme"))
            .put(NativeApi.json("kind","series","seq",2,"name","Série Um"))
            .put(NativeApi.json("kind","series","seq",2,"name","Série Um dup"))
            .put(NativeApi.json("kind","series","seq",3,"name","Série Dois"));
        JSONObject payload=NativeApi.json("items",rows);
        JSONArray ranked=NativeApi.ranked(payload,"top","series");
        assertEquals(2,ranked.length());
        assertEquals("Série Um",ranked.getJSONObject(0).getString("name"));
        assertEquals(0,NativeApi.ranked(payload,"hero_candidates","series").length());
    }
    @Test public void mediaMustBeHttpsAndUserAuthorizedWithoutVideoProxy() throws Exception {
        NativeApi.Session s=new NativeApi.Session(TOKEN,status("m3u"));NativeApi api=new NativeApi((path,body,bearer)->{assertEquals("/api/device/catalog/play",path);assertEquals(15,body.getInt("seq"));assertFalse(body.getBoolean("tv_relay"));assertFalse(body.getBoolean("relay_hls"));return NativeApi.json("url","https://media.example.invalid/title.mp4");});assertEquals("https://media.example.invalid/title.mp4",api.authorize(s,NativeApi.json("kind","movie","seq",15)));for(String bad:new String[]{"http://media.example.invalid/title.mp4","https://secret@example.invalid/a","javascript:alert(1)"}){NativeApi a=new NativeApi((p,b,t)->NativeApi.json("url",bad));try{a.authorize(s,NativeApi.json("kind","movie","seq",15));fail("unsafe returned");}catch(java.io.IOException expected){}}
        try{api.authorize(s,NativeApi.json("kind","movie","seq",15,"adult",true));fail("restricted title accepted");}catch(java.io.IOException expected){}
    }
    @Test public void nativeMacAndDisplayAdaptAutomatically() {
        String id=DeviceMac.fromAndroidId("fixture-id");assertEquals(id,DeviceMac.fromAndroidId("fixture-id"));assertNotEquals(id,DeviceMac.fromAndroidId("another"));assertEquals(2,Integer.parseInt(id.substring(0,2),16)&3);assertEquals("",DeviceMac.fromAndroidId(""));assertEquals(3,NativeDisplay.columns(360,false));assertEquals(5,NativeDisplay.columns(768,false));assertEquals(6,NativeDisplay.columns(1280,true));assertEquals(7,NativeDisplay.columns(1920,true));assertEquals(150,NativeDisplay.posterHeight(100));assertTrue(NativeDisplay.fire("Amazon","AFTM"));assertFalse(NativeDisplay.fire("Google","TV"));
    }
}
