package online.whovision.tv.nativeapp;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.widget.Toast;
import java.io.File;

/**
 * Resultado da sessao PackageInstaller. Sucesso troca o app por cima
 * (dados/MAC/lista preservados pelo Android); falha/cancelamento
 * mantem o app atual e so registra a mensagem para a proxima
 * abertura. Nunca desinstala nem tenta downgrade.
 */
public final class NativeOtaInstallReceiver extends BroadcastReceiver {
    static final String ACTION = "online.whovision.tv.OTA_INSTALL_RESULT";

    @Override public void onReceive(Context context, Intent intent) {
        int status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS,
            PackageInstaller.STATUS_FAILURE);
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent confirm = intent.getParcelableExtra(Intent.EXTRA_INTENT);
            if (confirm != null) {
                confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                try {
                    context.startActivity(confirm);
                    return;
                } catch (Exception ignored) {
                    // Cai para a mensagem de falha abaixo.
                }
            }
            status = PackageInstaller.STATUS_FAILURE;
        }
        String message;
        if (status == PackageInstaller.STATUS_SUCCESS) {
            message = "WhoVision atualizado com sucesso.";
            File dir = new File(context.getFilesDir(), "ota");
            File[] files = dir.listFiles();
            if (files != null) for (File f : files) f.delete();
        } else if (status == PackageInstaller.STATUS_FAILURE_ABORTED) {
            message = "Instalação cancelada. O aplicativo atual foi mantido.";
        } else if (status == PackageInstaller.STATUS_FAILURE_CONFLICT
                || status == PackageInstaller.STATUS_FAILURE_INCOMPATIBLE) {
            message = "A atualização não combina com o aplicativo instalado "
                + "(pacote ou assinatura). O aplicativo atual foi mantido.";
        } else if (status == PackageInstaller.STATUS_FAILURE_STORAGE) {
            message = NativeOtaPolicy.failureMessage("space");
        } else {
            message = NativeOtaPolicy.failureMessage("install");
        }
        context.getSharedPreferences("wv_ota", Context.MODE_PRIVATE)
            .edit().putString("last_result", message)
            .remove("prompted_code").remove("snooze_until").apply();
        Toast.makeText(context, message, Toast.LENGTH_LONG).show();
    }
}
