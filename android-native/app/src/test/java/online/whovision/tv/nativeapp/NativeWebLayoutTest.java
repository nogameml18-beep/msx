package online.whovision.tv.nativeapp;

import org.junit.Test;
import static org.junit.Assert.*;

public final class NativeWebLayoutTest {
    @Test public void exactTouchGridAndHeaderFromWeb(){
        assertEquals(3,NativeWebLayout.catalogColumns(320,false));
        assertEquals(3,NativeWebLayout.catalogColumns(390,false));
        assertEquals(4,NativeWebLayout.catalogColumns(650,false));
        assertEquals(5,NativeWebLayout.catalogColumns(900,false));
        assertEquals(63,NativeWebLayout.navHeight(false));
        for(int w:new int[]{320,360,390,430,650,900}){
            int logo=(int)(NativeWebLayout.headerLogo(w,false)*9*.62);
            assertTrue(logo+3*NativeWebLayout.headerButton(w,false)+16<=w-24);
        }
    }
    @Test public void screenAndPosterPoliciesAreBounded(){
        assertEquals("2026",NativeWebLayout.yearBadge("2026"));
        assertEquals("",NativeWebLayout.yearBadge("0"));
        assertEquals("",NativeWebLayout.yearBadge("não informado"));
        assertEquals("Todos",NativeWebLayout.categoryName(""));
        assertTrue(NativeWebLayout.liveStageHeight(350,640,false)<=350*9/16);
        assertTrue(NativeWebLayout.mobileHeroHeight(320,640)<=470);
        assertTrue("Tall handset gets an extended cinema feature",NativeWebLayout.mobileHeroHeight(390,844)>=500);
        assertTrue("Short landscape remains navigable",NativeWebLayout.mobileHeroHeight(844,390)<=330);
        assertFalse(NativeWebLayout.playableInitialLabel("⚠ Aviso do provedor"));
        assertFalse(NativeWebLayout.playableInitialLabel("Filmes e Séries atualizados"));
        assertTrue(NativeWebLayout.playableInitialLabel("Globo Bahia"));
    }
    @Test public void actualMedia3BufferProfiles(){
        assertEquals("stable",NativePlaybackPrefs.recommendation(4,100));
        assertEquals("fast",NativePlaybackPrefs.recommendation(25,100));
        assertEquals("normal",NativePlaybackPrefs.recommendation(12,100));
        assertArrayEquals(new int[]{10000,20000,800,1800},NativePlaybackPrefs.durations("fast",true));
        assertArrayEquals(new int[]{35000,60000,1800,4000},NativePlaybackPrefs.durations("stable",true));
    }
}
