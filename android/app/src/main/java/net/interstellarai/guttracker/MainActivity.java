package net.interstellarai.guttracker;

import android.app.Activity;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.TextView;

/** A placeholder, so the app can be installed from Play before the web app exists. */
public class MainActivity extends Activity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        TextView text = new TextView(this);
        text.setText(R.string.coming_soon);
        text.setTextSize(20);
        text.setGravity(Gravity.CENTER);
        setContentView(text);
    }
}
