package online.whovision.tv;

import org.junit.Test;
import static org.junit.Assert.*;

public final class PlayerOverlayPolicyTest {
    @Test public void onlyRecentlyInteractedPlayingChromeCanAutoHide() {
        assertEquals(3500, PlayerOverlayPolicy.CHROME_TIMEOUT_MS);
        assertEquals(200, PlayerOverlayPolicy.CHROME_FADE_MS);
        assertEquals(3000, PlayerOverlayPolicy.UNLOCK_TIMEOUT_MS);
        assertTrue(PlayerOverlayPolicy.canHide(true, false, false, false));
        assertFalse(PlayerOverlayPolicy.canHide(false, false, false, false));
        assertFalse(PlayerOverlayPolicy.canHide(true, true, false, false));
        assertFalse(PlayerOverlayPolicy.canHide(true, false, true, false));
        assertFalse(PlayerOverlayPolicy.canHide(true, false, false, true));
    }

    @Test public void doubleTapUsesEitherHalfOnlyForSeekableUnlockedVod() {
        assertEquals(-1, PlayerOverlayPolicy.doubleTapDirection(0, 2400, false, false, true));
        assertEquals(-1, PlayerOverlayPolicy.doubleTapDirection(1199, 2400, false, false, true));
        assertEquals(1, PlayerOverlayPolicy.doubleTapDirection(1200, 2400, false, false, true));
        assertEquals(1, PlayerOverlayPolicy.doubleTapDirection(2399, 2400, false, false, true));
        assertEquals(0, PlayerOverlayPolicy.doubleTapDirection(0, 0, false, false, true));
        assertEquals(0, PlayerOverlayPolicy.doubleTapDirection(1200, 2400, true, false, true));
        assertEquals(0, PlayerOverlayPolicy.doubleTapDirection(1200, 2400, false, true, true));
        assertEquals(0, PlayerOverlayPolicy.doubleTapDirection(1200, 2400, false, false, false));
    }

    @Test public void overlayGeometryFitsLandscapeMobileAndFhdTelevision() {
        assertFits(2400, 1080, 3, 110, 0, 24, false); // 20:9, swipe inset + cutout
        assertFits(2340, 1080, 3, 0, 110, 24, false); // 19.5:9, rotated cutout
        assertFits(1920, 1080, 2, 0, 0, 0, true);
        assertFits(960, 432, 2, 0, 0, 24, false); // Compact logical viewport
    }

    private static void assertFits(int widthPx, int heightPx, int density, int leftPx, int rightPx,
                                   int bottomPx, boolean tv) {
        int h = (heightPx - bottomPx) / density;
        int w = (widthPx - leftPx - rightPx) / density;
        PlayerOverlayPolicy.Geometry g = PlayerOverlayPolicy.geometry(h, tv);
        assertTrue(g.playDp >= 48);
        assertTrue(g.sideDp >= 48);
        int center = g.center(h, false);
        assertTrue("Centered transport fits between the other rows",
                center - g.playDp / 2 >= g.headerDp
                    && center + g.playDp / 2 <= h - g.bottomDp);
        assertEquals(h / 2, g.center(h, true));
        assertTrue("Controls fit width", g.playDp + g.sideDp * 2 + 32 <= w);
    }

    @Test public void noUndefinedTimeOrOverflowInSeekCalculations() {
        assertEquals("", PlayerOverlayPolicy.clock(-1));
        assertEquals("0:00", PlayerOverlayPolicy.clock(0));
        assertEquals("1:02", PlayerOverlayPolicy.clock(62_000));
        assertEquals("2:03:04", PlayerOverlayPolicy.clock(7_384_000));
        assertEquals(500, PlayerOverlayPolicy.percent(100_000, 200_000));
        assertEquals(1000, PlayerOverlayPolicy.percent(Long.MAX_VALUE, 1));
        assertEquals(0, PlayerOverlayPolicy.percent(100, -1));
        assertEquals(200_000, PlayerOverlayPolicy.position(200_000, 1500));
    }
}
