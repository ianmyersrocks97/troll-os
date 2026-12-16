package org.hexgenie.hive;

import android.app.Activity;
import android.graphics.Typeface;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Offline sample. A single serial owner survives rotation and writes only to private storage. */
public final class HandoffActivity extends Activity {
    private static final ExecutorService IO = Executors.newSingleThreadExecutor();
    private OfflineDemo demo;
    private TextView state;
    private Button connect, disconnect, receive, revoke, repeat;

    private TextView label(LinearLayout box, String text, int size, int color) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(size);
        view.setTextColor(color);
        view.setPadding(0, 12, 0, 12);
        box.addView(view);
        return view;
    }

    private Button button(LinearLayout box, String title, Runnable action) {
        Button button = new Button(this);
        button.setText(title);
        button.setAllCaps(false);
        button.setOnClickListener(v -> submit(action));
        button.setEnabled(false);
        box.addView(button);
        return button;
    }

    private void submit(Runnable action) {
        for (Button b : new Button[]{connect, disconnect, receive, revoke, repeat}) b.setEnabled(false);
        IO.execute(() -> {
            try {
                action.run();
                String status = demo.status();
                String message = status + (status.equals("Duplicate ignored") ? "  /  1 receipt" : "");
                runOnUiThread(() -> {
                    if (isDestroyed() || isFinishing()) return;
                    state.setText(message);
                    connect.setEnabled(status.equals("Disconnected"));
                    disconnect.setEnabled(status.equals("Connected"));
                    receive.setEnabled(status.equals("Connected"));
                    revoke.setEnabled(!status.equals("Revoked"));
                    repeat.setEnabled(status.equals("Duplicate ignored") || status.equals("Saved once"));
                });
            } catch (RuntimeException failure) {
                runOnUiThread(() -> state.setText("Checkpoint unavailable. Reopen the app to verify storage."));
            }
        });
    }

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(0xff101d28);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int margin = Math.round(24 * getResources().getDisplayMetrics().density);
        box.setPadding(margin, 2 * margin, margin, 2 * margin);
        scroll.addView(box);
        label(box, "HIVE    /    OFFLINE DEMO", 13, 0xff82ebd2).setTypeface(Typeface.MONOSPACE);
        label(box, "Deadline checklist", 28, 0xffffffff);
        label(box, "W28 Notes  /  " + W28Receipt.JOB, 14, 0xff82ebd2).setTypeface(Typeface.MONOSPACE);
        label(box, "Synthetic Windows result, withdrawn after testing. Only its identifier and digest are on this device.", 16, 0xffc5d6df);
        state = label(box, "Opening checkpoint...", 18, 0xff82ebd2);
        state.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        connect = button(box, "Start fresh session", () -> demo.connect());
        disconnect = button(box, "Disconnect", () -> demo.disconnect());
        receive = button(box, "Save sample receipt", () -> demo.receive());
        revoke = button(box, "Revoke this sample", () -> demo.revoke());
        repeat = button(box, "Redeliver sample receipt", () -> demo.receive());
        label(box, "Rotation disconnects a pending session. Saved and revoked states survive restart. Redelivery never creates a second receipt.", 14, 0xffc5d6df);
        setContentView(scroll);
        submit(() -> demo = new OfflineDemo(new AndroidJournal(this, OfflineDemo.JOB)));
    }

    @Override protected void onStop() {
        super.onStop();
        submit(() -> { if (demo != null) demo.disconnect(); });
    }
}
