"""The Model Scout's desk: look, show, try, keep, put back. One owner decision at a time.

Every step that matters is a signed entry linked to the one before it. What is in use is
worked out from that history alone, so an edited file or a broken link means "nothing adopted".
Two different approvals stand between a stranger's model and Troll OS: one for the download of an
exact model, revision and size, and one to keep it after it passed its trial.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from scaffold.creative.design import ActionError
from scaffold.local_models.desk import from_environment
from scaffold.scout import checks, connected, door, needs, screen

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P1"
REPO_ROOT = Path(__file__).resolve().parents[2]
PER_NEED, TRIAL_SECONDS, TRIAL_MIB = 3, 900, 8192
CHAIN = "scout/history"
DAMAGED = "The scout's history was changed or damaged, so no scouted model is trusted or used."
NO_DOOR = ("I cannot search for or download models right now. The AI core has no internet on purpose, and the separate "
           "download service is not running. Everything else keeps working.")
OFFLINE = "Troll OS is set to offline, so nothing was sent. Everything else keeps working."
_PHRASES = (
    ("look", r"(?:(?:can|could|would) you )?(?:look for|find|search for) (?:me )?(?:a (?:new )?)?model for (?P<value>[a-z0-9 -]{2,90})"),
    ("look", r"(?:look|search) for (?:new|better) models|find (?:new|better) models"),
    ("found", r"(?:what|which) models did you find|show (?:me )?the models you found"),
    ("why", r"why did you reject (?P<value>.{2,100})"),
    ("try", r"try (?:model (?:number )?|number )(?P<value>\d{1,3}|[a-z-]+(?: [a-z]+)?)"),
    ("keep", r"keep it|keep that model"),
    ("remove", r"remove (?:that|the) model"),
)
_DESKS: dict[str, "Scout"] = {}   # a plan carries only the place, never a live object


def heard(text):
    """(command, value) for a whole matching sentence, else None. No model is used."""
    low = re.sub(r"^(?:(?:hey|yo),?\s+)?(?:trollie|troll os|tee|genie|hive|hexgenie)\b[\s,!.:-]*", "", " ".join(text.split()), flags=re.I)
    low = re.sub(r"^please\s+|(?:\s+please)?[\s.!?]*$", "", low, flags=re.I)
    for command, pattern in _PHRASES:
        if match := re.fullmatch(pattern, low, re.I):
            value = match.groupdict().get("value")
            if command == "try" and not value.isdecimal():
                try:
                    _number(value)
                except ValueError:
                    return None
            return command, value
    return None


STILL_HERE = "could not be deleted and are still on this device"


def _number(words):
    from scaffold.capabilities.media_language import spoken_integer
    return int(words) if words.isdecimal() else spoken_integer(words)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def intact(folder, files):
    """Exactly the agreed files, each with its agreed size and hash, and nothing else in the folder."""
    folder = Path(folder)
    there = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if not p.is_dir()} if folder.is_dir() else set()
    if there != {f["name"] for f in files}:
        return False
    for f in files:
        path = folder / f["name"]
        kind, _, wanted = f["hash"].partition(":")
        if path.is_symlink() or path.stat().st_size != f["bytes"]:
            return False
        digest = door.new_hash(kind, f["bytes"])
        with path.open("rb") as stream:
            while chunk := stream.read(1 << 20):
                digest.update(chunk)
        if digest.hexdigest() != wanted:
            return False
    return True


def _child(module, folder, seconds, *, stop, mib, flight="off", offline=False):
    """A fixed module of ours in its own process with a short environment: no tokens, no user settings."""
    from scaffold.capabilities.process_lease import captured

    keep = ("SYSTEMROOT", "SYSTEMDRIVE", "HIVE_REPO_ROOT", "SSL_CERT_FILE", "SSL_CERT_DIR")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(PYTHONPATH=str(REPO_ROOT), PYTHONUTF8="1", TEMP=str(folder), TMP=str(folder), TMPDIR=str(folder),
               HIVE_FLIGHT_ROOT=flight, OPENBLAS_NUM_THREADS="1", HIVE_OFFLINE_SWITCH="1" if offline else "0")
    return captured([sys.executable, "-B", "-m", module, str(folder)], str(REPO_ROOT), env, seconds, check=stop, max_mib=mib)


class Scout:
    def __init__(self, root, signer, *, may_go_online=lambda: None, passphrase=None, recovery_code=None, call_door=None):
        """signer: a callable giving the device's Signer. may_go_online raises PermissionError while offline is chosen."""
        self.root = Path(root).resolve()
        self._signer, self.may_go_online, self._keys = signer, may_go_online, (passphrase, recovery_code)
        self.service = os.environ.get("HIVE_SCOUT_DOOR", "")   # Troll OS: the socket of its download service, or none
        self.call_door = call_door or (self._service if self.service else self._door)
        self.models = from_environment()   # Troll OS: chat models live with its model service, not in this folder
        self.lock = threading.RLock()
        _DESKS[str(self.root)] = self

    # ---- the signed history
    def _store(self):
        import scaffold.learning.recursive_loop  # noqa: F401 - puts HIVE's own source on the path
        from hive.storage import Store

        return Store(self.root / "history", passphrase=self._keys[0], recovery_code=self._keys[1])

    @staticmethod
    def _digest(entry):
        return hashlib.sha256(json.dumps(entry, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def history(self):
        """All entries. Any wrong signature or link refuses the whole history.

        ponytail: cutting entries off the end is not noticed; keep a signed count elsewhere if that ever matters."""
        if not (self.root / "history").is_dir():
            return []
        signer = self._signer()
        try:
            store = self._store()
            try:
                chain = store.get(CHAIN, [])
            finally:
                store.db.close()
        except Exception:  # noqa: BLE001 - a file that cannot be opened or decoded is damage too
            raise ActionError(DAMAGED) from None
        before = ""
        for entry in chain if isinstance(chain, list) else [None]:
            body = {k: v for k, v in entry.items() if k != "sig"} if isinstance(entry, dict) else {}
            if body.get("before") != before or not signer.verify(signer.public_hex, body, str(entry.get("sig"))):
                raise ActionError(DAMAGED)
            before = self._digest(entry)
        return chain

    def _write(self, what, **facts):
        chain = self.history()
        body = {"what": what, "at": _now(), "before": self._digest(chain[-1]) if chain else "", **facts}
        store = self._store()
        try:
            store.set(CHAIN, [*chain, {**body, "sig": self._signer().sign(body)}])
        finally:
            store.db.close()

    def _kept(self):
        """({need: [older, …, in use]}, needs in the order they were given a model)."""
        kept, latest = {}, []
        for entry in self.history():
            if entry["what"] == "adopted":
                kept.setdefault(entry["need"], []).append(entry)
                latest.append(entry["need"])
            elif entry["what"] == "removed":
                kept[entry["need"]].pop()
                del latest[len(latest) - 1 - latest[::-1].index(entry["need"])]
        return {k: v for k, v in kept.items() if v}, latest

    def _using(self):
        return {need: stack[-1] for need, stack in self._kept()[0].items()}

    def in_use(self, need):
        """The adopted model for a need, or None. A catalog row is only helped by a model listed here."""
        try:
            entry = self._using().get(need)
        except ActionError:
            return None
        if entry and entry["check"] == "chat":
            return entry if self._has(entry) else None
        return entry if entry and all((self._place("models", entry) / f["name"]).is_file() for f in entry["files"]) else None

    def unusable(self, need):
        """Why no kept model can serve this need right now, or None. The files are hashed each time.

        ponytail: a few hundredths of a second for today's 56 MB; remember file times if a kept model is gigabytes."""
        try:
            entry = self._using().get(need)
            if entry is None:
                return f'None is in use for this. Say "{needs.search_prompt(need)}" to search, then "What models did you find?"'
            if not (self._has(entry) if entry["check"] == "chat" else intact(self._place("models", entry), entry["files"])):
                return f"The files of {entry['repo']} are missing or changed, so it is not used. Remove it in the Model Scout and test one again."
        except ActionError as exc:
            return str(exc)
        except OSError:
            return "The kept model's files could not be read."
        return None

    def answer(self, need, case, scratch, stop):
        """One case for the kept model, in the same sealed offline process and after the same hash check as a trial."""
        if not self.lock.acquire(blocking=False):
            raise ActionError("The Model Scout is busy. Try again when it is done.")
        try:
            entry = self._using().get(need)
            if entry is None:
                raise ActionError("No model is in use for this any more, so nothing was done.")
            said = self._answers(entry, self._place("models", entry), [{"id": "yours", **case}], Path(scratch), stop)
        finally:
            self.lock.release()
        if not said["ok"]:
            raise ActionError(said["error"])
        return said["answers"][0]["said"], entry

    @staticmethod
    def _chat_id(entry):
        return entry["files"][0]["hash"].partition(":")[2][:24]   # the keeper names a model by its SHA-256

    def _has(self, entry):
        return self.models is not None and self.models.kept(self._chat_id(entry))

    def _settle(self, what, entry):
        try:
            return self.models.settle(what, self._chat_id(entry))
        except (AttributeError, OSError, ValueError) as exc:
            raise ActionError(str(exc) if isinstance(exc, ValueError) else "The keeper of the model files did not answer.") from None

    def _served(self, using):
        """The needs in use whose ability really runs on its kept model."""
        return {need for need in using if (need in connected.CONNECTED or need == needs.CHAT.id) and self.unusable(need) is None}

    def _waiting(self):
        """The model that passed the latest trial and has not been kept yet."""
        last = next((e for e in reversed(self.history()) if e["what"] in ("fetching", "trial", "adopted")), None)
        return last if last and last["what"] == "trial" and last["passed"] is True else None

    def _waiting_mark(self):
        """Which trial waits to be kept, so one yes is about exactly that one. "none" when there is none."""
        entry = self._waiting()
        return self._digest(entry) if entry else "none"

    def _left(self):
        """Models that are out of use and whose files were not surely deleted. A model that is in use again is not one of them."""
        left = {}
        for e in self.history():
            if e["what"] == "removed" and e.get("files_left"):
                left[self._digest(e)] = e
            elif e["what"] == "cleared":
                left.pop(e["entry"], None)
        kept = self._kept()[0]
        return {k: e for k, e in left.items() if not self._shared(kept, e)}

    def _delete(self, entry):
        """True only when the files are really gone."""
        if entry["check"] != "chat":
            place = self._place("models", entry)
            shutil.rmtree(place, ignore_errors=True)
            try:
                os.lstat(place)
            except FileNotFoundError:
                return True
            except OSError:
                pass                                      # it cannot be seen. That is not gone
            return False
        try:      # only the keeper sees the files. A list without the model does not say that its file is gone
            return self._settle("drop", entry)["gone"] is True
        except (ActionError, TypeError, KeyError):
            return False                                  # nobody answered, or no clear yes: nobody knows

    def _place(self, kind, entry):
        return self.root / kind / door.yes_for(entry["repo"], entry["revision"], entry["files"])[:24]

    # ---- the door
    def _door(self, request, *, stop):
        folder = self.root / "door"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "reply.json").unlink(missing_ok=True)
        (folder / "request.json").write_text(json.dumps(request), encoding="utf-8")
        seconds = door.FILE_SECONDS if request["do"] == "fetch" else door.RUN_SECONDS
        try:
            from scaffold.learning import flight_recorder
            _child("scaffold.scout.door", folder, seconds + 60, stop=stop, mib=3072, flight=str(flight_recorder.root() or "off"))
            return json.loads((folder / "reply.json").read_text(encoding="utf-8"))
        except InterruptedError:
            raise
        except (OSError, ValueError, subprocess.SubprocessError):
            return {"ok": False, "error": "The internet door did not answer, so I could not look. Everything else keeps working."}

    def _service(self, request, *, stop):
        """The same request to the separate download service. It takes the yes from the person's own window, not from here."""
        fetch, look_again = request["do"] == "fetch", [0.0]

        def ended():
            if time.monotonic() > look_again[0]:   # going offline ends a download too
                self.may_go_online()
                look_again[0] = time.monotonic() + 2
            return stop()

        def take(reply):
            """Our own copy: the service keeps no way to change a file after it was checked here."""
            if fetch and reply["ok"] and reply["results"][0]["ok"]:
                try:
                    copy(reply, request["items"][0])
                except BaseException:   # a half copy is no copy
                    shutil.rmtree(request["items"][0]["target"], ignore_errors=True)
                    raise

        def copy(reply, item):
            if item["files"][0]["name"].casefold().endswith(".gguf"):   # the keeper takes it from the ready folder itself
                f, folder = item["files"][0], Path(reply["results"][0]["value"]["folder"]).name
                return self.models.take(folder, f["name"], f["hash"].partition(":")[2], item["repo"].partition("/")[2], ended)
            for f in item["files"]:
                came, mine = Path(reply["results"][0]["value"]["folder"]) / f["name"], Path(item["target"]) / f["name"]
                if not stat.S_ISREG(came.lstat().st_mode) or came.stat().st_size != f["bytes"]:
                    raise ValueError
                mine.parent.mkdir(parents=True, exist_ok=True)
                with came.open("rb") as source, mine.open("xb") as out:
                    while chunk := source.read(1 << 20):
                        if ended():
                            raise InterruptedError
                        door.check_disk(mine.parent, len(chunk))   # others use the drive meanwhile
                        out.write(chunk)
            if ended():
                raise InterruptedError
        items = [{k: v for k, v in i.items() if k not in ("target", "yes")} for i in request["items"]]
        try:
            return door.call(self.service, {**request, "items": items}, ended,
                             (door.FILE_SECONDS if fetch else door.RUN_SECONDS) + 60, take)
        except InterruptedError:
            raise
        except door.Refused as exc:
            return {"ok": False, "error": str(exc).replace("Nothing was downloaded.", "Nothing was kept.")}
        except TimeoutError:
            return {"ok": False, "error": "The download service did not answer in time, so I stopped waiting. Everything else keeps working."}
        except (FileNotFoundError, ConnectionRefusedError):
            return {"ok": False, "error": NO_DOOR}
        except PermissionError:
            return {"ok": False, "error": OFFLINE if self.offline() else NO_DOOR}
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            return {"ok": False, "error": "The download service stopped or gave a broken answer. Nothing was kept. Everything else keeps working."}

    def offline(self):
        try:
            self.may_go_online()
        except PermissionError:
            return True
        return False

    def no_door(self):
        """Where the system says there is no way out, say so before asking for a yes."""
        return NO_DOOR if self.service and not os.path.exists(self.service) else ""

    def _ask(self, do, items, stop, budget=door.MAX_REQUESTS):
        if self.no_door():
            raise ActionError(NO_DOOR)
        if self.offline():
            raise ActionError(OFFLINE)
        return self.call_door({"asked": True, "do": do, "items": items, "budget": budget}, stop=stop)

    # ---- look
    def look(self, stop=lambda: False, budget=door.MAX_REQUESTS, *, target=None):
        served = self._served(self._using())
        available = needs.missing() if target else needs.every()
        wanted = [n for n in available if n.id not in served and (target is None or n.id == target)]
        if not wanted:
            raise ActionError("There is no matching gap to search for. Nothing was sent.")
        searches = list(dict.fromkeys(s for n in wanted for s in n.searches))
        reply = self._ask("search", [dict(words=w, task=t, onnx=o) for w, t, o in searches], stop, budget)
        if not reply["ok"]:
            raise ActionError(reply["error"])
        found = {s: r["value"] for s, r in zip(searches, reply["results"]) if r["ok"]}
        if not found:
            raise ActionError("No search went through: " + reply["results"][0]["error"])
        left, note = reply["left"], "" if len(found) == len(searches) else "some searches were refused."
        chosen, rejected, queue = {n.id: [] for n in wanted}, [], {}

        def reject(need, repo, why):
            rejected.append({"need": need.id, "repo": repo, "why": str(why)})
        for need in wanted:
            seen = {m["id"]: m for s in need.searches for m in found.get(s, ())
                    if isinstance(m, dict) and door.REPO.fullmatch(str(m.get("id")))}
            passed = []
            for entry in seen.values():
                try:
                    screen.listing(entry, need)
                    passed.append(entry)
                except screen.Rejected as why:
                    reject(need, entry["id"], why)
            queue[need.id] = sorted(passed, key=lambda m: screen.order(m, need))
        while left > 0:   # one look for every need before a second look for any
            turn = [(n, queue[n.id].pop(0)) for n in wanted if queue[n.id] and len(chosen[n.id]) < PER_NEED]
            for need, entry in turn[left:]:
                queue[need.id].insert(0, entry)
            if not (turn := turn[:left]):
                break
            reply = self._ask("detail", [dict(repo=m["id"], revision=m["sha"]) for _, m in turn], stop, left)
            if not reply["ok"]:
                note = reply["error"]
                for need, entry in turn:
                    queue[need.id].insert(0, entry)
                break
            left = reply["left"]
            for (need, entry), result in zip(turn, reply["results"]):
                try:
                    screen.require(result["ok"], result.get("error", ""))
                    chosen[need.id].append(screen.judge(entry, result["value"], need))
                except screen.Rejected as why:
                    reject(need, entry["id"], why)
        for need in wanted:
            for entry in queue[need.id]:
                reject(need, entry["id"], "It passed the first rules, but others looked like a better fit, so I did not look closely.")
        for mine in chosen.values():
            mine.sort(key=lambda c: bool(c["library"]))   # what can be tried here comes first
        findings = {"at": _now(), "note": note,
                    "needs": [{"id": n.id, "title": n.title, "check": n.check} for n in wanted],
                    "candidates": [c for n in wanted for c in chosen[n.id]], "rejected": rejected}
        raw = json.dumps(findings, indent=1).encode()
        part = self.root / "findings.part"
        part.write_bytes(raw)
        os.replace(part, self.root / "findings.json")
        self._write("looked", sha256=hashlib.sha256(raw).hexdigest())
        return findings

    def findings(self):
        """The last list, only if it is the one that was signed."""
        last = next((e for e in reversed(self.history()) if e["what"] == "looked"), None)
        if last is None:
            raise ActionError("I have not looked yet. Say “look for new models”.")
        path = self.root / "findings.json"
        raw = path.read_bytes() if path.is_file() else b""
        if hashlib.sha256(raw).hexdigest() != last["sha256"]:
            raise ActionError("The saved list of models was changed since the search. Say “look for new models” to make a new one.")
        return json.loads(raw)

    def status(self):
        """For the page: what is wanted, found, tried and in use. It only reads; every step still goes through plan()."""
        why = self.no_door() or ("Troll OS is set to offline, so I cannot look for models or download one." if self.offline() else "")
        out = {"can_look": not why, "problem": why, "at": None, "note": "", "needs": [], "candidates": [], "in_use": [],
               "trial": None, "can_keep": False, "can_remove": None}
        found, served = None, set()
        try:
            chain, (kept, latest) = self.history(), self._kept()
            served = self._served(kept)
            out["in_use"] = [{k: stack[-1][k] for k in ("title", "repo", "licence")} | {
                "id": need,
                "size": screen.size(stack[-1]["bytes"]), "connected": need in served,
                "use": "Connected: this ability uses it." if need in served else
                       self.unusable(need) or "Kept, but not connected: its ability does not use it yet."}
                             for need, stack in kept.items()]
            out["can_remove"] = kept[latest[-1]][-1]["repo"] if latest else None
            if last := next((e for e in reversed(chain) if e["what"] == "trial"), None):
                out["trial"] = {k: last[k] for k in ("title", "repo", "passed", "why")}
            out["can_keep"] = self._waiting() is not None
            if any(e["what"] == "looked" for e in chain):
                found = self.findings()
        except ActionError as exc:
            out["problem"] = str(exc)
        if found:
            out.update(at=found["at"], note=found["note"])
            wanted = {n["id"]: n for n in found["needs"]}
            out["candidates"] = [{
                "number": number, "need": wanted[c["need"]]["title"], "repo": c["repo"], "revision": c["revision"],
                "size": screen.size(c["bytes"]), "licence": c["licence"], "adds": c["adds"], "claims": c["claims"],
                "based_on": c["based_on"], "obstacle": self.obstacle(wanted[c["need"]], c),
            } for number, c in enumerate(found["candidates"], 1)]
        # Numbered candidates belong to the last approved search only. Still show all current gaps.
        listed = {n["id"] for n in found["needs"]} if found else set()
        wanted = [{"id": n.id, "title": n.title} for n in needs.every()]
        for need in wanted:
            if need["id"] in served:
                continue   # no longer a gap
            why = [r["why"] for r in found["rejected"] if r["need"] == need["id"]] if found else []
            out["needs"].append({"id": need["id"], "title": need["title"], "rejected": len(why), "why": max(set(why), key=why.count) if why else "",
                                 "found": sum(c["need"] == need["id"] for c in found["candidates"]) if need["id"] in listed and found else None})
        return out

    def stage(self):
        """Watch, Suggest, Try or Keep, from the signed history. None before the first search or when it cannot be trusted."""
        try:
            if self._using():
                return "Keep"
            if self._waiting():
                return "Try"
            if any(e["what"] == "looked" for e in self.history()):
                return "Suggest" if self.findings()["candidates"] else "Watch"
        except ActionError:
            pass
        return None

    def obstacle(self, need, candidate, *, attached=False):
        """Why this model cannot be tried here, known before asking for a yes."""
        if candidate["library"]:
            return f"It needs a library that is not installed: {candidate['library']}. I did not download it."
        if not attached and (why := checks.why_not(need["check"], self.root / "samples" / need["id"])):
            return why + " I did not download it."
        if need["check"] == "chat" and self.models is None:
            return "The local model service is not on this device. I did not download it."
        try:
            door.check_disk(self.root, candidate["bytes"] * (2 if self.service else 1))   # the service's copy and ours
        except door.Refused as exc:
            return str(exc)
        return ""

    # ---- what the owner may say
    def plan(self, text):
        """None when this is not about models, {"say": …} for an answer, or {"params": …} that needs an approval."""
        found = heard(text)
        if found is None:
            return None
        try:
            return getattr(self, "_plan_" + found[0])(found[1])
        except ActionError as exc:
            return {"say": str(exc)}

    def _params(self, do, label, **more):
        return {"params": {"do": do, "at": str(self.root), "label": label, **more}}

    def _plan_look(self, topic):
        if topic:
            need = needs.specialist(topic)
            if not need or need.id not in connected.CONNECTED:
                return None
            if not self.unusable(need.id):
                return {"say": f"{need.title} already has a working model. No search was made."}
        if self.no_door():
            return {"say": NO_DOOR}
        return self._params("look", door.LOOK, **({"target": need.id} if topic else {}))

    def _plan_found(self, _):
        using = self._using()
        return {"say": brief(self.findings(), using, self._served(using))}

    def _plan_why(self, name):
        found, name = self.findings(), name.casefold().strip()
        titles = {n["id"]: n["title"] for n in found["needs"]}
        lines = [f"{e['repo']} was tried and did not pass: {e['why']}" for e in self.history()
                 if e["what"] == "trial" and not e["passed"] and name in e["repo"].casefold()]
        lines += [f"{r['repo']} (for {titles[r['need']]}): {r['why']}" for r in found["rejected"] if name in r["repo"].casefold()]
        if lines:
            return {"say": "\n".join(lines[:5]) + (f"\nAnd {len(lines) - 5} more with that name." if len(lines) > 5 else "")}
        if any(name in c["repo"].casefold() for c in found["candidates"]):
            return {"say": "I did not reject it. It is on the list you can choose from."}
        return {"say": "I did not come across a model with that name in the last search."}

    def plan_with_files(self, text, raw):
        match = re.fullmatch(r"(.+?)\s+with my examples[.!?]*", text.strip(), re.I)
        command = heard(match[1]) if match else None
        if not command or command[0] != "try":
            return None
        if not raw:
            raise ActionError("Select cases.json and your examples for this trial.")
        return self._plan_try(command[1], raw)

    def _plan_try(self, number, raw=None):
        found = self.findings()
        number = _number(number)
        if not 1 <= number <= len(found["candidates"]):
            return {"say": f"The list has {len(found['candidates'])} models. Choose a number from it."}
        c = found["candidates"][number - 1]
        need = next(n for n in found["needs"] if n["id"] == c["need"])
        from .selected_examples import selected
        files = selected(need["check"], raw) if raw is not None else None
        if why := self.obstacle(need, c, attached=True) if files else self.obstacle(need, c):
            return {"say": f"{c['repo']}: {why}"}
        waiting = self._waiting()
        return self._params("try", (
            f"Download {c['repo']} ({screen.size(c['bytes'])}, licence "
            f"{c['licence']}) into quarantine, check every file, and test it offline for “{need['title']}”. It is not put to use."
            + (f" Test on {len(files)-1} selected examples locally. No examples are sent." if files else "")
            + (" Troll OS asks for your password before it downloads." if self.service else "")
            + (f" This deletes {waiting['repo']}, which you tried and did not keep." if waiting else "")
            + door.DETAILS + door.exactly(c["repo"], c["revision"], c["files"])),
            number=number, need=c["need"], waiting=self._digest(waiting) if waiting else "none", yes=door.yes_for(c["repo"], c["revision"], c["files"]), **({"samples": files} if files else {}))

    def _plan_keep(self, _):
        entry = self._waiting()
        if entry is None:
            return {"say": "No model has passed a trial and is waiting for you to keep it."}
        old = self._using().get(entry["need"])
        return self._params("keep", f"Keep {entry['repo']} at revision {entry['revision']} for “{entry['title']}”."
                            + (f" {old['repo']} stays on this device so you can go back." if old else ""), trial=self._digest(entry))

    def _shared(self, kept, entry):
        """An exact download may serve several trials, including a previous choice."""
        if entry["check"] == "chat":
            return any(other is not entry and other["check"] == "chat"
                       and self._chat_id(other) == self._chat_id(entry)
                       for stack in kept.values() for other in stack)
        place = self._place("models", entry)
        return any(other is not entry and self._place("models", other) == place
                   for stack in kept.values() for other in stack)

    def _plan_remove(self, _):
        kept, latest = self._kept()
        left = self._left()
        again = "".join(f" Delete the files of {e['repo']}, which you removed before. They are still here." for e in left.values())
        if not latest:
            if left:
                return self._params("remove", again.strip(), entry="none", left=sorted(left))
            return {"say": "No model from the scout is in use, so there is nothing to remove."}
        stack = kept[latest[-1]]
        back = f"{stack[-2]['repo']} comes back into use." if len(stack) > 1 else "That ability goes back to having no model."
        files = "keep the shared files" if self._shared(kept, stack[-1]) else "delete its files"
        return self._params("remove", f"Remove {stack[-1]['repo']} from “{stack[-1]['title']}” and {files}. {back}{again}",
                            entry=self._digest(stack[-1]), left=sorted(left))

    # ---- what an approval runs
    def run(self, params, out, stop):
        if not self.lock.acquire(blocking=False):
            raise ActionError("The scout is already busy. Try again when it is done.")
        try:
            text = getattr(self, "_do_" + params["do"])(params, stop)
        finally:
            self.lock.release()
        # The window shows only this name when the job is done, so it says how the test ended.
        ended = {"try": "-passed" if "\nPASS. " in text else "-did-not-pass",
                 "remove": "-files-still-here" if STILL_HERE in text else ""}.get(params["do"], "")
        path = Path(out) / f"model-scout-{params['do']}{ended}.md"
        path.write_text(text + "\n", encoding="utf-8")
        return path

    def _do_look(self, params, stop):
        self.root.mkdir(parents=True, exist_ok=True)
        return report(self.look(stop, target=params.get("target")), self._using())

    def _do_try(self, params, stop):
        found = self.findings()
        # One repository can be proposed for several abilities. Bind both the
        # approved slot and the trial, as well as the exact downloadable bytes.
        number = params["number"]
        c = found["candidates"][number - 1] if 1 <= number <= len(found["candidates"]) else None
        if (c is None or c["need"] != params.get("need")
                or door.yes_for(c["repo"], c["revision"], c["files"]) != params["yes"]):
            raise ActionError("The list changed after you said yes, so nothing was downloaded. Look at it again and choose.")
        # Another trial may have passed since that yes, or the one it named may be kept by now.
        if params.get("waiting") != self._waiting_mark():
            raise ActionError("Another trial ended or was kept after you said yes, so nothing was downloaded or deleted. Ask me to try the model again and look at the new question.")
        need = next(n for n in found["needs"] if n["id"] == c["need"])
        from .selected_examples import temporary_samples
        with temporary_samples(self.root, need["check"], params.get("samples"), stop) as samples:
            return self._try_candidate(need, c, params, stop, samples)

    def _try_candidate(self, need, c, params, stop, samples):
        if why := self.obstacle(need, c, attached=True) if samples else self.obstacle(need, c):
            raise ActionError(why)
        if stop():
            raise InterruptedError
        facts = {k: c[k] for k in ("need", "repo", "revision", "licence", "files", "bytes")} | {
            "title": need["title"], "check": need["check"]}
        shutil.rmtree(self.root / "quarantine", ignore_errors=True)
        place = self._place("quarantine", c)
        place.parent.mkdir(parents=True)
        self._write("fetching", **facts, yes=params["yes"])
        verdict = {"passed": False}
        try:
            reply = self._ask("fetch", [dict(repo=c["repo"], revision=c["revision"], files=c["files"], yes=params["yes"],
                                             target=str(place))], stop)
            result = reply["results"][0] if reply["ok"] else reply
            if not result["ok"]:
                raise ActionError(result["error"])
            verdict = self.trial(facts, place, stop, samples=samples) if samples else self.trial(facts, place, stop)
            self._write("trial", **facts, **verdict)
        finally:
            if not verdict["passed"]:
                shutil.rmtree(self.root / "quarantine", ignore_errors=True)
                if need["check"] == "chat" and not self._has(facts):   # one that was already kept stays
                    try:
                        self._settle("drop", facts)
                    except ActionError:
                        pass   # it never arrived, or the next trial clears it away; it is not used for answers
        return trial_report(facts, verdict)

    def _answers(self, entry, place, cases, scratch, stop):
        """Run one model on the cases in the sealed process. Its files are hashed again right before."""
        if not intact(place, entry["files"]):
            return {"ok": False, "error": "The model's files do not match their published hashes, so it was not opened."}
        (scratch / "result.json").unlink(missing_ok=True)
        (scratch / "job.json").write_text(json.dumps({"check": entry["check"], "model": str(place),
                                                      "cases": [checks.asked(c) for c in cases]}), encoding="utf-8")
        try:
            _child("scaffold.scout.runner", scratch, TRIAL_SECONDS, stop=stop, mib=TRIAL_MIB, offline=True)
            return json.loads((scratch / "result.json").read_text(encoding="utf-8"))
        except InterruptedError:
            raise
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"It was not done after {TRIAL_SECONDS // 60} minutes."}
        except (OSError, ValueError):
            return {"ok": False, "error": "It ran out of memory or crashed."}

    def trial(self, entry, place, stop=lambda: False, *, samples=None):
        """The row's own check, then the same cases on the model in use today when there is one."""
        from scaffold.learning.trial_comparator import compare_against_null_arm

        if entry["check"] == "chat":
            try:
                runs = self.models.trial(self._chat_id(entry), stop)
            except (OSError, ValueError) as exc:
                return {"passed": False, "why": str(exc) or "The model service stopped.", "runs": [], "against": None}
            return {"passed": checks.passes(runs), "runs": runs, "against": None,
                    "why": f"It got {sum(r['passed'] for r in runs)} of {len(runs)} short questions right."}
        scratch = self.root / "trial"
        shutil.rmtree(scratch, ignore_errors=True)
        scratch.mkdir(parents=True)
        try:
            cases = checks.cases_for(entry["check"], samples or self.root / "samples" / entry["need"], scratch)
            said = self._answers(entry, place, cases, scratch, stop)
            if not said["ok"]:
                return {"passed": False, "why": said["error"], "runs": [], "against": None}
            runs = checks.marked(entry["check"], cases, said["answers"])
            verdict = {"passed": checks.passes(runs), "runs": runs, "against": None,
                       "why": f"It got {sum(r['passed'] for r in runs)} of {len(runs)} test cases right."}
            if missed := [r["case_id"] for r in runs if r["must"] and not r["passed"]]:
                verdict["why"] += " It missed cases it had to get right: " + ", ".join(missed) + "."
            old = self._using().get(entry["need"])
            if verdict["passed"] and old and old["check"] == entry["check"]:
                before = self._answers(old, self._place("models", old), cases, scratch, stop)
                old_runs = checks.marked(old["check"], cases, before.get("answers", []))
                compared = compare_against_null_arm(runs, old_runs)
                verdict["against"] = {"repo": old["repo"], "right": sum(r["passed"] for r in old_runs)}
                if not compared["promote_allowed"]:
                    verdict.update(passed=False, why=verdict["why"] + f" But {old['repo']}, in use today, does better on: "
                                   + ", ".join(compared["regressions"]) + ".")
            return verdict
        finally:
            shutil.rmtree(scratch, ignore_errors=True)

    def _do_keep(self, params, stop):
        entry = self._waiting()
        if entry is None or self._digest(entry) != params["trial"]:
            raise ActionError("That trial is no longer the latest one, so nothing was changed.")
        place, home = self._place("quarantine", entry), self._place("models", entry)
        if entry["check"] == "chat":
            self._settle("kept", entry)
        else:
            if not intact(place, entry["files"]):
                raise ActionError("The tried model's files are missing or changed, so it was not kept. Try it again.")
            home.parent.mkdir(parents=True, exist_ok=True)
            if intact(home, entry["files"]):   # the same files: one that is in use is left alone
                shutil.rmtree(place, ignore_errors=True)
            else:
                shutil.rmtree(home, ignore_errors=True)
                os.replace(place, home)
        self._write("adopted", **{k: entry[k] for k in ("need", "title", "check", "repo", "revision", "licence", "files", "bytes")},
                    trial=params["trial"])
        use = (f"It is connected: “{entry['title']}” uses it from now on." if entry["need"] in connected.CONNECTED else
               "I can answer with it from now on. When you have several, I use the biggest one that fits the graphics card." if entry["check"] == "chat" else
               "The ability's own button does not use it yet. Connecting it is a separate job, so the ability list still says NOT READY.")
        return (f"# Kept\n\n{entry['repo']} is now the chosen model for “{entry['title']}”.\n\n{use}\n\n"
                "Say “remove that model” to go back.")

    def _do_remove(self, params, stop):
        kept, latest = self._kept()
        entry = kept[latest[-1]][-1] if latest else None
        if (self._digest(entry) if entry else "none") != params["entry"] or sorted(self._left()) != params.get("left"):
            raise ActionError("The model in use changed after you said yes, so nothing was removed.")
        lines = []
        if entry:
            older = kept[entry["need"]][:-1]
            shared = self._shared(kept, entry)   # another approved trial or rollback can still depend on these files
            # Out of use comes first. Whatever happens to the files after that, they stay on the list until they are really gone.
            self._write("removed", **{k: entry[k] for k in ("need", "title", "check", "repo", "revision", "files")}, files_left=not shared)
            lines = [f"{entry['repo']} is no longer used for {entry['title']}." + (" Shared files were kept." if shared else ""),
                     f"{older[-1]['repo']} is back in use." if older else f"“{entry['title']}” has no model again."]
        for digest, e in self._left().items():
            if gone := self._delete(e):
                self._write("cleared", entry=digest)
            lines.append(f"The files of {e['repo']} were removed." if gone else f"The files of {e['repo']} {STILL_HERE}. Say “remove that model” to try again.")
        return "# Removed\n\n" + "\n\n".join(lines)


def run(params, out, stop):
    """Called by the approved job. The plan names the place; the desk there does the work."""
    if (desk := _DESKS.get(params["at"])) is None:
        raise ActionError("The scout is not running here.")
    return desk.run(params, out, stop)


def brief(found, using=(), served=()):
    """The short list for the chat. The saved report has the full cards."""
    lines = [f"From the search on {found['at'][:10]}. Finding a model does not mean it works."]
    for need in found["needs"]:
        mine = [f"{n}. {c['repo']}, {screen.size(c['bytes'])}, {c['licence']}" + (f", needs {c['library']}" if c["library"] else "")
                for n, c in enumerate(found["candidates"], 1) if c["need"] == need["id"]]
        kept = f" In use: {using[need['id']]['repo']}." if need["id"] in using else ""
        if need["id"] in served:   # not a gap any more, but its numbers still work
            lines.append(f"{need['title']}: connected.{kept}" + (" Also found: " + "; ".join(mine) + "." if mine else ""))
            continue
        lines.append(f"{need['title']}: " + ("; ".join(mine) or "nothing acceptable") + "." + kept)
    return "\n".join(lines + ["Say “try number” and a number to choose one."])


def report(found, using=()):
    lines = [f"# Models found on {found['at'][:10]}", "",
             "No model was downloaded or run. Say “try number 2” to choose that one.", ""]
    if found["note"]:
        lines += [f"The search is not complete: {found['note']}", ""]
    number = 0
    for need in found["needs"]:
        lines += [f"## {need['title']}", ""]
        if need["id"] in using:
            lines += [f"In use: {using[need['id']]['repo']}.", ""]
        mine = [c for c in found["candidates"] if c["need"] == need["id"]]
        for c in mine:
            number += 1
            lines += [screen.card(c, number), ""]
        why = [r["why"] for r in found["rejected"] if r["need"] == need["id"]]
        if not mine:
            lines += [f"Nothing acceptable. {len(why)} looked at. Most common reason: {max(set(why), key=why.count)}" if why
                      else "Nothing was found.", ""]
        elif need["check"] not in checks.BUILT:
            lines += ["Trial: not built yet for this kind of model.", ""]
        elif need["check"] in checks.OWNER_SAMPLES:
            lines += [f"Trial: needs your own examples ({checks.OWNER_SAMPLES[need['check']]}).", ""]
    return "\n".join(lines).rstrip()


def trial_report(entry, verdict):
    lines = [f"# Trial: {entry['repo']}", "", f"For “{entry['title']}”. Revision {entry['revision']}.", "",
             ("PASS. " if verdict["passed"] else "FAIL. ") + verdict["why"], ""]
    lines += [f"- {r['case_id']}: {'right' if r['passed'] else 'wrong'}, {r['latency_s']:.2f} s" for r in verdict["runs"]]
    if a := verdict["against"]:
        lines += ["", f"{a['repo']}, in use today, got {a['right']} right."]
    lines += ["", "It is not in use. Say “keep it” to use it." if verdict["passed"] else "It was not put to use, and its files are deleted.",
              "This is a small test. It shows how the model did on these examples, not that it is always right."]
    return "\n".join(lines)
