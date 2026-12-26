package online.whovision.tv.nativeapp;

import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.URL;

/** Bounded transport policy for the alternate Live engines. */
final class NativeTsStreamPolicy {
    private NativeTsStreamPolicy(){}
    static boolean isTsHeader(byte[] bytes,int len){
        if(bytes==null||len<3*188||len>bytes.length)return false;
        // A live TCP response may start between packets. Require 3 sync bytes
        // at the same stride; accept standard TS, M2TS and 204-byte TS only.
        for(int stride:new int[]{188,192,204})for(int off=0;off<stride&&off+stride*2<len;off++)
            if((bytes[off]&255)==0x47&&(bytes[off+stride]&255)==0x47&&(bytes[off+stride*2]&255)==0x47)return true;
        return false;
    }
    static int readHeader(InputStream in,byte[] bytes)throws IOException {
        int n=0;
        while(n<bytes.length){
            int count=in.read(bytes,n,bytes.length-n);
            if(count<0)break;
            if(count==0)throw new IOException("empty_read");
            n+=count;if(n>=3*204&&isTsHeader(bytes,n))break;
        }
        return n;
    }
    static URL redirect(URL current,String value)throws IOException {
        if(value==null||value.trim().isEmpty()||value.length()>8192||!value.equals(value.trim())||value.indexOf('\r')>=0||value.indexOf('\n')>=0)
            throw new IOException("invalid_redirect");
        URL next=new URL(current,value);
        if(!NativeMediaPolicy.https(next.toExternalForm()))throw new IOException("unsafe_redirect");
        return next;
    }
    static String normalizeFormat(String value){
        if(value==null)return "auto";
        if("ts".equalsIgnoreCase(value)||"mpegts".equalsIgnoreCase(value)||"video/mp2t".equalsIgnoreCase(value))return "ts";
        if("hls".equalsIgnoreCase(value)||"m3u8".equalsIgnoreCase(value)||"application/x-mpegurl".equalsIgnoreCase(value)||"application/vnd.apple.mpegurl".equalsIgnoreCase(value))return "hls";
        return "auto";
    }
    static String formatFromUrl(String value){
        try {
            String path=new URI(value).getPath().toLowerCase(java.util.Locale.ROOT);
            if(path.endsWith(".m3u8"))return "hls";
            if(path.endsWith(".ts")||path.endsWith(".m2ts"))return "ts";
        }catch(Exception ignored){}
        return "auto";
    }
    static String origin(String raw)throws IOException {
        if(!NativeMediaPolicy.https(raw))throw new IOException("unsafe_url");
        try {
            URI uri=new URI(raw);
            return "https://"+uri.getHost().toLowerCase(java.util.Locale.ROOT)+(uri.getPort()>0&&uri.getPort()!=443?":"+uri.getPort():"");
        }catch(Exception e){throw new IOException("unsafe_url");}
    }
}
