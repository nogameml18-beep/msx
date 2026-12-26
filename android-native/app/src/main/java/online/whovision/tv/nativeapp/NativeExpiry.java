package online.whovision.tv.nativeapp;
import java.text.ParsePosition;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/** Real expiry fields only. Converts seconds/millis/date strings without guessing. */
final class NativeExpiry {
    static long seconds(String raw,TimeZone zone){
        if(raw==null)return 0;String text=raw.trim();if(text.isEmpty())return 0;
        try{long n=Long.parseLong(text);if(n>99999999999L)n/=1000;return n>0?n:0;}catch(NumberFormatException ignored){}
        for(String pattern:new String[]{"dd/MM/yyyy","yyyy-MM-dd","yyyy-MM-dd HH:mm:ss","yyyy-MM-dd'T'HH:mm:ssXXX","yyyy-MM-dd'T'HH:mm:ss'Z'"}){
            SimpleDateFormat fmt;try{fmt=new SimpleDateFormat(pattern,Locale.ROOT);}catch(IllegalArgumentException ignored){continue;}fmt.setLenient(false);fmt.setTimeZone(pattern.endsWith("'Z'")?TimeZone.getTimeZone("UTC"):zone);
            ParsePosition pos=new ParsePosition(0);Date d=fmt.parse(text,pos);if(d!=null&&pos.getIndex()==text.length())return d.getTime()/1000;
        }
        return 0;
    }
    static long days(long expiry,long now){return expiry<=0?Long.MAX_VALUE:Math.max(0,(expiry-now+86399)/86400);}
    static boolean near(long expiry,long now){return expiry>0&&days(expiry,now)<=3;}
    static String remaining(long expiry,long now){if(expiry<now)return "Vencida";long d=days(expiry,now);return d==0?"Vence hoje":d==1?"Vence em 1 dia":"Vence em "+d+" dias";}
    static long earliest(long license,long list){return license<=0?Math.max(0,list):list<=0?license:Math.min(license,list);}
}
