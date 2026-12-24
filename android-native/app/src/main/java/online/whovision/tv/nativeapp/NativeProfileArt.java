package online.whovision.tv.nativeapp;

import android.graphics.*;
import android.graphics.drawable.Drawable;

/** Original WhoVision avatars, crisp vector art at any density. */
final class NativeProfileArt extends Drawable {
    private static final int[] COLORS={0xff5935bd,0xff007edb,0xffd9a114,0xff168879,0xffc44d84,0xff405cba};
    private final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
    private final int avatar;
    NativeProfileArt(int avatar){this.avatar=(avatar%COLORS.length+COLORS.length)%COLORS.length;}
    @Override public void draw(Canvas canvas){
        Rect b=getBounds();if(b.isEmpty())return;canvas.save();canvas.translate(b.left,b.top);canvas.scale(b.width()/100f,b.height()/100f);
        int color=COLORS[avatar];p.setShader(new LinearGradient(0,0,100,100,color,blend(color,0xff130c27,.38f),Shader.TileMode.CLAMP));canvas.drawRoundRect(0,0,100,100,9,9,p);p.setShader(null);
        p.setColor(0x24ffffff);canvas.drawCircle(88,14,44,p);canvas.drawCircle(8,102,47,p);
        if(avatar==3||avatar==5){
            p.setColor(0xff162843);canvas.drawRoundRect(14,20,86,78,18,18,p);
            p.setColor(Color.WHITE);canvas.drawCircle(34,47,13,p);canvas.drawCircle(66,47,13,p);
            p.setColor(avatar==3?0xffeed45f:0xff66dcff);canvas.drawCircle(34,47,8,p);canvas.drawCircle(66,47,8,p);
            p.setColor(0xff14213d);canvas.drawCircle(34,47,4,p);canvas.drawCircle(66,47,4,p);
            p.setColor(Color.WHITE);canvas.drawRoundRect(39,66,61,71,3,3,p);
            p.setStrokeWidth(3);canvas.drawLine(50,20,50,12,p);canvas.drawCircle(50,10,3,p);
        }else{
            p.setColor(Color.WHITE);canvas.drawCircle(29,37,6,p);canvas.drawCircle(71,37,6,p);
            p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(4);p.setStrokeCap(Paint.Cap.ROUND);
            Path smile=new Path();smile.moveTo(27,56);smile.quadTo(50,77,73,56);canvas.drawPath(smile,p);p.setStyle(Paint.Style.FILL);
            if(avatar==4){p.setColor(0x55ffffff);canvas.drawOval(8,50,23,59,p);canvas.drawOval(77,50,92,59,p);}
        }
        canvas.restore();
    }
    private static int blend(int a,int b,float t){return Color.rgb((int)(Color.red(a)*(1-t)+Color.red(b)*t),(int)(Color.green(a)*(1-t)+Color.green(b)*t),(int)(Color.blue(a)*(1-t)+Color.blue(b)*t));}
    @Override public void setAlpha(int alpha){p.setAlpha(alpha);invalidateSelf();}
    @Override public void setColorFilter(ColorFilter filter){p.setColorFilter(filter);invalidateSelf();}
    @Override public int getOpacity(){return PixelFormat.TRANSLUCENT;}
}
