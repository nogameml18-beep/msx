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
        assertEquals("UHD",NativeLiveGroups.quality(a));
        assertEquals("Sem rótulo",NativeLiveGroups.quality(b));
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
        assertEquals("1080P",NativeLiveGroups.quality(row(1,"CANAL 12 [1080p]","A")));
        assertEquals("CANAL 12",NativeLiveGroups.name(row(1,"CANAL 12 (HD)","A")));
    }
    @Test public void labelsRemainDistinctAndEditorialNumbersArePreserved(){
        NativeLiveGroups all=new NativeLiveGroups();JSONArray rows=new JSONArray();String[] tags={"4K","UHD","FHD","HD","HD1","HD2","HD265","FHD H265"};
        for(int i=0;i<tags.length;i++)rows.put(row(i+1,"PREMIERE 2 "+tags[i],"PREMIERE"));
        all.add(rows);assertEquals(1,all.items.length());assertEquals(8,NativeLiveGroups.variants(all.items.optJSONObject(0)).length());assertEquals("PREMIERE 2",NativeLiveGroups.name(all.items.optJSONObject(0)));
        assertEquals("HD265",NativeLiveGroups.quality(rows.optJSONObject(6)));assertEquals("FHD · H265",NativeLiveGroups.quality(rows.optJSONObject(7)));
        assertEquals("PREMIERE 3",NativeLiveGroups.name(row(9,"PREMIERE 3 UHD","PREMIERE")));
    }
    @Test public void qualityDeclarationNeverUsesRawChannelNameAndExplicitStationsCannotMerge(){
        JSONObject a=NativeApi.json("kind","live","seq",1,"name","PREMIERE 2 FHD H264","station_key","PREMIERE 2 CLUBES");
        JSONObject b=NativeApi.json("kind","live","seq",2,"name","PREMIERE 2 FHD","station_key","PREMIERE 2");
        JSONObject c=NativeApi.json("kind","live","seq",3,"name","PREMIERE 2","category_name","PREMIERE CLUBES AO VIVO");
        assertFalse(NativeLiveGroups.sameStation(a,b));assertTrue(NativeLiveGroups.sameStation(a,c));
        assertEquals("FHD · H264 · lista",NativeLiveGroups.choiceLabel(a));
        assertEquals("Fonte · resolução não informada",NativeLiveGroups.choiceLabel(c));
    }
    @Test public void exactIndexedCountDoesNotDependOnRowsAlreadyLoaded(){
        JSONObject indexed=NativeApi.json("live_index",true,"count",1294,"source_count",2500,"next",36,"items",new JSONArray().put(row(1,"Canal HD","A")));
        assertEquals(1294,NativeLiveGroups.indexedCount(indexed));
        assertEquals(1294,NativeLiveGroups.displayCount(NativeLiveGroups.indexedCount(indexed),1,false));
        assertEquals(-1,NativeLiveGroups.indexedCount(NativeApi.json("count",36)));
        assertEquals(-1,NativeLiveGroups.displayCount(-1,36,false));
        assertEquals(1294,NativeLiveGroups.displayCount(-1,1294,true));
    }
}
