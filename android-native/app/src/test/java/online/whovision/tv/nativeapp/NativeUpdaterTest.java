package online.whovision.tv.nativeapp;
import org.junit.Test;import org.json.JSONObject;import static org.junit.Assert.*;
public final class NativeUpdaterTest{
 private JSONObject offer(String pkg,int code,String url,String sha){return NativeApi.json("channel","native-preview","packageName",pkg,"versionCode",code,"apkUrl",url,"sha256",sha);}
 @Test public void onlyAcceptsOwnNewerSignedMetadata(){String pkg="online.whovision.tv.nativepreview4",sha="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",url="https://tv.whovision.online/downloads/native.apk";assertTrue(NativeUpdater.validOffer(offer(pkg,22,url,sha),pkg,21));assertFalse(NativeUpdater.validOffer(offer("online.whovision.tv",22,url,sha),pkg,21));assertFalse(NativeUpdater.validOffer(offer(pkg,21,url,sha),pkg,21));assertFalse(NativeUpdater.validOffer(offer(pkg,22,url,""),pkg,21));assertFalse(NativeUpdater.validOffer(offer(pkg,22,"http://tv.whovision.online/downloads/native.apk",sha),pkg,21));assertFalse(NativeUpdater.allowedUrl("https://evil.example/app.apk"));}
}
