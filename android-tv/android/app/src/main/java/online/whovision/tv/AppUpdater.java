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
                    if (!BuildConfig.ENABLE_SELF_UPDATE || !main || destroyed || busy
                            || message.getType() != WebMessageCompat.TYPE_STRING
                            || view.getUrl() == null) return;
                    Uri page = Uri.parse(view.getUrl());
                    if (!"/tv".equals(page.getPath()) || "msx".equals(page.getQueryParameter("from"))) return;
                    String url = message.getData();
                    busy = true;
                    worker.execute(() -> download(url));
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
        URL target = new URL(url);
        if (!"https".equals(target.getProtocol()) || target.getUserInfo() != null) throw new IOException();
        HttpsURLConnection conn = (HttpsURLConnection) target.openConnection();
        conn.setUseCaches(false);
        conn.setInstanceFollowRedirects(false);
        conn.setRequestProperty("Accept-Encoding", "identity");
        conn.setConnectTimeout(12000);
        conn.setReadTimeout(30000);
        return conn;
    }

    private void download(String url) {
        File file = null;
        try {
            // The web page cannot select an arbitrary download destination.
            HttpsURLConnection metadata = open(METADATA);
            int code;
            try {
                if (metadata.getResponseCode() != 200) throw new IOException();
                try (InputStream in = metadata.getInputStream()) {
                    JSONObject info = new JSONObject(read(in));
                    code = info.getInt("versionCode");
                    if (code <= BuildConfig.VERSION_CODE || !info.getString("apkUrl").equals(url))
                        throw new IOException();
                }
            } finally {
                metadata.disconnect();
            }
            File dir = new File(activity.getCacheDir(), "downloads");
            if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException();
            file = File.createTempFile("update-", ".apk", dir);
            event(0, "");
            HttpsURLConnection apk = open(url);
            try {
                if (apk.getResponseCode() != 200) throw new IOException();
                long size = apk.getContentLengthLong();
                if (size > LIMIT || size == 0) throw new IOException();
                try (InputStream in = apk.getInputStream(); FileOutputStream out = new FileOutputStream(file)) {
                    byte[] buf = new byte[65536];
                    int total = 0, last = 0, n;
                    while ((n = in.read(buf)) != -1) {
                        total += n;
                        if (destroyed || total > LIMIT) throw new IOException();
                        out.write(buf, 0, n);
                        int percent = size > 0 ? (int)Math.min(99, total * 100L / size) : 0;
                        if (percent > last) {
                            last = percent;
                            event(percent, "");
                        }
                    }
                    if (size > 0 && total != size) throw new IOException();
                }
            } finally {
                apk.disconnect();
            }
            verify(file, code);
            File ready = file;
            activity.runOnUiThread(() -> {
                if (destroyed) { ready.delete(); return; }
                pending = ready;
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
                if (asking) { reset("denied"); return; }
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
        else if (pending != null) launch();
    }

    private void reset(String status) {
        if (pending != null) pending.delete();
        pending = null;
        asking = installing = busy = false;
        event(0, status);
    }

    private void event(int percent, String status) {
        activity.runOnUiThread(() -> {
            if (!destroyed) web.evaluateJavascript(
                "window.dispatchEvent(new CustomEvent('whovision-update-progress',{detail:{percent:"
                + percent + ",status:" + JSONObject.quote(status) + "}}))", null);
        });
    }

    void destroy() {
        destroyed = true;
        worker.shutdownNow();
    }
}
