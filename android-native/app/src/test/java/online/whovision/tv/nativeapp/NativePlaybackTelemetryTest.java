package online.whovision.tv.nativeapp;
import org.junit.Test;
import static org.junit.Assert.*;
public class NativePlaybackTelemetryTest {
 @Test public void startupCountsOnlyFirstDecodedFrameAndPlayingTimeExcludesStalls(){
   NativePlaybackTelemetry t=new NativePlaybackTelemetry();t.reset(1000,"ExoPlayer","TS");
   t.state(1200,true,false);assertEquals(-1,t.openingMs());
   t.frame(1700);assertEquals(700,t.openingMs());t.state(1700,false,true);
   t.state(3700,true,false);t.state(3800,true,false);assertEquals(1,t.stalls());
   t.state(4700,false,true);assertEquals(3000,t.playingMs(5700));
   t.frame(5000);assertEquals(700,t.openingMs());
 }
 @Test public void transferAndReconnectAreObservedAndUnknownIsNotZero(){
   NativePlaybackTelemetry t=new NativePlaybackTelemetry();t.reset(0,"ExoPlayer","HLS");
   assertEquals(-1,t.downloadBps(1));t.transfer(1000,1000000,1000);assertEquals(8000000,t.downloadBps(1500));assertEquals(-1,t.downloadBps(13000));
   t.dropped(3);t.dropped(2);assertEquals(5,t.droppedFrames());t.retry(2000,"ExoPlayer","TS",true);assertEquals(2,t.attempts());assertEquals(1,t.reconnects());assertEquals(1,t.watchdogs());assertEquals("ExoPlayer · HLS → ExoPlayer · TS",t.attemptLog());
 }
}