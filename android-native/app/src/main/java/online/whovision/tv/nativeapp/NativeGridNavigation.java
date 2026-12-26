package online.whovision.tv.nativeapp;

/** Stable row/column movement independent of Android GridView touch mode. */
final class NativeGridNavigation {
    static final int LEFT=0, RIGHT=1, UP=2, DOWN=3;
    private NativeGridNavigation() {}
    static int next(int position,int count,int columns,int direction) {
        if(count<=0)return -1;
        int n=Math.max(0,Math.min(position,count-1)), cols=Math.max(1,columns);
        switch(direction){
            case LEFT:return n%cols==0?-1:n-1;
            case RIGHT:return n%cols==cols-1||n+1>=count?-1:n+1;
            case UP:return n-cols<0?-1:n-cols;
            case DOWN:
                // Preserve the column, or reach the final item in a partial last row.
                if((n/cols+1)*cols>=count)return -1;
                return Math.min(count-1,n+cols);
            default:return -1;
        }
    }
}
