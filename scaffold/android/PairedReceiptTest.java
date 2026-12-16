package org.hexgenie.hive;

import java.io.DataInputStream;
import java.net.InetAddress;
import java.net.Socket;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import javax.crypto.spec.SecretKeySpec;

/** Desktop JVM interop test. Provision session keys only through a private stdin pipe. */
public class PairedReceiptTest {
    static class Store implements HandoffClient.Journal {
        String value;
        int saves;
        public String read() { return value; }
        public void commit(String text) { value = text; if (text.endsWith(W28Receipt.RESULT)) saves++; }
    }
    static byte[] read(DataInputStream stream, int count) throws Exception {
        if (count < 1 || count > 1024) throw new IllegalArgumentException();
        byte[] data = new byte[count];
        stream.readFully(data);
        return data;
    }
    static PairedReceipt enroll(DataInputStream in, Store store) throws Exception {
        return new PairedReceipt(new String(read(in,32), StandardCharsets.US_ASCII),
                                 new SecretKeySpec(read(in,32), "AES"), store);
    }
    public static void main(String[] args) throws Exception {
        DataInputStream config = new DataInputStream(System.in);
        Store store = new Store();
        PairedReceipt old = enroll(config, store);
        old.reconnect();
        old.disconnect();
        PairedReceipt live = enroll(config, store);
        live.reconnect();
        int refused = 0;
        for (int i=0; i<7; i++) {
            try (Socket socket = new Socket()) {
                socket.connect(new InetSocketAddress(InetAddress.getByName("127.0.0.1"), Integer.parseInt(args[0])), 3000);
                socket.setSoTimeout(3000);
                DataInputStream wire = new DataInputStream(socket.getInputStream());
                long seq = wire.readLong();
                byte[] nonce = read(wire,12), data = read(wire,wire.readUnsignedShort());
                try {
                    boolean added = (i == 0 ? old : live).receive(seq, nonce, data);
                    if (!(i == 3 && added || i == 5 && !added)) throw new AssertionError("wrong acceptance");
                } catch (GeneralSecurityException | SecurityException denied) {
                    if (i == 3 || i == 5) throw denied;
                    refused++;
                }
                if (i == 5) live.revoke();
            }
        }
        if (refused != 5 || store.saves != 1 || !new OfflineDemo(store).status().equals("Revoked"))
            throw new AssertionError("replay or withdrawal");
        System.out.println("PASS 7 loopback connections, 5 refused, 1 commit, 1 duplicate, revoked on reopen");
    }
}
