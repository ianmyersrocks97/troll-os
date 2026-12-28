package dev.hexgenie.companion;

import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.regex.Pattern;

/**
 * Pure-Java session-transition, timeout/destroy, and STOP generation fence for the Android companion.
 * Zero Android framework imports so unit tests can exercise exact native admission and cancellation semantics.
 */
public final class BridgeSessionGate {
    private static final Pattern STOP_TEXT_RE = Pattern.compile("^\\s*(?:stop|halt|emergency\\s+stop)\\s*[!.?]*\\s*$", Pattern.CASE_INSENSITIVE);

    private final AtomicLong sessionGen = new AtomicLong(0L);
    private final AtomicInteger sessionInFlight = new AtomicInteger(0);
    private final AtomicLong stopGen = new AtomicLong(0L);
    private final AtomicInteger stopInFlight = new AtomicInteger(0);
    private final AtomicBoolean destroyed = new AtomicBoolean(false);
    private Ticket activeSessionTicket = null;

    public static boolean isSessionOperation(String op) {
        return "pair".equals(op) || "unpair".equals(op);
    }

    public static boolean isStopOperation(String op, String payloadJson) {
        if ("stop".equals(op)) return true;
        if (!"sendCommand".equals(op) || payloadJson == null || payloadJson.trim().isEmpty()) return false;
        try {
            Map<String, Object> obj = MiniJson.parseObject(payloadJson);
            Object txt = obj.get("text");
            return txt instanceof String && STOP_TEXT_RE.matcher((String) txt).matches();
        } catch (RuntimeException ignored) {
            return false;
        }
    }

    public final class Ticket implements CoordinatorBridge.CommitFence {
        public final long reqGen;
        public final long reqStopGen;
        public final boolean isSessionMut;
        public final boolean isStop;
        private final AtomicBoolean released = new AtomicBoolean(false);

        Ticket(long reqGen, long reqStopGen, boolean isSessionMut, boolean isStop) {
            this.reqGen = reqGen;
            this.reqStopGen = reqStopGen;
            this.isSessionMut = isSessionMut;
            this.isStop = isStop;
        }

        @Override public boolean isCurrent() {
            if (destroyed.get() || reqGen != sessionGen.get()) return false;
            if (isSessionMut) return true;
            if (sessionInFlight.get() > 0) return false;
            if (isStop) return true;
            return reqStopGen == stopGen.get() && stopInFlight.get() == 0;
        }

        public void finish() {
            if (!released.compareAndSet(false, true)) return;
            if (isSessionMut) {
                synchronized (BridgeSessionGate.this) {
                    if (activeSessionTicket == this) activeSessionTicket = null;
                }
                decFloor(sessionInFlight);
            }
            if (isStop) {
                stopGen.incrementAndGet();
                decFloor(stopInFlight);
            }
        }

        public void invalidateOnTimeout() {
            if (isSessionMut) sessionGen.compareAndSet(reqGen, reqGen + 1L);
            finish();
        }
    }

    private static void decFloor(AtomicInteger counter) {
        while (true) {
            int cur = counter.get();
            if (cur <= 0 || counter.compareAndSet(cur, cur - 1)) return;
        }
    }

    public synchronized Ticket admit(String op, String payloadJson) throws CoordinatorBridge.SupersededException {
        if (destroyed.get()) throw new CoordinatorBridge.SupersededException("Activity destroyed");
        boolean isSessionMut = isSessionOperation(op);
        boolean isStop = isStopOperation(op, payloadJson);
        if (isSessionMut) {
            if (activeSessionTicket != null) activeSessionTicket.finish();
            long g = sessionGen.incrementAndGet();
            long sg = stopGen.incrementAndGet();
            sessionInFlight.incrementAndGet();
            Ticket t = new Ticket(g, sg, true, false);
            activeSessionTicket = t;
            return t;
        }
        if (sessionInFlight.get() > 0) {
            throw new CoordinatorBridge.SupersededException("Pairing or unpairing in progress");
        }
        if (isStop) {
            long g = sessionGen.get();
            long sg = stopGen.incrementAndGet();
            stopInFlight.incrementAndGet();
            return new Ticket(g, sg, false, true);
        }
        if (stopInFlight.get() > 0) {
            throw new CoordinatorBridge.SupersededException("STOP is in flight");
        }
        return new Ticket(sessionGen.get(), stopGen.get(), false, false);
    }

    public synchronized void destroy() {
        destroyed.set(true);
        if (activeSessionTicket != null) {
            activeSessionTicket.finish();
            activeSessionTicket = null;
        }
        sessionGen.incrementAndGet();
        stopGen.incrementAndGet();
    }
}
