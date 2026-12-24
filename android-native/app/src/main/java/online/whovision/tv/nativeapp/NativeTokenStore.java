package online.whovision.tv.nativeapp;
import android.content.Context;
import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Same-app device session; API 22 never stores a bearer in plaintext. */
final class NativeTokenStore {
    private static final String ALIAS="wv-native-session-v1", PREF="wv_native_encrypted";
    private final Context context;
    private volatile String volatileToken="";
    private static final Object WRITE_LOCK=new Object();
    private static long writeEpoch;
    private static final java.util.concurrent.ExecutorService SAVER=java.util.concurrent.Executors.newSingleThreadExecutor(r->{Thread t=new Thread(r,"wv-session-save");t.setDaemon(true);return t;});
    NativeTokenStore(Context c){context=c.getApplicationContext();}
    String read(){if(!volatileToken.isEmpty()||Build.VERSION.SDK_INT<23)return volatileToken;
        try{String data=context.getSharedPreferences(PREF,0).getString("session","");if(data.isEmpty())return volatileToken;String[] parts=data.split(":",-1);if(parts.length!=2)return "";Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(parts[0],Base64.NO_WRAP)));String t=new String(cipher.doFinal(Base64.decode(parts[1],Base64.NO_WRAP)),StandardCharsets.UTF_8);return NativeApi.BEARER.matcher(t).matches()?t:"";}catch(Exception denied){clear();return "";}}
    private long stage(String token){synchronized(WRITE_LOCK){volatileToken=token;return ++writeEpoch;}}
    void save(String token){if(!NativeApi.BEARER.matcher(token).matches())return;persist(token,stage(token));}
    /** Verified session is already in memory; key generation/crypto never blocks the UI. */
    void saveAsync(String token){if(!NativeApi.BEARER.matcher(token).matches())return;final long epoch=stage(token);if(Build.VERSION.SDK_INT>=23)SAVER.execute(()->persist(token,epoch));}
    private void persist(String token,long epoch){
        if(Build.VERSION.SDK_INT<23)return;
        String data=null;try{Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.ENCRYPT_MODE,key());data=Base64.encodeToString(cipher.getIV(),Base64.NO_WRAP)+":"+Base64.encodeToString(cipher.doFinal(token.getBytes(StandardCharsets.UTF_8)),Base64.NO_WRAP);}catch(Exception denied){}
        synchronized(WRITE_LOCK){if(epoch!=writeEpoch)return;android.content.SharedPreferences.Editor editor=context.getSharedPreferences(PREF,0).edit();if(data!=null)editor.putString("session",data);else editor.remove("session");editor.commit();}
    }
    boolean paused(){return context.getSharedPreferences(PREF,0).getBoolean("paused",false);}
    void pause(){clear();context.getSharedPreferences(PREF,0).edit().putBoolean("paused",true).apply();}
    void resume(){context.getSharedPreferences(PREF,0).edit().remove("paused").apply();}
    void clear(){synchronized(WRITE_LOCK){++writeEpoch;volatileToken="";context.getSharedPreferences(PREF,0).edit().clear().apply();}}
    private static synchronized SecretKey key()throws Exception{KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);if(ks.containsAlias(ALIAS))return (SecretKey)ks.getKey(ALIAS,null);KeyGenerator generator=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");generator.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT).setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());return generator.generateKey();}
}
