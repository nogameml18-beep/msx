package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;

public class NativeDetailMetadataTest {
    @Test public void emptyArraysAndEncodedPunctuationNeverBecomePeople() throws Exception {
        for(Object raw:new Object[]{new JSONArray(),"[]","[ ]","{}", "[",new JSONArray().put("[").put("]"),JSONObject.NULL}){
            JSONObject row=new JSONObject().put("cast",raw);
            assertTrue(NativeDetailMetadata.cast(row).isEmpty());
        }
        JSONObject real=new JSONObject().put("cast","[{\"name\":\"Ana Silva\",\"character\":\"Hero\"},\"Bruno Costa\"]");
        assertEquals("Ana Silva",NativeDetailMetadata.cast(real).get(0)[0]);
        assertEquals("Hero",NativeDetailMetadata.cast(real).get(0)[1]);
        assertEquals("Bruno Costa",NativeDetailMetadata.cast(real).get(1)[0]);
        JSONObject alias=new JSONObject().put("cast",new JSONArray()).put("actors","Carla, Davi");
        assertEquals(2,NativeDetailMetadata.cast(alias).size());
    }
    @Test public void partialRefreshPreservesRealPriorSynopsisAndCast() throws Exception {
        JSONObject old=new JSONObject().put("overview","Real synopsis").put("cast",new JSONArray().put(new JSONObject().put("name","Real Actor").put("photo","https://art.invalid/actor.jpg"))).put("year","2023").put("poster","https://art.invalid/old.jpg");
        JSONObject blank=new JSONObject().put("overview","").put("cast","[]").put("year","").put("poster_source","none");
        JSONObject merged=NativeDetailMetadata.merge(old,blank);
        assertEquals("Real synopsis",NativeDetailMetadata.synopsis(merged));
        assertEquals("Real Actor",NativeDetailMetadata.cast(merged).get(0)[0]);
        assertEquals("2023",merged.optString("year"));
        assertFalse(merged.has("poster"));
        JSONObject next=new JSONObject().put("plot","New verified facts").put("cast","New Actor").put("directors",new JSONArray().put("Real Director")).put("genres",new JSONArray().put("Drama")).put("runtime_minutes",96);
        JSONObject refreshed=NativeDetailMetadata.merge(merged,next);
        assertEquals("New verified facts",NativeDetailMetadata.synopsis(refreshed));
        assertEquals("New Actor",NativeDetailMetadata.cast(refreshed).get(0)[0]);
        assertEquals("Real Director",refreshed.optString("director"));
        assertEquals("Drama",refreshed.optString("genre"));
        assertEquals("96",refreshed.optString("duration"));
    }
    @Test public void olderBlankResponseCannotEraseLatestVisibleFacts() throws Exception {
        JSONObject newer=new JSONObject().put("overview","Latest plot").put("cast","Latest Actor");
        JSONObject older=new JSONObject().put("overview"," ").put("cast","[]");
        JSONObject kept=NativeDetailMetadata.merge(older,newer);
        assertEquals("Latest plot",NativeDetailMetadata.synopsis(kept));
        assertEquals("Latest Actor",NativeDetailMetadata.cast(kept).get(0)[0]);
        assertEquals("Latest plot",NativeDetailMetadata.synopsis(NativeDetailMetadata.merge(newer,older)));
    }
}
