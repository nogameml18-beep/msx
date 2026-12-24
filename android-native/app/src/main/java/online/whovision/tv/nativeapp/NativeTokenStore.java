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
    private String volatileToken="";
    NativeTokenStore(Context c){context=c.getApplicationContext();}
    String read(){if(Build.VERSION.SDK_INT<23)return volatileToken;
        try{String data=context.getSharedPreferences(PREF,0).getString("session","");if(data.isEmpty())return volatileToken;String[] parts=data.split(":",-1);if(parts.length!=2)return "";Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(parts[0],Base64.NO_WRAP)));String t=new String(cipher.doFinal(Base64.decode(parts[1],Base64.NO_WRAP)),StandardCharsets.UTF_8);return NativeApi.BEARER.matcher(t).matches()?t:"";}catch(Exception denied){clear();return "";}}
    void save(String token){if(!NativeApi.BEARER.matcher(token).matches())return;volatileToken=token;if(Build.VERSION.SDK_INT<23)return;try{Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.ENCRYPT_MODE,key());String data=Base64.encodeToString(cipher.getIV(),Base64.NO_WRAP)+":"+Base64.encodeToString(cipher.doFinal(token.getBytes(StandardCharsets.UTF_8)),Base64.NO_WRAP);context.getSharedPreferences(PREF,0).edit().putString("session",data).apply();}catch(Exception denied){context.getSharedPreferences(PREF,0).edit().clear().apply();}}
    boolean paused(){return context.getSharedPreferences(PREF,0).getBoolean("paused",false);}
    void pause(){clear();context.getSharedPreferences(PREF,0).edit().putBoolean("paused",true).apply();}
    void resume(){context.getSharedPreferences(PREF,0).edit().remove("paused").apply();}
    void clear(){volatileToken="";context.getSharedPreferences(PREF,0).edit().clear().apply();}
    private SecretKey key()throws Exception{KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);if(ks.containsAlias(ALIAS))return (SecretKey)ks.getKey(ALIAS,null);KeyGenerator generator=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");generator.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT).setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());return generator.generateKey();}
}
