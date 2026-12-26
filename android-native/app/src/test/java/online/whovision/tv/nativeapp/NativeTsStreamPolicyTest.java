package online.whovision.tv.nativeapp;

import org.junit.Test;
import static org.junit.Assert.*;
import java.io.ByteArrayInputStream;
import java.net.URL;

public class NativeTsStreamPolicyTest {
    @Test public void requiresRealPacketSyncAndPreservesAllProbedBytes() throws Exception {
        byte[] ts=new byte[1000];
        for(int n=31;n<ts.length;n+=188){ts[n]=0x47;ts[n+1]=0x40;}
        assertTrue(NativeTsStreamPolicy.isTsHeader(ts,ts.length));
        byte[] hls="#EXTM3U\n#EXTINF:5,\nhttps://fixture.invalid/segment.ts\n".getBytes("UTF-8");
        assertFalse(NativeTsStreamPolicy.isTsHeader(hls,hls.length));
        byte[] invalid=new byte[1000];invalid[2]=0x47;
        assertFalse(NativeTsStreamPolicy.isTsHeader(invalid,invalid.length));
        byte[] read=new byte[2048];
        int n=NativeTsStreamPolicy.readHeader(new ByteArrayInputStream(ts),read);
        assertArrayEquals(ts,java.util.Arrays.copyOf(read,n));
    }
    @Test public void redirectsRemainHttpsWithoutCredentials() throws Exception {
        URL u=new URL("https://fixture.invalid/live/channel.ts");
        assertEquals("https://fixture.invalid/next.ts",NativeTsStreamPolicy.redirect(u,"/next.ts").toString());
        assertEquals("https://cdn.example.invalid/stream.ts",NativeTsStreamPolicy.redirect(u,"https://cdn.example.invalid/stream.ts").toString());
        for(String bad:new String[]{"http://fixture.invalid/a.ts","https://user:pass@fixture.invalid/a","file:///etc/passwd","javascript:test"," https://fixture.invalid/a","https://fixture.invalid/a#fragment"}){
            try{NativeTsStreamPolicy.redirect(u,bad);fail(bad);}
            catch(java.io.IOException expected){}
        }
    }
    @Test public void unknownNeverAssumesHlsOrTs(){
        assertEquals("auto",NativeTsStreamPolicy.formatFromUrl("https://fixture.invalid/token?output=m3u8"));
        assertEquals("ts",NativeTsStreamPolicy.formatFromUrl("https://fixture.invalid/stream.ts?test=true"));
        assertEquals("hls",NativeTsStreamPolicy.formatFromUrl("https://fixture.invalid/opaque/index.m3u8"));
    }
}
