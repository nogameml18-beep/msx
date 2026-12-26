package online.whovision.tv.nativeapp;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;

public final class NativeEntrySyncPlanTest {
    private JSONObject row(String kind,int seq)throws Exception{
        return new JSONObject().put("kind",kind).put("seq",seq).put("id",String.valueOf(seq)).put("name",kind+" "+seq);
    }
    private JSONObject page(String kind,int count,long total)throws Exception{
        JSONArray items=new JSONArray();for(int i=0;i<count;i++)items.put(row(kind,i+1));
        return new JSONObject().put("items",items).put("total",total);
    }
    private JSONObject home(String kind)throws Exception{
        JSONObject p=page(kind,10,330477);
        JSONArray top=new JSONArray();for(int i=1;i<=10;i++)top.put(String.valueOf(i));
        p.put("shelves",new JSONObject().put("top",top));return p;
    }
    @Test public void partialOrUnknownIndexNeverReusesPreviousCache()throws Exception{
        JSONObject movie=page("movie",36,330477),series=page("series",36,330477),live=page("live",36,330477);
        JSONObject[] h={home("movie"),home("series")};
        assertTrue(NativeEntrySyncPlan.reuse("ready_complete",true,movie,series,live,h));
        for(String status:new String[]{"ready_partial","validating","importing","preparing","","error"})
            assertFalse(NativeEntrySyncPlan.reuse(status,true,movie,series,live,h));
        assertFalse(NativeEntrySyncPlan.reuse("ready_complete",false,movie,series,live,h));
        assertFalse(NativeEntrySyncPlan.reuse("ready_complete",true,movie,null,live,h));
    }
    @Test public void stampChangesWithEveryAuthorizationAndRevisionDimension(){
        String a=NativeEntrySyncPlan.stamp("a","list","r1","m3u","p1",false);
        assertNotEquals(a,NativeEntrySyncPlan.stamp("b","list","r1","m3u","p1",false));
        assertNotEquals(a,NativeEntrySyncPlan.stamp("a","list2","r1","m3u","p1",false));
        assertNotEquals(a,NativeEntrySyncPlan.stamp("a","list","r2","m3u","p1",false));
        assertNotEquals(a,NativeEntrySyncPlan.stamp("a","list","r1","xtream","p1",false));
        assertNotEquals(a,NativeEntrySyncPlan.stamp("a","list","r1","m3u","p2",false));
        assertNotEquals(a,NativeEntrySyncPlan.stamp("a","list","r1","m3u","p1",true));
    }
    @Test public void transientEmptyCannotReplacePositiveCatalogOrHome()throws Exception{
        assertFalse(NativeEntrySyncPlan.pageReady(page("series",0,330477)));
        assertTrue(NativeEntrySyncPlan.pageReady(page("series",0,0)));
        JSONObject cold=page("series",0,330477).put("refreshing",true).put("cache","cold");
        assertFalse(NativeEntrySyncPlan.homeReady(cold));
        assertFalse(NativeEntrySyncPlan.coherent(new JSONObject[]{page("movie",36,330477),page("series",36,330477),page("live",36,330477)},new JSONObject[]{home("movie"),page("series",0,0)}));
    }
    @Test public void largeCatalogOnlyPlansActualVisibleWindowsAndDeduplicates()throws Exception{
        NativeEntrySyncPlan p=NativeEntrySyncPlan.build(new JSONObject[]{page("movie",36,330477),page("series",36,330477),page("live",36,330477)},new JSONObject[]{home("movie"),home("series")},12);
        assertTrue(p.art.size()<=NativeEntrySyncPlan.MAX_ART);
        assertTrue(p.details.size()<=NativeEntrySyncPlan.MAX_DETAILS);
        assertEquals(4,p.guides.size());
        assertTrue(p.art.stream().anyMatch(a->a.wide));
        assertTrue(p.art.stream().anyMatch(a->"live".equals(a.item.optString("kind"))));
        NativeEntrySyncPlan partial=NativeEntrySyncPlan.build(new JSONObject[]{null,page("series",36,330477),null},new JSONObject[]{null,home("series")},6);
        assertFalse(partial.art.isEmpty());assertTrue(partial.guides.isEmpty());
    }
    @Test public void metadataAndGuideCountsRequireRealFacts()throws Exception{
        assertFalse(NativeEntrySyncPlan.synopsisReady(new JSONObject().put("overview","")));
        assertTrue(NativeEntrySyncPlan.synopsisReady(new JSONObject().put("overview","Sinopse real")));
        assertFalse(NativeEntrySyncPlan.detailsReady(new JSONObject().put("overview","Sinopse real").put("cast",new JSONArray())));
        assertFalse(NativeEntrySyncPlan.guideReady(new JSONObject().put("programs",new JSONArray())));
        assertFalse(NativeEntrySyncPlan.guideReady(new JSONObject().put("programs",new JSONArray().put(new JSONObject().put("title","Guia sem horários")))));
        JSONObject invalid=new JSONObject().put("title","Guia inválido").put("start",200).put("end",100);
        assertFalse(NativeEntrySyncPlan.guideReady(new JSONObject().put("programs",new JSONArray().put(invalid))));
        JSONObject real=new JSONObject().put("title","Guia real").put("start",100).put("end",200);
        assertTrue(NativeEntrySyncPlan.guideReady(new JSONObject().put("programs",new JSONArray().put(invalid).put(real))));
        assertFalse(NativeEntrySyncPlan.validProgramme(new JSONObject().put("title"," ").put("start",100).put("end",200)));
        assertTrue(NativeEntrySyncPlan.guideReady(new JSONObject().put("programs",new JSONArray()).put("days",new JSONArray().put(new JSONObject().put("programs",new JSONArray().put(real))))));
    }
    @Test public void entryRequiresFreshCategorizedPagesAndTerminalAssetResponses()throws Exception{
        JSONObject live=page("live",12,330477);
        assertFalse(NativeEntrySyncPlan.entryPageReady(live));
        live.put("categories",new JSONArray());assertTrue(NativeEntrySyncPlan.entryPageReady(live));
        live.put("vod_groups_pending",true);assertFalse(NativeEntrySyncPlan.entryPageReady(live));
        JSONObject fresh=home("movie");assertTrue(NativeEntrySyncPlan.entryHomeReady(fresh));
        fresh.put("refreshing",true);assertFalse(NativeEntrySyncPlan.entryHomeReady(fresh));
        fresh.put("refreshing",false).put("cache","stale");assertFalse(NativeEntrySyncPlan.entryHomeReady(fresh));
        assertFalse(NativeEntrySyncPlan.entryMetadataResolved(new JSONObject().put("metadata_pending",true)));
        assertTrue(NativeEntrySyncPlan.entryMetadataResolved(new JSONObject()));
        assertFalse(NativeEntrySyncPlan.entryArtworkResolved(new JSONObject().put("artwork_pending",true)));
        assertTrue(NativeEntrySyncPlan.entryArtworkResolved(new JSONObject().put("poster_source","none")));
        assertFalse(NativeEntrySyncPlan.entryGuideResolved(new JSONObject()));
        assertTrue(NativeEntrySyncPlan.entryGuideResolved(new JSONObject().put("programs",new JSONArray())));
    }
    @Test public void previousPopulatedHomeSurvivesTransientColdResponseWithinExactScope()throws Exception{
        JSONObject prior=home("series"),empty=page("series",0,330477).put("cache","cold").put("refreshing",true);
        JSONObject retained=NativeEntrySyncPlan.preferHome(empty,prior,"series");
        assertEquals(10,NativeApi.ranked(retained,"top","series").length());
        assertEquals("stale",retained.optString("cache"));
        assertTrue(NativeEntrySyncPlan.homeReady(retained));
        assertEquals(10,NativeApi.ranked(NativeEntrySyncPlan.preferHome(null,prior,"series"),"top","series").length());
        assertSame(empty,NativeEntrySyncPlan.preferHome(empty,null,"series"));
        JSONObject newHome=home("series").put("marker","new");
        assertSame(newHome,NativeEntrySyncPlan.preferHome(newHome,prior,"series"));
    }
}
