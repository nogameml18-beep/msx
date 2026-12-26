package online.whovision.tv.nativeapp;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

/** Frente B: réplica de referência (Ao vivo/catálogo/detalhes/lista/
 *  futebol/busca/config) — layout e rótulos puros, sem dado inventado. */
public class NativeReplicaBTest {

    @Test public void sidebarOnlyOnTvLandscape() {
        assertTrue(NativeReplicaB.useSidebar(true, 1280));
        assertTrue(NativeReplicaB.useSidebar(true, 1920));
        assertFalse(NativeReplicaB.useSidebar(true, 800));   // TV estreita: chips
        assertFalse(NativeReplicaB.useSidebar(false, 1280)); // mobile/tablet: chips
        assertFalse(NativeReplicaB.useSidebar(false, 360));
        assertEquals(230, NativeReplicaB.sidebarWidthDp(900));
        assertEquals(300, NativeReplicaB.sidebarWidthDp(1920));
    }

    @Test public void previewBesideListOnlyWhenRoom() {
        assertTrue(NativeReplicaB.previewBesideList(true, 1280));
        assertFalse(NativeReplicaB.previewBesideList(true, 720));
        assertFalse(NativeReplicaB.previewBesideList(false, 412));
        assertTrue(NativeReplicaB.previewWidthDp(1280) >= 340);
        assertTrue(NativeReplicaB.previewWidthDp(1920) <= 460);
    }

    @Test public void contentColumnsFitWholeCovers() {
        assertEquals(3, NativeReplicaB.contentColumns(332, false));  // 360dp retrato
        assertEquals(3, NativeReplicaB.contentColumns(384, false));  // 412dp retrato
        assertEquals(5, NativeReplicaB.contentColumns(1280 - 300 - 28, true));
        assertEquals(7, NativeReplicaB.contentColumns(1920 - 300 - 28, true));
        assertEquals(2, NativeReplicaB.contentColumns(260, false));  // split-screen
    }

    @Test public void rowCardWidthNeverOverflows() {
        int w = NativeReplicaB.rowCardWidthDp(332, 3, 9);
        assertTrue(w * 3 + 9 * 2 <= 332);
        assertEquals(104, w);
    }

    @Test public void countsAreRealAndGroupedPtBr() {
        assertEquals("1.234 canais", NativeReplicaB.countLabel(1234, true));
        assertEquals("1 canal", NativeReplicaB.countLabel(1, true));
        assertEquals("856 títulos", NativeReplicaB.countLabel(856, false));
        assertEquals("", NativeReplicaB.countLabel(-1, true));
        assertEquals("Filmes  ·  1.234", NativeReplicaB.categoryLabel("Filmes", 1234, false));
        assertEquals("Todos  ✓", NativeReplicaB.categoryLabel("Todos", -1, true));
        assertEquals("FAVORITOS  ·  12", NativeReplicaB.sectionLabel("FAVORITOS", 12));
    }

    @Test public void channelNumbersFollowPageFlow() {
        assertEquals("001", NativeReplicaB.channelNumber(0, 0));
        assertEquals("036", NativeReplicaB.channelNumber(0, 35));
        assertEquals("037", NativeReplicaB.channelNumber(36, 0));
        assertEquals("100", NativeReplicaB.channelNumber(72, 27));
    }

    @Test public void epgLabelsOnlyFromRealData() {
        assertEquals("AGORA · Jornal  19:00–20:00",
            NativeReplicaB.epgNowLabel("Jornal", "19:00", "20:00"));
        assertEquals("AGORA · Jornal", NativeReplicaB.epgNowLabel("Jornal", "", ""));
        assertEquals("", NativeReplicaB.epgNowLabel("", "19:00", "20:00"));
        assertEquals("A seguir · Filme  20:00",
            NativeReplicaB.epgNextLabel("Filme", "20:00"));
        assertEquals("", NativeReplicaB.epgNextLabel(null, "20:00"));
        assertEquals("X", NativeReplicaB.firstNonEmpty("", null, " X "));
        assertEquals("", NativeReplicaB.firstNonEmpty("", null));
    }

    @Test public void guideDayChipsUseRealDates() {
        assertEquals("Hoje · qui, 24/12", NativeReplicaB.guideDayChip(0, "qui, 24/12"));
        assertEquals("Amanhã · sex, 25/12", NativeReplicaB.guideDayChip(1, "sex, 25/12"));
        assertEquals("sáb, 26/12", NativeReplicaB.guideDayChip(2, "sáb, 26/12"));
        assertEquals("Hoje", NativeReplicaB.guideDayChip(0, ""));
    }

    @Test public void cardMetaDropsAbsentValues() {
        assertEquals("2024  ·  ★ 8,5", NativeReplicaB.cardMeta("2024", "8.5"));
        assertEquals("2024", NativeReplicaB.cardMeta("2024-05-01", ""));
        assertEquals("★ 7", NativeReplicaB.cardMeta("", "7"));
        assertEquals("", NativeReplicaB.cardMeta("sem ano", "0"));
        assertEquals("", NativeReplicaB.cardMeta(null, null));
    }

    @Test public void searchAndEmptyLabelsPerTab() {
        assertEquals("Buscar canal", NativeReplicaB.searchHint("live"));
        assertEquals("Buscar filme", NativeReplicaB.searchHint("movie"));
        assertEquals("Buscar série", NativeReplicaB.searchHint("series"));
        assertTrue(NativeReplicaB.emptyLabel("movie", "xyz", "Todos").contains("xyz"));
        assertTrue(NativeReplicaB.emptyLabel("sport", "", "").contains("esportiva"));
        assertTrue(NativeReplicaB.emptyLabel("live", "", "Notícias").contains("canal"));
    }
}
