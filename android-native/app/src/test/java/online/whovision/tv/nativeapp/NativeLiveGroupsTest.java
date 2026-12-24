package online.whovision.tv.nativeapp;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;

public final class NativeLiveGroupsTest {
    private JSONObject row(int id,String name,String category){
        return NativeApi.json("kind","live","seq",id,"name",name,"category",category);
    }
    @Test public void combinesQualityAcrossCursorPagesWithoutLosingOriginalRefs(){
        NativeLiveGroups groups=new NativeLiveGroups();
        JSONObject a=row(11,"PREMIERE CLUBES UHD","PREMIERE");
        JSONObject b=row(12,"PREMIERE CLUBES","PREMIERE");
        groups.add(new JSONArray().put(a));
        groups.add(new JSONArray().put(b).put(row(13,"PREMIERE 2 FHD","PREMIERE")).put(row(14,"PREMIERE 2 HD","PREMIERE")).put(b));
        assertEquals(2,groups.items.length());
        JSONObject group=groups.items.optJSONObject(0);
        assertEquals("PREMIERE CLUBES",NativeLiveGroups.name(group));
        assertEquals(2,NativeLiveGroups.variants(group).length());
        assertEquals(11,NativeLiveGroups.source(group).optInt("seq"));
        assertEquals(12,NativeLiveGroups.variants(group).optJSONObject(1).optInt("seq"));
        assertEquals("4K / UHD",NativeLiveGroups.quality(a));
        assertEquals("Original",NativeLiveGroups.quality(b));
        assertEquals("PREMIERE 2",NativeLiveGroups.name(groups.items.optJSONObject(1)));
    }
    @Test public void doesNotMergeDifferentRegionsOrChannelNumbers(){
        NativeLiveGroups groups=new NativeLiveGroups();
        groups.add(new JSONArray().put(row(1,"GLOBO ALAGOAS HD","GLOBOS")).put(row(2,"GLOBO BAHIA HD","GLOBOS")).put(row(3,"PREMIERE 2 HD","PREMIERE")).put(row(4,"PREMIERE 3 HD","PREMIERE")));
        assertEquals(4,groups.items.length());
        assertEquals("GLOBO ALAGOAS",NativeLiveGroups.name(groups.items.optJSONObject(0)));
    }
    @Test public void handlesBracketedAndNumericQuality(){
        assertEquals("CANAL 12",NativeLiveGroups.name(row(1,"CANAL 12 [1080p]","A")));
        assertEquals("Full HD",NativeLiveGroups.quality(row(1,"CANAL 12 [1080p]","A")));
        assertEquals("CANAL 12",NativeLiveGroups.name(row(1,"CANAL 12 (HD)","A")));
    }
}
