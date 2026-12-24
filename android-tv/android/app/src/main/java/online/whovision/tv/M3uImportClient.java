package online.whovision.tv;

import java.io.IOException;
import java.net.Proxy;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;
import org.json.JSONException;
import okhttp3.Call;
import okhttp3.HttpUrl;
import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;
import okhttp3.ResponseBody;

/**
 * Reads the exact operator-authorised URL over the device connection,
 * then sends only catalog bytes to the fixed WhoVision API. No bearer,
 * grant, session cookie or provider credential is logged or forwarded
 * to an unrelated destination. No provider denial is retried or bypassed.
 */
final class M3uImportClient {
    interface Progress { void update(String phase,long bytes,long total,int count); }
    static final String API="https://tv.whovision.online/api/device/m3u-link/";
    static final MediaType JSON=MediaType.get("application/json; charset=utf-8");
    static final MediaType BINARY=MediaType.get("application/octet-stream");
    private final OkHttpClient source=new OkHttpClient.Builder()
        .dns(M3uNetworkPolicy.PUBLIC_DNS).proxy(Proxy.NO_PROXY)
        .followRedirects(false).followSslRedirects(false).retryOnConnectionFailure(false)
        .connectTimeout(12,TimeUnit.SECONDS).readTimeout(30,TimeUnit.SECONDS).build();
    private final OkHttpClient backend=new OkHttpClient.Builder()
        .followRedirects(false).followSslRedirects(false)
        .connectTimeout(12,TimeUnit.SECONDS).readTimeout(30,TimeUnit.SECONDS)
        .writeTimeout(60,TimeUnit.SECONDS).build();
    private volatile boolean cancelled;
    private volatile Call activeSource,activeBackend;
    private String ticket,access;
    private HttpUrl url;
    private long maximum;
    private int chunk;
    private boolean finalized;

    static boolean validGrant(String grant) {return grant!=null&&grant.matches("[A-Za-z0-9_-]{43}");}
    private static final class BackendBusy extends IOException {
        final long delay;
        BackendBusy(String header){
            super("Catálogo processando blocos.");
            long seconds=1;
            try{seconds=Long.parseLong(header);}catch(Exception ignored){}
            delay=Math.max(1,Math.min(5,seconds))*1000;
        }
    }
    private JSONObject json(Request request) throws IOException {
        if(cancelled)throw new IOException("Importação cancelada.");
        Call call=backend.newCall(request);activeBackend=call;
        try(Response response=call.execute()){
            if(response.code()==503 && request.url().encodedPath().endsWith("/chunk"))throw new BackendBusy(response.header("Retry-After"));
            if(!response.isSuccessful())throw new IOException("WhoVision recusou a operação (HTTP "+response.code()+").");
            try{
                ResponseBody b=response.body();
                if(b==null)throw new IOException("Resposta indisponível.");
                // Backend result is small; limit bytes before JSON parsing.
                java.io.InputStream stream=b.byteStream();
                byte[] bytes=new byte[32769];int at=0;
                while(at<bytes.length){int n=stream.read(bytes,at,bytes.length-at);if(n<0)break;if(n>0)at+=n;}
                if(at>32768)throw new IOException("Resposta inválida.");
                return new JSONObject(new String(bytes,0,at,java.nio.charset.StandardCharsets.UTF_8));
            }catch(JSONException invalid){throw new IOException("Resposta inválida.");}
        }finally{activeBackend=null;}
    }
    private JSONObject post(String path,JSONObject value)throws IOException {
        return json(new Request.Builder().url(API+path).post(RequestBody.create(value.toString(),JSON)).build());
    }
    private JSONObject credentials()throws JSONException {return new JSONObject().put("ticket",ticket).put("access",access);}
    String open(String grant)throws IOException {
        if(!validGrant(grant))throw new IOException("Autorização inválida ou expirada.");
        try{
            JSONObject info=post("open",new JSONObject().put("grant",grant));
            ticket=info.getString("ticket");access=info.getString("access");
            url=M3uNetworkPolicy.parse(info.getString("url"));
            chunk=info.getInt("chunk_bytes");maximum=info.getLong("max_bytes");
            if(url==null||!validGrant(ticket)||!validGrant(access)||chunk<1024||chunk>4*1024*1024||maximum<=0||maximum>64L*1024*1024*1024)
                throw new IOException("Dados da autorização inválidos.");
            return url.host();
        }catch(JSONException invalid){throw new IOException("Autorização inválida.");}
    }
    boolean isCleartext(){return url!=null&&!url.isHttps();}
    private Response download()throws IOException {
        HttpUrl target=url;
        for(int i=0;i<5;i++){
            if(cancelled)throw new IOException("Importação cancelada.");
            Request request=new Request.Builder().url(target)
                .header("Accept","application/x-mpegURL, application/vnd.apple.mpegurl, text/plain, */*")
                .header("User-Agent","WhoVision-M3U/1.1.8")
                .build();
            Call call=source.newCall(request);activeSource=call;
            Response response=call.execute();
            if(response.isRedirect()){
                HttpUrl next=M3uNetworkPolicy.redirect(target,response.header("Location"));
                response.close();
                if(next==null||i==4)throw new IOException("Redirecionamento da lista inválido.");
                target=next;continue;
            }
            if(response.code()!=200){int code=response.code();response.close();throw new IOException("O provedor recusou a URL (HTTP "+code+").");}
            return response;
        }
        throw new IOException("Redirecionamento da lista inválido.");
    }
    private void push(long offset,byte[] data)throws IOException {
        Request request=new Request.Builder().url(API+"chunk")
            .header("X-WV-Upload-Token",ticket).header("X-WV-Native-Key",access)
            .header("X-WV-Upload-Offset",Long.toString(offset))
            .post(RequestBody.create(data,BINARY)).build();
        // Backend blocks are idempotent for the exact last payload. A lost
        // connection may be repeated once; never re-fetch the provider.
        JSONObject reply;
        long deadline=System.nanoTime()+TimeUnit.MINUTES.toNanos(4);
        boolean retryNetwork=true;
        while(true){
            if(cancelled)throw new IOException("Importação cancelada.");
            try{reply=json(request);break;}
            catch(BackendBusy busy){
                if(System.nanoTime()>=deadline)throw new IOException("O servidor não conseguiu processar os blocos a tempo.");
                try{Thread.sleep(busy.delay);}catch(InterruptedException stop){
                    Thread.currentThread().interrupt();throw new IOException("Importação cancelada.");
                }
            }catch(IOException e){
                if(cancelled||!retryNetwork||e.getMessage()!=null&&e.getMessage().startsWith("WhoVision recusou"))throw e;
                retryNetwork=false;
            }
        }
        if(reply.optLong("received",-1)!=offset+data.length)
            throw new IOException("Confirmação de transferência inválida.");
    }
    int run(Progress progress)throws IOException {
        if(url==null)throw new IOException("Autorização inválida.");
        long begin=System.nanoTime(),total;
        try {
            progress.update("Conectando ao provedor",0,-1,0);
            try(Response response=download()){
                ResponseBody body=response.body();
                if(body==null)throw new IOException("Lista vazia.");
                long expected=body.contentLength();
                total=M3uStreaming.transfer(body.byteStream(),expected,maximum,chunk,(offset,data)->{
                    if(System.nanoTime()-begin>TimeUnit.MINUTES.toNanos(60))
                        throw new IOException("Tempo limite de leitura atingido.");
                    push(offset,data);
                    progress.update("Importando pela conexão do aparelho",offset+data.length,expected,0);
                },()->cancelled);
            }finally{activeSource=null;}
            post("finish",credentials().put("received",total));
            finalized=true;
            progress.update("Indexando catálogo completo",total,total,0);
            long deadline=System.nanoTime()+TimeUnit.MINUTES.toNanos(20);
            while(!cancelled && System.nanoTime()<deadline){
                JSONObject info=post("status",credentials());
                String state=info.optString("state");
                if("ready".equals(state)){
                    int count=info.optInt("count",-1);
                    if(count<=0)throw new IOException("Catálogo não validado.");
                    progress.update("Catálogo disponível nos aparelhos vinculados",total,total,count);
                    return count;
                }
                if("failed".equals(state))throw new IOException("O WhoVision não conseguiu validar o catálogo recebido.");
                try{Thread.sleep(1200);}catch(InterruptedException stop){Thread.currentThread().interrupt();throw new IOException("Importação cancelada.");}
            }
            throw new IOException("A validação continua no servidor. Confira as listas no painel.");
        }catch(JSONException invalid){throw new IOException("Resposta da importação inválida.");}
        finally{if(!finalized)abort();}
    }
    void cancel(){cancelled=true;Call c=activeSource;if(c!=null)c.cancel();c=activeBackend;if(c!=null)c.cancel();}
    void abort(){
        if(ticket==null||access==null||finalized)return;
        try{
            Request req=new Request.Builder().url(API+"abort").post(RequestBody.create(credentials().toString(),JSON)).build();
            try(Response ignored=backend.newCall(req).execute()){}
        }catch(Exception ignored){}
        ticket=null;access=null;
    }
}
