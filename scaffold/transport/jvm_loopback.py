"""Real loopback delivery to a JVM using the Android projection. Historical data only."""
import os
from pathlib import Path
import secrets
import socket
import struct
import subprocess
import sys

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from virtual_relay import Client, encode
from w28_relay import fixture


def run():
    if Path.cwd() != ROOT or any(os.path.lexists(ROOT / s) for s in ("STOP", "ledger/overseer/STOP")):
        raise PermissionError("not available")
    java = Path(os.environ["JAVA_HOME"]) / "bin/java.exe"
    out = ROOT / "artifacts/jvm10"
    src = ROOT / "scaffold/android"
    subprocess.run([java.with_name("javac.exe"), "-J-XX:-UsePerfData", "-J-Djava.io.tmpdir="+str(out),
                    "-proc:none", "--release", "8", "-classpath", str(out), "-d", str(out),
                    src / "PairedReceipt.java", src / "PairedReceiptTest.java"], check=True, timeout=30)
    config, frames = trial_frames()
    with socket.socket(socket.AF_INET) as relay:
        relay.bind(("127.0.0.1", 0))
        relay.listen(1)
        relay.settimeout(6)
        cmd = [java,"-XX:-UsePerfData", "-Djava.io.tmpdir="+str(out), "-cp", out,
               "org.hexgenie.hive.PairedReceiptTest", str(relay.getsockname()[1])]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as child:
            try:
                child.stdin.write(config)
                child.stdin.close()
                for blob in frames:
                    conn, _ = relay.accept()
                    with conn:
                        conn.settimeout(3)
                        conn.sendall(blob)
                if child.wait(timeout=6):
                    raise ValueError("interop failed")
            finally:
                if child.poll() is None:
                    child.kill()


def trial_frames():
    checkpoint, digest = fixture()
    sender = Client("host")
    peer = "phone-fixture"
    def enroll():
        session, code = secrets.token_hex(16), secrets.token_bytes(32)
        sender.pair(peer, session, code)
        key = HKDF(algorithm=hashes.SHA256(), length=32, salt=bytes.fromhex(session),
                   info=encode(["hive-handoff-v1", sender.name, peer])).derive(code)
        return session.encode() + key
    config = enroll()
    old = sender.seal(peer, checkpoint)
    sender.revoke(peer)
    config += enroll()
    fresh = sender.seal(peer, checkpoint)
    def frame(packet):
        wire = struct.pack(">Q12sH", packet.sequence, packet.nonce, len(packet.sealed)) + packet.sealed
        if digest.encode() in wire or checkpoint.job.encode() in wire:
            raise ValueError("plaintext")
        return wire
    first, live = frame(old), frame(fresh)
    bad = live[:-1] + bytes([live[-1] ^ 1])
    frames = (first, first, bad, live, live, frame(sender.seal(peer,checkpoint)), frame(sender.seal(peer,checkpoint)))
    return config, frames


if __name__ == "__main__":
    run()
