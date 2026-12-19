package online.whovision.tv;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import org.junit.Test;
import org.junit.runner.RunWith;

@RunWith(AndroidJUnit4.class)
public class TvLauncherTest {
    @Test
    public void launcherAndPlayerOrientationsAreDeclared() throws PackageManager.NameNotFoundException {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        assertEquals("online.whovision.tv", context.getPackageName());
        PackageManager pm = context.getPackageManager();
        Intent leanback = new Intent(Intent.ACTION_MAIN);
        leanback.addCategory(Intent.CATEGORY_LEANBACK_LAUNCHER);
        leanback.setPackage(context.getPackageName());
        assertNotNull(pm.resolveActivity(leanback, 0));
        assertEquals(ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED,
            pm.getActivityInfo(new ComponentName(context, MainActivity.class), 0).screenOrientation);
        assertEquals(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE,
            pm.getActivityInfo(new ComponentName(context, PlayerActivity.class), 0).screenOrientation);
    }
}
