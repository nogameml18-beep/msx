package online.whovision.tv.nativeapp;
import org.json.JSONArray;
import org.junit.Test;
import static org.junit.Assert.*;
public class NativeVodPagerTest {
 @Test public void appendsEveryCursorWithoutDroppingDistinctRowsOrLooping(){
  NativeVodPager p=new NativeVodPager(new JSONArray().put(NativeApi.json("seq",1)),1);
  assertEquals(1,p.take());assertEquals(-1,p.take());
  assertTrue(p.append(1,new JSONArray().put(NativeApi.json("seq",2)).put(NativeApi.json("seq",3)),3));
  assertEquals(3,p.items.length());assertEquals(3,p.take());p.fail(3);assertEquals(3,p.take());
  assertTrue(p.append(3,new JSONArray().put(NativeApi.json("seq",4)),3));assertFalse(p.more());assertEquals(-1,p.take());assertEquals(4,p.items.length());
 }
}
