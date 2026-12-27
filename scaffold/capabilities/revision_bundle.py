"""Fixed Git bundle export for HIVE-164 on Linux images without the Git CLI.

Only two UTF-8 blobs named draft.txt, two single-file trees and two linear
commits. No repository input, pack parser, hooks, external commands or config.
"""
from __future__ import annotations

import hashlib
import time
import zlib

from .execution import cancelled, stopped
from .productivity_base import require

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def _git_id(content):
    # Git bundle v2's object identifiers and pack trailer use SHA-1. The
    # independent content digests in the HIVE receipt are SHA-256.
    return hashlib.sha1(content, usedforsecurity=False).digest()


def _packed(kind, content):
    # Git pack entry: type plus four low size bits, then seven per byte.
    size = len(content)
    lead = (kind << 4) | (size & 15)
    size >>= 4
    head = bytearray()
    while size:
        head.append(lead | 128)
        lead = size & 127
        size >>= 7
    head.append(lead)
    return bytes(head) + zlib.compress(content)


def _patch(old, new, a, b):
    # A single whole-file hunk keeps the worst case linear for repeated lines.
    def block(sign, content):
        body = sign + content.replace(b"\n", b"\n" + sign)
        if content.endswith(b"\n"):
            return body[:-1]
        return body + b"\n\\ No newline at end of file\n"

    def lines(content):
        return content.count(b"\n") + int(not content.endswith(b"\n"))

    header = (f"diff --git a/draft.txt b/draft.txt\nindex {a}..{b} 100644\n"
              f"--- a/draft.txt\n+++ b/draft.txt\n@@ -1,{lines(old)} +1,{lines(new)} @@\n")
    return header.encode("ascii") + block(b"-", old) + block(b"+", new)


def export(original, edit, *, timestamp=None):
    """Build the two private refs in memory and emit a self-contained v2 bundle."""
    require(all(isinstance(v, str) and 0 < len(v) <= 200000 and "\0" not in v for v in (original, edit))
            and original != edit, "Choose two different, nonempty UTF-8 text revisions.")
    old, new = original.encode(), edit.encode()
    stamp = int(time.time()) if timestamp is None else timestamp
    require(type(stamp) is int and 0 <= stamp < 1 << 40)
    identity = f"HIVE local <local@example.invalid> {stamp} +0000"
    objects = {}

    def add(kind, name, content):
        stopped(cancelled)
        oid = _git_id(f"{name} {len(content)}\0".encode("ascii") + content)
        require(oid not in objects)
        objects[oid] = _packed(kind, content)
        return oid

    def commit(blob, title, parent=None):
        tree = add(2, "tree", b"100644 draft.txt\0" + blob)
        ancestry = f"parent {parent}\n" if parent else ""
        record = (f"tree {tree.hex()}\n{ancestry}author {identity}\n"
                  f"committer {identity}\n\n{title}\n")
        return add(1, "commit", record.encode("ascii")).hex()

    first = add(3, "blob", old)
    main = commit(first, "Original")
    second = add(3, "blob", new)
    head = commit(second, "Revision", main)
    refs = f"# v2 git bundle\n{main} refs/heads/main\n{head} refs/heads/revision\n\n"
    pack = b"PACK" + (2).to_bytes(4, "big") + len(objects).to_bytes(4, "big") + b"".join(objects.values())
    bundle = refs.encode("ascii") + pack + _git_id(pack)
    delta = _patch(old, new, first.hex(), second.hex())
    stopped(cancelled)
    info = dict(branch="revision", head=head, base=main, timestamp=stamp, backend="git-bundle-v2",
                before=hashlib.sha256(old).hexdigest(), after=hashlib.sha256(new).hexdigest())
    return bundle, delta, info
