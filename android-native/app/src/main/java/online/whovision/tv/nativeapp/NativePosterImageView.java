package online.whovision.tv.nativeapp;

import android.content.Context;
import android.widget.ImageView;

/** Measures actual bounded column width rather than assuming device resolution. */
final class NativePosterImageView extends ImageView {
    NativePosterImageView(Context context){
        super(context);
        // Whole cover, never cropped: letterboxed inside the 2:3 frame.
        setScaleType(ScaleType.FIT_CENTER);
        setClipToOutline(true);
        setAdjustViewBounds(false);
    }
    @Override protected void onMeasure(int widthSpec,int heightSpec){
        int width=MeasureSpec.getSize(widthSpec);
        if(width<=0){super.onMeasure(widthSpec,heightSpec);return;}
        int height=NativeDisplay.posterHeight(width);
        setMeasuredDimension(resolveSize(width,widthSpec),resolveSize(height,heightSpec));
    }
}
