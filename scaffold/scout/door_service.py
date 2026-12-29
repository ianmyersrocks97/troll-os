"""The download service of Troll OS (troll-scout.service): the Model Scout's door under its own account.

It has the internet and nothing else: not the person's files, not the AI core's data, not its token. systemd starts it
when somebody connects to its socket and it ends when nobody has for a while. The kernel says who is calling:

  the owner of this PC   {"yes": "<the exact text they approved>"}, from Trollie's own approval window
  the AI core            one request of the Scout, answered with one line. It ends when the core hangs up.

The core can ask, and only the owner can say yes: the first account the welcome screens made, at the screen, with the
screen unlocked. A search needs a yes from the last ten minutes. A download needs one that names exactly that model,
revision, size and SHA-256, and uses it up; for it the system itself (polkit) shows the model and its size and asks for
the owner's password, so a program that only runs as the owner cannot say yes. Logging out, switching user or locking
the screen drops every yes that was not used. The work is door.py's, in its own process. A finished download is moved to ready/ after its hashes were right, and is gone when the core hangs up.
"""
from __future__ import annotations

import json
import os
import re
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
PASSWORD_SECONDS = 170          # Trollie's window waits 180
SO_PEERPIDFD = 77               # the caller's process itself, not a number another process could get later
OWNER = "/var/lib/troll-os/owner.json"   # troll_owner.py, in the system's own programs
DOWNLOAD = re.compile(r"Download (?P<model>[A-Za-z0-9._/-]{3,193}) \(.{1,900}" + door.DETAILS + r"(?P=model) at revision [0-9a-f]{40}, "
                      r"exactly (?P<size>[0-9,]{1,19}) bytes, SHA-256 [0-9a-f]{64}(?:, [0-9a-f]{64})*, file list [0-9a-f]{24}", re.S)
BROKEN = {"ok": False, "error": "The download service could not do that. Nothing was kept."}


def say(text):
    print(text, flush=True)   # the system journal; only what was asked and how it ended


def owner_uid(path=OWNER):
    """The recorded owner, as long as that account still has that name and number. None: nobody may say yes."""
    import pwd
    try:
        row = json.loads(Path(path).read_text(encoding="utf-8"))
        return row["uid"] if pwd.getpwnam(row["name"]).pw_uid == row["uid"] and 1000 <= row["uid"] < 60000 else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


class Desk:
    """Who is at the screen, from logind, and the owner's password for one download, from polkit."""
    LOGIN = "org.freedesktop.login1"

    def __init__(self, changed):
        """changed() is called at once when a session was locked, left, or another one came to the front."""
        from gi.repository import Gio, GLib
        self.Gio, self.GLib, self.asking = Gio, GLib, threading.Lock()
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

        def heard(_bus, _who, _path, _iface, signal, args):
            if signal == "SessionRemoved" or {"Active", "LockedHint", "ActiveSession"} & ({*args[1]} | {*args[2]}):
                changed()
        for iface, name in (("org.freedesktop.DBus.Properties", "PropertiesChanged"), (self.LOGIN + ".Manager", "SessionRemoved")):
            self.bus.signal_subscribe(self.LOGIN, iface, name, None, None, Gio.DBusSignalFlags.NONE, heard)
        threading.Thread(target=GLib.MainLoop().run, daemon=True).start()

    def _get(self, path, method, *args):
        return self.bus.call_sync(self.LOGIN, path, "org.freedesktop.DBus.Properties", method,
                                  self.GLib.Variant("(" + "s" * len(args) + ")", args), None, self.Gio.DBusCallFlags.NONE, 10_000, None).unpack()[0]

    def here(self, uid):
        """The session of this account if it is the one at the screen and not locked, else None."""
        try:
            name, path = self._get("/org/freedesktop/login1/seat/seat0", "Get", self.LOGIN + ".Seat", "ActiveSession")
            return at_the_screen(self._get(path, "GetAll", self.LOGIN + ".Session"), uid) if name else None
        except self.GLib.Error:
            return None

    def password(self, pidfd, uid, model, size):
        """True when the owner typed their password into the system's own window, which names this model and size."""
        V, name = self.GLib.Variant, f"scout-{time.monotonic_ns()}"
        if pidfd is None or not self.asking.acquire(blocking=False):
            return False
        to = ("org.freedesktop.PolicyKit1", "/org/freedesktop/PolicyKit1/Authority", "org.freedesktop.PolicyKit1.Authority")
        try:
            fds = self.Gio.UnixFDList.new_from_array([os.dup(pidfd)])
            ask = V("((sa{sv})sa{ss}us)", (("unix-process", {"pidfd": V("h", 0), "uid": V("i", uid)}), "online.mominc.troll-scout.download",
                                          {"model": model, "size": size}, 1, name))
            reply, _ = self.bus.call_with_unix_fd_list_sync(*to, "CheckAuthorization", ask, self.GLib.VariantType("((bba{ss}))"),
                                                            self.Gio.DBusCallFlags.NONE, PASSWORD_SECONDS * 1000, fds, None)
            return reply.unpack()[0][0] is True
        except self.GLib.Error as exc:
            say("the password window did not work: " + exc.message[:200])
            self.bus.call(*to, "CancelCheckAuthorization", V("(s)", (name,)), None, self.Gio.DBusCallFlags.NONE, 1000, None, None)
            return False
        finally:
            self.asking.release()


def at_the_screen(row, uid):
    """row: logind's facts about the session in front."""
    good = (row["User"][0], row["Class"], row["Remote"], row["Active"], row["LockedHint"]) == (uid, "user", False, True, False)
    return row["Id"] if good and row["Type"] in ("wayland", "x11") else None


class Service:
    def __init__(self, home, core_uid, run=None, desk=None, owner=owner_uid):
        self.home, self.core, self.run, self.owner = Path(home), core_uid, run or self._run, owner
        self.private, self.part, self.ready = self.home / "door", self.home / "part", self.home / "ready"
        for left in (self.part, self.ready):   # what a power cut or a crash left is never used
            shutil.rmtree(left, ignore_errors=True)
        self.private.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.part.mkdir(mode=0o700)
        self.ready.mkdir()
        self.yes, self.searches_left, self.busy, self.lock = {}, 0, threading.Lock(), threading.Lock()
        self.changes = 0   # counts locks, logouts and user switches
        self.desk = desk or Desk(self.drop)

    def _run(self, request, stop):
        from scaffold.scout.scout import _child
        (self.private / "reply.json").unlink(missing_ok=True)
        (self.private / "request.json").write_text(json.dumps(request), encoding="utf-8")
        seconds = door.FILE_SECONDS if request["do"] == "fetch" else door.RUN_SECONDS
        _child("scaffold.scout.door", self.private, seconds + 30, stop=stop, mib=1024)
        return json.loads((self.private / "reply.json").read_text(encoding="utf-8"))

    # ---- the owner
    def drop(self):
        with self.lock:
            if self.yes:
                say("the screen was locked or left, so an unused yes was dropped")
            self.yes, self.searches_left, self.changes = {}, 0, self.changes + 1

    def hear(self, text, uid, pidfd=None):
        """Keep the owner's yes. False when it does not count."""
        with self.lock:
            changes = self.changes
        session = self.desk.here(uid) if uid is not None and uid == self.owner() else None
        named = DOWNLOAD.fullmatch(text)
        if session is None or not (named or text == door.LOOK):
            return False
        if named and not self.desk.password(pidfd, uid, named["model"], size_words(named["size"])):
            return False
        here = self.desk.here(uid)   # typing a password takes a while
        with self.lock:
            now = time.monotonic()
            self.yes = {t: y for t, y in self.yes.items() if y[0] > now}
            if here != session or self.changes != changes or len(self.yes) > 8:
                return False
            if not named:
                self.searches_left = door.MAX_REQUESTS
            self.yes[text] = (now + YES_SECONDS, uid, session)
            return True

    def _agreed(self, words, use_up):
        """The owner's yes that is these words or ends with them, if there is one and they are still at the unlocked screen."""
        uid = self.owner()
        session = None if uid is None else self.desk.here(uid)
        with self.lock:
            now = time.monotonic()
            text = next((t for t, y in self.yes.items() if t.endswith(words) and y[0] > now and session and y[1:] == (uid, session)), None)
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
        if not self._agreed(door.DETAILS + door.exactly(repo, revision, files), True):
            raise door.Refused("You did not approve exactly this model, revision, size and SHA-256 in Trollie's window. "
                               "Nothing was downloaded.")
        name = door.yes_for(repo, revision, files)
        part, ready = self.part / name[:24], self.ready / name[:24]
        try:
            reply = self.run({"asked": True, "do": do, "items": [
                {"repo": repo, "revision": revision, "files": files, "yes": name, "target": str(part)}]}, stop)
            if reply["ok"] and reply["results"][0]["ok"]:
                if stop():
                    raise InterruptedError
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

    def handle(self, line, uid, pidfd=None):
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
                elif set(asked) == {"yes"} and isinstance(asked["yes"], str):
                    heard = self.hear(asked["yes"], uid, pidfd)
                    say("the owner said yes" if heard else "a yes that does not count here")
                    self._send(line, {"ok": heard})
                else:
                    say("refused a caller")
            except (OSError, ValueError, TypeError):
                return
            finally:
                if pidfd is not None:
                    os.close(pidfd)


def size_words(number):
    """'1,234,567 bytes' and the size a person reads, for the password window."""
    from scaffold.scout import screen
    return f"{screen.size(int(number.replace(',', '')))} ({number} bytes)"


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
        try:
            pidfd = line.getsockopt(socket.SOL_SOCKET, SO_PEERPIDFD)
        except OSError:   # the caller is already gone
            pidfd = None
        threads.append(threading.Thread(target=service.handle, args=(line, uid, pidfd), daemon=True))
        threads[-1].start()


if __name__ == "__main__":
    main()
