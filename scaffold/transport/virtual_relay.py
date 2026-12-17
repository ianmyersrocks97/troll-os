"""Virtual isolated relay exercise. No sockets, task execution, or durable keys.

One out-of-band high entropy code per pair. Only the endpoints derive keys.
Disconnect preserves client state. A full client restart requires fresh pairing.
The untrusted relay can see routing metadata, sizes and timing, and drop data.
"""
from dataclasses import dataclass, field
import json
import secrets

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


@dataclass(frozen=True)
class Envelope:
    source: str
    destination: str
    session: str
    sequence: int
    nonce: bytes
    sealed: bytes = field(repr=False)

    def header(self):
        return encode(["hive-handoff-v1", self.source, self.destination,
                       self.session, self.sequence])


@dataclass(frozen=True)
class Checkpoint:
    job: str
    revision: int
    cursor: str
    effect_id: str

    def __post_init__(self):
        if (type(self.revision) is not int or self.revision < 1
                or any(type(v) is not str or not v or len(v) > 256
                       for v in (self.job, self.cursor, self.effect_id))):
            raise ValueError("invalid checkpoint")


@dataclass
class Channel:
    session: str
    send: AESGCM = field(repr=False)
    receive: AESGCM = field(repr=False)
    sent: int = 0
    received: int = 0


class Client:
    def __init__(self, name):
        self.name = name
        self.connected = True
        self.channels = {}
        self.checkpoints = {}
        self.accepted = set()
        self.retired = set()

    def pair(self, peer, session, code):
        if (peer == self.name or peer in self.channels or session in self.retired
                or len(code) != 32 or len(session) != 32):
            raise PermissionError("invalid pairing")

        def key(source, destination):
            return AESGCM(HKDF(algorithm=hashes.SHA256(), length=32,
                               salt=bytes.fromhex(session),
                               info=encode(["hive-handoff-v1", source, destination])).derive(code))

        self.channels[peer] = Channel(session, key(self.name, peer), key(peer, self.name))

    def revoke(self, peer):
        self.retired.add(self.channels.pop(peer).session)

    def _channel(self, peer):
        if not self.connected:
            raise ConnectionError("disconnected")
        if peer not in self.channels:
            raise PermissionError("not paired")
        return self.channels[peer]

    def seal(self, peer, checkpoint):
        channel = self._channel(peer)
        channel.sent += 1
        nonce = secrets.token_bytes(12)
        args = (self.name, peer, channel.session, channel.sent, nonce)
        aad = Envelope(*args, b"").header()
        return Envelope(*args, channel.send.encrypt(nonce, encode(vars(checkpoint)), aad))

    def commit_checkpoint(self, checkpoint):
        """Optional durable receiver hook, after authentication and before acknowledgement."""

    def resume(self, packet):
        channel = self._channel(packet.source)
        if packet.destination != self.name or packet.session != channel.session:
            raise PermissionError("wrong channel")
        if type(packet.sequence) is not int or packet.sequence <= channel.received:
            raise PermissionError("replay")
        plain = channel.receive.decrypt(packet.nonce, packet.sealed, packet.header())
        checkpoint = Checkpoint(**json.loads(plain))
        prior = self.checkpoints.get(checkpoint.job)
        if (checkpoint.effect_id in self.accepted
                or prior and checkpoint.revision <= prior.revision):
            raise PermissionError("duplicate or obsolete checkpoint")
        self.commit_checkpoint(checkpoint)
        self.accepted.add(checkpoint.effect_id)
        self.checkpoints[checkpoint.job] = checkpoint
        channel.received = packet.sequence
        return checkpoint


class Relay:
    def __init__(self):
        self.pending = []

    def offer(self, packet):
        if type(packet) is not Envelope:
            raise TypeError("envelopes only")
        self.pending.append(packet)

    def deliver(self, client):
        for index, packet in enumerate(self.pending):
            if packet.destination == client.name:
                if not client.connected:
                    raise ConnectionError("receiver offline")
                return client.resume(self.pending.pop(index))
        raise LookupError("empty queue")

    def purge(self, session):
        self.pending = [p for p in self.pending if p.session != session]


def pair_out_of_band(left, right):
    # Simulated private handoff of a 256-bit code. The relay never receives it.
    code, session = secrets.token_bytes(32), secrets.token_hex(16)
    if left.name in right.channels or right.name in left.channels:
        raise PermissionError("already paired")
    left.pair(right.name, session, code)
    right.pair(left.name, session, code)
    return session
