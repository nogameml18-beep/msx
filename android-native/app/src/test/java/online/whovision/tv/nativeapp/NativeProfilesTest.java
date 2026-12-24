package online.whovision.tv.nativeapp;
import org.json.*;
import org.junit.Test;
import static org.junit.Assert.*;

public class NativeProfilesTest {
    static final String TOKEN="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", REV="0123456789abcdef0123456789abcdef", ACCOUNT="0123456789abcdef0123456789abcdef", KEY="0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
    NativeApi.Session session(String mode)throws Exception{return new NativeApi.Session(TOKEN,NativeApi.json("status","active","catalog_v3",true,"revision",REV,"catalog_mode",mode));}
    JSONObject profile(String p,String name){return NativeApi.json("kind","profile","profile",p,"key","","value",NativeApi.json("name",name,"avatar",1),"updated_at",123L);}
    JSONObject favorite(JSONObject item){return NativeApi.json("kind","favorite","profile","ana","key",KEY,"value",true,"updated_at",456L,"item",item);}
    NativeProfiles cloud(JSONArray rows)throws Exception{return new NativeProfiles(NativeApi.json("account",ACCOUNT,"records",rows,"conflicts",new JSONArray()));}
    @Test public void profilesAndTimestampSafeCloudWrite()throws Exception{
        NativeApi.Session s=session("m3u");JSONObject item=NativeApi.json("kind","movie","seq",4,"name","Filme");
        NativeProfiles c=cloud(new JSONArray().put(profile("ana","Ana")).put(favorite(item)));
        assertEquals("Ana",c.names.get("ana"));assertTrue(c.favorite(s,"ana",item));assertEquals(1,c.items("favorite","ana").length());assertEquals(0,c.items("favorite","principal").length());
        JSONObject op=c.change(s,"favorite","ana",item,false).getJSONArray("changes").getJSONObject(0);
        assertEquals(456L,op.getLong("base_updated_at"));assertEquals(KEY,op.getString("key"));assertFalse(op.getBoolean("value"));assertEquals(2,op.getJSONObject("item").length());
        JSONObject newOp=c.change(s,"favorite","ana",NativeApi.json("kind","movie","seq",5),true).getJSONArray("changes").getJSONObject(0);assertTrue(newOp.isNull("base_updated_at"));assertEquals("",newOp.getString("key"));
    }
    @Test public void bearerAndRevisionOnlyForCloud()throws Exception{
        NativeApi.Session s=session("xtream");NativeApi api=new NativeApi((path,body,bearer)->{assertEquals("/api/device/profile-cloud?version="+REV,path);assertEquals(TOKEN,bearer);assertNull(body);return NativeApi.json("account",ACCOUNT,"records",new JSONArray());});
        assertEquals(ACCOUNT,api.profileCloud(s,null).getString("account"));
    }
    @Test public void realLiveEpgAndPresenceContract() throws Exception {
        NativeApi.Session s=session("m3u");
        NativeApi api=new NativeApi((path,body,bearer)->{
            if(path.equals("/api/device/catalog/epg")){assertEquals(TOKEN,body.getString("token"));assertEquals(8,body.getInt("seq"));assertTrue(body.getBoolean("day"));return NativeApi.json("programs",new JSONArray().put(NativeApi.json("title","Programa real","start",1700000000,"end",1700001800)));}
            assertEquals("/api/device/profile-cloud/presence",path);assertEquals(TOKEN,bearer);assertEquals(REV,body.getString("version"));assertEquals("heartbeat",body.getString("action"));return NativeApi.json("active",true);
        });
        assertEquals("Programa real",api.epg(s,NativeApi.json("kind","live","seq",8)).getJSONObject(0).getString("title"));
        assertTrue(api.profilePresence(s,"ana",REV,"heartbeat").getBoolean("active"));
    }
    @Test public void resumeAndConflict()throws Exception{
        NativeApi.Session s=session("xtream");JSONObject row=NativeApi.json("kind","episode","category","4","id","24","series_id","16","name","Episódio");
        NativeProfiles c=cloud(new JSONArray().put(profile("ana","Ana")).put(NativeApi.json("kind","progress","profile","ana","key",KEY,"updated_at",100L,"value",NativeApi.json("position",55.1,"duration",1000,"completed",false),"item",row)));
        assertEquals(55100,c.resume(s,"ana",row));assertEquals(1,c.items("progress","ana").length());assertEquals(4,NativeProfiles.ref(s,row).length());
        try{NativeProfiles.ref(s,NativeApi.json("kind","movie","id","1","category","2","adult",true));fail("adult allowed");}catch(java.io.IOException expected){}
        try{NativeProfiles.requireNoConflict(NativeApi.json("conflicts",new JSONArray().put(new JSONObject())));fail("conflict ignored");}catch(java.io.IOException expected){}
    }

    @Test public void progressKeepsRealSeasonEpisodeForContinue()throws Exception{
        // Card Continuar "T2:E5": T:E real gravado no value do
        // progresso volta como _season/_episode; sem T:E, nada inventado.
        JSONObject row=NativeApi.json("kind","episode","seq",9);
        NativeProfiles c=cloud(new JSONArray().put(profile("ana","Ana")).put(
            NativeApi.json("kind","progress","profile","ana","key",KEY,"updated_at",100L,
                "value",NativeApi.json("position",600,"duration",2400,"completed",false,"season",2,"episode",5),
                "item",row)));
        JSONObject item=c.items("progress","ana").getJSONObject(0);
        assertEquals(2,item.getInt("_season"));
        assertEquals(5,item.getInt("_episode"));
        assertEquals("T2:E5",NativeParity.episodeLabel(item.getInt("_season"),item.getInt("_episode")));
        NativeProfiles plain=cloud(new JSONArray().put(profile("ana","Ana")).put(
            NativeApi.json("kind","progress","profile","ana","key",KEY,"updated_at",100L,
                "value",NativeApi.json("position",600,"duration",2400,"completed",false),
                "item",NativeApi.json("kind","movie","seq",3))));
        assertFalse(plain.items("progress","ana").getJSONObject(0).has("_season"));
    }

    @Test public void pickerCacheKeepsOnlyProfileRecords()throws Exception{
        JSONObject item=NativeApi.json("kind","movie","seq",4,"name","Filme");
        NativeProfiles c=cloud(new JSONArray().put(profile("ana","Ana")).put(favorite(item)));
        JSONArray cached=c.profileOnlyRecords();
        assertEquals(1,cached.length());
        assertEquals("profile",cached.getJSONObject(0).getString("kind"));
        NativeProfiles reopened=new NativeProfiles(NativeApi.json("account",ACCOUNT,"records",cached));
        assertEquals("Ana",reopened.names.get("ana"));
        assertEquals("Principal",reopened.names.get("principal"));
        assertEquals(0,reopened.items("favorite","ana").length());
    }

    @Test public void reopenCacheKeepsContinueButNeverAdult()throws Exception{
        JSONObject item=NativeApi.json("kind","movie","seq",4,"name","Filme");
        JSONObject adult=NativeApi.json("kind","movie","seq",5,"name","X","adult",true);
        NativeProfiles c=cloud(new JSONArray().put(profile("ana","Ana"))
            .put(favorite(item)).put(favorite(adult))
            .put(NativeApi.json("kind","progress","profile","ana","key",KEY,
                "updated_at",100L,
                "value",NativeApi.json("position",600,"duration",2400,"completed",false),
                "item",item)));
        JSONArray cached=c.cacheRecords();
        NativeProfiles reopened=new NativeProfiles(
            NativeApi.json("account",ACCOUNT,"records",cached));
        assertEquals(1,reopened.items("progress","ana").length());
        assertEquals(1,reopened.items("favorite","ana",true).length());
        assertEquals("Filme",reopened.items("favorite","ana",true)
            .getJSONObject(0).getString("name"));
    }
}
