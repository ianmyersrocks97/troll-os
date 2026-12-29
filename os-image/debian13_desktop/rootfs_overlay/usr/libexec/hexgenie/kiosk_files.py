"""Native-only private files for Genie. No path, URL or action comes from the page.

The only picker root is the current profile's Downloads/HIVE directory. Production uses
a descriptor for every directory and no-follow opens. The path branch allows isolated
tests on Windows, where the Debian user home does not exist.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
import hmac
import io
import json
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import stat
import zipfile

from kiosk_contract import COORD_SOCK
from kiosk_host import UnixHTTPConnection
from kiosk_intent import IntentError, SessionChanged, _job_result


_HOME = Path("/var/lib/hexgenie")
_JOB = re.compile(r"genie-[0-9a-f]{32}")
_HEX = re.compile(r"[0-9a-f]{64}")
_NAME = re.compile(r"[\w\- ()@+,.'\[\]]{1,114}")
_LOCAL_NAME = re.compile(r"[\w\- ()@+,.'\[\]&#%!=;’–—]{1,220}")
# Keep the capture label through renaming. The coordinator, never the picker,
# checks consent. Match capture_policy.screen_input and the desk's inputNames.
_CAPTURE = re.compile(r"(?:screen[ _.-]*(?:shot|capture|grab)|window[ _.-]*capture)", re.I)
_PROFILE = re.compile(r"p_[0-9a-f]{12}")
_INVALID = "This result failed verification. Check the task before trying again."
_CHANGED = "This session changed. Reopen Trollie."
_PICK = "Choose up to 16 distinct, regular files totaling at most 32 MiB in your profile's Downloads folder."
_MAX_INPUT = 32 << 20
_MAX_OUTPUT = 32 << 20
# This is checked against intent_jobs.TYPES in the test suite. Do not load the
# Coordinator, execution graph or its model dependencies inside the GTK process.
_TYPES = {".glb": "model/gltf-binary", ".png": "image/png", ".mp4": "video/mp4",
          ".html": "text/html", ".wav": "audio/wav", ".pdf": "application/pdf",
          ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          ".txt": "text/plain", ".json": "application/json", ".md": "text/plain",
          ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
          ".zip": "application/zip", ".mp3": "audio/mpeg", ".ics": "text/calendar", ".csv": "text/csv",
          ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
          ".obj": "model/obj", ".stl": "model/stl"}


def _plain(name):
    return (isinstance(name, str) and _NAME.fullmatch(name) and not name.startswith((".", " "))
            and not name.endswith((".", " ")) and not PureWindowsPath(name).is_reserved()
            and len(name.encode("utf-8")) <= 220)


def _selectable(name):
    # Keep the real basename for the descriptor-relative open and the review.
    # Only the transport copy may have a generated name.
    return bool(_plain(name) or (isinstance(name, str) and _LOCAL_NAME.fullmatch(name)
            and not name.startswith((".", " ")) and not name.endswith((".", " "))
            and not PureWindowsPath(name).is_reserved() and len(name.encode("utf-8")) <= 255
            and re.fullmatch(r"\.[a-zA-Z0-9]{1,16}", Path(name).suffix)))


def _wire_names(names):
    reserved = {name.casefold() for name in names}
    if len(reserved) != len(names):
        raise IntentError(_PICK)
    serial = 0
    for name in names:
        if not _selectable(name):
            raise IntentError(_PICK)
        if _plain(name):
            yield name
            continue
        prefix = "screenshot" if _CAPTURE.search(name) else "selection"
        while True:
            serial += 1
            alias = f"{prefix}-{serial}{Path(name).suffix}"
            if alias.casefold() not in reserved:
                reserved.add(alias.casefold())
                yield alias
                break


def _owned(st):
    if os.name == "posix":
        return st.st_uid == os.geteuid() and not st.st_mode & 0o022
    return not getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def _fingerprint(st):
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or not _owned(st) or not 0 < st.st_size <= _MAX_INPUT:
        raise IntentError(_PICK)
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


@dataclass(frozen=True)
class Directory:
    path: Path
    fd: int | None

    def name(self, name):
        return name if self.fd is not None else self.path / name

    def info(self, name):
        return os.stat(self.name(name), dir_fd=self.fd, follow_symlinks=False)

    def open(self, name, flags):
        return os.open(self.name(name), flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0),
                       0o600, dir_fd=self.fd)

    def remove(self, name):
        os.unlink(self.name(name), dir_fd=self.fd)


@contextmanager
def _folder(profile):
    if not _PROFILE.fullmatch(profile) or not _HOME.is_absolute():
        raise IntentError(_PICK)
    directory = Directory(_HOME, None)
    try:
        for part in (None, "Downloads", "HIVE", profile):
            path = directory.path if part is None else directory.path / part
            if part is not None:
                try:
                    os.mkdir(directory.name(part), 0o700, dir_fd=directory.fd)
                except FileExistsError:
                    pass
            if os.name == "posix":
                new = os.open(path if part is None else part, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW,
                              dir_fd=directory.fd)
                if directory.fd is not None:
                    os.close(directory.fd)
                directory = Directory(path, new)
                st = os.fstat(new)
            else:
                directory = Directory(path, None)
                st = path.lstat()
            if (not stat.S_ISDIR(st.st_mode) or not _owned(st)
                    or os.name == "posix" and part in ("HIVE", profile) and st.st_mode & 0o077):
                raise IntentError(_PICK)
        yield directory
    except OSError:
        raise IntentError("Could not use this profile's Downloads folder safely.") from None
    finally:
        if directory.fd is not None:
            os.close(directory.fd)


@dataclass(frozen=True)
class Choice:
    name: str
    stamp: tuple
    project: bool = False


@dataclass(frozen=True)
class Selection:
    files: "NativeFiles" = field(repr=False)
    copies: tuple[tuple[str, bytes], ...] = field(repr=False)
    project: str = ""
    source_count: int = 0
    skipped: int = 0

    @property
    def summary(self):
        if self.project:
            return (f"{self.project} · {self.source_count:,} source file{'s' if self.source_count != 1 else ''} · "
                    f"{self.skipped:,} entries skipped. Local snapshot only. Reattach to refresh.")
        return ", ".join(name for name, _ in self.copies)

    def check(self, intent):
        if intent is not self.files.intent:
            raise SessionChanged(_CHANGED)
        self.files.check()

    def contents(self, intent):
        self.check(intent)
        names = _wire_names([name for name, _ in self.copies])
        return [{"name": name, "b64": base64.b64encode(data).decode("ascii")}
                for name, (_, data) in zip(names, self.copies, strict=True)]


_PROJECT_CHANGED = "The project changed or could not be opened safely. Go back and select it again."
_PROJECT_LIMIT = ("Choose a smaller source folder. Limit 1,000 files, 512 KiB per file, "
                  "8 MiB including the archive, and 20,000 directory entries.")


def _dir_stamp(st):
    if not stat.S_ISDIR(st.st_mode) or not _owned(st):
        raise IntentError(_PROJECT_CHANGED)
    return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns


@contextmanager
def _child(parent, name, stamp):
    """Traverse one previously checked leaf without following a swapped link."""
    fd = parent.open(name, os.O_RDONLY | os.O_DIRECTORY) if parent.fd is not None else None
    try:
        parent_info = os.fstat(fd) if fd is not None else parent.info(name)
        if _dir_stamp(parent_info) != stamp:
            raise IntentError(_PROJECT_CHANGED)
        yield Directory(parent.path / name, fd)
        if _dir_stamp(parent.info(name)) != stamp:
            raise IntentError(_PROJECT_CHANGED)
    finally:
        if fd is not None:
            os.close(fd)


def _source_snapshot(files, project):
    """Build a bounded, deterministic copy. Never follow links, run code or write a ZIP on disk."""
    from scaffold import code_scope as scope

    output = io.BytesIO()
    paths = set()
    remaining, skipped = 20_000, 0
    manifests = []
    pending = 0

    def write(path, data):
        if path.casefold() in paths:
            raise IntentError("Choose a project with distinct source names, ignoring uppercase and lowercase.")
        paths.add(path.casefold())
        member = zipfile.ZipInfo(path)
        member.create_system = 3
        member.external_attr = 0o100600 << 16
        archive.writestr(member, data)

    def collect(folder, prefix):
        nonlocal remaining, skipped, pending
        names = []
        with os.scandir(folder.fd if folder.fd is not None else folder.path) as entries:
            for entry in entries:
                remaining -= 1
                if remaining < 0:
                    raise IntentError(_PROJECT_LIMIT)
                if remaining % 512 == 0:
                    files.check()
                names.append(entry.name)
        for name in sorted(names):
            path = prefix + name
            if not scope.allowed_path(path, directory=True):
                skipped += 1
                continue
            st = folder.info(name)
            if stat.S_ISDIR(st.st_mode) and _owned(st):
                with _child(folder, name, _dir_stamp(st)) as child:
                    collect(child, path + "/")
                continue
            if (not scope.allowed_path(path, technology=True) or not stat.S_ISREG(st.st_mode) or not _owned(st)
                    or st.st_nlink != 1 or not st.st_size):
                skipped += 1
                continue
            manifest = not scope.allowed_path(path)
            if manifest and (st.st_size > scope.MAX_FILE or pending + st.st_size > scope.MAX_BYTES
                             or len(manifests) >= scope.MAX_FILES):
                skipped += 1
                continue
            if not manifest and (st.st_size > scope.MAX_FILE or output.tell() + st.st_size > scope.MAX_BYTES):
                raise IntentError(_PROJECT_LIMIT)
            stamp = _fingerprint(st)
            flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
            with os.fdopen(folder.open(name, flags), "rb") as src:
                if _fingerprint(os.fstat(src.fileno())) != stamp:
                    raise IntentError(_PROJECT_CHANGED)
                data = src.read(st.st_size + 1)
                if len(data) != st.st_size or _fingerprint(os.fstat(src.fileno())) != stamp:
                    raise IntentError(_PROJECT_CHANGED)
            if not scope.safe_source(data):
                skipped += 1
                continue
            if manifest:
                manifests.append((path, data))
                pending += len(data)
            else:
                if len(paths) >= scope.MAX_FILES:
                    raise IntentError(_PROJECT_LIMIT)
                write(path, data)

    with zipfile.ZipFile(output, "w") as archive:
        collect(project, "")
        # Source always takes priority. Budget central directory headers and the ZIP trailer.
        size = output.tell() + 22 + sum(46 + len(m.filename.encode()) for m in archive.filelist)
        for path, data in manifests:
            cost = len(data) + 76 + 2 * len(path.encode())
            if len(paths) >= scope.MAX_FILES or size + cost > scope.MAX_BYTES:
                skipped += 1
                continue
            write(path, data)
            size += cost
    if not paths:
        raise IntentError("No eligible UTF-8 source files. Choose another folder or go back to Trollie.")
    if output.tell() > scope.MAX_BYTES:
        raise IntentError(_PROJECT_LIMIT)
    return output.getvalue(), len(paths), skipped


def _editable(task):
    """Keep only a seal and short, typed display values. The coordinator owns the recipe."""
    if ("circle_use_id" in task or "circle_recipe" in task
            or not isinstance(task.get("run"), dict) or task["run"].get("state") != "done"):
        return None
    recipe = task.get("recipe")
    if (type(recipe) is not dict or set(recipe) != {"version", "action", "params"}
            or type(recipe["version"]) is not int or recipe["version"] != 1 or type(recipe["params"]) is not dict):
        return None
    action, p = recipe["action"], recipe["params"]

    def number(name, lo, hi):
        return type(p.get(name)) is int and lo <= p[name] <= hi

    def color(name):
        return isinstance(p.get(name), str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", p[name])

    if action in ("rose", "film", "game", "illustration"):
        if (set(p) != ({"petal_count", "petal_color", "seconds"} if action == "film" else {"petal_count", "petal_color"})
                or not number("petal_count", 5, 36) or not color("petal_color")
                or action == "film" and not number("seconds", 1, 30)):
            return None
        values = [f"{p['petal_count']} petals", p["petal_color"].upper()]
    elif action == "music":
        if (set(p) != {"bpm", "mood", "seconds"} or not number("bpm", 45, 200)
                or not number("seconds", 2, 90) or p["mood"] not in ("gentle", "dark", "upbeat", "dreamy")):
            return None
        values = [p["mood"], f"{p['bpm']} BPM"]
    elif action == "sculta":
        controls = set(p) - {"shape", "format", "color"}
        if (not color("color") or p.get("format") not in ("glb", "png")
                or p.get("shape") not in ("bracket", "plate", "box", "tray", "cylinder", "sphere", "tube",
                                         "mug", "ring", "gear", "vase", "bowl", "planter")
                or not controls or not controls <= {"height", "width", "depth", "diameter", "teeth", "holes",
                                                    "hole", "bore", "wall", "module", "radius"}
                or any(type(p[k]) not in (int, float) or not 0 <= p[k] <= 3000 for k in controls)):
            return None
        values = [p["shape"], p["color"].upper(), p["format"].upper()]
        for k in sorted(controls):
            if k != "hole" or p.get("holes", 4):
                values.append(f"{k} {p[k]:g}" + ("" if k in ("holes", "teeth") else " mm"))
    else:
        return None
    suffix = p["format"] if action == "sculta" else {
        "rose": "glb", "illustration": "png", "game": "html", "film": "mp4", "music": "wav"
    }[action]
    if not task["outputs"][0]["name"].endswith("." + suffix):
        return None
    if "seconds" in p:
        values.append(f"{p['seconds']} s")
    seal = hashlib.sha256(json.dumps(recipe, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return action, tuple(values), seal


@dataclass(frozen=True)
class Result:
    task: str
    plan: str
    name: str
    mime: str
    size: int
    digest: str
    editable: tuple[str, tuple[str, ...], str] | None = field(default=None, repr=False)
    parent_id: str | None = None

    @property
    def filename(self):
        stem, suffix = self.name.rsplit(".", 1)
        return f"{stem}-{self.task[-12:]}.{suffix}"

    @classmethod
    def parse(cls, task, profile):
        if (not isinstance(task, dict) or task.get("kind") != "intent" or task.get("state") != "done"
                or task.get("profile_id") != profile or not isinstance(task.get("outputs"), list)
                or len(task["outputs"]) != 1 or not isinstance(task["outputs"][0], dict)):
            raise IntentError(_INVALID)
        item = task["outputs"][0]
        tid, plan, digest = task.get("id"), task.get("plan_sha256"), item.get("sha256")
        name, mime, size = item.get("name"), item.get("type"), item.get("bytes")
        if (not isinstance(tid, str) or not _JOB.fullmatch(tid) or not isinstance(plan, str)
                or not _HEX.fullmatch(plan) or not isinstance(digest, str) or not _HEX.fullmatch(digest)
                or not _plain(name) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,96}", name)
                or not isinstance(mime, str) or _TYPES.get(Path(name).suffix) != mime
                or item.get("id") != "result" or type(size) is not int or not 0 < size <= _MAX_OUTPUT):
            raise IntentError(_INVALID)
        parent = task.get("parent_task_id")
        if not isinstance(parent, str) or not _JOB.fullmatch(parent) or parent == tid:
            parent = None
        return cls(tid, plan, name, mime, size, digest, _editable(task), parent)


@dataclass(frozen=True)
class VersionSource:
    files: "NativeFiles" = field(repr=False)
    result: Result

    @property
    def summary(self):
        return f"{self.result.name} · {self.result.task[-8:]} · " + " · ".join(self.result.editable[1])

    @property
    def hint(self):
        action = self.result.editable[0]
        if action == "music":
            return "Try “make it dreamy” or “change the tempo to 110 BPM”."
        if action == "sculta":
            return "Try “make it blue” or “render a PNG”."
        return "Try “make it blue”, “turn it into a film”, “make it a game” or “draw a 2D illustration”."

    def check(self, intent, *, refresh=False):
        if self.files.intent is not intent or self.files.version is not self:
            raise SessionChanged(_CHANGED)
        if refresh:
            self.files._check_task(self.result)
        else:
            self.files.check()

    def retained(self, steps):
        # The displayed, digest-bound plan is authoritative. Never infer changes from the request.
        fields = {word.strip() for step in steps for word in re.split(r" · |, ", step)}
        kept = [v for v in self.result.editable[1] if v in fields]
        suffix = "\nKeeps " + " · ".join(kept) if kept else ""
        return "Based on " + self.summary + suffix + "\nThe original stays in Results."


def _download(intent, result):
    conn = UnixHTTPConnection(COORD_SOCK, timeout=30)
    try:
        conn.request("GET", "/api/comp/intent/jobs/" + result.task + "/output", body=None,
                     headers={"X-HG-Token": intent._token, "Accept": result.mime})
        resp = conn.getresponse()
        if resp.status in (401, 403, 409, 423):
            raise SessionChanged(_CHANGED)
        if (resp.status != 200 or resp.getheader("Content-Length") != str(result.size)
                or resp.getheader("Content-Type", "").partition(";")[0].strip() != result.mime
                or resp.getheader("Content-Disposition") != f'attachment; filename="{result.name}"'
                or resp.getheader("Content-Encoding") or resp.getheader("Transfer-Encoding")):
            raise IntentError(_INVALID)
        raw = resp.read(result.size + 1)
        if len(raw) != result.size or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), result.digest):
            raise IntentError(_INVALID)
        return raw
    finally:
        conn.close()


class NativeFiles:
    """One dialog and profile. STOP also retires a selection if the latch is cleared again."""

    def __init__(self, intent):
        self.intent = intent
        self.epoch = None
        self.choices = ()
        self.results = ()
        self.pending = None
        self.version = None

    @property
    def folder(self):
        return "Downloads/HIVE/" + self.intent._profile

    def check(self):
        epoch = self.intent.status(live_epoch=True)
        if type(epoch) is not int or epoch < 0 or self.epoch not in (None, epoch):
            raise SessionChanged(_CHANGED)
        self.epoch = epoch

    def inputs(self, *, projects=False):
        self.check()
        rows = []
        folders = []
        with _folder(self.intent._profile) as folder:
            with os.scandir(folder.fd if folder.fd is not None else folder.path) as entries:
                for entry in entries:
                    if not _selectable(entry.name):
                        continue
                    try:
                        st = folder.info(entry.name)
                        if projects and len(folders) < 128 and stat.S_ISDIR(st.st_mode):
                            from scaffold import code_scope
                            if code_scope.allowed_path(entry.name, directory=True):
                                folders.append(Choice(entry.name, _dir_stamp(st), project=True))
                            continue
                        stamp = _fingerprint(st)
                    except (IntentError, OSError):
                        continue
                    rows.append(Choice(entry.name, stamp))
                    if len(rows) >= 2048:
                        break
        self.check()
        self.choices = tuple(sorted(rows + folders, key=lambda row: (row.project, row.name.casefold())))
        return self.choices

    def select_project(self, choice, modality):
        self.check()
        if (modality not in ("keyboard", "pointer") or not any(choice is c for c in self.choices)
                or not choice.project):
            raise IntentError(_PROJECT_CHANGED)
        with _folder(self.intent._profile) as folder:
            with _child(folder, choice.name, choice.stamp) as project:
                payload, count, skipped = _source_snapshot(self, project)
        self.check()
        return Selection(self, ((f"project-skipped-{skipped}.zip", payload),), choice.name, count, skipped)

    def select(self, choices, modality):
        self.check()
        if modality not in ("keyboard", "pointer") or not 1 <= len(choices) <= 16:
            raise IntentError(_PICK)
        names, copies, total = set(), [], 0
        with _folder(self.intent._profile) as folder:
            for choice in choices:
                if not any(choice is c for c in self.choices) or choice.project or choice.name.casefold() in names:
                    raise IntentError(_PICK)
                names.add(choice.name.casefold())
                total += choice.stamp[2]
                if total > _MAX_INPUT or _fingerprint(folder.info(choice.name)) != choice.stamp:
                    raise IntentError(_PICK)
                with os.fdopen(folder.open(choice.name, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)), "rb") as src:
                    if _fingerprint(os.fstat(src.fileno())) != choice.stamp:
                        raise IntentError(_PICK)
                    data = src.read(choice.stamp[2] + 1)
                    if len(data) != choice.stamp[2] or _fingerprint(os.fstat(src.fileno())) != choice.stamp:
                        raise IntentError(_PICK)
                copies.append((choice.name, data))
        self.check()
        return Selection(self, tuple(copies))

    def history(self):
        self.version = None
        self.check()
        rows = self.intent._exchange("/api/tasks").get("tasks")
        if not isinstance(rows, list):
            raise IntentError(_INVALID)
        results = []
        for task in rows:
            try:
                results.append(Result.parse(task, self.intent._profile))
            except IntentError:
                continue
        self.check()
        self.results = tuple(results)
        return self.results

    def _check_task(self, result):
        self.check()
        row = self.intent._exchange("/api/comp/intent/jobs/" + result.task)
        state = _job_result(row, self.intent._profile, result.plan, result.task).state
        if state != "done" or Result.parse(row["task"], self.intent._profile) != result:
            raise IntentError(_INVALID)
        self.check()

    def choose_version(self, result, modality):
        self.version = self.pending = None
        if (modality not in ("keyboard", "pointer") or not any(result is row for row in self.results)
                or not result.editable):
            raise IntentError("Choose a completed, personal result with reusable settings.")
        self._check_task(result)
        self.version = VersionSource(self, result)
        return self.version

    def fetch(self, result):
        if not any(result is row for row in self.results):
            raise IntentError(_INVALID)
        self._check_task(result)
        raw = _download(self.intent, result)
        self.check()
        return raw

    def review_export(self, result):
        if not any(result is row for row in self.results):
            raise IntentError(_INVALID)
        self.pending = result
        return (f"Save {result.size:,} verified bytes to {self.folder}/{result.filename}?\n"
                f"SHA-256  {result.digest}\nThis copy stays on this device. Existing files are never replaced.")

    def export(self, result, modality):
        if self.pending is None or result is not self.pending or modality not in ("keyboard", "pointer"):
            raise IntentError(_INVALID)
        self.pending = None
        data = self.fetch(result)
        name = result.filename
        with _folder(self.intent._profile) as folder:
            tmp = ".hive-" + secrets.token_hex(16)
            fd = folder.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
            linked = False
            try:
                with os.fdopen(fd, "wb") as dest:
                    if dest.write(data) != result.size:
                        raise IntentError(_INVALID)
                    dest.flush()
                    os.fsync(dest.fileno())
                    written = os.fstat(dest.fileno())
                self.check()
                if not os.path.samestat(written, folder.info(tmp)):
                    raise IntentError(_INVALID)
                try:
                    os.link(folder.name(tmp), folder.name(name), src_dir_fd=folder.fd, dst_dir_fd=folder.fd,
                            follow_symlinks=False)
                except FileExistsError:
                    return "A file with this name already exists. Nothing was replaced."
                linked = True
                if not os.path.samestat(written, folder.info(name)):
                    raise IntentError(_INVALID)
                self.check()
            except BaseException:
                if linked and os.path.samestat(written, folder.info(name)):
                    folder.remove(name)
                raise
            finally:
                folder.remove(tmp)
        return f"Saved {result.size:,} bytes to {self.folder}/{name}."
