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
    String liveOutput(){return NativeRecoveryPolicy.normalize(get("liveOutput","auto"));}
    String liveEngine(){String value=get("liveEngine","auto");return value.matches("auto|exo|vlc|web")?value:"auto";}
    int liveZoom(){try{int value=Integer.parseInt(get("liveZoom","100"));return value==100||value==110||value==120||value==130||value==150?value:100;}catch(Exception ignored){return 100;}}
    void setLiveZoom(int value){if(value==100||value==110||value==120||value==130||value==150)setLiveAspect(value==100?"contain":"manual",value);}
    String liveAspectMode(){return NativeLivePresentation.aspectMode(get("liveAspect",""),cover(),liveZoom());}
    void setLiveAspect(String mode,int zoom){
        if(!("auto".equals(mode)||"contain".equals(mode)||"cover".equals(mode)||"manual".equals(mode)))return;
        int safe="manual".equals(mode)&&(zoom==110||zoom==120||zoom==130||zoom==150)?zoom:100;
        p.edit().putString(key+"liveAspect",mode).putString(key+"fit","cover".equals(mode)?"cover":"contain").putString(key+"liveZoom",String.valueOf(safe)).apply();
    }
    void rememberLive(String playlist,String sourceFormat,String engine,String output){
        if(playlist==null||playlist.length()>100||!engine.matches("exo|vlc|web"))return;
        String memory=key+"liveSuccess|"+playlist+"|"+NativeRecoveryPolicy.normalize(sourceFormat);
        p.edit().putString(memory,engine+"|"+NativeRecoveryPolicy.normalize(output)).putLong(memory+"|at",System.currentTimeMillis()).apply();
    }
    String rememberedLive(String playlist,String sourceFormat){
        String memory=key+"liveSuccess|"+playlist+"|"+NativeRecoveryPolicy.normalize(sourceFormat);
        return System.currentTimeMillis()-p.getLong(memory+"|at",0)<86400000L?p.getString(memory,""):"";
    }
    String vodAudioLanguage(){return NativeTrackLabels.preferenceLanguage(get("vodAudioLanguage",""));}
    void rememberVodAudioLanguage(String language){
        String safe=NativeTrackLabels.preferenceLanguage(language);
        if(safe.isEmpty())p.edit().remove(key+"vodAudioLanguage").apply();else set("vodAudioLanguage",safe);
    }
    String vodSubtitleMode(){return get("vodSubtitleMode","");}
    void rememberVodSubtitleMode(String mode){
        String safe="off".equals(mode)||"auto".equals(mode)?mode:NativeTrackLabels.preferenceLanguage(mode);
        if(safe.isEmpty())p.edit().remove(key+"vodSubtitleMode").apply();else set("vodSubtitleMode",safe);
    }
    int skipOpeningSeconds(){
        try{return NativeEpisodeActions.manualSeconds(Integer.parseInt(get("skipOpening","60")));}
        catch(NumberFormatException invalid){return 60;}
    }
    void setSkipOpeningSeconds(int seconds){set("skipOpening",String.valueOf(NativeEpisodeActions.manualSeconds(seconds)));}
    boolean marathon(){return enabled("marathon");}
    String buffer(){return get("buffer","normal");}
    String liveMode(){return get("liveMode","auto");}
    String liveManual(){return get("liveManual","normal");}
    String liveAuto(){return System.currentTimeMillis()-p.getLong(key+"probeAt",0)<300000?get("liveAuto","normal"):"normal";}
    void recordProbe(double mbps,double rtt){p.edit().putString(key+"liveAuto",recommendation(mbps,rtt)).putLong(key+"probeAt",System.currentTimeMillis()).apply();}
    void recordLiveOutcome(long bitsPerSecond,int stalls,long openingMs){
        if(stalls==0&&bitsPerSecond<=0)return;
        p.edit().putString(key+"liveAuto",NativeRecoveryPolicy.suggestBuffer(bitsPerSecond,stalls,openingMs)).putLong(key+"probeAt",System.currentTimeMillis()).apply();
    }
    String effective(boolean live){return live?("manual".equals(liveMode())?liveManual():liveAuto()):buffer();}
    static String label(String value){return "fast".equals(value)?"Mínimo":"stable".equals(value)?"Alto":"Normal";}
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
