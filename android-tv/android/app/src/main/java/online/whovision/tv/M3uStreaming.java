package online.whovision.tv;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/** Bounded original-byte streaming, without loading the playlist into memory. */
final class M3uStreaming {
    interface Sink { void accept(long offset, byte[] data) throws IOException; }
    interface Stop { boolean stopped(); }

    static long transfer(InputStream input, long expected, long bound, int block,
                         Sink sink, Stop stop) throws IOException {
        if (bound <= 0 || block < 1024 || block > 4 * 1024 * 1024 ||
                expected == 0 || expected > bound) throw new IOException("Tamanho da lista inválido.");
        long total=0;
        // First block arrives quickly; no full download/cache file on the device.
        byte[] buffer=new byte[Math.min(block, 256 * 1024)];
        while (true) {
            if (stop.stopped()) throw new IOException("Importação cancelada.");
            int used=0;
            while (used < buffer.length) {
                if (stop.stopped()) throw new IOException("Importação cancelada.");
                int n=input.read(buffer,used,buffer.length-used);
                if (n<0) break;
                if (n==0) continue;
                used+=n;
                if (used > bound-total) throw new IOException("A lista excede o limite de importação.");
            }
            if (used==0) break;
            if (total==0 && !header(buffer,used)) throw new IOException("O provedor não retornou um catálogo M3U válido.");
            if (expected >= 0 && total+used>expected) throw new IOException("Transferência incompleta.");
            sink.accept(total, used==buffer.length?buffer:Arrays.copyOf(buffer,used));
            total+=used;
            if (used<buffer.length) break;
            if (total==bound) {
                if(input.read()!=-1)throw new IOException("A lista excede o limite de importação.");
                break;
            }
            if (buffer.length!=block) buffer=new byte[block];
        }
        if (total==0 || (expected>=0 && total!=expected))
            throw new IOException("Transferência incompleta.");
        return total;
    }
    static boolean header(byte[] bytes,int n) {
        if(n<=0)return false;
        int size=Math.min(n,4096);
        String text;
        if(size>=2 && (((bytes[0]&255)==255&&(bytes[1]&255)==254) ||
                ((bytes[0]&255)==254&&(bytes[1]&255)==255)))
            text=new String(bytes,0,size-(size%2),StandardCharsets.UTF_16);
        else text=new String(bytes,0,size,StandardCharsets.UTF_8);
        text=text.replace("\ufeff","").trim();
        return text.startsWith("#EXTM3U") &&
            (text.length()==7||Character.isWhitespace(text.charAt(7)));
    }
    private M3uStreaming(){}
}
