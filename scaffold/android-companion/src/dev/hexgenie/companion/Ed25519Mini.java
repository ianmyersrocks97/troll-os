package dev.hexgenie.companion;

import java.math.BigInteger;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.util.Arrays;

/**
 * Pure-Java RFC 8032 Ed25519 keygen, signing, and verification for Android API 26-35.
 * Zero external dependencies; matches Python cryptography Ed25519Verifier byte-for-byte.
 *
 * Scope warning: BigInteger arithmetic is NOT constant-time; treat as prototype/test-scoped.
 * Production builds should substitute a vetted constant-time provider (e.g. Tink/BouncyCastle/Conscrypt).
 */
public final class Ed25519Mini {
    private static final BigInteger ZERO = BigInteger.ZERO;
    private static final BigInteger ONE = BigInteger.ONE;
    private static final BigInteger TWO = BigInteger.valueOf(2);
    private static final BigInteger P = ONE.shiftLeft(255).subtract(BigInteger.valueOf(19));
    private static final BigInteger L = ONE.shiftLeft(252)
            .add(new BigInteger("27742317777372353535851937790883648493"));
    private static final BigInteger D = BigInteger.valueOf(-121665)
            .multiply(BigInteger.valueOf(121666).modInverse(P)).mod(P);
    private static final BigInteger D2 = D.multiply(TWO).mod(P);
    private static final BigInteger SQRT_M1 = TWO.modPow(P.subtract(ONE).divide(BigInteger.valueOf(4)), P);
    private static final BigInteger BY = BigInteger.valueOf(4).multiply(BigInteger.valueOf(5).modInverse(P)).mod(P);
    private static final Point BASE = new Point(
            recoverX(BY, false),
            BY,
            ONE,
            recoverX(BY, false).multiply(BY).mod(P));

    private static final class Point {
        final BigInteger x, y, z, t;
        Point(BigInteger x, BigInteger y, BigInteger z, BigInteger t) {
            this.x = x; this.y = y; this.z = z; this.t = t;
        }
    }

    public final byte[] seed;
    public final byte[] publicKey;
    private final BigInteger secretScalar;
    private final byte[] prefix;

    public Ed25519Mini(byte[] seed32) {
        if (seed32 == null || seed32.length != 32) {
            throw new IllegalArgumentException("Ed25519 seed must be 32 bytes");
        }
        this.seed = Arrays.copyOf(seed32, 32);
        byte[] h = sha512(this.seed);
        h[0] &= (byte) 248;
        h[31] &= (byte) 127;
        h[31] |= (byte) 64;
        this.secretScalar = fromLE(h, 0, 32);
        this.prefix = Arrays.copyOfRange(h, 32, 64);
        this.publicKey = encodePoint(scalarMult(BASE, this.secretScalar));
    }

    public static Ed25519Mini generate() {
        byte[] seed = new byte[32];
        new SecureRandom().nextBytes(seed);
        return new Ed25519Mini(seed);
    }

    public String publicKeyHex() {
        return toHex(publicKey);
    }

    public byte[] sign(byte[] message) {
        byte[] rHash = sha512(concat(prefix, message));
        BigInteger r = fromLE(rHash, 0, rHash.length).mod(L);
        byte[] rEnc = encodePoint(scalarMult(BASE, r));
        byte[] kHash = sha512(concat(rEnc, publicKey, message));
        BigInteger k = fromLE(kHash, 0, kHash.length).mod(L);
        BigInteger s = r.add(k.multiply(secretScalar)).mod(L);
        byte[] sEnc = toLE32(s);
        return concat(rEnc, sEnc);
    }

    public String signHex(byte[] message) {
        return toHex(sign(message));
    }

    public static boolean verify(byte[] pub32, byte[] message, byte[] sig64) {
        if (pub32 == null || pub32.length != 32 || sig64 == null || sig64.length != 64) return false;
        Point a = decodePoint(pub32);
        byte[] rEnc = Arrays.copyOfRange(sig64, 0, 32);
        Point r = decodePoint(rEnc);
        BigInteger s = fromLE(sig64, 32, 32);
        if (a == null || r == null || s.compareTo(L) >= 0) return false;
        byte[] kHash = sha512(concat(rEnc, pub32, message));
        BigInteger k = fromLE(kHash, 0, kHash.length).mod(L);
        Point lhs = scalarMult(BASE, s);
        Point rhs = add(r, scalarMult(a, k));
        return Arrays.equals(encodePoint(lhs), encodePoint(rhs));
    }

    private static BigInteger recoverX(BigInteger y, boolean signBit) {
        BigInteger y2 = y.multiply(y).mod(P);
        BigInteger u = y2.subtract(ONE).mod(P);
        BigInteger v = D.multiply(y2).add(ONE).mod(P);
        BigInteger v3 = v.multiply(v).mod(P).multiply(v).mod(P);
        BigInteger v7 = v3.multiply(v3).mod(P).multiply(v).mod(P);
        BigInteger x = u.multiply(v3).mod(P)
                .multiply(u.multiply(v7).mod(P).modPow(P.subtract(BigInteger.valueOf(5)).divide(BigInteger.valueOf(8)), P))
                .mod(P);
        BigInteger vx2 = v.multiply(x).mod(P).multiply(x).mod(P);
        if (!vx2.equals(u)) {
            if (vx2.equals(u.negate().mod(P))) {
                x = x.multiply(SQRT_M1).mod(P);
            } else {
                return null;
            }
        }
        if (x.equals(ZERO) && signBit) return null;
        if (x.testBit(0) != signBit) x = P.subtract(x);
        return x;
    }

    private static Point add(Point p1, Point p2) {
        BigInteger a = p1.y.subtract(p1.x).multiply(p2.y.subtract(p2.x)).mod(P);
        BigInteger b = p1.y.add(p1.x).multiply(p2.y.add(p2.x)).mod(P);
        BigInteger c = p1.t.multiply(D2).mod(P).multiply(p2.t).mod(P);
        BigInteger d = p1.z.multiply(TWO).mod(P).multiply(p2.z).mod(P);
        BigInteger e = b.subtract(a).mod(P);
        BigInteger f = d.subtract(c).mod(P);
        BigInteger g = d.add(c).mod(P);
        BigInteger h = b.add(a).mod(P);
        return new Point(
                e.multiply(f).mod(P),
                g.multiply(h).mod(P),
                f.multiply(g).mod(P),
                e.multiply(h).mod(P));
    }

    private static Point scalarMult(Point p, BigInteger k) {
        Point res = new Point(ZERO, ONE, ONE, ZERO);
        Point cur = p;
        for (int i = 0; i < k.bitLength(); i++) {
            if (k.testBit(i)) res = add(res, cur);
            cur = add(cur, cur);
        }
        return res;
    }

    private static byte[] encodePoint(Point p) {
        BigInteger zi = p.z.modInverse(P);
        BigInteger x = p.x.multiply(zi).mod(P);
        BigInteger y = p.y.multiply(zi).mod(P);
        byte[] out = toLE32(y);
        if (x.testBit(0)) out[31] |= (byte) 0x80;
        return out;
    }

    private static Point decodePoint(byte[] enc) {
        if (enc.length != 32) return null;
        boolean sign = (enc[31] & 0x80) != 0;
        byte[] copy = Arrays.copyOf(enc, 32);
        copy[31] &= 0x7f;
        BigInteger y = fromLE(copy, 0, 32);
        if (y.compareTo(P) >= 0) return null;
        BigInteger x = recoverX(y, sign);
        if (x == null) return null;
        return new Point(x, y, ONE, x.multiply(y).mod(P));
    }

    private static BigInteger fromLE(byte[] data, int off, int len) {
        byte[] be = new byte[len];
        for (int i = 0; i < len; i++) be[len - 1 - i] = data[off + i];
        return new BigInteger(1, be);
    }

    private static byte[] toLE32(BigInteger v) {
        byte[] be = v.toByteArray();
        byte[] le = new byte[32];
        for (int i = 0; i < be.length && i < 32; i++) {
            le[i] = be[be.length - 1 - i];
        }
        return le;
    }

    private static byte[] concat(byte[]... parts) {
        int len = 0;
        for (byte[] p : parts) len += p.length;
        byte[] out = new byte[len];
        int off = 0;
        for (byte[] p : parts) { System.arraycopy(p, 0, out, off, p.length); off += p.length; }
        return out;
    }

    public static byte[] sha256(byte[] data) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(data);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }

    private static byte[] sha512(byte[] data) {
        try {
            return MessageDigest.getInstance("SHA-512").digest(data);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-512 unavailable", e);
        }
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
