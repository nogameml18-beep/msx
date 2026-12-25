package online.whovision.tv.nativeapp;
import android.content.Context;
import android.os.Build;
import android.security.KeyPairGeneratorSpec;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.SecureRandom;
import java.util.Calendar;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import javax.security.auth.x500.X500Principal;

/** Secure bearer and independent installation proof. Never persist plaintext. */
final class NativeTokenStore {
    private static final String ALIAS="wv-native-session-v1", PREF="wv_native_encrypted";
    private static final String INSTALL_ALIAS="wv-native-installation-v1", INSTALL_PREF="wv_native_installation";
    private final Context context;
    private volatile String volatileToken="";
    private static final Object WRITE_LOCK=new Object();
    private static long writeEpoch;
    private static final java.util.concurrent.ExecutorService SAVER=java.util.concurrent.Executors.newSingleThreadExecutor(r->{Thread t=new Thread(r,"wv-session-save");t.setDaemon(true);return t;});
    NativeTokenStore(Context c){context=c.getApplicationContext();}
    String read(){
        synchronized(WRITE_LOCK){
            if(!volatileToken.isEmpty())return volatileToken;
            // A failed key access can be transient. Never clear another
            // valid encrypted record or the independent installation proof.
            try{return decrypt(context.getSharedPreferences(PREF,0).getString("session",""),ALIAS);}
            catch(Exception denied){return "";}
        }
    }
    /** Produce and synchronously commit the proof *before* asking the server
     * to claim a session. The same proof survives a lost response or app restart. */
    String installationProof(){
        synchronized(WRITE_LOCK){
            try{
                android.content.SharedPreferences prefs=context.getSharedPreferences(INSTALL_PREF,0);
                String stored=prefs.getString("proof","");
                if(!stored.isEmpty())return decrypt(stored,INSTALL_ALIAS);
                byte[] bytes=new byte[32];new SecureRandom().nextBytes(bytes);
                String proof=Base64.encodeToString(bytes,Base64.URL_SAFE|Base64.NO_PADDING|Base64.NO_WRAP);
                if(!prefs.edit().putString("proof",encrypt(proof,INSTALL_ALIAS)).commit())return "";
                return proof;
            }catch(Exception unavailable){return "";}
        }
    }
    /** Only used after a live bearer was authenticated. Repair a corrupt
     * local proof without weakening a claimed MAC's server authorization. */
    String replaceUnreadableInstallationProof(){
        synchronized(WRITE_LOCK){
            String proof=installationProof();if(!proof.isEmpty())return proof;
            try{
                KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);
                if(ks.containsAlias(INSTALL_ALIAS))ks.deleteEntry(INSTALL_ALIAS);
                if(!context.getSharedPreferences(INSTALL_PREF,0).edit().clear().commit())return "";
                return installationProof();
            }catch(Exception unavailable){return "";}
        }
    }
    private long stage(String token){synchronized(WRITE_LOCK){volatileToken=token;return ++writeEpoch;}}
    void save(String token){if(!NativeApi.BEARER.matcher(token).matches())return;persist(token,stage(token));}
    void saveAsync(String token){if(!NativeApi.BEARER.matcher(token).matches())return;final long epoch=stage(token);SAVER.execute(()->persist(token,epoch));}
    private void persist(String token,long epoch){
        String data;
        try{data=encrypt(token,ALIAS);}catch(Exception denied){return;} // never erase an earlier encrypted record on a write failure
        synchronized(WRITE_LOCK){if(epoch!=writeEpoch)return;context.getSharedPreferences(PREF,0).edit().putString("session",data).commit();}
    }
    boolean paused(){return context.getSharedPreferences(PREF,0).getBoolean("paused",false);}
    void pause(){synchronized(WRITE_LOCK){clear();context.getSharedPreferences(PREF,0).edit().putBoolean("paused",true).commit();}}
    void resume(){context.getSharedPreferences(PREF,0).edit().remove("paused").apply();}
    void discardBearer(){synchronized(WRITE_LOCK){++writeEpoch;volatileToken="";context.getSharedPreferences(PREF,0).edit().remove("session").commit();}}
    void clear(){synchronized(WRITE_LOCK){discardBearer();context.getSharedPreferences(PREF,0).edit().clear().commit();context.getSharedPreferences(INSTALL_PREF,0).edit().clear().commit();}}
    private String encrypt(String value,String alias)throws Exception{
        if(Build.VERSION.SDK_INT>=23&&!rsaAlias(alias)){
            Cipher c=Cipher.getInstance("AES/GCM/NoPadding");c.init(Cipher.ENCRYPT_MODE,aesKey(alias));
            return Base64.encodeToString(c.getIV(),Base64.NO_WRAP)+":"+Base64.encodeToString(c.doFinal(value.getBytes(StandardCharsets.UTF_8)),Base64.NO_WRAP);
        }
        // Android 5.1: RSA AndroidKeyStore encrypts the 43-byte random secret.
        // There is no insecure SharedPreferences fallback.
        Cipher c=Cipher.getInstance("RSA/ECB/PKCS1Padding");c.init(Cipher.ENCRYPT_MODE,rsaStore(alias).getCertificate(alias).getPublicKey());
        return "rsa:"+Base64.encodeToString(c.doFinal(value.getBytes(StandardCharsets.UTF_8)),Base64.NO_WRAP);
    }
    private String decrypt(String stored,String alias)throws Exception{
        if(stored.isEmpty())return "";
        String[] parts=stored.split(":",-1);if(parts.length!=2)return "";
        Cipher c;
        if("rsa".equals(parts[0])){
            c=Cipher.getInstance("RSA/ECB/PKCS1Padding");c.init(Cipher.DECRYPT_MODE,rsaStore(alias).getKey(alias,null));
        }else{
            if(Build.VERSION.SDK_INT<23)return "";
            c=Cipher.getInstance("AES/GCM/NoPadding");c.init(Cipher.DECRYPT_MODE,aesKey(alias),new GCMParameterSpec(128,Base64.decode(parts[0],Base64.NO_WRAP)));
        }
        String token=new String(c.doFinal(Base64.decode(parts[1],Base64.NO_WRAP)),StandardCharsets.UTF_8);
        return NativeApi.BEARER.matcher(token).matches()?token:"";
    }
    private static synchronized SecretKey aesKey(String alias)throws Exception{
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);
        if(ks.containsAlias(alias))return (SecretKey)ks.getKey(alias,null);
        KeyGenerator generator=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(alias,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT).setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return generator.generateKey();
    }
    private static boolean rsaAlias(String alias)throws Exception{
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);
        return ks.containsAlias(alias)&&ks.getCertificate(alias)!=null;
    }
    private synchronized KeyStore rsaStore(String alias)throws Exception{
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);
        if(!ks.containsAlias(alias)){
            Calendar start=Calendar.getInstance(),end=Calendar.getInstance();end.add(Calendar.YEAR,30);
            KeyPairGenerator generator=KeyPairGenerator.getInstance("RSA","AndroidKeyStore");
            generator.initialize(new KeyPairGeneratorSpec.Builder(context).setAlias(alias).setSubject(new X500Principal("CN=WhoVision"))
                .setSerialNumber(BigInteger.ONE).setStartDate(start.getTime()).setEndDate(end.getTime()).setKeySize(2048).build());
            generator.generateKeyPair();ks.load(null);
        }
        return ks;
    }
}
