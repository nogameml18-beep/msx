package online.whovision.tv;

import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.ResultReceiver;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.webkit.JavaScriptReplyProxy;
import org.json.JSONObject;
import org.json.JSONException;
import android.net.Uri;
import android.provider.Settings;
import android.webkit.WebView;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import com.getcapacitor.Plugin;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.util.Collections;
import java.util.Set;

@CapacitorPlugin(name = "Playback")
public class PlaybackPlugin extends Plugin {
    static final String LIVE_WINDOW_SCRIPT = """
        api.setLiveFullscreen = enabled => {
            if (typeof enabled !== 'boolean') return false;
            window.wvLiveWindow.postMessage(enabled ? 'enter' : 'exit');
            return true;
        };
        // A new top-level document always starts in the normal phone layout.
        api.setLiveFullscreen(false);
        """;
    private AppUpdater updater;
    private JavaScriptReplyProxy pending;
    private long playbackLaunch;

    private void installPlayer(WebView web, Set<String> origins) {
        var launcher = getActivity().registerForActivityResult(
            new ActivityResultContracts.StartActivityForResult(), result -> {
                JavaScriptReplyProxy target = pending;
                pending = null;
                Intent data = result.getData();
                if (target != null) target.postMessage(data == null ? "{}" : data.getStringExtra("result"));
            });
        WebViewCompat.addWebMessageListener(web, "wvMedia3", origins,
            (view, message, origin, mainFrame, reply) -> {
                if (!mainFrame || pending != null ||
                        message.getType() != androidx.webkit.WebMessageCompat.TYPE_STRING) return;
                Uri page = Uri.parse(view.getUrl() == null ? "" : view.getUrl());
                if (!"/tv".equals(page.getPath()) || "msx".equals(page.getQueryParameter("from"))) return;
                try {
                    String raw = message.getData();
                    if (raw == null || raw.length() > 32768) throw new JSONException("payload");
                    JSONObject json = new JSONObject(raw);
                    Uri uri = Uri.parse(json.getString("url"));
                    if (!("https".equals(uri.getScheme()) || "http".equals(uri.getScheme()))
                            || uri.getHost() == null || uri.getUserInfo() != null)
                        throw new JSONException("url");
                    Intent intent = new Intent(getActivity(), PlayerActivity.class).setData(uri)
                        .putExtra("live", "live".equals(json.getString("type")))
                        .putExtra("position", Math.max(0L, json.optLong("startPositionMs")))
                        .putExtra("title", json.optString("title"))
                        .putExtra("subtitle", json.optString("subtitle"));
                    final long launch = ++playbackLaunch;
                    Object session = json.opt("checkpointSession");
                    if (!intent.getBooleanExtra("live", false) && NativePlaybackCheckpoint.validSession(session)) {
                        final String key = (String) session;
                        intent.putExtra(PlayerActivity.CHECKPOINT_RECEIVER, new ResultReceiver(new Handler(Looper.getMainLooper())) {
                            @Override protected void onReceiveResult(int code, Bundle data) {
                                if (code != PlayerActivity.VOD_CHECKPOINT || data == null ||
                                        pending != reply || playbackLaunch != launch) return;
                                String report = NativePlaybackCheckpoint.message(key,
                                    data.getLong("positionMs"), data.getLong("durationMs"));
                                if (report == null) return;
                                // Same origin-bound document channel already used by the final
                                // playback result. No eval, WebView navigation or media metadata.
                                try { reply.postMessage(report); }
                                catch (RuntimeException departed) { /* The original document no longer exists. */ }
                            }
                        });
                    }
                    JSONObject guide = json.optJSONObject("liveInfo");
                    if (intent.getBooleanExtra("live", false) && guide != null) {
                        intent.putExtra("epgNow", LiveOverlayPolicy.label(guide.optString("now")))
                            .putExtra("epgNext", LiveOverlayPolicy.label(guide.optString("next")))
                            .putExtra("epgStart", guide.optLong("startsAtMs"))
                            .putExtra("epgEnd", guide.optLong("endsAtMs"))
                            .putExtra("liveFavorite", guide.optBoolean("favorite"))
                            .putExtra("liveActions", true)
                            .putExtra("liveReceiver", new ResultReceiver(new Handler(Looper.getMainLooper())) {
                                @Override protected void onReceiveResult(int code, Bundle data) {
                                    if (code == PlayerActivity.LIVE_FAVORITE && pending == reply)
                                        reply.postMessage("{\"liveAction\":\"favorite\"}");
                                }
                            });
                    }
                    JSONObject headers = json.optJSONObject("headers");
                    if (headers != null) for (String key : new String[]{"User-Agent", "Referer"}) {
                        String value = headers.optString(key);
                        if (PlaybackPolicy.validHeader(value)) intent.putExtra(key, value);
                    }
                    pending = reply;
                    launcher.launch(intent);
                } catch (JSONException | RuntimeException invalid) {
                    pending = null;
                    reply.postMessage("{}");
                }
            });
    }

    @Override
    protected void handleOnPause() {
        if (updater != null) updater.pause();
    }

    @Override
    protected void handleOnResume() {
        if (updater != null) updater.resume();
    }

    @Override
    protected void handleOnDestroy() {
        if (updater != null) updater.destroy();
    }

    @Override
    public void load() {
        // Install before Capacitor navigates. Never inject an unrestricted
        // Java interface as a fallback for WebViews without document-start support.
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) return;
        boolean canMessage = WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER);

        WebView web = getBridge().getWebView();
        Set<String> origins = Collections.singleton("https://tv.whovision.online");
        if (canMessage) WebViewCompat.addWebMessageListener(web, "wvFullscreen", origins,
            (view, message, origin, mainFrame, reply) -> {
                if (!mainFrame || message.getType() != androidx.webkit.WebMessageCompat.TYPE_STRING) return;
                String url = message.getData();
                if (url == null) return;
                Uri uri = Uri.parse(url);
                if (!("https".equals(uri.getScheme()) || "http".equals(uri.getScheme()))
                    || uri.getHost() == null || uri.getUserInfo() != null) return;
                getActivity().startActivity(new Intent(getActivity(), PlayerActivity.class).setData(uri));
            });
        if (canMessage && !MainActivity.isTelevision(getContext()))
            WebViewCompat.addWebMessageListener(web, "wvLiveWindow", origins,
                (view, message, origin, mainFrame, reply) -> {
                    if (!mainFrame || message.getType() != androidx.webkit.WebMessageCompat.TYPE_STRING
                            || !MainActivity.allowedTvPage(view.getUrl())) return;
                    String mode = message.getData();
                    if (!"enter".equals(mode) && !"exit".equals(mode)) return;
                    if (getActivity() instanceof MainActivity activity && !MainActivity.isTelevision(activity))
                        activity.setLiveFullscreen("enter".equals(mode));
                });
        if (canMessage) installPlayer(web, origins);
        String version = "{versionCode:" + BuildConfig.VERSION_CODE
            + ",versionName:" + org.json.JSONObject.quote(BuildConfig.VERSION_NAME)
            + ",selfUpdateEnabled:" + (canMessage && BuildConfig.ENABLE_SELF_UPDATE)
            + ",serverUpdateUi:" + (canMessage && BuildConfig.ENABLE_SELF_UPDATE) + "}";
        String platform = org.json.JSONObject.quote(NativeBack.platform(MainActivity.isTelevision(getContext())));
        String androidId = Settings.Secure.getString(
            getContext().getContentResolver(), Settings.Secure.ANDROID_ID);
        String mac = org.json.JSONObject.quote(DeviceMac.fromAndroidId(androidId));
        String player = canMessage
            ? ",playVideo(url) {window.wvFullscreen.postMessage(url); return true; }" : "";
        String update = canMessage && BuildConfig.ENABLE_SELF_UPDATE ? """
            api.downloadAndInstallUpdate = (url, sha256) => {
                if (typeof url !== 'string' || url.length > 2048 || !url.startsWith('https://') ||
                    (sha256 && (typeof sha256 !== 'string' || !/^[a-fA-F0-9]{64}$/.test(sha256)))) return false;
                window.wvUpdate.postMessage(JSON.stringify({url,sha256:sha256 || ''}));
                return true;
            };
            """ : "";
        WebViewCompat.addDocumentStartJavaScript(web,
            "if (window === top && location.pathname === '/tv') {"
            + "const api = {getAppVersion(){return " + version + ";}" + player + "};"
            + "if (new URLSearchParams(location.search).get('from') !== 'msx') {"
            + (canMessage ? """
                window.wvMedia3.onmessage = event => {
                    const data = JSON.parse(event.data);
                    if (data.checkpoint) {
                        if (typeof window.__wvOnNativePlayerCheckpoint === 'function')
                            window.__wvOnNativePlayerCheckpoint(data.checkpoint);
                    } else if (data.liveAction === 'favorite') {
                        if (typeof window.__wvOnNativeLiveAction === 'function')
                            window.__wvOnNativeLiveAction(data.liveAction);
                    } else if (typeof window.__wvOnNativePlayerClosed === 'function') {
                        window.__wvOnNativePlayerClosed(data);
                    }
                };
                api.hasNativeLiveInfo = () => true;
                api.hasNativePlayer = () => true;
                api.openNativePlayer = payload => {
                    if (typeof payload !== 'string' || payload.length > 32768) return false;
                    window.wvMedia3.postMessage(payload);
                    return true;
                };
                """ : "")
            + (canMessage && !MainActivity.isTelevision(getContext()) ? LIVE_WINDOW_SCRIPT : "")
            + update
            + "api.getDeviceMac = function getDeviceMac(){return " + mac + ";};"
            + "api.getPlatform = function getPlatform(){return " + platform + ";};}"
            + "window.WhoVisionNative = api; }", origins);
        if (canMessage && BuildConfig.ENABLE_SELF_UPDATE) {
            updater = new AppUpdater(getActivity(), web);
            updater.install(origins);
        }
    }
}
