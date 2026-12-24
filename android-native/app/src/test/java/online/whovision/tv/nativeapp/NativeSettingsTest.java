package online.whovision.tv.nativeapp;

import org.json.*;
import org.junit.Test;
import static org.junit.Assert.*;

public class NativeSettingsTest {
    @Test public void sportsOnlyRealAuthorizedLiveCategories() throws Exception {
        JSONArray groups=new JSONArray().put(NativeApi.json("id","sports","name","FÚTEBOL e Esportes","cat_key","opaque-real","adult",false)).put(NativeApi.json("id","drama","name","Drama")).put(NativeApi.json("id","blocked","name","Futebol","adult",true));
        JSONArray selected=NativeApi.sportsCategories(groups);assertEquals(1,selected.length());assertEquals("sports",NativeApi.categoryId(selected.getJSONObject(0)));
        NativeApi.Session fixture=new NativeApi.Session("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",NativeApi.json("status","active","catalog_v3",true,"revision","0123456789abcdef0123456789abcdef","catalog_mode","xtream"));
        NativeApi api=new NativeApi((path,body,bearer)->{
            if(path.endsWith("/categories"))return NativeApi.json("categories",groups);
            assertTrue(path.endsWith("/page"));assertEquals("sports",body.optString("category"));assertEquals("opaque-real",body.optString("cat_key"));assertEquals(0,body.optInt("after"));
            return NativeApi.json("items",new JSONArray().put(NativeApi.json("kind","live","name","Canal esportivo da lista")));
        });
        assertEquals(1,api.sports(fixture,"drama","",90).getJSONArray("items").length());
        NativeApi empty=new NativeApi((path,body,bearer)->{assertTrue(path.endsWith("/categories"));return NativeApi.json("categories",new JSONArray());});
        assertEquals(0,empty.sports(fixture,"","",0).getJSONArray("items").length());
    }

    private static final String TOKEN="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQ";
    private static final String REV="12345678901234567890123456789012";
    private static final String CODE="A123456789";
    private static final String OWNER=CODE+":aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    private static final String ACCOUNT="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    private NativeApi.Session session()throws Exception {
        return new NativeApi.Session(TOKEN,NativeApi.json("status","active","catalog_v3",true,
            "catalog_mode","m3u","revision",REV,"code",CODE,"playlist_id",OWNER));
    }
    @Test public void cloudUsesPutNotPostAndProfileCasSafely()throws Exception {
        NativeApi.Session s=session();
        String path="/api/device/profile-cloud?version="+REV;
        assertEquals("GET",NativeApi.httpMethod(path,null));
        assertEquals("PUT",NativeApi.httpMethod(path,new JSONObject()));
        assertEquals("POST",NativeApi.httpMethod("/api/device/profile-cloud/presence",new JSONObject()));
        JSONObject existing=NativeApi.json("kind","profile","profile","ana","key","","updated_at",123L,"value",NativeApi.json("name","Ana","avatar",7));
        NativeProfiles p=new NativeProfiles(NativeApi.json("account",ACCOUNT,"records",new JSONArray().put(existing)));
        JSONObject edited=p.profileChange(s,"ana"," Ana Maria ",8,false).getJSONArray("changes").getJSONObject(0);
        assertEquals(123,edited.getLong("base_updated_at"));
        assertEquals("Ana Maria",edited.getJSONObject("value").getString("name"));
        assertEquals(8,edited.getJSONObject("value").getInt("avatar"));
        assertFalse(edited.has("item"));
        JSONObject created=p.profileChange(s,"pnew","Novo",3,false).getJSONArray("changes").getJSONObject(0);
        assertTrue(created.isNull("base_updated_at"));
        JSONObject removed=p.profileChange(s,"ana","",0,true).getJSONArray("changes").getJSONObject(0);
        assertTrue(removed.isNull("value"));assertEquals(123,removed.getLong("base_updated_at"));
        try{p.profileChange(s,"principal","",0,true);fail("principal removed");}catch(java.io.IOException expected){}
    }
    @Test public void authorizedPlaylistOperationsBindOwnerAndRevision()throws Exception {
        NativeApi.Session s=session();
        NativeApi api=new NativeApi((path,body,bearer)->{
            assertEquals(TOKEN,body.getString("token"));assertNull(bearer);
            if(path.endsWith("/playlists"))return NativeApi.json("items",new JSONArray()
                .put(NativeApi.json("id",OWNER,"name","Lista autorizada","ready",true,"selected",true))
                .put(NativeApi.json("id","OUTRO","name","Lista diferente","ready",true)));
            assertEquals(OWNER,body.getString("playlist"));
            if(path.endsWith("/select"))return NativeApi.json("items",new JSONArray());
            if(path.endsWith("/refresh")){assertEquals(REV,body.getString("revision"));return NativeApi.json("state","queued","id","job1","playlist",OWNER);}
            assertTrue(path.endsWith("/refresh-status"));assertEquals("job1",body.getString("id"));return NativeApi.json("state","ready");
        });
        assertEquals(1,api.playlists(s).length());
        api.selectPlaylist(s,OWNER);assertEquals("queued",api.refreshPlaylist(s,OWNER).getString("state"));assertEquals("ready",api.playlistRefreshStatus(s,OWNER,"job1").getString("state"));
        try{api.selectPlaylist(s,"other");fail("foreign list");}catch(java.io.IOException expected){}
    }
    @Test public void parentalAndRecoveryUseExactServerContracts()throws Exception {
        NativeApi.Session s=session();String mac="02:A1:B2:C3:D4:E5";
        NativeApi api=new NativeApi((path,body,bearer)->{
            assertNull(bearer);
            if(path.endsWith("/parental")){
                if("unlock".equals(body.getString("action"))){assertEquals("1234",body.getString("pin"));assertEquals(REV,body.getString("version"));return NativeApi.json("configured",true,"enabled",true,"grant","ggggggggggggggggggggggggggggggggggggggggggg","expires_in",300);}
                if("lock".equals(body.getString("action")))return NativeApi.json("configured",true,"enabled",true);
                assertEquals("change",body.getString("action"));assertEquals("1234",body.getString("pin"));assertEquals("5678",body.getString("new_pin"));return NativeApi.json("configured",true,"enabled",true);}
            assertEquals("/api/android/device/recovery",path);assertEquals(mac,body.getString("native_mac"));
            if("prepare".equals(body.getString("action"))){assertEquals(TOKEN,body.getString("token"));assertEquals(3,body.length());return NativeApi.json("recovery_code","ABCD-EFGH-IJKL-MNOP","expires_at",System.currentTimeMillis()/1000+2000);}
            assertEquals("ABCD-EFGH-IJKL-MNOP",body.getString("recovery_code"));assertEquals(3,body.length());return NativeApi.json("token",TOKEN,"code",CODE,"mac",mac);
        });
        assertTrue(api.parental(s,"change","1234","5678").getBoolean("configured"));
        assertEquals("ABCD-EFGH-IJKL-MNOP",api.recoveryPrepare(s,mac).getString("recovery_code"));
        assertEquals(TOKEN,api.recoveryRestore(mac,"ABCD-EFGH-IJKL-MNOP"));
        try{api.parental(s,"change","12","5678");fail("invalid PIN");}catch(java.io.IOException expected){}
        assertTrue(s.parentalFilter());
        api.parental(s,"unlock","1234",null);assertTrue(s.parentalUnlocked());assertFalse(s.parentalFilter());
        api.parental(s,"lock",null,null);assertFalse(s.parentalUnlocked());assertTrue(s.parentalFilter());
    }
    @Test public void detailsAndGlobalLookupUseRealScopedReferences()throws Exception {
        NativeApi.Session s=session();
        NativeApi api=new NativeApi((path,body,bearer)->{assertEquals(TOKEN,body.getString("token"));assertEquals(REV,body.getString("version"));assertTrue(body.getBoolean("parental_filter"));
            if(path.endsWith("/details")){assertEquals(5,body.getInt("seq"));return NativeApi.json("overview","Sinopse autorizada");}
            assertEquals("Filme",body.getString("query"));return NativeApi.json("items",new JSONArray().put(NativeApi.json("name","Filme","kind","movie","seq",5)));
        });
        assertEquals("Sinopse autorizada",api.metadata(s,NativeApi.json("kind","movie","seq",5)).getString("overview"));
        assertEquals(1,api.search(s,"movie","Filme").length());
        assertEquals(1,api.search(s,"live","Filme").length());
    }
}
