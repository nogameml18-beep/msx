package online.whovision.tv.nativeapp;
import org.junit.Test;
import static org.junit.Assert.*;
public class NativeLivePresentationTest {
 @Test public void scopedTransferNeverChangesSourceOrEngine(){
    assertTrue(NativeLivePresentation.sameScope(true,"principal","principal","m:12","m:12"));
    assertFalse(NativeLivePresentation.sameScope(false,"principal","principal","m:12","m:12"));
    assertFalse(NativeLivePresentation.sameScope(true,"principal","kids","m:12","m:12"));
    assertFalse(NativeLivePresentation.sameScope(true,"principal","principal","m:12","m:13"));
    assertFalse(NativeLivePresentation.sameScope(true,"principal","principal","",""));
    assertTrue(NativeLivePresentation.acceptsHandoff("exo","vlc|ts"));
    assertTrue(NativeLivePresentation.acceptsHandoff("auto","exo|m3u8"));
    assertFalse(NativeLivePresentation.acceptsHandoff("auto","vlc|ts"));
    assertFalse(NativeLivePresentation.acceptsHandoff("web",""));
 }
 @Test public void actualAspectAndPipNeverStretch(){
    assertTrue(NativeLivePresentation.autoCover(1920,1080,1f,1280,720));
    assertFalse(NativeLivePresentation.autoCover(640,480,1f,1280,720));
    assertFalse(NativeLivePresentation.autoCover(1080,1920,1f,1280,720));
    assertFalse(NativeLivePresentation.autoCover(0,1080,1f,1280,720));
    assertFalse(NativeLivePresentation.autoCover(1920,1080,Float.NaN,1280,720));
    assertTrue(NativeLivePresentation.autoCover(720,576,64f/45f,1280,720));
    assertFalse(NativeLivePresentation.cover("auto",true,1920,1080,1f,1280,720));
    assertFalse(NativeLivePresentation.cover("cover",true,1920,1080,1f,1280,720));
    assertTrue(NativeLivePresentation.cover("cover",false,640,480,1f,1280,720));
    assertEquals(1.2f,NativeLivePresentation.scale("manual",120,false),.001f);
    assertEquals(1f,NativeLivePresentation.scale("manual",150,true),.001f);
    assertEquals(1f,NativeLivePresentation.scale("auto",150,false),.001f);
 }
 @Test public void preferencesAndTargetsRemainSafe(){
    assertEquals("auto",NativeLivePresentation.aspectMode("",false,100));assertEquals("cover",NativeLivePresentation.aspectMode("",true,100));
    assertEquals("manual",NativeLivePresentation.aspectMode("",false,130));assertEquals("contain",NativeLivePresentation.aspectMode("contain",true,150));
    assertTrue(NativeLivePresentation.circleDp(false)>=48);assertTrue(NativeLivePresentation.circleDp(true)>=48);
    assertTrue(NativeLivePresentation.cellDp(false)>NativeLivePresentation.circleDp(false));
 }
 @Test public void releaseNotifiesOnlyTheExactCurrentOwnerOnce() throws Exception {
    NativeApi api=new NativeApi((path,body,bearer)->{throw new AssertionError("no network");});
    NativeApi.Session session=new NativeApi.Session("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",NativeApi.json("status","active","catalog_v3",true,"revision","fixture","catalog_mode","m3u","code","0123456789","expires",1900000000L));
    org.json.JSONArray rows=new org.json.JSONArray().put(NativeApi.json("kind","live","seq",1));
    NativeLiveSession.install(api,session,rows,0,"principal");
    NativeLiveSession.Holder old=NativeLiveSession.get();old.activePlayer=true;
    int[] calls={0};old.onReleased=()->calls[0]++;
    NativeLiveSession.install(api,session,rows,0,"principal");
    NativeLiveSession.Holder next=NativeLiveSession.get();next.activePlayer=true;
    next.onReleased=()->{assertFalse(NativeLiveSession.presentationActive());calls[0]++;};
    try{
        NativeLiveSession.clear(old);assertTrue(NativeLiveSession.presentationActive());assertEquals(0,calls[0]);
        NativeLiveSession.clear(next);NativeLiveSession.clear(next);assertEquals(1,calls[0]);
    }finally{NativeLiveSession.clear(next);}
 }
}
