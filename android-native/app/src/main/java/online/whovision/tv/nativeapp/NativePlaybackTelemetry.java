package online.whovision.tv.nativeapp;

import java.util.ArrayList;
import java.util.List;

/** Per-content measurements from decoder/frame/transfer callbacks; no invented values. */
final class NativePlaybackTelemetry {
    private long started,firstFrame=-1,playingStart=-1,playingTotal,transferAt=-1,down=-1;
    private boolean buffering,recoveringFrame;private int stalls,dropped,reconnects,watchdogs;
    private final List<String> attempts=new ArrayList<>();
    void reset(long now,String engine,String format){started=now;firstFrame=-1;playingStart=-1;playingTotal=0;transferAt=-1;down=-1;buffering=recoveringFrame=false;stalls=dropped=reconnects=watchdogs=0;attempts.clear();record(engine,format);}
    void state(long now,boolean bufferingNow,boolean playingNow){
        if(playingStart>=0&&!playingNow){playingTotal+=Math.max(0,now-playingStart);playingStart=-1;}
        if(firstFrame>=0&&playingNow&&playingStart<0)playingStart=now;
        if(firstFrame>=0&&bufferingNow&&!buffering&&!recoveringFrame)stalls++;if(playingNow)recoveringFrame=false;
        buffering=bufferingNow;
    }
    boolean frame(long now){if(firstFrame>=0)return false;firstFrame=now;return true;}
    long openingMs(){return firstFrame<0?-1:Math.max(0,firstFrame-started);}
    long playingMs(long now){return playingTotal+(playingStart<0?0:Math.max(0,now-playingStart));}
    void transfer(long now,long bytes,int elapsedMs){if(bytes>0&&elapsedMs>0){down=Math.round(bytes*8000d/elapsedMs);transferAt=now;}}
    long downloadBps(long now){return transferAt>=0&&now-transferAt<=10000?down:-1;}
    void dropped(int count){if(count>0)dropped+=count;}
    int droppedFrames(){return dropped;}
    int stalls(){return stalls;}
    void retry(long now,String engine,String format,boolean watchdog){state(now,false,false);recoveringFrame=true;transferAt=-1;down=-1;reconnects++;if(watchdog)watchdogs++;record(engine,format);}
    private void record(String engine,String format){if(attempts.size()<6)attempts.add((engine==null?"—":engine)+" · "+(format==null?"—":format));}
    int reconnects(){return reconnects;}
    int watchdogs(){return watchdogs;}
    int attempts(){return attempts.size();}
    String attemptLog(){StringBuilder b=new StringBuilder();for(String a:attempts){if(b.length()>0)b.append(" → ");b.append(a);}return b.toString();}
}