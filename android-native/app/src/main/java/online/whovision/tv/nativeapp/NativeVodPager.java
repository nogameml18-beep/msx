package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
/** Cursor-backed data source. Keeps only loaded metadata, never creates one View per catalog item. */
final class NativeVodPager {
    final JSONArray items;
    private final boolean grouped;
    private boolean restartRequired;
    private final java.util.Set<String> groupKeys=new java.util.HashSet<>();
    private int next=-1, pending=-1,warmFirst=-1,warmCount=-1,warmSize=-1;
    NativeVodPager(JSONArray first,Object following){this(first,following,false);}
    NativeVodPager(JSONArray first,Object following,boolean grouped){
        this.grouped=grouped;items=new JSONArray();add(first);next=cursor(following,0);
    }
    boolean groupedContract(){return grouped;}
    boolean sameContract(JSONObject page){return !restartRequired&&grouped==NativeVodGroups.supported(page);}
    private void add(JSONArray rows){
        if(rows==null)return;
        for(int i=0;i<rows.length();i++){
            JSONObject row=rows.optJSONObject(i);if(row==null)continue;
            if(grouped&&NativeVodGroups.grouped(row)&&!groupKeys.add(NativeVodGroups.presentationIdentity(row)))continue;
            items.put(row);
        }
    }
    private static int cursor(Object value,int after){if(!(value instanceof Number))return -1;long n=((Number)value).longValue();return n>after&&n<=Integer.MAX_VALUE?(int)n:-1;}
    int take(){if(pending>=0||next<0)return -1;pending=next;return pending;}
    boolean append(int requested,JSONArray rows,Object following){
        if(requested!=pending||requested<0)return false;
        add(rows);
        next=cursor(following,requested);pending=-1;return true;
    }
    void fail(int requested){if(pending==requested)pending=-1;}
    void stop(int requested){if(pending==requested){pending=-1;next=-1;restartRequired=true;}}
    boolean more(){return next>=0;}
    /** 36-row API windows, three ahead at most. Scroll does not fetch the entire list. */
    boolean shouldWarm(int first,int visible){
        if(visible<=0)return false;
        if(warmSize==items.length()&&warmCount==visible&&Math.abs(first-warmFirst)<Math.max(1,visible/2))return false;
        warmFirst=first;warmCount=visible;warmSize=items.length();return true;
    }
    boolean shouldPrefetch(int first,int visible){
        return more()&&pending<0&&visible>0&&items.length()-(Math.max(0,first)+visible)<108;
    }
}
