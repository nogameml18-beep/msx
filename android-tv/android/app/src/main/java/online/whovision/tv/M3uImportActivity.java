package online.whovision.tv;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** User-visible, single-purpose native URL reader for a panel-authorised import. */
public class M3uImportActivity extends Activity {
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private final M3uImportClient client=new M3uImportClient();
    private TextView message,detail;
    private Button action,back;
    private ProgressBar progress;
    private boolean running,done;
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        if(state!=null){finish();return;}
        android.net.Uri data=getIntent().getData();
        String grant=data!=null&&"whovision".equals(data.getScheme())&&"m3u-import".equals(data.getHost())
            ?data.getQueryParameter("grant"):null;
        if(!M3uImportClient.validGrant(grant)){finish();return;}
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        LinearLayout content=new LinearLayout(this);content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(28,32,28,24);content.setGravity(Gravity.CENTER_VERTICAL);content.setBackgroundColor(Color.rgb(11,10,18));
        TextView title=new TextView(this);title.setText("WhoVision • Importar URL");title.setTextSize(26);title.setTextColor(Color.rgb(187,133,255));
        message=new TextView(this);message.setText("Confirmando autorização do painel…");message.setTextSize(22);message.setTextColor(Color.WHITE);
        detail=new TextView(this);detail.setTextSize(16);detail.setTextColor(Color.LTGRAY);detail.setPadding(0,16,0,16);
        progress=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);progress.setIndeterminate(true);progress.setMax(100);
        action=new Button(this);action.setText("Importar URL");action.setEnabled(false);
        back=new Button(this);back.setText("Cancelar");
        content.addView(title);content.addView(message);content.addView(detail);content.addView(progress);content.addView(action);content.addView(back);setContentView(content);
        back.setOnClickListener(v->close());
        action.setOnClickListener(v->{if(done){startActivity(new Intent(this,MainActivity.class));finish();return;}if(!running)startImport();});
        worker.execute(()->{
            try{
                String host=client.open(grant);
                runOnUiThread(()->{if(!isFinishing()){
                    message.setText("Leia a lista autorizada");detail.setText("Servidor: "+host+
                        (client.isCleartext()?"\nEsta origem usa HTTP sem criptografia até o provedor.":"")+
                        "\nO catálogo será sincronizado para o aparelho definido no painel.");
                    action.setEnabled(true);action.requestFocus();progress.setIndeterminate(false);progress.setProgress(0);
                }});
            }catch(Exception e){showError(e);}
        });
    }
    private void startImport(){
        running=true;action.setEnabled(false);action.setText("Importando…");
        worker.execute(()->{
            try{
                int count=client.run((phase,bytes,total,n)->runOnUiThread(()->{
                    if(isFinishing())return;
                    message.setText(phase);
                    detail.setText(String.format(java.util.Locale.ROOT,"%.1f MiB enviados",bytes/(1024.0*1024)));
                    progress.setIndeterminate(total<=0);
                    if(total>0)progress.setProgress((int)Math.min(100,bytes*100/total));
                }));
                runOnUiThread(()->{if(!isFinishing()){
                    running=false;done=true;progress.setIndeterminate(false);progress.setProgress(100);
                    message.setText("Lista importada");detail.setText(count+" itens disponíveis no catálogo do WhoVision.");
                    action.setText("Abrir WhoVision");action.setEnabled(true);action.requestFocus();back.setText("Fechar");
                }});
            }catch(Exception e){showError(e);}
        });
    }
    private void showError(Exception e){
        runOnUiThread(()->{if(!isFinishing()){
            running=false;progress.setIndeterminate(false);
            message.setText("Não foi possível importar a URL");
            String m=e instanceof java.io.IOException?e.getMessage():null;
            // Only application messages: never render raw network exception URLs.
            detail.setText(m!=null&&(m.startsWith("O provedor")||m.startsWith("WhoVision recusou")||m.startsWith("A lista")||m.startsWith("Transferência")||m.startsWith("A validação"))
                ?m:"Verifique a conexão e gere uma nova autorização no painel.");
            action.setEnabled(false);back.setText("Fechar");back.requestFocus();
        }});
    }
    private void close(){
        client.cancel();worker.execute(client::abort);finish();
    }
    @Override public void onBackPressed(){close();}
    @Override protected void onDestroy(){client.cancel();worker.shutdown();super.onDestroy();}
}
