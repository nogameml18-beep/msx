package online.whovision.tv.nativeapp;

import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import org.junit.Test;
import static org.junit.Assert.*;

/** Real catalogue identities, not a title-only cache or the last painted bitmap. */
public class NativeArtworkIdentityTest {
    @Test public void oldAdultWarningIsNotASeriesPoster() {
        Map<String,String> fields=new HashMap<>();
        fields.put("thumb","https://images.example/covers/sex.jpg");
        fields.put("poster_url","https://images.example/covers/real-title.jpg");
        fields.put("backdrop","https://images.example/covers/adult-cover.jpg");
        assertEquals(Collections.singletonList("https://images.example/covers/real-title.jpg"),
            NativeArtwork.chain(false,fields));
        assertEquals(Collections.singletonList("https://images.example/covers/real-title.jpg"),
            NativeArtwork.chain(true,fields));
        assertFalse(NativeArtwork.isPlaceholder("https://images.example/covers/sex-education-real.jpg"));
    }

    @Test public void correctedOrRevokedSourceCannotRenderCachedBitmap() {
        String item="verified-catalogue-item";
        String before=NativeArtwork.sourceIdentity(item, Arrays.asList("wrong-ticket"));
        String after=NativeArtwork.sourceIdentity(item, Arrays.asList("correct-ticket"));
        assertNotEquals(before,after);
        assertEquals("",NativeArtwork.sourceIdentity(item, Collections.emptyList()));
        assertNotEquals(NativeArtwork.sourceIdentity(item,Arrays.asList("a","b")),
                        NativeArtwork.sourceIdentity(item,Arrays.asList("b","a")));
    }

    @Test public void exactContentScopeDoesNotConflateVariantsOrLists() {
        String anime=NativeArtwork.identity("account","playlist-A","m3u","revision","series","Animes","1","One Piece","1999","f");
        assertNotEquals(anime,NativeArtwork.identity("account","playlist-B","m3u","revision","series","Animes","1","One Piece","1999","f"));
        assertNotEquals(anime,NativeArtwork.identity("account","playlist-A","m3u","revision","series","Animes","1","One Piece: A Série","2023","f"));
        assertNotEquals(anime,NativeArtwork.identity("account","playlist-A","m3u","revision","series","Animes","1","One Piece","1999","u"));
        assertNotEquals(NativeArtwork.identity("a|b","c"),NativeArtwork.identity("a","b|c"));
    }
}
