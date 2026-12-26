package dev.hexgenie.companion;

import org.hexgenie.hive.HandoffClient;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;

/**
 * Paired PC Coordinator client using pure-Java Ed25519 request signing matching device_mesh.py
 * canonical JSON + domain-separated signatures, strict private-IP/port allowlisting, and
 * HandoffClient single-receipt checkpointing.
 *
 * Honesty note (D-PHONE): software/emulator verified; physical Pixel 10 pairing NOT_RUN.
 */
public final class CoordinatorBridge {
    public static final String DOMAIN_DEVICE_PAIR = "hive.v4.device-pair\0";
    public static final String DOMAIN_REMOTE_REQUEST = "hive.v4.remote-request\0";
    private static final Set<Integer> MODEL_PORTS = new HashSet<>(Arrays.asList(8080, 8081, 1234, 11434, 4000));
    private static final SecureRandom RNG = new SecureRandom();

    public interface KeyStore {
        String load(String key);
        void save(String key, String value);
        HandoffClient.Journal journalFor(UUID jobId);
    }

    private final KeyStore store;
    private Ed25519Mini keypair;
    private String baseUrl;
    private String deviceId;

    public CoordinatorBridge(KeyStore store) {
        this.store = store;
        String savedSeed = store.load("ed25519_seed");
        if (savedSeed != null && savedSeed.length() == 64) {
            this.keypair = new Ed25519Mini(Ed25519Mini.fromHex(savedSeed));
        } else {
            this.keypair = Ed25519Mini.generate();
            store.save("ed25519_seed", Ed25519Mini.toHex(this.keypair.seed));
        }
        this.baseUrl = store.load("base_url");
        this.deviceId = store.load("device_id");
    }

    public boolean isPaired() {
        return baseUrl != null && !baseUrl.isEmpty() && deviceId != null && !deviceId.isEmpty();
    }

    public String getDeviceId() { return deviceId; }
    public String getBaseUrl() { return baseUrl; }
    public String getPublicKeyHex() { return keypair.publicKeyHex(); }

    /**
     * Validate endpoint strictly under OD14: http:// loopback, RFC1918, or Tailscale CGNAT only.
     * Unconditionally refuses wildcards, public IPs, and local model-server ports.
     */
    public static String validateEndpoint(String rawUrl) {
        if (rawUrl == null || rawUrl.trim().isEmpty()) {
            throw new SecurityException("Empty Coordinator URL");
        }
        URI uri = URI.create(rawUrl.trim());
        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.ROOT);
        if (!scheme.equals("http")) {
            throw new SecurityException("Only http:// private Coordinator endpoints are supported");
        }
        if (uri.getRawUserInfo() != null) {
            throw new SecurityException("Credentials in URL refused");
        }
        String rawPath = uri.getRawPath();
        if (rawPath != null && !rawPath.isEmpty() && !rawPath.equals("/")) {
            throw new SecurityException("Endpoint path refused: " + rawPath);
        }
        if (uri.getRawQuery() != null || uri.getRawFragment() != null) {
            throw new SecurityException("Endpoint query/fragment refused");
        }
        String host = uri.getHost();
        if (host == null || host.isEmpty()) {
            throw new SecurityException("Missing host");
        }
        int port = uri.getPort() == -1 ? 80 : uri.getPort();
        if (port < 1024 || port > 65535 || MODEL_PORTS.contains(port)) {
            throw new SecurityException("Refused port: " + port);
        }
        String h = host.toLowerCase(Locale.ROOT);
        if (h.equals("0.0.0.0") || h.equals("::") || h.equals("[::]")) {
            throw new SecurityException("Wildcard host refused");
        }
        if (!isAllowedHost(h)) {
            throw new SecurityException("Non-private/public Coordinator host refused: " + host);
        }
        return "http://" + host + ":" + port;
    }

    private static boolean isAllowedHost(String host) {
        if (host.equals("localhost") || host.equals("127.0.0.1") || host.equals("::1") || host.equals("[::1]")) {
            return true;
        }
        String clean = host.startsWith("[") && host.endsWith("]") ? host.substring(1, host.length() - 1) : host;
        if (!clean.matches("^[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+$")) {
            return false;
        }
        try {
            byte[] b = InetAddress.getByName(clean).getAddress();
            int a = b[0] & 0xff, c = b[1] & 0xff;
            if (a == 127) return true;
            if (a == 10) return true;
            if (a == 172 && c >= 16 && c <= 31) return true;
            if (a == 192 && c == 168) return true;
            if (a == 100 && c >= 64 && c <= 127) return true; // Tailscale CGNAT 100.64.0.0/10
            return false;
        } catch (Exception e) {
            return false;
        }
    }

    public static String jsonEscape(String s) {
        StringBuilder sb = new StringBuilder(s.length() + 4);
        sb.append('"');
        for (int i = 0; i < s.length(); i++) {
            char ch = s.charAt(i);
            if (ch == '"') sb.append("\\\"");
            else if (ch == '\\') sb.append("\\\\");
            else if (ch == '\n') sb.append("\\n");
            else if (ch == '\r') sb.append("\\r");
            else if (ch == '\t') sb.append("\\t");
            else if (ch < 0x20 || ch > 0x7e) sb.append(String.format(Locale.ROOT, "\\u%04x", (int) ch));
            else sb.append(ch);
        }
        sb.append('"');
        return sb.toString();
    }

    private static String randomNonce() {
        byte[] b = new byte[16];
        RNG.nextBytes(b);
        return Ed25519Mini.toHex(b);
    }

    public String signPairingCanonical(String challengeId, String devId, String nonce) {
        // Canonical JSON sorted keys: challenge_id, device_id, nonce
        String canonical = "{\"challenge_id\":" + jsonEscape(challengeId)
                + ",\"device_id\":" + jsonEscape(devId)
                + ",\"nonce\":" + jsonEscape(nonce) + "}";
        byte[] dom = DOMAIN_DEVICE_PAIR.getBytes(StandardCharsets.US_ASCII);
        byte[] body = canonical.getBytes(StandardCharsets.UTF_8);
        byte[] msg = new byte[dom.length + body.length];
        System.arraycopy(dom, 0, msg, 0, dom.length);
        System.arraycopy(body, 0, msg, dom.length, body.length);
        return keypair.signHex(msg);
    }

    public String signRequestCanonical(String devId, String method, String path, String bodySha256, String nonce, long tsSec) {
        // Canonical JSON sorted keys: body_sha256, device_id, method, nonce, path, ts
        String canonical = "{\"body_sha256\":" + jsonEscape(bodySha256)
                + ",\"device_id\":" + jsonEscape(devId)
                + ",\"method\":" + jsonEscape(method)
                + ",\"nonce\":" + jsonEscape(nonce)
                + ",\"path\":" + jsonEscape(path)
                + ",\"ts\":" + tsSec + ".0}";
        byte[] dom = DOMAIN_REMOTE_REQUEST.getBytes(StandardCharsets.US_ASCII);
        byte[] body = canonical.getBytes(StandardCharsets.UTF_8);
        byte[] msg = new byte[dom.length + body.length];
        System.arraycopy(dom, 0, msg, 0, dom.length);
        System.arraycopy(body, 0, msg, dom.length, body.length);
        return keypair.signHex(msg);
    }

    public String pair(String rawBaseUrl, String challengeId, String nonce, String pairingSecret, String requestedDeviceId)
            throws IOException {
        String validBase = validateEndpoint(rawBaseUrl);
        String devId = (requestedDeviceId == null || requestedDeviceId.trim().isEmpty())
                ? "phone-" + Ed25519Mini.toHex(Arrays.copyOf(keypair.publicKey, 6))
                : requestedDeviceId.trim();
        String sigHex = signPairingCanonical(challengeId, devId, nonce);
        String body = "{\"challenge_id\":" + jsonEscape(challengeId)
                + ",\"device_id\":" + jsonEscape(devId)
                + ",\"pubkey_hex\":" + jsonEscape(keypair.publicKeyHex())
                + ",\"signature_hex\":" + jsonEscape(sigHex)
                + ",\"pairing_secret\":" + jsonEscape(pairingSecret) + "}";
        HttpResult res = rawHttp(validBase + "/api/v4/phone/pair/complete", "POST", body.getBytes(StandardCharsets.UTF_8), null);
        if (res.code < 200 || res.code >= 300) {
            throw new IOException("Pair HTTP " + res.code + ": " + res.body);
        }
        this.baseUrl = validBase;
        this.deviceId = devId;
        store.save("base_url", validBase);
        store.save("device_id", devId);
        return res.body;
    }

    public String getState() throws IOException {
        return signedCall("GET", "/api/v4/phone/state", null);
    }

    public String sendCommand(String text, String idempotencyKey) throws IOException {
        String body = "{\"text\":" + jsonEscape(text)
                + ",\"idempotency_key\":" + jsonEscape(idempotencyKey) + "}";
        return signedCall("POST", "/api/v4/phone/command", body);
    }

    public String approve(String taskId, String decision, long revision) throws IOException {
        String body = "{\"task_id\":" + jsonEscape(taskId)
                + ",\"decision\":" + jsonEscape(decision)
                + ",\"revision\":" + revision + "}";
        return signedCall("POST", "/api/v4/phone/approve", body);
    }

    public String stop() throws IOException {
        return signedCall("POST", "/api/v4/phone/stop", "{}");
    }

    public String checkpoint(String jobId) throws IOException {
        UUID valid = UUID.fromString(jobId);
        return signedCall("GET", "/api/v4/phone/checkpoint/" + valid.toString(), null);
    }

    /**
     * Record a verified terminal checkpoint digest into HandoffClient (zero duplicate receipts).
     * Returns true if newly recorded, false if duplicate ignored.
     */
    public boolean recordCheckpointReceipt(UUID jobId, UUID effectId, long revision, String sha256) {
        HandoffClient client = new HandoffClient(store.journalFor(jobId), jobId, effectId, revision);
        if (client.isRevoked()) return false;
        if (client.resultDigest() != null) {
            if (!client.resultDigest().equals(sha256)) {
                throw new SecurityException("Conflicting checkpoint digest");
            }
            return false;
        }
        UUID token = client.reconnect();
        return client.observe(token, jobId, effectId, revision, sha256);
    }

    private String signedCall(String method, String path, String jsonBody) throws IOException {
        if (!isPaired()) throw new IllegalStateException("Not paired with PC Coordinator");
        byte[] bodyBytes = jsonBody == null ? new byte[0] : jsonBody.getBytes(StandardCharsets.UTF_8);
        String bodySha = Ed25519Mini.toHex(Ed25519Mini.sha256(bodyBytes));
        String nonce = randomNonce();
        long tsSec = System.currentTimeMillis() / 1000L;
        String sigHex = signRequestCanonical(deviceId, method, path, bodySha, nonce, tsSec);
        String[][] headers = new String[][]{
                {"X-HG-Device-Id", deviceId},
                {"X-HG-Device-Nonce", nonce},
                {"X-HG-Device-Ts", Long.toString(tsSec)},
                {"X-HG-Device-Sig", sigHex},
                {"X-HG-Body-Sha256", bodySha},
        };
        HttpResult res = rawHttp(baseUrl + path, method, bodyBytes, headers);
        if (res.code < 200 || res.code >= 300) {
            throw new IOException("Coordinator HTTP " + res.code + ": " + res.body);
        }
        return res.body;
    }

    private static final class HttpResult {
        final int code;
        final String body;
        HttpResult(int code, String body) { this.code = code; this.body = body; }
    }

    private static HttpResult rawHttp(String urlStr, String method, byte[] body, String[][] headers) throws IOException {
        HttpURLConnection conn = (HttpURLConnection) new URL(urlStr).openConnection();
        try {
            conn.setRequestMethod(method);
            conn.setConnectTimeout(5000);
            conn.setReadTimeout(8000);
            conn.setInstanceFollowRedirects(false);
            conn.setUseCaches(false);
            if (headers != null) {
                for (String[] kv : headers) conn.setRequestProperty(kv[0], kv[1]);
            }
            if (!method.equals("GET") && body != null) {
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json");
                try (OutputStream os = conn.getOutputStream()) {
                    os.write(body);
                }
            }
            int code = conn.getResponseCode();
            InputStream is = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
            String resp = is == null ? "" : readAll(is);
            return new HttpResult(code, resp);
        } finally {
            conn.disconnect();
        }
    }

    private static String readAll(InputStream in) throws IOException {
        try (InputStream stream = in; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buf = new byte[4096];
            int n;
            while ((n = stream.read(buf)) != -1) out.write(buf, 0, n);
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }
}
