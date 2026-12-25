package online.whovision.tv.nativeapp;
import org.json.*;
import org.junit.Test;
import static org.junit.Assert.*;
public class NativeSearchStateTest {
    private JSONObject row(String kind,int id,String title)throws Exception{return new JSONObject().put("kind",kind).put("seq",id).put("name",title);}
    private JSONObject page(JSONArray rows,Object next,int total)throws Exception{return new JSONObject().put("items",rows).put("next",next==null?JSONObject.NULL:next).put("total",total);}
    @Test public void obsoleteQueryCannotReplaceCurrentResults()throws Exception{
        NativeSearchState s=new NativeSearchState();long old=s.start("Doc"),current=s.start("Doctor Who");
        assertFalse(s.accept(old,1,null,page(new JSONArray().put(row("movie",1,"Doctor")),null,1)));
        assertTrue(s.accept(current,2,null,page(new JSONArray().put(row("series",2,"Doctor Who")),null,1)));
        assertEquals("1",s.count(2));assertEquals("…",s.count(1));assertEquals(1,s.rows(2).length());
    }
    @Test public void liveCountsUniqueStationsAndDoesNotInventAnExactTotal()throws Exception{
        NativeSearchState s=new NativeSearchState();long mark=s.start("Canal");
        assertTrue(s.accept(mark,0,null,page(new JSONArray().put(row("live",1,"Canal HD")).put(row("live",2,"Canal FHD")),2,-1)));
        assertEquals("1+",s.count(0));assertEquals(1,s.rows(0).length());
        assertTrue(s.accept(mark,0,2,page(new JSONArray().put(row("live",3,"Outro canal")),null,-1)));
        assertEquals("2",s.count(0));assertEquals(2,s.rows(0).length());
    }
    @Test public void onlyExactReferencesDeduplicateVodAndCursorCannotLoop()throws Exception{
        NativeSearchState s=new NativeSearchState();long mark=s.start("Filme");
        JSONArray a=new JSONArray().put(row("movie",1,"Filme")).put(row("movie",2,"Filme"));
        assertTrue(s.accept(mark,1,null,page(a,2,12)));assertEquals("12",s.count(1));
        assertTrue(s.accept(mark,1,2,page(new JSONArray().put(row("movie",2,"Filme")),2,12)));
        assertEquals(2,s.rows(1).length());assertNull(s.next(1));
    }
    @Test public void recentHistoryIsBoundedAndCaseInsensitive()throws Exception{
        JSONArray r=new JSONArray().put("doctor WHO").put("Cinema");
        r=NativeSearchState.remember(r,"Doctor Who");assertEquals(2,r.length());assertEquals("Doctor Who",r.getString(0));
        for(int i=0;i<12;i++)r=NativeSearchState.remember(r,"Busca "+i);
        assertEquals(8,r.length());assertEquals("Busca 11",r.getString(0));
    }
}