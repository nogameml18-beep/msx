package online.whovision.tv.nativeapp;

import org.json.JSONObject;
import java.security.MessageDigest;
import java.util.Locale;

/** Preview5 release entitlement is independent of legacy/stable distribution. */
final class NativeUpdatePolicy {
    static final String PACKAGE="online.whovision.tv.nativepreview5";
    static final String CHANNEL="native-preview5";
    static final long MAX_BYTES=256L*1024*1024;
    static final String METADATA="https://tv.whovision.online/api/device/android/native-preview5/version";
    static final String APK="https://tv.whovision.online/api/device/android/native-preview5/download";
    static boolean allowedApk(String raw){
        return APK.equals(raw);
    }
    static boolean validOffer(JSONObject o,String pkg,int installed,String signer){
        if(o==null||!PACKAGE.equals(pkg)||!CHANNEL.equals(o.optString("channel"))||
          !PACKAGE.equals(o.optString("packageName"))||!Boolean.TRUE.equals(o.opt("available"))||!Boolean.TRUE.equals(o.opt("updateAvailable"))||!Boolean.FALSE.equals(o.opt("mandatory")))return false;
        Object raw=o.opt("versionCode");
        if(!(raw instanceof Number)||!raw.toString().matches("[0-9]{1,10}"))return false;
        long code=((Number)raw).longValue();
        Object size=o.opt("sizeBytes");
        if(!(size instanceof Number)||!size.toString().matches("[0-9]{1,10}")||((Number)size).longValue()<=0||((Number)size).longValue()>MAX_BYTES)return false;
        return code>installed&&code<=2100000000L&&o.optString("versionName").matches("[A-Za-z0-9._-]{1,80}")
             &&signer!=null&&signer.matches("[a-f0-9]{64}")&&signer.equals(o.optString("signerSha256"))
             &&o.optString("sha256").matches("[a-f0-9]{64}")&&allowedApk(o.optString("apkUrl"));
    }
    static boolean shouldOffer(int candidate,int declined,boolean manual){return manual||candidate!=declined;}
    static boolean sameArchive(String pkg,long installed,long offered,String archivePkg,long archiveVersion,
                               byte[][] current,byte[][] archive){
        if(!PACKAGE.equals(pkg)||!pkg.equals(archivePkg)||offered<=installed||archiveVersion!=offered
            ||current==null||archive==null||current.length==0||current.length!=archive.length)return false;
        boolean[] matched=new boolean[archive.length];
        for(byte[] signer:current){
            if(signer==null||signer.length==0)return false;
            boolean found=false;
            for(int n=0;n<archive.length;n++)if(!matched[n]&&archive[n]!=null&&MessageDigest.isEqual(signer,archive[n])){
                matched[n]=true;found=true;break;
            }
            if(!found)return false;
        }
        return true;
    }
    static String signerSha(byte[][] current){
        // Permanent preview5 releases have exactly one known certificate.
        if(current==null||current.length!=1||current[0]==null||current[0].length==0)return "";
        try{return hex(MessageDigest.getInstance("SHA-256").digest(current[0]));}catch(Exception ignored){return "";}
    }
    private static String hex(byte[] digest){
        StringBuilder actual=new StringBuilder(digest.length*2);
        for(byte b:digest)actual.append(String.format(Locale.ROOT,"%02x",b&255));
        return actual.toString();
    }
    static boolean matchesSha(String expected,byte[] digest){
        if(expected==null||!expected.matches("(?i)[0-9a-f]{64}")||digest==null||digest.length!=32)return false;
        return MessageDigest.isEqual(expected.toLowerCase(Locale.ROOT).getBytes(java.nio.charset.StandardCharsets.US_ASCII),
                hex(digest).getBytes(java.nio.charset.StandardCharsets.US_ASCII));
    }
}
