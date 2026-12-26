package online.whovision.tv.nativeapp;

import org.junit.Test;
import static org.junit.Assert.*;

import java.util.Arrays;
import java.util.List;

/** Frente C: layout sem sobreposição (Detalhes/Player/Perfis). */
public class NativeFrenteCTest {

    @Test public void profileGridFitsEveryWidthWithoutOverlap() {
        // Celular retrato, paisagem, tablet e TV: células cabem na largura.
        int[][] cases = {{360, 6}, {412, 6}, {740, 6}, {800, 6}, {1280, 6}, {1920, 6}};
        for (int[] c : cases) {
            boolean tv = c[0] >= 1280;
            int cols = NativeFrenteC.profileColumns(c[0], tv, c[1]);
            int cell = NativeFrenteC.profileCellWidthDp(c[0], tv, c[1]);
            assertTrue("cols " + cols, cols >= 1 && cols <= 6);
            assertTrue("cabe " + c[0], cols * (cell + 12) + 40 <= c[0] + 24);
            int avatar = NativeFrenteC.profileAvatarDp(cell);
            assertTrue(avatar <= cell - 24);
            assertTrue(avatar >= 88);
        }
        assertEquals(2, NativeFrenteC.profileColumns(360, false, 6));
        assertEquals(1, NativeFrenteC.profileColumns(360, false, 1));
        assertEquals(6, NativeFrenteC.profileColumns(1920, true, 6));
    }

    @Test public void detailsHeroIs169CappedAndPosterDropsWhenNarrow() {
        assertEquals(203, NativeFrenteC.detailsHeroHeightDp(360, false));
        assertEquals(260, NativeFrenteC.detailsHeroHeightDp(800, false));
        assertEquals(340, NativeFrenteC.detailsHeroHeightDp(1020, true));
        assertEquals(360, NativeFrenteC.detailsDialogWidthDp(360, false));
        assertEquals(1020, NativeFrenteC.detailsDialogWidthDp(1920, true));
        assertEquals(0, NativeFrenteC.detailsPosterWidthDp(320, false));
        assertEquals(112, NativeFrenteC.detailsPosterWidthDp(390, false));
        assertEquals(168, NativeFrenteC.detailsPosterWidthDp(1280, true));
    }

    @Test public void metaChipsOnlyRealDedupedValues() {
        List<String> chips = NativeFrenteC.metaChips(
                "2024", 8.26, "1h 58min", "Drama", "Drama");
        assertEquals(Arrays.asList("2024", "★ 8,3", "1h 58min", "Drama"), chips);
        assertTrue(NativeFrenteC.metaChips("", 0, null, " ", null).isEmpty());
    }

    @Test public void watchAndFavoriteLabelsAreTruthful() {
        assertEquals("▶  Assistir", NativeFrenteC.watchLabel(false, 0, ""));
        assertEquals("▶  Continuar assistindo",
                NativeFrenteC.watchLabel(false, 5000, ""));
        assertEquals("▶  Ver temporadas e episódios",
                NativeFrenteC.watchLabel(true, 0, ""));
        assertEquals("▶  Assistir T1:E1",
                NativeFrenteC.watchLabel(true, 0, "T1:E1"));
        assertEquals("♡  Favoritar", NativeFrenteC.favoriteLabel(false));
        assertEquals("♥  Favorito", NativeFrenteC.favoriteLabel(true));
        assertEquals("Temporada 2 · 8", NativeFrenteC.seasonChipLabel(2, 8));
        assertEquals("1 temporada · 1 episódio",
                NativeFrenteC.episodesSummary(1, 1));
        assertEquals("3 temporadas · 24 episódios",
                NativeFrenteC.episodesSummary(3, 24));
    }

    @Test public void castCleanedDedupedCappedNeverInvented() {
        List<String[]> raw = Arrays.asList(
                new String[]{" Átora ", "Heroína", "https://x/a.jpg"},
                new String[]{"átora", "", ""},
                new String[]{"", "Sem nome", ""},
                null,
                new String[]{"Bruno"});
        List<String[]> cast = NativeFrenteC.cleanCast(raw, 12);
        assertEquals(2, cast.size());
        assertEquals("Átora", cast.get(0)[0]);
        assertEquals("Heroína", cast.get(0)[1]);
        assertEquals("", cast.get(1)[1]);
        assertEquals(1, NativeFrenteC.cleanCast(raw, 1).size());
        assertTrue(NativeFrenteC.cleanCast(null, 12).isEmpty());
        List<String[]> flat = NativeFrenteC.castFromFlat("Um, Dois ,, Três");
        assertEquals(3, flat.size());
        assertEquals("Á", NativeFrenteC.initialOf("átora"));
        assertEquals("?", NativeFrenteC.initialOf(" "));
    }

    @Test public void osdSingleOrderLiveVersusVod() {
        List<String> live = NativeFrenteC.osdActions(true, true);
        assertEquals("guide", live.get(0));
        assertFalse(live.contains("play"));assertFalse(live.contains("channel_down"));assertFalse(live.contains("channel_up"));assertFalse(live.contains("previous"));
        assertTrue(live.contains("guide"));
        assertTrue(live.contains("program"));
        assertTrue(live.contains("quality"));
        assertFalse(live.contains("speed"));
        assertFalse(live.contains("episodes"));
        // Réplica: áudio/legenda ao vivo também (só com faixa real).
        assertTrue(live.contains("audio"));
        assertTrue(live.contains("subtitle"));
        assertFalse(live.contains("seek_back"));

        List<String> vod = NativeFrenteC.osdActions(false, true);
        assertEquals(java.util.Arrays.asList("seek_back","play","seek_forward","tracks"),vod.subList(0,4));
        assertFalse(vod.contains("audio"));assertFalse(vod.contains("subtitle"));
        assertFalse("No favorite action on VOD player",vod.contains("favorite"));
        assertTrue("Live favorite unchanged",live.contains("favorite"));
        assertTrue(vod.contains("seek_back"));
        assertTrue(vod.contains("seek_forward"));
        assertTrue(vod.contains("episodes"));
        assertTrue(vod.contains("speed"));
        assertTrue(vod.contains("quality"));
        assertFalse(vod.contains("guide"));
        assertFalse(vod.contains("program"));
        // Sem duplicar Inteira/Zoom embaixo: isso vive no topo.
        assertFalse(vod.contains("zoom"));
        assertFalse(live.contains("zoom"));
        // Sem holder não há guia/favorito fantasma.
        List<String> bare = NativeFrenteC.osdActions(true, false);
        assertFalse(bare.contains("guide"));
        assertFalse(bare.contains("favorite"));
    }

    @Test public void sidePanelAndClockNeverCrowdTitle() {
        assertTrue(NativeFrenteC.sidePanelWidthDp(740, false) <= 360);
        assertTrue(NativeFrenteC.sidePanelWidthDp(740, false) < 740 / 2);
        assertTrue(NativeFrenteC.sidePanelWidthDp(1920, true) <= 420);
        // Réplica: relógio + data sempre; título elipsa em fluxo.
        assertTrue(NativeFrenteC.showClockDate(false, 740));
        assertTrue(NativeFrenteC.showClockDate(false, 800));
        assertTrue(NativeFrenteC.showClockDate(true, 960));
        assertEquals("Avançar 10s", NativeFrenteC.seekCaption(true, 10));
        assertEquals("Voltar 10s", NativeFrenteC.seekCaption(false, 10));
    }
}
