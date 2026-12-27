package net.interstellarai.guttracker;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import com.google.android.play.core.appupdate.AppUpdateInfo;
import com.google.android.play.core.appupdate.AppUpdateManager;
import com.google.android.play.core.appupdate.AppUpdateOptions;
import com.google.android.play.core.install.model.AppUpdateType;
import com.google.android.play.core.install.model.InstallStatus;
import com.google.android.play.core.install.model.UpdateAvailability;

/**
 * Offers the newer version of the app that Google Play has, before the web app
 * opens. It downloads while the app is in use; the next opening asks to restart on
 * it. Only an app that Play installed gets one: for any other, Play answers with an
 * error. Whatever Play answers, the web app opens.
 */
class PlayUpdate {

    private static final String TAG = "PlayUpdate";
    private static final long PLAY_ANSWERS_WITHIN_MS = 2_000;

    // Per process, so that a user who said no is not asked at every opening.
    private static boolean offered = false;
    private static boolean restartDeclined = false;

    private final Activity activity;
    private final AppUpdateManager play;
    private final Runnable openWebApp;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable finish = this::finish;
    private AlertDialog question;
    private boolean finished = false;

    PlayUpdate(Activity activity, AppUpdateManager play, Runnable openWebApp) {
        this.activity = activity;
        this.play = play;
        this.openWebApp = openWebApp;
    }

    void start() {
        handler.postDelayed(finish, PLAY_ANSWERS_WITHIN_MS);
        play.getAppUpdateInfo()
            .addOnSuccessListener(this::ask)
            .addOnFailureListener(e -> {
                Log.i(TAG, "Play has no answer about updates", e);
                finish();
            });
    }

    void onDestroy() {
        finished = true;
        handler.removeCallbacks(finish);
        if (question != null) question.dismiss();
    }

    private void finish() {
        if (finished) return;
        finished = true;
        handler.removeCallbacks(finish);
        openWebApp.run();
    }

    private void ask(AppUpdateInfo info) {
        // Play answered too late, or the user left.
        if (finished) return;
        handler.removeCallbacks(finish);
        if (info.installStatus() == InstallStatus.DOWNLOADED) {
            if (restartDeclined) finish();
            else askToRestart();
        } else if (
            !offered &&
            info.updateAvailability() == UpdateAvailability.UPDATE_AVAILABLE &&
            info.isUpdateTypeAllowed(AppUpdateType.FLEXIBLE)
        ) {
            offer(info);
        } else {
            finish();
        }
    }

    private void offer(AppUpdateInfo info) {
        offered = true;
        // Completes when the user has answered.
        play.startUpdateFlow(info, activity, AppUpdateOptions.defaultOptions(AppUpdateType.FLEXIBLE)).addOnCompleteListener(answer -> {
            if (!answer.isSuccessful()) Log.w(TAG, "Play did not offer the update", answer.getException());
            finish();
        });
    }

    private void askToRestart() {
        question = new AlertDialog.Builder(activity)
            .setMessage(R.string.update_ready)
            .setPositiveButton(R.string.update_restart, (dialog, which) ->
                play.completeUpdate().addOnFailureListener(e -> {
                    Log.w(TAG, "The update was not installed", e);
                    finish();
                })
            )
            .setNegativeButton(R.string.update_later, (dialog, which) -> declineRestart())
            .setOnCancelListener(dialog -> declineRestart())
            .show();
    }

    private void declineRestart() {
        restartDeclined = true;
        finish();
    }
}
