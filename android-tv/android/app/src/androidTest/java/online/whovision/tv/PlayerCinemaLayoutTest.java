package online.whovision.tv;

import static org.junit.Assert.*;

import android.content.Intent;
import android.graphics.Rect;
import android.net.Uri;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.widget.FrameLayout;
import android.widget.TextView;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.media3.common.Player;
import androidx.media3.common.Tracks;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.ui.PlayerView;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import java.lang.reflect.Proxy;
import org.junit.Test;
import org.junit.runner.RunWith;

@UnstableApi
@RunWith(AndroidJUnit4.class)
public final class PlayerCinemaLayoutTest {
    private static final int SAFE_EDGE = 52;

    private static ActivityScenario<PlayerActivity> launch() {
        // The fixture's visible controller uses a fake Player and no network.
        // The Activity's own player can harmlessly fail on this local URI.
        Intent intent = new Intent(InstrumentationRegistry.getInstrumentation().getTargetContext(),
                PlayerActivity.class)
            .setData(Uri.parse("asset:///whovision-layout-fixture-not-played.mp4"))
            .putExtra("title", "Um filme com um título muito longo que deve caber em uma única linha");
        return ActivityScenario.launch(intent);
    }

    private static Player fakePlayer(boolean live) {
        return (Player) Proxy.newProxyInstance(Player.class.getClassLoader(), new Class<?>[]{Player.class},
            (self, method, args) -> {
                switch (method.getName()) {
                    case "getApplicationLooper": return Looper.getMainLooper();
                    case "getPlaybackState": return Player.STATE_READY;
                    case "isCurrentMediaItemSeekable": return !live;
                    case "getDuration": return 120_000L;
                    case "getCurrentPosition": return 20_000L;
                    case "getBufferedPosition": return 60_000L;
                    case "getBufferedPercentage": return 50;
                    case "getCurrentTracks": return Tracks.EMPTY;
                    case "equals": return self == args[0];
                    case "hashCode": return System.identityHashCode(self);
                    case "toString": return "PlayerCinemaLayoutFixture";
                    default:
                        Class<?> result = method.getReturnType();
                        if (result == boolean.class) return false; // Paused: no auto-hide during measurement.
                        if (result == int.class) return 0;
                        if (result == long.class) return 0L;
                        if (result == float.class) return 0f;
                        if (result == double.class) return 0d;
                        return null;
                }
            });
    }

    private static PlayerControls mount(PlayerActivity activity, boolean live) {
        PlayerView video = new PlayerView(activity);
        PlayerControls controls = new PlayerControls(activity, video, live, () -> {});
        FrameLayout root = new FrameLayout(activity);
        root.addView(video, new FrameLayout.LayoutParams(-1, -1));
        root.addView(controls, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
        activity.setContentView(root);
        controls.attach(fakePlayer(live));
        controls.ready();
        return controls;
    }

    private static View view(PlayerControls controls, int id) {
        View result = controls.findViewById(id);
        assertNotNull("Expected player control " + id, result);
        return result;
    }

    private static void measure(PlayerControls controls, int width, int height) {
        WindowInsetsCompat insets = new WindowInsetsCompat.Builder()
            .setInsets(WindowInsetsCompat.Type.systemBars(), Insets.of(SAFE_EDGE, 26, SAFE_EDGE, 30))
            .setInsetsIgnoringVisibility(WindowInsetsCompat.Type.systemBars(),
                Insets.of(SAFE_EDGE, 26, SAFE_EDGE, 30)).build();
        ViewCompat.dispatchApplyWindowInsets(controls, insets);
        controls.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(height, View.MeasureSpec.EXACTLY));
        controls.layout(0, 0, width, height);
    }

    private static Rect bounds(PlayerControls controls, int id) {
        View target = view(controls, id);
        Rect result = new Rect(0, 0, target.getWidth(), target.getHeight());
        controls.offsetDescendantRectToMyCoords(target, result);
        return result;
    }

    @Test public void landscapeVodKeepsSafeHeaderSeekAndOneRowOfActions() {
        try (ActivityScenario<PlayerActivity> scenario = launch()) {
            scenario.onActivity(activity -> {
                PlayerControls controls = mount(activity, false);
                try {
                    for (int width : new int[]{2400, 2340, 1920}) { // 20:9, 19.5:9, 16:9 at 1080p.
                        measure(controls, width, 1080);
                        assertEquals(View.VISIBLE, view(controls, R.id.wv_player_seek).getVisibility());
                        TextView title = (TextView) view(controls, R.id.wv_player_title);
                        assertNotNull(title.getEllipsize());
                        assertEquals(1, title.getMaxLines());

                        Rect back = bounds(controls, R.id.wv_player_back);
                        Rect name = bounds(controls, R.id.wv_player_title);
                        assertTrue("header honors left system inset", back.left >= SAFE_EDGE);
                        assertTrue("back and title share header without overlap", back.right <= name.left);
                        Rect rewind = bounds(controls, R.id.wv_player_minus);
                        Rect toggle = bounds(controls, R.id.wv_player_toggle);
                        Rect forward = bounds(controls, R.id.wv_player_plus);
                        assertTrue("transport is horizontal and centered",
                            rewind.right <= toggle.left && toggle.right <= forward.left
                            && Math.abs(toggle.centerX() - width / 2) <= 4);
                        assertTrue("transport is on one horizontal axis",
                            Math.abs(rewind.centerY() - toggle.centerY()) <= 2
                            && Math.abs(forward.centerY() - toggle.centerY()) <= 2);
                        Rect seek = bounds(controls, R.id.wv_player_seek);
                        Rect lock = bounds(controls, R.id.wv_player_lock);
                        Rect fit = bounds(controls, R.id.wv_player_fit);
                        assertTrue("seek is sizable and above bottom actions",
                            seek.width() > width / 3 && seek.bottom <= lock.top);
                        assertTrue("bottom actions are a single row within safe edges",
                            lock.right <= fit.left && Math.abs(lock.centerY() - fit.centerY()) <= 2
                            && lock.left >= SAFE_EDGE && fit.right <= width - SAFE_EDGE);
                        View tracks = view(controls, R.id.wv_player_tracks);
                        if (tracks.getVisibility() == View.VISIBLE) {
                            Rect audio = bounds(controls, R.id.wv_player_tracks);
                            assertTrue(lock.right <= audio.left && audio.right <= fit.left
                                && Math.abs(audio.centerY() - lock.centerY()) <= 2);
                        }
                        assertFalse(((TextView) view(controls, R.id.wv_player_duration))
                            .getText().toString().contains("--:--"));
                    }
                } finally {
                    controls.detach();
                }
            });
        }
    }

    @Test public void liveHasBadgeAndPlayButNoSeekOrSkipButtons() {
        try (ActivityScenario<PlayerActivity> scenario = launch()) {
            scenario.onActivity(activity -> {
                PlayerControls controls = mount(activity, true);
                try {
                    measure(controls, 1920, 1080);
                    assertTrue(view(controls, R.id.wv_player_live).isShown());
                    assertTrue(view(controls, R.id.wv_player_toggle).isShown());
                    assertNull(controls.findViewById(R.id.wv_player_minus));
                    assertNull(controls.findViewById(R.id.wv_player_plus));
                    assertFalse(view(controls, R.id.wv_player_seek).isShown());
                } finally {
                    controls.detach();
                }
            });
        }
    }

    @Test public void enhancedLiveGuideKeepsSixControlsInOneSafeRow() {
        try (ActivityScenario<PlayerActivity> scenario = launch()) {
            scenario.onActivity(activity -> {
                activity.getIntent().putExtra("liveActions", true)
                    .putExtra("epgNow", "Jornal").putExtra("epgNext", "Esportes");
                PlayerControls controls = mount(activity, true);
                try {
                    for (int[] size : new int[][]{{1920, 1080}, {1280, 720}, {2340, 1080}}) {
                        measure(controls, size[0], size[1]);
                        int x = SAFE_EDGE, y = bounds(controls, R.id.wv_live_channels).centerY();
                        for (int id : new int[]{R.id.wv_live_channels, R.id.wv_live_favorite,
                                R.id.wv_live_schedule, R.id.wv_player_fit, R.id.wv_live_reload,
                                R.id.wv_live_diagnostics}) {
                            View item = view(controls, id);
                            assertTrue(item.isShown());
                            assertTrue(item.isFocusable());
                            Rect rect = bounds(controls, id);
                            assertTrue(rect.left >= x && rect.right <= size[0] - SAFE_EDGE);
                            assertEquals(y, rect.centerY());
                            x = rect.right;
                        }
                    }
                } finally {
                    controls.detach();
                }
            });
        }
    }

    @Test public void lockingLeavesNoFixedUnlockAndTapRevealsOnlyTheChip() {
        try (ActivityScenario<PlayerActivity> scenario = launch()) {
            PlayerControls[] created = new PlayerControls[1];
            try {
                scenario.onActivity(activity -> {
                    PlayerControls controls = created[0] = mount(activity, false);
                    measure(controls, 2340, 1080);
                    assertTrue(view(controls, R.id.wv_player_lock).performClick());
                    assertFalse(view(controls, R.id.wv_player_chrome).isShown());
                    assertFalse(view(controls, R.id.wv_player_unlock).isShown());
                    long now = SystemClock.uptimeMillis();
                    float x = controls.getWidth() / 2f, y = controls.getHeight() / 2f;
                    MotionEvent down = MotionEvent.obtain(now, now, MotionEvent.ACTION_DOWN, x, y, 0);
                    MotionEvent up = MotionEvent.obtain(now, now + 34, MotionEvent.ACTION_UP, x, y, 0);
                    try {
                        controls.dispatchTouchEvent(down);
                        controls.dispatchTouchEvent(up);
                    } finally {
                        down.recycle();
                        up.recycle();
                    }
                });
                SystemClock.sleep(ViewConfiguration.getDoubleTapTimeout() + 120L);
                scenario.onActivity(activity -> {
                    PlayerControls controls = created[0];
                    assertFalse(view(controls, R.id.wv_player_chrome).isShown());
                    assertTrue(view(controls, R.id.wv_player_unlock).isShown());
                    assertTrue(view(controls, R.id.wv_player_unlock).performClick());
                    assertTrue(view(controls, R.id.wv_player_chrome).isShown());
                    assertFalse(view(controls, R.id.wv_player_unlock).isShown());
                });
            } finally {
                if (created[0] != null) scenario.onActivity(activity -> created[0].detach());
            }
        }
    }
}
