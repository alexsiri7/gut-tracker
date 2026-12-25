package net.interstellarai.guttracker.acceptance;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

import android.Manifest;
import android.app.ActivityManager;
import android.app.Instrumentation;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.net.Uri;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityNodeInfo;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import androidx.test.uiautomator.By;
import androidx.test.uiautomator.BySelector;
import androidx.test.uiautomator.UiDevice;
import androidx.test.uiautomator.UiObject2;
import androidx.test.uiautomator.Until;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;
import org.junit.Test;
import org.junit.runner.RunWith;

/** One test per scenario of openspec/specs/android-app/spec.md. */
@RunWith(AndroidJUnit4.class)
public class AndroidAppTest {

    private static final String APP = "net.interstellarai.guttracker";
    private static final String PLAY = "com.android.vending";
    private static final String CHROME = "com.android.chrome";
    private static final BySelector SIGN_IN = By.clazz("android.widget.Button").text(
        Pattern.compile("sign in\\b.*", Pattern.CASE_INSENSITIVE)
    );
    /** Chrome shows it around every page that is not part of the app. */
    private static final BySelector ADDRESS_BAR = By.res(CHROME, "toolbar");

    private static final long LOAD_MS = 30_000;
    private static final long TESTER_MS = 180_000;

    private final Instrumentation instrumentation = InstrumentationRegistry.getInstrumentation();
    private final UiDevice phone = UiDevice.getInstance(instrumentation);
    private final Context context = instrumentation.getContext();
    private final PackageManager packages = context.getPackageManager();

    @Test
    public void testerInstallsTheApp() throws Exception {
        ResolveInfo entry = drawerEntry();
        assertEquals("Installed by", PLAY, packages.getInstallSourceInfo(APP).getInstallingPackageName());
        assertEquals("Name in the app drawer", "gut-tracker", entry.loadLabel(packages).toString());
        assertNotEquals("The app has no icon of its own", 0, entry.getIconResource());

        open(entry);
    }

    // Expected to fail until #15 shows the web app in the Android app.
    @Test(expected = AssertionError.class)
    public void signingIn() {
        open(drawerEntry());
        UiObject2 signIn = phone.wait(Until.findObject(SIGN_IN), LOAD_MS);
        assertNotNull("The app offers no sign-in; if it is signed in, sign out first", signIn);
        signIn.click();

        // The tester answers Google's questions on the phone.
        phone.wait(Until.hasObject(ADDRESS_BAR), LOAD_MS);
        assertTrue(
            "Sign-in did not return to the full-screen app",
            phone.wait(device -> !device.hasObject(ADDRESS_BAR) && !webPage().isEmpty() && !device.hasObject(SIGN_IN), TESTER_MS)
        );
        assertTrue("Sign-in ended outside the app", isOpen());
        List<String> inApp = settledWebPage();

        String webApp = InstrumentationRegistry.getArguments().getString("webApp");
        if (webApp == null) throw new IllegalArgumentException("Pass the web app's address as webApp");
        context.startActivity(
            new Intent(Intent.ACTION_VIEW, Uri.parse(webApp)).setPackage(CHROME).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        );
        if (!phone.wait(Until.hasObject(ADDRESS_BAR), LOAD_MS)) throw new IllegalStateException("Chrome did not open");
        assertEquals("What the browser shows", inApp, settledWebPage());
    }

    /** What the app drawer lists for the app: one entry with its name and icon. */
    private ResolveInfo drawerEntry() {
        Intent drawer = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER).setPackage(APP);
        List<ResolveInfo> entries = packages.queryIntentActivities(drawer, 0);
        assertEquals("Entries in the app drawer", 1, entries.size());
        return entries.get(0);
    }

    private void open(ResolveInfo entry) {
        phone.pressHome();
        context.startActivity(
            new Intent(Intent.ACTION_MAIN)
                .addCategory(Intent.CATEGORY_LAUNCHER)
                .setClassName(APP, entry.activityInfo.name)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        );
        assertTrue("The app did not open", phone.wait(device -> isOpen(), LOAD_MS));
    }

    /** The app may show its page through Chrome, so this looks at whose task is in front. */
    private boolean isOpen() {
        instrumentation.getUiAutomation().adoptShellPermissionIdentity(Manifest.permission.GET_TASKS, "android.permission.REAL_GET_TASKS");
        try {
            ActivityManager.RunningTaskInfo front = context
                .getSystemService(ActivityManager.class)
                .getRunningTasks(1)
                .get(0);
            return (
                front.baseIntent.getComponent().getPackageName().equals(APP) &&
                front.topActivity != null &&
                phone.hasObject(By.pkg(front.topActivity.getPackageName()))
            );
        } finally {
            instrumentation.getUiAutomation().dropShellPermissionIdentity();
        }
    }

    private List<String> settledWebPage() {
        List<String> before;
        List<String> now = webPage();
        long deadline = SystemClock.uptimeMillis() + LOAD_MS;
        do {
            before = now;
            SystemClock.sleep(3_000);
            now = webPage();
        } while ((now.isEmpty() || !now.equals(before)) && SystemClock.uptimeMillis() < deadline);
        return now;
    }

    /** All text of the web page in front, also what is scrolled out of view. */
    private List<String> webPage() {
        List<String> text = new ArrayList<>();
        AccessibilityNodeInfo window = instrumentation.getUiAutomation().getRootInActiveWindow();
        if (window != null) collectText(window, false, text);
        return text;
    }

    private static void collectText(AccessibilityNodeInfo node, boolean inPage, List<String> text) {
        if (inPage) {
            if (node.getText() != null) text.add(node.getText().toString());
            if (node.getContentDescription() != null) text.add(node.getContentDescription().toString());
        }
        boolean page = inPage || "android.webkit.WebView".contentEquals(node.getClassName());
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo child = node.getChild(i);
            if (child != null) collectText(child, page, text);
        }
    }
}
