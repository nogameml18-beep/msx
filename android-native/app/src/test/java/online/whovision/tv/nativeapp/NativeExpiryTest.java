package online.whovision.tv.nativeapp;
import java.util.TimeZone;
import org.junit.Test;
import static org.junit.Assert.*;
public final class NativeExpiryTest{
 @Test public void threeDayWindowAndUnknownValues(){long now=1730000000L;assertTrue(NativeExpiry.near(now+3*86400,now));assertFalse(NativeExpiry.near(now+3*86400+1,now));assertFalse(NativeExpiry.near(0,now));assertEquals(now+86400,NativeExpiry.earliest(now+2*86400,now+86400));assertEquals("Vencida",NativeExpiry.remaining(now-1,now));}
 @Test public void parseRealDatesOnly(){TimeZone z=TimeZone.getTimeZone("UTC");assertEquals(1730000000L,NativeExpiry.seconds("1730000000000",z));assertEquals(NativeExpiry.seconds("26/12/2026",z),NativeExpiry.seconds("2026-12-26",z));assertEquals(0,NativeExpiry.seconds("Não informada",z));}
}
