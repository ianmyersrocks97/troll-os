"""The download service of Troll OS (troll-scout.service): the Model Scout's door under its own account.

It has the internet and nothing else: not the person's files, not the AI core's data, not its token. systemd starts it
when somebody connects to its socket and it ends when nobody has for a while. The kernel says who is calling:

  the person at the screen   {"yes": "<the exact text they approved>"}, from Trollie's own approval window
  the AI core                one request of the Scout, answered with one line. It ends when the core hangs up.

The core can ask, and only the person can say yes. A search needs a yes from the last ten minutes; a download needs
one that names exactly that model, revision, size and SHA-256, and uses it up. The work is door.py's, in its own
process. A finished download is moved to ready/ after its hashes were right, and is gone when the core hangs up.
"""
from __future__ import annotations

import json
import os
import select
import shutil
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

from scaffold.scout import door

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P2"
YES_SECONDS, IDLE_SECONDS, MAX_LINE = 600, 900, 1 << 20
BROKEN = {"ok": False, "error": "The download service could not do that. Nothing was kept."}


def say(text):
    print(text, flush=True)   # the system journal; only what was asked and how it ended


class Service:
    def __init__(self, home, core_uid, run=None):
        self.home, self.core, self.run = Path(home), core_uid, run or self._run
        self.private, self.part, self.ready = self.home / "door", self.home / "part", self.home / "ready"
        for left in (self.part, self.ready):   # what a power cut or a crash left is never used
            shutil.rmtree(left, ignore_errors=True)
        self.private.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.part.mkdir(mode=0o700)
        self.ready.mkdir()
        self.yes, self.searches_left, self.busy, self.lock = {}, 0, threading.Lock(), threading.Lock()

    def _run(self, request, stop):
        from scaffold.scout.scout import _child
        (self.private / "reply.json").unlink(missing_ok=True)
        (self.private / "request.json").write_text(json.dumps(request), encoding="utf-8")
        seconds = door.FILE_SECONDS if request["do"] == "fetch" else door.RUN_SECONDS
        _child("scaffold.scout.door", self.private, seconds + 30, stop=stop, mib=1024)
        return json.loads((self.private / "reply.json").read_text(encoding="utf-8"))

    # ---- the person
    def hear(self, text):
        with self.lock:
            now = time.monotonic()
            self.yes = {t: until for t, until in self.yes.items() if until > now}
            if text == door.LOOK:
                self.searches_left = door.MAX_REQUESTS
            elif not text.startswith("Download ") or len(self.yes) > 8:
                return False
            self.yes[text] = now + YES_SECONDS
            return True

    def _agreed(self, words, use_up):
        """The person's yes that starts with these words, if there is one."""
        with self.lock:
            text = next((t for t, until in self.yes.items() if t.startswith(words) and until > time.monotonic()), None)
            if text and use_up:
                del self.yes[text]
            return text is not None

    # ---- the core
    def answer(self, asked, stop):
        do, items = asked["do"], asked["items"]
        if do in ("search", "detail"):
            if not self._agreed(door.LOOK, False):
                raise door.Refused("You did not approve a search in Trollie's window, so nothing was sent.")
            reply = self.run({"asked": True, "do": do, "items": items, "budget": min(asked["budget"], self.searches_left)}, stop)
            self.searches_left = min(self.searches_left, reply.get("left", 0))
            return reply
        if do != "fetch" or len(items) != 1:
            raise door.Refused("The download service does not do that.")
        repo, revision, files = (items[0][k] for k in ("repo", "revision", "files"))
        door.Door._names(repo, revision)
        if not self._agreed("Download " + door.exactly(repo, revision, files) + " (", True):
            raise door.Refused("You did not approve exactly this model, revision, size and SHA-256 in Trollie's window. "
                               "Nothing was downloaded.")
        name = door.yes_for(repo, revision, files)
        part, ready = self.part / name[:24], self.ready / name[:24]
        try:
            reply = self.run({"asked": True, "do": do, "items": [
                {"repo": repo, "revision": revision, "files": files, "yes": name, "target": str(part)}]}, stop)
            if reply["ok"] and reply["results"][0]["ok"]:
                os.replace(part, ready)   # only now can the core see it
                reply["results"][0]["value"] = {"folder": str(ready)}
            return reply
        finally:
            shutil.rmtree(part, ignore_errors=True)

    def _work(self, line, asked):
        def gone():
            return bool(select.select([line], [], [], 0)[0]) and line.recv(1, socket.MSG_PEEK) == b""
        if not self.busy.acquire(blocking=False):
            return self._send(line, {"ok": False, "error": "The download service is still busy with something else."})
        what, how = "a request", "failed"
        try:
            what = {"search": "search", "detail": "look closer", "fetch": "download"}.get(asked.get("do"), "a request")
            try:
                reply = self.answer(asked, gone)
            except door.Refused as exc:
                reply = {"ok": False, "error": str(exc)}
            except (KeyError, TypeError, ValueError, AttributeError, OSError, subprocess.SubprocessError) as exc:
                if isinstance(exc, InterruptedError):
                    raise
                reply = BROKEN
            errors = [r["error"] for r in reply.get("results", ()) if not r["ok"]] if reply["ok"] else [reply["error"]]
            how = "; ".join(dict.fromkeys(errors)) or "done"
            self._send(line, reply)
            if what == "download" and how == "done":
                line.settimeout(3600)
                line.recv(1)   # the core makes its own copy and hangs up
        except InterruptedError:
            how = "stopped"
        except OSError:
            how = "the AI core went away"
        finally:
            for made in self.ready.iterdir():
                shutil.rmtree(made, ignore_errors=True)
            self.busy.release()
            say(f"{what}: {how}")

    @staticmethod
    def _send(line, reply):
        line.settimeout(60)
        line.sendall(json.dumps(reply).encode() + b"\n")

    def handle(self, line, uid):
        """One caller, one line."""
        with line:
            try:
                line.settimeout(10)
                raw = b""
                while not raw.endswith(b"\n"):
                    part = line.recv(1 << 16)
                    raw += part
                    if not part or len(raw) > MAX_LINE:
                        return
                asked = json.loads(raw)
                if not isinstance(asked, dict):
                    raise ValueError
                if uid == self.core:
                    self._work(line, asked)
                elif 1000 <= uid < 60000 and set(asked) == {"yes"} and isinstance(asked["yes"], str):
                    heard = self.hear(asked["yes"])
                    say("the person said yes" if heard else "a yes that means nothing here")
                    self._send(line, {"ok": heard})
                else:
                    say("refused a caller")
            except (OSError, ValueError, TypeError):
                return


def main():
    import pwd
    service = Service(os.environ["STATE_DIRECTORY"], pwd.getpwnam("hexgenie").pw_uid)
    server, threads = socket.socket(fileno=3), []   # systemd made the socket and decides who may connect
    server.settimeout(IDLE_SECONDS)
    while True:
        try:
            line, _ = server.accept()
        except TimeoutError:
            if any(t.is_alive() for t in threads):
                continue
            return
        uid = struct.unpack("3i", line.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]
        threads = [t for t in threads if t.is_alive()]
        if len(threads) >= 8:
            line.close()
            continue
        threads.append(threading.Thread(target=service.handle, args=(line, uid), daemon=True))
        threads[-1].start()


if __name__ == "__main__":
    main()
