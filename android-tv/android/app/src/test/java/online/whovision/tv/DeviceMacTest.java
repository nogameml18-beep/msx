package online.whovision.tv;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertTrue;
import org.junit.Test;

public class DeviceMacTest {
    @Test
    public void deterministicUppercaseMacAndDistinctExampleDevices() {
        String first = DeviceMac.fromAndroidId("0123456789abcdef");
        assertEquals("B6:FA:51:7B:7F:8B", first);
        assertEquals(first, DeviceMac.fromAndroidId("0123456789abcdef"));
        assertEquals("5A:E4:FF:68:97:14", DeviceMac.fromAndroidId("0123456789abcdee"));
        assertNotEquals(first, DeviceMac.fromAndroidId("0123456789abcdee"));
        assertTrue(first.matches("(?:[0-9A-F]{2}:){5}[0-9A-F]{2}"));
        assertEquals(2, Integer.parseInt(first.substring(0, 2), 16) & 3);
        // This digest originally has its multicast bit set.
        assertEquals(2, Integer.parseInt(DeviceMac.fromAndroidId("0123456789abcdee")
            .substring(0, 2), 16) & 3);
    }

    @Test
    public void missingPlatformIdentityDoesNotProduceASharedMac() {
        assertEquals("", DeviceMac.fromAndroidId(null));
        assertEquals("", DeviceMac.fromAndroidId(" "));
    }
}
