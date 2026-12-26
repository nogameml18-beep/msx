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

    @Test public void vodAndLiveSendOnlyBackendAcceptedOrders() throws Exception {
        NativeApi.Session xtream=new NativeApi.Session(TOKEN,status("xtream"));
        NativeApi.Session m3u=new NativeApi.Session(TOKEN,status("m3u"));
        final java.util.List<JSONObject> bodies=new java.util.ArrayList<>();
        NativeApi api=new NativeApi((path,body,bearer)->{bodies.add(body);
            return NativeApi.json("items",new JSONArray());});
        api.vod(xtream,"movie","","","",0,"recent");
        assertEquals("recent",bodies.get(0).getString("order"));
        api.vod(m3u,"series","","","",0,"za");
        assertEquals("za",bodies.get(1).getString("order"));
        api.live(xtream,"7","key",0,"az");
        assertEquals("az",bodies.get(2).getString("order"));
        api.live(m3u,"cat","key",0,"az");
        assertFalse("M3U live has no order parameter",bodies.get(3).has("order"));
        try{api.vod(xtream,"movie","","","",0,"provider");fail("provider vod accepted");}
        catch(java.io.IOException expected){}
        try{api.live(xtream,"7","key",0,"recent");fail("recent live accepted");}
        catch(java.io.IOException expected){}
    }
    @Test public void epgScheduleRequestsSevenDayWindow() throws Exception {
        NativeApi.Session xtream=new NativeApi.Session(TOKEN,status("xtream"));
        NativeApi.Session m3u=new NativeApi.Session(TOKEN,status("m3u"));
        final java.util.List<String> paths=new java.util.ArrayList<>();
        final java.util.List<JSONObject> bodies=new java.util.ArrayList<>();
        NativeApi api=new NativeApi((path,body,bearer)->{paths.add(path);bodies.add(body);
            return NativeApi.json("programs",new JSONArray().put(
                NativeApi.json("title","Hoje","start",1,"end",2)),
                "days",new JSONArray().put(NativeApi.json("offset",0)));});
        JSONObject schedule=api.epgSchedule(xtream,
            NativeApi.json("kind","live","category","7","id","9"));
        assertEquals("/api/device/xtream/epg",paths.get(0));
        assertTrue(bodies.get(0).getBoolean("day"));
        assertEquals(7,bodies.get(0).getInt("days"));
        assertFalse(bodies.get(0).getString("timezone").isEmpty());
        assertEquals(1,schedule.getJSONArray("days").length());
        // Player contract unchanged: epg() still returns today's rows.
        assertEquals("Hoje",api.epg(m3u,NativeApi.json("kind","live","seq",8))
            .getJSONObject(0).getString("title"));
        assertEquals("/api/device/catalog/epg",paths.get(1));
        assertEquals(7,bodies.get(1).getInt("days"));
    }
    @Test public void sameRevisionRefreshesAdminMetadataWithoutReplacingSession() throws Exception {
        JSONObject original=status("m3u").put("playlist_id","p1").put("brand_name","Marca A").put("parental_generation",3);
        NativeApi.Session current=new NativeApi.Session(TOKEN,original);
        current.setParentalGrant(TOKEN,600);
        NativeApi.Session renewed=new NativeApi.Session(TOKEN,status("m3u").put("playlist_id","p1").put("expires",1901000000L).put("brand_name","Marca B").put("parental_generation",4).put("device_revision",8));
        assertTrue(current.updateMetadataFrom(renewed));
        assertEquals(1901000000L,current.expires);assertEquals("Marca B",current.brandName);
        assertEquals(8,current.deviceRevision);assertFalse(current.parentalUnlocked());
        NativeApi.Session foreign=new NativeApi.Session(TOKEN,status("m3u").put("playlist_id","p2").put("expires",1950000000L));
        assertFalse(current.updateMetadataFrom(foreign));assertEquals(1901000000L,current.expires);
    }
    @Test public void adminLoginStatesAreNotMisreportedAsProviderOutages() {
        for(String state:new String[]{"blocked","expired","screen_limit","pending"}){
            NativeParity.LoginFailure denied=NativeParity.loginFailure(403,state,"",0,"Acesso recusado pelo painel.");
            assertNotEquals("unavailable",denied.kind);assertTrue(denied.message.contains("painel"));assertFalse(denied.clearPassword);
        }
    }
    @Test public void playerPresenceUsesBearerOnlyAndExactEndpoint() throws Exception {
        NativeApi.Session s=new NativeApi.Session(TOKEN,status("m3u"));
        NativeApi api=new NativeApi((path,body,bearer)->{
            assertEquals("/api/device/player-presence",path);assertEquals(TOKEN,bearer);
            assertFalse(body.has("token"));assertFalse(body.has("url"));assertEquals("fullscreen",body.optString("surface"));
            return NativeApi.json("ok",true);
        });
        assertTrue(api.playerPresence(s,NativeApi.json("surface","fullscreen")));
    }
    @Test public void recognizesOnlyTheServerRevisionConflict(){
        assertTrue(new NativeApi.ApiError(400,"","","Lista alterada; atualize o catálogo",0).revisionConflict());
        assertTrue(new NativeApi.ApiError(409,"","","Lista alterada; atualize o catálogo",0).revisionConflict());
        assertFalse(new NativeApi.ApiError(400,"","","Categoria inválida",0).revisionConflict());
        assertFalse(new NativeApi.ApiError(403,"","","Lista alterada; atualize o catálogo",0).revisionConflict());
    }
    @Test public void coverRecoveryUsesArtworkOnlyEndpointForMovieAndSeries() throws Exception {
        final int[] n={0};NativeApi api=new NativeApi((path,body,bearer)->{
            assertEquals(n[0]++==0?"/api/device/movie/details":"/api/device/msx/series/details",path);
            assertTrue(body.optBoolean("artwork_only"));assertEquals(42,body.optInt("seq"));
            return NativeApi.json("poster","https://image.tmdb.org/t/p/w342/fixture.jpg","poster_source","tmdb_fallback");
        });
        NativeApi.Session s=new NativeApi.Session(TOKEN,status("m3u"));
        assertFalse(api.posterArtwork(s,NativeApi.json("kind","movie","seq",42),false).optString("poster").isEmpty());
        assertFalse(api.posterArtwork(s,NativeApi.json("kind","series","seq",42),false).optString("poster").isEmpty());
        assertEquals(2,n[0]);
    }
    @Test public void searchPreservesRealTotalAndTheEndpointCursor() throws Exception {
        final java.util.List<JSONObject> requests=new java.util.ArrayList<>();
        NativeApi api=new NativeApi((path,body,bearer)->{requests.add(body);return NativeApi.json("total",81,"next",36,"items",new JSONArray());});
        NativeApi.Session m3u=new NativeApi.Session(TOKEN,status("m3u"));
        JSONObject first=api.searchPage(m3u,"movie","Doctor",null);
        assertEquals(81,first.getInt("total"));assertEquals(36,first.getInt("next"));assertEquals("Doctor",requests.get(0).getString("query"));
        api.searchPage(m3u,"movie","Doctor",36);assertEquals(36,requests.get(1).getInt("offset"));
        api.searchPage(m3u,"live","Canal",42);assertEquals(42,requests.get(2).getInt("after"));
        NativeApi.Session xtream=new NativeApi.Session(TOKEN,status("xtream"));JSONObject cursor=NativeApi.json("kind",0,"category",2,"offset",36);
        api.searchPage(xtream,"live","Canal",cursor);assertEquals(2,requests.get(3).getJSONObject("cursor").getInt("category"));
        assertTrue(requests.get(3).getBoolean("parental_filter"));
    }
    @Test public void liveFormatIsRequestedOnlyThroughAuthorizedXtreamEndpoint()throws Exception{
        final java.util.List<JSONObject> requests=new java.util.ArrayList<>();
        NativeApi api=new NativeApi((path,body,bearer)->{requests.add(body);return NativeApi.json("url","https://media.example.invalid/fixture.ts");});
        JSONObject live=NativeApi.json("kind","live","seq",2,"id","2","category","7","token","item-grant");
        NativeApi.Session xt=new NativeApi.Session(TOKEN,status("xtream")), m3u=new NativeApi.Session(TOKEN,status("m3u"));
        api.authorize(xt,live,"m3u8");assertEquals("m3u8",requests.get(0).getString("live_output"));
        api.authorize(xt,live,"ts");assertEquals("ts",requests.get(1).getString("live_output"));
        api.authorize(xt,live,"auto");assertFalse(requests.get(2).has("live_output"));
        api.authorize(m3u,live,"m3u8");assertFalse(requests.get(3).has("live_output"));
    }
    @Test public void unsupportedFormatFallsBackButAuthorizationAndThrottleDoNot()throws Exception{
        NativeApi.Session xt=new NativeApi.Session(TOKEN,status("xtream"));JSONObject live=NativeApi.json("kind","live","id","2","category","7","token","item-grant");
        final int[] calls={0};NativeApi api=new NativeApi((path,body,bearer)->{calls[0]++;if(body.has("live_output"))throw new NativeApi.ApiError(415,"");return NativeApi.json("url","https://fixture.invalid/live.ts");});
        NativeApi.LiveGrant g=api.authorizeInitial(xt,live,"m3u8");assertTrue(g.originalFallback);assertEquals("auto",g.output);assertEquals(2,calls[0]);
        for(int status:new int[]{401,403,406,429}){int[] count={0};NativeApi denied=new NativeApi((path,body,bearer)->{count[0]++;throw new NativeApi.ApiError(status,"");});try{denied.authorizeInitial(xt,live,"m3u8");fail("refusal bypassed");}catch(NativeApi.ApiError expected){assertEquals(status,expected.status);}assertEquals(1,count[0]);}
    }
    @Test public void playbackRevisionCheckNeverReplaysOldSeq() throws Exception {
        final String first="0123456789abcdef0123456789abcdef",second="11111111111111111111111111111111";
        NativeApi.Session old=new NativeApi.Session(TOKEN,NativeApi.json("status","active","catalog_v3",true,"revision",first,"catalog_mode","m3u","code","ABCDEF1234","playlist_id","same-list"));
        int[] calls={0};NativeApi api=new NativeApi((path,b,bearer)->{
            calls[0]++;assertEquals("/api/device/status",path);
            assertEquals(TOKEN,b.optString("token"));assertEquals(MAC,b.optString("native_mac"));assertFalse(b.optBoolean("home_warmup",true));assertFalse(b.has("seq"));
            return NativeApi.json("status","active","catalog_v3",true,"revision",second,"catalog_mode","m3u","code","ABCDEF1234","playlist_id","same-list");
        });
        assertTrue(api.playbackRevisionChanged(old,MAC));assertEquals(1,calls[0]);assertEquals(first,old.revision);
    }
    @Test public void claimedBearerCanBePreservedBeforeTransientCatalogueStatus() throws Exception {
        final int[] calls={0};NativeApi api=new NativeApi((path,b,bearer)->{
            calls[0]++;if(calls[0]==1){assertEquals("/api/android/device/session",path);assertEquals("open",b.optString("action"));
                return NativeApi.json("token",TOKEN,"mac",MAC,"code","ABCDEF1234");}
            assertEquals("/api/device/status",path);assertEquals(TOKEN,b.optString("token"));
            if(calls[0]==2)return NativeApi.json("status","active","catalog_v3",false,"catalog_state","loading","playlist_linked",true,"playlist_status","importing");
            return status("m3u");
        });
        String token=api.openToken(MAC);assertEquals(TOKEN,token);assertEquals(1,calls[0]);
        try{api.status(MAC,token,false);fail("temporary catalogue accepted");}
        catch(NativeApi.ApiError e){assertTrue(e.authenticatedCatalogueWait());}
        assertEquals(token,api.status(MAC,token,false).token);assertEquals(3,calls[0]);
    }
    @Test public void homeFallbackUsesRealFamilyRowsAndKeepsPreviousAuthorizedTitles() throws Exception {
        NativeApi.Session s=new NativeApi.Session(TOKEN,status("m3u"));
        JSONArray real=new JSONArray().put(NativeApi.json("kind","movie","seq",1,"name","Fixture title"))
            .put(NativeApi.json("kind","movie","seq",2,"name","Restricted fixture","adult",true))
            .put(NativeApi.json("kind","live","seq",3,"name","Live fixture"));
        int[] calls={0};
        NativeApi api=new NativeApi((path,b,bearer)->{
            calls[0]++;assertEquals("/api/device/catalog/vod-browse",path);
            assertEquals(s.revision,b.optString("version"));assertEquals(TOKEN,b.optString("token"));
            assertTrue(b.optBoolean("parental_filter"));assertEquals("movie",b.optString("kind"));
            return NativeApi.json("version",s.revision,"items",real);
        });
        JSONObject fallback=api.homeFallback(s,"movie");
        assertEquals(1,NativeApi.ranked(fallback,"top","movie").length());
        assertEquals("Fixture title",NativeApi.ranked(fallback,"top","movie").getJSONObject(0).optString("name"));
        JSONObject empty=NativeApi.json("items",new JSONArray(),"refreshing",true);
        assertEquals(1,NativeApi.ranked(NativeApi.retainPopulatedHome(empty,fallback,"movie"),"top","movie").length());
        assertEquals(1,calls[0]);
    }
    @Test public void installedVersionIsReportedEvenWhenCatalogueIsNotReady() throws Exception {
        int[] calls={0};
        NativeApi api=new NativeApi((path,b,bearer)->{
            calls[0]++;assertEquals("/api/device/status",path);assertEquals(TOKEN,b.optString("token"));
            assertEquals(MAC,b.optString("native_mac"));assertEquals("android_mobile",b.optString("platform"));
            assertEquals("2.0.18-native-preview-debug",b.optString("app_version"));assertTrue(b.optBoolean("auto_refresh"));
            return NativeApi.json("status","active","catalog_v3",false,"catalog_state","loading","playlist_linked",true,"playlist_status","importing");
        });
        try{api.status(MAC,TOKEN,false,"android_mobile","2.0.18-native-preview-debug");fail("Incomplete catalogue accepted");}
        catch(NativeApi.ApiError expected){assertTrue(expected.authenticatedCatalogueWait());}
        assertEquals(1,calls[0]);
    }
    @Test public void availabilityProbeIsReadOnlyAndMustBeExplicitlyReady() throws Exception {
        final String proof="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
        final int[] attempts={0};
        NativeApi api=new NativeApi((path,b,bearer)->{
            assertEquals("/api/android/device/session",path);assertEquals("check",b.optString("action"));
            assertEquals(MAC,b.optString("native_mac"));assertEquals(proof,b.optString("installation_proof"));
            assertFalse(b.has("token"));assertNull(bearer);
            if(attempts[0]++==0)throw new NativeApi.ApiError(409,"session_active");
            return NativeApi.json("state","ready");
        });
        try{api.checkInstallation(MAC,proof);fail("Claimed session accepted");}
        catch(NativeApi.ApiError expected){assertEquals(409,expected.status);}
        api.checkInstallation(MAC,proof);
        assertEquals(2,attempts[0]);
    }
    @Test public void installationProofTravelsOnlyThroughSecureSessionEndpoint() throws Exception {
        String proof="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
        int[] calls={0};
        NativeApi api=new NativeApi((path,b,bearer)->{
            calls[0]++;assertEquals("/api/android/device/session",path);assertEquals(MAC,b.optString("native_mac"));
            assertEquals(proof,b.optString("installation_proof"));
            if("bind_installation".equals(b.optString("action"))){assertEquals(TOKEN,b.optString("token"));return NativeApi.json("ok",true);}
            assertEquals("open",b.optString("action"));assertFalse(b.has("token"));
            return NativeApi.json("token",TOKEN,"mac",MAC,"code","ABCDEF1234");
        });
        assertEquals(TOKEN,api.openToken(MAC,proof));api.bindInstallation(MAC,TOKEN,proof);
        try{api.openToken(MAC,"invalid");fail("Invalid proof sent");}catch(java.io.IOException expected){}
        assertEquals(2,calls[0]);
    }
    @Test public void explicitDetachOrRefusedLicenseCannotMasqueradeAsRefreshWaiting() throws Exception {
        for(String state:new String[]{"blocked","expired","pending"}){
            try{new NativeApi.Session(TOKEN,NativeApi.json("status",state,"catalog_state","loading","playlist_linked",true));fail(state);}
            catch(NativeApi.ApiError e){assertEquals(403,e.status);assertFalse(e.authenticatedCatalogueWait());}
        }
        try{new NativeApi.Session(TOKEN,NativeApi.json("status","active","catalog_v3",false,"catalog_state","detached","playlist_detached",true,"playlist_linked",true));fail("detached catalogue accepted");}
        catch(NativeApi.ApiError e){assertEquals(409,e.status);assertTrue(e.playlistDetached);assertFalse(e.authenticatedCatalogueWait());}
        assertFalse(new NativeApi.ApiError(401,"waiting").authenticatedCatalogueWait());
        assertFalse(new NativeApi.ApiError(409,"session_active").authenticatedCatalogueWait());
    }
    @Test public void liveVariantsFollowCompositeCursorWithoutMergingStationConflicts()throws Exception{
        JSONObject current=NativeApi.json("kind","live","id","1","category","5","name","PREMIERE 2 HD","station_key","PREMIERE 2 CLUBES");
        JSONObject wrong=NativeApi.json("kind","live","id","2","category","6","name","PREMIERE 2 FHD","station_key","PREMIERE 2");
        JSONObject match=NativeApi.json("kind","live","id","3","category","7","name","PREMIERE 2 UHD","category_name","PREMIERE CLUBES");
        JSONObject next=NativeApi.json("kind",0,"category",1,"offset",0);
        int[] calls={0};
        NativeApi api=new NativeApi((path,body,bearer)->{
            assertTrue(path.endsWith("/xtream/search"));assertEquals("live",body.optString("kind"));
            if(++calls[0]==1)return NativeApi.json("items",new JSONArray().put(wrong),"next",next);
            assertEquals(1,body.getJSONObject("cursor").getInt("category"));
            return NativeApi.json("items",new JSONArray().put(match),"next",next);
        });
        NativeApi.Session session=new NativeApi.Session(TOKEN,status("xtream"));
        JSONArray actual=api.liveVariants(session,current);
        assertEquals(2,calls[0]);assertEquals(1,actual.length());assertEquals("3",actual.getJSONObject(0).optString("id"));
    }

    @Test public void groupedVodOptInRequiresExactRevisionAndRetainsAuthorizedRawReference() throws Exception {
        NativeApi.Session session=new NativeApi.Session(TOKEN,status("m3u"));
        String work="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        final int[] calls={0};
        NativeApi api=new NativeApi((path,b,bearer)->{
            calls[0]++;assertTrue(b.optBoolean("vod_groups"));
            assertEquals(session.revision,b.optString("version"));assertEquals(TOKEN,b.optString("token"));
            String kind=path.endsWith("/episodes")?"episode":b.optString("kind");
            if(path.endsWith("/episodes"))assertEquals(51,b.optInt("seq"));
            JSONObject row=NativeApi.json("kind",kind,"seq",12,"name","Verified","work_key",work,
                    "episode_key","episode".equals(kind)?work:null,"variants_count",3);
            return NativeApi.json("version",session.revision,"vod_groups",true,"items",new JSONArray().put(row),"total",801,"catalog_total",900,"next",36);
        });
        JSONObject movie=api.vod(session,"movie","","","",0);
        JSONObject row=movie.getJSONArray("items").getJSONObject(0);
        assertTrue(NativeVodGroups.grouped(row));assertEquals(12,NativeProfiles.ref(session,row).getInt("seq"));
        assertEquals(801,movie.getInt("total"));assertEquals(36,movie.getInt("next"));
        assertTrue(NativeVodGroups.supported(api.home(session,"movie")));
        assertTrue(NativeVodGroups.supported(api.searchPage(session,"series","verified",null)));
        JSONObject ep=api.episodes(session,NativeApi.json("kind","series","seq",51));
        assertTrue(NativeVodGroups.grouped(ep.getJSONArray("items").getJSONObject(0)));assertEquals(4,calls[0]);
    }
    @Test public void oldServerFallbackNeverInventsGroupsOrRetriesDenials() throws Exception {
        NativeApi.Session session=new NativeApi.Session(TOKEN,status("m3u"));int[] calls={0};
        NativeApi old=new NativeApi((path,b,bearer)->{
            calls[0]++;if(b.has("vod_groups"))throw new NativeApi.ApiError(400,"","");
            return NativeApi.json("version",session.revision,"items",new JSONArray().put(NativeApi.json("kind","movie","seq",7,"name","Real", "work_key","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","variants_count",99)),"total",200);
        });
        JSONObject page=old.vod(session,"movie","","","",0);
        assertEquals(2,calls[0]);assertFalse(NativeVodGroups.supported(page));
        JSONObject row=page.getJSONArray("items").getJSONObject(0);
        assertFalse(NativeVodGroups.grouped(row));assertEquals(0,NativeVodGroups.variants(row));assertEquals(200,page.getInt("total"));
        for(int status:new int[]{401,403,409,429,502}){
            final int[] attempts={0};
            NativeApi denied=new NativeApi((path,b,bearer)->{attempts[0]++;throw new NativeApi.ApiError(status,"");});
            try{denied.home(session,"movie");fail("must reject "+status);}
            catch(NativeApi.ApiError error){assertEquals(status,error.status);}
            assertEquals(1,attempts[0]);
        }
        final int[] restrictedCalls={0};
        NativeApi restricted=new NativeApi((path,b,bearer)->{restrictedCalls[0]++;throw new NativeApi.ApiError(400,"parental_locked");});
        try{restricted.home(session,"movie");fail("parental denial fallback");}
        catch(NativeApi.ApiError error){assertEquals("parental_locked",error.state);}
        assertEquals(1,restrictedCalls[0]);
        NativeApi wrong=new NativeApi((path,b,bearer)->NativeApi.json("version","wrong","vod_groups",true,"items",new JSONArray()));
        try{wrong.home(session,"series");fail("wrong revision accepted");}
        catch(NativeApi.ApiError error){assertTrue(error.revisionConflict());}
    }
    @Test public void xtreamGroupedEpisodeRetainsOriginalSeriesAndEpisodeRef() throws Exception {
        NativeApi.Session session=new NativeApi.Session(TOKEN,status("xtream"));
        String work="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
        NativeApi api=new NativeApi((path,b,bearer)->{
            if(path.endsWith("/resolve")){
                assertEquals("77",b.optString("id"));assertFalse(b.has("vod_groups"));
                return NativeApi.json("token","signed-fixture");
            }
            assertTrue(path.endsWith("/episodes"));assertEquals("signed-fixture",b.optString("item_token"));
            assertTrue(b.optBoolean("vod_groups"));assertEquals("9",b.optString("category"));
            return NativeApi.json("vod_groups",true,"version",session.revision,"items",new JSONArray().put(
                NativeApi.json("kind","episode","category","9","id","101","series_id","77","work_key",work,"episode_key",work)));
        });
        JSONObject ep=api.episodes(session,NativeApi.json("kind","series","category","9","id","77")).getJSONArray("items").getJSONObject(0);
        assertTrue(NativeVodGroups.grouped(ep));assertEquals("101",NativeProfiles.ref(session,ep).getString("id"));
        assertEquals("77",NativeProfiles.ref(session,ep).getString("series_id"));
    }

    @Test public void explicitPendingUsesRawAuthorizedFallbackButOther503DoesNot()throws Exception{
        NativeApi.Session session=new NativeApi.Session(TOKEN,status("m3u"));
        final int[] calls={0};
        NativeApi warming=new NativeApi((path,b,bearer)->{
            calls[0]++;
            if(b.optBoolean("vod_groups"))throw new NativeApi.ApiError(503,"vod_groups_pending");
            return NativeApi.json("version",session.revision,"items",new JSONArray().put(NativeApi.json("kind","series","seq",11,"name","Real series")),"total",800);
        });
        JSONObject page=warming.vod(session,"series","","","",0);
        assertEquals(2,calls[0]);assertTrue(page.optBoolean("vod_groups_pending"));assertTrue(page.optBoolean("refreshing"));
        assertFalse(NativeVodGroups.supported(page));assertEquals(800,page.optInt("total"));
        NativeSearchState search=new NativeSearchState();long mark=search.start("real");
        assertTrue(search.accept(mark,2,null,page));assertTrue(search.groupPending(2));assertEquals("800 itens",search.count(2));
        JSONObject ready=NativeVodGroups.confirm(NativeApi.json("version",session.revision,"vod_groups",true,"items",new JSONArray().put(NativeApi.json("kind","series","seq",11,"name","Real series","work_key","aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")),"total",100));
        assertTrue(search.accept(mark,2,null,ready));assertFalse(search.groupPending(2));assertEquals("100",search.count(2));
        NativeApi unrelated=new NativeApi((path,b,bearer)->{throw new NativeApi.ApiError(503,"temporary");});
        try{unrelated.vod(session,"series","","","",0);fail("unrelated 503 fallback");}
        catch(NativeApi.ApiError error){assertEquals("temporary",error.state);}
    }
    @Test public void freshVodRetryReResolvesExactXtreamRawReference()throws Exception{
        NativeApi.Session session=new NativeApi.Session(TOKEN,status("xtream"));
        JSONObject row=NativeApi.json("kind","movie","category","7","id","42","token","expired-token","item_token","old-grant");
        final int[] calls={0};
        NativeApi api=new NativeApi((path,b,bearer)->{
            assertEquals(session.revision,b.optString("version"));assertEquals(TOKEN,b.optString("token"));
            if(calls[0]++==0){assertTrue(path.endsWith("/resolve"));assertEquals("42",b.optString("id"));
                assertEquals("7",b.optString("category"));assertEquals("movie",b.optString("kind"));return NativeApi.json("token","fresh-grant");}
            assertTrue(path.endsWith("/play"));assertEquals("fresh-grant",b.optString("item_token"));
            assertFalse(b.optBoolean("relay_hls"));assertFalse(b.optBoolean("tv_relay"));
            return NativeApi.json("url","https://fixture.invalid/movie.mp4");
        });
        assertEquals("https://fixture.invalid/movie.mp4",api.authorizeFreshVod(session,row));assertEquals(2,calls[0]);
        assertEquals("expired-token",row.optString("token"));
        final int[] refused={0};
        NativeApi denied=new NativeApi((path,b,bearer)->{refused[0]++;throw new NativeApi.ApiError(409,"revision_conflict");});
        try{denied.authorizeFreshVod(session,row);fail("Stale revision bypassed");}catch(NativeApi.ApiError expected){assertEquals(409,expected.status);}
        assertEquals(1,refused[0]);
    }
    @Test public void variantResultRetainsUnlabeledVerifiedSourcesAndExcludesForeignOrRestrictedRows()throws Exception{
        NativeApi.Session session=new NativeApi.Session(TOKEN,status("m3u"));
        String work="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            foreign="bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
        JSONObject anchor=NativeApi.json("kind","movie","seq",91,"work_key",work);
        JSONObject alternate=NativeApi.json("kind","movie","seq",92,"work_key",work);
        NativeApi api=new NativeApi((path,body,bearer)->{
            assertTrue(path.endsWith("/vod-variants"));assertEquals(91,body.optInt("seq"));
            assertTrue(body.optBoolean("parental_filter"));
            JSONArray rows=new JSONArray().put(anchor).put(alternate)
                .put(NativeApi.json("kind","movie","seq",93,"work_key",foreign))
                .put(NativeApi.json("kind","movie","seq",94,"work_key",work,"adult",true));
            return NativeApi.json("vod_groups",true,"version",session.revision,"work_key",work,"anchor",anchor,"items",rows,"next",JSONObject.NULL);
        });
        JSONObject result=api.vodVariants(session,anchor);
        JSONArray rows=result.getJSONArray("items");assertEquals(2,rows.length());
        JSONObject actual=rows.getJSONObject(1);
        assertEquals(92,actual.optInt("seq"));assertTrue(NativeVodGroups.grouped(actual));
        assertEquals(2,actual.optInt("variants_count"));assertFalse(actual.has("variant_audio"));
        assertTrue(NativeVodGroups.grouped(result.getJSONObject("anchor")));
    }
}
