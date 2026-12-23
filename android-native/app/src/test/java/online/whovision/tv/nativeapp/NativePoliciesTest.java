package online.whovision.tv.nativeapp;

import org.junit.Test;

import static org.junit.Assert.*;

public class NativePoliciesTest {
    @Test public void firstGenerationFireOnly() {
        assertTrue(NativeDisplay.firstGenFire("Amazon","AFTM"));
        assertFalse(NativeDisplay.firstGenFire("Amazon","AFTMM"));
        assertFalse(NativeDisplay.firstGenFire("Google","AFTM"));
    }

    @Test public void responsiveColumnsAndFireDetectionStayBounded() {
        assertEquals(2, NativeDisplay.columns(260, false));
        assertEquals(3, NativeDisplay.columns(320, false));
        assertEquals(3, NativeDisplay.columns(390, false));
        assertEquals(4, NativeDisplay.columns(540, false));
        assertEquals(5, NativeDisplay.columns(768, false));
        assertEquals(6, NativeDisplay.columns(1280, true));
        assertEquals(7, NativeDisplay.columns(1920, true));
        assertEquals(3, NativeDisplay.columns(360, true));
        assertEquals(150, NativeDisplay.posterHeight(100));
        assertEquals(152, NativeDisplay.posterHeight(101));
        assertEquals(1, NativeDisplay.posterHeight(0));
        assertEquals(Integer.MAX_VALUE, NativeDisplay.posterHeight(Integer.MAX_VALUE));
        assertTrue(NativeDisplay.fire("Amazon", "AFTM"));
        assertTrue(NativeDisplay.fire(" amazon ", "aftss"));
        assertFalse(NativeDisplay.fire("Amazon", "KFTRWI"));
        assertFalse(NativeDisplay.fire("Google", "AFTM"));
        assertFalse(NativeDisplay.fire(null, null));
    }

    @Test public void rejectsInsecureAndAmbiguousPlaybackUrisIncludingNestedSegments() {
        assertTrue(NativeMediaPolicy.https("https://tv.whovision.online/api/media/abc.m3u8"));
        assertTrue(NativeMediaPolicy.https("https://authorized-provider.example:8443/movie.mp4?ticket=demo"));
        assertFalse(NativeMediaPolicy.https("http://authorized-provider.example/segment.ts"));
        assertFalse(NativeMediaPolicy.https("file:///sdcard/movie.mp4"));
        assertFalse(NativeMediaPolicy.https("content://com.other.package/movie"));
        assertFalse(NativeMediaPolicy.https("https://user:secret@authorized-provider.example/movie.mp4"));
        assertFalse(NativeMediaPolicy.https("https://authorized-provider.example/file#fragment"));
        assertFalse(NativeMediaPolicy.https("https:///movie.mp4"));
        assertFalse(NativeMediaPolicy.https("https://authorized-provider.example:99999/movie"));
        assertFalse(NativeMediaPolicy.https(null));
    }

    @Test public void resumesOnlyUsableVodAndPreservesActualFormatHint() {
        assertEquals(0L, NativeMediaPolicy.position(-20, 1000));
        assertEquals(500L, NativeMediaPolicy.position(500, 1000));
        assertEquals(1000L, NativeMediaPolicy.position(1200, 1000));
        assertTrue(NativeMediaPolicy.validProgress(false, true, 120000));
        assertFalse(NativeMediaPolicy.validProgress(true, true, 120000));
        assertFalse(NativeMediaPolicy.validProgress(false, false, 120000));
        assertFalse(NativeMediaPolicy.validProgress(false, true, -9223372036854775807L));
        assertEquals("application/x-mpegURL", NativeMediaPolicy.mime("application/vnd.apple.mpegurl"));
        assertEquals("video/mp2t", NativeMediaPolicy.mime("video/mp2t"));
        assertNull(NativeMediaPolicy.mime("text/html"));
        assertNull(NativeMediaPolicy.mime(null));
    }

    @Test public void artworkOnlyUsesOpaqueGrantsOrTrustedTmdbPaths() {
        String grant = "/api/device/artwork-thumb/abcdefghijklmnopqrstuvwxyz123456";
        assertEquals(NativeApi.ORIGIN + grant, NativeImages.allowed(grant));
        assertEquals("https://image.tmdb.org/t/p/w500/capa-real.jpg",
            NativeImages.allowed("https://image.tmdb.org/t/p/w500/capa-real.jpg"));
        assertEquals("", NativeImages.allowed("https://provider.example/capa.jpg"));
        assertEquals("", NativeImages.allowed("https://image.tmdb.org/t/p/w500/capa.jpg?secret=1"));
        assertEquals("", NativeImages.allowed("https://image.tmdb.org@provider.example/t/p/w500/capa.jpg"));
        assertEquals("", NativeImages.allowed("https://image.tmdb.org:8443/t/p/w500/capa.jpg"));
        assertEquals("", NativeImages.allowed("https://image.tmdb.org/t/p/w500/%2fmalicioso.jpg"));
        assertEquals("", NativeImages.allowed("http://image.tmdb.org/t/p/w500/capa.jpg"));
        assertEquals("", NativeImages.allowed(null));
    }
}
