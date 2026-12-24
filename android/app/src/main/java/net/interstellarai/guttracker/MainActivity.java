package net.interstellarai.guttracker;

import android.app.Activity;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.TextView;

/** Placeholder until the web app can be wrapped (#15). */
public class MainActivity extends Activity {
    private PlayUpdate update;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        TextView text = new TextView(this);
        text.setText(R.string.coming_soon);
        text.setTextSize(20);
        text.setGravity(Gravity.CENTER);
        int padding = Math.round(24 * getResources().getDisplayMetrics().density);
        text.setPadding(padding, padding, padding, padding);
        setContentView(text);
        update = new PlayUpdate(this);
    }

    @Override
    protected void onResume() {
        super.onResume();
        update.onResume();
    }

    @Override
    protected void onPause() {
        update.onPause();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        update.onDestroy();
        super.onDestroy();
    }
}
