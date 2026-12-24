package online.whovision.tv;
import org.junit.Test;
import static org.junit.Assert.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.net.InetAddress;
import java.util.ArrayList;

public class M3uStreamingTest {
    static byte[] sample(int size) {
        byte[] result=new byte[size];
        byte[] header="#EXTM3U\n#EXTINF:-1,Example\nhttps://example.invalid/live/1.m3u8\n".getBytes(StandardCharsets.UTF_8);
        System.arraycopy(header,0,result,0,header.length);
        java.util.Arrays.fill(result,header.length,result.length,(byte)'\n');
        return result;
    }
    @Test public void streamsExactBytesAndBoundedBlocks()throws Exception {
        byte[] original=sample(5*1024*1024+5);
        ByteArrayOutputStream target=new ByteArrayOutputStream();
        ArrayList<Integer> sizes=new ArrayList<>();
        long count=M3uStreaming.transfer(new ByteArrayInputStream(original),-1,8*1024*1024,4*1024*1024,
            (offset,chunk)->{assertEquals(target.size(),offset);sizes.add(chunk.length);target.write(chunk);},()->false);
        assertEquals(original.length,count);assertArrayEquals(original,target.toByteArray());
        assertEquals(Integer.valueOf(256*1024),sizes.get(0));
        assertTrue(sizes.stream().allMatch(s->s<=4*1024*1024));
    }
    @Test public void handlesM3uUtf8AndUtf16() {
        byte[] b="\ufeff#EXTM3U\n#EXTINF:1,Item\n".getBytes(StandardCharsets.UTF_8);
        assertTrue(M3uStreaming.header(b,b.length));
        byte[] w="#EXTM3U\n".getBytes(StandardCharsets.UTF_16);
        assertTrue(M3uStreaming.header(w,w.length));
        byte[] no="<html>refused</html>".getBytes(StandardCharsets.UTF_8);
        assertFalse(M3uStreaming.header(no,no.length));
    }
    @Test public void rejectsTruncatedOversizedAndNonM3u()throws Exception {
        byte[] content=sample(4096);
        assertThrows(IOException.class,()->M3uStreaming.transfer(new ByteArrayInputStream(content),5000,9000,2048,(o,b)->{},()->false));
        assertThrows(IOException.class,()->M3uStreaming.transfer(new ByteArrayInputStream(content),-1,3000,2048,(o,b)->{},()->false));
        assertThrows(IOException.class,()->M3uStreaming.transfer(new ByteArrayInputStream(new byte[]{1,2,3}),-1,10,2048,(o,b)->fail(),()->false));
        assertThrows(IOException.class,()->M3uStreaming.transfer(new ByteArrayInputStream(content),-1,10000,2048,(o,b)->fail(),()->true));
    }
    @Test public void preservesTsAndHlsAndDisallowsUnsafeTargets()throws Exception {
        String url="http://example.invalid/get.php?username=synthetic&password=fixture&type=m3u_plus&output=mpegts";
        assertEquals(url,M3uNetworkPolicy.parse(url).toString());
        String hls=url.replace("mpegts","m3u8");
        assertEquals(hls,M3uNetworkPolicy.parse(hls).toString());
        assertNull(M3uNetworkPolicy.parse("http://127.0.0.1/get.php"));
        assertNull(M3uNetworkPolicy.parse("http://169.254.169.254/get.php"));
        assertNull(M3uNetworkPolicy.parse("http://100.64.0.1/get.php"));
        assertNull(M3uNetworkPolicy.parse("http://example.invalid:22/get.php"));
        assertNull(M3uNetworkPolicy.parse("http://demo:secret@example.invalid/get.php"));
        assertNull(M3uNetworkPolicy.redirect(M3uNetworkPolicy.parse("https://example.invalid/get.php"),"http://example.invalid/file"));
        assertFalse(M3uNetworkPolicy.publicAddress(InetAddress.getByName("fc00::1")));
        assertTrue(M3uNetworkPolicy.publicAddress(InetAddress.getByName("8.8.8.8")));
    }
}
