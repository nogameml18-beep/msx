package online.whovision.tv;

import static org.junit.Assert.*;
import org.junit.Test;

public class PlayerPresentationPolicyTest {
    @Test public void waitsForBothConfigurationAndLandscapeBoundsInPhoneFullscreen() {
        assertFalse(PlayerPresentationPolicy.canReveal(false, false, false, 720, 360));
        assertFalse(PlayerPresentationPolicy.canReveal(false, false, true, 360, 720));
        assertTrue(PlayerPresentationPolicy.canReveal(false, false, true, 720, 360));
        assertFalse(PlayerPresentationPolicy.canReveal(false, false, true, 0, 0));
    }

    @Test public void pipAndResizableWindowsDoNotWaitForImpossibleOrientation() {
        assertTrue(PlayerPresentationPolicy.canReveal(false, true, false, 200, 240));
        assertTrue(PlayerPresentationPolicy.canReveal(true, false, false, 480, 600));
    }

    @Test public void retainedFrameSuppressesOnlyTheBlockingSpinner() {
        assertTrue(PlayerPresentationPolicy.showSpinner(true, false));
        assertFalse(PlayerPresentationPolicy.showSpinner(true, true));
        assertFalse(PlayerPresentationPolicy.showSpinner(false, false));
    }

    @Test public void modalUsesSafeWidthOnMobileAndTv() {
        assertEquals(740, PlayerPresentationPolicy.safeSpan(800, 40, 20));
        assertEquals(360, PlayerPresentationPolicy.safeSpan(360, 0, 0));
        assertEquals(1920, PlayerPresentationPolicy.safeSpan(1920, 0, 0));
        assertEquals(0, PlayerPresentationPolicy.safeSpan(80, 50, 50));
    }
}
