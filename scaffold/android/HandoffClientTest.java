package org.hexgenie.hive;

import java.util.UUID;

public final class HandoffClientTest {
    static final UUID JOB = UUID.randomUUID(), EFFECT = UUID.randomUUID();
    static final String HASH = String.format("%064x", 42);
    static final class Memory implements HandoffClient.Journal {
        String entry;
        boolean fail, lostAck;
        int writes;
        public String read() { return entry; }
        public void commit(String value) {
            if (fail) throw new IllegalStateException("injected");
            entry = value;
            writes++;
            if (lostAck) throw new IllegalStateException("simulated lost acknowledgement");
        }
    }

    static void refused(Runnable action) {
        try { action.run(); }
        catch (IllegalStateException | SecurityException | IllegalArgumentException expected) { return; }
        throw new AssertionError("accepted invalid transition");
    }

    static void check(boolean valid) {
        if (!valid) throw new AssertionError("bad client state");
    }

    public static void main(String[] args) {
        Memory db = new Memory();
        HandoffClient first = new HandoffClient(db, JOB, EFFECT, 7);
        UUID old = first.reconnect();
        first.interrupt();
        refused(() -> first.observe(old, JOB, EFFECT, 7, HASH));
        HandoffClient next = new HandoffClient(db, JOB, EFFECT, 7);
        UUID fresh = next.reconnect();
        refused(() -> next.observe(old, JOB, EFFECT, 7, HASH));
        refused(() -> next.observe(fresh, EFFECT, EFFECT, 7, HASH));
        refused(() -> next.observe(fresh, JOB, JOB, 7, HASH));
        refused(() -> next.observe(fresh, JOB, EFFECT, 6, HASH));
        refused(() -> next.observe(fresh, JOB, EFFECT, 7, "bad"));
        db.fail = true;
        refused(() -> next.observe(fresh, JOB, EFFECT, 7, HASH));
        db.fail = false;
        refused(next::resultDigest);
        refused(next::reconnect);
        refused(() -> next.observe(fresh, JOB, EFFECT, 7, HASH));
        HandoffClient resumed = new HandoffClient(db, JOB, EFFECT, 7);
        UUID current = resumed.reconnect();
        check(resumed.observe(current, JOB, EFFECT, 7, HASH));
        check(!resumed.observe(current, JOB, EFFECT, 7, HASH));
        refused(() -> resumed.observe(current, JOB, EFFECT, 7, String.format("%064x", 9)));

        Memory lost = new Memory();
        HandoffClient ambiguous = new HandoffClient(lost, JOB, EFFECT, 7);
        UUID correlation = ambiguous.reconnect();
        lost.lostAck = true;
        refused(() -> ambiguous.observe(correlation, JOB, EFFECT, 7, HASH));
        lost.lostAck = false;
        refused(ambiguous::resultDigest);
        refused(ambiguous::reconnect);
        refused(ambiguous::revoke);
        refused(() -> ambiguous.observe(correlation, JOB, EFFECT, 7, String.format("%064x", 9)));
        HandoffClient reconciled = new HandoffClient(lost, JOB, EFFECT, 7);
        check(HASH.equals(reconciled.resultDigest()) && lost.writes == 2);
        refused(reconciled::reconnect);
        HandoffClient restored = new HandoffClient(db, JOB, EFFECT, 7);
        check(HASH.equals(restored.resultDigest()) && db.writes == 2);
        refused(restored::reconnect);
        refused(() -> new HandoffClient(db, JOB, EFFECT, 8));
        restored.revoke();
        HandoffClient revoked = new HandoffClient(db, JOB, EFFECT, 7);
        check(revoked.resultDigest() == null);
        refused(revoked::reconnect);
        System.out.println("PASS JVM synthetic handoff: interrupt, restart, reconnect, stale session, target, revision, storage failure, lost acknowledgement, reopen, one result, conflict, revoke");
    }
}
