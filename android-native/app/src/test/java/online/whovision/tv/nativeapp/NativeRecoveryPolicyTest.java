package online.whovision.tv.nativeapp;
import org.junit.Test;
import static org.junit.Assert.*;

public class NativeRecoveryPolicyTest {
 @Test public void preferMedia3ThenRealAlternativesWithoutChangingQuality(){
   NativeRecoveryPolicy p=new NativeRecoveryPolicy(true,true,true,true,"auto","auto","ts");
   assertEquals("exo",p.current().engine);assertEquals("auto",p.current().format);
   assertEquals("m3u8",p.failure(NativeRecoveryPolicy.Fault.DECODE,0).format);
   NativeRecoveryPolicy.Candidate next=p.failure(NativeRecoveryPolicy.Fault.DECODE,0);
   assertEquals("vlc",next.engine);assertEquals("auto",next.format);
   assertEquals("web",p.failure(NativeRecoveryPolicy.Fault.DECODE,0).engine);
   assertNull(p.failure(NativeRecoveryPolicy.Fault.DECODE,0));
 }
 @Test public void m3uNeverInventsAnAlternateUrlAndVodNeverUsesWeb(){
   NativeRecoveryPolicy p=new NativeRecoveryPolicy(true,false,true,true,"exo","m3u8","ts");
   assertEquals("auto",p.current().format);assertEquals("vlc",p.failure(NativeRecoveryPolicy.Fault.DECODE,0).engine);
   assertEquals("auto",p.current().format);
   NativeRecoveryPolicy v=new NativeRecoveryPolicy(false,true,true,true,"web","m3u8","");
   assertEquals("exo",v.current().engine);assertEquals("auto",v.current().format);
   assertEquals("vlc",v.failure(NativeRecoveryPolicy.Fault.DECODE,0).engine);assertNull(v.failure(NativeRecoveryPolicy.Fault.DECODE,0));
 }
 @Test public void rateLimitAndRevocationNeverTriggerAnotherEngineOrFormat(){
   for(int status:new int[]{401,403,406,429}){NativeRecoveryPolicy p=new NativeRecoveryPolicy(true,true,true,true,"auto","auto","ts");assertNull(p.failure(NativeRecoveryPolicy.Fault.NETWORK,status));}
 }
 @Test public void oneSameSourceReconnectOnNetworkFailureThenFallback(){
   NativeRecoveryPolicy p=new NativeRecoveryPolicy(true,true,false,false,"exo","ts","ts");
   assertEquals("ts",p.failure(NativeRecoveryPolicy.Fault.NETWORK,503).format);
   assertEquals("m3u8",p.failure(NativeRecoveryPolicy.Fault.NETWORK,503).format);
   assertNull(p.failure(NativeRecoveryPolicy.Fault.NETWORK,503));
 }
 @Test public void automaticBufferUsesRealMeasurements(){
   assertEquals("normal",NativeRecoveryPolicy.suggestBuffer(-1,0,-1));
   assertEquals("fast",NativeRecoveryPolicy.suggestBuffer(20000000,0,1500));
   assertEquals("stable",NativeRecoveryPolicy.suggestBuffer(20000000,2,1000));
 }
 @Test public void secureVlcFallbackUsesTsOnlyWhenProviderOffersIt(){
    NativeRecoveryPolicy x=new NativeRecoveryPolicy(true,true,true,true,"exo","m3u8","m3u8");
    assertEquals("ts",x.failure(NativeRecoveryPolicy.Fault.DECODE,0).format);
    NativeRecoveryPolicy.Candidate v=x.failure(NativeRecoveryPolicy.Fault.DECODE,0);
    assertEquals("vlc",v.engine);assertEquals("ts",v.format);
    NativeRecoveryPolicy m=new NativeRecoveryPolicy(true,false,true,true,"auto","auto","m3u8");
    assertEquals("web",m.failure(NativeRecoveryPolicy.Fault.DECODE,0).engine);
 }
 @Test public void vodHttpRetryUsesOnlyOneFreshGrantForTransientOrGoneSource(){
    for(int status:new int[]{404,410,408,500,502,503,504}){
        assertTrue("retryable "+status,NativeRecoveryPolicy.retryVodHttp(status,false));
        assertFalse("bounded "+status,NativeRecoveryPolicy.retryVodHttp(status,true));
    }
    for(int status:new int[]{0,400,401,403,406,409,415,422,429}){
        assertFalse("never retry "+status,NativeRecoveryPolicy.retryVodHttp(status,false));
        if(status>0)assertTrue(NativeRecoveryPolicy.vodHttpMessage(status).startsWith("HTTP "+status));
    }
    assertEquals(90000L,NativeRecoveryPolicy.vodRetryDelayMs("90"));
    assertEquals(30000L,NativeRecoveryPolicy.vodRetryDelayMs(null));
    assertEquals(30000L,NativeRecoveryPolicy.vodRetryDelayMs("invalid"));
    assertEquals(30000L,NativeRecoveryPolicy.vodRetryDelayMs("-12"));
    java.text.SimpleDateFormat fmt=new java.text.SimpleDateFormat("EEE, dd MMM yyyy HH:mm:ss zzz",java.util.Locale.US);
    fmt.setTimeZone(java.util.TimeZone.getTimeZone("GMT"));
    String future=fmt.format(new java.util.Date(System.currentTimeMillis()+120000L));
    assertTrue(NativeRecoveryPolicy.vodRetryDelayMs(future)>110000L);
 }
 @Test public void liveEndedAndActualHttpAreNotMisrepresented(){
    assertTrue(NativeRecoveryPolicy.liveFailureText(0,"SOURCE_ENDED").contains("encerrada"));
    assertTrue(NativeRecoveryPolicy.liveFailureText(0,"WATCHDOG").contains("tempo limite"));
    assertTrue(NativeRecoveryPolicy.liveFailureText(503,"GRANT_FAILED").startsWith("HTTP 503"));
    assertTrue(NativeRecoveryPolicy.liveFailureText(429,"RATE_LIMITED").startsWith("HTTP 429"));
    assertFalse(NativeRecoveryPolicy.liveFailureText(0,"https://fixture.invalid/secret").contains("secret"));
 }
 @Test public void vodRetryAfterAndAlternativeDoNotBypassAccessDenial(){
    assertTrue(NativeRecoveryPolicy.retryVodHttp(502,false,0));
    assertFalse(NativeRecoveryPolicy.retryVodHttp(502,false,30000));
    assertFalse(NativeRecoveryPolicy.retryVodHttp(429,false,0));
    assertTrue(NativeRecoveryPolicy.chooseVodAlternative(502));
    for(int denied:new int[]{401,403,406,409,429})assertFalse(NativeRecoveryPolicy.chooseVodAlternative(denied));
 }
}
