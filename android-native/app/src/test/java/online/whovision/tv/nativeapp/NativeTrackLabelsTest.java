package online.whovision.tv.nativeapp;

import static org.junit.Assert.*;
import org.junit.Test;

public final class NativeTrackLabelsTest {
    @Test public void labelsUseActualTrackLanguageAndChannelCount() {
        assertEquals("Português · Estéreo",NativeTrackLabels.label("", "por",2,true,1));
        assertEquals("Inglês · 5.1",NativeTrackLabels.label(null,"eng",6,true,2));
        assertEquals("Japonês",NativeTrackLabels.label(null,"jpn",0,false,1));
        assertEquals("Inglês · Mono",NativeTrackLabels.label("SoundHandler","eng",1,true,1));
        assertEquals("Comentário · Português · Mono",NativeTrackLabels.label(" Comentário ","por",1,true,3));
    }
    @Test public void missingLanguageNeverInventsMetadata() {
        assertEquals("Áudio 4",NativeTrackLabels.label(null,"und",0,true,4));
        assertEquals("Legenda 2",NativeTrackLabels.label("","",0,false,2));
        assertEquals("Áudio 1",NativeTrackLabels.label("","x-not-a-language",0,true,1));
    }
    @Test public void preferenceOnlyUsesRealLanguageAndMultipleSupportedTracks(){
        assertFalse(NativeTrackLabels.showAudioSelector(0));
        assertFalse(NativeTrackLabels.showAudioSelector(1));
        assertTrue(NativeTrackLabels.showAudioSelector(2));
        assertEquals("por",NativeTrackLabels.preferenceLanguage("por"));
        assertEquals("pt-BR",NativeTrackLabels.preferenceLanguage(" pt_BR "));
        assertEquals("eng",NativeTrackLabels.preferenceLanguage("ENG"));
        for(String invalid:new String[]{null,"","und","mul","zxx","Audio 2","https://example.invalid","x-not-a-language"})
            assertEquals("",NativeTrackLabels.preferenceLanguage(invalid));
    }
    @Test public void labelsAreSafeAndDistinct() {
        assertEquals("Descrição",NativeTrackLabels.label("  Descrição\n\r\t",null,0,false,2));
        assertEquals("Português · Faixa 2",NativeTrackLabels.disambiguate("Português",2,true));
        assertEquals("Português",NativeTrackLabels.disambiguate("Português",2,false));
    }
}
