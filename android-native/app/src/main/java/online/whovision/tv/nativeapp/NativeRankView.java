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
        // Hard clip: the hollow number can never paint outside its own
        // reserved column, over the poster/title, while rails scroll.
        // (canvas.clipRect in onDraw enforces the column bounds)
    }
    @Override protected void onDraw(Canvas canvas){
        super.onDraw(canvas);
        // Fit by width first (rank 10 in a narrow column), then height;
        // reserve room for the stroke so no glyph edge leaves the column.
        float stroke=2.2f*density;
        float maxWidth=Math.max(1,getWidth()-stroke*2-2*density);
        paint.setTextSize(Math.min(getHeight()*.68f,getWidth()*1.6f));
        float measured=paint.measureText(number);
        if(measured>maxWidth)paint.setTextSize(paint.getTextSize()*maxWidth/measured);
        canvas.clipRect(0,0,getWidth(),getHeight());
        Paint.FontMetrics metrics=paint.getFontMetrics();
        float x=getWidth()/2f,y=getHeight()/2f-(metrics.ascent+metrics.descent)/2f;
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeJoin(Paint.Join.ROUND);
        // Outline only (hollow number, Netflix-style): never filled and
        // bounded to its own column so it never invades the poster.
        paint.setStrokeWidth(stroke);
        paint.setColor(0xcce7d9ff);
        canvas.drawText(number,x,y,paint);
    }
}
