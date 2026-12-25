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
 @Test public void coldGridKeepsThreePagesAheadButDoesNotHydrate330kItems(){
  NativeVodPager p=new NativeVodPager(window(0),36);int calls=0;
  while(p.shouldPrefetch(0,12)){int cursor=p.take();assertTrue(cursor>0);assertFalse(p.shouldPrefetch(0,12));assertTrue(p.append(cursor,window(cursor),cursor+36));calls++;}
  assertEquals(3,calls);assertEquals(144,p.items.length());
  assertFalse(p.shouldPrefetch(0,12));assertTrue(p.shouldPrefetch(36,12));
  int cursor=p.take();p.fail(cursor);assertTrue(p.shouldPrefetch(36,12));
 }
 @Test public void prewarmOnlyWhenViewportChangesOrPageAppends(){
  NativeVodPager p=new NativeVodPager(window(0),36);
  assertFalse(p.shouldWarm(0,0));assertTrue(p.shouldWarm(0,12));assertFalse(p.shouldWarm(1,12));
  assertTrue(p.shouldWarm(6,12));assertFalse(p.shouldWarm(6,12));
  assertTrue(p.append(p.take(),window(36),72));assertTrue(p.shouldWarm(6,12));
 }
 private static JSONArray window(int start){JSONArray a=new JSONArray();for(int n=start;n<start+36;n++)a.put(NativeApi.json("seq",n));return a;}
}
