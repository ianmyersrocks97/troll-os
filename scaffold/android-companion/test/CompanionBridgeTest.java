package dev.hexgenie.companion;

import org.hexgenie.hive.HandoffClient;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Offline unit tests + live Coordinator pinned-HTTPS Python<->Java round-trip verification.
 * Usage:
 *   java ... CompanionBridgeTest
 *   java ... CompanionBridgeTest --live <httpsBaseUrl> <certSha256> <challengeId> <nonce> <pairingSecret>
 */
public final class CompanionBridgeTest {
    private static final class MemKeyStore implements CoordinatorBridge.KeyStore {
        final Map<String, String> kv = new HashMap<>();
        final Map<UUID, String> journals = new HashMap<>();
        @Override public String load(String key) { return kv.get(key); }
        @Override public void save(String key, String value) { kv.put(key, value); }
        @Override public HandoffClient.Journal journalFor(UUID jobId) {
            return new HandoffClient.Journal() {
                @Override public String read() { return journals.get(jobId); }
                @Override public void commit(String encoded) { journals.put(jobId, encoded); }
            };
        }
    }

    private static void check(boolean cond, String msg) {
        if (!cond) throw new AssertionError(msg);
    }

    private static void testRfc8032Vectors() {
        // RFC 8032 Section 7.1 TEST 1 (empty message)
        checkVector("TEST1",
                "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
                "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
                "",
                "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
                        + "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b");
        // RFC 8032 Section 7.1 TEST 2 (1-byte 0x72)
        checkVector("TEST2",
                "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
                "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
                "72",
                "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
                        + "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00");
        // RFC 8032 Section 7.1 TEST 3 (2-byte 0xaf82)
        checkVector("TEST3",
                "c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
                "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
                "af82",
                "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac"
                        + "18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a");

        // Negative tests: non-canonical y >= P and malleable S >= L must fail
        byte[] nonCanonicalY = new byte[32];
        Arrays.fill(nonCanonicalY, (byte) 0xff);
        nonCanonicalY[31] = 0x7f;
        check(!Ed25519Jca.verify(nonCanonicalY, new byte[0], new byte[64]), "non-canonical pubkey accepted");

        byte[] seed = Ed25519Jca.fromHex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60");
        byte[] pub = Ed25519Jca.fromHex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a");
        Ed25519Jca kp = new Ed25519Jca(seed, pub);
        byte[] sig = kp.sign(new byte[0]);
        byte[] badS = Arrays.copyOf(sig, 64);
        Arrays.fill(badS, 32, 64, (byte) 0xff);
        check(!Ed25519Jca.verify(kp.publicKey, new byte[0], badS), "S >= L signature accepted");
        byte[] badR = Arrays.copyOf(sig, 64);
        badR[0] ^= 1;
        check(!Ed25519Jca.verify(kp.publicKey, new byte[0], badR), "flipped R accepted");
        byte[] badPub = Arrays.copyOf(kp.publicKey, 32);
        badPub[0] ^= 1;
        check(!Ed25519Jca.verify(badPub, new byte[0], sig), "flipped pubkey accepted");
        Ed25519Jca gen = Ed25519Jca.generate();
        byte[] msg = "jca-roundtrip".getBytes(StandardCharsets.UTF_8);
        check(Ed25519Jca.verify(gen.publicKey, msg, gen.sign(msg)), "generated JCA keypair must verify");
    }

    private static void checkVector(String name, String seedHex, String pubHex, String msgHex, String sigHex) {
        Ed25519Jca kp = new Ed25519Jca(Ed25519Jca.fromHex(seedHex), Ed25519Jca.fromHex(pubHex));
        byte[] msg = msgHex.isEmpty() ? new byte[0] : Ed25519Jca.fromHex(msgHex);
        check(kp.publicKeyHex().equals(pubHex), name + " pub mismatch: " + kp.publicKeyHex());
        String sig = kp.signHex(msg);
        check(sig.equals(sigHex), name + " sig mismatch: " + sig);
        check(Ed25519Jca.verify(kp.publicKey, msg, Ed25519Jca.fromHex(sig)), name + " verify failed");
        check(!Ed25519Jca.verify(kp.publicKey, "x".getBytes(StandardCharsets.UTF_8), Ed25519Jca.fromHex(sig)), name + " tampered accepted");
    }

    private static void testEndpointPolicy() throws Exception {
        check(CoordinatorBridge.validateEndpoint("https://127.0.0.1:8765").equals("https://127.0.0.1:8765"), "loopback https ok");
        check(CoordinatorBridge.validateEndpoint("https://192.168.1.44:9100").equals("https://192.168.1.44:9100"), "rfc1918 https ok");
        check(CoordinatorBridge.validateEndpoint("https://100.80.12.5:8765").equals("https://100.80.12.5:8765"), "tailscale https ok");
        for (String bad : new String[]{
                "http://127.0.0.1:8765",
                "http://192.168.1.44:9100",
                "https://0.0.0.0:8765",
                "https://8.8.8.8:8765",
                "https://127.0.0.1:11434",
                "https://127.0.0.1:8080",
                "https://example.com:8443",
                "https://user:pass@127.0.0.1:8765",
                "https://127.0.0.1:8765/api/v4",
                "https://127.0.0.1:8765?x=1",
                "https://127.0.0.1:8765#frag",
                "https://127.0.0.1",
        }) {
            boolean refused = false;
            try { CoordinatorBridge.validateEndpoint(bad); } catch (SecurityException ex) { refused = true; }
            check(refused, "Should refuse endpoint: " + bad);
        }
        boolean badJobRefused = false;
        try { new CoordinatorBridge(new MemKeyStore()).checkpoint("../../etc/passwd"); }
        catch (IllegalArgumentException ex) { badJobRefused = true; }
        check(badJobRefused, "checkpoint() must refuse non-UUID jobId");
    }

    private static void testStrictCheckpointValidation() {
        // Strict RFC 8259 escape and ASCII-digit checks (reject signed unicode escape, non-ASCII digits)
        for (String badJson : new String[]{
                "{\"a\":\"\\u+061\"}",
                "{\"a\":\"\\u-061\"}",
                "{\"a\":\"\\u004g\"}",
                "{\"n\":\u0660}",
                "{\"n\":1\u0660}",
        }) {
            boolean rejected = false;
            try { MiniJson.parseObject(badJson); } catch (SecurityException ex) { rejected = true; }
            check(rejected, "MiniJson must reject malformed RFC 8259 input: " + badJson);
        }

        MemKeyStore ks = new MemKeyStore();
        CoordinatorBridge br = new CoordinatorBridge(ks);
        UUID job = UUID.randomUUID();
        UUID eff = UUID.randomUUID();
        String sha = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
        String good = "{\"checkpoint\":{\"job_id\":\"" + job + "\",\"effect_id\":\"" + eff
                + "\",\"revision\":2,\"state\":\"completed\",\"result_digest\":\"" + sha + "\"}}";
        check(br.verifyAndRecordApproveCheckpoint(good, job.toString(), "complete", 1, eff.toString()), "valid checkpoint records");
        check(!br.verifyAndRecordApproveCheckpoint(good, job.toString(), "complete", 1, eff.toString()), "duplicate returns false");

        // Task text mentioning "checkpoint" before real top-level checkpoint MUST succeed
        String withLiteral = "{\"task\":{\"text\":\"checkpoint\"},\"checkpoint\":{\"job_id\":\"" + job + "\",\"effect_id\":\"" + eff
                + "\",\"revision\":2,\"state\":\"completed\",\"result_digest\":\"" + sha + "\"}}";
        check(!br.verifyAndRecordApproveCheckpoint(withLiteral, job.toString(), "complete", 1, eff.toString()), "literal text before real checkpoint parses cleanly");

        // Missing/empty expectedEffectId MUST be rejected
        boolean emptyEffRejected = false;
        try { br.verifyAndRecordApproveCheckpoint(good, job.toString(), "complete", 1, ""); }
        catch (SecurityException ex) { emptyEffRejected = true; }
        check(emptyEffRejected, "empty expectedEffectId must be rejected");

        String[] badCases = new String[]{
                "{\"ok\":true}", // missing checkpoint
                "{\"task\":{\"checkpoint\":{\"job_id\":\"" + job + "\",\"effect_id\":\"" + eff + "\",\"revision\":2,\"state\":\"completed\",\"result_digest\":\"" + sha + "\"}}}", // nested checkpoint only!
                "{\"checkpoint\":{\"job_id\":\"" + UUID.randomUUID() + "\",\"effect_id\":\"" + eff + "\",\"revision\":2,\"state\":\"completed\",\"result_digest\":\"" + sha + "\"}}",
                "{\"checkpoint\":{\"job_id\":\"" + job + "\",\"effect_id\":\"" + UUID.randomUUID() + "\",\"revision\":2,\"state\":\"completed\",\"result_digest\":\"" + sha + "\"}}",
                "{\"checkpoint\":{\"job_id\":\"" + job + "\",\"effect_id\":\"" + eff + "\",\"revision\":2.0,\"state\":\"completed\",\"result_digest\":\"" + sha + "\"}}", // float revision!
                "{\"checkpoint\":{\"job_id\":\"" + job + "\",\"effect_id\":\"" + eff + "\",\"revision\":2abc,\"state\":\"completed\",\"result_digest\":\"" + sha + "\"}}", // trailing junk!
                "{\"checkpoint\":{\"job_id\":\"" + job + "\",\"effect_id\":\"" + eff + "\",\"revision\":2,\"revision\":2,\"state\":\"completed\",\"result_digest\":\"" + sha + "\"}}", // duplicate key!
                "{\"checkpoint\":{\"job_id\":\"" + job + "\",\"effect_id\":\"" + eff + "\",\"revision\":9,\"state\":\"completed\",\"result_digest\":\"" + sha + "\"}}",
                "{\"checkpoint\":{\"job_id\":\"" + job + "\",\"effect_id\":\"" + eff + "\",\"revision\":2,\"state\":\"active\",\"result_digest\":\"" + sha + "\"}}",
                "{\"checkpoint\":{\"job_id\":\"" + job + "\",\"effect_id\":\"" + eff + "\",\"revision\":2,\"state\":\"completed\",\"result_digest\":\"short\"}}",
        };
        for (int i = 0; i < badCases.length; i++) {
            UUID j2 = UUID.randomUUID();
            boolean rejected = false;
            try {
                br.verifyAndRecordApproveCheckpoint(badCases[i], i == 2 ? j2.toString() : job.toString(), "complete", 1, eff.toString());
            } catch (SecurityException ex) { rejected = true; }
            check(rejected, "Bad checkpoint case " + i + " must be rejected");
        }
        check(ks.journals.size() == 1, "Only valid checkpoint may write journal");
    }

    private static void testResponseSizeCap() {
        byte[] tooBig = new byte[CoordinatorBridge.MAX_RESPONSE_BYTES + 128];
        Arrays.fill(tooBig, (byte) 'a');
        boolean refused = false;
        try { CoordinatorBridge.readAll(new ByteArrayInputStream(tooBig)); }
        catch (IOException ex) { refused = true; }
        check(refused, "Oversized response must throw IOException");
    }

    private static void testPairingCommitFence() throws Exception {
        MemKeyStore ks = new MemKeyStore();
        CoordinatorBridge br = new CoordinatorBridge(ks);
        boolean superseded = false;
        try {
            br.pairWithFence("https://127.0.0.1:8765",
                    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
                    "ch-1", "nonce-1", "secret-1", "dev-1", () -> false);
        } catch (CoordinatorBridge.SupersededException ex) {
            superseded = true;
        }
        check(superseded, "pairWithFence with false fence must throw SupersededException");
        check(!br.isPaired(), "superseded pair must leave bridge unpaired");
        check(ks.load("base_url") == null && ks.load("device_id") == null, "superseded pair must not persist credentials");
    }

    private static void testQueuedCommandCannotCrossSessions() throws Exception {
        // P1-D: Occupy both workers, queue a 3rd command with reqGen=1, switch sessionGen to 2 before worker starts it.
        MemKeyStore ks = new MemKeyStore();
        ks.save("base_url", "https://127.0.0.1:18443");
        ks.save("device_id", "dev-b");
        ks.save("cert_sha256", "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef");
        CoordinatorBridge br = new CoordinatorBridge(ks);
        AtomicLong gen = new AtomicLong(1L);
        ExecutorService exec = Executors.newFixedThreadPool(2);
        CountDownLatch occupied = new CountDownLatch(2);
        CountDownLatch release = new CountDownLatch(1);
        AtomicInteger reached = new AtomicInteger(0);
        try (ServerSocket sink = new ServerSocket(0, 8, InetAddress.getByName("127.0.0.1"))) {
            // Re-point bridge to live loopback socket so an unfenced call would actually connect and be counted.
            int port = sink.getLocalPort();
            ks.save("base_url", "https://127.0.0.1:" + port);
            CoordinatorBridge liveBr = new CoordinatorBridge(ks);
            Thread acceptor = new Thread(() -> {
                while (!sink.isClosed()) {
                    try { sink.accept().close(); reached.incrementAndGet(); } catch (IOException ignored) { break; }
                }
            });
            acceptor.setDaemon(true);
            acceptor.start();
            for (int i = 0; i < 2; i++) {
                exec.submit(() -> { occupied.countDown(); try { release.await(5, TimeUnit.SECONDS); } catch (InterruptedException ignored) {} });
            }
            check(occupied.await(5, TimeUnit.SECONDS), "workers must be occupied");
            final long reqGen = gen.get();
            final CoordinatorBridge.CommitFence fence = () -> reqGen == gen.get();
            Future<Boolean> queued = exec.submit(() -> {
                try { liveBr.sendCommand("Cross-session test", "idem-cross", fence); return false; }
                catch (CoordinatorBridge.SupersededException ex) { return true; }
            });
            gen.incrementAndGet(); // Session changed to Coordinator B before queued task starts!
            release.countDown();
            check(Boolean.TRUE.equals(queued.get(5, TimeUnit.SECONDS)), "queued command must throw SupersededException before sending");
            check(reached.get() == 0, "queued command must NOT connect to Coordinator B after session change");
        } finally {
            release.countDown();
            exec.shutdownNow();
        }
    }

    private static void testBridgeSessionGate() throws Exception {
        // P1-4 & P1-5: Typed STOP classification, pairing-transition blocking, timeout/destroy invalidation, failed-STOP fence
        check(BridgeSessionGate.isStopOperation("stop", "{}"), "stop op");
        check(BridgeSessionGate.isStopOperation("sendCommand", "{\"text\":\"STOP\"}"), "typed STOP");
        check(BridgeSessionGate.isStopOperation("sendCommand", "{\"text\":\"  emergency stop! \"}"), "typed emergency stop");
        check(BridgeSessionGate.isStopOperation("sendCommand", "{\"text\":\"halt.\"}"), "typed halt");
        check(!BridgeSessionGate.isStopOperation("sendCommand", "{\"text\":\"Draft stop notes\"}"), "non-stop text");

        BridgeSessionGate g = new BridgeSessionGate();
        BridgeSessionGate.Ticket pairT = g.admit("pair", "{}");
        boolean blockedDuringPair = false;
        try { g.admit("sendCommand", "{\"text\":\"hello\"}"); }
        catch (CoordinatorBridge.SupersededException ex) { blockedDuringPair = true; }
        check(blockedDuringPair, "command during unresolved pair must be rejected");
        boolean stopBlockedDuringPair = false;
        try { g.admit("stop", "{}"); }
        catch (CoordinatorBridge.SupersededException ex) { stopBlockedDuringPair = true; }
        check(stopBlockedDuringPair, "stop during unresolved pair must be rejected");
        pairT.invalidateOnTimeout();
        check(!pairT.isCurrent(), "timed-out pair ticket must permanently lose commit authority");

        // Pre-STOP command fenced across failed STOP (finish without latching)
        BridgeSessionGate.Ticket cmdT = g.admit("sendCommand", "{\"text\":\"hi\"}");
        check(cmdT.isCurrent(), "cmd current before stop");
        BridgeSessionGate.Ticket stopT = g.admit("sendCommand", "{\"text\":\"STOP\"}");
        check(!cmdT.isCurrent(), "cmd superseded while stop in flight");
        stopT.finish();
        check(!cmdT.isCurrent(), "cmd stays superseded even after failed STOP settles");

        // Destroy permanently invalidates tickets and blocks new admissions
        BridgeSessionGate.Ticket liveT = g.admit("sendCommand", "{\"text\":\"after\"}");
        g.destroy();
        check(!liveT.isCurrent(), "destroy must invalidate active ticket");
        boolean afterDestroy = false;
        try { g.admit("pair", "{}"); } catch (CoordinatorBridge.SupersededException ex) { afterDestroy = true; }
        check(afterDestroy, "admit after destroy must throw SupersededException");

        // P1-3: 3-pair overlap on blocked single-thread session executor releases B's ticket immediately when C cancels B
        BridgeSessionGate g3 = new BridgeSessionGate();
        ExecutorService sessionExec = Executors.newSingleThreadExecutor();
        CountDownLatch pairABlocking = new CountDownLatch(1);
        CountDownLatch releaseA = new CountDownLatch(1);
        try {
            BridgeSessionGate.Ticket tA = g3.admit("pair", "{}");
            sessionExec.submit(() -> {
                pairABlocking.countDown();
                try { releaseA.await(5, TimeUnit.SECONDS); } catch (InterruptedException ignored) {}
                tA.finish();
            });
            check(pairABlocking.await(5, TimeUnit.SECONDS), "Pair A must block session executor");
            BridgeSessionGate.Ticket tB = g3.admit("pair", "{}");
            Future<?> fB = sessionExec.submit(() -> { try { tB.isCurrent(); } finally { tB.finish(); } });
            // Pair C supersedes B BEFORE B starts (cancel fB, B never executes)
            BridgeSessionGate.Ticket tC = g3.admit("pair", "{}");
            fB.cancel(true);
            Future<?> fC = sessionExec.submit(() -> { tC.finish(); });
            releaseA.countDown();
            fC.get(5, TimeUnit.SECONDS);
            BridgeSessionGate.Ticket stopAfter = g3.admit("stop", "{}");
            stopAfter.finish();
            BridgeSessionGate.Ticket cmdAfter = g3.admit("sendCommand", "{\"text\":\"ok\"}");
            cmdAfter.finish();
        } finally {
            releaseA.countDown();
            sessionExec.shutdownNow();
        }
    }

    public static void main(String[] args) throws Exception {
        testRfc8032Vectors();
        testEndpointPolicy();
        testStrictCheckpointValidation();
        testResponseSizeCap();
        testPairingCommitFence();
        testQueuedCommandCannotCrossSessions();
        testBridgeSessionGate();
        if (args.length >= 6 && "--live".equals(args[0])) {
            String baseUrl = args[1], certSha = args[2], chId = args[3], nonce = args[4], secret = args[5];
            // 1) Wrong certificate pin MUST fail TLS handshake before sending pairing_secret
            String badPin = certSha.startsWith("0") ? "f" + certSha.substring(1) : "0" + certSha.substring(1);
            boolean pinRejected = false;
            try {
                new CoordinatorBridge(new MemKeyStore()).pair(baseUrl, badPin, chId, nonce, secret, "java-bad-pin");
            } catch (IOException ex) { pinRejected = true; }
            check(pinRejected, "Wrong TLS cert pin must fail handshake");

            // 2) Post-server-acceptance superseded pairing with bundle1 must NOT persist credentials; fresh bundle2 recovers cleanly
            MemKeyStore ks = new MemKeyStore();
            CoordinatorBridge br = new CoordinatorBridge(ks);
            String liveCh = chId, liveNonce = nonce, liveSecret = secret;
            if (args.length >= 9) {
                final int[] calls = {0};
                boolean sup = false;
                try {
                    br.pairWithFence(baseUrl, certSha, chId, nonce, secret, null, () -> (++calls[0]) == 1);
                } catch (CoordinatorBridge.SupersededException ex) { sup = true; }
                check(sup, "post-accept superseded pair must throw SupersededException");
                check(!br.isPaired() && ks.load("base_url") == null && ks.load("device_id") == null, "superseded pair must not persist credentials");
                liveCh = args[6]; liveNonce = args[7]; liveSecret = args[8];
            }
            String pairResp = br.pair(baseUrl, certSha, liveCh, liveNonce, liveSecret, args.length >= 9 ? null : "java-test-phone");
            check(pairResp.contains("\"paired\""), "pair failed: " + pairResp);
            check(br.getState().contains("\"ok\":true"), "getState after recovery pair must succeed");
            String cmdResp = br.sendCommand("Draft notes from Java", "java-cmd-1");
            @SuppressWarnings("unchecked")
            Map<String, Object> taskObj = (Map<String, Object>) MiniJson.parseObject(cmdResp).get("task");
            String taskId = taskObj != null ? (String) taskObj.get("task_id") : null;
            String effId = taskObj != null ? (String) taskObj.get("effect_id") : null;
            check(taskId != null && effId != null, "missing task/effect ids: " + cmdResp);
            String doneResp = br.approveAndRecord(taskId, "complete", 1, effId);
            @SuppressWarnings("unchecked")
            Map<String, Object> cpObj = (Map<String, Object>) MiniJson.parseObject(doneResp).get("checkpoint");
            String digest = cpObj != null ? (String) cpObj.get("result_digest") : null;
            check(digest != null && digest.matches("[0-9a-f]{64}"), "missing digest: " + doneResp);
            check(!br.verifyAndRecordApproveCheckpoint(doneResp, taskId, "complete", 1, effId), "duplicate live receipt ignored");
            String cp = br.checkpoint(taskId);
            check(cp.contains(digest), "checkpoint endpoint missing digest: " + cp);
            String st = br.stop();
            check(st.contains("\"stop_latched\":true"), "stop did not latch: " + st);
            System.out.println("LIVE_TLS_OK " + br.getDeviceId() + " " + taskId);
            return;
        }
        System.out.println("COMPANION_TESTS_OK");
    }
}
