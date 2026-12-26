package online.whovision.tv.nativeapp;

import org.junit.Test;
import static org.junit.Assert.*;

public class NativeVodMenuTest {
    @Test public void rawRefsArePrefetchedEvenWithoutGroupingMetadata() {
        assertTrue(NativeVodMenu.shouldLookup("movie", "m3u:91", false, 0));
        assertTrue(NativeVodMenu.shouldLookup("episode", "xtream:fixture", false, 0));
        assertTrue(NativeVodMenu.shouldLookup("movie", "m3u:91", true, 3));
        assertFalse(NativeVodMenu.shouldLookup("movie", "m3u:91", true, 1));
        assertFalse(NativeVodMenu.shouldLookup("series", "m3u:91", false, 0));
        assertFalse(NativeVodMenu.shouldLookup("movie", "", false, 0));
    }
    @Test public void alternateLabelsDoNotInventLanguagesOrTracks() {
        assertEquals("Dublada · FHD", NativeVodMenu.languageEdition("dub", "", "FHD"));
        assertEquals("Legendada · HD", NativeVodMenu.languageEdition("", "legendado", "HD"));
        assertEquals("Áudio original · Legendada", NativeVodMenu.languageEdition("original", "legendado", ""));
        assertEquals("", NativeVodMenu.languageEdition("", "", "4K"));
        assertEquals("Áudio duplo", NativeVodMenu.languageEdition("dual", "", "unknown"));
    }
    @Test public void qualityLabelsDistinguishCatalogClaimsFromDecodedDimensions() {
        assertEquals("4K · HDR",NativeVodMenu.catalogQuality("4K","Exemplo [HDR]"));
        assertEquals("4K · HDR10+",NativeVodMenu.catalogQuality("","Exemplo 2160p HDR10+"));
        assertEquals("FHD · Dolby Vision",NativeVodMenu.catalogQuality("FHD","Exemplo Dolby Vision"));
        assertEquals("",NativeVodMenu.catalogQuality("","Filme HDRama"));
        assertEquals("720p (HD)",NativeVodMenu.measuredResolution(1280,720));
        assertEquals("2160p (4K)",NativeVodMenu.measuredResolution(3840,2160));
        assertEquals("1440p (QHD)",NativeVodMenu.measuredResolution(2560,1440));
        assertEquals("1080×2160",NativeVodMenu.measuredResolution(1080,2160));
    }
    @Test public void subtitlePreferenceUsesOnlyValidLanguageAndExplicitOff() {
        assertEquals("",NativeVodMenu.subtitleLanguage("off","pt-BR"));
        assertEquals("pt-BR",NativeVodMenu.subtitleLanguage("auto","pt-BR"));
        assertEquals("en",NativeVodMenu.subtitleLanguage("en","pt-BR"));
        assertEquals("",NativeVodMenu.subtitleLanguage("","pt-BR"));
        assertEquals("",NativeVodMenu.subtitleLanguage("bogus!","pt-BR"));
    }
    @Test public void retryHonorsProviderBackoffAndIsBounded() {
        assertEquals(45000L,NativeVodMenu.retryDelay(429,45000,1));
        assertEquals(2000L,NativeVodMenu.retryDelay(503,0,1));
        assertEquals(4000L,NativeVodMenu.retryDelay(503,0,2));
        assertEquals(-1L,NativeVodMenu.retryDelay(503,0,3));
        assertEquals(-1L,NativeVodMenu.retryDelay(403,0,1));
        assertEquals(-1L,NativeVodMenu.retryDelay(429,600000,1));
    }
}
