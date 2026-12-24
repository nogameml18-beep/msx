package online.whovision.tv.nativeapp;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.view.View;

/** Legible outlined rank, bounded to its own column (including rank 10). */
final class NativeRankView extends View {
    private final String number;
    private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
    private final float density;
    NativeRankView(Context context,int rank){
        super(context);
        density=context.getResources().getDisplayMetrics().density;
        number=String.valueOf(rank);
        paint.setTypeface(Typeface.create("sans-serif-condensed",Typeface.BOLD));
        paint.setTextAlign(Paint.Align.CENTER);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
    }
    @Override protected void onDraw(Canvas canvas){
        super.onDraw(canvas);
        float maxWidth=Math.max(1,getWidth()-4*density);
        paint.setTextSize(getHeight()*.56f);
        float measured=paint.measureText(number);
        if(measured>maxWidth)paint.setTextSize(paint.getTextSize()*maxWidth/measured);
        float x=getWidth()/2f,y=getHeight()-4*density-paint.getFontMetrics().descent;
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeJoin(Paint.Join.ROUND);
        // Outline only (hollow number, Netflix-style): never filled and
        // bounded to its own column so it never invades the poster.
        paint.setStrokeWidth(2.2f*density);
        paint.setColor(0xffc9a6ff);
        canvas.drawText(number,x,y,paint);
    }
}
