package online.whovision.tv.nativeapp;

import org.junit.Test;
import static org.junit.Assert.*;

public class NativeVodVariantSwitchTest {
    private NativeVodVariantSwitch.Source source(String work, String episode, String ref, long duration,
            NativeVodVariantSwitch.Alignment alignment) {
        return new NativeVodVariantSwitch.Source("revision", work, episode,
            episode.isEmpty() ? "movie" : "episode", ref, duration, alignment);
    }
    private final NativeVodVariantSwitch.Source old = source("work", "", "1", 90000,
        NativeVodVariantSwitch.Alignment.UNKNOWN);
    private final NativeVodVariantSwitch.Source same = source("work", "", "2", 90000,
        NativeVodVariantSwitch.Alignment.EXACT);
    private final NativeVodVariantSwitch.Checkpoint paused = new NativeVodVariantSwitch.Checkpoint(12000,90000,1.5f,false);

    @Test public void identityAndDurationDoNotInventAlignment() {
        assertEquals(NativeVodVariantSwitch.Resume.SAME_POSITION,
            NativeVodVariantSwitch.recommendation(old,same,90000));
        assertEquals(NativeVodVariantSwitch.Resume.CONFIRM,
            NativeVodVariantSwitch.recommendation(old,source("work","","3",90000,
                NativeVodVariantSwitch.Alignment.UNKNOWN),90000));
        assertEquals(NativeVodVariantSwitch.Resume.RESTART,
            NativeVodVariantSwitch.recommendation(old,source("work","","4",80000,
                NativeVodVariantSwitch.Alignment.EXACT),90000));
        assertEquals(NativeVodVariantSwitch.Resume.RESTART,
            NativeVodVariantSwitch.recommendation(old,source("work","","4",90000,
                NativeVodVariantSwitch.Alignment.DISTINCT),90000));
        assertFalse(old.sameWork(source("unrelated","","2",90000,NativeVodVariantSwitch.Alignment.EXACT)));
        assertFalse(source("work","S01E01","1",90000,NativeVodVariantSwitch.Alignment.UNKNOWN)
            .sameWork(source("work","S01E02","2",90000,NativeVodVariantSwitch.Alignment.EXACT)));
        assertFalse(old.sameWork(new NativeVodVariantSwitch.Source("newrev","work","","movie","2",90000,
            NativeVodVariantSwitch.Alignment.EXACT)));
    }
    @Test public void confirmationAndForeignCandidateAreRejected() {
        try {
            new NativeVodVariantSwitch(1,old,same,NativeVodVariantSwitch.Resume.CONFIRM,paused);
            fail("Explicit choice required");
        } catch (IllegalArgumentException expected) {}
        try {
            new NativeVodVariantSwitch(1,old,source("foreign","","2",90000,NativeVodVariantSwitch.Alignment.EXACT),
                NativeVodVariantSwitch.Resume.SAME_POSITION,paused);
            fail("Different work rejected");
        } catch (IllegalArgumentException expected) {}
    }
    @Test public void authorizesBeforePrepareAndCommitsOnlyMatchingFrameAndReady() {
        NativeVodVariantSwitch tx = new NativeVodVariantSwitch(7,old,same,NativeVodVariantSwitch.Resume.SAME_POSITION,paused);
        assertFalse(tx.rendered(7,same));
        assertFalse(tx.authorized(6,same,paused));
        assertFalse(tx.authorized(7,old,paused));
        NativeVodVariantSwitch.Checkpoint latest = new NativeVodVariantSwitch.Checkpoint(14000,90000,1.5f,true);
        assertTrue(tx.authorized(7,same,latest));
        assertEquals(14000,tx.position());
        assertEquals(1.5f,tx.checkpoint().speed,0f);
        assertTrue(tx.checkpoint().play);
        assertFalse(tx.rendered(7,old));
        assertFalse(tx.ready(7,same,90000,0,true));
        assertFalse(tx.rendered(7,same));
        assertEquals(NativeVodVariantSwitch.Phase.PREPARING,tx.phase());
        assertTrue(tx.ready(7,same,90000,14000,true));
        assertEquals(NativeVodVariantSwitch.Phase.COMMITTED,tx.phase());
        assertFalse(tx.failed(7,same));
    }
    @Test public void failedAuthorizationKeepsOldPlaybackAndCannotCommit() {
        NativeVodVariantSwitch tx = new NativeVodVariantSwitch(8,old,same,NativeVodVariantSwitch.Resume.SAME_POSITION,paused);
        assertTrue(tx.failed(8,same));
        assertEquals(NativeVodVariantSwitch.Phase.REJECTED,tx.phase());
        assertFalse(tx.authorized(8,same,paused));
        assertFalse(tx.rendered(8,same));
    }
    @Test public void actualDurationMismatchRollsBackWithCheckpoint() {
        NativeVodVariantSwitch tx = new NativeVodVariantSwitch(9,old,same,NativeVodVariantSwitch.Resume.SAME_POSITION,paused);
        assertTrue(tx.authorized(9,same,paused));
        assertFalse(tx.ready(9,same,80000,12000,true));
        assertEquals(NativeVodVariantSwitch.Phase.ROLLBACK_AUTHORIZING,tx.phase());
        assertFalse(tx.rendered(9,same));
        assertTrue(tx.rollbackAuthorized(9,old));
        assertEquals(12000,tx.position());
        assertFalse(tx.checkpoint().play);
        assertEquals(1.5f,tx.checkpoint().speed,0f);
        assertFalse(tx.ready(9,old,90000,12000,true));
        assertTrue(tx.rendered(9,old));
        assertEquals(NativeVodVariantSwitch.Phase.RESTORED,tx.phase());
    }
    @Test public void decodeOrTimeoutRollbackCanFailHonestly() {
        NativeVodVariantSwitch tx = new NativeVodVariantSwitch(10,old,same,NativeVodVariantSwitch.Resume.RESTART,paused);
        assertTrue(tx.authorized(10,same,paused));
        assertEquals(0,tx.position());
        assertTrue(tx.failed(10,same));
        assertEquals(12000,tx.position());
        assertTrue(tx.failed(10,old));
        assertEquals(NativeVodVariantSwitch.Phase.FAILED,tx.phase());
    }
    @Test public void separateLegendadoLabelDoesNotPretendRemovableTextTrack() {
        assertTrue(NativeVodVariantSwitch.subtitleNotice("legendado",0).contains("não ser removíveis"));
        assertEquals("",NativeVodVariantSwitch.subtitleNotice("legendado",1));
        assertEquals("",NativeVodVariantSwitch.subtitleNotice("unknown",0));
    }
}
