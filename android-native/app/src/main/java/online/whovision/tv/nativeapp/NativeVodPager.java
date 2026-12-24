package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;
/** Cursor-backed data source. Keeps only loaded metadata, never creates one View per catalog item. */
final class NativeVodPager {
    final JSONArray items;
    private int next=-1, pending=-1;
    NativeVodPager(JSONArray first,Object following){items=first==null?new JSONArray():first;next=cursor(following,0);}
    private static int cursor(Object value,int after){if(!(value instanceof Number))return -1;long n=((Number)value).longValue();return n>after&&n<=Integer.MAX_VALUE?(int)n:-1;}
    int take(){if(pending>=0||next<0)return -1;pending=next;return pending;}
    boolean append(int requested,JSONArray rows,Object following){
        if(requested!=pending||requested<0)return false;
        if(rows!=null)for(int i=0;i<rows.length();i++){JSONObject row=rows.optJSONObject(i);if(row!=null)items.put(row);}
        next=cursor(following,requested);pending=-1;return true;
    }
    void fail(int requested){if(pending==requested)pending=-1;}
    boolean more(){return next>=0;}
}
