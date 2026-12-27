"""Focus 13 Wave 3 — Lane 1 Coordinator Router: Files & Preservation Desk.

Mounts under prefix="/api/f13/files" via build_router(ctx).
Every endpoint enforces Origin + Token authentication:
- Status probes (GET /status, GET /smart): Origin + Token auth.
- Owner workspace reads: Origin + Token + Guest seal (403) + Charter M3 user-actor only (403).
- Mutating operations: Origin + Token + Immediate STOP latch (423) + Guest seal (403) + M3 (403).
- Sync apply & restic restore: Keyed server-side plan HMAC + real Harmonia Membrane T2 confirmation
  (ZERO caller self-approval).
"""
from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path
import tarfile
from typing import Any
import zipfile
import zlib

from fastapi import APIRouter, HTTPException, Request

from scaffold.adapters_factory.f13_files_ext import (
    CHARTER_SECTION,
    DATA_CLASS_MAX,
    HANDSFREE_LEVEL,
    REGISTRY_ENTRY,
    FilesExtError,
    HardlinkRefusedError,
    ProposalRequiredError,
    ProtectedAssetError,
    UnsafeArchiveMemberError,
    apply_folder_sync_plan,
    browse_directory,
    compute_sync_plan_digest,
    create_tar_archive,
    create_zip_archive,
    diff_text_files,
    extract_tar_archive,
    extract_zip_archive,
    file_checksum,
    find_duplicates,
    find_perceptual_duplicates,
    inspect_file_metadata,
    measure_folder_usage,
    plan_batch_rename,
    plan_folder_sync,
    plan_restic_backup,
    plan_restic_restore,
    restic_status,
    smart_drive_health,
    validate_restic_restore_params,
    validate_vault_secret,
)
from scaffold.adapters_factory.media_paths import UnsafeMediaPathError
from scaffold.adapters_factory.utility_suite import UnsafeUtilityPathError


def _resolve_callable_or_val(val: Any, default: Any = None) -> Any:
    if val is None:
        return default
    return val() if callable(val) else val


async def _read_json_body(request: Request, *, allow_empty: bool = False) -> dict[str, Any]:
    raw = await request.body()
    if not raw or not raw.strip():
        if allow_empty:
            return {}
        raise HTTPException(status_code=400, detail="JSON request body required")
    try:
        parsed = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid JSON body: {exc}") from exc
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=400, detail="JSON body must be an object")
    return parsed


def _map_file_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, (ProtectedAssetError, HardlinkRefusedError, ProposalRequiredError, PermissionError)):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(
        exc,
        (
            UnsafeArchiveMemberError,
            FilesExtError,
            UnsafeUtilityPathError,
            UnsafeMediaPathError,
            zipfile.BadZipFile,
            tarfile.TarError,
            zlib.error,
            EOFError,
            FileExistsError,
            ValueError,
            TypeError,
            OSError,
        ),
    ):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=f"files desk error: {type(exc).__name__}")


def build_router(ctx: dict[str, Any]) -> APIRouter:
    """Build the Focus 13 Files & Preservation Desk APIRouter (prefix=/api/f13/files)."""
    router = APIRouter(prefix="/api/f13/files", tags=["f13-files"])

    check_origin = ctx["check_origin"]
    check_token = ctx["check_token"]
    require_user_actor = ctx["require_user_actor"]
    is_guest = ctx["is_guest"]
    is_stopped = ctx["is_stopped"]
    submit_t2_proposal = ctx.get("submit_t2_proposal")
    verify_confirmed_t2_proposal = ctx.get("verify_confirmed_t2_proposal")
    sign_plan_token = ctx.get("sign_plan_token")
    verify_plan_token = ctx.get("verify_plan_token")
    get_profile_setting = ctx.get("get_profile_setting")

    def _workspace_root() -> Path:
        root_val = _resolve_callable_or_val(ctx.get("workspace_root"))
        if root_val is None:
            raise HTTPException(status_code=500, detail="workspace_root not configured")
        return Path(root_val)

    def _auth(request: Request) -> None:
        check_origin(request)
        check_token(request)

    def _guard_user_read(request: Request, detail: str) -> None:
        _auth(request)
        if bool(_resolve_callable_or_val(is_guest, default=False)):
            raise HTTPException(
                status_code=403,
                detail="Guest mode active: owner workspace file reads are refused",
            )
        require_user_actor(request, detail)

    def _guard_mutating(request: Request, detail: str) -> None:
        _auth(request)
        if bool(_resolve_callable_or_val(is_stopped, default=False)):
            raise HTTPException(
                status_code=423,
                detail="STOP latched: mutating file operations are halted",
            )
        if bool(_resolve_callable_or_val(is_guest, default=False)):
            raise HTTPException(
                status_code=403,
                detail="Guest mode active: mutating file operations are refused",
            )
        require_user_actor(request, detail)

    @router.get("/status")
    def f13_files_status(request: Request) -> dict[str, Any]:
        _auth(request)
        root = _workspace_root()
        state_dir = _resolve_callable_or_val(ctx.get("state_dir"))
        offline = bool(_resolve_callable_or_val(ctx.get("offline_switch"), default=True))
        max_browse = None
        if callable(get_profile_setting):
            try:
                max_browse = get_profile_setting("f13_files_max_entries", 500)
            except TypeError:
                max_browse = get_profile_setting("f13_files_max_entries")
        return {
            "ok": True,
            "module": "adapters_factory.f13_files_ext",
            "charter_section": CHARTER_SECTION,
            "handsfree_level": HANDSFREE_LEVEL,
            "data_class_max": DATA_CLASS_MAX,
            "registry_entry": REGISTRY_ENTRY,
            "workspace_root": str(root),
            "state_dir": str(state_dir) if state_dir is not None else None,
            "offline_switch": offline,
            "guest_active": bool(_resolve_callable_or_val(is_guest, default=False)),
            "stop_latched": bool(_resolve_callable_or_val(is_stopped, default=False)),
            "max_browse_entries": max_browse if max_browse is not None else 500,
            "restic": restic_status(),
            "smart": smart_drive_health(),
        }

    @router.post("/browse")
    async def f13_files_browse(request: Request) -> dict[str, Any]:
        _guard_user_read(request, "M3: only user may browse owner workspace")
        body = await _read_json_body(request, allow_empty=True)
        try:
            return browse_directory(
                body.get("rel_dir", "."),
                _workspace_root(),
                query=body.get("query"),
                max_entries=int(body.get("max_entries", 500)),
            )
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/checksum")
    async def f13_files_checksum(request: Request) -> dict[str, Any]:
        _guard_user_read(request, "M3: only user may checksum owner workspace files")
        body = await _read_json_body(request)
        try:
            return file_checksum(
                body.get("path"),
                _workspace_root(),
                algorithm=str(body.get("algorithm", "sha256")),
            )
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/duplicates")
    async def f13_files_duplicates(request: Request) -> dict[str, Any]:
        _guard_user_read(request, "M3: only user may scan duplicates in owner workspace")
        body = await _read_json_body(request, allow_empty=True)
        try:
            return find_duplicates(body.get("target_dir", "."), _workspace_root())
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/perceptual-duplicates")
    async def f13_files_perceptual_duplicates(request: Request) -> dict[str, Any]:
        _guard_user_read(request, "M3: only user may scan perceptual duplicates in owner workspace")
        body = await _read_json_body(request, allow_empty=True)
        try:
            return find_perceptual_duplicates(
                body.get("folder", "."),
                _workspace_root(),
                max_hamming=int(body.get("max_hamming", 4)),
            )
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/usage")
    async def f13_files_usage(request: Request) -> dict[str, Any]:
        _guard_user_read(request, "M3: only user may measure owner workspace usage")
        body = await _read_json_body(request, allow_empty=True)
        try:
            return measure_folder_usage(body.get("target_dir", "."), _workspace_root())
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/metadata")
    async def f13_files_metadata(request: Request) -> dict[str, Any]:
        _guard_user_read(request, "M3: only user may inspect owner workspace file metadata")
        body = await _read_json_body(request)
        try:
            return inspect_file_metadata(body.get("path"), _workspace_root())
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/diff")
    async def f13_files_diff(request: Request) -> dict[str, Any]:
        _guard_user_read(request, "M3: only user may diff owner workspace files")
        body = await _read_json_body(request)
        try:
            return diff_text_files(
                body.get("path_a"),
                body.get("path_b"),
                _workspace_root(),
                context_lines=int(body.get("context_lines", 3)),
            )
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/zip/create")
    async def f13_files_zip_create(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may create zip archives")
        body = await _read_json_body(request)
        try:
            source_paths = body.get("source_paths")
            if not isinstance(source_paths, list):
                raise HTTPException(status_code=400, detail="source_paths must be a list")
            return create_zip_archive(source_paths, body.get("archive_path"), _workspace_root())
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/zip/extract")
    async def f13_files_zip_extract(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may extract zip archives")
        body = await _read_json_body(request)
        try:
            return extract_zip_archive(
                body.get("archive_path"),
                body.get("destination_dir"),
                _workspace_root(),
            )
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/tar/create")
    async def f13_files_tar_create(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may create tar archives")
        body = await _read_json_body(request)
        try:
            source_paths = body.get("source_paths")
            if not isinstance(source_paths, list):
                raise HTTPException(status_code=400, detail="source_paths must be a list")
            return create_tar_archive(source_paths, body.get("archive_path"), _workspace_root())
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/tar/extract")
    async def f13_files_tar_extract(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may extract tar archives")
        body = await _read_json_body(request)
        try:
            return extract_tar_archive(
                body.get("archive_path"),
                body.get("destination_dir"),
                _workspace_root(),
            )
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/rename/plan")
    async def f13_files_rename_plan(request: Request) -> dict[str, Any]:
        _guard_user_read(request, "M3: only user may plan batch rename")
        body = await _read_json_body(request)
        apply_flag = bool(body.get("apply", False))
        if apply_flag:
            _guard_mutating(request, "M3: only user may apply batch rename")
        try:
            return plan_batch_rename(
                body.get("target_dir", "."),
                _workspace_root(),
                prefix=str(body.get("prefix", "")),
                suffix=str(body.get("suffix", "")),
                replace_from=str(body.get("replace_from", "")),
                replace_to=str(body.get("replace_to", "")),
                glob=str(body.get("glob", "*")),
                apply=apply_flag,
            )
        except Exception as exc:
            raise _map_file_error(exc) from exc

    def _restore_plan_digest(validated: dict[str, Any]) -> str:
        canonical = json.dumps(
            {
                "repo_path": validated["repo_path"],
                "target_dir": validated["target_dir"],
                "snapshot_id": validated["snapshot_id"],
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @router.post("/sync/plan")
    async def f13_files_sync_plan(request: Request) -> dict[str, Any]:
        _guard_user_read(request, "M3: only user may plan folder sync")
        if bool(_resolve_callable_or_val(is_stopped, default=False)):
            raise HTTPException(
                status_code=423,
                detail="STOP latched; sync/plan cannot submit proposals while stopped",
            )
        body = await _read_json_body(request)
        try:
            plan = plan_folder_sync(
                body.get("src_dir"),
                body.get("dst_dir"),
                _workspace_root(),
                delete_extraneous=bool(body.get("delete_extraneous", False)),
                approval_proposal_id=body.get("approval_proposal_id"),
            )
            if callable(sign_plan_token):
                plan["plan_hmac"] = sign_plan_token(plan["plan_sha256"], "f13.sync")
            request_t2 = bool(body.get("request_t2", False))
            if (request_t2 or len(plan.get("actions", [])) > 0) and callable(submit_t2_proposal):
                t2_res = submit_t2_proposal(
                    "f13_files_sync",
                    "local_write",
                    "Confirm local folder sync plan after read-back.",
                    data_class="P1",
                    payload={
                        "plan_sha256": plan["plan_sha256"],
                        "action_count": len(plan["actions"]),
                        "delete_extraneous": bool(plan.get("delete_extraneous", False)),
                    },
                )
                if inspect.isawaitable(t2_res):
                    t2_res = await t2_res
                if isinstance(t2_res, dict):
                    plan["proposal_id"] = t2_res.get("id") or t2_res.get("proposal_id")
                    plan["decision"] = t2_res.get("decision", "awaiting_confirm")
                    if "provenance_id" in t2_res:
                        plan["provenance_id"] = t2_res["provenance_id"]
            return plan
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/sync/apply")
    async def f13_files_sync_apply(request: Request) -> dict[str, Any]:
        _guard_mutating(request, "M3: only user may apply folder sync")
        body = await _read_json_body(request)
        try:
            plan = body.get("plan")
            if not isinstance(plan, dict):
                raise HTTPException(status_code=400, detail="plan dict is required")

            raw_pid = body.get("proposal_id") if "proposal_id" in body else plan.get("proposal_id")
            if not isinstance(raw_pid, str) or not raw_pid.strip():
                raise HTTPException(
                    status_code=403,
                    detail="sync/apply requires a confirmed Harmonia Membrane T2 proposal_id",
                )
            proposal_id = raw_pid.strip()
            proposal_tier = int(body.get("proposal_tier", 2))
            if proposal_tier < 2:
                raise HTTPException(
                    status_code=403,
                    detail=f"sync/apply requires proposal_tier >= 2, got {proposal_tier}",
                )

            plan_hmac = body.get("plan_hmac") if "plan_hmac" in body else plan.get("plan_hmac")
            recomputed = compute_sync_plan_digest(plan)
            if "plan_sha256" in plan and plan.get("plan_sha256") != recomputed:
                raise HTTPException(
                    status_code=403,
                    detail="forged or tampered sync plan (digest mismatch)",
                )

            if not callable(verify_plan_token):
                raise HTTPException(
                    status_code=403,
                    detail="sync plan HMAC verifier not configured (fail-closed)",
                )
            if (
                not isinstance(plan_hmac, str)
                or not plan_hmac.strip()
                or not verify_plan_token(recomputed, "f13.sync", plan_hmac)
            ):
                raise HTTPException(
                    status_code=403,
                    detail="forged or tampered sync plan",
                )

            if not callable(verify_confirmed_t2_proposal):
                raise HTTPException(
                    status_code=403,
                    detail="Harmonia Membrane T2 proposal verifier not configured (fail-closed)",
                )
            verified_row = verify_confirmed_t2_proposal(
                proposal_id,
                "f13_files_sync",
                expected_digest=recomputed,
            )
            if inspect.isawaitable(verified_row):
                verified_row = await verified_row

            res = apply_folder_sync_plan(
                plan,
                _workspace_root(),
                proposal_id=proposal_id,
                proposal_approved=True,
                proposal_tier=proposal_tier,
                plan_hmac=plan_hmac,
                require_hmac_verifier=lambda digest, tok: bool(verify_plan_token(digest, "f13.sync", tok)),
                t2_proposal_verifier=lambda pid, digest: verified_row,
            )
            res["proposal_verified"] = True
            if isinstance(verified_row, dict) and "decision" in verified_row:
                res["proposal_decision"] = verified_row["decision"]
            return res
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.post("/backup/plan")
    async def f13_files_backup_plan(request: Request) -> dict[str, Any]:
        _guard_user_read(request, "M3: only user may plan backup or restore")
        body = await _read_json_body(request)
        try:
            mode = str(body.get("mode", "backup")).strip().lower()
            if mode == "backup":
                source_paths = body.get("source_paths")
                if not isinstance(source_paths, list):
                    raise HTTPException(status_code=400, detail="source_paths must be a list")
                return plan_restic_backup(
                    body.get("repo_path"),
                    source_paths,
                    _workspace_root(),
                    vault_secret=body.get("vault_secret"),
                )
            if mode == "restore":
                _guard_mutating(request, "M3: only user may plan T2 restic restore")
                action = str(body.get("action", "")).strip().lower()
                raw_pid = body.get("proposal_id")
                if action == "propose" or raw_pid is None or (isinstance(raw_pid, str) and not raw_pid.strip()):
                    validated = validate_restic_restore_params(
                        body.get("repo_path"),
                        body.get("target_dir"),
                        str(body.get("snapshot_id", "")),
                        _workspace_root(),
                    )
                    restore_digest = _restore_plan_digest(validated)
                    if not callable(submit_t2_proposal):
                        raise HTTPException(
                            status_code=403,
                            detail="Harmonia Membrane T2 proposal submitter not configured (fail-closed)",
                        )
                    t2_res = submit_t2_proposal(
                        "f13_files_restore",
                        "local_write",
                        "Confirm local restic restore plan after read-back.",
                        data_class="P1",
                        payload={
                            "plan_sha256": restore_digest,
                            "repo_path": validated["repo_path"],
                            "target_dir": validated["target_dir"],
                            "snapshot_id": validated["snapshot_id"],
                        },
                    )
                    if inspect.isawaitable(t2_res):
                        t2_res = await t2_res
                    pid = (t2_res.get("id") or t2_res.get("proposal_id")) if isinstance(t2_res, dict) else None
                    decision = (
                        t2_res.get("decision", "awaiting_confirm")
                        if isinstance(t2_res, dict)
                        else "awaiting_confirm"
                    )
                    return {
                        "mode": "restore",
                        "dry_run": True,
                        "executed": False,
                        "decision": decision,
                        "proposal_id": pid,
                        "plan_sha256": restore_digest,
                        "provenance_id": t2_res.get("provenance_id") if isinstance(t2_res, dict) else None,
                        "repo_path": validated["repo_path"],
                        "target_dir": validated["target_dir"],
                        "snapshot_id": validated["snapshot_id"],
                        "password_redacted": "<redacted>",
                        "emits_provenance": True,
                    }

                if not isinstance(raw_pid, str):
                    raise HTTPException(status_code=403, detail="invalid T2 proposal_id")
                proposal_id = raw_pid.strip()
                if not callable(verify_confirmed_t2_proposal):
                    raise HTTPException(
                        status_code=403,
                        detail="Harmonia Membrane T2 proposal verifier not configured (fail-closed)",
                    )
                # Validate all caller inputs BEFORE consuming the confirmed T2 proposal
                raw_tier = body.get("proposal_tier", 2)
                if isinstance(raw_tier, bool):
                    raise ValueError("proposal_tier must be an integer")
                proposal_tier = int(raw_tier)
                if proposal_tier < 2:
                    raise HTTPException(
                        status_code=403,
                        detail=f"restic restore requires proposal_tier >= 2, got {proposal_tier}",
                    )
                validate_vault_secret(body.get("vault_secret"))
                validated = validate_restic_restore_params(
                    body.get("repo_path"),
                    body.get("target_dir"),
                    str(body.get("snapshot_id", "")),
                    _workspace_root(),
                )
                restore_digest = _restore_plan_digest(validated)
                verified_row = verify_confirmed_t2_proposal(
                    proposal_id,
                    "f13_files_restore",
                    expected_digest=restore_digest,
                )
                if inspect.isawaitable(verified_row):
                    verified_row = await verified_row
                res = plan_restic_restore(
                    body.get("repo_path"),
                    body.get("target_dir"),
                    str(body.get("snapshot_id", "")),
                    _workspace_root(),
                    vault_secret=body.get("vault_secret"),
                    proposal_id=proposal_id,
                    proposal_approved=True,
                    proposal_tier=proposal_tier,
                )
                res["proposal_verified"] = True
                res["plan_sha256"] = restore_digest
                if isinstance(verified_row, dict) and "decision" in verified_row:
                    res["proposal_decision"] = verified_row["decision"]
                return res
            raise HTTPException(status_code=400, detail=f"unsupported backup/plan mode: {mode!r}")
        except Exception as exc:
            raise _map_file_error(exc) from exc

    @router.get("/smart")
    def f13_files_smart(request: Request) -> dict[str, Any]:
        _auth(request)
        return smart_drive_health()

    return router


__all__ = ["build_router"]
