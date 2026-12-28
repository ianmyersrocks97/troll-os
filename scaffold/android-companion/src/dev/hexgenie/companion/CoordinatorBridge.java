package dev.hexgenie.companion;

import org.hexgenie.hive.HandoffClient;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.Certificate;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.Arrays;
import java.util.Collection;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/**
 * Paired PC Coordinator client using pinned HTTPS (SHA-256 leaf cert pin + SAN check),
 * Ed25519 request signing matching device_mesh.py canonical JSON, bounded response reading,
 * strict checkpoint validation, and HandoffClient single-receipt checkpointing.
 *
 * Honesty note (D-PHONE): software verified; physical Pixel 10 pairing NOT_RUN.
 */
public final class CoordinatorBridge {
    public static final String DOMAIN_DEVICE_PAIR = "hive.v4.device-pair\0";
    public static final String DOMAIN_REMOTE_REQUEST = "hive.v4.remote-request\0";
    public static final int MAX_RESPONSE_BYTES = 256 * 1024;
    private static final Set<Integer> MODEL_PORTS = new HashSet<>(Arrays.asList(8080, 8081, 1234, 11434, 4000));
    private static final SecureRandom RNG = new SecureRandom();

    public interface KeyStore {
        String load(String key);
        void save(String key, String value);
        HandoffClient.Journal journalFor(UUID jobId);
    }

    public static final class HttpStatusException extends IOException {
        public final int statusCode;
        public final String responseBody;
        public HttpStatusException(int statusCode, String responseBody) {
            super("Coordinator HTTP " + statusCode + ": " + responseBody);
            this.statusCode = statusCode; this.responseBody = responseBody;
        }
        public String errorCode() {
            try { Object ec = MiniJson.parseObject(responseBody).get("error_code"); return ec instanceof String ? (String) ec : ""; }
            catch (Exception ignored) { return ""; }
        }
    }
    public static final class SupersededException extends IOException { public SupersededException(String msg) { super(msg); } }
    public interface CommitFence { boolean isCurrent(); }

    private final KeyStore store;
    private final Object sessionLock = new Object();
    private long sessionEpoch = 0L;
    private Ed25519Jca keypair;
    private String baseUrl;
    private String deviceId;
    private String certSha256;

    public CoordinatorBridge(KeyStore store) {
        this.store = store;
        String savedSeed = store.load("ed25519_seed");
        String savedPub = store.load("ed25519_pub");
        if (savedSeed != null && savedSeed.length() == 64 && savedPub != null && savedPub.length() == 64) {
            this.keypair = new Ed25519Jca(Ed25519Jca.fromHex(savedSeed), Ed25519Jca.fromHex(savedPub));
        } else {
            this.keypair = Ed25519Jca.generate();
            store.save("ed25519_seed", Ed25519Jca.toHex(this.keypair.seed));
            store.save("ed25519_pub", this.keypair.publicKeyHex());
        }
        this.baseUrl = store.load("base_url");
        this.deviceId = store.load("device_id");
        this.certSha256 = store.load("cert_sha256");
    }

    public boolean isPaired() {
        synchronized (sessionLock) {
            return baseUrl != null && baseUrl.startsWith("https://")
                    && deviceId != null && !deviceId.isEmpty()
                    && certSha256 != null && certSha256.matches("^[0-9a-f]{64}$");
        }
    }

    public String getDeviceId() { synchronized (sessionLock) { return deviceId; } }
    public String getBaseUrl() { synchronized (sessionLock) { return baseUrl; } }
    public String getCertSha256() { synchronized (sessionLock) { return certSha256; } }
    public String getPublicKeyHex() { synchronized (sessionLock) { return keypair.publicKeyHex(); } }

    public void clearPairing() {
        try { clearPairingWithFence(null); } catch (SupersededException e) { throw new IllegalStateException(e); }
    }
    public void clearPairingWithFence(CommitFence fence) throws SupersededException {
        synchronized (sessionLock) {
            if (fence != null && !fence.isCurrent()) throw new SupersededException("Unpair superseded");
            this.sessionEpoch++;
            this.baseUrl = null; this.deviceId = null; this.certSha256 = null;
            this.keypair = Ed25519Jca.generate();
            store.save("base_url", ""); store.save("device_id", ""); store.save("cert_sha256", "");
            store.save("ed25519_seed", Ed25519Jca.toHex(this.keypair.seed));
            store.save("ed25519_pub", this.keypair.publicKeyHex());
        }
    }

    public static String validateCertFingerprint(String hex) {
        if (hex == null) throw new SecurityException("Missing coordinator certificate fingerprint");
        String norm = hex.trim().toLowerCase(Locale.ROOT);
        if (!norm.matches("^[0-9a-f]{64}$")) {
            throw new SecurityException("Coordinator cert_sha256 must be 64 lowercase hex characters");
        }
        return norm;
    }

    /**
     * Validate endpoint strictly under OD14 + TLS requirement: https:// loopback, RFC1918,
     * Tailscale CGNAT, or IPv6 ULA only. Refuses http://, wildcards, public IPs, and model ports.
     */
    public static String validateEndpoint(String rawUrl) {
        if (rawUrl == null || rawUrl.trim().isEmpty()) throw new SecurityException("Empty Coordinator URL");
        URI uri = URI.create(rawUrl.trim());
        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.ROOT);
        if (!scheme.equals("https")) {
            throw new SecurityException("Only https:// private Coordinator endpoints are allowed");
        }
        if (uri.getRawUserInfo() != null) throw new SecurityException("Credentials in URL refused");
        String rawPath = uri.getRawPath();
        if (rawPath != null && !rawPath.isEmpty() && !rawPath.equals("/")) {
            throw new SecurityException("Endpoint path refused: " + rawPath);
        }
        if (uri.getRawQuery() != null || uri.getRawFragment() != null) {
            throw new SecurityException("Endpoint query/fragment refused");
        }
        String host = uri.getHost();
        if (host == null || host.isEmpty()) throw new SecurityException("Missing host");
        int port = uri.getPort();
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
        return "https://" + host + ":" + port;
    }

    private static boolean isAllowedHost(String host) {
        if (host.equals("localhost") || host.equals("127.0.0.1") || host.equals("::1") || host.equals("[::1]")) {
            return true;
        }
        String clean = host.startsWith("[") && host.endsWith("]") ? host.substring(1, host.length() - 1) : host;
        try {
            if (clean.contains(":")) {
                byte[] b = InetAddress.getByName(clean).getAddress();
                return b.length == 16 && ((b[0] & 0xfe) == 0xfc); // IPv6 ULA fc00::/7
            }
            if (!clean.matches("^[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+$")) return false;
            byte[] b = InetAddress.getByName(clean).getAddress();
            int a = b[0] & 0xff, c = b[1] & 0xff;
            return a == 127 || a == 10 || (a == 172 && c >= 16 && c <= 31)
                    || (a == 192 && c == 168) || (a == 100 && c >= 64 && c <= 127);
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
        return Ed25519Jca.toHex(b);
    }

    public String signPairingCanonical(String challengeId, String devId, String nonce) {
        final Ed25519Jca kp;
        synchronized (sessionLock) { kp = this.keypair; }
        return signPairingCanonical(kp, challengeId, devId, nonce);
    }

    private static String signPairingCanonical(Ed25519Jca kp, String challengeId, String devId, String nonce) {
        String canonical = "{\"challenge_id\":" + jsonEscape(challengeId)
                + ",\"device_id\":" + jsonEscape(devId)
                + ",\"nonce\":" + jsonEscape(nonce) + "}";
        return kp.signHex(concat(DOMAIN_DEVICE_PAIR.getBytes(StandardCharsets.US_ASCII), canonical.getBytes(StandardCharsets.UTF_8)));
    }

    public String signRequestCanonical(String devId, String method, String path, String bodySha256, String nonce, long tsSec) {
        final Ed25519Jca kp;
        synchronized (sessionLock) { kp = this.keypair; }
        return signRequestCanonical(kp, devId, method, path, bodySha256, nonce, tsSec);
    }

    private static String signRequestCanonical(Ed25519Jca kp, String devId, String method, String path, String bodySha256, String nonce, long tsSec) {
        String canonical = "{\"body_sha256\":" + jsonEscape(bodySha256)
                + ",\"device_id\":" + jsonEscape(devId)
                + ",\"method\":" + jsonEscape(method)
                + ",\"nonce\":" + jsonEscape(nonce)
                + ",\"path\":" + jsonEscape(path)
                + ",\"ts\":" + tsSec + ".0}";
        return kp.signHex(concat(DOMAIN_REMOTE_REQUEST.getBytes(StandardCharsets.US_ASCII), canonical.getBytes(StandardCharsets.UTF_8)));
    }

    private static byte[] concat(byte[] a, byte[] b) {
        byte[] out = new byte[a.length + b.length];
        System.arraycopy(a, 0, out, 0, a.length);
        System.arraycopy(b, 0, out, a.length, b.length);
        return out;
    }

    public String pair(String rawBaseUrl, String rawCertSha256, String challengeId, String nonce, String pairingSecret, String requestedDeviceId)
            throws IOException {
        return pairWithFence(rawBaseUrl, rawCertSha256, challengeId, nonce, pairingSecret, requestedDeviceId, null);
    }

    public String pairWithFence(String rawBaseUrl, String rawCertSha256, String challengeId, String nonce, String pairingSecret, String requestedDeviceId, CommitFence fence)
            throws IOException {
        String validBase = validateEndpoint(rawBaseUrl);
        String validPin = validateCertFingerprint(rawCertSha256);
        final long myEpoch;
        synchronized (sessionLock) {
            if (fence != null && !fence.isCurrent()) throw new SupersededException("Pairing superseded before send");
            myEpoch = ++this.sessionEpoch;
        }
        // Generate an ephemeral keypair per attempt so a server-accepted superseded pairing cannot collide on retry.
        final Ed25519Jca attemptKp = Ed25519Jca.generate();
        String devId = (requestedDeviceId == null || requestedDeviceId.trim().isEmpty())
                ? "phone-" + Ed25519Jca.toHex(Arrays.copyOf(attemptKp.publicKey, 6))
                : requestedDeviceId.trim();
        String sigHex = signPairingCanonical(attemptKp, challengeId, devId, nonce);
        String body = "{\"challenge_id\":" + jsonEscape(challengeId) + ",\"device_id\":" + jsonEscape(devId)
                + ",\"pubkey_hex\":" + jsonEscape(attemptKp.publicKeyHex()) + ",\"signature_hex\":" + jsonEscape(sigHex)
                + ",\"pairing_secret\":" + jsonEscape(pairingSecret) + "}";
        HttpResult res = rawHttps(validBase + "/api/v4/phone/pair/complete", validPin, "POST", body.getBytes(StandardCharsets.UTF_8), null);
        synchronized (sessionLock) {
            if (Thread.currentThread().isInterrupted() || this.sessionEpoch != myEpoch || (fence != null && !fence.isCurrent())) {
                throw new SupersededException("Pairing superseded before credential commit");
            }
            if (res.code < 200 || res.code >= 300) throw new HttpStatusException(res.code, res.body);
            this.keypair = attemptKp;
            this.baseUrl = validBase; this.deviceId = devId; this.certSha256 = validPin;
            store.save("ed25519_seed", Ed25519Jca.toHex(attemptKp.seed));
            store.save("ed25519_pub", attemptKp.publicKeyHex());
            store.save("base_url", validBase); store.save("device_id", devId); store.save("cert_sha256", validPin);
        }
        return res.body;
    }

    public String getState() throws IOException { return getState(null); }
    public String getState(CommitFence f) throws IOException { return signedCall("GET", "/api/v4/phone/state", null, f); }
    public String sendCommand(String text, String idempotencyKey) throws IOException { return sendCommand(text, idempotencyKey, null); }
    public String sendCommand(String text, String idempotencyKey, CommitFence f) throws IOException {
        return signedCall("POST", "/api/v4/phone/command", "{\"text\":" + jsonEscape(text) + ",\"idempotency_key\":" + jsonEscape(idempotencyKey) + "}", f);
    }
    public String approve(String taskId, String decision, long revision) throws IOException { return approve(taskId, decision, revision, null); }
    public String approve(String taskId, String decision, long revision, CommitFence f) throws IOException {
        return signedCall("POST", "/api/v4/phone/approve", "{\"task_id\":" + jsonEscape(taskId) + ",\"decision\":" + jsonEscape(decision) + ",\"revision\":" + revision + "}", f);
    }
    public String approveAndRecord(String taskId, String decision, long revision, String expectedEffectId) throws IOException { return approveAndRecord(taskId, decision, revision, expectedEffectId, null); }
    public String approveAndRecord(String taskId, String decision, long revision, String expectedEffectId, CommitFence f) throws IOException {
        String resp = approve(taskId, decision, revision, f);
        if (f != null && !f.isCurrent()) throw new SupersededException("Session changed before checkpoint");
        verifyAndRecordApproveCheckpoint(resp, taskId, decision, revision, expectedEffectId);
        return resp;
    }
    public String resume() throws IOException { return resume(null); }
    public String resume(CommitFence f) throws IOException { return signedCall("POST", "/api/v4/phone/resume", "{}", f); }
    public String stop() throws IOException { return stop(null); }
    public String stop(CommitFence f) throws IOException { return signedCall("POST", "/api/v4/phone/stop", "{}", f); }
    public String checkpoint(String jobId) throws IOException { return signedCall("GET", "/api/v4/phone/checkpoint/" + UUID.fromString(jobId).toString(), null, null); }

    public boolean recordCheckpointReceipt(UUID jobId, UUID effectId, long revision, String sha256) {
        HandoffClient client = new HandoffClient(store.journalFor(jobId), jobId, effectId, revision);
        if (client.isRevoked()) return false;
        if (client.resultDigest() != null) {
            if (!client.resultDigest().equals(sha256)) throw new SecurityException("Conflicting checkpoint digest");
            return false;
        }
        return client.observe(client.reconnect(), jobId, effectId, revision, sha256);
    }

    /**
     * Strictly authenticate the TOP-LEVEL `checkpoint` JSON object using MiniJson (no regex/indexOf).
     * Requires exact expected job_id, expected effect_id, integer revision == prev+1, state, and digest.
     */
    public boolean verifyAndRecordApproveCheckpoint(String respJson, String expectedTaskId, String expectedDecision, long expectedPrevRevision, String expectedEffectId) {
        if (expectedTaskId == null || expectedTaskId.isEmpty() || expectedEffectId == null || expectedEffectId.isEmpty()) {
            throw new SecurityException("Rejected checkpoint: missing expected job_id or effect_id");
        }
        final UUID jobUuid, effUuid;
        try {
            jobUuid = UUID.fromString(expectedTaskId);
            effUuid = UUID.fromString(expectedEffectId);
        } catch (IllegalArgumentException ex) {
            throw new SecurityException("Rejected checkpoint: non-UUID expected identifier", ex);
        }
        Map<String, Object> root = MiniJson.parseObject(respJson);
        Object rawCp = root.get("checkpoint");
        if (!(rawCp instanceof Map<?, ?>)) {
            throw new SecurityException("Rejected malformed checkpoint receipt: missing top-level checkpoint object");
        }
        @SuppressWarnings("unchecked")
        Map<String, Object> cp = (Map<String, Object>) rawCp;
        Object cpJob = cp.get("job_id");
        Object cpEff = cp.get("effect_id");
        Object cpRev = cp.get("revision");
        Object cpState = cp.get("state");
        Object cpDigest = cp.get("result_digest");

        if (!(cpJob instanceof String) || !expectedTaskId.equals(cpJob)) {
            throw new SecurityException("Rejected checkpoint: job_id mismatch");
        }
        if (!(cpEff instanceof String) || !expectedEffectId.equals(cpEff)) {
            throw new SecurityException("Rejected checkpoint: effect_id mismatch");
        }
        if (!(cpRev instanceof Long) || ((Long) cpRev).longValue() != expectedPrevRevision + 1L) {
            throw new SecurityException("Rejected checkpoint: revision must be exact integer prev+1");
        }
        if ("approve".equals(expectedDecision)) {
            if (!"active".equals(cpState) || cpDigest != null) {
                throw new SecurityException("Rejected checkpoint: invalid approve state/digest");
            }
            return false;
        }
        String wantState = "complete".equals(expectedDecision) ? "completed" : "reject".equals(expectedDecision) ? "rejected" : null;
        if (wantState == null || !(cpState instanceof String) || !wantState.equals(cpState)) {
            throw new SecurityException("Rejected checkpoint: unexpected terminal state " + cpState);
        }
        if (!(cpDigest instanceof String) || !((String) cpDigest).matches("^[0-9a-f]{64}$")) {
            throw new SecurityException("Rejected checkpoint: missing/malformed result_digest");
        }
        return recordCheckpointReceipt(jobUuid, effUuid, ((Long) cpRev).longValue(), (String) cpDigest);
    }

    private String signedCall(String method, String path, String jsonBody, CommitFence fence) throws IOException {
        final String curBase, curDev, curPin;
        final Ed25519Jca kp;
        final long startEpoch;
        synchronized (sessionLock) {
            if (Thread.currentThread().isInterrupted() || (fence != null && !fence.isCurrent())) {
                throw new SupersededException("Session changed before request");
            }
            if (baseUrl == null || !baseUrl.startsWith("https://") || deviceId == null || deviceId.isEmpty()
                    || certSha256 == null || !certSha256.matches("^[0-9a-f]{64}$")) {
                throw new IllegalStateException("Not paired with PC Coordinator");
            }
            curBase = this.baseUrl; curDev = this.deviceId; curPin = this.certSha256;
            kp = this.keypair; startEpoch = this.sessionEpoch;
        }
        byte[] bodyBytes = jsonBody == null ? new byte[0] : jsonBody.getBytes(StandardCharsets.UTF_8);
        String bodySha = Ed25519Jca.toHex(Ed25519Jca.sha256(bodyBytes));
        String nonce = randomNonce();
        long tsSec = System.currentTimeMillis() / 1000L;
        String sigHex = signRequestCanonical(kp, curDev, method, path, bodySha, nonce, tsSec);
        String[][] headers = new String[][]{
                {"X-HG-Device-Id", curDev}, {"X-HG-Device-Nonce", nonce},
                {"X-HG-Device-Ts", Long.toString(tsSec)}, {"X-HG-Device-Sig", sigHex}, {"X-HG-Body-Sha256", bodySha},
        };
        HttpResult res = rawHttps(curBase + path, curPin, method, bodyBytes, headers);
        synchronized (sessionLock) {
            if (Thread.currentThread().isInterrupted() || this.sessionEpoch != startEpoch || (fence != null && !fence.isCurrent())) {
                throw new SupersededException("Session changed while request was in flight");
            }
        }
        if (res.code < 200 || res.code >= 300) throw new HttpStatusException(res.code, res.body);
        return res.body;
    }

    private static SSLSocketFactory pinnedSslFactory(final byte[] expectedPin) throws GeneralSecurityException {
        X509TrustManager tm = new X509TrustManager() {
            @Override public void checkClientTrusted(X509Certificate[] c, String a) throws CertificateException {
                throw new CertificateException("Client certs unsupported");
            }
            @Override public void checkServerTrusted(X509Certificate[] chain, String a) throws CertificateException {
                if (chain == null || chain.length == 0) throw new CertificateException("Empty certificate chain");
                chain[0].checkValidity();
                byte[] actual = Ed25519Jca.sha256(chain[0].getEncoded());
                if (!MessageDigest.isEqual(actual, expectedPin)) {
                    throw new CertificateException("Coordinator TLS certificate pin mismatch");
                }
            }
            @Override public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
        };
        SSLContext ctx = SSLContext.getInstance("TLS");
        ctx.init(null, new TrustManager[]{tm}, RNG);
        return ctx.getSocketFactory();
    }

    private static HostnameVerifier pinnedHostnameVerifier(final String expectedHost, final byte[] expectedPin) {
        final String cleanHost = expectedHost.startsWith("[") && expectedHost.endsWith("]")
                ? expectedHost.substring(1, expectedHost.length() - 1) : expectedHost;
        return (hostname, session) -> {
            try {
                Certificate[] certs = session.getPeerCertificates();
                if (certs == null || certs.length == 0 || !(certs[0] instanceof X509Certificate)) return false;
                X509Certificate leaf = (X509Certificate) certs[0];
                if (!MessageDigest.isEqual(Ed25519Jca.sha256(leaf.getEncoded()), expectedPin)) return false;
                Collection<List<?>> sans = leaf.getSubjectAlternativeNames();
                if (sans == null) return false;
                InetAddress wantAddr = cleanHost.equalsIgnoreCase("localhost") ? null : InetAddress.getByName(cleanHost);
                for (List<?> san : sans) {
                    int type = ((Integer) san.get(0)).intValue();
                    String val = String.valueOf(san.get(1));
                    if (type == 2 && cleanHost.equalsIgnoreCase("localhost") && val.equalsIgnoreCase("localhost")) return true;
                    if (type == 7 && wantAddr != null && InetAddress.getByName(val).equals(wantAddr)) return true;
                }
                return false;
            } catch (Exception e) {
                return false;
            }
        };
    }

    private static final class HttpResult {
        final int code; final String body;
        HttpResult(int code, String body) { this.code = code; this.body = body; }
    }

    private static HttpResult rawHttps(String urlStr, String certPinHex, String method, byte[] body, String[][] headers) throws IOException {
        URL url = new URL(urlStr);
        byte[] pinBytes = Ed25519Jca.fromHex(validateCertFingerprint(certPinHex));
        HttpsURLConnection conn = (HttpsURLConnection) url.openConnection();
        try {
            conn.setSSLSocketFactory(pinnedSslFactory(pinBytes));
            conn.setHostnameVerifier(pinnedHostnameVerifier(url.getHost(), pinBytes));
            conn.setRequestMethod(method);
            conn.setConnectTimeout(5000);
            conn.setReadTimeout(8000);
            conn.setInstanceFollowRedirects(false);
            conn.setUseCaches(false);
            if (headers != null) for (String[] kv : headers) conn.setRequestProperty(kv[0], kv[1]);
            if (!method.equals("GET") && body != null) {
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json");
                try (OutputStream os = conn.getOutputStream()) { os.write(body); }
            }
            int code = conn.getResponseCode();
            InputStream is = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
            return new HttpResult(code, is == null ? "" : readAll(is));
        } catch (GeneralSecurityException ex) {
            throw new IOException("TLS pin setup failed: " + ex.getMessage(), ex);
        } finally {
            conn.disconnect();
        }
    }

    public static String readAll(InputStream in) throws IOException {
        try (InputStream stream = in; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buf = new byte[4096];
            int n, total = 0;
            while ((n = stream.read(buf)) != -1) {
                total += n;
                if (total > MAX_RESPONSE_BYTES) throw new IOException("Response exceeds 256 KiB limit");
                out.write(buf, 0, n);
            }
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }
}
