package online.whovision.tv.nativeapp;

import android.content.Context;
import android.graphics.Rect;
import android.view.KeyEvent;
import android.view.View;
import android.widget.GridView;

/**
 * GridView is still the native recycler and accessibility/item-click owner.
 * Its touch-mode selection is not a reliable D-pad cursor on API 22 or on
 * newer TVs after a touch/remote mode change; keep a logical cursor and
 * explicitly map directional keys to the measured grid.
 */
final class NativePosterGrid extends GridView {
    private final boolean remote;
    private int cursor=0;
    private int consumedKey=KeyEvent.KEYCODE_UNKNOWN;
    private int pendingClick=-1;

    NativePosterGrid(Context context,boolean remote) {
        super(context);
        // Sem scrollbar em nenhuma tela: GridView nao passa pelos
        // helpers scrollView()/hScrollView(), entao desliga aqui
        // (nao depender so do tema).
        setVerticalScrollBarEnabled(false);
        setHorizontalScrollBarEnabled(false);
        setFastScrollEnabled(false);
        setOverScrollMode(View.OVER_SCROLL_NEVER);
        this.remote=remote;
        if(remote){
            setFocusable(true);
            setFocusableInTouchMode(true);
            setDescendantFocusability(FOCUS_BLOCK_DESCENDANTS);
            setDrawSelectorOnTop(true);
        }
    }

    @Override public void setSelection(int position){
        if(position>=0)cursor=position;
        super.setSelection(position);
    }

    @Override protected void onFocusChanged(boolean gain,int direction,Rect previous){
        super.onFocusChanged(gain,direction,previous);
        if(remote&&gain&&getCount()>0){
            int selection=getSelectedItemPosition();
            if(selection>=0)cursor=selection;
            setSelection(Math.max(0,Math.min(cursor,getCount()-1)));
        }
    }

    private void clickAt(int position){
        if(position<0||position>=getCount()||!hasFocus())return;
        View child=getChildAt(position-getFirstVisiblePosition());
        if(child!=null)performItemClick(child,position,getItemIdAtPosition(position));
        else post(()->{
            if(!hasFocus()||position>=getCount())return;
            View visible=getChildAt(position-getFirstVisiblePosition());
            if(visible!=null)performItemClick(visible,position,getItemIdAtPosition(position));
        });
    }

    @Override public boolean dispatchKeyEvent(KeyEvent event){
        if(!remote||!hasFocus()||getCount()<=0)return super.dispatchKeyEvent(event);
        int key=event.getKeyCode();
        if(event.getAction()==KeyEvent.ACTION_UP&&key==consumedKey){
            consumedKey=KeyEvent.KEYCODE_UNKNOWN;
            if(pendingClick>=0){int position=pendingClick;pendingClick=-1;clickAt(position);}
            return true;
        }
        if(event.getAction()!=KeyEvent.ACTION_DOWN)return super.dispatchKeyEvent(event);
        if(isInTouchMode())requestFocusFromTouch();
        int selected=cursor>=0&&cursor<getCount()?cursor:getSelectedItemPosition();
        if(selected<0)selected=0;
        int direction=-1, focusDirection=0;
        switch(key){
            case KeyEvent.KEYCODE_DPAD_LEFT:direction=NativeGridNavigation.LEFT;focusDirection=View.FOCUS_LEFT;break;
            case KeyEvent.KEYCODE_DPAD_RIGHT:direction=NativeGridNavigation.RIGHT;focusDirection=View.FOCUS_RIGHT;break;
            case KeyEvent.KEYCODE_DPAD_UP:direction=NativeGridNavigation.UP;focusDirection=View.FOCUS_UP;break;
            case KeyEvent.KEYCODE_DPAD_DOWN:direction=NativeGridNavigation.DOWN;focusDirection=View.FOCUS_DOWN;break;
            case KeyEvent.KEYCODE_DPAD_CENTER:
            case KeyEvent.KEYCODE_ENTER:
            case KeyEvent.KEYCODE_NUMPAD_ENTER:
                consumedKey=key;
                if(event.getRepeatCount()==0){pendingClick=selected;setSelection(selected);}
                return true;
            default:return super.dispatchKeyEvent(event);
        }
        int next=NativeGridNavigation.next(selected,getCount(),getNumColumns(),direction);
        if(next>=0){
            consumedKey=key;
            setSelection(next);
            return true;
        }
        // Boundaries may leave the grid for navigation, the category
        // sidebar/chips (left edge), the live preview actions (right
        // edge) and paging controls. Inside the grid, left/right move
        // cell by cell and never wrap to another row.
        int cols=Math.max(1,getNumColumns());
        boolean edge=direction==NativeGridNavigation.UP
            ||direction==NativeGridNavigation.DOWN
            ||(direction==NativeGridNavigation.LEFT&&selected%cols==0)
            ||(direction==NativeGridNavigation.RIGHT
                &&(selected%cols==cols-1||selected==getCount()-1));
        if(edge){
            View outside=focusSearch(focusDirection);
            if(outside!=null&&outside!=this&&outside.requestFocus()){
                consumedKey=key;
                return true;
            }
        }
        consumedKey=key;
        return true;
    }
}
