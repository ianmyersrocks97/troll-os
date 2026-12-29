"""The internet door: the only part of the Model Scout that can use the network. It runs as its own process.

    python -m scaffold.scout.door <folder>     reads request.json, writes reply.json, appends to requests.jsonl

The AI core never opens a connection for this. It leaves a request in the folder and reads the reply. Where the core
has no network (Troll OS), door_service.py runs this same command under its own account, and call() below asks it.

The door trusts nobody, including the core. It builds every address itself, from:
  search   words found in the live catalog (needs.allowed_searches), or it refuses
  detail   a repository named in a search reply it saved, at the exact revision named there
  file     a file, size and hash from a detail reply it saved, with a yes for that exact set
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P2"
ROUTE = "scout.model_metadata"

API_HOSTS = frozenset({"huggingface.co"})
# Model files are handed over to these storage hosts, as listed on huggingface.co/docs/hub/en/models-downloading
# (read 27 Dec 2026). A new one is refused until it is added here.
FILE_HOSTS = API_HOSTS | {"us.aws.cdn.hf.co", "us.gcp.cdn.hf.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co"}
MAX_REQUESTS, MAX_REPLY, SECONDS, RUN_SECONDS, FILE_SECONDS = 60, 4 << 20, 20, 600, 3 * 3600
RESULTS = 25
FRESH = 24 * 3600
GB = 1 << 30
MAX_DOWNLOAD, MAX_SMALL = 16 * GB, 64 << 20   # nothing larger fits the graphics card this is made for
MODEL_FILE = re.compile(r".+\.(?:gguf|safetensors|onnx|onnx_data(?:_\d+)?|onnx\.data)")
LOOK = "Look for new models on huggingface.co. Only words from the ability list are sent. No model is downloaded."
_FIELDS = ("sha", "gated", "private", "disabled", "cardData", "siblings", "tags", "pipeline_tag", "library_name",
           "downloads", "lastModified")
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
REVISION = re.compile(r"[0-9a-f]{40}")
FILE = re.compile(r"(?:[A-Za-z0-9_][A-Za-z0-9._-]{0,120}/){0,4}[A-Za-z0-9_][A-Za-z0-9._-]{0,120}")


class Refused(PermissionError):
    """The door will not send this. The text is safe to show."""


class NoNetwork(RuntimeError):
    """Nothing could be reached. The text is safe to show."""


def checked(url, hosts):
    """https, a listed host by exact name, the ordinary port, nothing hidden in the address."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise Refused("The door refused a malformed address.") from None
    if parts.scheme != "https" or parts.hostname not in hosts or port not in (None, 443) or parts.username or parts.password:
        raise Refused(f"The door refused an address outside its fixed list: {str(parts.hostname)[:80]}.")
    return url


def disk_floor(folder):
    """Space that must stay free: 20 GB, or the owner's 50 GB rule on C: (D23). A small Troll OS drive keeps a tenth."""
    if os.name == "nt":
        return (50 if Path(folder).resolve().drive.upper() == "C:" else 20) * GB
    return min(20 * GB, max(2 * GB, shutil.disk_usage(folder).total // 10))


def check_disk(folder, more):
    free, floor = shutil.disk_usage(folder).free, disk_floor(folder)
    if free - more < floor:
        raise Refused(f"Not enough free space. This needs {more / GB:.2f} GB and must leave {floor / GB:.0f} GB free; "
                      f"the drive has {free / GB:.1f} GB. Nothing was downloaded.")


def yes_for(repo, revision, files):
    """What the owner agreed to: one model, one revision, these exact files and sizes."""
    exact = [repo, revision, sorted([f["name"], f["bytes"], f["hash"]] for f in files)]
    return hashlib.sha256(json.dumps(exact, separators=(",", ":")).encode()).hexdigest()


DETAILS = " Details: "   # plain words first; the long numbers that name one download come last, and the window gives them a line


def exactly(repo, revision, files):
    """The words that name one download on the approval card. The download service looks for them in what the owner
    approved, so they hold everything: model, revision, size, the weights' SHA-256, and a code over the whole file list."""
    weights = ", ".join(f["hash"].partition(":")[2] for f in files if f["hash"].startswith("sha256:"))
    return (f"{repo} at revision {revision}, exactly {sum(f['bytes'] for f in files):,} bytes, SHA-256 {weights}, "
            f"file list {yes_for(repo, revision, files)[:24]}")


def new_hash(kind, size):
    """sha256 for large files. Small text files only publish their git blob id."""
    if kind == "sha256":
        return hashlib.sha256()
    if kind == "git-sha1":
        return hashlib.sha1(b"blob %d\0" % size, usedforsecurity=False)
    raise Refused("That file has no published hash, so it cannot be checked.")


class Door:
    def __init__(self, folder, *, handlers=(), words=None, budget=MAX_REQUESTS):
        self.folder = Path(folder)
        self.saved = self.folder / "replies"
        self.saved.mkdir(parents=True, exist_ok=True)
        self.handlers, self.words = handlers, words
        self.left = min(budget, MAX_REQUESTS)
        self.until = time.monotonic() + RUN_SECONDS

    # ---- one request
    def _log(self, url, started, **outcome):
        parts = urlsplit(url)
        # A signed storage address carries a key in its query. Only our own addresses are logged in full.
        line = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "host": parts.hostname, "path": parts.path,
                "query": parts.query if parts.hostname in API_HOSTS else "", "ms": round((time.monotonic() - started) * 1000),
                **outcome}
        with (self.folder / "requests.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(line) + "\n")

    def _open(self, url, hosts, seconds):
        from scaffold.harmonia.egress import check_egress
        check_egress(ROUTE, "P2", is_local=False)   # the Offline switch stops everything here
        door = self

        class SameHosts(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                door._spend()
                door._log(req.full_url, time.monotonic(), status=code, bytes=0)
                return super().redirect_request(req, fp, code, msg, headers, checked(newurl, hosts))

        self._spend()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), SameHosts(),
                                             *(self.handlers or [urllib.request.HTTPSHandler(context=ssl.create_default_context())]))
        opener.addheaders = [("User-Agent", "model-scout"), ("Accept-Encoding", "identity")]
        return opener.open(checked(url, hosts), timeout=seconds)

    def _spend(self):
        if self.left <= 0:
            raise Refused(f"The limit of {MAX_REQUESTS} requests for one search was reached.")
        if time.monotonic() > self.until:
            raise Refused("The time limit for this search was reached.")
        self.left -= 1

    def _get(self, url):
        started, status, size = time.monotonic(), None, 0
        try:
            with self._open(url, API_HOSTS, SECONDS) as reply:
                status, body = reply.status, reply.read(MAX_REPLY + 1)
                size = len(body)
            if size > MAX_REPLY:
                raise Refused("A reply was larger than allowed, so it was dropped.")
            return json.loads(body.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            status = exc.code
            if exc.code == 429 or exc.code >= 500:
                raise NoNetwork("The model site is too busy right now. Try again later.") from None
            raise Refused(f"The model site refused that lookup (error {exc.code}).") from None
        except (urllib.error.URLError, http.client.HTTPException, OSError, UnicodeDecodeError, ValueError) as exc:
            if isinstance(exc, (Refused, PermissionError)):
                status = status or "refused"
                raise
            raise NoNetwork("There is no internet connection to the model site from here, so I could not look. "
                            "Everything else keeps working.") from None
        finally:
            self._log(url, started, status=status, bytes=size)

    def _saved(self, url):
        return self.saved / (hashlib.sha256(url.encode()).hexdigest()[:32] + ".json")

    def _cached(self, url):
        path = self._saved(url)
        if path.is_file() and time.time() - path.stat().st_mtime < FRESH:
            return json.loads(path.read_text(encoding="utf-8"))["reply"]
        reply = self._get(url)
        path.write_text(json.dumps({"url": url, "reply": reply}), encoding="utf-8")
        return reply

    def _known(self, kind):
        for path in self.saved.glob("*.json"):
            saved = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(saved["reply"], list) == (kind == "search"):
                yield saved["reply"]

    # ---- the three things it can do
    def search(self, words, task, onnx):
        if self.words is None:
            from scaffold.scout.needs import allowed_searches
            self.words = allowed_searches()   # worked out here, never taken from the request
        if (words, task, onnx) not in self.words:
            raise Refused("The door only sends search words from the catalog. These are not among them.")
        query = [("search", words)] * bool(words) + [("pipeline_tag", task)] * bool(task) + [("filter", "onnx")] * bool(onnx)
        query += [("sort", "downloads"), ("direction", "-1"), ("limit", RESULTS)] + [("expand[]", f) for f in _FIELDS]
        found = self._cached("https://huggingface.co/api/models?" + urlencode(query))
        if not isinstance(found, list):
            raise NoNetwork("The model site sent an unexpected reply.")
        return found

    def detail(self, repo, revision):
        self._names(repo, revision)
        if not any(isinstance(m, dict) and m.get("id") == repo and m.get("sha") == revision
                   for reply in self._known("search") for m in reply):
            raise Refused("The door only looks up models from its own search results.")
        found = self._cached(f"https://huggingface.co/api/models/{repo}/revision/{revision}?blobs=true")
        if not isinstance(found, dict):
            raise NoNetwork("The model site sent an unexpected reply.")
        return found

    @staticmethod
    def _names(repo, revision):
        if not (isinstance(repo, str) and REPO.fullmatch(repo) and isinstance(revision, str) and REVISION.fullmatch(revision)):
            raise Refused("The door needs an exact model name and revision.")

    def fetch(self, repo, revision, files, yes, target):
        """Every file or nothing. A file that fails its hash is deleted at once."""
        from scaffold.scout.screen import published_files
        self._names(repo, revision)
        if yes != yes_for(repo, revision, files):
            raise Refused("There is no yes for this exact model, revision and size. Nothing was downloaded.")
        known = next((d for d in self._known("detail") if d.get("id") == repo and d.get("sha") == revision), None)
        published = published_files(known or {})
        for f in files:
            if not FILE.fullmatch(f["name"]) or published.get(f["name"]) != f:
                raise Refused("A requested file does not match what the model site published. Nothing was downloaded.")
        from scaffold.scout.screen import SMALL
        models = [f for f in files if MODEL_FILE.fullmatch(f["name"]) and f["hash"].startswith("sha256:")]
        if not models or any(f not in models and (f["name"].rpartition("/")[2] not in SMALL or f["bytes"] > MAX_SMALL)
                             for f in files):
            raise Refused("Only GGUF, safetensors and ONNX models with a published SHA-256 may be downloaded, "
                          "with their small settings files. Nothing was downloaded.")
        total = sum(f["bytes"] for f in files)
        if total > MAX_DOWNLOAD:
            raise Refused(f"That is more than the {MAX_DOWNLOAD // GB} GB a download may be. Nothing was downloaded.")
        target = Path(target)
        target.mkdir(parents=True)
        self.until = time.monotonic() + FILE_SECONDS
        self.left = 4 * len(files)
        try:
            for f in files:
                check_disk(target, total)
                self._file(repo, revision, f, target)
                total -= f["bytes"]
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)
            raise
        return {"folder": str(target)}

    def _file(self, repo, revision, f, target):
        url = f"https://huggingface.co/{repo}/resolve/{revision}/{quote(f['name'])}"
        path = target / f["name"]
        path.parent.mkdir(parents=True, exist_ok=True)
        kind, _, wanted = f["hash"].partition(":")
        digest, size, started, status = new_hash(kind, f["bytes"]), 0, time.monotonic(), None
        try:
            with self._open(url, FILE_HOSTS, 60) as reply, path.open("xb") as out:
                status = reply.status
                while chunk := reply.read(1 << 20):
                    size += len(chunk)
                    if size > f["bytes"]:
                        raise Refused("A file was larger than promised. The download was deleted.")
                    if time.monotonic() > self.until:
                        raise Refused("The download took too long and was deleted.")
                    check_disk(target, len(chunk))
                    digest.update(chunk)
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())   # a power cut later must not leave a file that only looks complete
        except urllib.error.HTTPError as exc:
            status = exc.code
            raise NoNetwork(f"The model site answered with error {exc.code}. Nothing was kept.") from None
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError):
            raise NoNetwork("The connection was lost. Nothing was kept.") from None
        finally:
            self._log(url, started, status=status, bytes=size)
        if size != f["bytes"] or digest.hexdigest() != wanted:
            raise Refused("A downloaded file did not match its published hash. The download was deleted.")


def serve(folder, **options):
    """One request file, one reply file. Every outcome is a reply; nothing private is in an error."""
    folder = Path(folder)
    try:
        wanted = json.loads((folder / "request.json").read_text(encoding="utf-8"))
        if wanted.get("asked") is not True:
            raise Refused("Nobody asked for a search, so nothing was sent.")
        door = Door(folder, budget=wanted.get("budget", MAX_REQUESTS), **options)
        action = {"search": door.search, "detail": door.detail, "fetch": door.fetch}[wanted["do"]]
        results = []
        for item in wanted["items"]:
            try:
                results.append({"ok": True, "value": action(**item)})
            except Refused as exc:
                results.append({"ok": False, "error": str(exc)})
        reply = {"ok": True, "results": results, "left": door.left}
    except (Refused, NoNetwork) as exc:
        reply = {"ok": False, "error": str(exc)}
    except PermissionError:
        reply = {"ok": False, "error": "Troll OS is set to offline, so nothing was sent."}
    except (KeyError, TypeError, ValueError, OSError):
        reply = {"ok": False, "error": "The door could not read that request. Nothing more was sent."}
    part = folder / "reply.part"
    part.write_text(json.dumps(reply), encoding="utf-8")
    os.replace(part, folder / "reply.json")
    return reply


def call(address, message, stop, seconds, take=lambda reply: None):
    """Ask the download service of Troll OS and wait for its one line. Closing the connection ends its work,
    so STOP and a crash of this side both do. take() runs while the service still holds the files."""
    with socket.socket(socket.AF_UNIX) as line:
        line.settimeout(10)
        line.connect(address)
        line.sendall(json.dumps(message).encode() + b"\n")
        line.settimeout(.2)
        raw, until = bytearray(), time.monotonic() + seconds
        while not raw.endswith(b"\n"):
            if stop():
                raise InterruptedError
            if time.monotonic() > until or len(raw) > MAX_REQUESTS * MAX_REPLY:
                raise TimeoutError
            try:
                part = line.recv(1 << 16)
            except TimeoutError:
                continue
            if not part:
                raise ConnectionError
            raw += part
        reply = json.loads(raw)
        take(reply)
        return reply


if __name__ == "__main__":
    sys.exit(0 if serve(sys.argv[1])["ok"] else 1)
