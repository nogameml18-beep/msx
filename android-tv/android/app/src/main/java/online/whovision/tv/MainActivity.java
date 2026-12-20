package online.whovision.tv;

import android.app.UiModeManager;
import android.content.Context;
import android.content.pm.ActivityInfo;
import android.content.res.Configuration;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;
import android.webkit.WebView;
import androidx.activity.OnBackPressedCallback;
import com.getcapacitor.Bridge;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    private boolean backPending;

    static boolean isTelevision(Context context) {
        UiModeManager manager = context.getSystemService(UiModeManager.class);
        return manager != null && manager.getCurrentModeType() == Configuration.UI_MODE_TYPE_TELEVISION;
    }

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(PlaybackPlugin.class);
        super.onCreate(savedInstanceState);
        setRequestedOrientation(isTelevision(this)
            ? ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE
            : ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);

        // PlayerActivity owns its own Back while native fullscreen is on top;
        // this lifecycle-bound callback owns only the foreground WebView.
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                sendBackToPage();
            }
        });
    }

    private static boolean allowedTvPage(String url) {
        if (url == null) return false;
        Uri page = Uri.parse(url);
        int port = page.getPort();
        return "https".equals(page.getScheme())
            && "tv.whovision.online".equalsIgnoreCase(page.getHost())
            && (port == -1 || port == 443) && page.getUserInfo() == null
            && "/tv".equals(page.getPath())
            && !"msx".equals(page.getQueryParameter("from"));
    }

    private void sendBackToPage() {
        if (backPending || isFinishing() || isDestroyed()) return;
        Bridge bridge = getBridge();
        WebView web = bridge == null ? null : bridge.getWebView();
        String page = web == null ? null : web.getUrl();
        if (!allowedTvPage(page)) return;

        backPending = true;
        long sentAt = SystemClock.elapsedRealtime();
        web.evaluateJavascript(NativeBack.SCRIPT, result -> {
            backPending = false;
            // Ignore replies for a departed page, background Activity, slow
            // WebView event or any result other than the explicit exit token.
            if (NativeBack.isExit(result) && !isFinishing() && !isDestroyed()
                    && hasWindowFocus() && page.equals(web.getUrl())
                    && SystemClock.elapsedRealtime() - sentAt <= 2000) {
                finish();
            }
        });
    }
}
