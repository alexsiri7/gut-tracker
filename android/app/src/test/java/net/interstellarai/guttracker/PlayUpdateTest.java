package net.interstellarai.guttracker;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import android.app.Activity;
import android.app.AlertDialog;
import com.google.android.gms.tasks.TaskCompletionSource;
import com.google.android.play.core.appupdate.AppUpdateInfo;
import com.google.android.play.core.appupdate.AppUpdateManager;
import com.google.android.play.core.appupdate.AppUpdateOptions;
import com.google.android.play.core.appupdate.testing.FakeAppUpdateManager;
import com.google.android.play.core.install.model.AppUpdateType;
import java.lang.reflect.Proxy;
import java.util.concurrent.TimeUnit;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.shadows.ShadowLooper;

/**
 * The web app must open whatever Play does. Not covered: the wait for the user's answer
 * to Play's own question, because FakeAppUpdateManager completes that at once.
 */
@RunWith(RobolectricTestRunner.class)
public class PlayUpdateTest {

    private final Activity activity = Robolectric.buildActivity(Activity.class).setup().get();
    private int opened = 0;

    @Test
    public void aSilentPlayDoesNotKeepTheWebAppClosed() {
        AppUpdateManager silent = (AppUpdateManager) Proxy.newProxyInstance(
            getClass().getClassLoader(),
            new Class<?>[] { AppUpdateManager.class },
            (proxy, method, args) -> new TaskCompletionSource<AppUpdateInfo>().getTask()
        );
        new PlayUpdate(activity, silent, () -> opened++).start();
        ShadowLooper.idleMainLooper();
        assertEquals(0, opened);
        ShadowLooper.idleMainLooper(5, TimeUnit.SECONDS);
        assertEquals(1, opened);
    }

    @Test
    public void aDownloadedUpdateIsAskedAboutBeforeTheWebAppOpens() {
        FakeAppUpdateManager play = new FakeAppUpdateManager(activity);
        play.setUpdateAvailable(2);
        play.startUpdateFlow(play.getAppUpdateInfo().getResult(), activity, AppUpdateOptions.defaultOptions(AppUpdateType.FLEXIBLE));
        play.userAcceptsUpdate();
        play.downloadStarts();
        play.downloadCompletes();

        new PlayUpdate(activity, play, () -> opened++).start();
        ShadowLooper.idleMainLooper(5, TimeUnit.SECONDS);
        AlertDialog question = ShadowAlertDialog.getLatestAlertDialog();
        assertTrue(question.isShowing());
        assertEquals(0, opened);

        question.getButton(AlertDialog.BUTTON_NEGATIVE).performClick();
        ShadowLooper.idleMainLooper();
        assertEquals(1, opened);
    }
}
