package online.whovision.tv.nativeapp;

import org.junit.Test;
import static org.junit.Assert.*;

public final class NativeHomeRefreshTest {
    @Test public void heroOnlyPendingRefreshesEvenWithPopulatedRails(){
        NativeHomeRefresh retry=new NativeHomeRefresh();
        assertEquals(4000L,retry.delay("authorized scope",false,true,true));
        for(int i=0;i<8;i++){
            assertTrue(retry.delay("authorized scope",false,true,true)>=4000L);
            retry.dispatched();
        }
        assertEquals(-1L,retry.delay("authorized scope",false,true,true));
    }

    @Test public void redrawOrBackgroundDoesNotSpendOrResetBudget(){
        NativeHomeRefresh retry=new NativeHomeRefresh();
        for(int i=0;i<10;i++)assertEquals(4000L,retry.delay("same scope",false,true,true));
        retry.dispatched();
        assertEquals(-1L,retry.delay("same scope",false,true,false));
        assertEquals(4000L,retry.delay("same scope",false,true,true));
        for(int i=1;i<8;i++)retry.dispatched();
        assertEquals(-1L,retry.delay("same scope",false,true,true));
        assertEquals(4000L,retry.delay("different scope",false,true,true));
    }

    @Test public void settledPayloadEndsRetryAndClassicColdRetainsBound(){
        NativeHomeRefresh retry=new NativeHomeRefresh();
        for(int i=0;i<3;i++){
            assertTrue(retry.delay("scope",true,false,true)>=4000L);
            retry.dispatched();
        }
        assertEquals(-1L,retry.delay("scope",true,false,true));
        assertEquals(-1L,retry.delay("scope",false,false,true));
        assertEquals(4000L,retry.delay("scope",false,true,true));
    }
}
