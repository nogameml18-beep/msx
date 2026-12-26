package online.whovision.tv.nativeapp;
import static org.junit.Assert.*;
import org.junit.Test;
public final class NativeVodFormatTest {
    @Test public void realPathOverridesListOutputAndQueryParameters(){
        assertEquals("video/mp4",NativeMediaPolicy.vodMime("https://fixture.invalid/a.mp4?output=hls","hls"));
        assertEquals("video/x-matroska",NativeMediaPolicy.vodMime("https://fixture.invalid/a.MKV?output=mpegts","ts"));
        assertEquals("application/x-mpegURL",NativeMediaPolicy.vodMime("https://fixture.invalid/main.m3u8?x=1"));
        assertEquals("video/mp2t",NativeMediaPolicy.vodMime("https://fixture.invalid/a.ts"));
        assertNull(NativeMediaPolicy.vodMime("https://fixture.invalid/get?filename=a.m3u8"));
        assertEquals("video/x-msvideo",NativeMediaPolicy.vodMime("https://fixture.invalid/a.avi","hls"));
        assertNull(NativeMediaPolicy.vodMime("https://fixture.invalid/token","unknown"));
        assertEquals("application/x-mpegURL",NativeMediaPolicy.vodMime("https://fixture.invalid/token","application/vnd.apple.mpegurl"));
    }
}
