package org.hexgenie.hive;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.util.UUID;
import javax.crypto.Cipher;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** One enrolled, read-only W28 fixture. No general message parsing or task execution. */
public final class PairedReceipt {
    private final String session;
    private final SecretKey key;
    private final HandoffClient client;
    private UUID token;
    private long last;

    public PairedReceipt(String session, SecretKey key, HandoffClient.Journal journal) {
        if (!session.matches("[0-9a-f]{32}")) throw new IllegalArgumentException("session");
        this.session = session;
        this.key = key;
        this.client = new HandoffClient(journal, OfflineDemo.JOB, OfflineDemo.EFFECT, 1);
    }

    public void reconnect() { token = client.reconnect(); }
    public void disconnect() { token = null; client.interrupt(); }
    public void revoke() { disconnect(); client.revoke(); }

    public boolean receive(long sequence, byte[] nonce, byte[] data) throws GeneralSecurityException {
        if (token == null || sequence <= last || nonce.length != 12 || data.length > 1024)
            throw new SecurityException("offline or stale");
        String header = "[\"hive-handoff-v1\",\"host\",\"phone-fixture\",\"" + session + "\"," + sequence + "]";
        Cipher aes = Cipher.getInstance("AES/GCM/NoPadding");
        aes.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(128, nonce));
        aes.updateAAD(header.getBytes(StandardCharsets.US_ASCII));
        byte[] plain = aes.doFinal(data);
        String expected = "{\"cursor\":\"{\\\"cursor\\\": 58, \\\"sha256\\\": \\\"" + W28Receipt.RESULT
            + "\\\"}\",\"effect_id\":\"0da12d40e72f2c1ce6b367a2ac64189bbb386b00d83a87cd1208e15575e6b039\","
            + "\"job\":\"" + W28Receipt.JOB + "\",\"revision\":1}";
        if (!MessageDigest.isEqual(plain, expected.getBytes(StandardCharsets.US_ASCII)))
            throw new SecurityException("wrong checkpoint");
        boolean added = client.observe(token, OfflineDemo.JOB, OfflineDemo.EFFECT, 1, W28Receipt.RESULT);
        last = sequence;
        return added;
    }
}
