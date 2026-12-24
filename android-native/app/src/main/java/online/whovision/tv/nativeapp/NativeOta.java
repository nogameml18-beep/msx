package online.whovision.tv.nativeapp;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.net.ConnectivityManager;
import android.net.NetworkInfo;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;
import androidx.core.content.FileProvider;
import org.json.JSONObject;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * OTA do cliente nativo: verifica ao abrir/retomar (throttle 15min) e
 * em segundo plano enquanto o app esta aberto (6h), baixa para o
 * armazenamento interno com progresso, confere SHA-256 + pacote +
 * versionCode + assinatura igual a do app instalado e so entao pede
 * a confirmacao de instalacao do Android (PackageInstaller, com
 * FileProvider como reserva). Nenhuma etapa desinstala, rebaixa ou
 * apaga dados: falha mantem o app atual e o arquivo invalido e
 * descartado. Sem WorkManager/servico: nao ha promessa de verificar
 * com o app fechado, o que exigiria dependencia e permissao novas.
 */
final class NativeOta {
    private static final String PREF = "wv_ota";
    private final Activity activity;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private volatile boolean busy;
    private volatile boolean cancelDownload;
    private boolean foreground;
    private boolean awaitingPermission;
    private NativeOtaPolicy.Release pendingRelease;
    private AlertDialog progressDialog;
    private ProgressBar progressBar;
    private TextView progressText;
    private final Runnable backgroundTick = new Runnable() {
        public void run() {
            check(false, true);
            main.postDelayed(this, NativeOtaPolicy.BACKGROUND_INTERVAL_MS);
        }
    };

    NativeOta(Activity activity) { this.activity = activity; }

    private SharedPreferences prefs() {
        return activity.getSharedPreferences(PREF, Context.MODE_PRIVATE);
    }

    String channel() {
        return NativeOtaPolicy.normalizeChannel(
            prefs().getString("channel", ""), activity.getPackageName());
    }

    long installedCode() {
        try {
            PackageInfo info = activity.getPackageManager()
                .getPackageInfo(activity.getPackageName(), 0);
            return Build.VERSION.SDK_INT >= 28 ? info.getLongVersionCode() : info.versionCode;
        } catch (Exception ignored) {
            return BuildConfig.VERSION_CODE;
        }
    }

    String installedName() {
        try {
            String name = activity.getPackageManager()
                .getPackageInfo(activity.getPackageName(), 0).versionName;
            return name == null ? BuildConfig.VERSION_NAME : name;
        } catch (Exception ignored) {
            return BuildConfig.VERSION_NAME;
        }
    }

    /** Abrir/retomar: resultado de instalacao anterior, permissao, check. */
    void onForeground() {
        foreground = true;
        String result = prefs().getString("last_result", "");
        if (!result.isEmpty()) {
            prefs().edit().remove("last_result").apply();
            toast(result);
        }
        if (awaitingPermission && pendingRelease != null
                && !NativeOtaPolicy.installPermissionNeeded(
                    Build.VERSION.SDK_INT, canRequestInstalls())) {
            awaitingPermission = false;
            installVerified(pendingRelease);
            return;
        }
        main.removeCallbacks(backgroundTick);
        main.postDelayed(backgroundTick, NativeOtaPolicy.BACKGROUND_INTERVAL_MS);
        check(false, false);
    }

    void onBackground() {
        foreground = false;
        main.removeCallbacks(backgroundTick);
    }

    void close() {
        onBackground();
        cancelDownload = true;
        io.shutdownNow();
        if (progressDialog != null) progressDialog.dismiss();
    }

    private boolean canRequestInstalls() {
        return Build.VERSION.SDK_INT < 26
            || activity.getPackageManager().canRequestPackageInstalls();
    }

    void check(final boolean manual, final boolean background) {
        if (busy) {
            if (manual) toast("Já há uma verificação de atualização em andamento.");
            return;
        }
        long now = System.currentTimeMillis();
        if (!NativeOtaPolicy.shouldCheck(prefs().getLong("last_check", 0), now, manual)) return;
        busy = true;
        if (manual) showProgress("Buscando atualizações…", -1);
        io.submit(new Runnable() {
            public void run() {
                NativeOtaPolicy.Release release = null;
                String error = "";
                try {
                    release = fetchRelease();
                    prefs().edit().putLong("last_check", System.currentTimeMillis()).apply();
                } catch (Exception e) {
                    error = "Não foi possível buscar atualizações. Confira a conexão e tente novamente.";
                }
                final NativeOtaPolicy.Release found = release;
                final String message = error;
                main.post(new Runnable() {
                    public void run() {
                        busy = false;
                        hideProgress();
                        if (!message.isEmpty()) {
                            if (manual) toast(message);
                            return;
                        }
                        if (found == null) {
                            if (manual) toast("Seu aplicativo já está na versão mais recente ("
                                + installedName() + ", canal "
                                + NativeOtaPolicy.channelLabel(channel()) + ").");
                            return;
                        }
                        onReleaseFound(found, manual);
                    }
                });
            }
        });
    }

    private NativeOtaPolicy.Release fetchRelease() throws Exception {
        String url = NativeApi.ORIGIN + "/api/android/version?versionCode=" + installedCode()
            + "&channel=" + channel() + "&packageName=" + activity.getPackageName();
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        try {
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(8000);
            c.setReadTimeout(10000);
            c.setUseCaches(false);
            c.setRequestProperty("Accept", "application/json");
            c.setRequestProperty("Cache-Control", "no-store");
            if (c.getResponseCode() != 200) throw new IOException("version http");
            StringBuilder body = new StringBuilder();
            BufferedReader reader = new BufferedReader(
                new InputStreamReader(c.getInputStream(), StandardCharsets.UTF_8));
            char[] buf = new char[4096];
            int n;
            while ((n = reader.read(buf)) >= 0) {
                body.append(buf, 0, n);
                if (body.length() > 65536) throw new IOException("version grande");
            }
            return NativeOtaPolicy.parse(new JSONObject(body.toString()),
                installedCode(), activity.getPackageName(), channel());
        } finally {
            c.disconnect();
        }
    }

    private void onReleaseFound(final NativeOtaPolicy.Release release, boolean manual) {
        pendingRelease = release;
        long now = System.currentTimeMillis();
        if (!manual && !NativeOtaPolicy.shouldPrompt(release.versionCode,
                prefs().getLong("prompted_code", 0),
                prefs().getLong("snooze_until", 0), now, release.mandatory)) return;
        if (verifiedFile(release) != null) {
            if (foreground) promptInstall(release);
            return;
        }
        if (!manual && unmetered()) {
            // Fundo: baixa sem interromper; o prompt so aparece com o
            // pacote ja verificado, pronto para a confirmacao Android.
            download(release, false);
            return;
        }
        if (foreground) promptDownload(release);
    }

    private boolean unmetered() {
        try {
            ConnectivityManager cm = (ConnectivityManager)
                activity.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return false;
            if (Build.VERSION.SDK_INT >= 23) return !cm.isActiveNetworkMetered();
            NetworkInfo info = cm.getActiveNetworkInfo();
            return info != null && (info.getType() == ConnectivityManager.TYPE_WIFI
                || info.getType() == ConnectivityManager.TYPE_ETHERNET);
        } catch (Exception ignored) {
            return false;
        }
    }

    private void promptDownload(final NativeOtaPolicy.Release release) {
        String message = "A versão " + release.versionName + " (canal "
            + NativeOtaPolicy.channelLabel(release.channel) + ") está disponível. "
            + "O download é feito dentro do aplicativo.";
        if (!release.notes.isEmpty()) message += "\n\n" + release.notes;
        new AlertDialog.Builder(activity)
            .setTitle("Nova versão disponível")
            .setMessage(message)
            .setPositiveButton("Atualizar agora", (d, w) -> download(release, true))
            .setNegativeButton("Agora não", (d, w) -> snooze(release))
            .setOnCancelListener(d -> snooze(release))
            .show();
    }

    private void promptInstall(final NativeOtaPolicy.Release release) {
        String message = "A versão " + release.versionName
            + " já foi baixada e verificada. Confirme a instalação no Android; "
            + "seus dados, MAC e lista são mantidos.";
        if (!release.notes.isEmpty()) message += "\n\n" + release.notes;
        new AlertDialog.Builder(activity)
            .setTitle("Atualização pronta")
            .setMessage(message)
            .setPositiveButton("Instalar agora", (d, w) -> installVerified(release))
            .setNegativeButton("Agora não", (d, w) -> snooze(release))
            .setOnCancelListener(d -> snooze(release))
            .show();
    }

    private void snooze(NativeOtaPolicy.Release release) {
        if (release.mandatory) return;
        prefs().edit().putLong("prompted_code", release.versionCode)
            .putLong("snooze_until",
                System.currentTimeMillis() + NativeOtaPolicy.SNOOZE_MS).apply();
    }

    private File otaDir() {
        File dir = new File(activity.getFilesDir(), "ota");
        if (!dir.exists()) dir.mkdirs();
        return dir;
    }

    private File apkFile(NativeOtaPolicy.Release r) {
        return new File(otaDir(), "whovision-" + r.channel + "-" + r.versionCode + ".apk");
    }

    /** Arquivo ja baixado e ainda integro, ou null. */
    private File verifiedFile(final NativeOtaPolicy.Release release) {
        File file = apkFile(release);
        if (!file.isFile() || file.length() <= 0) return null;
        if (release.sizeBytes > 0 && file.length() != release.sizeBytes) return null;
        // SHA + arquivo sao conferidos de novo antes de instalar;
        // aqui so evita baixar de novo o que ja esta completo.
        return file;
    }

    private void download(final NativeOtaPolicy.Release release, final boolean showUi) {
        if (busy) return;
        busy = true;
        cancelDownload = false;
        if (showUi) showProgress("Baixando atualização…", 0);
        io.submit(new Runnable() {
            public void run() {
                String stage = "download";
                try {
                    File part = new File(otaDir(),
                        "whovision-" + release.channel + "-" + release.versionCode + ".apk.part");
                    downloadTo(release, part);
                    stage = "sha";
                    if (!NativeOtaPolicy.shaMatches(release.sha256, sha256(part))) {
                        part.delete();
                        throw new IOException("sha");
                    }
                    stage = "archive";
                    if (!archiveOk(part, release)) {
                        part.delete();
                        throw new IOException("archive");
                    }
                    File target = apkFile(release);
                    if (target.exists()) target.delete();
                    if (!part.renameTo(target)) throw new IOException("rename");
                    main.post(new Runnable() {
                        public void run() {
                            busy = false;
                            hideProgress();
                            pendingRelease = release;
                            if (foreground && !activity.isFinishing()) promptInstall(release);
                            else toast("Atualização baixada e verificada. Abra o WhoVision para instalar.");
                        }
                    });
                } catch (final Exception e) {
                    final String failedStage = cancelDownload ? "cancel" : stage;
                    main.post(new Runnable() {
                        public void run() {
                            busy = false;
                            hideProgress();
                            if ("cancel".equals(failedStage))
                                toast("Download cancelado. O aplicativo atual foi mantido.");
                            else toast(NativeOtaPolicy.failureMessage(failedStage));
                        }
                    });
                }
            }
        });
    }

    private void downloadTo(NativeOtaPolicy.Release release, File part) throws Exception {
        String url = release.apkUrl;
        for (int hop = 0; hop <= 5; hop++) {
            if (!NativeOtaPolicy.httpsUrl(url)) throw new IOException("url");
            long existing = part.isFile() ? part.length() : 0;
            if (release.sizeBytes > 0 && existing > release.sizeBytes) {
                part.delete();
                existing = 0;
            }
            HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
            try {
                c.setInstanceFollowRedirects(false);
                c.setConnectTimeout(10000);
                c.setReadTimeout(30000);
                c.setUseCaches(false);
                if (existing > 0) c.setRequestProperty("Range", "bytes=" + existing + "-");
                int status = c.getResponseCode();
                if (status >= 300 && status < 400) {
                    String next = c.getHeaderField("Location");
                    if (next == null) throw new IOException("redirect");
                    url = new URL(new URL(url), next).toString();
                    continue;
                }
                boolean append = status == 206 && existing > 0;
                if (status != 200 && !append) throw new IOException("download http " + status);
                if (!append) existing = 0;
                long total = release.sizeBytes;
                if (total <= 0) {
                    long length = c.getContentLengthLong();
                    if (length > 0) total = existing + length;
                }
                if (total > NativeOtaPolicy.MAX_APK_BYTES) throw new IOException("space");
                if (otaDir().getUsableSpace() > 0 && total > 0
                        && otaDir().getUsableSpace() < total - existing)
                    throw new IOException("space");
                InputStream in = c.getInputStream();
                OutputStream out = new FileOutputStream(part, append);
                try {
                    byte[] buf = new byte[65536];
                    long done = existing;
                    int lastPct = -2;
                    int n;
                    while ((n = in.read(buf)) >= 0) {
                        if (cancelDownload) throw new IOException("cancel");
                        out.write(buf, 0, n);
                        done += n;
                        if (done > NativeOtaPolicy.MAX_APK_BYTES) throw new IOException("space");
                        final int pct = NativeOtaPolicy.progressPercent(done, total);
                        if (pct != lastPct) {
                            lastPct = pct;
                            main.post(new Runnable() {
                                public void run() {
                                    updateProgress(pct < 0
                                        ? "Baixando atualização…"
                                        : "Baixando atualização… " + pct + "%", pct);
                                }
                            });
                        }
                    }
                    out.flush();
                } finally {
                    try { in.close(); } catch (Exception ignored) {}
                    try { out.close(); } catch (Exception ignored) {}
                }
                if (release.sizeBytes > 0 && part.length() != release.sizeBytes)
                    throw new IOException("size");
                return;
            } finally {
                c.disconnect();
            }
        }
        throw new IOException("redirects");
    }

    private String sha256(File file) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        InputStream in = new FileInputStream(file);
        try {
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) >= 0) digest.update(buf, 0, n);
        } finally {
            in.close();
        }
        StringBuilder hex = new StringBuilder();
        for (byte b : digest.digest()) hex.append(String.format("%02x", b & 0xff));
        return hex.toString();
    }

    private Set<String> signers(PackageInfo info) {
        Set<String> out = new HashSet<String>();
        if (info == null) return out;
        try {
            Signature[] signatures;
            if (Build.VERSION.SDK_INT >= 28 && info.signingInfo != null) {
                signatures = info.signingInfo.getApkContentsSigners();
            } else {
                signatures = info.signatures;
            }
            if (signatures != null) for (Signature s : signatures) {
                MessageDigest digest = MessageDigest.getInstance("SHA-256");
                StringBuilder hex = new StringBuilder();
                for (byte b : digest.digest(s.toByteArray()))
                    hex.append(String.format("%02x", b & 0xff));
                out.add(hex.toString());
            }
        } catch (Exception ignored) {
            out.clear();
        }
        return out;
    }

    private boolean archiveOk(File file, NativeOtaPolicy.Release release) {
        try {
            int flags = Build.VERSION.SDK_INT >= 28
                ? PackageManager.GET_SIGNING_CERTIFICATES
                : PackageManager.GET_SIGNATURES;
            PackageManager pm = activity.getPackageManager();
            PackageInfo archive = pm.getPackageArchiveInfo(file.getAbsolutePath(), flags);
            PackageInfo installed = pm.getPackageInfo(activity.getPackageName(), flags);
            if (archive == null) return false;
            long code = Build.VERSION.SDK_INT >= 28
                ? archive.getLongVersionCode() : archive.versionCode;
            return NativeOtaPolicy.archiveAcceptable(archive.packageName, code,
                signers(archive), activity.getPackageName(), installedCode(),
                signers(installed), release);
        } catch (Exception e) {
            return false;
        }
    }

    private void installVerified(final NativeOtaPolicy.Release release) {
        if (busy) return;
        final File file = verifiedFile(release);
        if (file == null) {
            download(release, true);
            return;
        }
        if (NativeOtaPolicy.installPermissionNeeded(Build.VERSION.SDK_INT, canRequestInstalls())) {
            pendingRelease = release;
            awaitingPermission = true;
            new AlertDialog.Builder(activity)
                .setTitle("Permitir instalação")
                .setMessage(NativeOtaPolicy.failureMessage("permission"))
                .setPositiveButton("Abrir configurações", (d, w) -> {
                    try {
                        Intent intent = new Intent(
                            Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                            Uri.parse("package:" + activity.getPackageName()));
                        activity.startActivity(intent);
                    } catch (Exception e) {
                        awaitingPermission = false;
                        toast(NativeOtaPolicy.failureMessage("permission"));
                    }
                })
                .setNegativeButton("Agora não", (d, w) -> awaitingPermission = false)
                .show();
            return;
        }
        busy = true;
        showProgress("Verificando pacote…", -1);
        io.submit(new Runnable() {
            public void run() {
                boolean ok = false;
                try {
                    ok = NativeOtaPolicy.shaMatches(release.sha256, sha256(file))
                        && archiveOk(file, release);
                } catch (Exception ignored) {
                    ok = false;
                }
                final boolean verified = ok;
                main.post(new Runnable() {
                    public void run() {
                        busy = false;
                        hideProgress();
                        if (!verified) {
                            file.delete();
                            toast(NativeOtaPolicy.failureMessage("archive"));
                            return;
                        }
                        commitInstall(release, file);
                    }
                });
            }
        });
    }

    private void commitInstall(NativeOtaPolicy.Release release, File file) {
        try {
            PackageInstaller installer = activity.getPackageManager().getPackageInstaller();
            PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(
                PackageInstaller.SessionParams.MODE_FULL_INSTALL);
            params.setAppPackageName(activity.getPackageName());
            params.setSize(file.length());
            int sessionId = installer.createSession(params);
            PackageInstaller.Session session = installer.openSession(sessionId);
            try {
                OutputStream out = session.openWrite("whovision-ota", 0, file.length());
                InputStream in = new FileInputStream(file);
                try {
                    byte[] buf = new byte[65536];
                    int n;
                    while ((n = in.read(buf)) >= 0) out.write(buf, 0, n);
                    session.fsync(out);
                } finally {
                    try { in.close(); } catch (Exception ignored) {}
                    try { out.close(); } catch (Exception ignored) {}
                }
                Intent result = new Intent(activity, NativeOtaInstallReceiver.class);
                result.setAction(NativeOtaInstallReceiver.ACTION);
                int flags = PendingIntent.FLAG_UPDATE_CURRENT;
                if (Build.VERSION.SDK_INT >= 31) flags |= PendingIntent.FLAG_MUTABLE;
                PendingIntent pending = PendingIntent.getBroadcast(
                    activity, sessionId, result, flags);
                session.commit(pending.getIntentSender());
                toast("Confirme a instalação no Android.");
            } catch (Exception e) {
                try { session.abandon(); } catch (Exception ignored) {}
                throw e;
            } finally {
                session.close();
            }
        } catch (Exception sessionFailure) {
            // Reserva (alguns Fire OS): instalador do sistema via
            // FileProvider, mesmo arquivo ja verificado.
            try {
                Uri uri = FileProvider.getUriForFile(activity,
                    activity.getPackageName() + ".ota", file);
                Intent intent = new Intent(Intent.ACTION_VIEW);
                intent.setDataAndType(uri, "application/vnd.android.package-archive");
                intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION
                    | Intent.FLAG_ACTIVITY_NEW_TASK);
                activity.startActivity(intent);
            } catch (Exception e) {
                toast(NativeOtaPolicy.failureMessage("install"));
            }
        }
    }

    /** Configuracoes > Atualizacao: versao, canal e busca manual. */
    void openSettings() {
        final String[] labels = {
            "Buscar atualizações agora",
            "Canal: " + NativeOtaPolicy.channelLabel(channel())
                + (NativeOtaPolicy.CHANNEL_PREVIEW.equals(channel())
                    ? " (tocar para usar Estável)" : " (tocar para usar Prévia)"),
        };
        new AlertDialog.Builder(activity)
            .setTitle("Atualização do aplicativo")
            .setMessage("Versão instalada " + installedName() + " (" + installedCode()
                + "), pacote " + activity.getPackageName() + ".\n"
                + "A atualização baixa dentro do aplicativo, é verificada "
                + "(SHA-256, pacote e assinatura) e só instala com a sua "
                + "confirmação no Android. O canal precisa combinar com o "
                + "pacote instalado; canal trocado sem pacote correspondente "
                + "simplesmente não oferece atualização.")
            .setItems(labels, (d, which) -> {
                if (which == 0) {
                    prefs().edit().remove("prompted_code").remove("snooze_until").apply();
                    check(true, false);
                } else {
                    String next = NativeOtaPolicy.CHANNEL_PREVIEW.equals(channel())
                        ? NativeOtaPolicy.CHANNEL_STABLE : NativeOtaPolicy.CHANNEL_PREVIEW;
                    prefs().edit().putString("channel", next).remove("last_check").apply();
                    toast("Canal de atualização: " + NativeOtaPolicy.channelLabel(next));
                    check(true, false);
                }
            })
            .setNegativeButton("Voltar", null)
            .show();
    }

    private void showProgress(String message, int pct) {
        if (activity.isFinishing()) return;
        if (progressDialog == null) {
            LinearLayout box = new LinearLayout(activity);
            box.setOrientation(LinearLayout.VERTICAL);
            int pad = Math.round(20 * activity.getResources().getDisplayMetrics().density);
            box.setPadding(pad, pad, pad, pad);
            progressText = new TextView(activity);
            progressText.setTextSize(16);
            progressBar = new ProgressBar(activity, null,
                android.R.attr.progressBarStyleHorizontal);
            progressBar.setMax(100);
            box.addView(progressText);
            box.addView(progressBar);
            progressDialog = new AlertDialog.Builder(activity)
                .setTitle("Atualização do WhoVision")
                .setView(box)
                .setNegativeButton("Cancelar", (d, w) -> cancelDownload = true)
                .setCancelable(false)
                .create();
        }
        updateProgress(message, pct);
        if (!progressDialog.isShowing()) progressDialog.show();
    }

    private void updateProgress(String message, int pct) {
        if (progressText != null) progressText.setText(message);
        if (progressBar != null) {
            progressBar.setIndeterminate(pct < 0);
            if (pct >= 0) progressBar.setProgress(pct);
        }
    }

    private void hideProgress() {
        if (progressDialog != null && progressDialog.isShowing()) progressDialog.dismiss();
    }

    private void toast(String message) {
        if (!activity.isFinishing())
            Toast.makeText(activity, message, Toast.LENGTH_LONG).show();
    }
}
