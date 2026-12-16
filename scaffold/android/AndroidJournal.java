package org.hexgenie.hive;

import android.content.Context;
import android.util.AtomicFile;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

/** One owner per job, off the UI thread. Only opaque IDs and digests persist. */
public final class AndroidJournal implements HandoffClient.Journal {
    private final AtomicFile record;

    public AndroidJournal(Context context, UUID job) {
        record = new AtomicFile(new File(context.getNoBackupFilesDir(), "hive-" + job.toString()));
    }

    public String read() {

        try {
            return new String(record.readFully(), StandardCharsets.US_ASCII);
        } catch (IOException failure) {
            if (failure instanceof java.io.FileNotFoundException && !record.getBaseFile().exists()) return null;
            throw new IllegalStateException("unreadable checkpoint", failure);
        }
    }

    public void commit(String encoded) {
        FileOutputStream stream = null;
        try {
            stream = record.startWrite();
            stream.write(encoded.getBytes(StandardCharsets.US_ASCII));
            stream.getFD().sync();
            record.finishWrite(stream);
        } catch (IOException failure) {
            if (stream != null) record.failWrite(stream);
            throw new IllegalStateException("storage failed", failure);
        }
        if (!encoded.equals(read())) throw new IllegalStateException("checkpoint mismatch");
    }
}

