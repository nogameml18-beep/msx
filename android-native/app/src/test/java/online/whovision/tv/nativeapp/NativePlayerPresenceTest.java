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
    @Test public void realPlayerObservationsAndStopUseOrderedAsyncEvents() throws Exception {
        final java.util.List<org.json.JSONObject> rows=new java.util.concurrent.CopyOnWriteArrayList<>();
        final java.util.concurrent.CountDownLatch done=new java.util.concurrent.CountDownLatch(4);
        NativePlayerPresence presence=new NativePlayerPresence((path,bearer,body)->{
            try{rows.add(new org.json.JSONObject(body));}catch(Exception e){throw new AssertionError(e);}
            assertEquals(NativePlayerPresence.PATH,path);assertEquals("fixture-token",bearer);
            done.countDown();return true;
        },()->"fixture-token","android_mobile","2.0.12");
        org.json.JSONObject item=NativeApi.json("kind","movie","name","Filme fixture","group","Cinema","url","https://example.invalid/do-not-send","password","secret");
        try{
            presence.observe(NativePlayerPresence.Surface.VOD,item,"buffering",0,120000);
            presence.observe(NativePlayerPresence.Surface.VOD,item,"playing",0,120000);
            presence.observe(NativePlayerPresence.Surface.VOD,item,"playing",60000,120000); // no duplicate event
            presence.observe(NativePlayerPresence.Surface.VOD,item,"paused",60000,120000);
            presence.stop();
            assertTrue(done.await(5,java.util.concurrent.TimeUnit.SECONDS));
            assertEquals(4,rows.size());assertEquals("buffering",rows.get(0).getString("state"));assertEquals("playing",rows.get(1).getString("state"));
            assertEquals("paused",rows.get(2).getString("state"));assertEquals(60,rows.get(2).getLong("position_seconds"));assertEquals("stop",rows.get(3).getString("action"));
            assertEquals(rows.get(0).getString("session"),rows.get(3).getString("session"));
            for(org.json.JSONObject row:rows){assertFalse(row.toString().contains("do-not-send"));assertFalse(row.toString().contains("secret"));assertFalse(row.has("token"));}
        }finally{presence.close();}
    }
}
