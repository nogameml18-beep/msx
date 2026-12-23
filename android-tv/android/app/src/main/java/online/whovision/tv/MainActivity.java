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
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import com.getcapacitor.Bridge;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    private boolean backPending;
    private boolean liveFullscreen;
    private int priorBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_DEFAULT;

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

    static boolean allowedTvPage(String url) {
        if (url == null) return false;
        Uri page = Uri.parse(url);
        int port = page.getPort();
        return "https".equals(page.getScheme())
            && "tv.whovision.online".equalsIgnoreCase(page.getHost())
            && (port == -1 || port == 443) && page.getUserInfo() == null
            && "/tv".equals(page.getPath())
            && !"msx".equals(page.getQueryParameter("from"));
    }

    // A real Android window mode, not a CSS-rotated portrait WebView.
    // The bridge only allows the trusted main /tv document on phones.
    void setLiveFullscreen(boolean enabled) {
        if (isFinishing() || isDestroyed() || isTelevision(this) || liveFullscreen == enabled) return;
        WebView web = getBridge() == null ? null : getBridge().getWebView();
        if (enabled && (web == null || !allowedTvPage(web.getUrl()))) return;
        WindowInsetsControllerCompat controller = WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView());
        if (enabled) priorBarsBehavior = controller.getSystemBarsBehavior();
        liveFullscreen = enabled;
        setRequestedOrientation(enabled ? ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
            : ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);
        if (enabled) {
            applyLiveWindowMode();
        } else {
            controller.setSystemBarsBehavior(priorBarsBehavior);
            controller.show(WindowInsetsCompat.Type.systemBars());
        }
    }

    private void applyLiveWindowMode() {
        if (!liveFullscreen || isTelevision(this)) return;
        WebView web = getBridge() == null ? null : getBridge().getWebView();
        if (web == null || !allowedTvPage(web.getUrl())) {
            setLiveFullscreen(false);
            return;
        }
        WindowInsetsControllerCompat controller = WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView());
        controller.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        controller.hide(WindowInsetsCompat.Type.systemBars());
    }

    @Override
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus && liveFullscreen) applyLiveWindowMode();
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
