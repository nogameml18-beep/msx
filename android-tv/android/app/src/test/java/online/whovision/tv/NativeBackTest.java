package online.whovision.tv;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import org.junit.Test;

public class NativeBackTest {
    @Test
    public void onlyTheExplicitJsonStringCanCloseTheActivity() {
        assertTrue(NativeBack.isExit("\"exit\""));
        for (String invalid : new String[] { null, "null", "exit", "\"handled\"", "\"EXIT\"", "true", "{\"exit\":true}" }) {
            assertFalse(NativeBack.isExit(invalid));
        }
    }

    @Test
    public void televisionModeIsIndependentOfViewport() {
        assertEquals("android_tv", NativeBack.platform(true));
        assertEquals("android_mobile", NativeBack.platform(false));
    }
}
