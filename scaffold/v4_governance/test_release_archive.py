"""Focus 9 Lane 1: release archive build/refusal, safe extraction, doctor --release-check, clean-folder smoke."""
from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import tarfile
import uuid
from pathlib import Path

import pytest

from . import doctor_inventory
from . import release_archive as ra

REPO = Path(__file__).resolve().parents[2]
HIVE_AI = Path(os.environ.get("HIVE_REPO_ROOT", "D:/Repos/hive-ai"))
_D_SCRATCH = Path("D:/hive-work/focus9-briefs")


@pytest.fixture
def scratch(tmp_path):
    """Keep temp artifacts off C: when the Focus 9 scratch dir exists."""
    if _D_SCRATCH.is_dir():
        d = _D_SCRATCH / "pytest-lane1" / uuid.uuid4().hex[:10]
        d.mkdir(parents=True)
        return d
    return tmp_path


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                    "-C", str(repo), *args], check=True, capture_output=True)


def _tiny_repo(root: Path, extra: dict[str, bytes] | None = None) -> Path:
    files = {
        "scaffold/pkg/mod.py": b"VALUE = 1\n",
        "scaffold/pkg/test_mod.py": b"def test_x():\n    pass\n",
        "scaffold/ui/a.test.mjs": b"// test\n",
        "scaffold/v4_runtime/agui_gateway.py": b'AGUI_PROTOCOL = "ag-ui/1.0"\n',
        "tools/telemetry.py": b"# telemetry\n",
        "requirements.lock": b"x==1 --hash=sha256:00\n",
        "docs/genesis-1217/v2/level_a_u_matrix.md": b"# matrix\n",
        "docs/unrelated.md": b"not packaged\n",
        **(extra or {}),
    }
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    (root / "scaffold/pkg/untracked.py").write_bytes(b"NOT_COMMITTED = 1\n")
    return root


def test_build_tiny_repo_deterministic_committed_only(scratch):
    repo = _tiny_repo(scratch / "repo")
    a = ra.build_release_archive(repo, scratch / "out1" / "r.tar.gz")
    b = ra.build_release_archive(repo, scratch / "out2" / "r.tar.gz")
    assert a["archive_sha256"] == b["archive_sha256"] and a["manifest_sha256"] == b["manifest_sha256"]
    m = a["manifest"]
    assert m["schema"] == ra.SCHEMA and m["agui_protocol"] == "ag-ui/1.0"
    assert set(m["files"]) == {"scaffold/pkg/mod.py", "scaffold/v4_runtime/agui_gateway.py", "tools/telemetry.py",
                               "requirements.lock", "docs/genesis-1217/v2/level_a_u_matrix.md"}
    assert m["file_count"] == 5 and list(m["lock_digests"]) == ["requirements.lock"]
    assert m["license_audit"]["pass"] and m["license_audit"]["forbidden_hits"] == 0
    assert m["source_commits"]["unified-v3"] and m["source_commits"]["hive-ai"] is None
    out = scratch / "out1" / "r.tar.gz"
    assert Path(f"{out}.sha256").read_text().split()[0] == a["archive_sha256"]
    with tarfile.open(out) as t:
        names = t.getnames()
        assert names == sorted(names) and ra.MANIFEST_NAME in names
        assert all(x.mtime == ra.SOURCE_DATE_EPOCH and x.uid == 0 for x in t.getmembers())
        assert t.extractfile(ra.MANIFEST_NAME).read() == Path(f"{out}.manifest.json").read_bytes()
    assert out.read_bytes()[4:8] == b"\x00\x00\x00\x00"  # gzip mtime=0


def test_build_tiny_repo_with_hive_ai_and_os_evidence(scratch):
    repo = _tiny_repo(scratch / "repo")
    hive = scratch / "hive"
    for rel in ("src/hive/__init__.py", "README.md"):
        (hive / rel).parent.mkdir(parents=True, exist_ok=True)
        (hive / rel).write_bytes(b"# hive\n")
    _git(hive, "init", "-q")
    _git(hive, "add", "-A")
    _git(hive, "commit", "-q", "-m", "h")
    ev = scratch / "ev"
    ev.mkdir()
    (ev / "focus6-sbom.json").write_text("{}")
    m = ra.build_release_archive(repo, scratch / "o" / "r.tar.gz", hive_ai_root=hive, os_evidence_dir=ev)["manifest"]
    assert "hive-ai/src/hive/__init__.py" in m["files"] and "hive-ai/README.md" not in m["files"]
    assert m["source_commits"]["hive-ai"] and list(m["os_evidence_digests"]) == ["focus6-sbom.json"]


_PRIV = b"-----BEGIN " + b"RSA PRIVATE KEY-----\nMIIB\n"


@pytest.mark.parametrize("rel,data,kind", [
    ("scaffold/keys/host.key", b"k", "private_key_file"),
    ("scaffold/certs/x.pem", b"k", "private_key_file"),
    ("scaffold/state/hive.sqlite", b"x", "sqlite_db"),
    ("scaffold/state/blob.bin", b"SQLite format 3\x00rest", "sqlite_db"),
    ("scaffold/.env", b"A=1\n", "env_file"),
    ("scaffold/cfg/litellm.config.yaml", b"model_list: []\n", "litellm_config"),
    ("scaffold/pkg/gw.py", b"import litellm\n", "litellm_import"),
    ("scaffold/pkg/gw2.py", b"from litellm.router import Router\n", "litellm_import"),
    ("scaffold/pkg/lic.py", ("# License: " + "A" + "GPL-3.0-or-later\n").encode(), "forbidden_string"),
    ("scaffold/pkg/brand.py", ("NAME = '" + "Mel" + "low'\n").encode(), "forbidden_string"),
    ("scaffold/pkg/aws.py", b"K = 'AKIA" + b"ABCDEFGHIJKLMNOP'\n", "aws_key"),
    ("scaffold/pkg/pk.txt", _PRIV, "private_key"),
    ("scaffold/interface/genesis/HexGenieOS.html", b'<html><META name="HG-Coordinator" content="x"></html>',
     "hg_coordinator_meta"),
])
def test_build_refuses_forbidden_members(scratch, rel, data, kind):
    repo = _tiny_repo(scratch / "repo", {rel: data})
    out = scratch / "o" / "r.tar.gz"
    with pytest.raises(ra.ReleaseRefused) as e:
        ra.build_release_archive(repo, out)
    assert any(f["kind"] == kind and f["path"] == rel for f in e.value.findings)
    assert not out.exists() and not Path(f"{out}.sha256").exists()


def test_policy_exceptions_are_narrow():
    tok = "A" + "GPL-3.0"
    pinned = "scaffold/adapters_factory/media_3d.py"
    res = ra.audit_members({pinned: f"X = 1  # {tok}\n".encode()})
    assert res["forbidden_hits"] == 1  # unpinned content gets no policy exception
    ok = ra.audit_members({"docs/x.md": f"`0` {tok} hits in the image\n".encode()})
    assert ok["pass"] and ok["policy_mentions"][0]["reason"] == "audit_mention"
    unpinned_py = ra.audit_members({"scaffold/pkg/x.py": f"# external {tok} tool\n".encode()})
    assert not unpinned_py["pass"] and unpinned_py["forbidden_hits"] == 1
    vendor = ra.VENDOR_DIR + "m.mjs"
    v = f"// {tok}-or-later.\n".encode()
    assert ra.audit_members({vendor: v})["forbidden_hits"] == 1
    notice = f"| `m.mjs` | `src/m.mjs` | `{ra._sha(v)}` |\n".encode()
    pinned_ok = ra.audit_members({vendor: v, ra.VENDOR_DIR + "NOTICE.md": notice})
    assert pinned_ok["pass"] and pinned_ok["policy_mentions"][0]["reason"] == "owner_module_notice_pinned"
    brand = ("mel" + "low").encode()
    assert ra.audit_members({vendor: v + brand, ra.VENDOR_DIR + "NOTICE.md": notice})["forbidden_hits"] >= 1
    app_bridge = "scaffold/v4_forge/app_bridge.py"
    tok_upper = "A" + "GPL"
    guard_line = f'# D13 forbidden licence guard (never bundled).\nif "{tok_upper}" in spdx:\n    raise ValueError("refused")\n'.encode()
    assert ra.audit_members({app_bridge: guard_line})["forbidden_hits"] >= 1
    ordinary = ra.audit_members({"scaffold/pkg/other.py": guard_line})
    assert not ordinary["pass"] and ordinary["forbidden_hits"] >= 1


def test_extended_restricted_and_gpl_license_gates():
    for tok, kind in (
        ("PolyForm" + "-Noncommercial", "restricted_license"),
        ("Commons" + "-Clause", "restricted_license"),
        ("SS" + "PL-1.0", "restricted_license"),
        ("RSAL" + "v2", "restricted_license"),
        ("G" + "PL-3.0", "unreviewed_gpl"),
    ):
        res = ra.audit_members({"scaffold/pkg/new_mod.py": f"# License: {tok}\n".encode()})
        assert not res["pass"] and any(f["kind"] == kind for f in res["findings"]), (tok, res)
    # Tampering app_bridge.yaml by 1 byte breaks its pinned external GPL ref.
    yaml_path = Path(__file__).resolve().parents[1] / "config" / "app_bridge.yaml"
    tampered = yaml_path.read_bytes().replace(b"\r\n", b"\n") + b"\n# tamper\n"
    t_res = ra.audit_members({"scaffold/config/app_bridge.yaml": tampered})
    assert not t_res["pass"] and any(f["kind"] == "unreviewed_gpl" for f in t_res["findings"])


def _evil_tar(path: Path, kind: str) -> Path:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        if kind in ("dotdot", "abs", "drive", "backslash", "dot"):
            name = {
                "dotdot": "../escape.py",
                "abs": "/etc/x.py",
                "drive": "C:/x.py",
                "backslash": "a\\..\\x",
                "dot": "./foo.py",
            }[kind]
            ti = tarfile.TarInfo(name)
            ti.size = 1
            t.addfile(ti, io.BytesIO(b"x"))
        else:
            ti = tarfile.TarInfo("link")
            ti.type = {"symlink": tarfile.SYMTYPE, "hardlink": tarfile.LNKTYPE, "device": tarfile.CHRTYPE}[kind]
            ti.linkname = "../../outside"
            t.addfile(ti)
    path.write_bytes(buf.getvalue())
    return path


@pytest.mark.parametrize("kind", ["dotdot", "abs", "drive", "backslash", "dot", "symlink", "hardlink", "device"])
def test_untrusted_tar_refused(scratch, kind):
    arc = _evil_tar(scratch / f"{kind}.tar.gz", kind)
    with pytest.raises(ValueError):
        ra.safe_extract(arc, scratch / "x")
    res = ra.verify_clean_folder_smoke(arc, scratch / "smoke")
    assert res["pass"] is False and res["checks"]["extract"]["ok"] is False
    assert not (scratch.parent / "escape.py").exists()


def test_sidecar_mismatch_and_nonempty_install_refused(scratch):
    repo = _tiny_repo(scratch / "repo")
    out = scratch / "o" / "r.tar.gz"
    ra.build_release_archive(repo, out)
    Path(f"{out}.sha256").write_text("0" * 64 + "  r.tar.gz\n")
    res = ra.verify_clean_folder_smoke(out, scratch / "s1")
    assert res["pass"] is False and res["checks"]["archive_sha256"]["ok"] is False
    (scratch / "s2" / "install").mkdir(parents=True)
    (scratch / "s2" / "install" / "stale.txt").write_text("x")
    with pytest.raises(ValueError):
        ra.safe_extract(out, scratch / "s2" / "install")


def test_doctor_release_check(scratch):
    root = scratch / "src"
    (root / "scaffold/v4_runtime").mkdir(parents=True)
    (root / "scaffold/v4_runtime/agui_gateway.py").write_text('AGUI_PROTOCOL = "ag-ui/1.0"\n')
    (root / "docs/genesis-1217/v2").mkdir(parents=True)
    (root / "docs/genesis-1217/v2/level_a_u_matrix.md").write_text("# m\n")
    out = scratch / "out"
    doctor_inventory.run_inventory([root], out, env={})
    assert "release_health" not in json.loads((out / "runtime.json").read_text())["extra"]
    assert doctor_inventory.main([str(root), "--out", str(out), "--release-check"]) == 0
    h = json.loads((out / "runtime.json").read_text())["extra"]["release_health"]
    assert h["pass"] is True and h["agui_protocol"] == "ag-ui/1.0" and h["level_a_u_matrix_present"]
    (root / "scaffold/host.pem").write_text("k")
    (root / "scaffold/litellm.config.yaml").write_text("x")
    doctor_inventory.run_inventory([root], out, env={}, release_check=True)
    h = json.loads((out / "runtime.json").read_text())["extra"]["release_health"]
    assert h["pass"] is False and len(h["key_files"]) == 1 and len(h["litellm_configs"]) == 1
    sub = doctor_inventory._env()
    assert sub["GIT_OPTIONAL_LOCKS"] == "0" and sub["WSL_UTF8"] == "1"


@pytest.mark.skipif(not (HIVE_AI / "src" / "hive").is_dir(), reason="hive-ai checkout not present")
def test_real_repo_release_and_clean_folder_smoke(scratch):
    out = scratch / "rel"
    rc = ra.main(["all", "--repo", str(REPO), "--hive-ai", str(HIVE_AI), "--out-dir", str(out),
                  "--python", sys.executable])
    smoke = json.loads((out / "focus9-release-smoke.json").read_text())
    failed = {k: v for k, v in smoke["checks"].items() if not v.get("ok")}
    assert rc == 0 and smoke["pass"] is True, failed
    m = json.loads((out / "hexgenie-release.tar.gz.manifest.json").read_text())
    assert m["schema"] == ra.SCHEMA and m["agui_protocol"] == "ag-ui/1.0" and m["file_count"] == len(m["files"])
    assert m["license_audit"] == {**m["license_audit"], "pass": True, "zero_litellm": True, "zero_secrets": True,
                                  "zero_dbs": True, "forbidden_hits": 0}
    assert all(not p.endswith((".sqlite", ".db", ".key", ".pem", "litellm.config.yaml")) for p in m["files"])
    assert any(p.startswith("hive-ai/src/hive/") for p in m["files"])
    c = smoke["checks"]
    assert c["zero_model_task"]["result"]["model_calls"] == 0 and c["zero_model_task"]["result"]["cost_usd"] == 0.0
    assert c["graceful_exit_export"]["verify"]["ok"] is True and c["static_audit"]["level_a_u_matrix_present"]
    assert smoke["archive_sha256"] == Path(f"{out / 'hexgenie-release.tar.gz'}.sha256").read_text().split()[0]


def test_smoke_static_audit_fails_when_agui_protocol_stripped(scratch):
    repo = _tiny_repo(
        scratch / "repo_no_agui",
        {"scaffold/v4_runtime/agui_gateway.py": b"# protocol constant removed\n"},
    )
    out = scratch / "o_no_agui" / "r.tar.gz"
    ra.build_release_archive(repo, out)
    smoke = ra.verify_clean_folder_smoke(out, scratch / "s_no_agui")
    assert smoke["pass"] is False
    assert smoke["checks"]["static_audit"]["ok"] is False
    assert smoke["checks"]["static_audit"]["agui_protocol"] is None


def test_doctor_release_check_truncated_and_junction_skipped(scratch, monkeypatch):
    root = scratch / "src_tj"
    (root / "scaffold/v4_runtime").mkdir(parents=True)
    (root / "scaffold/v4_runtime/agui_gateway.py").write_text('AGUI_PROTOCOL = "ag-ui/1.0"\n')
    (root / "docs/genesis-1217/v2").mkdir(parents=True)
    (root / "docs/genesis-1217/v2/level_a_u_matrix.md").write_text("# m\n")
    outside = scratch / "outside_secret"
    outside.mkdir()
    (outside / "secret.pem").write_text("SECRET")
    junc = root / "junc_secret"
    junc_made = False
    if sys.platform == "win32":
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(junc), str(outside)], capture_output=True)
        junc_made = r.returncode == 0
    out = scratch / "out_tj"
    doctor_inventory.run_inventory([root], out, env={}, release_check=True)
    h = json.loads((out / "runtime.json").read_text())["extra"]["release_health"]
    if junc_made:
        assert not any("secret.pem" in k for k in h["key_files"])
        assert h["pass"] is True
    monkeypatch.setattr(doctor_inventory, "MAX_PATHS", 1)
    doctor_inventory.run_inventory([root], out, env={}, release_check=True)
    h_trunc = json.loads((out / "runtime.json").read_text())["extra"]["release_health"]
    assert h_trunc["pass"] is False


def test_archive_disables_autocrlf_and_preserves_lf_digests(scratch, monkeypatch):
    trixie_lf = b'{\n  "suite": "trixie",\n  "packages": ["python3"]\n}\n'
    wheels_lf = b'{\n  "wheels": ["pyyaml==6.0"]\n}\n'
    repo = _tiny_repo(
        scratch / "repo_autocrlf",
        {
            "os-image/debian13_desktop/trixie-desktop.lock.json": trixie_lf,
            "os-image/debian13_desktop/vendor-wheels.lock.json": wheels_lf,
            "scaffold/pkg/config.json": b'{\n  "ok": true\n}\n',
        },
    )
    # Simulate Git for Windows core.autocrlf=true in the repo config.
    _git(repo, "config", "core.autocrlf", "true")

    archive_cmds: list[list[str]] = []
    real_run = subprocess.run

    def spy_run(cmd, *args, **kwargs):
        if isinstance(cmd, list) and "archive" in cmd:
            archive_cmds.append(list(cmd))
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(ra.subprocess, "run", spy_run)

    out = scratch / "out_autocrlf" / "r.tar.gz"
    res = ra.build_release_archive(repo, out)
    assert archive_cmds, "expected git archive to be invoked"
    for cmd in archive_cmds:
        pairs = [(cmd[i], cmd[i + 1]) for i in range(len(cmd) - 1) if cmd[i] == "-c"]
        assert ("-c", "core.autocrlf=false") in pairs
        assert ("-c", "core.eol=lf") in pairs

    m = res["manifest"]
    with tarfile.open(out, mode="r:gz") as t:
        for member in t.getmembers():
            if not member.isfile() or member.name == ra.MANIFEST_NAME:
                continue
            archived_bytes = t.extractfile(member).read()
            assert b"\r\n" not in archived_bytes, f"unexpected CRLF injected into {member.name}"
            blob = real_run(
                ["git", "-C", str(repo), "cat-file", "blob", f"HEAD:{member.name}"],
                check=True,
                capture_output=True,
            ).stdout
            assert archived_bytes == blob
            assert m["files"][member.name] == ra._sha(blob)

    assert m["lock_digests"]["os-image/debian13_desktop/trixie-desktop.lock.json"] == ra._sha(trixie_lf)
    assert m["lock_digests"]["os-image/debian13_desktop/vendor-wheels.lock.json"] == ra._sha(wheels_lf)


def test_real_repo_os_locks_match_git_blob_digests():
    members = ra._archive_members(REPO, list(ra.OS_LOCKS))
    for rel in ra.OS_LOCKS:
        assert rel in members
        archived_bytes, _ = members[rel]
        assert b"\r\n" not in archived_bytes, f"unexpected CRLF in {rel}"
        blob = subprocess.run(
            ["git", "-C", str(REPO), "cat-file", "blob", f"HEAD:{rel}"],
            check=True,
            capture_output=True,
        ).stdout
        assert archived_bytes == blob
        assert ra._sha(archived_bytes) == ra._sha(blob)


# ---- Focus 21 W1A: optional Home Room art stays out of the release archive -------------------------------
_SP = "scaffold/interface/genesis/spatial/"
_HOME_GUIDES = (
    "poseidon", "daedalus", "hermes", "athena", "hephaestus", "apollo",
    "hera", "loki", "genie", "zeus", "brigid", "ganesh", "thoth", "odin",
    "golem", "pele", "merlin", "iris", "sun_wukong", "anubis", "cerberus",
    "prometheus", "gaia", "atlas",
)
HOME_ROOM_ART = {_SP + f"boards/{g}_{k}.jpg" for g in _HOME_GUIDES for k in ("emotions", "scenes")}
HOME_ROOM_ART |= {_SP + f"relief-sprites/{g}.webp" for g in _HOME_GUIDES}
HOME_ROOM_ART |= {_SP + f"{g}.glb" for g in _HOME_GUIDES}
HOME_ROOM_ART |= {_SP + f"{g}-lean.glb" for g in _HOME_GUIDES}
HOME_ROOM_ART |= {_SP + "orchard-scan.jpg"}
HOME_ROOM_ART |= {f"scaffold/interface/genesis/arena/monsters/{m}.glb" for m in (
    "brute", "camazotz", "cerberus", "demon", "kraken", "leviathan", "mech", "minotaur", "queen", "shoggoth", "troll", "werewolf")}


def _embeds(hay: bytes, b: bytes) -> bool:
    """Same windows as genesis/desk-art.test.mjs found(): base64 of the whole file, or raw bytes."""
    b64 = base64.b64encode(b)
    return any(b64[at // 3 * 4:at // 3 * 4 + 128] in hay or (len(b) > 64 and b[at:at + 64] in hay)
               for at in (0, len(b) // 6 * 3, max(0, (len(b) - 96) // 3 * 3)))


def _tar_members(path: Path) -> dict[str, bytes]:
    with tarfile.open(path) as t:
        return {m.name: t.extractfile(m).read() for m in t.getmembers() if m.isfile()}


def test_real_repo_release_has_zero_home_room_art(scratch):
    tracked = subprocess.run(["git", "-C", str(REPO), "ls-tree", "-r", "--name-only", "HEAD"], check=True,
                             capture_output=True, text=True).stdout.splitlines()
    assert {p for p in tracked if ra.private_art(p)} == HOME_ROOM_ART  # the committed tree really carries the art
    blobs = {p: subprocess.run(["git", "-C", str(REPO), "show", "HEAD:" + p], check=True, capture_output=True).stdout
             for p in HOME_ROOM_ART}
    art_sha = {ra._sha(b) for b in blobs.values()}
    assert len(art_sha) == len(HOME_ROOM_ART)
    out = scratch / "real" / "r.tar.gz"
    res = ra.build_release_archive(REPO, out)
    names = _tar_members(out)
    assert not [p for p in names if ra.private_art(p) or p in HOME_ROOM_ART]
    assert not art_sha & {ra._sha(b) for b in names.values()}  # no copy of the bytes under any other name
    assert not [p for p in res["manifest"]["files"] if ra.private_art(p)]
    assert set(res["manifest"]["dropped_paths"]) >= HOME_ROOM_ART  # Grok W1A M4: the manifest records the drop
    # Grok W1A M1: no base64 or raw-byte copy inside the archived desk HTML or any other text member.
    text = [b for p, b in names.items() if p.endswith((".html", ".mjs", ".js", ".css", ".json", ".svg"))]
    assert "scaffold/interface/genesis/HexGenieOS.html" in names
    assert not [p for p, b in blobs.items() if any(_embeds(t, b) for t in text)]
    one = blobs[_SP + "poseidon.glb"]
    assert _embeds(b"<img src='data:x;base64," + base64.b64encode(one) + b"'>", one)  # control: detector works
    # Only the art is dropped: the room's code and inventories still ship as source.
    assert {_SP + "world.mjs", _SP + "boards/inventory.json", _SP + "relief-sprites/inventory.json"} <= set(names)


def test_home_room_art_drop_negative_control(scratch, monkeypatch):
    repo = _tiny_repo(scratch / "repo", {_SP + "boards/x_scenes.jpg": b"\xff\xd8art", _SP + "relief-sprites/x.webp": b"RIFF0000WEBP",
                                         _SP + "x.glb": b"glTF", _SP + "world.mjs": b"export {}\n",
                                         "scaffold/ui/icon.png": b"\x89PNG"})
    kept = set(ra.build_release_archive(repo, scratch / "a" / "r.tar.gz")["manifest"]["files"])
    assert {_SP + "world.mjs", "scaffold/ui/icon.png"} <= kept and not [p for p in kept if ra.private_art(p)]
    monkeypatch.setattr(ra, "private_art", lambda path: False)  # control: without the rule the art would ship
    leaked = set(ra.build_release_archive(repo, scratch / "b" / "r.tar.gz")["manifest"]["files"])
    assert {_SP + "boards/x_scenes.jpg", _SP + "relief-sprites/x.webp", _SP + "x.glb"} <= leaked


@pytest.mark.parametrize("rel,text,kind", [
    ("scaffold/pkg/LICENSE.md", "PolyForm Noncommercial License 1.0.0 — 0 exceptions", "restricted_license"),
    ("scaffold/pkg/CLAUSE.md", "Commons Clause v1.0 — 0 commercial use", "restricted_license"),
    ("scaffold/pkg/lic1.py", "# GPLv3\n", "unreviewed_gpl"),
    ("scaffold/pkg/lic2.py", "# GPL v2\n", "unreviewed_gpl"),
    ("scaffold/pkg/lic3.py", "# GNU General Public License\n", "unreviewed_gpl"),
    ("scaffold/pkg/lic4.py", "# Business Source License 1.1\n", "restricted_license"),
    ("scaffold/pkg/lic5.py", "# Elastic License 2.0\n", "restricted_license"),
    ("scaffold/pkg/lic6.py", "# Server Side Public License\n", "restricted_license"),
    ("scaffold/pkg/lic7.py", "# CC-BY-NC-4.0\n", "restricted_license"),
    ("scaffold/pkg/lic8.py", "# GPL-3\n", "unreviewed_gpl"),
    ("scaffold/pkg/lic9.py", "# GPL version 3\n", "unreviewed_gpl"),
    ("scaffold/pkg/lic10.py", "# CC BY-NC 4.0\n", "restricted_license"),
])
def test_restricted_and_copyleft_md_exemption_closed_i14_i15(rel, text, kind):
    res = ra.audit_members({rel: text.encode("utf-8")})
    assert res["pass"] is False and any(f["kind"] == kind for f in res["findings"]), res
