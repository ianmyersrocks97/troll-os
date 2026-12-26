"""Focus 9 release archive: deterministic, audited .tar.gz of committed HEAD + clean-folder smoke.

- ``build_release_archive`` packages ONLY committed HEAD files (``git archive``) of unified-v3 (scaffold/
  minus tests/caches, tools/telemetry.py, requirements*.lock, Level-A docs, Debian 13 locks) plus the
  committed HEAD of hive-ai ``src/hive/`` (at ``hive-ai/src/hive/``). Every member is scanned before
  anything is written; any SQLite DB, private key, .env, litellm config/import, credential, forbidden
  licence/brand string or ``hg-coordinator`` meta tag refuses the whole build (``ReleaseRefused``).
- ``verify_clean_folder_smoke`` extracts the archive safely into a brand-new folder and runs four real
  checks there with PYTHONPATH limited to the extracted tree and the network disabled.
Read-only on source repos (git runs with GIT_OPTIONAL_LOCKS=0). No network, no paid spend.
"""
from __future__ import annotations

import argparse
import ast
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

SCHEMA = "hexgenie.release.archive.v1"
AGUI_PROTOCOL = "ag-ui/1.0"
SOURCE_DATE_EPOCH = 1797292800
MANIFEST_NAME = "RELEASE_MANIFEST.json"
HIVE_PREFIX = "hive-ai/"
REPO_FILES = (
    "tools/telemetry.py",
    "docs/genesis-1217/v2/level_a_u_matrix.md",
    "docs/genesis-1217/v2/LEVEL_A_PACKAGE_AND_POSTMORTEM.md",
    "docs/genesis-1217/v2/V4_RECONCILIATION_DELTA.md",
    "docs/genesis-1217/stage0/CAPABILITY_LEDGER.md",
    "os-image/debian13_desktop/trixie-desktop.lock.json",
    "os-image/debian13_desktop/vendor-wheels.lock.json",
)
LEVEL_A_MATRIX = "docs/genesis-1217/v2/level_a_u_matrix.md"
LOCK_RE = re.compile(r"^requirements[^/]*\.lock$")
OS_LOCKS = REPO_FILES[5:]
OS_EVIDENCE = ("focus6-sbom.json", "focus6-image-audit.json", "focus6-kvm-evidence.json")
HTML_PATH = "scaffold/interface/genesis/HexGenieOS.html"
AGUI_PATH = "scaffold/v4_runtime/agui_gateway.py"

SQLITE_SUFFIXES = (".db", ".db3", ".sqlitedb")
KEY_SUFFIXES = (".key", ".pem")
SQLITE_MAGIC = b"SQLite format 3\x00"
SECRETS = (
    ("private_key", re.compile(rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----")),
    ("aws_key", re.compile(rb"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("openai_key", re.compile(rb"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{32,}\b")),
    ("nvidia_key", re.compile(rb"\bnvapi-[A-Za-z0-9_-]{30,}\b")),
    ("slack_token", re.compile(rb"\bxox[abposr]-[A-Za-z0-9-]{10,}\b")),
)
# Forbidden licence/brand tokens are built from split strings so this file never carries them.
_TOK_A, _TOK_F, _TOK_M = "a" + "gpl", "aff" + "ero", "mel" + "low"
FORBIDDEN = re.compile(rf"\b{_TOK_A}(?:-?[0-9.]+)?\b|{_TOK_F}|{_TOK_M}".encode(), re.I)
_TOK_PF, _TOK_CC, _TOK_SSPL, _TOK_RSAL, _TOK_BUSL, _TOK_EL, _TOK_SSPL_LONG, _TOK_BUSL_LONG, _TOK_EL_LONG, _TOK_CCBYNC = (
    "poly" + "form",
    "commons" + "[- ]clause",
    "ss" + "pl",
    "rsal" + "v2",
    "bu" + "sl-1\\.1",
    "elastic" + "-2\\.0",
    "server[- ]side[- ]public[- ]licen" + "se",
    "business[- ]source[- ]licen" + "se(?:\\s+1\\.1)?",
    "elastic[- ]licen" + "se(?:\\s+2\\.0)?",
    "cc[\\s-]by" + "[\\s-]nc(?:[\\s-](?:sa|nd|[0-9.]+))*",
)
RESTRICTED_NONOPEN = re.compile(
    rf"\b(?:{_TOK_PF}(?:-noncommercial)?|{_TOK_CC}|{_TOK_SSPL}(?:v1|-1\.0)?|{_TOK_RSAL}|{_TOK_BUSL}|{_TOK_EL}|{_TOK_SSPL_LONG}|{_TOK_BUSL_LONG}|{_TOK_EL_LONG}|{_TOK_CCBYNC})\b".encode(),
    re.I,
)
_TOK_G = "g" + "pl"
_TOK_GNU_GPL = "gnu\\s+general\\s+public\\s+licen" + "se"
COPYLEFT_GPL = re.compile(
    rf"\b{_TOK_G}(?:-[23](?:\.0(?:-(?:only|or-later))?)?|v[23]|\s+(?:v|version\s+)?[23])\b|\b{_TOK_GNU_GPL}\b".encode(),
    re.I,
)
POLICY = re.compile(rb"never[ -]bundl", re.I)
# Text that polices licences (audit counts, scanners, "external subprocess only") rather than granting one.
AUDIT_CTX = re.compile(rb"never[ -]bundl|bundl|external|hits?\b|forbidden|\bscan|\bzero\b|\b0\b", re.I)
PINNED_POLICY_FILES = {
    "scaffold/adapters_factory/media_3d.py": "82bd3fee20bfbb3d5d584a83eedfcd4658395dfb0bdec58908c306c17d35b99d",
    "scaffold/launcher/desktop_launcher.py": "4a0dce76a91c1b019157c15fba60d967bb0b647c58ec8487cb26db111355f0ec",
    "scaffold/v4_forge/app_bridge.py": "1116203fa2e0098aac05313ee48d10bd3355aa624d061ba1b16ae58ea7030240",
}
PINNED_EXTERNAL_GPL_REFS = {
    "scaffold/adapters_factory/f15_mediagen.py": "c76aa22a94bfb8ba9da6f93dbd5dac87b661cec04b98060ff08fb75aa5b5705c",
    "scaffold/adapters_factory/f15_video_nle.py": "ed3d5adfaa395ceb3c34c6f2e13b1a3694854d361b6a87fe81cfd6785ab8a05a",
    "scaffold/adapters_factory/f16_3d_pipeline.py": "8a7e98cd8525eb26ba8517db5cec04c734ebe31fd70031f8da37e4c1a0cd3f9a",
    "scaffold/adapters_factory/media_3d.py": "82bd3fee20bfbb3d5d584a83eedfcd4658395dfb0bdec58908c306c17d35b99d",
    "scaffold/audio_pipeline/edit_list.py": "38e911535f28d988f1951ec21504e2beaca8e83ea4556692d2907b94f692fb30",
    "scaffold/audio_pipeline/library.py": "1a89004a10f819751f59f054632180e7e250d0fbe2c08ba121b86f9213d60338",
    "scaffold/audio_pipeline/narration.py": "40b586694fe2c74c4172e1c54ff20a0ce02e4b250b4f10e097a38ff94b1edaf2",
    "scaffold/config/app_bridge.yaml": "96bbb49519bf70043a2f7bbf7417accfff5a61a8fdd7b9376cc20fd06ff4ceef",
    "scaffold/coordinator/routes_ops.py": "d52f027cc6a67604a94a313b936d966475effae1ae4e0274122bc9d34b8d06a2",
}
PINNED_RESTRICTED_REFS = {
    "docs/genesis-1217/stage0/CAPABILITY_LEDGER.md": "808171d44e11e5ad4ef879967f5f293f2ad80bb44c6a48173d8a08f52634b797",
    "scaffold/interface/genesis/HexGenieOS.html": "df41b5a352ec636fd67b98476f9ceed3f720f3155df16eac2a446a965fa65956",
    "scaffold/interface/genesis/focus15-panels.mjs": "864fcc0bf339859c675bcf0d0542b965327aa574c20c276b4f6b0b0807306ea0",
    "scaffold/voice/wakeword.py": "ef94fc639621bd8ca26035d677ddc9216597d20517c0dd0b53548ac01482d6ea",
}
VENDOR_DIR = "scaffold/interface/genesis/vendor/coach-portal/"
NOTICE_ROW = re.compile(r"(?m)^\| `([^`]+\.mjs)` \| `([^`]+)` \| `([0-9a-f]{64})` \|$")
HG_META = re.compile(rb"<\s*meta\b[^>]*\bname\s*=\s*['\"]?hg-coordinator['\"]?", re.I)
LITELLM_LINE = re.compile(rb"(?m)^\s*(?:import|from)\s+litellm\b")
DRIVE_RE = re.compile(r"^[A-Za-z]:")
# Workstation-only gateway config: committed for the host, never shipped (export never exports it either).
RELEASE_DROP = ("scaffold/config/litellm.config.yaml",)
# Optional Home Room art (boards, relief sprites, GLB packs, embedded scan) is for the local
# Pantheon.local.html build only (spatial/README.md); every image/model under spatial/ stays out.
# The same for the Arcane Arena: its models are the owner's own (arena/assets-lock.json) and, like the boards, for the local page only.
PRIVATE_ART_DIR = ("scaffold/interface/genesis/spatial/", "scaffold/interface/genesis/arena/")
PRIVATE_ART_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".glb", ".gltf", ".bin", ".ktx2")
PRIVATE_ART_PATHS = ("scaffold/interface/genesis/Pantheon.local.html", "scaffold/interface/genesis/Arena.local.html")


def private_art(path: str) -> bool:
    return path in PRIVATE_ART_PATHS or (path.startswith(PRIVATE_ART_DIR) and path.lower().endswith(PRIVATE_ART_SUFFIXES))


class ReleaseRefused(ValueError):
    def __init__(self, findings: list[dict]):
        self.findings = findings
        super().__init__(f"release refused: {len(findings)} finding(s): {findings[:5]}")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _canon(obj: Any) -> bytes:
    return json.dumps(obj, indent=2, sort_keys=True).encode("utf-8")


def _git(repo: Path, *args: str) -> bytes:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", WSL_UTF8="1")
    # git follows worktree `.git` file pointers itself; safe.directory=* covers foreign-owned worktrees.
    # core.autocrlf=false + core.eol=lf keep git archive byte-identical across Windows and Linux.
    p = subprocess.run(["git", "-c", "safe.directory=*", "-c", "core.fsmonitor=false",
                        "-c", "core.autocrlf=false", "-c", "core.eol=lf", "--no-optional-locks",
                        "-C", str(repo), *args], capture_output=True, env=env, timeout=300, check=False)
    if p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])} failed in {repo}: {p.stderr.decode('utf-8', 'replace')[:300]}")
    return p.stdout


def _excluded(path: str) -> bool:
    parts = path.split("/")
    base = parts[-1]
    return ("__pycache__" in parts or ".pytest_cache" in parts
            or (base.startswith("test_") and base.endswith(".py")) or base.endswith(".test.mjs"))


def _archive_members(repo: Path, specs: list[str], prefix: str = "") -> dict[str, tuple[bytes, int]]:
    if not specs:
        return {}
    tar_bytes = _git(repo, "archive", "--format=tar", "HEAD", "--", *specs)
    out: dict[str, tuple[bytes, int]] = {}
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as t:
        for m in t.getmembers():
            if m.isdir() or m.name == "pax_global_header":
                continue
            if not m.isfile():
                raise ReleaseRefused([{"path": m.name, "kind": "non_regular_member"}])
            if _excluded(m.name) or prefix + m.name in RELEASE_DROP or private_art(prefix + m.name):
                continue
            out[prefix + m.name] = (t.extractfile(m).read(), 0o755 if m.mode & 0o111 else 0o644)
    return out


def collect_members(repo_root: Path, hive_ai_root: Path | None = None) -> tuple[dict[str, tuple[bytes, int]], dict]:
    repo_root = Path(repo_root)
    tracked = set(_git(repo_root, "ls-tree", "-r", "--name-only", "HEAD").decode("utf-8").splitlines())
    specs = (["scaffold"] if any(p.startswith("scaffold/") for p in tracked) else [])
    specs += [p for p in REPO_FILES if p in tracked] + sorted(p for p in tracked if LOCK_RE.match(p))
    members = _archive_members(repo_root, specs)
    commits = {"unified-v3": _git(repo_root, "rev-parse", "HEAD").decode().strip(), "hive-ai": None}
    if hive_ai_root is not None:
        hive_ai_root = Path(hive_ai_root)
        hive = _archive_members(hive_ai_root, ["src/hive"], HIVE_PREFIX)
        members.update(hive)
        commits["hive-ai"] = _git(hive_ai_root, "rev-parse", "HEAD").decode().strip()
    return members, commits


def _py_imports_litellm(blob: bytes) -> bool:
    try:
        tree = ast.parse(blob)
    except (SyntaxError, ValueError):
        return LITELLM_LINE.search(blob) is not None
    for node in ast.walk(tree):
        names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                 else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
        if any(n == "litellm" or n.startswith("litellm.") for n in names):
            return True
    return False


def audit_members(files: dict[str, bytes]) -> dict:
    """Scan every member; returns {pass, findings, policy_mentions, ...}. Never raises."""
    findings: list[dict] = []
    mentions: list[dict] = []
    reviewed_gpl: list[dict] = []
    notice = files.get(VENDOR_DIR + "NOTICE.md", b"").decode("utf-8", "replace")
    owner_pins = {VENDOR_DIR + f: sha for f, _src, sha in NOTICE_ROW.findall(notice)}
    litellm_hits = db_hits = secret_hits = 0
    for name, blob in sorted(files.items()):
        low = name.lower()
        parts = low.split("/")
        base = parts[-1]
        if base.endswith(SQLITE_SUFFIXES) or ".sqlite" in base or blob.startswith(SQLITE_MAGIC):
            findings.append({"path": name, "kind": "sqlite_db"})
            db_hits += 1
        if base.endswith(KEY_SUFFIXES) or "v4_keys" in parts:
            findings.append({"path": name, "kind": "private_key_file"})
            secret_hits += 1
        if base == ".env" or base.startswith(".env."):
            findings.append({"path": name, "kind": "env_file"})
            secret_hits += 1
        if base == "litellm.config.yaml":
            findings.append({"path": name, "kind": "litellm_config"})
            litellm_hits += 1
        if base.endswith(".py") and _py_imports_litellm(blob):
            findings.append({"path": name, "kind": "litellm_import"})
            litellm_hits += 1
        for label, rx in SECRETS:
            if rx.search(blob):
                findings.append({"path": name, "kind": label})
                secret_hits += 1
        digest = None
        for m in FORBIDDEN.finditer(blob):
            word = m.group(0).decode("utf-8", "replace")
            brand = word.lower() == _TOK_M
            near = blob[max(0, m.start() - 120): m.end() + 120]
            around = blob[max(0, m.start() - 120): m.start()] + b" " + blob[m.end(): m.end() + 120]
            digest = digest or _sha(blob)
            reason = None
            if (not brand and PINNED_POLICY_FILES.get(name) == digest
                    and (POLICY.search(near) or AUDIT_CTX.search(around))):
                reason = "pinned_policy"
            elif not brand and owner_pins.get(name) == digest:
                reason = "owner_module_notice_pinned"
            elif not brand and name == VENDOR_DIR + "NOTICE.md":
                reason = "owner_notice"
            elif name.endswith(".md") and not name.startswith(VENDOR_DIR) and AUDIT_CTX.search(around):
                reason = "audit_mention"
            row = {"path": name, "match": word}
            if reason:
                mentions.append({**row, "reason": reason})
            else:
                findings.append({**row, "kind": "forbidden_string",
                                 "context": near.decode("utf-8", "replace").replace("\n", " ")[:200]})
        for m in RESTRICTED_NONOPEN.finditer(blob):
            word = m.group(0).decode("utf-8", "replace")
            near = blob[max(0, m.start() - 120): m.end() + 120]
            digest = digest or _sha(blob)
            if PINNED_RESTRICTED_REFS.get(name) == digest:
                mentions.append({"path": name, "match": word, "reason": "pinned_restricted_ref"})
            else:
                findings.append({"path": name, "match": word, "kind": "restricted_license",
                                 "context": near.decode("utf-8", "replace").replace("\n", " ")[:200]})
        for m in COPYLEFT_GPL.finditer(blob):
            word = m.group(0).decode("utf-8", "replace")
            near = blob[max(0, m.start() - 120): m.end() + 120]
            digest = digest or _sha(blob)
            if PINNED_EXTERNAL_GPL_REFS.get(name) == digest:
                reviewed_gpl.append({"path": name, "match": word, "reason": "pinned_external_gpl_ref"})
            else:
                findings.append({"path": name, "match": word, "kind": "unreviewed_gpl",
                                 "context": near.decode("utf-8", "replace").replace("\n", " ")[:200]})
        if name == HTML_PATH and HG_META.search(blob):
            findings.append({"path": name, "kind": "hg_coordinator_meta"})
    forbidden = sum(1 for f in findings if f["kind"] == "forbidden_string")
    return {"pass": not findings, "findings": findings, "zero_litellm": litellm_hits == 0,
            "zero_secrets": secret_hits == 0, "zero_dbs": db_hits == 0, "forbidden_hits": forbidden,
            "hg_coordinator_meta": sum(1 for f in findings if f["kind"] == "hg_coordinator_meta"),
            "policy_mentions": mentions, "reviewed_gpl_mentions": reviewed_gpl}


def _write_targz(path: Path, entries: dict[str, tuple[bytes, int]]) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0, compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as t:
            for name in sorted(entries):
                data, mode = entries[name]
                ti = tarfile.TarInfo(name)
                ti.size, ti.mode, ti.mtime = len(data), mode, SOURCE_DATE_EPOCH
                ti.uid = ti.gid = 0
                ti.uname = ti.gname = ""
                t.addfile(ti, io.BytesIO(data))
    raw = buf.getvalue()
    path.write_bytes(raw)
    return raw


def build_release_archive(repo_root: Path, out_archive: Path, *, hive_ai_root: Path | None = None,
                          os_evidence_dir: Path | None = None) -> dict:
    members, commits = collect_members(Path(repo_root), hive_ai_root)
    audit = audit_members({k: v[0] for k, v in members.items()})
    if not audit["pass"]:
        raise ReleaseRefused(audit["findings"])
    lock_digests = {p: _sha(members[p][0]) for p in sorted(members) if LOCK_RE.match(p) or p in OS_LOCKS}
    ev = {}
    if os_evidence_dir is not None and Path(os_evidence_dir).is_dir():
        ev = {n: _sha((Path(os_evidence_dir) / n).read_bytes()) for n in OS_EVIDENCE
              if (Path(os_evidence_dir) / n).is_file()}
    manifest = {
        "schema": SCHEMA, "source_commits": commits, "agui_protocol": AGUI_PROTOCOL,
        "source_date_epoch": SOURCE_DATE_EPOCH, "lock_digests": lock_digests, "os_evidence_digests": ev,
        "license_audit": {k: audit[k] for k in ("pass", "zero_litellm", "zero_secrets", "zero_dbs",
                                                "forbidden_hits", "policy_mentions", "reviewed_gpl_mentions")},
        "dropped_paths": list(RELEASE_DROP) + sorted(
            p for p in _git(Path(repo_root), "ls-tree", "-r", "--name-only", "HEAD").decode("utf-8").splitlines()
            if private_art(p)), "file_count": len(members), "files": {p: _sha(members[p][0]) for p in sorted(members)},
    }
    mbytes = _canon(manifest)
    out = Path(out_archive)
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = _write_targz(out, {**members, MANIFEST_NAME: (mbytes, 0o644)})
    digest = _sha(raw)
    Path(f"{out}.sha256").write_text(f"{digest}  {out.name}\n", encoding="utf-8")
    Path(f"{out}.manifest.json").write_bytes(mbytes)
    return {"archive": str(out), "archive_sha256": digest, "manifest_sha256": _sha(mbytes),
            "file_count": len(members), "source_commits": commits, "manifest": manifest}


# ---------------------------------------------------------------------------------- smoke
def safe_extract(archive_path: Path, dest: Path) -> dict[str, bytes]:
    """Extract regular files only; refuses traversal, absolute/drive paths, links and devices."""
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise ValueError(f"{dest} is not a brand-new empty folder")
    with tarfile.open(archive_path, mode="r:gz") as t:
        members = t.getmembers()
        for m in members:
            n = m.name
            if (n.startswith(("/", "\\")) or DRIVE_RE.match(n) or "\\" in n
                    or any(p in ("..", ".", "") for p in n.rstrip("/").split("/"))):
                raise ValueError(f"unsafe member path: {n!r}")
            if not (m.isfile() or m.isdir()):
                raise ValueError(f"refusing non-regular member {n!r} (link/device/fifo)")
        dest.mkdir(parents=True, exist_ok=True)
        root = dest.resolve()
        files: dict[str, bytes] = {}
        for m in members:
            target = (root / m.name).resolve()
            if root not in target.parents:
                raise ValueError(f"member escapes destination: {m.name!r}")
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            data = t.extractfile(m).read()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            files[m.name] = data
    return files


_NETGUARD = (
    "import socket\n"
    "def _deny(*a, **k):\n    raise OSError('network disabled in release smoke')\n"
    "socket.socket.connect = _deny\nsocket.socket.connect_ex = _deny\nsocket.create_connection = _deny\n"
)
_TASK_CHECK = _NETGUARD + r'''
import json, sys
from pathlib import Path
from scaffold.coordinator.task_store import TaskStore
from scaffold.harmonia.membrane import Membrane
from scaffold.v4_runtime.router import DirectRouter
from scaffold.v4_runtime.agui_gateway import AgUiGateway, AGUI_PROTOCOL
state = Path(sys.argv[1]); state.mkdir(parents=True, exist_ok=True)
ts = TaskStore(state)
task = ts.create_task(goal="Release smoke resize")
ts.close()
Membrane(state / "harmonia.sqlite", state / "notes").close()
router = DirectRouter(skills={"release-echo": lambda s: s.strip().upper() or None})
res = router.route("hello release", payload_class="P0")
gw = AgUiGateway()
gw.emit_raw("RUN_STARTED", "thinking", payload={"task": task["id"]})
gw.emit_raw("RUN_FINISHED", "idle", payload={"task": task["id"]})
snap = gw.resync(None)
caught_up = gw.resync(gw.seq)
out = {"task_id": task["id"], "result": res["result"], "mode": res["mode"],
       "model_calls": res["model_calls"] + router.model_calls, "cost_usd": res["cost_usd"],
       "agui_protocol": AGUI_PROTOCOL, "snapshot_type": snap[0]["type"], "caught_up": caught_up == [],
       "task_module": __import__("scaffold.coordinator.task_store", fromlist=["x"]).__file__}
assert out["model_calls"] == 0 and out["cost_usd"] == 0.0 and out["snapshot_type"] == "STATE_SNAPSHOT"
print(json.dumps(out))
'''


def _run_module(module: str, args: list[str]) -> str:
    return _NETGUARD + f"import runpy, sys\nsys.argv = {[module, *args]!r}\nrunpy.run_module({module!r}, run_name='__main__')\n"


def _smoke_env(install: Path) -> dict:
    keep = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "PATH", "COMSPEC", "PATHEXT", "LANG", "HOME",
            "USERPROFILE", "LOCALAPPDATA", "APPDATA")
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    env.update(PYTHONPATH=os.pathsep.join([str(install), str(install / "hive-ai" / "src")]),
               HIVE_REPO_ROOT=str(install / "hive-ai"), PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
               PYTHONIOENCODING="utf-8", HTTP_PROXY="", HTTPS_PROXY="", http_proxy="", https_proxy="",
               NO_PROXY="*", no_proxy="*", GIT_OPTIONAL_LOCKS="0", WSL_UTF8="1")
    return env


def _run(py: str, code: str, cwd: Path, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run([py, "-c", code], cwd=str(cwd), env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=600, check=False)


def _last_json(text: str) -> dict:
    for line in reversed(text.strip().splitlines()):
        try:
            v = json.loads(line)
            if isinstance(v, dict):
                return v
        except ValueError:
            continue
    return {}


def verify_clean_folder_smoke(archive_path: Path, scratch_dir: Path, *, python_exe: str | None = None) -> dict:
    t0 = time.monotonic()
    archive_path, scratch = Path(archive_path), Path(scratch_dir)
    py = python_exe or sys.executable
    raw = archive_path.read_bytes()
    digest = _sha(raw)
    checks: dict[str, Any] = {}
    result = {"pass": False, "archive_sha256": digest, "manifest_sha256": None, "checks": checks}

    def done() -> dict:
        result["pass"] = bool(checks) and all(c.get("ok") for c in checks.values())
        result["wall_s"] = round(time.monotonic() - t0, 3)
        return result

    side = Path(f"{archive_path}.sha256")
    expected = side.read_text(encoding="utf-8").split()[0] if side.is_file() else None
    checks["archive_sha256"] = {"ok": expected in (None, digest), "sidecar": expected is not None}
    if not checks["archive_sha256"]["ok"]:
        return done()
    install = scratch / "install"
    try:
        files = safe_extract(archive_path, install)
    except (ValueError, tarfile.TarError, OSError) as e:
        checks["extract"] = {"ok": False, "error": str(e)}
        return done()
    mbytes = files.pop(MANIFEST_NAME, b"")
    result["manifest_sha256"] = _sha(mbytes) if mbytes else None
    try:
        manifest = json.loads(mbytes)
    except ValueError:
        manifest = {}
    listed = manifest.get("files", {})
    mismatched = sorted(p for p in set(files) | set(listed) if p not in files or listed.get(p) != _sha(files[p]))
    checks["extract"] = {"ok": manifest.get("schema") == SCHEMA and not mismatched, "files": len(files),
                         "manifest_mismatch": mismatched[:20]}
    env = _smoke_env(install)
    work = scratch / "work"
    work.mkdir(parents=True, exist_ok=True)

    # 1. doctor --inventory on the clean tree (the archived, committed doctor)
    dout = scratch / "doctor_out"
    p = _run(py, _run_module("scaffold.v4_governance.doctor_inventory", [str(install), "--out", str(dout)]),
             work, env)
    need = ("paths.csv", "git.csv", "docs-and-patches.csv", "runtime.json", "CURRENT_STATE.md")
    checks["doctor_inventory"] = {"ok": p.returncode == 0 and all((dout / n).is_file() for n in need),
                                  "rc": p.returncode, "outputs": [n for n in need if (dout / n).is_file()],
                                  "stderr": p.stderr[-400:]}

    # 2. real offline zero-model task: TaskStore + DirectRouter skill + AG-UI resync
    state = scratch / "state"
    p = _run(py, _TASK_CHECK.replace("sys.argv[1]", repr(str(state))), work, env)
    task = _last_json(p.stdout)
    task_mod = task.get("task_module", "")
    try:
        from_install = bool(task_mod) and Path(task_mod).resolve().is_relative_to(install.resolve())
    except (OSError, ValueError):
        from_install = False
    checks["zero_model_task"] = {"ok": p.returncode == 0 and task.get("model_calls") == 0
                                 and task.get("cost_usd") == 0.0 and task.get("snapshot_type") == "STATE_SNAPSHOT"
                                 and task.get("caught_up") is True and from_install,
                                 "rc": p.returncode, "result": task, "imported_from_install": from_install,
                                 "stderr": p.stderr[-400:]}

    # 3. graceful exit export --all --verify (real CLI flags: --state-dir --dest --confirm-t2 --readback)
    exp = scratch / "export"
    p = _run(py, _run_module("scaffold.harmonia.export",
                             ["--state-dir", str(state), "--dest", str(exp), "--all", "--verify", "--confirm-t2",
                              "--readback", "release smoke export"]), work, env)
    lines = [_last_json(ln) for ln in p.stdout.strip().splitlines()]
    verify = lines[-1] if lines else {}
    import sqlite3
    readable, keys = [], []
    for f in sorted(exp.rglob("*")) if exp.is_dir() else []:
        if f.suffix == ".sqlite":
            c = sqlite3.connect(f"{f.resolve().as_uri()}?mode=ro", uri=True)
            try:
                readable.append(c.execute("PRAGMA integrity_check").fetchone()[0] == "ok")
            finally:
                c.close()
        if f.is_file() and (f.name.lower().endswith(KEY_SUFFIXES) or SECRETS[0][1].search(f.read_bytes())):
            keys.append(f.name)
    checks["graceful_exit_export"] = {"ok": p.returncode == 0 and verify.get("ok") is True and bool(readable)
                                      and all(readable) and not keys, "rc": p.returncode, "verify": verify,
                                      "sqlite_readable": len(readable), "private_keys_exported": keys,
                                      "stderr": p.stderr[-400:]}

    # 4. static audit of the extracted tree
    audit = audit_members(files)
    gw = files.get(AGUI_PATH, b"")
    m = re.search(rb'AGUI_PROTOCOL\s*=\s*"([^"]+)"', gw)
    agui = m.group(1).decode() if m else None
    st = {"zero_dbs_in_archive": audit["zero_dbs"], "zero_secrets": audit["zero_secrets"],
          "zero_litellm": audit["zero_litellm"], "forbidden_hits": audit["forbidden_hits"],
          "agui_protocol": agui, "level_a_u_matrix_present": (install / LEVEL_A_MATRIX).is_file()}
    checks["static_audit"] = {"ok": audit["pass"] and agui == AGUI_PROTOCOL and st["level_a_u_matrix_present"], **st}
    return done()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scaffold.v4_governance.release_archive")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--repo", required=True)
    b.add_argument("--out", required=True)
    v = sub.add_parser("verify-smoke")
    v.add_argument("--archive", required=True)
    v.add_argument("--scratch", required=True)
    a_ = sub.add_parser("all")
    a_.add_argument("--repo", required=True)
    a_.add_argument("--out-dir", required=True)
    for p in (b, a_):
        p.add_argument("--hive-ai", default=None)
        p.add_argument("--os-evidence", default=None)
    for p in (v, a_):
        p.add_argument("--python", default=None)
    a = ap.parse_args(argv)
    opt = lambda x: Path(x) if x else None  # noqa: E731
    try:
        if a.cmd in ("build", "all"):
            out = Path(a.out) if a.cmd == "build" else Path(a.out_dir) / "hexgenie-release.tar.gz"
            res = build_release_archive(Path(a.repo), out, hive_ai_root=opt(a.hive_ai),
                                        os_evidence_dir=opt(a.os_evidence))
            res.pop("manifest")
            if a.cmd == "build":
                print(json.dumps(res, indent=2))
                return 0
            smoke = verify_clean_folder_smoke(out, Path(a.out_dir) / "smoke", python_exe=a.python)
            smoke["build"] = res
            (Path(a.out_dir) / "focus9-release-smoke.json").write_bytes(_canon(smoke))
        else:
            smoke = verify_clean_folder_smoke(Path(a.archive), Path(a.scratch), python_exe=a.python)
    except ReleaseRefused as e:
        print(json.dumps({"refused": True, "findings": e.findings}, indent=2))
        return 2
    print(json.dumps({k: smoke[k] for k in ("pass", "archive_sha256", "manifest_sha256", "wall_s")}))
    return 0 if smoke["pass"] else 1


__all__ = ["AGUI_PROTOCOL", "DATA_CLASS_MAX", "HANDSFREE_LEVEL", "ReleaseRefused", "SCHEMA", "audit_members",
           "build_release_archive", "collect_members", "main", "safe_extract", "verify_clean_folder_smoke"]

if __name__ == "__main__":
    raise SystemExit(main())
