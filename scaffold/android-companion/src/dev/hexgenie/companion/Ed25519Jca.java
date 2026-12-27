package dev.hexgenie.companion;

import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.PrivateKey;
import java.security.PublicKey;
import java.security.Signature;
import java.security.spec.PKCS8EncodedKeySpec;
import java.security.spec.X509EncodedKeySpec;
import java.util.Arrays;

/**
 * Standard JCA Ed25519 wrapper (RFC 8032 / RFC 8410) backed by JDK SunEC on host
 * and platform Conscrypt/BoringSSL on Android API 33+. Zero custom cryptography.
 */
public final class Ed25519Jca {
    private static final byte[] PKCS8_PREFIX = fromHex("302e020100300506032b657004220420");
    private static final byte[] SPKI_PREFIX = fromHex("302a300506032b6570032100");

    public final byte[] seed;
    public final byte[] publicKey;
    private final PrivateKey privateKey;
    private final PublicKey jcaPublicKey;

    public Ed25519Jca(byte[] seed32, byte[] pub32) {
        if (seed32 == null || seed32.length != 32) {
            throw new IllegalArgumentException("Ed25519 seed must be 32 bytes");
        }
        if (pub32 == null || pub32.length != 32) {
            throw new IllegalArgumentException("Ed25519 public key must be 32 bytes");
        }
        this.seed = Arrays.copyOf(seed32, 32);
        this.publicKey = Arrays.copyOf(pub32, 32);
        try {
            KeyFactory kf = KeyFactory.getInstance("Ed25519");
            this.privateKey = kf.generatePrivate(new PKCS8EncodedKeySpec(concat(PKCS8_PREFIX, this.seed)));
            this.jcaPublicKey = kf.generatePublic(new X509EncodedKeySpec(concat(SPKI_PREFIX, this.publicKey)));
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("JCA Ed25519 key import failed", e);
        }
    }

    public static Ed25519Jca generate() {
        try {
            KeyPairGenerator kpg = KeyPairGenerator.getInstance("Ed25519");
            KeyPair kp = kpg.generateKeyPair();
            byte[] p8 = kp.getPrivate().getEncoded();
            byte[] spki = kp.getPublic().getEncoded();
            if (p8 == null || p8.length < 48 || !hasPrefix(p8, PKCS8_PREFIX)) {
                throw new IllegalStateException("Unexpected JCA Ed25519 PKCS#8 encoding");
            }
            if (spki == null || spki.length != 44 || !hasPrefix(spki, SPKI_PREFIX)) {
                throw new IllegalStateException("Unexpected JCA Ed25519 X.509 encoding");
            }
            byte[] seed32 = Arrays.copyOfRange(p8, p8.length - 32, p8.length);
            byte[] pub32 = Arrays.copyOfRange(spki, spki.length - 32, spki.length);
            return new Ed25519Jca(seed32, pub32);
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("JCA Ed25519 key generation unavailable", e);
        }
    }

    public byte[] sign(byte[] msg) {
        if (msg == null) throw new IllegalArgumentException("msg must not be null");
        try {
            Signature sig = Signature.getInstance("Ed25519");
            sig.initSign(privateKey);
            sig.update(msg);
            return sig.sign();
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("JCA Ed25519 sign failed", e);
        }
    }

    public String signHex(byte[] msg) { return toHex(sign(msg)); }
    public String publicKeyHex() { return toHex(publicKey); }

    public static boolean verify(byte[] pub32, byte[] msg, byte[] sig64) {
        if (pub32 == null || pub32.length != 32 || msg == null || sig64 == null || sig64.length != 64) {
            return false;
        }
        try {
            PublicKey pk = KeyFactory.getInstance("Ed25519")
                    .generatePublic(new X509EncodedKeySpec(concat(SPKI_PREFIX, pub32)));
            Signature ver = Signature.getInstance("Ed25519");
            ver.initVerify(pk);
            ver.update(msg);
            return ver.verify(sig64);
        } catch (GeneralSecurityException e) {
            return false;
        }
    }

    private static boolean hasPrefix(byte[] data, byte[] prefix) {
        if (data.length < prefix.length) return false;
        for (int i = 0; i < prefix.length; i++) if (data[i] != prefix[i]) return false;
        return true;
    }

    private static byte[] concat(byte[] a, byte[] b) {
        byte[] out = new byte[a.length + b.length];
        System.arraycopy(a, 0, out, 0, a.length);
        System.arraycopy(b, 0, out, a.length, b.length);
        return out;
    }

    public static byte[] sha256(byte[] data) {
        try { return MessageDigest.getInstance("SHA-256").digest(data); }
        catch (NoSuchAlgorithmException e) { throw new IllegalStateException("SHA-256 unavailable", e); }
    }

    public static String toHex(byte[] bytes) {
        char[] hex = "0123456789abcdef".toCharArray();
        char[] out = new char[bytes.length * 2];
        for (int i = 0; i < bytes.length; i++) {
            int b = bytes[i] & 0xff;
            out[i * 2] = hex[b >>> 4];
            out[i * 2 + 1] = hex[b & 0x0f];
        }
        return new String(out);
    }

    public static byte[] fromHex(String s) {
        if (s == null || (s.length() & 1) != 0) throw new IllegalArgumentException("bad hex");
        byte[] out = new byte[s.length() / 2];
        for (int i = 0; i < out.length; i++) {
            int hi = Character.digit(s.charAt(i * 2), 16);
            int lo = Character.digit(s.charAt(i * 2 + 1), 16);
            if (hi < 0 || lo < 0) throw new IllegalArgumentException("bad hex digit");
            out[i] = (byte) ((hi << 4) | lo);
        }
        return out;
    }
}
