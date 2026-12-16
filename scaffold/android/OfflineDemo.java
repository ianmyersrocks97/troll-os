package org.hexgenie.hive;

import java.nio.charset.StandardCharsets;
import java.util.UUID;

/** Fixed historical receipt only. No transport, imported intents or task dispatch. */
public final class OfflineDemo {
    public static final UUID JOB = UUID.nameUUIDFromBytes(W28Receipt.JOB.getBytes(StandardCharsets.US_ASCII));
    private static final UUID EFFECT = UUID.nameUUIDFromBytes(
        ("notes-checklist-" + W28Receipt.JOB).getBytes(StandardCharsets.US_ASCII));
    private final HandoffClient client;
    private UUID session;
    private boolean duplicate;

    public OfflineDemo(HandoffClient.Journal journal) {
        client = new HandoffClient(journal, JOB, EFFECT, 1);
        if (client.resultDigest() != null && !W28Receipt.RESULT.equals(client.resultDigest()))
            throw new SecurityException("unexpected result");
    }

    public String status() {
        if (client.isRevoked()) return "Revoked";
        if (client.resultDigest() != null) return duplicate ? "Duplicate ignored" : "Saved once";
        return session == null ? "Disconnected" : "Connected";
    }

    public void connect() { session = client.reconnect(); }
    public void disconnect() { client.interrupt(); session = null; }
    public void receive() {
        if (session == null && W28Receipt.RESULT.equals(client.resultDigest())) {
            // Reopened terminal record. Compare locally without granting a new session.
            duplicate = true;
        } else {
            duplicate = !client.observe(session, JOB, EFFECT, 1, W28Receipt.RESULT);
        }
    }
    public void revoke() { client.revoke(); session = null; }
}
