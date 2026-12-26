package online.whovision.tv.nativeapp;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.StateListDrawable;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;

/** Premium native OTA presentation; keeps Android's own installer and permissions untouched. */
final class NativeUpdateDialog {
    private static final int PANEL=0xff171222,EDGE=0xff503461,PURPLE=0xff8d49e4,WHITE=0xfffaf7ff,MUTED=0xffc4b9d3;
    private final Activity activity;
    final AlertDialog dialog;
    private final TextView title,description,version,extra,percent,transfer;
    private final ProgressBar bar;
    private NativeUpdatePresentation.Stage stage;

    NativeUpdateDialog(Activity context,NativeUpdatePresentation.Stage initial,String current,String next,
                       long total,String notes,String message,String positive,String negative,
                       Runnable yes,Runnable no){
        activity=context;stage=initial;
        LinearLayout body=new LinearLayout(context);body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(22),dp(18),dp(22),dp(8));
        TextView brand=text("WhoVision",25,WHITE,true);
        SpannableString logo=new SpannableString("WhoVision");
        logo.setSpan(new ForegroundColorSpan(0xffbd8aff),3,9,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        brand.setText(logo);body.addView(brand);
        TextView caption=text("ATUALIZAÇÃO DO APLICATIVO",11,0xffbd9be7,true);
        add(body,caption,3);
        title=text(NativeUpdatePresentation.title(stage),22,WHITE,true);add(body,title,12);
        description=text(NativeUpdatePresentation.detail(stage),14,MUTED,false);
        version=text("",13,WHITE,true);
        String from=NativeUpdatePresentation.displayVersion(current),to=NativeUpdatePresentation.displayVersion(next);
        if(!to.isEmpty())version.setText("Versão  "+to+(stage==NativeUpdatePresentation.Stage.OFFER&&!from.isEmpty()?"\nInstalada  "+from:""));
        extra=text("",14,MUTED,false);
        String content=stage==NativeUpdatePresentation.Stage.OFFER?NativeUpdatePresentation.notes(notes):message;
        if(stage==NativeUpdatePresentation.Stage.OFFER&&total>0){
            String tail="Download  "+NativeUpdatePresentation.size(total)+" · Prévia privada";
            content=content==null||content.isEmpty()?tail:tail+"\n\n"+content;
        }
        if(content!=null&&!content.trim().isEmpty())extra.setText(content);
        percent=text("",30,WHITE,true);add(body,percent,14);
        bar=new ProgressBar(context,null,android.R.attr.progressBarStyleHorizontal);
        bar.setMax(100);bar.setProgressTintList(ColorStateList.valueOf(PURPLE));bar.setProgressBackgroundTintList(ColorStateList.valueOf(0xff322642));
        bar.setIndeterminateTintList(ColorStateList.valueOf(0xffb381ff));
        LinearLayout.LayoutParams progress=new LinearLayout.LayoutParams(-1,dp(8));progress.topMargin=dp(5);body.addView(bar,progress);
        transfer=text("",13,MUTED,false);add(body,transfer,6);
        // Keep the live percent/bar above secondary text, even on short TV landscapes.
        add(body,description,5);
        boolean priority=stage==NativeUpdatePresentation.Stage.ERROR||stage==NativeUpdatePresentation.Stage.NOTICE;
        if(priority&&content!=null&&!content.trim().isEmpty())add(body,extra,9);
        if(!to.isEmpty())add(body,version,10);
        if(!priority&&content!=null&&!content.trim().isEmpty())add(body,extra,9);
        ScrollView scroll=new BoundedScroll(context);scroll.setFillViewport(false);scroll.setVerticalScrollBarEnabled(false);scroll.setFocusable(true);
        scroll.addView(body,new ScrollView.LayoutParams(-1,-2));
        AlertDialog.Builder builder=new AlertDialog.Builder(context).setView(scroll)
            .setCancelable(true);
        if(positive!=null)builder.setPositiveButton(positive,(d,w)->{if(yes!=null)yes.run();});
        if(negative!=null)builder.setNegativeButton(negative,(d,w)->{if(no!=null)no.run();});
        builder.setOnCancelListener(d->{if(no!=null)no.run();});
        dialog=builder.create();
        update(stage,0,total);
    }
    void show(){
        dialog.show();dialog.setCanceledOnTouchOutside(false);Window win=dialog.getWindow();
        if(win!=null){
            int width=activity.getResources().getDisplayMetrics().widthPixels;
            win.setBackgroundDrawable(shape(PANEL,20,EDGE));
            win.setLayout(Math.max(1,Math.min(dp(540),width-dp(32))),ViewGroup.LayoutParams.WRAP_CONTENT);
        }
        style(dialog.getButton(AlertDialog.BUTTON_POSITIVE),true);
        Button negative=dialog.getButton(AlertDialog.BUTTON_NEGATIVE);style(negative,false);
        // Default to the non-destructive choice on a television.
        if(negative!=null&&NativeStartupIntro.television(activity)){
            negative.setFocusableInTouchMode(true);negative.requestFocus();
        }
    }
    void update(NativeUpdatePresentation.Stage next,long received,long total){
        if(stage!=next){stage=next;title.setText(NativeUpdatePresentation.title(stage));description.setText(NativeUpdatePresentation.detail(stage));}
        boolean dl=stage==NativeUpdatePresentation.Stage.DOWNLOAD,verify=stage==NativeUpdatePresentation.Stage.VERIFY;
        int value=dl?NativeUpdatePresentation.percent(received,total):-1;
        percent.setVisibility(dl&&value>=0?View.VISIBLE:View.GONE);
        if(dl&&value>=0)percent.setText(value+"%");
        bar.setVisibility(dl||verify?View.VISIBLE:View.GONE);
        bar.setIndeterminate(verify||dl&&value<0);
        if(dl&&value>=0)bar.setProgress(value);
        transfer.setVisibility(dl?View.VISIBLE:View.GONE);
        if(dl)transfer.setText(NativeUpdatePresentation.size(received)+(total>0?" de "+NativeUpdatePresentation.size(total):" recebidos"));
    }
    private TextView text(String s,int sp,int color,boolean bold){
        TextView t=new TextView(activity);t.setText(s);t.setTextSize(sp);t.setTextColor(color);
        if(bold)t.setTypeface(Typeface.DEFAULT,Typeface.BOLD);
        t.setLineSpacing(dp(2),1f);return t;
    }
    private void add(LinearLayout group,View child,int top){
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.topMargin=dp(top);group.addView(child,lp);
    }
    private int dp(float v){return Math.round(v*activity.getResources().getDisplayMetrics().density);}
    private GradientDrawable shape(int fill,int radius,int border){
        GradientDrawable g=new GradientDrawable();g.setColor(fill);g.setCornerRadius(dp(radius));g.setStroke(dp(1),border);return g;
    }
    private void style(Button b,boolean primary){
        if(b==null)return;
        b.setAllCaps(false);b.setTextColor(WHITE);b.setTextSize(14);b.setMinHeight(dp(48));b.setMinimumHeight(dp(48));
        b.setPadding(dp(14),dp(8),dp(14),dp(8));b.setFocusable(true);
        b.setFocusableInTouchMode(false);
        StateListDrawable bg=new StateListDrawable();
        bg.addState(new int[]{android.R.attr.state_focused},shape(primary?0xff9e5cf4:0xff583979,11,WHITE));
        bg.addState(new int[]{android.R.attr.state_pressed},shape(0xff7542be,11,0xffdec6ff));
        bg.addState(new int[]{},shape(primary?0xff6d31c1:0xff2b2039,11,primary?0xffa164f6:EDGE));b.setBackground(bg);
        // A focused TV row must still accept an ordinary first touchscreen tap.
        b.setOnTouchListener((v,e)->{if(e.getActionMasked()==android.view.MotionEvent.ACTION_DOWN&&!v.isFocused()&&v.isFocusableInTouchMode())v.setFocusableInTouchMode(false);return false;});
    }
    private final class BoundedScroll extends ScrollView {
        BoundedScroll(Context c){super(c);}
        @Override protected void onMeasure(int width,int height){
            int available=Math.max(dp(90),activity.getResources().getDisplayMetrics().heightPixels-dp(136));
            int mode=View.MeasureSpec.getMode(height),requested=View.MeasureSpec.getSize(height);
            int cap=mode==View.MeasureSpec.UNSPECIFIED?available:Math.min(available,requested);
            super.onMeasure(width,View.MeasureSpec.makeMeasureSpec(cap,View.MeasureSpec.AT_MOST));
        }
    }
}
