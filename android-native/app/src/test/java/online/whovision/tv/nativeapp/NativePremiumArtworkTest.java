package online.whovision.tv.nativeapp;

import org.junit.Test;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;
import static org.junit.Assert.*;

public final class NativePremiumArtworkTest {
    @Test public void largeHeroRejectsTinyArtWithoutRejectingRealPoster(){
        assertFalse(NativeArtwork.acceptable(NativeArtwork.Role.FEATURE,240,135));
        assertFalse(NativeArtwork.acceptable(NativeArtwork.Role.FEATURE,185,278));
        assertTrue(NativeArtwork.acceptable(NativeArtwork.Role.FEATURE,640,360));
        assertTrue(NativeArtwork.acceptable(NativeArtwork.Role.FEATURE,480,720));
        assertTrue(NativeArtwork.acceptable(NativeArtwork.Role.BACKDROP,240,135)); // small rail unaffected
    }
    @Test public void featurePrefersSameRoleHighResolutionAndNeverResurrectsRejectedArt(){
        Map<String,String> fields=new HashMap<>();
        String ticket="/api/device/artwork-thumb/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
        String wide="https://image.tmdb.org/t/p/w780/wv_fixture_wide.jpg";
        String poster="https://image.tmdb.org/t/p/w185/wv_fixture_poster.jpg";
        fields.put("backdrop_thumb",ticket);fields.put("backdrop_url",wide);fields.put("poster_url",poster);
        assertEquals(Arrays.asList(wide,ticket,poster),NativeArtwork.featureChain(fields));
        fields.put("backdrop_source","none");
        assertEquals(Arrays.asList(poster),NativeArtwork.featureChain(fields));
        fields.put("poster_source","none");
        assertTrue(NativeArtwork.featureChain(fields).isEmpty());
    }
    @Test public void pageArtEnrichmentMatchesExactRawLocatorAndPreservesOrder()throws Exception{
        JSONObject old=new JSONObject().put("kind","series").put("seq",1).put("name","One Piece").put("poster_url","prior").put("group","anime");
        JSONObject other=new JSONObject().put("kind","series").put("seq",2).put("name","One Piece").put("poster_url","different");
        NativeVodPager pager=new NativeVodPager(new JSONArray().put(old).put(other),36);
        JSONObject update=new JSONObject().put("kind","series").put("seq",1).put("name","changed").put("poster_url","verified").put("artwork_pending",false);
        JSONObject absent=new JSONObject().put("kind","series").put("seq",2).put("poster_url","").put("artwork_pending",true);
        assertTrue(pager.mergeArtwork(new JSONArray().put(absent).put(update)));
        assertEquals(2,pager.items.length());assertEquals(1,pager.items.getJSONObject(0).getInt("seq"));
        assertEquals("One Piece",pager.items.getJSONObject(0).getString("name"));assertEquals("anime",pager.items.getJSONObject(0).getString("group"));
        assertEquals("verified",pager.items.getJSONObject(0).getString("poster_url"));
        assertEquals("different",pager.items.getJSONObject(1).getString("poster_url"));
        assertEquals(36,pager.take());assertTrue(pager.append(36,new JSONArray().put(new JSONObject().put("kind","series").put("seq",3)),72));assertEquals(0,pager.cursorForPosition(1));assertEquals(36,pager.cursorForPosition(2));
    }
    @Test public void resumeDedupRequiresRawOrServerProvenWorkIdentity()throws Exception{
        String key=String.format("%064d",1);
        JSONObject a=new JSONObject().put("kind","movie").put("seq",1).put("name","A Queda 2");
        JSONObject b=new JSONObject().put("kind","movie").put("seq",2).put("name","A Queda 2");
        JSONObject duplicate=new JSONObject(a.toString()).put("_position",50);
        JSONArray noProof=NativeVodGroups.distinctResume(new JSONArray().put(duplicate).put(a).put(b));
        assertEquals(2,noProof.length());assertEquals(50,noProof.getJSONObject(0).getInt("_position"));
        JSONObject proof=NativeVodGroups.confirm(new JSONObject().put("vod_groups",true).put("items",new JSONArray().put(new JSONObject(a.toString()).put("work_key",key)).put(new JSONObject(b.toString()).put("work_key",key))));
        JSONArray rows=proof.getJSONArray("items");
        assertEquals(1,NativeVodGroups.distinctResume(rows).length());
        assertEquals(1,NativeVodGroups.distinctResume(new JSONArray().put(a).put(rows.getJSONObject(0)).put(rows.getJSONObject(1))).length());
        JSONObject ep1=new JSONObject().put("kind","episode").put("seq",3).put("work_key",key).put("episode_key",String.format("%064d",2));
        JSONObject ep2=new JSONObject().put("kind","episode").put("seq",4).put("work_key",key).put("episode_key",String.format("%064d",3));
        JSONArray episodes=NativeVodGroups.confirm(new JSONObject().put("vod_groups",true).put("items",new JSONArray().put(ep1).put(ep2))).getJSONArray("items");
        assertEquals(2,NativeVodGroups.distinctResume(episodes).length());
    }
}
