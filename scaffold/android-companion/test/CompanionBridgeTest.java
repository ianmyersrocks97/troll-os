package dev.hexgenie.companion;

import org.hexgenie.hive.HandoffClient;

import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

/**
 * Offline unit tests + live Coordinator Python<->Java round-trip verification.
 * Usage:
 *   java ... CompanionBridgeTest
 *   java ... CompanionBridgeTest --live <baseUrl> <challengeId> <nonce> <pairingSecret>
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

    private static void testRfc8032Vector1() {
        // RFC 8032 Section 7.1 TEST 1 (empty message)
        byte[] seed = Ed25519Mini.fromHex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60");
        Ed25519Mini kp = new Ed25519Mini(seed);
        String expectedPub = "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a";
        String expectedSig = "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
                + "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b";
        check(kp.publicKeyHex().equals(expectedPub), "RFC8032 pubkey mismatch: " + kp.publicKeyHex());
        String sig = kp.signHex(new byte[0]);
        check(sig.equals(expectedSig), "RFC8032 sig mismatch: " + sig);
        check(Ed25519Mini.verify(kp.publicKey, new byte[0], Ed25519Mini.fromHex(sig)), "RFC8032 verify failed");
        check(!Ed25519Mini.verify(kp.publicKey, "x".getBytes(StandardCharsets.UTF_8), Ed25519Mini.fromHex(sig)), "Tampered message accepted");
    }

    private static void testEndpointPolicy() throws Exception {
        check(CoordinatorBridge.validateEndpoint("http://127.0.0.1:8765").equals("http://127.0.0.1:8765"), "loopback ok");
        check(CoordinatorBridge.validateEndpoint("http://192.168.1.44:9100").equals("http://192.168.1.44:9100"), "rfc1918 ok");
        check(CoordinatorBridge.validateEndpoint("http://100.80.12.5:8765").equals("http://100.80.12.5:8765"), "tailscale ok");
        for (String bad : new String[]{
                "http://0.0.0.0:8765",
                "http://8.8.8.8:8765",
                "http://127.0.0.1:11434",
                "http://127.0.0.1:8080",
                "https://example.com:8443",
                "http://user:pass@127.0.0.1:8765",
                "http://127.0.0.1:8765/api/v4",
                "http://127.0.0.1:8765?x=1",
                "http://127.0.0.1:8765#frag",
        }) {
            boolean refused = false;
            try { CoordinatorBridge.validateEndpoint(bad); } catch (SecurityException ex) { refused = true; }
            check(refused, "Should refuse endpoint: " + bad);
        }
        boolean badJobRefused = false;
        try {
            new CoordinatorBridge(new MemKeyStore()).checkpoint("../../etc/passwd");
        } catch (IllegalArgumentException ex) {
            badJobRefused = true;
        }
        check(badJobRefused, "checkpoint() must refuse non-UUID jobId");
    }

    private static void testHandoffClientZeroDuplicate() {
        MemKeyStore ks = new MemKeyStore();
        CoordinatorBridge br = new CoordinatorBridge(ks);
        UUID job = UUID.randomUUID();
        UUID eff = UUID.randomUUID();
        StringBuilder sb = new StringBuilder(64);
        for (int i = 0; i < 64; i++) sb.append('a');
        String sha = sb.toString();
        check(br.recordCheckpointReceipt(job, eff, 2, sha), "first receipt should record");
        check(!br.recordCheckpointReceipt(job, eff, 2, sha), "duplicate receipt must return false");
    }

    private static String extract(String json, String key) {
        String needle = "\"" + key + "\"";
        int idx = json.indexOf(needle);
        if (idx < 0) return null;
        int colon = json.indexOf(':', idx + needle.length());
        int p = colon + 1;
        while (p < json.length() && Character.isWhitespace(json.charAt(p))) p++;
        if (json.charAt(p) != '"') return null;
        int end = json.indexOf('"', p + 1);
        return json.substring(p + 1, end);
    }

    public static void main(String[] args) throws Exception {
        testRfc8032Vector1();
        testEndpointPolicy();
        testHandoffClientZeroDuplicate();
        if (args.length >= 5 && "--live".equals(args[0])) {
            String baseUrl = args[1], chId = args[2], nonce = args[3], secret = args[4];
            MemKeyStore ks = new MemKeyStore();
            CoordinatorBridge br = new CoordinatorBridge(ks);
            String pairResp = br.pair(baseUrl, chId, nonce, secret, "java-test-phone");
            check(pairResp.contains("\"paired\""), "pair failed: " + pairResp);
            String cmdResp = br.sendCommand("Draft notes from Java", "java-cmd-1");
            String taskId = extract(cmdResp, "task_id");
            String effId = extract(cmdResp, "effect_id");
            check(taskId != null && effId != null, "missing task/effect ids: " + cmdResp);
            String doneResp = br.approve(taskId, "complete", 1);
            String digest = extract(doneResp, "result_digest");
            check(digest != null && digest.matches("[0-9a-f]{64}"), "missing digest: " + doneResp);
            UUID jid = UUID.fromString(taskId), eid = UUID.fromString(effId);
            check(br.recordCheckpointReceipt(jid, eid, 2, digest), "first live receipt");
            check(!br.recordCheckpointReceipt(jid, eid, 2, digest), "duplicate live receipt ignored");
            String cp = br.checkpoint(taskId);
            check(cp.contains(digest), "checkpoint endpoint missing digest: " + cp);
            String st = br.stop();
            check(st.contains("\"stop_latched\":true"), "stop did not latch: " + st);
            System.out.println("LIVE_OK " + br.getDeviceId() + " " + taskId);
            return;
        }
        System.out.println("COMPANION_TESTS_OK");
    }
}
