package online.whovision.tv.nativeapp;

import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;

/** Android Views equivalent of the published /tv mobile SVG/icon palette.
 *  No platform-dependent glyphs, WebView, or copied bitmap UI. */
final class NativeWebIcon extends Drawable {
    private final String kind;
    private final int color;
    private final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
    NativeWebIcon(String kind,int color){this.kind=kind;this.color=color;}
    private void line(Canvas c,float x1,float y1,float x2,float y2){c.drawLine(x1,y1,x2,y2,p);}
    private void rectangle(Canvas c,float a,float b,float d,float e,float r){c.drawRoundRect(new RectF(a,b,d,e),r,r,p);}
    private void path(Canvas c,float... v){Path path=new Path();path.moveTo(v[0],v[1]);for(int i=2;i<v.length;i+=2)path.lineTo(v[i],v[i+1]);c.drawPath(path,p);}
    private void polygon(Canvas c,float... v){Path path=new Path();path.moveTo(v[0],v[1]);for(int i=2;i<v.length;i+=2)path.lineTo(v[i],v[i+1]);path.close();c.drawPath(path,p);}
    @Override public void draw(Canvas c){
        Rect b=getBounds();float size=Math.min(b.width(),b.height());if(size<=0)return;
        int save=c.save();c.translate(b.exactCenterX()-size/2,b.exactCenterY()-size/2);c.scale(size/24f,size/24f);
        p.setColor(color);p.setStrokeWidth(1.8f);p.setStrokeJoin(Paint.Join.ROUND);p.setStrokeCap(Paint.Cap.ROUND);p.setStyle(Paint.Style.STROKE);
        switch(kind){
            case "search":c.drawCircle(10,10,6.4f,p);line(c,15,15,21,21);break;
            case "settings":c.drawCircle(12,12,6.7f,p);c.drawCircle(12,12,2.3f,p);for(int i=0;i<8;i++){double a=i*Math.PI/4;line(c,12+8*(float)Math.cos(a),12+8*(float)Math.sin(a),12+10.6f*(float)Math.cos(a),12+10.6f*(float)Math.sin(a));}break;
            case "profile":p.setStyle(Paint.Style.FILL);c.drawCircle(12,7,4,p);c.drawRoundRect(new RectF(4,12,20,22),5,5,p);break;
            case "home":path(c,2.5f,11,12,2.8f,21.5f,11);path(c,5,9.8f,5,21,10,21,10,15,14,15,14,21,19,21,19,9.8f);break;
            case "live":rectangle(c,3,6,21,20,2);path(c,8,2,12,6,16,2);polygon(c,10,10,15,13,10,16);break;
            case "movie":rectangle(c,3,2.5f,21,21.5f,1.8f);line(c,7.5f,3,7.5f,21);line(c,16.5f,3,16.5f,21);for(int i=7;i<21;i+=5){line(c,3,i,7.5f,i);line(c,16.5f,i,21,i);}line(c,8,12,16,12);break;
            case "series":rectangle(c,3,6,21,21,2);line(c,7,2.5f,17,2.5f);polygon(c,10,10,15,13.5f,10,17);break;
            case "sport":c.drawCircle(12,12,9.8f,p);polygon(c,12,7,17,10.4f,15,16,9,16,7,10.4f);line(c,12,7,12,2.2f);line(c,17,10.4f,21.2f,8.8f);line(c,15,16,18,20);line(c,9,16,6,20);line(c,7,10.4f,2.8f,8.8f);break;
            case "category":rectangle(c,3,3,21,21,2);line(c,7,8,17,8);line(c,7,12,17,12);line(c,7,16,13,16);break;
            case "sort":line(c,3,6,21,6);line(c,6,12,18,12);line(c,10,18,14,18);break;
            case "info":c.drawCircle(12,12,9.2f,p);line(c,12,11,12,17);p.setStyle(Paint.Style.FILL);c.drawCircle(12,7.2f,1.15f,p);break;
            case "heart":case "heart_on":{Path h=new Path();h.moveTo(12,21);h.cubicTo(9,18,2,13.5f,2,8.5f);h.cubicTo(2,2,9,1,12,6);h.cubicTo(15,1,22,2,22,8.5f);h.cubicTo(22,13.5f,15,18,12,21);h.close();if(kind.endsWith("_on"))p.setStyle(Paint.Style.FILL);c.drawPath(h,p);break;}
            case "star":case "star_on":{float[] pts=new float[20];for(int i=0;i<10;i++){double a=-Math.PI/2+i*Math.PI/5;float r=i%2==0?10:4.5f;pts[2*i]=12+r*(float)Math.cos(a);pts[2*i+1]=12+r*(float)Math.sin(a);}if(kind.endsWith("_on"))p.setStyle(Paint.Style.FILL);polygon(c,pts);break;}
            case "bookmark":case "bookmark_on":if(kind.endsWith("_on"))p.setStyle(Paint.Style.FILL);polygon(c,6,3,18,3,18,21,12,16,6,21);break;
            case "expand":path(c,9,3,3,3,3,9);path(c,15,3,21,3,21,9);path(c,3,15,3,21,9,21);path(c,15,21,21,21,21,15);break;
            case "pip":rectangle(c,2.5f,4,21.5f,20,2);rectangle(c,12,12,19,17.5f,1);break;
            case "zoom":rectangle(c,3,5,21,19,2);path(c,8,8,6,8,6,10);path(c,16,8,18,8,18,10);path(c,6,14,6,16,8,16);path(c,16,16,18,16,18,14);break;
            case "reload":c.drawArc(new RectF(3.5f,3.5f,20.5f,20.5f),-40,290,false,p);path(c,15,3.5f,20.5f,3.5f,20.5f,9);break;
            case "guide":rectangle(c,3,3,21,21,2);line(c,3,8,21,8);line(c,10,8,10,21);line(c,10,14,21,14);break;
            case "program":rectangle(c,3,5,21,21,2);line(c,3,9,21,9);line(c,8,3,8,7);line(c,16,3,16,7);line(c,7,13,17,13);line(c,7,17,14,17);break;
            case "edit":path(c,4,16,15,5,19,9,8,20,4,20,4,16);line(c,13,7,17,11);break;
            case "close":line(c,6,6,18,18);line(c,6,18,18,6);break;
            case "down":path(c,5,9,12,16,19,9);break;
            case "check":path(c,4,12,10,18,21,6);break;
            case "back":path(c,11,5,4,12,11,19);line(c,4,12,21,12);break;
            case "play":p.setStyle(Paint.Style.FILL);polygon(c,7,3,21,12,7,21);break;
            case "pause":p.setStyle(Paint.Style.FILL);rectangle(c,6.5f,3.5f,10.5f,20.5f,0.8f);rectangle(c,13.5f,3.5f,17.5f,20.5f,0.8f);break;
            case "rewind10":case "forward10":{
                boolean rewind=kind.equals("rewind10");
                c.drawArc(new RectF(3.5f,3.5f,20.5f,20.5f),rewind?-92:-88,rewind?285:-285,false,p);
                if(rewind)path(c,7,1.5f,3.4f,6.5f,9.5f,6.5f);
                else path(c,17,1.5f,20.6f,6.5f,14.5f,6.5f);
                p.setStyle(Paint.Style.FILL);p.setTextSize(8f);p.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);p.setTextAlign(Paint.Align.CENTER);c.drawText("10",12,15,p);
                p.setTypeface(android.graphics.Typeface.DEFAULT);break;
            }
            case "audio":path(c,4,9,8,9,13,5,13,19,8,15,4,15,4,9);c.drawArc(new RectF(10,7,19,17),-55,110,false,p);c.drawArc(new RectF(9,3,23,21),-55,110,false,p);break;
            case "subtitle":rectangle(c,2.5f,4.5f,21.5f,19.5f,2);line(c,6,10,11,10);line(c,14,10,18,10);line(c,6,14,10,14);line(c,13,14,18,14);break;
            default:c.drawCircle(12,12,6,p);
        }
        c.restoreToCount(save);
    }
    @Override public void setAlpha(int alpha){p.setAlpha(alpha);invalidateSelf();}
    @Override public void setColorFilter(ColorFilter filter){p.setColorFilter(filter);invalidateSelf();}
    @Override public int getOpacity(){return PixelFormat.TRANSLUCENT;}
}
