package online.whovision.tv.nativeapp;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.junit.Test;

/** Capas/destaques: só arte real da lista, backdrop paisagem primeiro,
 *  poster real inteiro como fallback, placeholder/still/quebrada caem
 *  para a próxima fonte real — nunca capa fictícia ou deslocada. */
public class NativeArtworkTest {
    private static Map<String, String> fields(String... pairs) {
        Map<String, String> map = new HashMap<>();
        for (int i = 0; i < pairs.length; i += 2) map.put(pairs[i], pairs[i + 1]);
        return map;
    }

    private static final String TICKET_B = "/api/device/artwork-thumb/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
    private static final String TICKET_P = "/api/device/artwork-thumb/BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB";

    @Test public void widePrefersRealBackdropThenWholePoster() {
        List<String> chain = NativeArtwork.chain(true, fields(
            "thumb", TICKET_P,
            "poster_url", TICKET_P,
            "backdrop_thumb", TICKET_B,
            "backdrop_url", TICKET_B,
            "logo", "https://image.tmdb.org/t/p/w500/logo.png"));
        // Backdrop primeiro; poster real é o fallback; logo nunca
        // vira backdrop; duplicatas (poster_url==thumb) somem.
        assertEquals(Arrays.asList(TICKET_B, TICKET_P), chain);
    }

    @Test public void wideWithoutBackdropFallsBackToPosterOnly() {
        List<String> chain = NativeArtwork.chain(true, fields(
            "poster_url", "https://image.tmdb.org/t/p/w500/capa.jpg",
            "logo", "https://image.tmdb.org/t/p/w500/logo.png"));
        assertEquals(Arrays.asList("https://image.tmdb.org/t/p/w500/capa.jpg"), chain);
    }

    @Test public void posterChainOrderAndTmdbLast() {
        List<String> chain = NativeArtwork.chain(false, fields(
            "tmdb_poster", "https://image.tmdb.org/t/p/w500/tmdb.jpg",
            "logo", "https://image.tmdb.org/t/p/w500/logo.jpg",
            "thumb", TICKET_P,
            "poster_url", "https://image.tmdb.org/t/p/w500/poster.jpg"));
        assertEquals(Arrays.asList(TICKET_P,
            "https://image.tmdb.org/t/p/w500/poster.jpg",
            "https://image.tmdb.org/t/p/w500/logo.jpg",
            "https://image.tmdb.org/t/p/w500/tmdb.jpg"), chain);
    }

    @Test public void serverNoneVerdictDoesNotResurrectStaleAliases() {
        // poster_source=none: servidor já rejeitou (placeholder/ausente);
        // logo/snapshot velhos não voltam como capa fictícia.
        assertTrue(NativeArtwork.chain(false, fields(
            "poster_source", "none",
            "logo", "https://image.tmdb.org/t/p/w500/logo.jpg",
            "snapshot_logo", "https://image.tmdb.org/t/p/w500/snap.jpg")).isEmpty());
        // backdrop none, poster real: wide usa o poster inteiro.
        assertEquals(Arrays.asList(TICKET_P), NativeArtwork.chain(true, fields(
            "backdrop_source", "none",
            "backdrop_thumb", TICKET_B,
            "thumb", TICKET_P)));
        // tmdb_fallback continua valendo (complemento real do servidor).
        assertEquals(1, NativeArtwork.chain(false, fields(
            "poster_source", "tmdb_fallback",
            "thumb", TICKET_P)).size());
    }

    @Test public void placeholderFilenamesAreRejected() {
        for (String name : new String[]{"no-cover.jpg", "no_poster.png",
                "placeholder.jpg", "default-cover.jpg", "sem-capa.jpg",
                "poster-not-found.jpg", "blank.png", "coming-soon.jpg",
                "image-unavailable.webp"}) {
            assertTrue(name, NativeArtwork.isPlaceholder(
                "https://image.tmdb.org/t/p/w500/" + name));
        }
        assertFalse(NativeArtwork.isPlaceholder(
            "https://image.tmdb.org/t/p/w500/abc123XYZ.jpg"));
        assertTrue(NativeArtwork.chain(false, fields(
            "poster_url", "https://image.tmdb.org/t/p/w500/no-cover.jpg",
            "tmdb_poster", "https://image.tmdb.org/t/p/w500/real.jpg"))
            .equals(Arrays.asList("https://image.tmdb.org/t/p/w500/real.jpg")));
    }

    @Test public void posterRejectsEpisodeStillAndTinyArt() {
        // Still de episódio 16:9 não é capa 2:3 (banda deslocada).
        assertFalse(NativeArtwork.acceptable(NativeArtwork.Role.POSTER, 1280, 720));
        assertFalse(NativeArtwork.acceptable(NativeArtwork.Role.POSTER, 320, 180));
        // Capa real 2:3 e capa quase quadrada legítima passam.
        assertTrue(NativeArtwork.acceptable(NativeArtwork.Role.POSTER, 480, 720));
        assertTrue(NativeArtwork.acceptable(NativeArtwork.Role.POSTER, 500, 500));
        // Tiny/logo pixelado não entra no Top 10.
        assertFalse(NativeArtwork.acceptable(NativeArtwork.Role.POSTER, 60, 90));
        assertFalse(NativeArtwork.acceptable(NativeArtwork.Role.POSTER, 0, 720));
    }

    @Test public void backdropAcceptsLandscapeAndPortraitPosterFallback() {
        assertTrue(NativeArtwork.acceptable(NativeArtwork.Role.BACKDROP, 1280, 720));
        assertTrue(NativeArtwork.acceptable(NativeArtwork.Role.BACKDROP, 640, 360));
        // Poster real inteiro como fallback do hero/continuar.
        assertTrue(NativeArtwork.acceptable(NativeArtwork.Role.BACKDROP, 480, 720));
        // Tiny borrado no hero: rejeita e tenta a próxima fonte.
        assertFalse(NativeArtwork.acceptable(NativeArtwork.Role.BACKDROP, 160, 90));
        assertFalse(NativeArtwork.acceptable(NativeArtwork.Role.BACKDROP, 1, 1));
    }

    @Test public void logoAcceptsRealChannelShapesOnly() {
        assertTrue(NativeArtwork.acceptable(NativeArtwork.Role.LOGO, 300, 100));
        assertTrue(NativeArtwork.acceptable(NativeArtwork.Role.LOGO, 100, 100));
        assertFalse(NativeArtwork.acceptable(NativeArtwork.Role.LOGO, 1, 1));
        assertEquals(Arrays.asList("https://image.tmdb.org/t/p/w500/logo.png", TICKET_P),
            NativeArtwork.logoChain(fields(
                "thumb", TICKET_P,
                "logo", "https://image.tmdb.org/t/p/w500/logo.png")));
    }

    @Test public void tmdbSizeMatchesSlotWithoutChangingFile() {
        assertEquals("https://image.tmdb.org/t/p/w500/abc.jpg",
            NativeArtwork.tmdbSized("https://image.tmdb.org/t/p/w185/abc.jpg", false));
        assertEquals("https://image.tmdb.org/t/p/w1280/abc.jpg",
            NativeArtwork.tmdbSized("https://image.tmdb.org/t/p/w780/abc.jpg", true));
        // original estourava o teto de bytes e sumia: vira o tamanho do slot.
        assertEquals("https://image.tmdb.org/t/p/w1280/abc.jpg",
            NativeArtwork.tmdbSized("https://image.tmdb.org/t/p/original/abc.jpg", true));
        assertEquals("https://image.tmdb.org/t/p/w500/abc.jpg",
            NativeArtwork.tmdbSized("https://image.tmdb.org/t/p/original/abc.jpg", false));
        // Ticket da lista e outras origens: intactos.
        assertEquals(TICKET_B, NativeArtwork.tmdbSized(TICKET_B, true));
    }

    @Test public void allowedNormalizesTmdbAndRejectsPlaceholder() {
        assertEquals("https://image.tmdb.org/t/p/w1280/abc.jpg",
            NativeImages.allowed("https://image.tmdb.org/t/p/w500/abc.jpg", true));
        assertEquals("https://image.tmdb.org/t/p/w500/abc.jpg",
            NativeImages.allowed("https://image.tmdb.org/t/p/w185/abc.jpg", false));
        assertEquals("", NativeImages.allowed(
            "https://image.tmdb.org/t/p/w500/no-cover.jpg", false));
        // Allowlist não afrouxa: provedor direto continua fora.
        assertEquals("", NativeImages.allowed("https://provider.example/capa.jpg", true));
        assertEquals("https://provider.example/covers/capa.jpg",NativeImages.allowed("https://provider.example/covers/capa.jpg",false));
        assertEquals("",NativeImages.allowed("https://provider.example/covers/capa.jpg?token=secret"));
        assertEquals("",NativeImages.allowed("https://127.0.0.1/covers/capa.jpg"));
    }

    @Test public void decodeSamplingNeverBelowDisplayQuality() {
        // Backdrop 4K decodifica perto de 1280x720, não inteiro na RAM.
        assertEquals(2, NativeArtwork.sampleSize(2560, 1440, 1280, 720));
        assertEquals(1, NativeArtwork.sampleSize(1280, 720, 1280, 720));
        // Poster da lista 480x720 nunca é reduzido abaixo da grade.
        assertEquals(1, NativeArtwork.sampleSize(480, 720, 500, 750));
        assertEquals(4, NativeArtwork.sampleSize(2000, 3000, 500, 750)); // exatamente 500x750
        assertEquals(1280, NativeArtwork.decodeTarget(NativeArtwork.Role.BACKDROP, false)[0]);
        assertEquals(960, NativeArtwork.decodeTarget(NativeArtwork.Role.BACKDROP, true)[0]);
        assertEquals(500, NativeArtwork.decodeTarget(NativeArtwork.Role.POSTER, false)[0]);
    }

    @Test public void failureMemoExpiresAndIsBounded() {
        NativeArtwork.FailureMemo memo = new NativeArtwork.FailureMemo();
        memo.markFailed("broken", 1_000L);
        assertTrue(memo.isFailed("broken", 1_000L));
        assertTrue(memo.isFailed("broken", 1_000L + NativeArtwork.FailureMemo.TTL_MS - 1));
        // Expira: origem recuperada/ticket novo volta a ser tentado.
        assertFalse(memo.isFailed("broken", 1_000L + NativeArtwork.FailureMemo.TTL_MS));
        assertFalse(memo.isFailed("never", 1_000L));
        for (int i = 0; i < 600; i++) memo.markFailed("k" + i, 2_000L);
        assertTrue(memo.size() <= 512);
        memo.clear();
        assertEquals(0, memo.size());
    }

    @Test public void mergeKeepsListArtFirstAndDedupes() {
        assertEquals(Arrays.asList(TICKET_B, TICKET_P),
            NativeArtwork.merge(Arrays.asList(TICKET_B),
                Arrays.asList(TICKET_B, TICKET_P)));
        assertTrue(NativeArtwork.merge(null, null).isEmpty());
        assertTrue(NativeArtwork.chain(true, null).isEmpty());
        assertTrue(NativeArtwork.chain(false, fields()).isEmpty());
    }
}
