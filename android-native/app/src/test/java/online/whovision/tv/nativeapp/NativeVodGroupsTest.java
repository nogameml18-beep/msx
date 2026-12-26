package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;

public class NativeVodGroupsTest {
    static final String WORK="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    static final String OTHER="bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    static final String EP="cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc";
    JSONObject item(String kind,int seq,String work) throws Exception {
        return new JSONObject().put("kind",kind).put("seq",seq).put("name","Identical title").put("work_key",work);
    }
    JSONObject payload(JSONObject... rows)throws Exception{
        JSONArray items=new JSONArray();for(JSONObject row:rows)items.put(row);
        return NativeVodGroups.confirm(new JSONObject().put("vod_groups",true).put("items",items));
    }
    @Test public void supportFlagAndExactIdentityPreventTitleGuessing()throws Exception{
        JSONObject a=item("movie",101,WORK),b=item("movie",102,WORK),different=item("movie",103,OTHER);
        JSONObject response=payload(a,b,different);
        assertTrue(NativeVodGroups.supported(response));
        assertEquals(NativeVodGroups.presentationIdentity(a),NativeVodGroups.presentationIdentity(b));
        assertNotEquals(NativeVodGroups.rawIdentity(a),NativeVodGroups.rawIdentity(b));
        assertNotEquals(NativeVodGroups.presentationIdentity(a),NativeVodGroups.presentationIdentity(different));
        assertEquals(2,NativeVodGroups.distinctGroups(response.getJSONArray("items")).length());
        JSONObject legacy=NativeVodGroups.confirm(new JSONObject().put("items",new JSONArray().put(a).put(b)));
        assertFalse(NativeVodGroups.grouped(a));
        assertEquals(2,NativeVodGroups.distinctGroups(legacy.getJSONArray("items")).length());
        assertNotEquals(NativeVodGroups.presentationIdentity(a),NativeVodGroups.presentationIdentity(b));
        assertFalse(a.has("work_key"));
    }
    @Test public void episodesStaySeparateAndBindSeriesWorkOnlyWhenVerified()throws Exception{
        JSONObject a=item("episode",11,WORK).put("episode_key",EP),variant=item("episode",12,WORK).put("episode_key",EP),
            episode2=item("episode",13,WORK).put("episode_key",OTHER),series=item("series",1,WORK),film=item("movie",1,WORK);
        payload(a,variant,episode2,series,film);
        assertTrue(NativeVodGroups.sameWork(a,series));
        assertFalse(NativeVodGroups.sameWork(a,film));
        assertEquals(NativeVodGroups.presentationIdentity(a),NativeVodGroups.presentationIdentity(variant));
        assertNotEquals(NativeVodGroups.presentationIdentity(a),NativeVodGroups.presentationIdentity(episode2));
        assertNotEquals(NativeVodGroups.rawIdentity(a),NativeVodGroups.rawIdentity(variant));
        JSONObject raw=new JSONObject().put("kind","episode").put("seq",12);
        NativeVodGroups.copyVerifiedFields(a,raw);
        assertFalse(NativeVodGroups.grouped(raw));
        NativeVodGroups.copyVerifiedFields(variant,raw);
        assertTrue(NativeVodGroups.grouped(raw));
    }
    @Test public void labelsAndCountsNeverInventQualityOrAudio()throws Exception{
        JSONObject row=item("movie",10,WORK).put("variants_count",3).put("variant_quality","Full HD").put("variant_audio","dublado").put("variant_subtitles","legendado");
        JSONObject invalid=item("movie",11,"forged").put("variants_count",50).put("variant_quality","8K");
        payload(row,invalid);
        assertEquals("Full HD · Dublado · Legendado · 3 versões",NativeVodGroups.variantLabel(row));
        assertEquals("",NativeVodGroups.variantLabel(invalid));assertEquals(0,NativeVodGroups.variants(invalid));
    }
    @Test public void rawXtreamLocatorsIncludeCategoryAndSeriesId()throws Exception{
        JSONObject first=new JSONObject().put("kind","episode").put("id","123").put("category","9").put("series_id","7");
        JSONObject second=new JSONObject(first.toString()).put("category","8");
        JSONObject otherSeries=new JSONObject(first.toString()).put("series_id","6");
        assertNotEquals(NativeVodGroups.rawIdentity(first),NativeVodGroups.rawIdentity(second));
        assertNotEquals(NativeVodGroups.rawIdentity(first),NativeVodGroups.rawIdentity(otherSeries));
    }
    @Test public void confirmedPlayerVariantRetainsDisplayGroupWithoutChangingRawReference()throws Exception{
        JSONObject original=item("episode",11,WORK).put("episode_key",EP);
        payload(original);
        JSONObject actual=item("episode",12,WORK).put("episode_key",EP);
        JSONObject reportRef=new JSONObject().put("kind","episode").put("seq",12);
        NativeVodGroups.keepPlaybackGroup(original,actual,reportRef);
        assertTrue(NativeVodGroups.grouped(reportRef));
        assertEquals("12",reportRef.optString("seq"));
        assertEquals(NativeVodGroups.presentationIdentity(original),NativeVodGroups.presentationIdentity(reportRef));
        JSONObject conflict=item("episode",13,WORK).put("episode_key",OTHER);
        JSONObject rejected=new JSONObject().put("kind","episode").put("seq",13);
        NativeVodGroups.keepPlaybackGroup(original,conflict,rejected);
        assertFalse(NativeVodGroups.grouped(rejected));
    }
    @Test public void cursorCountsAndLegacyRowsRemainAuthoritative()throws Exception{
        JSONObject a=item("movie",101,WORK),b=item("movie",102,WORK),different=item("movie",103,OTHER);
        JSONObject page=payload(a,b,different).put("total",804).put("next",36);
        NativeVodPager pager=new NativeVodPager(page.getJSONArray("items"),page.get("next"),true);
        assertEquals(2,pager.items.length());assertEquals(804,page.getInt("total"));assertEquals(36,pager.take());
        JSONObject next=payload(item("movie",104,WORK),item("movie",105,OTHER)).put("next",72);
        assertTrue(pager.sameContract(next));assertTrue(pager.append(36,next.getJSONArray("items"),72));assertEquals(2,pager.items.length());
        assertFalse(pager.sameContract(new JSONObject()));assertEquals(72,pager.take());pager.stop(72);assertFalse(pager.more());
        // Once the new grouped index is ready a first-page repaint must restore the cursor.
        assertFalse(pager.sameContract(next));
    }
}
