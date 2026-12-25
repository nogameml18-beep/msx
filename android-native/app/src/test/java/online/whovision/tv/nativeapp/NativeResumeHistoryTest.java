package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;

public class NativeResumeHistoryTest {
    private static final String TOKEN = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
    private static final String ACCOUNT = "0123456789abcdef0123456789abcdef";
    private NativeApi.Session session(String revision) throws Exception {
        return new NativeApi.Session(TOKEN, NativeApi.json("status","active","catalog_v3",true,
            "revision",revision,"playlist_id","playlist-1","catalog_mode","m3u"));
    }
    private NativeProfiles cloud(JSONObject... records) throws Exception {
        JSONArray rows = new JSONArray().put(NativeApi.json("kind","profile","profile","ana",
            "key","","value",NativeApi.json("name","Ana","avatar",1),"updated_at",1));
        for (JSONObject row:records) rows.put(row);
        return new NativeProfiles(NativeApi.json("account",ACCOUNT,"records",rows));
    }
    private JSONObject movie(int seq) {
        return NativeApi.json("kind","movie","seq",seq,"name","Filme "+seq,
            "poster","https://image.tmdb.org/t/p/w500/movie.jpg");
    }
    private JSONObject progress(JSONObject item,long time,double position,double duration,boolean completed) {
        return NativeApi.json("kind","progress","profile","principal","key","real-key-"+item.optInt("seq"),
            "updated_at",time,"value",NativeApi.json("position",position,"duration",duration,"completed",completed),"item",item);
    }
    @Test public void instantBeforeAnyCloudResponseAndExactResume() throws Exception {
        NativeResumeHistory h=new NativeResumeHistory(); NativeApi.Session s=session("r1"); NativeProfiles c=cloud();
        JSONObject film=movie(10);
        assertNotNull(h.record(s,"principal",c,film,24500,100000));
        JSONObject item=h.rows(s,"principal",c).getJSONObject(0);
        assertEquals("Filme 10",item.getString("name"));
        assertEquals(24.5,item.getDouble("_position"),.001);
        assertEquals(100.0,item.getDouble("_duration"),.001);
        assertEquals(24500,h.resume(s,"principal",c,film));
        assertTrue(item.optBoolean("_locally_played"));
        assertEquals(0,c.items("progress","principal").length()); // never mutate cloud baseline
    }
    @Test public void completedHidesImmediatelyAndShortOrLiveNeverCreatesCard() throws Exception {
        NativeResumeHistory h=new NativeResumeHistory(); NativeApi.Session s=session("r1");JSONObject film=movie(10);
        NativeProfiles c=cloud(progress(film,5,45,100,false));
        assertNull(h.record(s,"principal",c,movie(20),2999,100000));
        assertNull(h.record(s,"principal",c,NativeApi.json("kind","live","seq",1),20000,100000));
        assertNotNull(h.record(s,"principal",c,film,95000,100000));
        assertEquals(0,h.rows(s,"principal",c).length());
        assertEquals(0,h.resume(s,"principal",c,film));
    }
    @Test public void perItemDedupAndProfileRevisionParentalIsolation() throws Exception {
        NativeResumeHistory h=new NativeResumeHistory(); NativeApi.Session s=session("r1"); NativeProfiles c=cloud();
        JSONObject first=NativeApi.json("kind","episode","seq",11,"name","Série","season",2,"episode",5),
            second=NativeApi.json("kind","episode","seq",12,"name","Série","season",2,"episode",6);
        assertNotNull(h.record(s,"principal",c,first,20000,100000));
        assertNull(h.record(s,"principal",c,first,20000,100000));
        assertNotNull(h.record(s,"principal",c,second,20000,100000));
        JSONArray rows=h.rows(s,"principal",c);
        assertEquals(2,rows.length());assertEquals(12,rows.getJSONObject(0).getInt("seq"));
        assertEquals(2,rows.getJSONObject(0).getInt("_season"));assertEquals(6,rows.getJSONObject(0).getInt("_episode"));
        assertEquals(0,h.rows(s,"ana",c).length());
        JSONObject adult=movie(30).put("adult",true);assertNull(h.record(s,"principal",c,adult,20000,100000));
        assertEquals(0,h.rows(session("r2"),"principal",c).length());
    }
    @Test public void olderAckMustNotEraseNewerLocalAndCloudChangesNeverGetOverriddenAfterAck() throws Exception {
        NativeResumeHistory h=new NativeResumeHistory();NativeApi.Session s=session("r1");NativeProfiles c=cloud();JSONObject film=movie(10);
        NativeResumeHistory.Entry a=h.record(s,"principal",c,film,20000,100000);
        NativeResumeHistory.Entry b=h.record(s,"principal",c,film,30000,100000);
        NativeProfiles accepted=cloud(progress(NativeApi.json("kind","movie","seq",10),11,20,100,false));
        h.acknowledge(a,accepted);
        assertEquals(30,h.rows(s,"principal",accepted).getJSONObject(0).getDouble("_position"),.001);
        NativeProfiles accepted2=cloud(progress(NativeApi.json("kind","movie","seq",10),12,30,100,false));
        h.acknowledge(b,accepted2);
        assertEquals("Filme 10",h.rows(s,"principal",accepted2).getJSONObject(0).getString("name"));
        NativeProfiles removed=cloud(progress(NativeApi.json("kind","movie","seq",10),13,100,100,true));
        assertEquals(0,h.rows(s,"principal",removed).length());
    }
    @Test public void consecutiveWritesUseOwnConfirmedTimestampNotStaleUiSnapshot() throws Exception {
        NativeResumeHistory h=new NativeResumeHistory();NativeApi.Session s=session("r1");NativeProfiles c=cloud();JSONObject film=movie(10);
        NativeResumeHistory.Entry a=h.record(s,"principal",c,film,20000,100000);
        NativeResumeHistory.Entry b=h.record(s,"principal",c,film,30000,100000);
        JSONObject firstOp=a.change().getJSONArray("changes").getJSONObject(0);
        assertTrue(firstOp.isNull("base_updated_at"));
        h.acknowledge(a,cloud(progress(film,50,20,100,false)));
        JSONObject next=b.change().getJSONArray("changes").getJSONObject(0);
        assertEquals(50,next.getLong("base_updated_at"));
        assertEquals("real-key-10",next.getString("key"));
    }
    @Test public void retryFailedObservationAndNewRemoteCompletionDoNotLosePlayback() throws Exception {
        NativeResumeHistory h=new NativeResumeHistory();NativeApi.Session s=session("r1");NativeProfiles c=cloud();JSONObject film=movie(10);
        NativeResumeHistory.Entry pending=h.record(s,"principal",c,film,20000,100000);
        h.failed(pending);
        assertNotNull(h.record(s,"principal",c,film,20000,100000));
        NativeResumeHistory.Entry recent=h.record(s,"principal",c,film,21000,100000);
        NativeProfiles confirmed=cloud(progress(film,50,21,100,false));
        h.acknowledge(recent,confirmed);
        assertNull(h.record(s,"principal",confirmed,film,21000,100000));
        NativeProfiles remoteCompleted=cloud(progress(film,60,100,100,true));
        assertNotNull(h.record(s,"principal",remoteCompleted,film,21000,100000));
    }
    @Test public void actualPlayedTitleWithoutArtIsNotAnInventedCloudCard() throws Exception {
        NativeResumeHistory h=new NativeResumeHistory();NativeApi.Session s=session("r1");NativeProfiles c=cloud();
        JSONObject actual=NativeApi.json("kind","movie","seq",88,"name","Título real");
        h.record(s,"principal",c,actual,20000,100000);
        assertTrue(NativeResumeHistory.visible(h.rows(s,"principal",c).getJSONObject(0),""));
        assertFalse(NativeResumeHistory.visible(actual,""));
        h.clear();
        assertEquals(0,h.rows(s,"principal",c).length());
    }
    @Test public void currentPlayerIdentityPreservesOnlyMatchingAuthorizedMetadata() throws Exception {
        NativeApi.Session s=session("r1");JSONObject original=movie(10);
        JSONObject report=NativeApi.json("kind","movie","seq",10);
        JSONObject same=NativeResumeHistory.reportedItem(s,original,report);
        assertEquals("Filme 10",same.getString("name"));assertEquals(original.getString("poster"),same.getString("poster"));
        JSONObject next=NativeResumeHistory.reportedItem(s,original,NativeApi.json("kind","episode","seq",11,"title","Episódio seguinte"));
        assertEquals("Episódio seguinte",next.getString("name"));assertFalse(next.has("poster"));assertEquals(11,next.getInt("seq"));
    }
    @Test public void conflictDropsOnlyConflictedPendingCard() throws Exception {
        NativeResumeHistory h=new NativeResumeHistory();NativeApi.Session s=session("r1");NativeProfiles c=cloud();JSONObject film=movie(10);
        NativeResumeHistory.Entry entry=h.record(s,"principal",c,film,20000,100000);
        h.reject(entry);
        assertEquals(0,h.rows(s,"principal",c).length());
        NativeResumeHistory.Entry retry=h.record(s,"principal",c,film,20000,100000);
        assertNotNull(retry);
    }
}
