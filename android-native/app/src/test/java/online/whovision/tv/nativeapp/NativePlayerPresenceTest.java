package online.whovision.tv.nativeapp;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

/** Contrato do heartbeat do player nativo (Monitoramento do painel). */
public class NativePlayerPresenceTest {
    @Test
    public void liveFullscreenPayloadHasSurfaceAndNoCredentials() {
        String body = NativePlayerPresence.payload(
                "0123456789abcdef0123456789abcdef", "heartbeat", "playing",
                "principal", "android_tv", "2.0.8-native-preview",
                NativePlayerPresence.Surface.FULLSCREEN, "live",
                "Canal Exemplo", null, 0, 0, "Abertos", -1L, -1L);
        assertTrue(body.contains("\"surface\":\"fullscreen\""));
        assertTrue(body.contains("\"kind\":\"live\""));
        assertTrue(body.contains("\"title\":\"Canal Exemplo\""));
        assertFalse(body.contains("url"));
        assertFalse(body.contains("password"));
        assertFalse(body.contains("token"));
    }

    @Test
    public void previewAndVodSurfacesAreDistinct() {
        assertEquals("preview",
                NativePlayerPresence.Surface.PREVIEW.wire);
        assertEquals("vod", NativePlayerPresence.Surface.VOD.wire);
        String body = NativePlayerPresence.payload(
                "0123456789abcdef0123456789abcdef", "heartbeat", "playing",
                "principal", "android_mobile", "2.0.8",
                NativePlayerPresence.Surface.VOD, "episode", "O Começo",
                "Série Exemplo", 1, 2, "Séries", 60000L, 1800000L);
        assertTrue(body.contains("\"surface\":\"vod\""));
        assertTrue(body.contains("\"series_title\":\"Série Exemplo\""));
        assertTrue(body.contains("\"season\":1"));
        assertTrue(body.contains("\"episode\":2"));
        assertTrue(body.contains("\"position_seconds\":60"));
        assertTrue(body.contains("\"duration_seconds\":1800"));
    }

    @Test
    public void heartbeatIntervalStaysInsideOnlineWindow() {
        // Servidor: online = heartbeat há no máximo 45 s.
        assertTrue(NativePlayerPresence.HEARTBEAT_SECONDS < 45L);
        assertEquals("/api/device/player-presence",
                NativePlayerPresence.PATH);
    }
}
