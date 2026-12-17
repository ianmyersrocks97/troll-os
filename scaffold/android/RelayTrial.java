package org.hexgenie.hive;

import android.app.Activity;
import android.net.LocalServerSocket;
import android.net.LocalSocket;
import android.os.Bundle;
import android.widget.TextView;
import java.io.DataInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import javax.crypto.spec.SecretKeySpec;

/** Dedicated emulator trial. No network permission, arbitrary tasks, files or commands. */
public final class RelayTrial extends Activity {
    private TextView status;
    private volatile LocalServerSocket listener;
    private volatile boolean closing;
    private void show(String text) {
        runOnUiThread(() -> { if (!closing) status.setText("HIVE   /   W28\n\n" + text); });
    }

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        status = new TextView(this);
        status.setPadding(54, 110, 54, 40);
        status.setTextSize(21);
        status.setBackgroundColor(0xff101d28);
        status.setTextColor(0xff82ebd2);
        setContentView(status);
        new Thread(this::trial, "w28-trial").start();
    }

    @Override protected void onStop() {
        closing = true;
        LocalServerSocket socket = listener;
        if (socket != null) try { socket.close(); } catch (IOException ignored) {}
        super.onStop();
        finish();
    }

    private static byte[] read(DataInputStream in, int length) throws IOException {
        if (length < 1 || length > 1024) throw new IOException();
        byte[] data = new byte[length];
        in.readFully(data);
        return data;
    }

    private LocalSocket accept() throws IOException {
        LocalSocket channel = listener.accept();
        channel.setSoTimeout(4000);
        int uid = channel.getPeerCredentials().getUid();
        if (closing || (uid != 0 && uid != 2000)) {
            channel.close();
            throw new IOException();
        }
        return channel;
    }

    private PairedReceipt enroll(AndroidJournal store) throws IOException {
        try (LocalSocket privatePipe = accept()) {
            DataInputStream in = new DataInputStream(privatePipe.getInputStream());
            PairedReceipt result = new PairedReceipt(new String(read(in,32), StandardCharsets.US_ASCII),
                    new SecretKeySpec(read(in,32), "AES"), store);
            result.reconnect();
            privatePipe.getOutputStream().write(1);
            return result;
        }
    }

    private void trial() {
        try {
            AndroidJournal journal = new AndroidJournal(this, OfflineDemo.JOB);
            OfflineDemo existing = new OfflineDemo(journal);
            if (!existing.status().equals("Disconnected")) {
                show("Saved state after relaunch\n\n" + existing.status());
                return;
            }
            try (LocalServerSocket control = new LocalServerSocket("hive.w28.trial.pair")) {
                listener = control;
                if (closing) return;
                show("Synthetic checklist\n\nWaiting for local test pairing");
                PairedReceipt old = enroll(journal);
                old.disconnect();
                PairedReceipt current = enroll(journal);
                try (LocalServerSocket relay = new LocalServerSocket("hive.w28.trial.data")) {
                    listener = relay;
                    for (int i=0; i<7 && !closing; i++) {
                        try (LocalSocket socket = accept()) {
                            DataInputStream in = new DataInputStream(socket.getInputStream());
                            long seq = in.readLong();
                            byte[] nonce = read(in,12), data = read(in,in.readUnsignedShort());
                            if (closing) return;
                            int outcome;
                            try {
                                boolean created = (i == 0 ? old : current).receive(seq, nonce, data);
                                outcome = created ? 1 : 2;
                            } catch (GeneralSecurityException | SecurityException refused) {
                                outcome = 0;
                            }
                            if (outcome != (i == 3 ? 1 : i == 5 ? 2 : 0)) throw new IOException();
                            if (i == 5) current.revoke();
                            socket.getOutputStream().write(outcome);
                        }
                    }
                    if (!new OfflineDemo(journal).status().equals("Revoked")) throw new IOException();
                    show("Encrypted checklist trial complete\n\n1 receipt saved\n1 duplicate ignored\n5 deliveries refused\n\nAccess revoked");
                }
            }
        } catch (Exception error) {
            show("Trial unavailable. Reopen to inspect the saved state.");
        }
    }
}
