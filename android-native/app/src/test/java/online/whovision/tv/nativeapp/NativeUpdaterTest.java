package online.whovision.tv.nativeapp;

import org.junit.Test;
import org.json.JSONObject;
import java.security.MessageDigest;
import static org.junit.Assert.*;

public final class NativeUpdaterTest {
    private static final String PKG=NativeUpdatePolicy.PACKAGE;
    private static final String SHA="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    private static final String SIGNER="bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    private JSONObject offer()throws org.json.JSONException{return new JSONObject()
        .put("channel",NativeUpdatePolicy.CHANNEL).put("packageName",PKG)
        .put("versionCode",37).put("versionName","2.0.24-native-preview-debug")
        .put("apkUrl",NativeUpdatePolicy.APK).put("sha256",SHA).put("signerSha256",SIGNER)
        .put("sizeBytes",45000000).put("available",true).put("updateAvailable",true).put("mandatory",false);}
    private boolean valid(JSONObject o){return NativeUpdatePolicy.validOffer(o,PKG,36,SIGNER);}
    @Test public void onlyNewerOfferForExactPrivatePreviewAndCertificate()throws org.json.JSONException{
        assertTrue(valid(offer()));
        assertFalse(valid(offer().put("channel","native-preview")));
        assertFalse(valid(offer().put("packageName","online.whovision.tv.nativepreview4")));
        assertFalse(valid(offer().put("packageName","online.whovision.tv")));
        assertFalse(NativeUpdatePolicy.validOffer(offer(),"online.whovision.tv",35,SIGNER));
        assertFalse(valid(offer().put("versionCode",36)));
        assertFalse(valid(offer().put("versionCode","37")));
        assertFalse(valid(offer().put("versionCode",2100000001L)));
        assertFalse(valid(offer().put("signerSha256",SHA)));
        assertFalse(NativeUpdatePolicy.validOffer(offer(),PKG,36,""));
    }
    @Test public void rejectsUnapprovedHostsPathsCredentialsAndRedirectStyleUrls()throws org.json.JSONException{
        for(String url:new String[]{"http://tv.whovision.online/api/device/android/native-preview5/download",
          "https://evil.example/app.apk","https://github.com/nogameml18-beep/msx/releases/download/x.apk",
          "https://tv.whovision.online/downloads/native/app.apk",
          NativeUpdatePolicy.APK+"?token=fixture",NativeUpdatePolicy.APK+"#fixture",
          "https://user@tv.whovision.online/api/device/android/native-preview5/download"})
            assertFalse(valid(offer().put("apkUrl",url)));
    }
    @Test public void requiresExplicitOptionalOfferAndBoundedBytes()throws org.json.JSONException{
        assertFalse(valid(offer().put("available",false)));
        assertFalse(valid(offer().put("updateAvailable",false)));
        assertFalse(valid(offer().put("mandatory",true)));
        assertFalse(valid(offer().put("sizeBytes",NativeUpdatePolicy.MAX_BYTES+1)));
        assertFalse(valid(offer().put("sizeBytes",0)));
        assertFalse(valid(offer().put("sizeBytes","45000000")));
        assertFalse(valid(offer().put("sha256","")));
        assertFalse(valid(offer().put("versionName","")));
    }
    @Test public void verifiesExactArchivePackageVersionAndSigners(){
        byte[][] installed={{1,2,3}},same={{1,2,3}},wrong={{1,2,4}},unsigned={};
        assertTrue(NativeUpdatePolicy.sameArchive(PKG,36,37,PKG,37,installed,same));
        assertFalse(NativeUpdatePolicy.sameArchive(PKG,36,37,PKG,37,installed,wrong));
        assertFalse(NativeUpdatePolicy.sameArchive(PKG,36,37,PKG,37,installed,unsigned));
        assertFalse(NativeUpdatePolicy.sameArchive(PKG,36,37,PKG,36,installed,same));
        assertFalse(NativeUpdatePolicy.sameArchive(PKG,36,37,PKG,((long)1<<32)|37,installed,same));
        assertFalse(NativeUpdatePolicy.sameArchive(PKG,36,36,PKG,36,installed,same));
        assertFalse(NativeUpdatePolicy.sameArchive(PKG,36,37,"online.whovision.tv",37,installed,same));
        assertEquals(64,NativeUpdatePolicy.signerSha(installed).length());
        assertNotEquals(NativeUpdatePolicy.signerSha(installed),NativeUpdatePolicy.signerSha(wrong));
        assertEquals("",NativeUpdatePolicy.signerSha(unsigned));
        assertEquals("",NativeUpdatePolicy.signerSha(new byte[][]{{1},{2}}));
    }
    @Test public void hashMustMatchRealBytesAndDeclineOnlyOneVersion()throws Exception{
        byte[] digest=MessageDigest.getInstance("SHA-256").digest("fixture".getBytes("UTF-8"));
        StringBuilder expected=new StringBuilder();for(byte b:digest)expected.append(String.format("%02x",b&255));
        assertTrue(NativeUpdatePolicy.matchesSha(expected.toString(),digest));
        digest[0]^=1;assertFalse(NativeUpdatePolicy.matchesSha(expected.toString(),digest));
        assertFalse(NativeUpdatePolicy.shouldOffer(37,37,false));
        assertTrue(NativeUpdatePolicy.shouldOffer(38,37,false));
        assertTrue(NativeUpdatePolicy.shouldOffer(37,37,true));
    }
    @Test public void premiumProgressUsesActualBytesAndSeparatesVerification(){
        assertEquals(68,NativeUpdatePresentation.percent(68000000,100000000));
        assertEquals(99,NativeUpdatePresentation.percent(99999999,100000000));
        assertEquals(100,NativeUpdatePresentation.percent(100000000,100000000));
        assertEquals(0,NativeUpdatePresentation.percent(0,100000000));
        assertEquals(-1,NativeUpdatePresentation.percent(12,0));
        assertEquals("Baixando atualização",NativeUpdatePresentation.title(NativeUpdatePresentation.Stage.DOWNLOAD));
        assertEquals("Verificando segurança",NativeUpdatePresentation.title(NativeUpdatePresentation.Stage.VERIFY));
        assertEquals("Atualização pronta",NativeUpdatePresentation.title(NativeUpdatePresentation.Stage.READY));
        assertTrue(NativeUpdatePresentation.detail(NativeUpdatePresentation.Stage.READY).contains("assinatura verificados"));
        assertFalse(NativeUpdatePresentation.detail(NativeUpdatePresentation.Stage.DOWNLOAD).contains("assinatura"));
    }
    @Test public void previewSuffixIsOnlyRemovedFromDisplay()throws Exception{
        String raw="2.0.26-native-preview-debug";
        JSONObject metadata=offer().put("versionName",raw);
        assertEquals("2.0.26",NativeUpdatePresentation.displayVersion(metadata.optString("versionName")));
        assertEquals(raw,metadata.optString("versionName"));
        assertTrue(valid(metadata));
        assertEquals("2.0.99-fixture",NativeUpdatePresentation.displayVersion("2.0.99-fixture"));
        assertEquals("2.0.26",NativeUpdatePresentation.displayVersion("2.0.26"));
    }
    @Test public void releaseNotesRemainConciseAndPlainText(){
        assertEquals("Melhorias\nCorreções",NativeUpdatePresentation.notes("  Melhorias\r\n\nCorreções"+(char)1+"  "));
        assertEquals("",NativeUpdatePresentation.notes(null));
        String lines=NativeUpdatePresentation.notes("1\n2\n3\n4\n5\n6\n7\n8");
        assertEquals("1\n2\n3\n4\n5\n6\n…",lines);
        char[] longText=new char[1200];java.util.Arrays.fill(longText,'a');
        assertEquals(751,NativeUpdatePresentation.notes(new String(longText)).length());
    }
}
