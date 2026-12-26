package online.whovision.tv.nativeapp;
import org.junit.Test;
import static org.junit.Assert.*;

public class NativeGridNavigationTest {
    @Test public void deterministicRemoteMovesAcrossTvColumns(){
        for(int columns:new int[]{4,6,7}){
            int count=24;
            int pos=NativeGridNavigation.next(0,count,columns,NativeGridNavigation.RIGHT);assertEquals(1,pos);
            pos=NativeGridNavigation.next(pos,count,columns,NativeGridNavigation.DOWN);assertEquals(columns+1,pos);
            pos=NativeGridNavigation.next(pos,count,columns,NativeGridNavigation.LEFT);assertEquals(columns,pos);
            pos=NativeGridNavigation.next(pos,count,columns,NativeGridNavigation.UP);assertEquals(0,pos);
        }
    }
    @Test public void noWrapOrOutOfRangeAndHandlesPartialLastRows(){
        assertEquals(-1,NativeGridNavigation.next(0,11,4,NativeGridNavigation.LEFT));
        assertEquals(-1,NativeGridNavigation.next(3,11,4,NativeGridNavigation.RIGHT));
        assertEquals(10,NativeGridNavigation.next(7,11,4,NativeGridNavigation.DOWN));
        assertEquals(-1,NativeGridNavigation.next(10,11,4,NativeGridNavigation.DOWN));
        assertEquals(-1,NativeGridNavigation.next(0,0,4,NativeGridNavigation.RIGHT));
    }
}
