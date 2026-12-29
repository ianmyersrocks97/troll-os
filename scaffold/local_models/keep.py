"""The keeper of the model files (troll-models-keep.service): the only program that may change the model folder.

It has its own account, no network and no graphics card. The kernel says who is calling:

  the owner, at the unlocked screen (Trollie's window)
      {"list": true}      the models here, and what the model service is doing
      {"add": "name"}     with the opened file itself, never a path: "use a model I already have". The answer says its name,
                          size, SHA-256 and kind. Only {"yes": "<that SHA-256>"} on the same line copies it, and the copy is
                          checked against that SHA-256 again.
      {"remove": "id"}
  the AI core
      {"take": …}         a model the download service has just put in its ready folder. Only the owner's yes and password
                          can put one there, so the core cannot bring a file of its own.
      {"kept": "id"}, {"drop": "id"}   the Scout's keep and remove, only for models that came that way. "gone" in the answer to
                                       drop: the files themselves are not there any more, whatever the list says
      {"stop": true}, {"clear": true}  STOP ends a copy at once and is written down
"""
from __future__ import annotations

import array
import hashlib
import json
import os
import re
import select
import socket
import stat
import sys
import threading
import time
from pathlib import Path

from scaffold.local_models import gguf, creator_tools
from scaffold.local_models.service import FOLDER, STOPPED, Latch, models, peer_uid, say
from scaffold.scout.door import Refused, check_disk

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P2"
READY = "/var/lib/troll-scout/ready"
STATUS = "/run/troll-models-engine/status.json"
IDLE_SECONDS, YES_SECONDS, STEP = 300, 600, 4 << 20
RUNS = {"chat": "It can answer you.", "embed": "It compares texts. It does not chat.", "rerank": "It sorts search results. It does not chat.",
        "eyes": "This is a picture reader. It needs its matching supported GGUF model.",
        "other": "Troll OS keeps it but the model program cannot run this kind. It runs GGUF files."}


def nice_name(text):
    """A name a person can read, from a file name nobody checked."""
    text = re.sub(r"\.(gguf|safetensors)$", "", os.path.basename(str(text)), flags=re.I)
    return " ".join(re.sub(r"[^\w .+\-]", " ", text).split())[:80] or "Model"


NOT_YOURS = "You added that model yourself, so only you can change it."


class Keeper:
    def __init__(self, home, core_uid, desk=None, owner=None, folder=FOLDER, ready=READY, status=STATUS):
        self.folder, self.ready, self.status, self.core = Path(folder), Path(ready), Path(status), core_uid
        self.stop_word, self.busy = Latch(Path(home) / "stopped"), threading.Lock()
        self.halt = 0          # counts STOPs, so a copy knows one came
        for left in self.folder.glob("*.part"):   # a power cut in the middle of a copy: half a file is no model
            left.unlink()
        named = {n.stem for n in self.folder.glob("*.json")}
        for left in self.folder.glob("*.*"):
            if left.stem not in named:
                left.unlink()
        if owner is None:
            from scaffold.scout.door_service import owner_uid as owner
        self.owner = owner
        if desk is None:
            from scaffold.scout.door_service import Desk
            desk = Desk(lambda: None)
        self.desk = desk

    def allowed(self, uid):
        """The login session in front, or None: not the owner, not at the screen, or locked."""
        return self.desk.here(uid) if uid is not None and uid == self.owner() else None

    # ---- the files
    def _read(self, f, size, each, halt, line):
        """SHA-256 of the whole file. each(chunk) gets every piece."""
        digest, left = hashlib.sha256(), size
        f.seek(0)
        while left:
            if self.stop_word or self.halt != halt:
                raise Refused(STOPPED + " Nothing was copied.")
            if select.select([line], [], [], 0)[0] and line.recv(1, socket.MSG_PEEK) == b"":
                raise ConnectionError
            chunk = f.read(min(STEP, left))
            if not chunk:
                raise Refused("The file became shorter while I read it, so nothing was kept.")
            digest.update(chunk)
            each(chunk)
            left -= len(chunk)
        return digest.hexdigest()

    def _copy(self, f, size, sha256, facts, halt, line):
        """The only way a model gets in: whole, checked, on the disk, and only then named."""
        name = sha256[:24]
        part, file = self.folder / f"{name}.part", self.folder / f"{name}.{facts['format']}"
        try:
            with part.open("xb") as out:
                def each(chunk):
                    check_disk(self.folder, len(chunk))   # others use the drive meanwhile
                    out.write(chunk)
                if self._read(f, size, each, halt, line) != sha256:
                    raise Refused("The copy does not match the SHA-256 it should have, so it was not kept.")
                out.flush()
                os.fsync(out.fileno())           # this can take a while
            if self.stop_word or self.halt != halt:
                raise Refused(STOPPED + " Nothing was copied.")
            part.chmod(0o640)
            part.replace(file)
            self._note(name, {**facts, "size": size, "sha256": sha256})
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        return name

    def _note(self, name, row):
        part = self.folder / f"{name}.part"
        with part.open("w", encoding="utf-8") as out:
            json.dump(row, out)
            out.flush()
            os.fsync(out.fileno())
        part.chmod(0o640)
        part.replace(self.folder / f"{name}.json")
        self._sync()

    def _sync(self):
        fd = os.open(self.folder, os.O_RDONLY)
        os.fsync(fd)
        os.close(fd)

    def _delete(self, name):
        """The model itself first. While it cannot be deleted its note stays, so it stays on the list and can be removed again.
        Any trouble is an OSError. Only "there is no such file" counts as gone."""
        for end in ("part", "gguf", "safetensors", "json"):
            (self.folder / f"{name}.{end}").unlink(missing_ok=True)
        self._sync()
        for end in ("gguf", "safetensors"):
            try:
                os.lstat(self.folder / f"{name}.{end}")
            except FileNotFoundError:
                continue
            raise OSError("the model is still there")

    def _drop(self, name):
        """For the core. Also a model the list does not show, because its file is damaged or only half was removed."""
        if not isinstance(name, str) or not re.fullmatch(r"[0-9a-f]{24}", name):
            raise Refused("That is not a model.")
        try:
            row = json.loads((self.folder / f"{name}.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            row = {"from": "scout"}   # a file without a note is nobody's and is cleaned up at the next start anyway
        if row["from"] != "scout":
            raise Refused(NOT_YOURS)
        self._delete(name)
        say("removed a model of the Scout")
        return {"ok": True, "gone": True}

    def _row(self, name):
        row = next((r for r in models(self.folder) if r["id"] == name), None)
        if row is None:
            raise Refused("That model is not here any more.")
        return row

    # ---- the owner
    def add(self, line, name, fd):
        if fd is None:
            raise Refused("No file came with that.")
        halt, session = self.halt, self.allowed(peer_uid(line))
        with os.fdopen(os.dup(fd), "rb") as f:
            facts = os.fstat(f.fileno())
            if not stat.S_ISREG(facts.st_mode):
                raise Refused("That is not a file.")
            about = gguf.about(f)
            size, told = facts.st_size, [time.monotonic(), 0]
            check_disk(self.folder, size)

            def progress(chunk):
                told[1] += len(chunk)
                if time.monotonic() - told[0] > 0.5:
                    told[0] = time.monotonic()
                    send(line, {"read": told[1], "of": size})
            if self.stop_word:
                raise Refused(STOPPED)
            sha256 = self._read(f, size, progress, halt, line)
            if any(r["sha256"] == sha256 for r in models(self.folder)):
                raise Refused("You already have this model here.")
            name = nice_name(name)
            send(line, {"offer": {"name": name, "size": size, "sha256": sha256, "kind": about["kind"], "note": creator_tools.note(sha256) or RUNS[about["kind"]]}})
            line.settimeout(YES_SECONDS)
            answer = json.loads(hear(line)[0] or b"{}")
            if answer != {"yes": sha256}:
                raise Refused("Nothing was copied.")
            if session is None or self.allowed(peer_uid(line)) != session:
                raise Refused("The screen was locked or left, so nothing was copied.")
            check_disk(self.folder, size)
            told[1] = 0

            class Told:   # the same reading, and it says how far it is
                seek, read = f.seek, staticmethod(lambda n: (lambda c: (progress(c), c)[1])(f.read(n)))
            made = self._copy(Told, size, sha256, {**about, "name": name, "from": "owner", "state": "kept"}, halt, line)
        say(f"added a model: {name}, {size} bytes")
        return {"ok": True, "id": made}

    # ---- the core
    def take(self, line, asked):
        folder, file, sha256, name = (asked[k] for k in ("folder", "file", "sha256", "name"))
        if not re.fullmatch(r"[0-9a-f]{24}", folder) or not re.fullmatch(r"[0-9a-f]{64}", sha256) or ".." in Path(file).parts:
            raise Refused("That is not a finished download.")
        halt = self.halt
        if self.stop_word:
            raise Refused(STOPPED)
        place = (self.ready / folder).resolve()
        path = (place / file).resolve()
        if place.parent != self.ready.resolve() or not path.is_relative_to(place) or not path.is_file():
            raise Refused("That is not a finished download.")
        if old := next((r for r in models(self.folder) if r["sha256"] == sha256), None):
            return {"ok": True, "id": old["id"]}
        for row in models(self.folder):   # tried before and never kept
            if row.get("state") == "trial":
                self._delete(row["id"])
        with path.open("rb") as f:
            about, size = gguf.about(f), os.fstat(f.fileno()).st_size
            check_disk(self.folder, size)
            made = self._copy(f, size, sha256, {**about, "name": nice_name(name), "from": "scout", "state": "trial"}, halt, line)
        say(f"took over a download, {size} bytes")
        return {"ok": True, "id": made}

    def answer(self, line, uid, asked, fd):
        core, (what, value) = uid == self.core, next(iter(asked.items()))
        if core and what in ("stop", "clear"):
            if what == "stop":
                self.halt += 1
                self.stop_word.set()
            else:
                self.stop_word.clear()
            return {"ok": True}
        if not core and not self.allowed(uid):
            raise Refused("Only the owner of this PC, at the unlocked screen, can change the models.")
        if what == "list":
            try:
                doing = json.loads(self.status.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                doing = {"running": False, "stopped": bool(self.stop_word)}
            rows = [r for r in models(self.folder) if r.get("state") == "kept"]
            available = creator_tools.inventory(rows)
            return {"ok": True, "now": doing, "models": [
                {**{k: r[k] for k in ("id", "name", "size", "sha256", "kind")},
                 "note": creator_tools.note(r["sha256"], available) or RUNS[r["kind"]]} for r in rows]}
        if what not in (("take", "kept", "drop") if core else ("add", "remove")):
            raise Refused("The keeper does not do that.")
        if not self.busy.acquire(blocking=False):
            raise Refused("I am still copying another model. Try again when it is done.")
        try:
            if what == "add":
                return self.add(line, value, fd)
            if what == "take":
                return self.take(line, value)
            if what == "drop":
                return self._drop(value)
            row = self._row(value)
            if core and row["from"] != "scout":
                raise Refused(NOT_YOURS)
            if what == "kept":
                self._note(row["id"], {k: v for k, v in row.items() if k not in ("id", "file")} | {"state": "kept"})
            else:
                self._delete(row["id"])
                say(f"removed a model: {row['name']}")
            return {"ok": True}
        finally:
            self.busy.release()

    def handle(self, line):
        fd = None
        with line:
            try:
                uid = peer_uid(line)
                line.settimeout(15)
                raw, fd = hear(line)
                asked = json.loads(raw)
                if not isinstance(asked, dict) or len(asked) != 1:
                    raise ValueError
                line.settimeout(60)
                try:
                    reply = self.answer(line, uid, asked, fd)
                except (Refused, gguf.BadModel) as exc:
                    reply = {"ok": False, "error": str(exc).replace("Nothing was downloaded.", "Nothing was copied.")}
                except OSError as exc:
                    if isinstance(exc, (ConnectionError, TimeoutError)):
                        raise
                    say(f"a file problem: {type(exc).__name__} {exc.errno}")
                    reply = {"ok": False, "error": "The drive or the file could not be read or written. Nothing was kept."}
                send(line, reply)
            except (OSError, ValueError, KeyError, TypeError):
                return
            finally:
                if fd is not None:
                    os.close(fd)


def hear(line):
    """One line, and the opened file that came with it, if any."""
    raw, fd = b"", None
    while not raw.endswith(b"\n") and len(raw) < 1 << 16:
        part, extra, _, _ = line.recvmsg(4096, socket.CMSG_SPACE(4 * 4))
        for level, kind, data in extra:
            if (level, kind) == (socket.SOL_SOCKET, socket.SCM_RIGHTS):
                got = array.array("i", data[:len(data) // 4 * 4])
                for other in got[1:] if fd is None else got:
                    os.close(other)
                fd = got[0] if fd is None else fd
        raw += part
        if not part:
            break
    return raw, fd


def send(line, value):
    line.sendall(json.dumps(value).encode() + b"\n")


def main():
    import pwd
    keeper = Keeper(os.environ["STATE_DIRECTORY"].split(":")[0], pwd.getpwnam("hexgenie").pw_uid)
    server, threads = socket.socket(fileno=3), []
    server.settimeout(IDLE_SECONDS)
    while True:
        try:
            line, _ = server.accept()
        except TimeoutError:
            if any(t.is_alive() for t in threads):
                continue
            return
        threads = [t for t in threads if t.is_alive()]
        if len(threads) >= 8:
            line.close()
            continue
        threads.append(threading.Thread(target=keeper.handle, args=(line,), daemon=True))
        threads[-1].start()


if __name__ == "__main__":
    sys.exit(main())
