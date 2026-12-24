package online.whovision.tv.nativeapp;
import android.content.Context;
import android.content.SharedPreferences;

/** Real, profile-scoped native counterparts of Web player preferences. */
final class NativePlaybackPrefs {
    private final SharedPreferences p;
    private final String key;
    NativePlaybackPrefs(Context context,String code,String profile){
        p=context.getSharedPreferences("wv_playback_preferences",Context.MODE_PRIVATE);
        key=(code==null?"preview":code)+"|"+(profile==null?"principal":profile)+"|";
    }
    String get(String field,String fallback){return p.getString(key+field,fallback);}
    void set(String field,String value){p.edit().putString(key+field,value).apply();}
    boolean enabled(String field){return p.getBoolean(key+field,false);}
    void setEnabled(String field,boolean on){p.edit().putBoolean(key+field,on).apply();}
    boolean cover(){return "cover".equals(get("fit","contain"));}
    boolean timing(){return enabled("timing");}
    boolean marathon(){return enabled("marathon");}
    String buffer(){return get("buffer","normal");}
    String liveMode(){return get("liveMode","auto");}
    String liveManual(){return get("liveManual","normal");}
    String liveAuto(){return System.currentTimeMillis()-p.getLong(key+"probeAt",0)<300000?get("liveAuto","normal"):"normal";}
    void recordProbe(double mbps,double rtt){p.edit().putString(key+"liveAuto",recommendation(mbps,rtt)).putLong(key+"probeAt",System.currentTimeMillis()).apply();}
    String effective(boolean live){return live?("manual".equals(liveMode())?liveManual():liveAuto()):buffer();}
    static String label(String value){return "fast".equals(value)?"Rápido":"stable".equals(value)?"Estável":"Normal";}
    static String recommendation(double mbps,double rtt){
        if((Double.isNaN(mbps)||Double.isInfinite(mbps))||mbps<=0)return "normal";
        if(mbps<6||rtt>=300)return "stable";
        return mbps>=15&&rtt>0&&rtt<150?"fast":"normal";
    }
    static int[] durations(String profile,boolean live){
        if("fast".equals(profile))return live?new int[]{10000,20000,800,1800}:new int[]{12000,26000,1200,2400};
        if("stable".equals(profile))return new int[]{35000,60000,1800,4000};
        return live?new int[]{20000,35000,1000,2500}:new int[]{20000,60000,1500,3000};
    }
}
