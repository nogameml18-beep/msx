package online.whovision.tv.nativeapp;

import android.net.Uri;
import androidx.media3.common.MediaItem;
import androidx.media3.datasource.ByteArrayDataSource;
import androidx.media3.datasource.DataSource;
import androidx.media3.datasource.DataSpec;
import androidx.media3.datasource.TransferListener;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

/** Player-local in-memory source. Only prevalidated bytes from the exact play
 * grant are attached to MediaItem. Unknown virtual URLs fail closed without DNS.
 * The underlying Media3 data source/policy remains unchanged for actual video.
 */
final class NativeSubtitleDataSource implements DataSource {
    private static final String HOST="wv-subtitles.invalid";
    static final class Store {
        private final LinkedHashMap<String,byte[]> data=new LinkedHashMap<>();
        synchronized List<MediaItem.SubtitleConfiguration> configurations(List<NativeSubtitleSources.Prepared> tracks){
            ArrayList<MediaItem.SubtitleConfiguration> result=new ArrayList<>();
            if(tracks==null)return result;
            for(NativeSubtitleSources.Prepared track:tracks){
                if(!NativeSubtitleSources.valid(track.mime,track.bytes))continue;
                if(result.size()>=NativeSubtitleSources.MAX_TRACKS)break;
                String id="https://"+HOST+"/"+UUID.randomUUID()+(NativeSubtitleSources.VTT.equals(track.mime)?".vtt":".srt");
                data.put(id,track.bytes);
                MediaItem.SubtitleConfiguration.Builder b=new MediaItem.SubtitleConfiguration.Builder(Uri.parse(id)).setMimeType(track.mime);
                if(!track.language.isEmpty())b.setLanguage(track.language);
                if(!track.label.isEmpty())b.setLabel(track.label);
                result.add(b.build());
            }
            while(data.size()>NativeSubtitleSources.MAX_TRACKS*3)data.remove(data.keySet().iterator().next());
            return result;
        }
        synchronized byte[] get(Uri uri){return data.get(uri.toString());}
        synchronized void clear(){data.clear();}
        DataSource.Factory wrap(DataSource.Factory upstream){return ()->new NativeSubtitleDataSource(this,upstream.createDataSource());}
    }
    private final Store store;
    private final DataSource upstream;
    private final ArrayList<TransferListener> listeners=new ArrayList<>();
    private DataSource active;
    private NativeSubtitleDataSource(Store store,DataSource upstream){this.store=store;this.upstream=upstream;}
    @Override public void addTransferListener(TransferListener listener){listeners.add(listener);upstream.addTransferListener(listener);}
    @Override public long open(DataSpec spec)throws IOException{
        if(HOST.equalsIgnoreCase(spec.uri.getHost())){
            byte[] bytes=store.get(spec.uri);if(bytes==null)throw new IOException("Legenda não autorizada nesta sessão");
            active=new ByteArrayDataSource(bytes);for(TransferListener listener:listeners)active.addTransferListener(listener);
        }else active=upstream;
        return active.open(spec);
    }
    @Override public int read(byte[] buffer,int offset,int length)throws IOException{
        if(active==null)throw new IOException("Fonte não aberta");return active.read(buffer,offset,length);
    }
    @Override public Uri getUri(){return active==null?null:active.getUri();}
    @Override public Map<String,List<String>> getResponseHeaders(){return active==null?Collections.emptyMap():active.getResponseHeaders();}
    @Override public void close()throws IOException{try{if(active!=null)active.close();}finally{active=null;}}
}
