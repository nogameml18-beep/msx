package online.whovision.tv.nativeapp;

import android.content.Context;
import android.view.MotionEvent;
import android.view.ViewConfiguration;
import android.widget.FrameLayout;

/** Horizontal gestures intercept the hero's children; vertical scrolling remains with the parent. */
final class NativeHeroSwipe extends FrameLayout {
    interface Swipe { void move(int delta); }
    private final Swipe action;
    private final float slop,density;
    private float x,y;
    private boolean dragging;
    NativeHeroSwipe(Context context,Swipe action){
        super(context);this.action=action;density=getResources().getDisplayMetrics().density;
        slop=Math.max(ViewConfiguration.get(context).getScaledTouchSlop(),12*density);
        setClickable(action!=null);
    }
    private void start(MotionEvent event){x=event.getX();y=event.getY();dragging=false;}
    private boolean horizontal(MotionEvent event){
        return Math.abs(event.getX()-x)>slop&&Math.abs(event.getX()-x)>Math.abs(event.getY()-y)*1.2f;
    }
    private void capture(){dragging=true;getParent().requestDisallowInterceptTouchEvent(true);}
    @Override public boolean onInterceptTouchEvent(MotionEvent event){
        if(action==null)return super.onInterceptTouchEvent(event);
        if(event.getActionMasked()==MotionEvent.ACTION_DOWN){start(event);return false;}
        if(event.getActionMasked()==MotionEvent.ACTION_MOVE&&horizontal(event)){capture();return true;}
        return false;
    }
    @Override public boolean onTouchEvent(MotionEvent event){
        if(action==null)return super.onTouchEvent(event);
        switch(event.getActionMasked()){
        case MotionEvent.ACTION_DOWN:start(event);return true;
        case MotionEvent.ACTION_MOVE:if(!dragging&&horizontal(event))capture();return true;
        case MotionEvent.ACTION_UP:
            int delta=NativeParity.heroSwipeDelta((event.getX()-x)/density,(event.getY()-y)/density);
            boolean move=dragging&&delta!=0;dragging=false;getParent().requestDisallowInterceptTouchEvent(false);
            if(move)action.move(delta);else performClick();return true;
        case MotionEvent.ACTION_CANCEL:dragging=false;getParent().requestDisallowInterceptTouchEvent(false);return true;
        default:return true;
        }
    }
    @Override public boolean performClick(){super.performClick();return true;}
}
