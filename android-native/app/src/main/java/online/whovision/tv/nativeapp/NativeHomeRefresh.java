package online.whovision.tv.nativeapp;

/** Main-thread retry budget for pending Home curation and artwork.
 * Visibility pauses the budget rather than restarting it on every redraw. */
final class NativeHomeRefresh {
    private String scope="";
    private int attempts;
    long delay(String current,boolean refreshing,boolean heroRefreshing,boolean visible){
        if(!scope.equals(current)){scope=current;attempts=0;}
        if(!refreshing&&!heroRefreshing){attempts=0;return -1;}
        if(!visible||current.isEmpty()||attempts>=(heroRefreshing?8:3))return -1;
        return attempts<3?4000L:attempts<6?6000L:8000L;
    }
    void dispatched(){attempts++;}
    void reset(){scope="";attempts=0;}
}
