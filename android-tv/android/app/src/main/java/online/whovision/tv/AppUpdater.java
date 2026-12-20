package online.whovision.tv;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.webkit.WebView;
import androidx.core.content.FileProvider;
import androidx.webkit.WebMessageCompat;
import androidx.webkit.WebViewCompat;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URL;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.net.ssl.HttpsURLConnection;

final class AppUpdater {
    private static final String METADATA = "https://tv.whovision.online/api/android/version";
    private static final int LIMIT = 256 * 1024 * 1024;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Activity activity;
    private final WebView web;
    private File pending;
    private String pendingUrl;
    private String pendingSha;
    private boolean busy, asking, installing, resumed;
    private volatile boolean destroyed;

    AppUpdater(Activity activity, WebView web) {
        this.activity = activity;
        this.web = web;
    }

    void install(Set<String> origins) {
        try (InputStream js = activity.getAssets().open("android-update.js")) {
            String source = read(js);
            WebViewCompat.addWebMessageListener(web, "wvUpdate", origins,
                (view, message, origin, main, reply) -> {
                    if (!BuildConfig.ENABLE_SELF_UPDATE || !main || destroyed
                            || message.getType() != WebMessageCompat.TYPE_STRING
                            || view.getUrl() == null) return;
                    Uri page = Uri.parse(view.getUrl());
                    if (!"/tv".equals(page.getPath()) || "msx".equals(page.getQueryParameter("from"))) return;
                    if (busy) return;
                    try {
                        String raw = message.getData();
                        if (raw == null || raw.length() > 4096) throw new SecurityException();
                        JSONObject request = new JSONObject(raw);
                        String url = request.getString("url");
                        String sha = UpdatePolicy.hash(request.optString("sha256"));
                        UpdatePolicy.https(url);
                        if (pending != null && url.equals(pendingUrl) && sha.equals(pendingSha)) {
                            busy = true;
                            launch();
                        } else {
                            clearPending();
                            busy = true;
                            worker.execute(() -> download(url, sha));
                        }
                    } catch (Exception ignored) {
                        reset("invalid");
                    }
                });
            WebViewCompat.addDocumentStartJavaScript(web, source, origins);
        } catch (IOException ignored) {
            // An unavailable optional asset must never prevent activation.
        }
    }

    private static String read(InputStream input) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[4096];
        int n;
        while ((n = input.read(buf)) != -1) {
            if (out.size() + n > 65536) throw new IOException();
            out.write(buf, 0, n);
        }
        return out.toString("UTF-8");
    }

    private static HttpsURLConnection open(String url) throws IOException {
        URL target = UpdatePolicy.https(url);
        HttpsURLConnection conn = (HttpsURLConnection) target.openConnection();
        conn.setUseCaches(false);
        conn.setInstanceFollowRedirects(false);
        conn.setRequestProperty("Accept-Encoding", "identity");
        conn.setConnectTimeout(12000);
        conn.setReadTimeout(30000);
        return conn;
    }

    private static HttpsURLConnection apkConnection(String url) throws IOException {
        URL current = UpdatePolicy.https(url);
        for (int hops = 0; hops <= 5; hops++) {
            HttpsURLConnection conn = open(current.toExternalForm());
            boolean keep = false;
            try {
                int status = conn.getResponseCode();
                if (status == 200) {
                    keep = true;
                    return conn;
                }
                if (!UpdatePolicy.redirect(status) || hops == 5) throw new IOException();
                current = UpdatePolicy.redirectTo(current, conn.getHeaderField("Location"));
            } finally {
                if (!keep) conn.disconnect();
            }
        }
        throw new IOException();
    }

    private void download(String url, String requestedSha) {
        File file = null;
        try {
            // Treat WebView data as a request, not as authorization for arbitrary URLs.
            HttpsURLConnection metadata = open(METADATA + "?versionCode=" + BuildConfig.VERSION_CODE);
            int code;
            String expectedSha;
            try {
                if (metadata.getResponseCode() != 200) throw new IOException();
                try (InputStream in = metadata.getInputStream()) {
                    JSONObject info = new JSONObject(read(in));
                    code = info.has("latestVersionCode") ? info.getInt("latestVersionCode") : info.getInt("versionCode");
                    expectedSha = UpdatePolicy.hash(info.optString("sha256"));
                    if (code <= BuildConfig.VERSION_CODE || !info.getString("apkUrl").equals(url)
                            || (!requestedSha.isEmpty() && !requestedSha.equals(expectedSha)))
                        throw new SecurityException();
                }
            } finally {
                metadata.disconnect();
            }
            MessageDigest sha256 = MessageDigest.getInstance("SHA-256");
            File dir = new File(activity.getCacheDir(), "downloads");
            if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException();
            file = File.createTempFile("update-", ".apk", dir);
            event(0, "");
            HttpsURLConnection apk = apkConnection(url);
            try {
                long size = UpdatePolicy.contentLength(apk.getHeaderField("Content-Length"));
                if (size > LIMIT || size == 0) throw new IOException();
                try (InputStream in = apk.getInputStream(); FileOutputStream out = new FileOutputStream(file)) {
                    byte[] buf = new byte[65536];
                    int total = 0, last = 0, n;
                    while ((n = in.read(buf)) != -1) {
                        total += n;
                        if (destroyed || total > LIMIT) throw new IOException();
                        out.write(buf, 0, n);
                        sha256.update(buf, 0, n);
                        int percent = size > 0 ? (int)Math.min(99, total * 100L / size) : 0;
                        if (percent > last) {
                            last = percent;
                            event(percent, "");
                        }
                    }
                    if (total == 0 || (size > 0 && total != size)) throw new IOException();
                }
            } finally {
                apk.disconnect();
            }
            if (!UpdatePolicy.acceptsDigest(expectedSha, sha256.digest())) throw new SecurityException();
            verify(file, code);
            File ready = file;
            activity.runOnUiThread(() -> {
                if (destroyed) { ready.delete(); return; }
                pending = ready;
                pendingUrl = url;
                pendingSha = requestedSha;
                event(100, "ready");
                if (resumed) launch();
            });
        } catch (Exception error) {
            if (file != null) file.delete();
            activity.runOnUiThread(() -> reset(error instanceof SecurityException ? "invalid" : "error"));
        }
    }

    @SuppressWarnings("deprecation")
    private void verify(File file, int expected) throws Exception {
        PackageManager pm = activity.getPackageManager();
        PackageInfo app = pm.getPackageInfo(activity.getPackageName(), PackageManager.GET_SIGNATURES);
        PackageInfo apk = pm.getPackageArchiveInfo(file.getAbsolutePath(), PackageManager.GET_SIGNATURES);
        if (apk == null || !app.packageName.equals(apk.packageName) || apk.versionCode != expected
                || apk.versionCode <= app.versionCode || app.signatures == null || app.signatures.length == 0
                || !Arrays.equals(app.signatures, apk.signatures)) throw new SecurityException();
    }

    private void launch() {
        try {
            if (Build.VERSION.SDK_INT >= 26 && !activity.getPackageManager().canRequestPackageInstalls()) {
                if (asking) {
                    asking = busy = false;
                    event(100, "denied");
                    return;
                }
                asking = true;
                event(100, "permission");
                activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + activity.getPackageName())));
                return;
            }
            asking = false;
            Uri uri = FileProvider.getUriForFile(activity, activity.getPackageName() + ".fileprovider", pending);
            installing = true;
            event(100, "installing");
            activity.startActivity(new Intent(Intent.ACTION_VIEW)
                .setDataAndType(uri, "application/vnd.android.package-archive")
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
        } catch (RuntimeException error) {
            reset("error");
        }
    }

    void pause() { resumed = false; }

    void resume() {
        resumed = true;
        if (installing) reset("cancelled");
        else if (pending != null && busy) launch();
    }

    private void clearPending() {
        if (pending != null) pending.delete();
        pending = null;
        pendingUrl = pendingSha = null;
    }

    private void reset(String status) {
        clearPending();
        asking = installing = busy = false;
        event(0, status);
    }

    private void event(int percent, String status) {
        String state;
        String message;
        switch (status) {
            case "permission":
                state = "permission_required"; message = "Autorize a instalação nas configurações do Android."; break;
            case "denied":
                state = "denied"; message = "Permita instalar apps desta fonte e toque em instalar novamente."; break;
            case "invalid":
                state = "invalid"; message = "A integridade, a versão ou a assinatura do APK não confere."; break;
            case "cancelled":
                state = "cancelled"; message = "Instalação não concluída."; break;
            case "error":
                state = "error"; message = "Não foi possível atualizar. Tente novamente."; break;
            case "installing":
                state = "installing"; message = "Confirme a instalação no Android."; break;
            default:
                state = "downloading"; message = status.isEmpty() ? "" : "Download concluído. Preparando instalação…";
        }
        activity.runOnUiThread(() -> {
            if (!destroyed) web.evaluateJavascript(
                "window.dispatchEvent(new CustomEvent('whovision-update-progress',{detail:{percent:"
                + percent + ",status:" + JSONObject.quote(status) + "}}));"
                + "document.dispatchEvent(new CustomEvent('whovision-update-status',{detail:{progress:"
                + percent + ",state:" + JSONObject.quote(state) + ",message:" + JSONObject.quote(message) + "}}));", null);
        });
    }

    void destroy() {
        destroyed = true;
        worker.shutdownNow();
        if (!installing) clearPending();
    }
}
