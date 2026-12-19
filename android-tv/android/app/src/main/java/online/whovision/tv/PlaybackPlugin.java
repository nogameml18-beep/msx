package online.whovision.tv;

import android.content.Intent;
import android.net.Uri;
import android.webkit.WebView;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import com.getcapacitor.Plugin;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.util.Collections;
import java.util.Set;

@CapacitorPlugin(name = "Playback")
public class PlaybackPlugin extends Plugin {
    @Override
    public void load() {
        // Install before Capacitor navigates. Older WebViews keep the web player.
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)
            || !WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) return;

        WebView web = getBridge().getWebView();
        Set<String> origins = Collections.singleton("https://tv.whovision.online");
        WebViewCompat.addWebMessageListener(web, "wvFullscreen", origins,
            (view, message, origin, mainFrame, reply) -> {
                if (!mainFrame || message.getType() != androidx.webkit.WebMessageCompat.TYPE_STRING) return;
                String url = message.getData();
                if (url == null) return;
                Uri uri = Uri.parse(url);
                if (!("https".equals(uri.getScheme()) || "http".equals(uri.getScheme()))
                    || uri.getHost() == null || uri.getUserInfo() != null) return;
                getActivity().startActivity(new Intent(getActivity(), PlayerActivity.class).setData(uri));
            });
        WebViewCompat.addDocumentStartJavaScript(web,
            "if (window === top && location.pathname === '/tv') {"
            + "window.WhoVisionNative = {playVideo(url) {"
            + "window.wvFullscreen.postMessage(url); return true; }}; }", origins);
    }
}
