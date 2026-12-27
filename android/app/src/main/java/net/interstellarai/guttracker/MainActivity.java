package net.interstellarai.guttracker;

import android.os.Bundle;
import com.google.android.play.core.appupdate.AppUpdateManagerFactory;
import com.google.androidbrowserhelper.trusted.LauncherActivity;

/**
 * Opens the web app full screen in Chrome and closes. Chrome then covers the app,
 * so a question about an update has to come first.
 */
public class MainActivity extends LauncherActivity {

    private PlayUpdate update;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // The web app is already open.
        if (isFinishing()) return;
        update = new PlayUpdate(this, AppUpdateManagerFactory.create(getApplicationContext()), this::launchTwa);
        update.start();
    }

    @Override
    protected boolean shouldLaunchImmediately() {
        return false;
    }

    @Override
    protected void onDestroy() {
        if (update != null) update.onDestroy();
        super.onDestroy();
    }
}
