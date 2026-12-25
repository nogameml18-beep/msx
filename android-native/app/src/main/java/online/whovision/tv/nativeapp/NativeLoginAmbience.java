package online.whovision.tv.nativeapp;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.os.SystemClock;
import android.provider.Settings;
import android.view.View;

/** Two native gradient lights, no bitmap, video, network or per-frame allocations. */
final class NativeLoginAmbience extends View {
    private final Paint light=new Paint(Paint.ANTI_ALIAS_FLAG);
    private final boolean motion;
    private final long origin=SystemClock.uptimeMillis();
    private RadialGradient violet,blue;
    private float radius;
    NativeLoginAmbience(Context context,boolean performanceMotion){
        super(context);
        motion=performanceMotion&&Settings.Global.getFloat(context.getContentResolver(),Settings.Global.ANIMATOR_DURATION_SCALE,1f)>0f;
        setFocusable(false);setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
    }
    @Override protected void onSizeChanged(int w,int h,int oldw,int oldh){
        radius=Math.max(w,h)*.74f;
        if(radius<=0)return;
        violet=new RadialGradient(0,0,radius,new int[]{0xb34c238c,0x6023144b,0x00080810},null,Shader.TileMode.CLAMP);
        blue=new RadialGradient(0,0,radius*.8f,new int[]{0x6443388c,0x38241355,0x00080810},null,Shader.TileMode.CLAMP);
    }
    @Override protected void onDraw(Canvas canvas){
        super.onDraw(canvas);canvas.drawColor(0xff080810);
        if(violet==null||blue==null)return;
        double t=motion?(SystemClock.uptimeMillis()-origin)/9000.0:0;
        float w=getWidth(),h=getHeight();
        drawLight(canvas,violet,w*(.34f+.19f*(float)Math.sin(t)),h*(.16f+.13f*(float)Math.cos(t)),radius);
        drawLight(canvas,blue,w*(.77f+.16f*(float)Math.cos(t*.71)),h*(.79f+.11f*(float)Math.sin(t*.82)),radius*.8f);
        if(motion&&getWindowVisibility()==VISIBLE&&isShown()&&hasWindowFocus())postInvalidateDelayed(50);
    }
    private void drawLight(Canvas canvas,RadialGradient shader,float x,float y,float r){
        int save=canvas.save();canvas.translate(x,y);light.setShader(shader);canvas.drawCircle(0,0,r,light);canvas.restoreToCount(save);
    }
    @Override public void onWindowFocusChanged(boolean focused){super.onWindowFocusChanged(focused);if(focused)invalidate();}
    @Override protected void onWindowVisibilityChanged(int visibility){super.onWindowVisibilityChanged(visibility);if(visibility==VISIBLE)invalidate();}
}
