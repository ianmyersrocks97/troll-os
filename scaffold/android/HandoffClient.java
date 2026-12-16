package org.hexgenie.hive;

import java.util.Objects;
import java.util.UUID;

/**
 * Client projection for one authenticated HIVE checkpoint. No executor, model,
 * network endpoint, credential or raw task data. The transport must authenticate
 * peer, revision and result before invoking these methods on one owner thread.
 */
public final class HandoffClient {
    public interface Journal {
        String read();
        void commit(String encoded);
    }

    private final Journal journal;
    private final UUID job;
    private final UUID effect;
    private final long revision;
    private String result;
    private UUID session;
    private boolean revoked;
    private boolean uncertain;

    private void requireKnown() {
        if (uncertain) throw new IllegalStateException("reopen journal before continuing");
    }

    /** A write can succeed even when its acknowledgement fails. Never retry in place. */
    private void persist(String state) {
        requireKnown();
        uncertain = true;
        String encoded = prefix() + state;
        journal.commit(encoded);
        if (!encoded.equals(journal.read())) throw new IllegalStateException("uncertain checkpoint");
        uncertain = false;
    }

    /** Job and effect are opaque UUIDs from the trusted pairing layer. */
    public HandoffClient(Journal journal, UUID job, UUID effect, long revision) {
        this.journal = Objects.requireNonNull(journal);
        this.job = Objects.requireNonNull(job);
        this.effect = Objects.requireNonNull(effect);
        if (revision < 1) throw new IllegalArgumentException("revision");
        this.revision = revision;
        String saved = journal.read();
        if (saved == null) {
            persist("pending");
        } else {
            if (!saved.startsWith(prefix())) throw new SecurityException("checkpoint mismatch");
            String state = saved.substring(prefix().length());
            if (state.equals("revoked")) revoked = true;
            else if (state.matches("[0-9a-f]{64}")) result = state;
            else if (!state.equals("pending")) throw new SecurityException("invalid checkpoint");
        }
    }

    private String prefix() {
        return "hive-v1:" + job + ":" + effect + ":" + revision + ":";
    }

    public void interrupt() { session = null; }

    /** Fresh correlation token for observation only. Never re-dispatch the effect. */
    public UUID reconnect() {
        requireKnown();
        if (revoked || result != null) throw new IllegalStateException("terminal");
        session = UUID.randomUUID();
        return session;
    }

    public void revoke() {
        requireKnown();
        interrupt();
        revoked = true;
        result = null;
        persist("revoked");
    }

    /** Publish by reading the committed state. Repeated receipts never append. */
    public boolean observe(UUID token, UUID task, UUID effectId, long version,
                           String verifiedSha256) {
        requireKnown();
        if (revoked || session == null || !session.equals(token)
                || !job.equals(task) || !effect.equals(effectId) || revision != version)
            throw new SecurityException("stale or unrelated observation");
        if (verifiedSha256 == null || !verifiedSha256.matches("[0-9a-f]{64}"))
            throw new IllegalArgumentException("invalid result digest");
        if (result != null) {
            if (!verifiedSha256.equals(result)) throw new SecurityException("conflicting result");
            return false;
        }
        persist(verifiedSha256);
        result = verifiedSha256;
        return true;
    }

    public boolean isRevoked() { requireKnown(); return revoked; }
    public String resultDigest() { requireKnown(); return result; }
}
