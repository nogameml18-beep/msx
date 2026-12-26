package online.whovision.tv.nativeapp;

import java.util.ArrayList;
import java.util.List;

/** Finite source/engine plan. Provider denial and throttling are terminal, never bypassed. */
final class NativeRecoveryPolicy {
    enum Fault { NETWORK, DECODE, WATCHDOG }
    static final class Candidate {
        final String engine,format;
        Candidate(String engine,String format){this.engine=engine;this.format=format;}
        @Override public String toString(){return engine+"/"+format;}
    }
    private final List<Candidate> plan=new ArrayList<>();private int index,attempts=1;private boolean connectionRetried,stopped;
    NativeRecoveryPolicy(boolean live,boolean xtream,boolean vlc,boolean web,String preferredEngine,String preferredFormat,String actualFormat){
        String format=live&&xtream?normalize(preferredFormat):"auto";
        String initial="vlc".equals(preferredEngine)&&vlc?"vlc":"web".equals(preferredEngine)&&live&&web?"web":"exo";
        add(initial,format);
        if(live&&xtream){
            String originating="auto".equals(format)?normalize(actualFormat):format;
            if("ts".equals(originating))add(initial,"m3u8");else if("m3u8".equals(originating))add(initial,"ts");
            else add(initial,"m3u8");
        }
        if(!"exo".equals(initial))add("exo",format);
        if(vlc&&!"vlc".equals(initial)){
            String actual=normalize(actualFormat);
            if(live&&xtream){String vlcFormat="m3u8".equals(format)||"m3u8".equals(actual)?"ts":format;add("vlc",vlcFormat);}
            else if(!live||!"m3u8".equals(actual))add("vlc",format);
        }
        if(live&&web&&!"web".equals(initial))add("web",format);
    }
    private void add(String engine,String format){for(Candidate c:plan)if(c.engine.equals(engine)&&c.format.equals(format))return;plan.add(new Candidate(engine,format));}
    static String normalize(String value){return "ts".equals(value)?"ts":"m3u8".equals(value)||"hls".equalsIgnoreCase(value)?"m3u8":"auto";}
    static String detectFormat(String url,String hint){
        try{String path=new java.net.URI(url).getPath().toLowerCase(java.util.Locale.ROOT);
            if(path.endsWith(".m3u8"))return "m3u8";if(path.endsWith(".ts"))return "ts";
        }catch(Exception ignored){}
        return normalize(hint);
    }
    static String formatLabel(String value){return "ts".equals(value)?"TS":"m3u8".equals(value)?"HLS":"Automático (origem)";}
    static String suggestBuffer(long downloadBits,int stalls,long openingMs){
        if(stalls>0)return "stable";
        if(downloadBits>=15000000&&openingMs>=0&&openingMs<=2500)return "fast";
        return "normal";
    }
    static boolean denied(int http){return http==401||http==403||http==406||http==429;}
    // HTTP failures happen after a valid catalogue grant; never switch to a
    // different engine or alternate access on explicit provider denial.
    static boolean retryVodHttp(int status,boolean alreadyRetried){
        return !alreadyRetried&&(status==404||status==410||status==408||status==500||status==502||status==503||status==504);
    }
    static boolean chooseVodAlternative(int status){
        return status==404||status==410||status==408||status==500||status==502||status==503||status==504;
    }
    static boolean retryVodHttp(int status,boolean alreadyRetried,long explicitWait){
        return explicitWait<=0&&retryVodHttp(status,alreadyRetried);
    }
    static String vodHttpMessage(int status){
        String prefix="HTTP "+status+" · ";
        if(status==401||status==403||status==406)return prefix+"A fonte recusou o acesso. Volte ao catálogo e confirme a autorização da lista.";
        if(status==429)return prefix+"Limite temporário da fonte. Aguarde antes de tentar novamente.";
        if(status==404||status==410)return prefix+"O conteúdo não está disponível neste endereço agora.";
        if(status==408||status>=500)return prefix+"A fonte está temporariamente indisponível.";
        return prefix+"A fonte não conseguiu atender à reprodução.";
    }
    static long vodRetryDelayMs(String retryAfter){
        // Retry-After can be seconds or a standard HTTP GMT date.
        if(retryAfter==null)return 30000L;
        try{long seconds=Long.parseLong(retryAfter.trim());
            if(seconds>=0)return Math.max(1000L,Math.min(Long.MAX_VALUE/2000L,seconds)*1000L);
        }catch(NumberFormatException ignored){}
        try{java.text.SimpleDateFormat date=new java.text.SimpleDateFormat("EEE, dd MMM yyyy HH:mm:ss zzz",java.util.Locale.US);
            date.setLenient(false);return Math.max(1000L,date.parse(retryAfter.trim()).getTime()-System.currentTimeMillis());
        }catch(Exception ignored){return 30000L;}
    }
    static String liveFailureText(int status,String cause){
        if(status>0)return vodHttpMessage(status);
        if("SOURCE_ENDED".equals(cause))return "A transmissão ao vivo foi encerrada pela fonte.";
        if("WATCHDOG".equals(cause))return "A fonte não iniciou a reprodução no tempo limite.";
        String safe=cause!=null&&cause.matches("[A-Z][A-Z0-9_]{0,70}")?cause:"ERRO_DE_REPRODUCAO";
        return "A fonte não iniciou ou interrompeu a reprodução ("+safe+").";
    }
    Candidate current(){return stopped?null:plan.get(index);}
    Candidate failure(Fault fault,int http){
        if(stopped||denied(http)||attempts>=5){stopped=true;return null;}
        if((fault==Fault.NETWORK||fault==Fault.WATCHDOG)&&!connectionRetried){connectionRetried=true;attempts++;return current();}
        if(++index>=plan.size()){stopped=true;return null;}
        attempts++;return current();
    }
}