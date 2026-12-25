package online.whovision.tv.nativeapp;

import org.junit.Test;
import static org.junit.Assert.*;

/** Fullscreen player layout policy: stable loading, PiP aspect, zap cache. */
public class NativePlayerLayoutTest {

    @Test public void shortLiveRebufferNeverFlashesLoading() {
        // Buffering just started / brief HLS rebuffer: badge stays AO VIVO.
        assertFalse(NativeParity.loadingVisible(true, 0, false, 0));
        assertFalse(NativeParity.loadingVisible(true, 699, false, 0));
        assertTrue(NativeParity.loadingVisible(true, 700, false, 0));
        assertFalse(NativeParity.loadingVisible(false, 5000, false, 0));
    }

    @Test public void loadingChipHasMinimumDisplayTime() {
        // Once shown it stays at least 900ms, then hides when ready.
        assertTrue(NativeParity.loadingVisible(false, 0, true, 100));
        assertTrue(NativeParity.loadingVisible(true, 2000, true, 5000));
        assertFalse(NativeParity.loadingVisible(false, 0, true, 900));
        assertFalse(NativeParity.loadingVisible(false, 0, true, 5000));
    }

    @Test public void pipAspectUsesRealVideoClampedToAndroidRange() {
        assertEquals(16.0 / 9.0, NativeParity.pipAspect(1920, 1080), 0.001);
        assertEquals(16.0 / 9.0, NativeParity.pipAspect(0, 0), 0.001);
        assertEquals(2.39, NativeParity.pipAspect(3840, 800), 0.001);
        assertEquals(0.42, NativeParity.pipAspect(480, 1920), 0.001);
        assertEquals(4.0 / 3.0, NativeParity.pipAspect(1440, 1080), 0.001);
    }

    @Test public void authorizedUrlReuseOnlyWhileFresh() {
        assertTrue(NativeParity.authorizedFresh(1000, 1000, 90000));
        assertTrue(NativeParity.authorizedFresh(1000, 90999, 90000));
        assertFalse(NativeParity.authorizedFresh(1000, 91000, 90000));
        assertFalse(NativeParity.authorizedFresh(0, 1000, 90000));
        assertFalse(NativeParity.authorizedFresh(2000, 1000, 90000));
    }

    @Test public void zapCoalescingBaseWrapsFromPendingTarget() {
        // Rapid Canal+ presses advance from the pending target, wrapping.
        int pending = NativeParity.zap(2, 3, 1);
        assertEquals(0, pending);
        assertEquals(1, NativeParity.zap(pending, 3, 1));
        assertEquals(2, NativeParity.zap(0, 3, -1));
    }
}
