package online.whovision.tv.nativeapp;

import org.json.*;
import java.util.HashSet;
import java.util.Locale;

/** Search state tied to a query generation. All changes occur on the UI thread. */
final class NativeSearchState {
    static final String[] KINDS={"live","movie","series"};
    static final String[] LABELS={"Ao vivo","Filmes","Séries"};
    private static final class Section {
        final NativeLiveGroups stations=new NativeLiveGroups();
        final JSONArray vod=new JSONArray();
        final HashSet<String> refs=new HashSet<>(),cursors=new HashSet<>();
        Object next;int total=-1;boolean received,failed,grouped,groupPending;
    }
    private long epoch;private String term="";
    private Section[] sections={new Section(),new Section(),new Section()};
    long start(String value){term=value==null?"":value.trim();sections=new Section[]{new Section(),new Section(),new Section()};return ++epoch;}
    boolean active(long mark){return mark==epoch;}
    String term(){return term;}
    long epoch(){return epoch;}
    JSONArray rows(int i){return i==0?sections[i].stations.items:sections[i].vod;}
    Object next(int i){return sections[i].next;}
    boolean received(int i){return sections[i].received;}
    boolean failed(int i){return sections[i].failed;}
    boolean groupPending(int i){return sections[i].groupPending;}
    private static String key(Object o){return o==null||o==JSONObject.NULL?"":o.toString();}
    boolean accept(long mark,int i,Object requested,JSONObject page){
        if(!active(mark)||page==null)return false;
        Section s=sections[i];
        if(i!=0&&s.received&&requested==null&&s.groupPending){
            if(page.optBoolean("vod_groups_pending")&&!NativeVodGroups.supported(page))return true;
            // Replace this section at offset zero only after the index is
            // ready; old authorized rows remained visible during retries.
            s=sections[i]=new Section();
        }
        if(s.received&&!key(s.next).equals(key(requested)))return false;
        if(i!=0){
            boolean grouped=NativeVodGroups.supported(page);
            if(s.received&&s.grouped!=grouped){
                // Cursor/count semantics changed during a rollout. Keep the
                // accepted section; never mix raw and grouped offsets.
                s.next=null;s.failed=true;return true;
            }
            s.grouped=grouped;s.groupPending=!grouped&&page.optBoolean("vod_groups_pending");
        }
        JSONArray items=page.optJSONArray("items");if(items==null)items=new JSONArray();
        if(i==0)s.stations.add(items);
        else for(int n=0;n<items.length();n++){
            JSONObject row=items.optJSONObject(n);if(row==null||!KINDS[i].equals(row.optString("kind")))continue;
            String ref=s.grouped&&NativeVodGroups.grouped(row)?NativeVodGroups.presentationIdentity(row):NativeVodGroups.rawIdentity(row);
            if(!ref.isEmpty()&&!s.refs.add(ref))continue;
            s.vod.put(row);
        }
        if(i!=0&&page.optInt("total",-1)>=0)s.total=page.optInt("total");
        Object nxt=page.opt("next");String cursor=key(nxt);
        if(cursor.isEmpty()||cursor.equals(key(requested))||!s.cursors.add(cursor))nxt=null;
        s.next=s.groupPending?null:nxt;s.received=true;s.failed=false;return true;
    }
    boolean fail(long mark,int i){if(!active(mark))return false;sections[i].failed=true;return true;}
    String count(int i){
        Section s=sections[i];if(!s.received)return s.failed?"—":"…";
        int n=s.total>=0?s.total:rows(i).length();
        return String.format(Locale.forLanguageTag("pt-BR"),"%,d",n)+(s.groupPending?" itens":s.total<0&&s.next!=null?"+":"");
    }
    static JSONArray remember(JSONArray previous,String term){
        JSONArray result=new JSONArray();String q=term==null?"":term.trim();if(q.isEmpty())return previous==null?result:previous;
        result.put(q);
        if(previous!=null)for(int n=0;n<previous.length()&&result.length()<8;n++){
            String item=previous.optString(n).trim();if(!item.isEmpty()&&!q.equalsIgnoreCase(item))result.put(item);
        }return result;
    }
}