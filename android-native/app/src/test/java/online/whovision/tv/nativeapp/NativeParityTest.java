package online.whovision.tv.nativeapp;

import org.junit.Test;
import static org.junit.Assert.*;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.Arrays;
import java.util.List;

public class NativeParityTest {
    private static final String TOKEN = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQ";
    private static final String MAC = "02:01:02:03:04:05";

    @Test public void providerUnavailablePreservesPasswordWithStageAndCause() {
        NativeParity.LoginFailure f = NativeParity.loginFailure(
            503, "", "upstream_406", 406, "");
        assertEquals("unavailable", f.kind);
        assertFalse(f.clearPassword);
        assertTrue(f.message.contains("406"));
        assertTrue(f.message.contains("Etapa:"));
        assertTrue(f.message.contains("Não foi recusa da sua senha"));
        // Network failure (no HTTP status) also preserves.
        assertFalse(NativeParity.loginFailure(0, "", "", 0, "").clearPassword);
        assertFalse(NativeParity.loginFailure(429, "", "upstream_429", 429, "").clearPassword);
        assertFalse(NativeParity.loginFailure(403, "", "account_inactive", 0, "").clearPassword);
    }

    @Test public void providerRefusalClearsPasswordAndFocusesIt() {
        NativeParity.LoginFailure f = NativeParity.loginFailure(
            401, "", "unauthorized", 401, "credenciais recusadas");
        assertEquals("refused", f.kind);
        assertTrue(f.clearPassword);
        assertEquals("password", f.focus);
    }

    @Test public void providerLoginReadyDirectBindsNewDeviceByMac() throws Exception {
        NativeApi api = new NativeApi((path, body, bearer) -> {
            assertEquals("/api/device/provider/connect", path);
            assertEquals(MAC, body.getString("native_mac"));
            assertEquals("1234", body.getString("provider"));
            assertFalse(body.has("token"));
            return NativeApi.json("state", "ready", "token", TOKEN, "code", "0123456789");
        });
        assertEquals(TOKEN, api.providerLogin(MAC, "1234", "usuario-fixture", "senha-fixture", null));
    }

    @Test public void providerLoginImportPollsAndClaimsSession() throws Exception {
        final int[] calls = {0};
        NativeApi api = new NativeApi((path, body, bearer) -> {
            calls[0]++;
            switch (calls[0]) {
                case 1:
                    assertEquals("/api/device/provider/connect", path);
                    return NativeApi.json("id", "0123456789abcdef0123456789abcdef",
                        "playlist", "0123456789:0123456789abcdef0123456789abcdef",
                        "claim_proof", "proof-fixture");
                case 2:
                    assertEquals("/api/device/provider/status", path);
                    assertEquals("proof-fixture", body.getString("claim_proof"));
                    assertEquals(MAC, body.getString("native_mac"));
                    return NativeApi.json("state", "ready", "count", 42);
                case 3:
                    assertEquals("/api/android/device/session", path);
                    assertEquals("claim", body.getString("action"));
                    assertEquals("proof-fixture", body.getString("proof"));
                    return NativeApi.json("token", TOKEN, "code", "0123456789", "mac", MAC);
                default:
                    fail("unexpected request");
                    return null;
            }
        });
        List<String> stages = new java.util.ArrayList<>();
        assertEquals(TOKEN, api.providerLogin(MAC, "1234", "u", "p", stages::add));
        assertEquals(3, calls[0]);
        assertTrue(stages.toString().contains("importação"));
    }

    @Test public void providerLoginFailureCarriesCause() throws Exception {
        NativeApi api = new NativeApi((path, body, bearer) -> {
            throw new NativeApi.ApiError(503, "", "upstream_406",
                "O provedor recusou a requisição", 406);
        });
        try {
            api.providerLogin(MAC, "1234", "u", "p", null);
            fail("406 accepted");
        } catch (NativeApi.ApiError e) {
            assertFalse(e.loginFailure().clearPassword);
            assertTrue(e.loginFailure().message.contains("406"));
        }
    }

    @Test public void parentalUnlockGrantIsMemoryOnlyAndInjected() throws Exception {
        JSONObject status = NativeApi.json("status", "active", "catalog_v3", true,
            "revision", "rev-fixture", "catalog_mode", "m3u",
            "code", "0123456789", "expires", 1900000000L);
        NativeApi.Session session = new NativeApi.Session(TOKEN, status);
        assertTrue(session.parentalFilter());
        final int[] calls = {0};
        NativeApi api = new NativeApi((path, body, bearer) -> {
            calls[0]++;
            if (calls[0] == 1) {
                assertEquals("/api/device/parental", path);
                assertEquals("unlock", body.getString("action"));
                assertEquals("rev-fixture", body.getString("version"));
                return NativeApi.json("configured", true, "enabled", true,
                    "grant", TOKEN, "expires_in", 300);
            }
            assertEquals("/api/device/catalog/page", path);
            assertEquals(TOKEN, body.getString("parental_grant"));
            assertFalse(body.getBoolean("parental_filter"));
            return NativeApi.json("items", new JSONArray());
        });
        api.parental(session, "unlock", "1234", null);
        assertTrue(session.parentalUnlocked());
        assertFalse(session.parentalFilter());
        api.live(session, "cat", "key", 0);
        session.clearParentalGrant();
        assertTrue(session.parentalFilter());
    }

    @Test public void homeOnlyTop10AndRealContinue() {
        assertTrue(NativeParity.homeSectionAllowed("top10_movie", false));
        assertTrue(NativeParity.homeSectionAllowed("top10_series", false));
        assertFalse(NativeParity.homeSectionAllowed("continue", false));
        assertTrue(NativeParity.homeSectionAllowed("continue", true));
        assertFalse(NativeParity.homeSectionAllowed("live", true));
        assertTrue(NativeParity.homeSectionAllowed("hero", false));
        assertFalse(NativeParity.homeSectionAllowed("favorites", true));
    }

    @Test public void homeColdOrRefreshingRetriesInsteadOfCachingEmpty() {
        assertTrue(NativeParity.homeNeedsRetry(true, "cold", 0));
        assertTrue(NativeParity.homeNeedsRetry(false, "cold", 0));
        assertTrue(NativeParity.homeNeedsRetry(true, "stale", 0));
        assertFalse(NativeParity.homeNeedsRetry(true, "stale", 10));
        assertFalse(NativeParity.homeNeedsRetry(false, "warm", 0));
    }

    @Test public void continueOnlyWithRealCoverAndTitle() {
        assertTrue(NativeParity.continueCardVisible("Filme", "https://image.tmdb.org/t/p/w500/a.jpg"));
        assertFalse(NativeParity.continueCardVisible("", "https://image.tmdb.org/t/p/w500/a.jpg"));
        assertFalse(NativeParity.continueCardVisible("Filme", ""));
        assertFalse(NativeParity.continueCardVisible(null, null));
    }

    @Test public void navFiveDestinationsAllVisibleNeverCut() {
        // Captura de referência: 5 destinos na barra (Início/Ao vivo/
        // Filmes/Séries/Futebol); Minha lista via avatar/config.
        assertEquals(5, NativeParity.NAV_COUNT);
        for (int width : new int[]{320, 360, 390, 430, 700}) {
            assertTrue(NativeParity.navStacked(width, false));
            assertFalse(NativeParity.navScrollable(width, false));
            assertTrue(NativeParity.navAllVisible(width, false));
            assertTrue(NativeParity.navLabelFits(width, false));
        }
        assertEquals("Futebol", NativeParity.navDisplayLabel("Futebol", false));
        assertEquals("Início", NativeParity.navDisplayLabel("Início", true));
        assertFalse(NativeParity.navStacked(1280, true));
        assertFalse(NativeParity.navScrollable(1280, true));
        assertTrue(NativeParity.navAllVisible(960, true));
        assertTrue(NativeParity.navLabelFits(960, true));
        assertTrue(NativeParity.navLabelFits(1280, true));
        assertTrue(NativeParity.navLabelFits(1920, true));
    }

    @Test public void headerLogoClockAndButtonsFit() {
        // Referencia: logo esquerda, busca+avatar direita; relogio
        // so na TV, logo grande no celular sem cortar em 320dp.
        for (int width : new int[]{320, 360, 390, 430, 700}) {
            assertTrue(NativeParity.headerFits(width, false));
            assertEquals(0, NativeParity.headerClockWidthDp(width, false));
        }
        assertTrue(NativeParity.headerLogoSp(320, false) >= 22);
        assertTrue(NativeParity.headerFits(960, true));
        assertTrue(NativeParity.headerFits(1280, true));
        assertTrue(NativeParity.headerClockWidthDp(960, true) > 0);
    }

    @Test public void heroArtFullBleedToContinue() {
        // Arte full-bleed: caixa = altura inteira do hero, do topo
        // até o Continuar logo abaixo.
        assertEquals(NativeParity.heroHeightDp(360, 740, false),
            NativeParity.heroArtHeightDp(360, 740, false));
        assertEquals(NativeParity.heroHeightDp(960, 540, true),
            NativeParity.heroArtHeightDp(960, 540, true));
        assertEquals(NativeParity.heroHeightDp(1920, 1080, true),
            NativeParity.heroArtHeightDp(1920, 1080, true));
    }

    @Test public void heroHeightFullBleedBounded() {
        // Retrato: arte alta até o Continuar espiar (~0.74 da tela).
        assertEquals(540, NativeParity.heroHeightDp(360, 740, false));
        assertTrue(NativeParity.heroHeightDp(390, 844, false) <= 600);
        assertTrue(NativeParity.heroHeightDp(320, 568, false) >= 380);
        assertTrue(NativeParity.heroHeightDp(360, 740, false) < 740 * 0.8);
        // Celular deitado e TV: limitado pela altura, rail aparece.
        assertTrue(NativeParity.heroHeightDp(800, 360, false) <= 400);
        assertTrue(NativeParity.heroHeightDp(960, 540, true) <= 460);
        assertTrue(NativeParity.heroHeightDp(1920, 1080, true) <= 620);
        assertTrue(NativeParity.heroHeightDp(960, 540, true) >= 340);
    }

    @Test public void sortOptionsOnlyBackendAcceptedOrders() {
        // vod-browse: az/za/recent, no provider order on the server.
        assertEquals("az", NativeParity.defaultOrder("movie", "m3u"));
        assertEquals("az", NativeParity.defaultOrder("series", "xtream"));
        assertEquals("za", NativeParity.validOrder("movie", "m3u", "za"));
        assertEquals("recent", NativeParity.validOrder("series", "xtream", "recent"));
        assertEquals("az", NativeParity.validOrder("movie", "xtream", "provider"));
        assertEquals("Padrão (A–Z)", NativeParity.sortLabel("movie", "m3u", "az"));
        // xtream/page live: provider/az/za; recent rejected for live.
        assertEquals("provider", NativeParity.defaultOrder("live", "xtream"));
        assertEquals("az", NativeParity.validOrder("live", "xtream", "az"));
        assertEquals("provider", NativeParity.validOrder("live", "xtream", "recent"));
        assertEquals("za", NativeParity.validOrder("sport", "xtream", "za"));
        // catalog/page live M3U: no order parameter, list order only.
        assertEquals(1, NativeParity.sortOptions("live", "m3u").length);
        assertEquals("provider", NativeParity.validOrder("live", "m3u", "az"));
    }

    @Test public void heroArtBoxWholeWithoutCrop() {
        // v18: caixa 16:9 full-bleed — backdrop inteiro via
        // FIT_CENTER, nunca cortado nem maior que o hero.
        assertEquals(203, NativeParity.heroArtBoxHeightDp(360, 540));
        assertEquals(540, NativeParity.heroArtBoxHeightDp(1920, 540));
        assertEquals(158, NativeParity.heroArtBoxHeightDp(280, 400));
        assertTrue(NativeParity.heroArtBoxHeightDp(360, 540)
            <= NativeParity.heroHeightDp(360, 740, false));
    }

    @Test public void heroBadgeAndCarouselWrap() {
        // Badge da captura + chip Filme/Série separado na UI.
        assertEquals("TOP 1 DA SEMANA", NativeParity.heroBadge(1, false));
        assertEquals("TOP 10 DA SEMANA", NativeParity.heroBadge(10, true));
        assertEquals("", NativeParity.heroBadge(0, false));
        assertEquals("", NativeParity.heroBadge(11, true));
        assertEquals(0, NativeParity.heroNext(2, 3, 1));
        assertEquals(2, NativeParity.heroNext(0, 3, -1));
        assertEquals(-1, NativeParity.heroNext(0, 0, 1));
    }

    @Test public void heroSwipeOnlyHorizontalAndLong() {
        assertEquals(1, NativeParity.heroSwipeDelta(-80, 10));
        assertEquals(-1, NativeParity.heroSwipeDelta(80, -10));
        assertEquals(0, NativeParity.heroSwipeDelta(-40, 0));
        assertEquals(0, NativeParity.heroSwipeDelta(-80, 120));
        assertEquals(0, NativeParity.heroSwipeDelta(0, 0));
    }

    @Test public void continueLabelsOnlyFromRealProgress() {
        assertEquals("Faltam 42 min", NativeParity.continueRemainingLabel(60, 60 + 42 * 60));
        assertEquals("Faltam 1 h 05 min", NativeParity.continueRemainingLabel(0, 65 * 60));
        assertEquals("Faltam 1 min", NativeParity.continueRemainingLabel(59, 60));
        assertEquals("", NativeParity.continueRemainingLabel(60, 60));
        assertEquals("", NativeParity.continueRemainingLabel(10, 0));
        assertEquals("T2:E5", NativeParity.episodeLabel(2, 5));
        assertEquals("", NativeParity.episodeLabel(0, 5));
        assertEquals("", NativeParity.episodeLabel(2, 0));
    }

    @Test public void trailerOnlyWithRealHttpsField() {
        assertEquals("", NativeParity.trailerUrl("", null, "  "));
        assertEquals("", NativeParity.trailerUrl("http://example.com/trailer"));
        assertEquals("", NativeParity.trailerUrl("https://user:pass@example.com/t"));
        assertEquals("https://www.youtube.com/watch?v=abc",
            NativeParity.trailerUrl("", "https://www.youtube.com/watch?v=abc"));
    }

    @Test public void rankColumnReservedIncludingRank10() {
        assertTrue(NativeDisplay.rankColumnDp(10, 360, false)
            > NativeDisplay.rankColumnDp(9, 360, false));
        assertTrue(NativeDisplay.rankColumnDp(10, 390, false) >= 52);
        assertTrue(NativeDisplay.rankColumnDp(1, 1280, true) >= 52);
    }

    @Test public void detailsSynopsisNeverLoadsForever() {
        assertEquals("loading", NativeParity.detailsState(1000, 2000, false, false));
        assertEquals("retry", NativeParity.detailsState(1000,
            1000 + NativeParity.DETAILS_TIMEOUT_MS, false, false));
        assertEquals("retry", NativeParity.detailsState(1000, 2000, false, true));
        assertEquals("ready", NativeParity.detailsState(1000, 999999, true, false));
        assertEquals("Sinopse real", NativeParity.detailSynopsis("", "  Sinopse real "));
        assertEquals("", NativeParity.detailSynopsis("", null, "  "));
    }

    @Test public void epgNowProgressAndZapWrap() {
        long[] starts = {100, 200, 300};
        long[] ends = {200, 300, 400};
        assertEquals(1, NativeParity.epgNowIndex(starts, ends, 250));
        assertEquals(-1, NativeParity.epgNowIndex(starts, ends, 50));
        assertEquals(0.5, NativeParity.epgProgress(200, 300, 250), 0.001);
        assertEquals(0.0, NativeParity.epgProgress(0, 0, 250), 0.001);
        assertEquals(0, NativeParity.zap(2, 3, 1));
        assertEquals(2, NativeParity.zap(0, 3, -1));
        assertEquals(-1, NativeParity.zap(0, 0, 1));
        assertEquals(0.25, NativeParity.progressFraction(30, 120), 0.001);
    }

    @Test public void qualityOptionsDistinctDescendingAndWarmupDedup() {
        assertArrayEquals(new int[]{1080, 720, 480},
            NativeParity.qualityOptions(new int[]{720, 1080, 720, 480, 0}));
        assertEquals("Automática", NativeParity.qualityLabel(0));
        assertTrue(NativeParity.qualityLabel(1080).contains("Full HD"));
        assertEquals(Arrays.asList("a", "b"),
            NativeParity.warmupOrder(Arrays.asList("a", "", "b", "a", null)));
    }

    @Test public void adultFamilyOnlyWhenUnlocked() throws Exception {
        JSONArray rows = new JSONArray()
            .put(NativeApi.json("name", "Livre"))
            .put(NativeApi.json("name", "Restrito", "adult", true));
        assertEquals(1, NativeApi.family(rows).length());
        assertEquals(2, NativeApi.family(rows, true).length());
    }

    @Test public void catalogNeverInfiniteRetryOnceWithCause() {
        assertTrue(NativeParity.catalogShouldRetry(0, 503, false));
        assertTrue(NativeParity.catalogShouldRetry(0, 429, false));
        assertTrue(NativeParity.catalogShouldRetry(0, 0, true));
        assertFalse(NativeParity.catalogShouldRetry(1, 503, false));
        assertFalse(NativeParity.catalogShouldRetry(0, 400, false));
        String timeout = NativeParity.catalogFailure("Séries", 0, "", true);
        assertTrue(timeout.contains("Séries"));
        assertTrue(timeout.contains("tempo esgotado"));
        assertTrue(timeout.contains("Tentar novamente"));
        assertTrue(NativeParity.catalogFailure("Filmes", 503, "", false).contains("503"));
        assertTrue(NativeParity.catalogFailure("Filmes", 409, "Lista alterada", false)
            .contains("Lista alterada"));
        assertTrue(NativeParity.catalogFailure("Ao vivo", 0, "", false).contains("rede"));
        assertTrue(NativeParity.CATALOG_WATCHDOG_MS <= 30000);
    }

    @Test public void catalogCacheInstantThenStaleRefresh() {
        long now = 100_000_000L;
        assertFalse(NativeParity.catalogStale(now, now));
        // Fresh window: reopening makes zero catalog requests.
        assertFalse(NativeParity.catalogStale(now - 14 * 60_000L, now));
        assertTrue(NativeParity.catalogStale(now - 16 * 60_000L, now));
        assertTrue(NativeParity.catalogStale(0, now));
    }

    @Test public void firstSyncStagesAreRealAndBounded() {
        assertTrue(NativeParity.syncStageLabel(1, "").contains("Etapa 1 de 4"));
        assertTrue(NativeParity.syncStageLabel(2, "").contains("Top 10"));
        assertTrue(NativeParity.syncStageLabel(9, "").contains("Etapa 4 de 4"));
        assertEquals(0, NativeParity.syncPercent(0));
        assertEquals(25, NativeParity.syncPercent(1));
        assertEquals(100, NativeParity.syncPercent(4));
        assertEquals(100, NativeParity.syncPercent(99));
    }

    @Test public void coverWalkerBounds() {
        assertTrue(NativeParity.warmWalkContinue(0, 0, true));
        assertFalse(NativeParity.warmWalkContinue(0, 0, false));
        assertFalse(NativeParity.warmWalkContinue(0, 3, true));
        assertFalse(NativeParity.warmWalkContinue(600, 0, true));
    }

    @Test public void liveTitleOnceAndEpgDayOffset() {
        assertEquals("", NativeParity.liveSecondaryLabel("Band RJ HD", "Band RJ HD"));
        assertEquals("", NativeParity.liveSecondaryLabel("Globo", "GLOBO"));
        assertEquals("Esportes", NativeParity.liveSecondaryLabel("Premiere 2", "Esportes"));
        assertEquals("", NativeParity.liveSecondaryLabel("Premiere 2", ""));
        long noon = 86400L * 20000 + 43200;
        assertEquals(0, NativeParity.epgDayOffset(noon + 3600, noon, 0));
        assertEquals(1, NativeParity.epgDayOffset(noon + 86400, noon, 0));
        assertEquals(6, NativeParity.epgDayOffset(noon + 6 * 86400, noon, 0));
        assertEquals(7, NativeParity.epgDayOffset(noon + 7 * 86400, noon, 0));
        assertEquals(-1, NativeParity.epgDayOffset(noon + 8 * 86400, noon, 0));
        assertEquals(-1, NativeParity.epgDayOffset(noon - 86400, noon, 0));
        assertEquals("Hoje", NativeParity.epgDayLabel(0, "qua, 24/12"));
        assertEquals("Amanhã", NativeParity.epgDayLabel(1, "qui, 25/12"));
        assertEquals("sex, 26/12", NativeParity.epgDayLabel(2, "sex, 26/12"));
        // UTC-3: 02:00 UTC is still yesterday locally.
        assertEquals(0, NativeParity.epgDayOffset(noon - 6 * 3600, noon - 9 * 3600, -3 * 3600));
    }
}
