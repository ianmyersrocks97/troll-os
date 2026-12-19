"""Comprehensive pytest suite for Focus 13 Wave 1 — Lane 1 (Files & Preservation Desk).

Covers:
- Charter §12 REGISTRY_ENTRY validation & utility_suite reuse (zero duplication)
- Protected-asset parity across retention.PROTECTED_TOKENS, windows_ops, and projection_publisher
- Raw & resolved protected-asset refusal across all file/archive/rename/sync/backup ops
- Hardened confine_file_op: Windows reserved names, trailing dots/spaces, 8.3 short names,
  symlinks/junctions, hardlink write refusal (st_nlink > 1), O_NOFOLLOW TOCTOU read/write
- Zip-Slip, Tar-Slip, tar symlink/hardlink/FIFO/device & size-bomb rejection
- Perceptual image duplicate detection (Pillow 8x8 dHash on resized/recompressed PNG/JPEG)
- Dry-run folder sync non-delete default + T2 proposal gating + hardlink refusal on apply
- Local-only restic adapter: remote URL refusal, secret redaction, brand-new restore dir, fail-closed
- SMART drive health: Windows explicit BLOCKED + Linux udisks2 D-Bus fallback & parsing
- Standalone FastAPI TestClient router tests for all 17 endpoints + M3, guest 403, STOP 423
"""
from __future__ import annotations

import ast
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tarfile
from typing import Any
import zipfile

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest

from scaffold.adapters_factory import f13_files_ext as ext
from scaffold.adapters_factory import utility_suite
from scaffold.coordinator.routes_f13_files import build_router
from scaffold.harmonia.registry import validate_registry_entry
from scaffold.v4_governance import projection_publisher, retention, windows_ops


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_patterned_image(path: Path, *, size: tuple[int, int] = (128, 128), variant: str = "a") -> None:
    """Create a deterministic high-contrast geometric image for perceptual dHash testing."""
    img = Image.new("RGB", size, (20, 30, 40))
    draw = ImageDraw.Draw(img)
    w, h = size
    if variant == "a":
        draw.rectangle([0, 0, w // 2, h], fill=(235, 220, 195))
        draw.ellipse([w // 4, h // 6, (3 * w) // 4, (5 * h) // 6], fill=(40, 110, 210))
        draw.polygon([(w // 8, h - 10), (w // 2, h // 4), (w - 10, h - 10)], fill=(210, 75, 45))
    else:
        # Visually distinct pattern (horizontal stripes + opposite corner block)
        for y in range(0, h, 16):
            draw.rectangle([0, y, w, y + 7], fill=(240, 240, 240))
        draw.rectangle([w // 2, 0, w, h // 2], fill=(15, 15, 15))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


def _make_test_app(
    tmp_path: Path,
    *,
    actor: str = "user",
    guest: bool = False,
    stopped: bool = False,
    offline: bool = True,
    verify_t2_override: Any = None,
) -> tuple[FastAPI, dict[str, Any]]:
    plan_key = secrets.token_bytes(32)
    proposals_store: dict[str, dict[str, Any]] = {}
    state = {
        "actor": actor,
        "guest": guest,
        "stopped": stopped,
        "offline": offline,
        "proposals": proposals_store,
    }
    ws = tmp_path / "workspace"
    ws.mkdir(parents=True, exist_ok=True)
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True, exist_ok=True)

    def _check_origin(request: Request) -> None:
        origin = request.headers.get("origin")
        if origin and not origin.startswith("http://127.0.0.1"):
            raise HTTPException(status_code=403, detail="Origin refused")

    def _check_token(request: Request) -> None:
        tok = request.headers.get("x-hg-token")
        if tok == "user-token":
            request.state.actor = "user"
            return
        if tok == "hive-token":
            request.state.actor = "hive"
            return
        raise HTTPException(status_code=401, detail="Invalid or missing coordinator token")

    def _require_user_actor(request: Request, detail: str) -> None:
        if getattr(request.state, "actor", state["actor"]) != "user":
            raise HTTPException(status_code=403, detail=detail)

    def _sign_plan_token(plan_digest: str, scope: str) -> str:
        return hmac.new(
            plan_key,
            f"f13-plan:{scope}:{plan_digest}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def _verify_plan_token(plan_digest: str, scope: str, token_val: str) -> bool:
        if not isinstance(token_val, str) or not token_val:
            return False
        expected = _sign_plan_token(plan_digest, scope)
        return hmac.compare_digest(expected, token_val)

    def _submit_t2_proposal(
        tool_id: str,
        effect_kind: str,
        why_plain: str,
        *,
        data_class: str = "P1",
        payload: dict[str, Any] | None = None,
        rule_id: str | None = None,
    ) -> dict[str, Any]:
        pid = f"f13-{tool_id}-{secrets.token_hex(6)}"
        row = {
            "id": pid,
            "source": f"tool:{tool_id}",
            "kind": "ask_approval",
            "risk_tier": 2,
            "data_class": data_class,
            "payload": dict(payload or {"effect_kind": effect_kind}),
            "decision": "awaiting_confirm",
            "provenance_id": len(proposals_store) + 1,
        }
        proposals_store[pid] = row
        return {
            "id": pid,
            "decision": "awaiting_confirm",
            "provenance_id": row["provenance_id"],
            "proposal": row,
        }

    def _verify_confirmed_t2_proposal(
        proposal_id: str,
        expected_tool_id: str,
        *,
        expected_digest: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(proposal_id, str) or not proposal_id.strip():
            raise PermissionError("T2 proposal_id is required")
        row = proposals_store.get(proposal_id.strip())
        if row is None:
            raise PermissionError(f"T2 proposal not found in Harmonia Membrane: {proposal_id}")
        if row.get("source") != f"tool:{expected_tool_id}":
            raise PermissionError(f"T2 proposal source mismatch: expected tool:{expected_tool_id}")
        if int(row.get("risk_tier", 0)) < 2:
            raise PermissionError("T2 proposal must have risk_tier >= 2")
        if row.get("decision") != "delivered":
            raise PermissionError(
                f"T2 proposal {proposal_id} has not been confirmed by user (state={row.get('decision')!r})"
            )
        if expected_digest is not None:
            bound = (row.get("payload") or {}).get("plan_sha256") or (row.get("payload") or {}).get("file_sha256")
            if not bound or not hmac.compare_digest(str(bound), str(expected_digest)):
                raise PermissionError("T2 proposal digest does not match requested target/plan")
        return row

    def _confirm_proposal(proposal_id: str) -> dict[str, Any]:
        row = proposals_store[proposal_id]
        row["decision"] = "delivered"
        return row

    ctx: dict[str, Any] = {
        "workspace_root": ws,
        "state_dir": state_dir,
        "check_origin": _check_origin,
        "check_token": _check_token,
        "require_user_actor": _require_user_actor,
        "is_guest": lambda: state["guest"],
        "is_stopped": lambda: state["stopped"],
        "submit_t2_proposal": _submit_t2_proposal,
        "verify_confirmed_t2_proposal": verify_t2_override or _verify_confirmed_t2_proposal,
        "sign_plan_token": _sign_plan_token,
        "verify_plan_token": _verify_plan_token,
        "get_profile_setting": lambda key, default=None: default,
        "offline_switch": lambda: state["offline"],
    }

    app = FastAPI()
    app.include_router(build_router(ctx))
    return app, {
        "state": state,
        "ws": ws,
        "state_dir": state_dir,
        "confirm_proposal": _confirm_proposal,
        "sign_plan_token": _sign_plan_token,
    }


# ---------------------------------------------------------------------------
# 1. Charter §12 Metadata, Reuse & Parallel Safety
# ---------------------------------------------------------------------------

def test_charter_registry_entry_and_reuse():
    assert ext.CHARTER_SECTION == "§12"
    assert ext.HANDSFREE_LEVEL == "H1"
    assert ext.DATA_CLASS_MAX == "P1"

    validated = validate_registry_entry(ext.REGISTRY_ENTRY)
    assert validated["id"] == "adapters_factory.f13_files_ext"
    assert validated["handsfree_level"] == "H1"
    assert validated["data_class_max"] == "P1"
    assert validated["emits_provenance"] is True
    assert validated["risk_tier"] == 1

    # Confirm retention.is_protected and retention.PROTECTED_TOKENS are reused directly
    assert ext.is_protected is retention.is_protected
    assert ext.PROTECTED_TOKENS is retention.PROTECTED_TOKENS

    # Confirm zero imports from parallel lanes in f13_files_ext.py
    src_path = Path(ext.__file__)
    tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
    forbidden_prefixes = ("scaffold.sandbox", "scaffold.learning", "scaffold.harmonia_channels")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(forbidden_prefixes)
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(forbidden_prefixes)


# ---------------------------------------------------------------------------
# 2. Protected-Asset Parity & Raw + Resolved Refusal
# ---------------------------------------------------------------------------

def test_protected_tokens_parity_with_windows_ops_and_projection_publisher():
    core_owner_assets = [
        "D:/MOM Inc./ledger.txt",
        "D:/MOM-Postiz/config.yaml",
        "D:/apps/alarm/schedule.json",
        "D:/owner-inputs-v2/notes.md",
        "D:/workout_scores/history.csv",
        "D:/b2/archive.bin",
        "D:/b3/backup.bin",
        "D:/b4/vault.bin",
    ]
    joined_tokens = " ".join(retention.PROTECTED_TOKENS)
    for tok in ("mom inc", "mom-postiz", "apps/alarm", "owner-inputs-v2", "workout_scores", "b2", "b3", "b4"):
        assert tok in joined_tokens

    for sample in core_owner_assets:
        assert retention.is_protected(sample) is True, f"retention missed {sample}"
        assert windows_ops.is_protected_path(sample) is True, f"windows_ops missed {sample}"
        assert projection_publisher.is_protected_path(sample) is True, f"projection_publisher missed {sample}"


@pytest.mark.parametrize(
    "bad_rel",
    [
        "MOM Inc./budget.txt",
        "MOM-Postiz/post.md",
        "apps/alarm/wake.json",
        "owner-inputs-v2/plan.txt",
        "workout_scores/day1.csv",
        "b2/item.bin",
        "b3/item.bin",
        "b4/item.bin",
        "nested/b2/deep.txt",
    ],
)
def test_protected_asset_refused_on_raw_path(tmp_path: Path, bad_rel: str):
    with pytest.raises(ext.ProtectedAssetError):
        ext.confine_file_op(bad_rel, tmp_path, write=False)
    with pytest.raises(ext.ProtectedAssetError):
        ext.confine_file_op(bad_rel, tmp_path, write=True)


def test_protected_asset_refused_on_resolved_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # Case A: workspace_root itself contains a protected folder -> resolved path triggers refusal
    protected_ws = tmp_path / "MOM Inc."
    protected_ws.mkdir()
    (protected_ws / "harmless.txt").write_text("secret", encoding="utf-8")
    with pytest.raises(ext.ProtectedAssetError):
        ext.confine_file_op("harmless.txt", protected_ws, must_exist=True, write=False)

    # Case B: raw path looks harmless ("alias.txt"), but resolved real path points into protected dir
    normal_ws = tmp_path / "normal_ws"
    normal_ws.mkdir()
    resolved_protected = normal_ws / "b2" / "vault.txt"
    resolved_protected.parent.mkdir(parents=True)
    resolved_protected.write_text("vault", encoding="utf-8")

    monkeypatch.setattr(ext, "confine_path", lambda *a, **k: resolved_protected)
    with pytest.raises(ext.ProtectedAssetError, match="resolved"):
        ext.confine_file_op("alias.txt", normal_ws, must_exist=True, write=True)


# ---------------------------------------------------------------------------
# 3. Hardened Confinement: Reserved Names, Trailing Dot/Space, 8.3, Hardlinks, Links
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad_name",
    [
        "CON",
        "con",
        "PRN",
        "AUX",
        "NUL",
        "COM1",
        "COM9",
        "LPT1",
        "LPT9",
        "CON.txt",
        "COM1.txt",
        "nul.tar.gz",
        "sub/LPT4.log",
        "sub/AUX.json",
        "CONIN$",
        "conin$.txt",
        "CONOUT$",
        "conout$.log",
        "COM\u00b9",
        "COM\u00b2.txt",
        "COM\u00b3",
        "LPT\u00b9",
        "LPT\u00b2.log",
        "LPT\u00b3",
        "sub/com\u00b9.dat",
    ],
)
def test_windows_reserved_device_names_rejected(tmp_path: Path, bad_name: str):
    with pytest.raises(ext.FilesExtError, match="reserved"):
        ext.confine_file_op(bad_name, tmp_path, write=True)
    with pytest.raises(ext.FilesExtError, match="reserved"):
        ext.confine_file_op(bad_name, tmp_path, write=False)


@pytest.mark.parametrize(
    "bad_name",
    [
        "invoice\u202egnp.exe",
        "dir/\u202afile.txt",
        "report\u2066hidden\u2069.pdf",
        "zero\u200bwidth.txt",
        "rtl\u200fmark.md",
        "\ufeffbom_name.txt",
    ],
)
def test_bidi_and_zero_width_spoofing_rejected(tmp_path: Path, bad_name: str):
    with pytest.raises(ext.FilesExtError, match="BiDi or zero-width"):
        ext.confine_file_op(bad_name, tmp_path, write=False)
    with pytest.raises(ext.FilesExtError, match="BiDi or zero-width"):
        ext.confine_file_op(bad_name, tmp_path, write=True)


@pytest.mark.parametrize(
    "bad_name",
    [
        "report.txt.",
        "report.txt ",
        "dir./file.txt",
        "dir /file.txt",
        "nested/trailing...",
        "nested/space   ",
    ],
)
def test_trailing_dot_and_space_rejected(tmp_path: Path, bad_name: str):
    with pytest.raises(ext.FilesExtError, match="trailing dot or space"):
        ext.confine_file_op(bad_name, tmp_path, write=True)


@pytest.mark.parametrize(
    "bad_name",
    [
        "MOMINC~1",
        "MOMINC~1/secret.txt",
        "PROGRA~1/app.exe",
        "sub/WORKOU~2.CSV",
        "SHORT~99/data.bin",
    ],
)
def test_83_short_name_bypass_rejected(tmp_path: Path, bad_name: str):
    with pytest.raises(ext.FilesExtError, match="8.3 short-name"):
        ext.confine_file_op(bad_name, tmp_path, write=False)


def test_traversal_unc_ads_and_symlink_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    for bad in ("../escape.txt", "a/../../escape.txt", r"\\server\share\x", "file.txt:ads", "a\x00b"):
        with pytest.raises(ext.FilesExtError):
            ext.confine_file_op(bad, tmp_path, write=False)

    # Simulate symlink/junction detection cleanly regardless of OS symlink privilege
    target = tmp_path / "linked.txt"
    target.write_text("x", encoding="utf-8")
    real_is_link = ext._is_link
    monkeypatch.setattr(ext, "_is_link", lambda p: True if Path(p) == target else real_is_link(p))
    with pytest.raises(ext.FilesExtError, match="symlink/junction"):
        ext.confine_file_op("linked.txt", tmp_path, must_exist=True, write=False)


def test_hardlink_read_write_overwrite_rename_sync_refused(tmp_path: Path):
    outside = tmp_path / "outside_secret.txt"
    outside.write_text("outside-secret-content", encoding="utf-8")
    ws = tmp_path / "ws"
    ws.mkdir()

    src = ws / "orig.txt"
    link = ws / "hardlink.txt"
    src.write_text("immutable-content", encoding="utf-8")
    os.link(src, link)
    assert os.lstat(link).st_nlink > 1

    # Hardlink pointing outside workspace also has st_nlink > 1
    escape_link = ws / "escape_hardlink.txt"
    os.link(outside, escape_link)
    assert os.lstat(escape_link).st_nlink > 1

    # Read confinement MUST fail with HardlinkRefusedError (Imp 4: both reads AND writes)
    with pytest.raises(ext.HardlinkRefusedError):
        ext.confine_file_op("hardlink.txt", ws, must_exist=True, write=False)
    with pytest.raises(ext.HardlinkRefusedError):
        ext.confine_file_op("escape_hardlink.txt", ws, must_exist=True, write=False)
    with pytest.raises(ext.HardlinkRefusedError):
        ext.safe_open_read("escape_hardlink.txt", ws)
    with pytest.raises(ext.HardlinkRefusedError):
        ext.file_checksum("escape_hardlink.txt", ws)
    with pytest.raises(ext.HardlinkRefusedError):
        ext.create_zip_archive(["escape_hardlink.txt"], "out.zip", ws)
    with pytest.raises(ext.HardlinkRefusedError):
        ext.create_tar_archive(["escape_hardlink.txt"], "out.tar", ws)

    # Write confinement MUST fail with HardlinkRefusedError
    with pytest.raises(ext.HardlinkRefusedError):
        ext.confine_file_op("hardlink.txt", ws, must_exist=True, write=True)

    # safe_write_bytes MUST refuse overwriting a hardlink
    with pytest.raises(ext.HardlinkRefusedError):
        ext.safe_write_bytes("hardlink.txt", b"tampered", ws)
    assert src.read_text(encoding="utf-8") == "immutable-content"

    # Batch rename apply MUST refuse renaming hardlinked files
    ren_dir = ws / "ren"
    ren_dir.mkdir()
    a = ren_dir / "item.txt"
    b = ws / "alias_outside_ren.txt"
    a.write_text("keep", encoding="utf-8")
    os.link(a, b)
    with pytest.raises(ext.HardlinkRefusedError):
        ext.plan_batch_rename("ren", ws, prefix="new_", apply=True)
    assert a.exists()

    # Folder sync MUST refuse reading OR overwriting a hardlinked file
    sync_src = ws / "sync_src"
    sync_dst = ws / "sync_dst"
    sync_src.mkdir()
    sync_dst.mkdir()
    (sync_src / "doc.txt").write_text("new-version", encoding="utf-8")
    anchor = ws / "anchor.txt"
    anchor.write_text("old-version", encoding="utf-8")
    os.link(anchor, sync_dst / "doc.txt")
    with pytest.raises(ext.HardlinkRefusedError):
        ext.plan_folder_sync("sync_src", "sync_dst", ws)


def test_safe_open_read_and_safe_write_bytes_roundtrip(tmp_path: Path):
    payload = b"hello atomic O_NOFOLLOW world\n\x00\xff"
    out = ext.safe_write_bytes("sub/data.bin", payload, tmp_path)
    assert out.is_file()
    assert ext.safe_open_read("sub/data.bin", tmp_path) == payload


# ---------------------------------------------------------------------------
# 4. Wrapped utility_suite Ops + Zip-Slip Defense
# ---------------------------------------------------------------------------

def test_wrapped_utility_suite_operations(tmp_path: Path):
    (tmp_path / "a.txt").write_text("line1\nline2\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("line1\nline2\n", encoding="utf-8")
    (tmp_path / "c.txt").write_text("line1\nline3\n", encoding="utf-8")

    cs = ext.file_checksum("a.txt", tmp_path)
    assert cs["digest"] == utility_suite.file_checksum("a.txt", tmp_path)["digest"]

    dups = ext.find_duplicates(".", tmp_path)
    assert dups["duplicate_group_count"] == 1
    assert dups["deleted_files"] == 0

    usage = ext.measure_folder_usage(".", tmp_path)
    assert usage["file_count"] == 3

    meta = ext.inspect_file_metadata("a.txt", tmp_path)
    assert meta["name"] == "a.txt"

    diff = ext.diff_text_files("a.txt", "c.txt", tmp_path)
    assert diff["identical"] is False
    assert diff["added_lines"] == 1
    assert diff["removed_lines"] == 1

    # Zip create & extract round-trip
    zres = ext.create_zip_archive(["a.txt", "c.txt"], "out/pack.zip", tmp_path)
    assert zres["member_count"] == 2
    xres = ext.extract_zip_archive("out/pack.zip", "unzipped", tmp_path)
    assert xres["extracted_count"] == 2
    assert (tmp_path / "unzipped" / "a.txt").read_text(encoding="utf-8") == "line1\nline2\n"

    # Batch rename dry-run default + apply
    rdir = tmp_path / "batch"
    rdir.mkdir()
    (rdir / "one.txt").write_text("1", encoding="utf-8")
    dry = ext.plan_batch_rename("batch", tmp_path, prefix="p_")
    assert dry["dry_run"] is True
    assert dry["applied"] is False
    assert (rdir / "one.txt").exists()
    applied = ext.plan_batch_rename("batch", tmp_path, prefix="p_", apply=True)
    assert applied["applied"] is True
    assert (rdir / "p_one.txt").exists()


def test_zip_slip_and_unsafe_zip_members_rejected(tmp_path: Path):
    # 1. Zip-Slip traversal
    bad_zip = tmp_path / "slip.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../escaped.txt", "pwned")
    with pytest.raises(ext.UnsafeArchiveMemberError):
        ext.extract_zip_archive("slip.zip", "out1", tmp_path)
    assert not (tmp_path / "escaped.txt").exists()

    # 2. Zip symlink entry
    sym_zip = tmp_path / "sym.zip"
    with zipfile.ZipFile(sym_zip, "w") as zf:
        zi = zipfile.ZipInfo("link.txt")
        zi.external_attr = (0o120777 << 16)
        zf.writestr(zi, "/etc/passwd")
    with pytest.raises(ext.UnsafeArchiveMemberError, match="symlink"):
        ext.extract_zip_archive("sym.zip", "out2", tmp_path)

    # 3. Zip targeting protected path
    prot_zip = tmp_path / "prot.zip"
    with zipfile.ZipFile(prot_zip, "w") as zf:
        zf.writestr("MOM Inc./overwrite.txt", "bad")
    with pytest.raises(ext.ProtectedAssetError):
        ext.extract_zip_archive("prot.zip", "out3", tmp_path)

    # 4. Zip targeting Windows reserved name
    res_zip = tmp_path / "reserved.zip"
    with zipfile.ZipFile(res_zip, "w") as zf:
        zf.writestr("COM1.txt", "bad")
    with pytest.raises(ext.FilesExtError, match="reserved"):
        ext.extract_zip_archive("reserved.zip", "out4", tmp_path)


# ---------------------------------------------------------------------------
# 5. Capability 1: browse_directory
# ---------------------------------------------------------------------------

def test_browse_directory_listing_search_and_protection(tmp_path: Path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "alpha_report.md").write_text("hi", encoding="utf-8")
    (tmp_path / "docs" / "beta_notes.txt").write_text("yo", encoding="utf-8")
    (tmp_path / "b2").mkdir()
    (tmp_path / "b2" / "secret.txt").write_text("hidden", encoding="utf-8")

    # Root listing omits protected 'b2' directory cleanly
    listing = ext.browse_directory(".", tmp_path)
    names = [e["name"] for e in listing["entries"]]
    assert "docs" in names
    assert "b2" not in names
    assert listing["skipped_unsafe_count"] >= 1

    # Query search finds nested match
    found = ext.browse_directory(".", tmp_path, query="alpha")
    assert found["count"] == 1
    assert found["entries"][0]["relative_path"] == "docs/alpha_report.md"

    # Direct browse into protected dir raises ProtectedAssetError
    with pytest.raises(ext.ProtectedAssetError):
        ext.browse_directory("b2", tmp_path)


# ---------------------------------------------------------------------------
# 6. Capability 2: TAR / TAR.GZ Create & Extract + Tar-Slip / Symlink / Bomb Defense
# ---------------------------------------------------------------------------

def test_tar_and_targz_roundtrip(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "hello.txt").write_text("hello tar", encoding="utf-8")
    (tmp_path / "src" / "bin.dat").write_bytes(b"\x01\x02\x03\x04")

    for arc_name in ("archives/pack.tar", "archives/pack.tar.gz"):
        cres = ext.create_tar_archive(["src/hello.txt", "src/bin.dat"], arc_name, tmp_path)
        assert cres["member_count"] == 2
        dest = "out_" + arc_name.replace("/", "_").replace(".", "_")
        eres = ext.extract_tar_archive(arc_name, dest, tmp_path)
        assert eres["extracted_count"] == 2
        assert (tmp_path / dest / "src" / "hello.txt").read_text(encoding="utf-8") == "hello tar"
        assert (tmp_path / dest / "src" / "bin.dat").read_bytes() == b"\x01\x02\x03\x04"


def test_tar_slip_symlink_hardlink_fifo_device_and_size_bomb_rejected(tmp_path: Path):
    def _build_tar(path: Path, mutator) -> None:
        with tarfile.open(path, "w:gz") as tf:
            mutator(tf)

    # 1. Tar-Slip '..' traversal (with a benign first file to verify pass-1 fail-closed writes NOTHING)
    slip = tmp_path / "slip.tar.gz"
    def _add_slip(tf: tarfile.TarFile) -> None:
        good = tarfile.TarInfo("good.txt")
        good.size = 2
        tf.addfile(good, io.BytesIO(b"ok"))
        bad = tarfile.TarInfo("../escape.txt")
        bad.size = 3
        tf.addfile(bad, io.BytesIO(b"pwn"))
    _build_tar(slip, _add_slip)
    with pytest.raises(ext.UnsafeArchiveMemberError):
        ext.extract_tar_archive("slip.tar.gz", "dest_slip", tmp_path)
    assert not (tmp_path / "dest_slip" / "good.txt").exists()
    assert not (tmp_path / "escape.txt").exists()

    # 2. Absolute path member
    abs_tar = tmp_path / "abs.tar.gz"
    def _add_abs(tf: tarfile.TarFile) -> None:
        ti = tarfile.TarInfo("/etc/shadow")
        ti.size = 1
        tf.addfile(ti, io.BytesIO(b"x"))
    _build_tar(abs_tar, _add_abs)
    with pytest.raises(ext.UnsafeArchiveMemberError):
        ext.extract_tar_archive("abs.tar.gz", "dest_abs", tmp_path)

    # 3. Symlink member
    sym_tar = tmp_path / "sym.tar.gz"
    def _add_sym(tf: tarfile.TarFile) -> None:
        ti = tarfile.TarInfo("evil_link")
        ti.type = tarfile.SYMTYPE
        ti.linkname = "/etc/passwd"
        tf.addfile(ti)
    _build_tar(sym_tar, _add_sym)
    with pytest.raises(ext.UnsafeArchiveMemberError, match="symlink"):
        ext.extract_tar_archive("sym.tar.gz", "dest_sym", tmp_path)

    # 4. Hardlink member
    lnk_tar = tmp_path / "lnk.tar.gz"
    def _add_lnk(tf: tarfile.TarFile) -> None:
        ti = tarfile.TarInfo("evil_hardlink")
        ti.type = tarfile.LNKTYPE
        ti.linkname = "other.txt"
        tf.addfile(ti)
    _build_tar(lnk_tar, _add_lnk)
    with pytest.raises(ext.UnsafeArchiveMemberError, match="hardlink"):
        ext.extract_tar_archive("lnk.tar.gz", "dest_lnk", tmp_path)

    # 5. FIFO & char device members
    fifo_tar = tmp_path / "fifo.tar.gz"
    def _add_fifo(tf: tarfile.TarFile) -> None:
        ti = tarfile.TarInfo("pipe")
        ti.type = tarfile.FIFOTYPE
        tf.addfile(ti)
    _build_tar(fifo_tar, _add_fifo)
    with pytest.raises(ext.UnsafeArchiveMemberError, match="FIFO"):
        ext.extract_tar_archive("fifo.tar.gz", "dest_fifo", tmp_path)

    dev_tar = tmp_path / "dev.tar.gz"
    def _add_dev(tf: tarfile.TarFile) -> None:
        ti = tarfile.TarInfo("null_dev")
        ti.type = tarfile.CHRTYPE
        tf.addfile(ti)
    _build_tar(dev_tar, _add_dev)
    with pytest.raises(ext.UnsafeArchiveMemberError, match="device"):
        ext.extract_tar_archive("dev.tar.gz", "dest_dev", tmp_path)

    # 6. Size bomb rejection
    bomb_tar = tmp_path / "bomb.tar.gz"
    def _add_bomb(tf: tarfile.TarFile) -> None:
        ti = tarfile.TarInfo("big.bin")
        data = b"A" * 4096
        ti.size = len(data)
        tf.addfile(ti, io.BytesIO(data))
    _build_tar(bomb_tar, _add_bomb)
    with pytest.raises(ext.UnsafeArchiveMemberError, match="size bomb"):
        ext.extract_tar_archive("bomb.tar.gz", "dest_bomb", tmp_path, max_member_bytes=1024)


# ---------------------------------------------------------------------------
# 7. Capability 3: Perceptual Duplicates (Pillow 8x8 dHash)
# ---------------------------------------------------------------------------

def test_perceptual_duplicates_matches_resized_and_recompressed_images(tmp_path: Path):
    photos = tmp_path / "photos"
    orig = photos / "orig.png"
    _make_patterned_image(orig, size=(256, 256), variant="a")

    # Resized PNG copy (different dimensions & byte hash)
    resized = photos / "resized.png"
    with Image.open(orig) as im:
        im.resize((96, 96)).save(resized, format="PNG", compress_level=9)

    # Recompressed JPEG copy
    recomp = photos / "recompressed.jpg"
    with Image.open(orig) as im:
        im.save(recomp, format="JPEG", quality=60)

    # Distinct image
    distinct = photos / "distinct.png"
    _make_patterned_image(distinct, size=(256, 256), variant="b")

    res = ext.find_perceptual_duplicates("photos", tmp_path, max_hamming=4)
    assert res["algorithm"] == "dhash_8x8_64bit"
    assert res["scanned_images"] == 4
    assert res["deleted_files"] == 0
    assert res["duplicate_group_count"] == 1

    group_paths = {f["relative_path"] for f in res["groups"][0]["files"]}
    assert group_paths == {"photos/orig.png", "photos/resized.png", "photos/recompressed.jpg"}
    assert "photos/distinct.png" not in group_paths


# ---------------------------------------------------------------------------
# 8. Capability 4: Dry-Run Folder Sync & T2 Proposal Gating
# ---------------------------------------------------------------------------

def test_folder_sync_dry_run_default_and_t2_gating(tmp_path: Path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    (src / "same.txt").write_text("identical", encoding="utf-8")
    (dst / "same.txt").write_text("identical", encoding="utf-8")
    (src / "changed.txt").write_text("v2", encoding="utf-8")
    (dst / "changed.txt").write_text("v1", encoding="utf-8")
    (src / "new.txt").write_text("fresh", encoding="utf-8")
    (dst / "extra.txt").write_text("keep-me", encoding="utf-8")

    # 1. Default dry-run preserves extraneous and does NOT mutate disk
    plan = ext.plan_folder_sync("src", "dst", tmp_path)
    assert plan["dry_run"] is True
    assert plan["applied"] is False
    assert plan["delete_extraneous"] is False
    assert plan["summary"] == {"copy": 1, "update": 1, "skip": 1, "delete": 0, "extraneous_preserved": 1}
    assert not (dst / "new.txt").exists()
    assert (dst / "changed.txt").read_text(encoding="utf-8") == "v1"

    # 2. delete_extraneous=True refused without T2 approval_proposal_id
    with pytest.raises(ext.ProposalRequiredError):
        ext.plan_folder_sync("src", "dst", tmp_path, delete_extraneous=True)

    # 3. apply_folder_sync_plan refused without explicit approved T2 proposal
    with pytest.raises(ext.ProposalRequiredError):
        ext.apply_folder_sync_plan(plan, tmp_path)
    with pytest.raises(ext.ProposalRequiredError):
        ext.apply_folder_sync_plan(plan, tmp_path, proposal_id="prop-1", proposal_approved=False)
    with pytest.raises(ext.ProposalRequiredError):
        ext.apply_folder_sync_plan(plan, tmp_path, proposal_id="prop-1", proposal_approved=True, proposal_tier=1)

    # 4. Tampered plan_sha256 refused
    tampered = dict(plan, plan_sha256="0" * 64)
    with pytest.raises(ext.FilesExtError, match="plan_sha256"):
        ext.apply_folder_sync_plan(tampered, tmp_path, proposal_id="prop-1", proposal_approved=True, proposal_tier=2)

    # 5. Approved T2 apply executes copy/update/skip and preserves extraneous
    applied = ext.apply_folder_sync_plan(
        plan, tmp_path, proposal_id="prop-t2-001", proposal_approved=True, proposal_tier=2
    )
    assert applied["applied"] is True
    assert applied["copied"] == 1
    assert applied["updated"] == 1
    assert applied["skipped"] == 1
    assert applied["deleted"] == 0
    assert (dst / "new.txt").read_text(encoding="utf-8") == "fresh"
    assert (dst / "changed.txt").read_text(encoding="utf-8") == "v2"
    assert (dst / "extra.txt").read_text(encoding="utf-8") == "keep-me"

    # 6. Approved delete_extraneous removes extraneous file
    del_plan = ext.plan_folder_sync(
        "src", "dst", tmp_path, delete_extraneous=True, approval_proposal_id="prop-t2-002"
    )
    assert del_plan["summary"]["delete"] == 1
    del_res = ext.apply_folder_sync_plan(
        del_plan, tmp_path, proposal_id="prop-t2-002", proposal_approved=True, proposal_tier=2
    )
    assert del_res["deleted"] == 1
    assert not (dst / "extra.txt").exists()


# ---------------------------------------------------------------------------
# 9. Capability 5: Restic Local-Only Adapter (Remote Refusal & Secret Redaction)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "remote_url",
    [
        "s3:s3.amazonaws.com/my-bucket",
        "rest:http://127.0.0.1:8000/",
        "sftp:user@host:/srv/restic",
        "rclone:gdrive:backups",
        "b2:bucketname:path",
        "gs:bucket:/repo",
        "azure:container:/repo",
    ],
)
def test_restic_refuses_remote_urls(tmp_path: Path, remote_url: str):
    (tmp_path / "data.txt").write_text("hello", encoding="utf-8")
    with pytest.raises(ext.FilesExtError, match="remote restic"):
        ext.plan_restic_backup(remote_url, ["data.txt"], tmp_path, vault_secret="top-secret-pw")


def test_restic_fail_closed_secret_redaction_and_restore_guards(tmp_path: Path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "memo.txt").write_text("preserve me", encoding="utf-8")
    missing_bin = tmp_path / "no_such_restic_binary"

    # Status fails closed cleanly with installed=False
    st = ext.restic_status(binary_override=missing_bin)
    assert st["installed"] is False
    assert st["local_only"] is True
    assert st["license"] == "BSD-2-Clause"

    # Backup plan redacts vault secret completely
    secret = "VAULT_SECRET_NEVER_ECHO_987654"
    bplan = ext.plan_restic_backup(
        "local_repo", ["docs"], tmp_path, vault_secret=secret, binary_override=missing_bin
    )
    assert bplan["installed"] is False
    assert bplan["status"] == "UNAVAILABLE"
    assert bplan["dry_run"] is True
    assert bplan["executed"] is False
    assert bplan["password_redacted"] == "<redacted>"
    assert secret not in json.dumps(bplan)
    assert all(secret not in arg for arg in bplan["command"])

    # Restore requires T2 proposal
    with pytest.raises(ext.ProposalRequiredError):
        ext.plan_restic_restore(
            "local_repo", "restore_new", "latest", tmp_path, vault_secret=secret, binary_override=missing_bin
        )

    # Restore refuses non-empty target directory
    non_empty = tmp_path / "existing_dir"
    non_empty.mkdir()
    (non_empty / "occupant.txt").write_text("occupied", encoding="utf-8")
    with pytest.raises(ext.FilesExtError, match="brand-new empty directory"):
        ext.plan_restic_restore(
            "local_repo",
            "existing_dir",
            "latest",
            tmp_path,
            vault_secret=secret,
            proposal_id="prop-r1",
            proposal_approved=True,
            proposal_tier=2,
            binary_override=missing_bin,
        )

    # Restore succeeds cleanly (fail-closed dry-run) targeting brand-new directory with secret redacted
    rplan = ext.plan_restic_restore(
        "local_repo",
        "restore_fresh",
        "abc12345",
        tmp_path,
        vault_secret=secret,
        proposal_id="prop-r2",
        proposal_approved=True,
        proposal_tier=2,
        binary_override=missing_bin,
    )
    assert rplan["installed"] is False
    assert rplan["target_is_new_empty"] is True
    assert secret not in json.dumps(rplan)


# ---------------------------------------------------------------------------
# 10. Capability 6: SMART Drive Health (Windows BLOCKED + Linux udisks2)
# ---------------------------------------------------------------------------

def test_smart_drive_health_windows_blocked_and_linux_dbus(monkeypatch: pytest.MonkeyPatch):
    win = ext.smart_drive_health(platform_override="win32")
    assert win["status"] == "BLOCKED"
    assert win["reason"] == "BLOCKED: needs grant (Windows SMART requires elevated privilege)"
    assert win["installed"] is False

    if sys.platform.startswith("win"):
        live_win = ext.smart_drive_health()
        assert live_win["status"] == "BLOCKED"
        assert live_win["reason"] == "BLOCKED: needs grant (Windows SMART requires elevated privilege)"

    # Linux without busctl fails closed with installed=False
    monkeypatch.setattr(ext.shutil, "which", lambda cmd: None)
    lin_missing = ext.smart_drive_health(platform_override="linux")
    assert lin_missing["installed"] is False
    assert lin_missing["status"] == "UNAVAILABLE"

    # Linux with mocked busctl udisks2 D-Bus JSON response
    sample_dbus = {
        "data": [
            {
                "/org/freedesktop/UDisks2/drives/NVMe0": {
                    "org.freedesktop.UDisks2.Drive": {
                        "Model": {"type": "s", "data": "MockSSD 1TB"},
                        "Serial": {"type": "s", "data": "SN-SECRET-123"},
                    },
                    "org.freedesktop.UDisks2.Drive.Ata": {
                        "SmartSupported": {"type": "b", "data": True},
                        "SmartEnabled": {"type": "b", "data": True},
                        "SmartFailing": {"type": "b", "data": False},
                        "SmartTemperature": {"type": "d", "data": 308.15},
                        "SmartPowerOnSeconds": {"type": "t", "data": 3600},
                    },
                }
            }
        ]
    }
    monkeypatch.setattr(ext.shutil, "which", lambda cmd: "/usr/bin/busctl" if cmd == "busctl" else None)
    monkeypatch.setattr(
        ext.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 0, stdout=json.dumps(sample_dbus), stderr=""),
    )
    lin_ok = ext.smart_drive_health(platform_override="linux")
    assert lin_ok["status"] == "OK"
    assert lin_ok["installed"] is True
    assert lin_ok["drive_count"] == 1
    assert lin_ok["drives"][0]["model"] == "MockSSD 1TB"
    assert lin_ok["drives"][0]["smart_failing"] is False
    assert "SN-SECRET-123" not in json.dumps(lin_ok)


# ---------------------------------------------------------------------------
# 11. Standalone FastAPI TestClient Router Tests (All 17 Endpoints + M3 / Guest / STOP)
# ---------------------------------------------------------------------------

def test_router_all_endpoints_and_security_gates(tmp_path: Path):
    app, env = _make_test_app(tmp_path)
    ws: Path = env["ws"]
    state = env["state"]

    # Seed workspace files
    (ws / "alpha.txt").write_text("hello\nworld\n", encoding="utf-8")
    (ws / "beta.txt").write_text("hello\nworld\n", encoding="utf-8")
    (ws / "gamma.txt").write_text("hello\nhive\n", encoding="utf-8")
    (ws / "sync_a").mkdir()
    (ws / "sync_b").mkdir()
    (ws / "sync_a" / "item.txt").write_text("payload-v1", encoding="utf-8")
    (ws / "ren").mkdir()
    (ws / "ren" / "doc.txt").write_text("rename-me", encoding="utf-8")
    _make_patterned_image(ws / "imgs" / "one.png", size=(128, 128), variant="a")
    with Image.open(ws / "imgs" / "one.png") as im:
        im.resize((64, 64)).save(ws / "imgs" / "two.png")

    client = TestClient(app)
    user_hdrs = {"x-hg-token": "user-token", "origin": "http://127.0.0.1:8765"}
    hive_hdrs = {"x-hg-token": "hive-token", "origin": "http://127.0.0.1:8765"}

    # Auth: missing token -> 401; bad origin -> 403
    assert client.get("/api/f13/files/status").status_code == 401
    assert client.get("/api/f13/files/status", headers={"x-hg-token": "user-token", "origin": "https://evil.example"}).status_code == 403

    # 1. GET /status
    r = client.get("/api/f13/files/status", headers=user_hdrs)
    assert r.status_code == 200
    assert r.json()["handsfree_level"] == "H1"
    assert r.json()["data_class_max"] == "P1"

    # 2. POST /browse
    r = client.post("/api/f13/files/browse", json={"rel_dir": "."}, headers=user_hdrs)
    assert r.status_code == 200
    assert r.json()["count"] >= 3

    # 3. POST /checksum
    r = client.post("/api/f13/files/checksum", json={"path": "alpha.txt"}, headers=user_hdrs)
    assert r.status_code == 200
    assert len(r.json()["digest"]) == 64

    # 4. POST /duplicates
    r = client.post("/api/f13/files/duplicates", json={"target_dir": "."}, headers=user_hdrs)
    assert r.status_code == 200
    assert r.json()["duplicate_group_count"] >= 1

    # 5. POST /perceptual-duplicates
    r = client.post("/api/f13/files/perceptual-duplicates", json={"folder": "imgs", "max_hamming": 4}, headers=user_hdrs)
    assert r.status_code == 200
    assert r.json()["duplicate_group_count"] == 1

    # 6. POST /usage
    r = client.post("/api/f13/files/usage", json={"target_dir": "."}, headers=user_hdrs)
    assert r.status_code == 200
    assert r.json()["file_count"] >= 5

    # 7. POST /metadata
    r = client.post("/api/f13/files/metadata", json={"path": "alpha.txt"}, headers=user_hdrs)
    assert r.status_code == 200
    assert r.json()["name"] == "alpha.txt"

    # 8. POST /diff
    r = client.post("/api/f13/files/diff", json={"path_a": "alpha.txt", "path_b": "gamma.txt"}, headers=user_hdrs)
    assert r.status_code == 200
    assert r.json()["identical"] is False

    # 9 & 10. POST /zip/create & /zip/extract
    r = client.post(
        "/api/f13/files/zip/create",
        json={"source_paths": ["alpha.txt"], "archive_path": "archives/a.zip"},
        headers=user_hdrs,
    )
    assert r.status_code == 200
    r = client.post(
        "/api/f13/files/zip/extract",
        json={"archive_path": "archives/a.zip", "destination_dir": "extracted_zip"},
        headers=user_hdrs,
    )
    assert r.status_code == 200
    assert r.json()["extracted_count"] == 1

    # 11 & 12. POST /tar/create & /tar/extract
    r = client.post(
        "/api/f13/files/tar/create",
        json={"source_paths": ["alpha.txt"], "archive_path": "archives/a.tar.gz"},
        headers=user_hdrs,
    )
    assert r.status_code == 200
    r = client.post(
        "/api/f13/files/tar/extract",
        json={"archive_path": "archives/a.tar.gz", "destination_dir": "extracted_tar"},
        headers=user_hdrs,
    )
    assert r.status_code == 200
    assert r.json()["extracted_count"] == 1

    # 13. POST /rename/plan (dry-run + apply)
    r = client.post(
        "/api/f13/files/rename/plan",
        json={"target_dir": "ren", "prefix": "ok_", "apply": False},
        headers=user_hdrs,
    )
    assert r.status_code == 200
    assert r.json()["dry_run"] is True
    r = client.post(
        "/api/f13/files/rename/plan",
        json={"target_dir": "ren", "prefix": "ok_", "apply": True},
        headers=user_hdrs,
    )
    assert r.status_code == 200
    assert r.json()["applied"] is True

    # 14 & 15. POST /sync/plan & /sync/apply (Keyed HMAC + Confirmed Membrane T2 required)
    plan_resp = client.post(
        "/api/f13/files/sync/plan",
        json={"src_dir": "sync_a", "dst_dir": "sync_b"},
        headers=user_hdrs,
    )
    assert plan_resp.status_code == 200
    sync_plan = plan_resp.json()
    assert sync_plan["dry_run"] is True
    assert sync_plan["plan_hmac"]
    assert sync_plan["proposal_id"]
    assert sync_plan["decision"] == "awaiting_confirm"

    # Unconfirmed T2 proposal (even with caller self-approval proposal_approved=True) -> 403
    assert client.post(
        "/api/f13/files/sync/apply",
        json={
            "plan": sync_plan,
            "proposal_id": sync_plan["proposal_id"],
            "plan_hmac": sync_plan["plan_hmac"],
            "proposal_approved": True,
        },
        headers=user_hdrs,
    ).status_code == 403

    # Confirm T2 proposal in Membrane -> 200
    env["confirm_proposal"](sync_plan["proposal_id"])
    apply_resp = client.post(
        "/api/f13/files/sync/apply",
        json={
            "plan": sync_plan,
            "proposal_id": sync_plan["proposal_id"],
            "plan_hmac": sync_plan["plan_hmac"],
            "proposal_tier": 2,
        },
        headers=user_hdrs,
    )
    assert apply_resp.status_code == 200
    assert apply_resp.json()["applied"] is True
    assert apply_resp.json()["proposal_verified"] is True
    assert (ws / "sync_b" / "item.txt").read_text(encoding="utf-8") == "payload-v1"

    # 16. POST /backup/plan (backup + secret redaction + restore T2 propose/confirm)
    secret = "ROUTER_SECRET_SHOULD_NEVER_LEAK"
    b_resp = client.post(
        "/api/f13/files/backup/plan",
        json={"mode": "backup", "repo_path": "restic_repo", "source_paths": ["alpha.txt"], "vault_secret": secret},
        headers=user_hdrs,
    )
    assert b_resp.status_code == 200
    assert secret not in b_resp.text

    # Restore propose returns awaiting_confirm + proposal_id
    r_prop = client.post(
        "/api/f13/files/backup/plan",
        json={
            "mode": "restore",
            "action": "propose",
            "repo_path": "restic_repo",
            "target_dir": "restore_dir",
            "snapshot_id": "latest",
            "vault_secret": secret,
        },
        headers=user_hdrs,
    )
    assert r_prop.status_code == 200
    assert r_prop.json()["decision"] == "awaiting_confirm"
    restore_pid = r_prop.json()["proposal_id"]
    assert restore_pid
    assert secret not in r_prop.text

    # Unconfirmed restore proposal -> 403
    assert client.post(
        "/api/f13/files/backup/plan",
        json={
            "mode": "restore",
            "repo_path": "restic_repo",
            "target_dir": "restore_dir",
            "snapshot_id": "latest",
            "vault_secret": secret,
            "proposal_id": restore_pid,
            "proposal_approved": True,
        },
        headers=user_hdrs,
    ).status_code == 403

    # Confirmed restore proposal -> 200
    env["confirm_proposal"](restore_pid)
    r_exec = client.post(
        "/api/f13/files/backup/plan",
        json={
            "mode": "restore",
            "repo_path": "restic_repo",
            "target_dir": "restore_dir",
            "snapshot_id": "latest",
            "vault_secret": secret,
            "proposal_id": restore_pid,
        },
        headers=user_hdrs,
    )
    assert r_exec.status_code == 200
    assert r_exec.json()["proposal_verified"] is True
    assert secret not in r_exec.text

    # 17. GET /smart
    smart_resp = client.get("/api/f13/files/smart", headers=user_hdrs)
    assert smart_resp.status_code == 200
    if sys.platform.startswith("win"):
        assert smart_resp.json()["status"] == "BLOCKED"

    # Protected path over HTTP -> 403
    assert client.post(
        "/api/f13/files/checksum",
        json={"path": "MOM Inc./secret.txt"},
        headers=user_hdrs,
    ).status_code == 403

    # --- Security Gates: M3 (403), Guest (403), STOP latched (423) ---
    mutating_calls = [
        ("/api/f13/files/zip/create", {"source_paths": ["alpha.txt"], "archive_path": "archives/m.zip"}),
        ("/api/f13/files/zip/extract", {"archive_path": "archives/a.zip", "destination_dir": "ext_m"}),
        ("/api/f13/files/tar/create", {"source_paths": ["alpha.txt"], "archive_path": "archives/m.tar"}),
        ("/api/f13/files/tar/extract", {"archive_path": "archives/a.tar.gz", "destination_dir": "ext_mt"}),
        ("/api/f13/files/rename/plan", {"target_dir": "ren", "prefix": "x_", "apply": True}),
        (
            "/api/f13/files/sync/apply",
            {
                "plan": sync_plan,
                "proposal_id": sync_plan["proposal_id"],
                "plan_hmac": sync_plan["plan_hmac"],
                "proposal_tier": 2,
            },
        ),
        (
            "/api/f13/files/backup/plan",
            {
                "mode": "restore",
                "repo_path": "restic_repo",
                "target_dir": "restore_dir",
                "snapshot_id": "latest",
                "vault_secret": secret,
                "proposal_id": restore_pid,
                "proposal_tier": 2,
            },
        ),
    ]

    # M3: HIVE actor refused (403)
    for url, payload in mutating_calls:
        res = client.post(url, json=payload, headers=hive_hdrs)
        assert res.status_code == 403, f"M3 failed on {url}: got {res.status_code}"

    # Guest mode refused (403)
    state["guest"] = True
    for url, payload in mutating_calls:
        res = client.post(url, json=payload, headers=user_hdrs)
        assert res.status_code == 403, f"Guest gate failed on {url}: got {res.status_code}"
    state["guest"] = False

    # STOP latched refused (423)
    state["stopped"] = True
    for url, payload in mutating_calls:
        res = client.post(url, json=payload, headers=user_hdrs)
        assert res.status_code == 423, f"STOP gate failed on {url}: got {res.status_code}"
    state["stopped"] = False


# ---------------------------------------------------------------------------
# 12. Wave 3 Security Hardening Regression Tests (B1, B2, Imp 3/4/5, Minor)
# ---------------------------------------------------------------------------

def test_sync_apply_rejects_forged_plan_hmac_and_unconfirmed_t2(tmp_path: Path):
    app, env = _make_test_app(tmp_path)
    ws: Path = env["ws"]
    (ws / "s1").mkdir()
    (ws / "s2").mkdir()
    (ws / "s1" / "f.txt").write_text("data", encoding="utf-8")
    (ws / "s2" / "precious.txt").write_text("do-not-delete", encoding="utf-8")

    client = TestClient(app)
    hdrs = {"x-hg-token": "user-token", "origin": "http://127.0.0.1:8765"}

    plan = client.post("/api/f13/files/sync/plan", json={"src_dir": "s1", "dst_dir": "s2"}, headers=hdrs).json()
    pid = plan["proposal_id"]
    valid_hmac = plan["plan_hmac"]
    assert plan["decision"] == "awaiting_confirm"

    # 1. Forged plan with caller-invented digest & fake HMAC -> 403
    forged_plan = dict(plan)
    forged_plan["actions"] = [
        {"op": "delete", "rel_path": "precious.txt", "src_sha256": None, "dst_sha256": None, "bytes": 13}
    ]
    forged_plan["delete_extraneous"] = True
    forged_plan["plan_sha256"] = ext.compute_sync_plan_digest(forged_plan)
    env["confirm_proposal"](pid)

    r_forged = client.post(
        "/api/f13/files/sync/apply",
        json={"plan": forged_plan, "proposal_id": pid, "plan_hmac": valid_hmac, "proposal_approved": True},
        headers=hdrs,
    )
    assert r_forged.status_code == 403
    assert (ws / "s2" / "precious.txt").exists()

    # 2. Tampered plan_hmac on legitimate plan -> 403
    r_bad_hmac = client.post(
        "/api/f13/files/sync/apply",
        json={"plan": plan, "proposal_id": pid, "plan_hmac": "0" * 64},
        headers=hdrs,
    )
    assert r_bad_hmac.status_code == 403
    assert not (ws / "s2" / "f.txt").exists()

    # 3. Fabricated proposal_id -> 403 (even with valid HMAC and proposal_approved=True)
    r_fake_pid = client.post(
        "/api/f13/files/sync/apply",
        json={"plan": plan, "proposal_id": "fabricated-t2-id", "plan_hmac": valid_hmac, "proposal_approved": True},
        headers=hdrs,
    )
    assert r_fake_pid.status_code == 403
    assert not (ws / "s2" / "f.txt").exists()

    # 4. Direct apply_folder_sync_plan with require_hmac_verifier refuses forged plan with PermissionError
    with pytest.raises(PermissionError, match="forged or tampered"):
        ext.apply_folder_sync_plan(
            forged_plan,
            ws,
            proposal_id=pid,
            proposal_approved=True,
            plan_hmac=valid_hmac,
            require_hmac_verifier=lambda digest, tok: False,
        )

    # 5. Valid HMAC + confirmed Membrane T2 proposal -> 200
    r_ok = client.post(
        "/api/f13/files/sync/apply",
        json={"plan": plan, "proposal_id": pid, "plan_hmac": valid_hmac},
        headers=hdrs,
    )
    assert r_ok.status_code == 200
    assert (ws / "s2" / "f.txt").read_text(encoding="utf-8") == "data"
    assert (ws / "s2" / "precious.txt").read_text(encoding="utf-8") == "do-not-delete"


def test_real_membrane_e2e_sync_apply_and_restore(tmp_path: Path):
    """End-to-end verification using real Membrane SQLite persistence + confirm_proposal."""
    from scaffold.harmonia.membrane import Membrane

    ws = tmp_path / "f13_workspace"
    ws.mkdir(parents=True, exist_ok=True)
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    db_path = state_dir / "harmonia.sqlite"
    plan_key = secrets.token_bytes(32)

    def _sign_plan(digest: str, scope: str) -> str:
        return hmac.new(plan_key, f"f13-plan:{scope}:{digest}".encode("utf-8"), hashlib.sha256).hexdigest()

    def _verify_plan(digest: str, scope: str, tok: str) -> bool:
        return isinstance(tok, str) and bool(tok) and hmac.compare_digest(_sign_plan(digest, scope), tok)

    def _submit_t2(
        tool_id: str,
        effect_kind: str,
        why_plain: str,
        *,
        data_class: str = "P1",
        payload: dict[str, Any] | None = None,
        rule_id: str | None = None,
    ) -> dict[str, Any]:
        mm = Membrane(db_path)
        try:
            pid = f"f13-{tool_id}-{secrets.token_hex(6)}"
            prop = {
                "id": pid,
                "source": f"tool:{tool_id}",
                "kind": "ask_approval",
                "interruption_class": "timely",
                "risk_tier": 2,
                "data_class": data_class,
                "payload": dict(payload or {"effect_kind": effect_kind}),
                "provenance": {
                    "why_plain": why_plain,
                    "rule_id": rule_id or f"f13.{tool_id}.t2",
                    "signals": [f"effect_kind:{effect_kind}", "risk_tier:2"],
                },
                "overrides": ["not_now", "stop"],
            }
            return mm.submit(prop, actor="user")
        finally:
            mm.close()

    def _verify_t2(
        proposal_id: str,
        expected_tool_id: str,
        *,
        expected_digest: str | None = None,
    ) -> dict[str, Any]:
        mm = Membrane(db_path)
        try:
            row = mm.get_proposal(proposal_id.strip())
        finally:
            mm.close()
        if row is None:
            raise PermissionError(f"T2 proposal not found: {proposal_id}")
        if row.get("source") != f"tool:{expected_tool_id}":
            raise PermissionError("T2 proposal source mismatch")
        if int(row.get("risk_tier", 0)) < 2:
            raise PermissionError("T2 proposal tier < 2")
        if row.get("decision") != "delivered":
            raise PermissionError(f"T2 proposal unconfirmed: {row.get('decision')!r}")
        if expected_digest is not None:
            bound = (row.get("payload") or {}).get("plan_sha256")
            if not bound or not hmac.compare_digest(str(bound), str(expected_digest)):
                raise PermissionError("T2 proposal digest mismatch")
        return row

    def _check_origin(request: Request) -> None:
        return None

    def _check_token(request: Request) -> None:
        if request.headers.get("x-hg-token") != "real-user-tok":
            raise HTTPException(status_code=401, detail="unauthorized")
        request.state.actor = "user"

    def _require_user(request: Request, detail: str) -> None:
        if getattr(request.state, "actor", None) != "user":
            raise HTTPException(status_code=403, detail=detail)

    app = FastAPI()
    app.include_router(
        build_router({
            "workspace_root": ws,
            "state_dir": state_dir,
            "check_origin": _check_origin,
            "check_token": _check_token,
            "require_user_actor": _require_user,
            "is_guest": lambda: False,
            "is_stopped": lambda: False,
            "submit_t2_proposal": _submit_t2,
            "verify_confirmed_t2_proposal": _verify_t2,
            "sign_plan_token": _sign_plan,
            "verify_plan_token": _verify_plan,
        })
    )
    client = TestClient(app)
    u_hdr = {"X-HG-Token": "real-user-tok"}

    (ws / "src_live").mkdir(parents=True, exist_ok=True)
    (ws / "dst_live").mkdir(parents=True, exist_ok=True)
    (ws / "src_live" / "hello.txt").write_text("verified-membrane", encoding="utf-8")

    # 1. Plan creates a real awaiting_confirm T2 proposal in Membrane + keyed HMAC
    plan_res = client.post(
        "/api/f13/files/sync/plan",
        json={"src_dir": "src_live", "dst_dir": "dst_live"},
        headers=u_hdr,
    )
    assert plan_res.status_code == 200, plan_res.text
    plan = plan_res.json()
    pid = plan["proposal_id"]
    assert pid
    assert plan["decision"] == "awaiting_confirm"
    assert plan["plan_hmac"]

    # Unconfirmed proposal -> 403 even with caller self-approval flag
    unconf = client.post(
        "/api/f13/files/sync/apply",
        json={"plan": plan, "proposal_id": pid, "plan_hmac": plan["plan_hmac"], "proposal_approved": True},
        headers=u_hdr,
    )
    assert unconf.status_code == 403

    # Confirm via real Membrane.confirm_proposal(read_back_confirmed=True)
    mm = Membrane(db_path)
    try:
        conf = mm.confirm_proposal(pid, actor="user", read_back_confirmed=True)
        assert conf["decision"] == "delivered"
    finally:
        mm.close()

    # Now sync/apply succeeds with 200!
    ok = client.post(
        "/api/f13/files/sync/apply",
        json={"plan": plan, "proposal_id": pid, "plan_hmac": plan["plan_hmac"]},
        headers=u_hdr,
    )
    assert ok.status_code == 200, ok.text
    assert (ws / "dst_live" / "hello.txt").read_text(encoding="utf-8") == "verified-membrane"

    # 2. Restic restore propose -> real awaiting_confirm -> confirm -> 200
    r_prop = client.post(
        "/api/f13/files/backup/plan",
        json={
            "mode": "restore",
            "action": "propose",
            "repo_path": "local_repo",
            "target_dir": "restore_live",
            "snapshot_id": "latest",
            "vault_secret": "E2E_VAULT_SECRET",
        },
        headers=u_hdr,
    )
    assert r_prop.status_code == 200, r_prop.text
    r_pid = r_prop.json()["proposal_id"]
    assert r_prop.json()["decision"] == "awaiting_confirm"
    assert "E2E_VAULT_SECRET" not in r_prop.text

    # Unconfirmed restore -> 403
    assert client.post(
        "/api/f13/files/backup/plan",
        json={
            "mode": "restore",
            "repo_path": "local_repo",
            "target_dir": "restore_live",
            "snapshot_id": "latest",
            "vault_secret": "E2E_VAULT_SECRET",
            "proposal_id": r_pid,
            "proposal_approved": True,
        },
        headers=u_hdr,
    ).status_code == 403

    # Confirm in real Membrane -> 200
    mm = Membrane(db_path)
    try:
        mm.confirm_proposal(r_pid, actor="user", read_back_confirmed=True)
    finally:
        mm.close()
    r_ok = client.post(
        "/api/f13/files/backup/plan",
        json={
            "mode": "restore",
            "repo_path": "local_repo",
            "target_dir": "restore_live",
            "snapshot_id": "latest",
            "vault_secret": "E2E_VAULT_SECRET",
            "proposal_id": r_pid,
        },
        headers=u_hdr,
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["proposal_verified"] is True
    assert "E2E_VAULT_SECRET" not in r_ok.text


def test_guest_and_hive_read_isolation_on_owner_workspace(tmp_path: Path):
    """Imp 5: Guest mode and HIVE actor are refused (403) on ALL workspace read routes; status/smart stay 200."""
    app, env = _make_test_app(tmp_path)
    ws: Path = env["ws"]
    state = env["state"]
    (ws / "owner_note.txt").write_text("private owner doc\n", encoding="utf-8")
    (ws / "owner_note2.txt").write_text("private owner doc 2\n", encoding="utf-8")
    (ws / "d1").mkdir()
    (ws / "d2").mkdir()

    client = TestClient(app)
    user_hdrs = {"x-hg-token": "user-token", "origin": "http://127.0.0.1:8765"}
    hive_hdrs = {"x-hg-token": "hive-token", "origin": "http://127.0.0.1:8765"}

    read_calls = [
        ("/api/f13/files/browse", {"rel_dir": "."}),
        ("/api/f13/files/checksum", {"path": "owner_note.txt"}),
        ("/api/f13/files/duplicates", {"target_dir": "."}),
        ("/api/f13/files/perceptual-duplicates", {"folder": "."}),
        ("/api/f13/files/usage", {"target_dir": "."}),
        ("/api/f13/files/metadata", {"path": "owner_note.txt"}),
        ("/api/f13/files/diff", {"path_a": "owner_note.txt", "path_b": "owner_note2.txt"}),
        ("/api/f13/files/rename/plan", {"target_dir": ".", "prefix": "p_", "apply": False}),
        ("/api/f13/files/sync/plan", {"src_dir": "d1", "dst_dir": "d2"}),
        (
            "/api/f13/files/backup/plan",
            {"mode": "backup", "repo_path": "repo", "source_paths": ["owner_note.txt"], "vault_secret": "s"},
        ),
    ]

    # HIVE actor refused (403) on every workspace read route
    for url, payload in read_calls:
        r = client.post(url, json=payload, headers=hive_hdrs)
        assert r.status_code == 403, f"HIVE read isolation failed on {url}: got {r.status_code}"

    # Guest mode refused (403) on every workspace read route
    state["guest"] = True
    for url, payload in read_calls:
        r = client.post(url, json=payload, headers=user_hdrs)
        assert r.status_code == 403, f"Guest read isolation failed on {url}: got {r.status_code}"

    # Status probes remain accessible (200) for both guest and HIVE with valid token
    assert client.get("/api/f13/files/status", headers=user_hdrs).status_code == 200
    assert client.get("/api/f13/files/smart", headers=user_hdrs).status_code == 200
    state["guest"] = False
    assert client.get("/api/f13/files/status", headers=hive_hdrs).status_code == 200
    assert client.get("/api/f13/files/smart", headers=hive_hdrs).status_code == 200

    # Auth runs BEFORE _read_json_body on /rename/plan and /backup/plan (invalid JSON without token -> 401, not 400)
    assert client.post("/api/f13/files/rename/plan", content=b"{bad json").status_code == 401
    assert client.post("/api/f13/files/backup/plan", content=b"{bad json").status_code == 401


def test_corrupt_archives_bad_params_and_hardlink_http_status_codes(tmp_path: Path):
    """Minor hardening + Imp 4 HTTP mapping: BadZipFile/TarError/non-int -> 400 (never 500); hardlink read -> 403."""
    app, env = _make_test_app(tmp_path)
    ws: Path = env["ws"]
    client = TestClient(app)
    hdrs = {"x-hg-token": "user-token", "origin": "http://127.0.0.1:8765"}

    # Corrupt zip -> HTTP 400 (NOT 500)
    (ws / "corrupt.zip").write_bytes(b"not-a-valid-zip-archive-at-all")
    r_zip = client.post(
        "/api/f13/files/zip/extract",
        json={"archive_path": "corrupt.zip", "destination_dir": "out_zip"},
        headers=hdrs,
    )
    assert r_zip.status_code == 400

    # Corrupt tar.gz -> HTTP 400 (NOT 500)
    (ws / "corrupt.tar.gz").write_bytes(b"not-a-valid-gzip-tar")
    r_tar = client.post(
        "/api/f13/files/tar/extract",
        json={"archive_path": "corrupt.tar.gz", "destination_dir": "out_tar"},
        headers=hdrs,
    )
    assert r_tar.status_code == 400

    # Non-int body fields -> HTTP 400 (NOT 500)
    assert client.post(
        "/api/f13/files/browse",
        json={"rel_dir": ".", "max_entries": "not-an-int"},
        headers=hdrs,
    ).status_code == 400
    assert client.post(
        "/api/f13/files/sync/apply",
        json={"plan": {"src_dir": "a", "dst_dir": "b", "actions": []}, "proposal_id": "p1", "proposal_tier": "bad"},
        headers=hdrs,
    ).status_code == 400

    # Hardlink read over HTTP -> 403
    outside = tmp_path / "host_secret.txt"
    outside.write_text("top-secret", encoding="utf-8")
    os.link(outside, ws / "leaked_link.txt")
    assert client.post(
        "/api/f13/files/checksum",
        json={"path": "leaked_link.txt"},
        headers=hdrs,
    ).status_code == 403


def test_case_collision_zip_and_tar_rejected_and_safe_extraction_mechanisms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Minor hardening: case-insensitive collision rejection, zip uses safe_write_bytes, tar streams tf.next()."""
    # 1. Case-insensitive duplicate in ZIP -> UnsafeArchiveMemberError
    dup_zip = tmp_path / "case_dup.zip"
    with zipfile.ZipFile(dup_zip, "w") as zf:
        zf.writestr("Report.txt", "first")
        zf.writestr("report.txt", "second")
    with pytest.raises(ext.UnsafeArchiveMemberError, match="case-insensitive duplicate"):
        ext.extract_zip_archive("case_dup.zip", "out_dup_zip", tmp_path)
    assert not (tmp_path / "out_dup_zip").exists()

    # 2. Case-insensitive duplicate in TAR -> UnsafeArchiveMemberError
    dup_tar = tmp_path / "case_dup.tar.gz"
    with tarfile.open(dup_tar, "w:gz") as tf:
        for name, body in (("Notes/Item.txt", b"one"), ("notes/item.txt", b"two")):
            ti = tarfile.TarInfo(name)
            ti.size = len(body)
            tf.addfile(ti, io.BytesIO(body))
    with pytest.raises(ext.UnsafeArchiveMemberError, match="case-insensitive duplicate"):
        ext.extract_tar_archive("case_dup.tar.gz", "out_dup_tar", tmp_path)
    assert not (tmp_path / "out_dup_tar").exists()

    # 3. extract_zip_archive writes via safe_write_bytes (NOT utility_suite.extract_zip_archive)
    good_zip = tmp_path / "good.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("sub/file.txt", "safe-bytes")

    called_safe_write: list[Path] = []
    real_safe_write = ext.safe_write_bytes

    def _spy_safe_write(path, data, workspace_root):
        called_safe_write.append(Path(path))
        return real_safe_write(path, data, workspace_root)

    monkeypatch.setattr(ext, "safe_write_bytes", _spy_safe_write)
    monkeypatch.setattr(
        utility_suite,
        "extract_zip_archive",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("utility_suite.extract_zip_archive must not be used")),
    )
    zres = ext.extract_zip_archive("good.zip", "out_safe_zip", tmp_path)
    assert zres["extracted_count"] == 1
    assert len(called_safe_write) == 1
    assert (tmp_path / "out_safe_zip" / "sub" / "file.txt").read_text(encoding="utf-8") == "safe-bytes"

    # 4. extract_tar_archive streams via tf.next() and NEVER calls tf.getmembers()
    good_tar = tmp_path / "good.tar.gz"
    with tarfile.open(good_tar, "w:gz") as tf:
        ti = tarfile.TarInfo("streamed/ok.txt")
        ti.size = 7
        tf.addfile(ti, io.BytesIO(b"stream!"))

    monkeypatch.setattr(
        tarfile.TarFile,
        "getmembers",
        lambda self: (_ for _ in ()).throw(AssertionError("tf.getmembers() must never be called")),
    )
    tres = ext.extract_tar_archive("good.tar.gz", "out_stream_tar", tmp_path)
    assert tres["extracted_count"] == 1
    assert (tmp_path / "out_stream_tar" / "streamed" / "ok.txt").read_text(encoding="utf-8") == "stream!"
