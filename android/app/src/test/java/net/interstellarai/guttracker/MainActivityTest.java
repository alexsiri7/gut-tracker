package net.interstellarai.guttracker;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import com.google.androidbrowserhelper.trusted.LauncherActivity;
import com.google.androidbrowserhelper.trusted.ManageDataLauncherActivity;
import java.util.concurrent.TimeUnit;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.shadows.ShadowLooper;
import org.robolectric.shadows.ShadowPackageManager;
import org.robolectric.util.ReflectionHelpers;

/** A copy that Play did not install, on a phone whose browser has no full-screen mode. */
@RunWith(RobolectricTestRunner.class)
public class MainActivityTest {

    // The library counts launchers in this process, and closes one that is not the only one.
    @Before
    public void startANewProcess() {
        ReflectionHelpers.setStaticField(LauncherActivity.class, "sLauncherActivitiesAlive", 0);
    }

    @Test
    public void asksPlayThenOpensTheWebAppAndCloses() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        installBrowser(context);

        Intent drawer = new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        ActivityController<MainActivity> controller = Robolectric.buildActivity(MainActivity.class, drawer).create();
        MainActivity activity = controller.get();
        assertNull(Shadows.shadowOf(activity).peekNextStartedActivity());

        controller.start().resume().visible();
        ShadowLooper.idleMainLooper(3, TimeUnit.SECONDS);

        Intent opened = Shadows.shadowOf(activity).getNextStartedActivity();
        assertEquals("https://gut-tracker.interstellarai.net/", opened.getDataString());
        assertNull(Shadows.shadowOf(activity).getNextStartedActivity());
        assertTrue(activity.isFinishing());
    }

    @Test
    public void leavingWhilePlayIsAskedDoesNotOpenTheWebApp() {
        Context context = RuntimeEnvironment.getApplication();
        installBrowser(context);
        Intent drawer = new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        // Not made visible, which could let Play's answer arrive first.
        ActivityController<MainActivity> controller = Robolectric.buildActivity(MainActivity.class, drawer).create();
        MainActivity activity = controller.get();
        assertNull(Shadows.shadowOf(activity).peekNextStartedActivity());
        // It is waiting for Play, not closing as a second launcher would.
        assertFalse(activity.isFinishing());

        controller.destroy();
        ShadowLooper.idleMainLooper(3, TimeUnit.SECONDS);

        assertNull(Shadows.shadowOf(activity).getNextStartedActivity());
    }

    /** A phone throws at every opening if this is missing. Robolectric does not. */
    @Test
    public void theActivityThatTheLibrarySwitchesAsItOpensTheWebAppIsDeclared() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        ComponentName manageData = new ComponentName(context, ManageDataLauncherActivity.class);
        assertNotNull(context.getPackageManager().getActivityInfo(manageData, PackageManager.MATCH_DISABLED_COMPONENTS));
    }

    private static void installBrowser(Context context) {
        ComponentName browser = new ComponentName("browser", "browser.Main");
        IntentFilter pages = new IntentFilter(Intent.ACTION_VIEW);
        pages.addCategory(Intent.CATEGORY_BROWSABLE);
        pages.addCategory(Intent.CATEGORY_DEFAULT);
        pages.addDataScheme("http");
        pages.addDataScheme("https");
        ShadowPackageManager packages = Shadows.shadowOf(context.getPackageManager());
        packages.addActivityIfNotPresent(browser);
        packages.addIntentFilterForActivity(browser, pages);
    }
}
