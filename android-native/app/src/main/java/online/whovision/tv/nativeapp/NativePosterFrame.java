package online.whovision.tv.nativeapp;
import android.content.Context;
import android.widget.FrameLayout;
/** Keeps the web 2:3 poster ratio after GridView measures its real column. */
final class NativePosterFrame extends FrameLayout {
    NativePosterFrame(Context c){super(c);setClipToOutline(true);}
    @Override protected void onMeasure(int widthSpec,int heightSpec){
        int width=MeasureSpec.getSize(widthSpec);
        if(width<=0){super.onMeasure(widthSpec,heightSpec);return;}
        super.onMeasure(MeasureSpec.makeMeasureSpec(width,MeasureSpec.EXACTLY),
            MeasureSpec.makeMeasureSpec(NativeDisplay.posterHeight(width),MeasureSpec.EXACTLY));
    }
}
