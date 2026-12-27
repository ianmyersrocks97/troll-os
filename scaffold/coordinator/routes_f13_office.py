"""Focus 13 Wave 1 — Lane 2 FastAPI Router: /api/f13/office.

Exposes permissive-license cross-OS Office & PDF Studio endpoints:
- Pure-Python OOXML (.docx) creation, safe reading, Markdown-to-DOCX, and mail-merge
- Pure-Python PDF creation + inspection, external qpdf merge/split (shell=False)
- External Tesseract OCR sidecar generation (zero OCRmyPDF / zero Ghostscript)
- User-key-only Ed25519 local detached document signing (T2) & verification
- Host-only fail-closed offline translation status
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
from pathlib import Path
from typing import Any
import zipfile

from fastapi import APIRouter, HTTPException, Request

from scaffold.adapters_factory.media_paths import UnsafeMediaPathError
from scaffold.docs_pipeline.ingest import UnsafePathError
from scaffold.docs_pipeline.office_studio import (
    BackendUnavailableError,
    OfficeStudioError,
    ProtectedAssetError,
    REGISTRY_ENTRY,
    ReleaseKeyRefusedError,
    UnsafeArchiveError,
    create_docx,
    create_simple_pdf,
    find_qpdf_binary,
    find_tesseract_binary,
    inspect_pdf,
    mail_merge_template,
    markdown_to_docx,
    merge_pdfs,
    ocr_image_to_text_sidecar,
    prepare_document_signing,
    read_docx_text,
    sign_document_local,
    split_pdf_pages,
    translation_status,
    validate_signing_inputs,
    verify_document_signature,
)


def _eval_flag(val: Any) -> bool:
    if callable(val):
        return bool(val())
    return bool(val)


def _resolve_path_ctx(val: Any) -> Path | None:
    if val is None:
        return None
    raw = val() if callable(val) else val
    if raw is None:
        return None
    return Path(raw).resolve()


async def _read_json_body(request: Request) -> dict[str, Any]:
    raw = await request.body()
    if not raw or not raw.strip():
        return {}
    try:
        data = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"invalid JSON body: {exc}") from exc
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="request body must be a JSON object")
    return data


def _map_office_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, (ProtectedAssetError, ReleaseKeyRefusedError, PermissionError)):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, BackendUnavailableError):
        return HTTPException(status_code=503, detail=exc.to_dict())
    if isinstance(
        exc,
        (
            UnsafeArchiveError,
            UnsafePathError,
            UnsafeMediaPathError,
            zipfile.BadZipFile,
            ValueError,
            TypeError,
            KeyError,
        ),
    ):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, OfficeStudioError):
        return HTTPException(status_code=500, detail=str(exc))
    return HTTPException(status_code=500, detail=str(exc))


def build_router(ctx: dict[str, Any]) -> APIRouter:
    """Build the `/api/f13/office` APIRouter bound to coordinator context `ctx`."""
    router = APIRouter(prefix="/api/f13/office", tags=["f13-office"])

    workspace_root_ref = ctx.get("workspace_root")
    state_dir_ref = ctx.get("state_dir")
    check_origin = ctx.get("check_origin")
    check_token = ctx.get("check_token")
    require_user_actor = ctx.get("require_user_actor")
    is_guest_ref = ctx.get("is_guest", False)
    is_stopped_ref = ctx.get("is_stopped", False)
    submit_t2_proposal = ctx.get("submit_t2_proposal")
    verify_confirmed_t2_proposal = ctx.get("verify_confirmed_t2_proposal")
    denied_key_fingerprints_ref = ctx.get("denied_key_fingerprints")
    denied_cert_paths_ref = ctx.get("denied_cert_paths")
    get_profile_setting = ctx.get("get_profile_setting")
    offline_switch_ref = ctx.get("offline_switch", False)

    # Detect whether require_user_actor accepts (request, detail) or (request,)
    _req_actor_takes_detail = True
    if callable(require_user_actor):
        try:
            params = list(inspect.signature(require_user_actor).parameters.values())
            positional = [
                p
                for p in params
                if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
            ]
            has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
            _req_actor_takes_detail = has_varargs or len(positional) >= 2
        except (TypeError, ValueError):
            _req_actor_takes_detail = True

    def _get_workspace_root() -> Path:
        root = _resolve_path_ctx(workspace_root_ref)
        if root is None:
            root = _resolve_path_ctx(state_dir_ref)
        if root is None:
            raise HTTPException(status_code=500, detail="workspace_root is not configured")
        return root

    def _auth(request: Request) -> None:
        if callable(check_origin):
            check_origin(request)
        if callable(check_token):
            check_token(request)

    def _guard_user_actor(request: Request, detail: str) -> None:
        if callable(require_user_actor):
            if _req_actor_takes_detail:
                require_user_actor(request, detail)
            else:
                require_user_actor(request)
        else:
            if getattr(request.state, "actor", "hive") != "user":
                raise HTTPException(status_code=403, detail=detail)

    def _guard_read(
        request: Request,
        detail: str = "M3: Reading office documents requires user actor",
    ) -> None:
        _auth(request)
        _guard_user_actor(request, detail)
        if _eval_flag(is_guest_ref):
            raise HTTPException(status_code=403, detail="Guest mode cannot read office documents")

    def _guard_mutation(request: Request, detail: str) -> None:
        _auth(request)
        if _eval_flag(is_stopped_ref):
            raise HTTPException(status_code=423, detail="STOP latched: office mutations are locked")
        _guard_user_actor(request, detail)
        if _eval_flag(is_guest_ref):
            raise HTTPException(status_code=403, detail="Guest mode cannot perform office studio mutations")

    # ---- GET /status ------------------------------------------------------------------

    @router.get("/status")
    async def get_status(request: Request) -> dict[str, Any]:
        _auth(request)
        qpdf_exe = find_qpdf_binary()
        tess_exe = find_tesseract_binary()
        profile_locale = None
        if callable(get_profile_setting):
            try:
                profile_locale = get_profile_setting("locale")
            except Exception:
                profile_locale = None
        return {
            "ok": True,
            "lane": "f13-office",
            "offline_only": True,
            "zero_agpl": True,
            "offline_switch": _eval_flag(offline_switch_ref),
            "guest_mode": _eval_flag(is_guest_ref),
            "stopped": _eval_flag(is_stopped_ref),
            "profile_locale": profile_locale,
            "registry_entry": REGISTRY_ENTRY,
            "backends": {
                "ooxml_pure_python": True,
                "pdf_pure_python": True,
                "qpdf_available": qpdf_exe is not None,
                "tesseract_available": tess_exe is not None,
                "ed25519_local_sign": True,
            },
            "translation": translation_status(),
        }

    # ---- DOCX Endpoints ---------------------------------------------------------------

    @router.post("/docx/create")
    async def post_docx_create(request: Request) -> dict[str, Any]:
        _guard_mutation(request, "M3: Creating .docx documents requires user actor")
        body = await _read_json_body(request)
        try:
            output_path = body.get("output_path")
            if not output_path:
                raise ValueError("output_path is required")
            paragraphs = body.get("paragraphs")
            if paragraphs is None:
                raise ValueError("paragraphs is required")
            result = create_docx(
                title=str(body.get("title", "")),
                paragraphs=paragraphs,
                output_path=str(output_path),
                workspace_root=_get_workspace_root(),
                metadata=body.get("metadata") if isinstance(body.get("metadata"), dict) else None,
                headings=body.get("headings"),
            )
            return {"ok": True, "result": result}
        except Exception as exc:
            raise _map_office_error(exc) from exc

    @router.post("/docx/read")
    async def post_docx_read(request: Request) -> dict[str, Any]:
        _guard_read(request)
        body = await _read_json_body(request)
        try:
            docx_path = body.get("docx_path") or body.get("path")
            if not docx_path:
                raise ValueError("docx_path is required")
            result = read_docx_text(
                docx_path=str(docx_path),
                workspace_root=_get_workspace_root(),
            )
            return {"ok": True, "result": result}
        except Exception as exc:
            raise _map_office_error(exc) from exc

    @router.post("/docx/from-markdown")
    async def post_docx_from_markdown(request: Request) -> dict[str, Any]:
        _guard_mutation(request, "M3: Converting Markdown to .docx requires user actor")
        body = await _read_json_body(request)
        try:
            md_text = body.get("md_text")
            if md_text is None:
                md_text = body.get("markdown")
            output_path = body.get("output_path")
            if md_text is None or not output_path:
                raise ValueError("md_text and output_path are required")
            result = markdown_to_docx(
                md_text=str(md_text),
                output_path=str(output_path),
                workspace_root=_get_workspace_root(),
                title=body.get("title"),
                metadata=body.get("metadata") if isinstance(body.get("metadata"), dict) else None,
            )
            return {"ok": True, "result": result}
        except Exception as exc:
            raise _map_office_error(exc) from exc

    @router.post("/mail-merge")
    async def post_mail_merge(request: Request) -> dict[str, Any]:
        _guard_mutation(request, "M3: Running mail-merge requires user actor")
        body = await _read_json_body(request)
        try:
            template = body.get("template_text_or_docx")
            if template is None:
                template = body.get("template")
            records = body.get("records")
            output_dir = body.get("output_dir")
            if template is None or records is None or not output_dir:
                raise ValueError("template, records, and output_dir are required")
            result = mail_merge_template(
                template_text_or_docx=str(template),
                records=records,
                output_dir=str(output_dir),
                workspace_root=_get_workspace_root(),
                output_format=str(body.get("output_format", "docx")),
                filename_template=body.get("filename_template"),
                title_template=body.get("title_template"),
            )
            return {"ok": True, "result": result}
        except Exception as exc:
            raise _map_office_error(exc) from exc

    # ---- PDF Studio Endpoints ---------------------------------------------------------

    @router.post("/pdf/create")
    async def post_pdf_create(request: Request) -> dict[str, Any]:
        _guard_mutation(request, "M3: Creating PDF documents requires user actor")
        body = await _read_json_body(request)
        try:
            output_path = body.get("output_path")
            lines = body.get("lines")
            if not output_path or lines is None:
                raise ValueError("output_path and lines are required")
            result = create_simple_pdf(
                title=str(body.get("title", "")),
                lines=lines,
                output_path=str(output_path),
                workspace_root=_get_workspace_root(),
                author=str(body.get("author", "HexGenieOS")),
            )
            return {"ok": True, "result": result}
        except Exception as exc:
            raise _map_office_error(exc) from exc

    @router.post("/pdf/inspect")
    async def post_pdf_inspect(request: Request) -> dict[str, Any]:
        _guard_read(request, "M3: Inspecting PDF documents requires user actor")
        body = await _read_json_body(request)
        try:
            pdf_path = body.get("pdf_path") or body.get("path")
            if not pdf_path:
                raise ValueError("pdf_path is required")
            result = await asyncio.to_thread(
                inspect_pdf,
                pdf_path=str(pdf_path),
                workspace_root=_get_workspace_root(),
            )
            return {"ok": True, "result": result}
        except Exception as exc:
            raise _map_office_error(exc) from exc

    @router.post("/pdf/merge")
    async def post_pdf_merge(request: Request) -> dict[str, Any]:
        _guard_mutation(request, "M3: Merging PDFs requires user actor")
        body = await _read_json_body(request)
        try:
            pdf_paths = body.get("pdf_paths")
            output_path = body.get("output_path")
            if not pdf_paths or not output_path:
                raise ValueError("pdf_paths and output_path are required")
            result = await asyncio.to_thread(
                merge_pdfs,
                pdf_paths=pdf_paths,
                output_path=str(output_path),
                workspace_root=_get_workspace_root(),
            )
            return {"ok": True, "result": result}
        except Exception as exc:
            raise _map_office_error(exc) from exc

    @router.post("/pdf/split")
    async def post_pdf_split(request: Request) -> dict[str, Any]:
        _guard_mutation(request, "M3: Splitting PDFs requires user actor")
        body = await _read_json_body(request)
        try:
            pdf_path = body.get("pdf_path")
            page_range = body.get("page_range")
            output_path = body.get("output_path")
            if not pdf_path or page_range is None or not output_path:
                raise ValueError("pdf_path, page_range, and output_path are required")
            result = await asyncio.to_thread(
                split_pdf_pages,
                pdf_path=str(pdf_path),
                page_range=str(page_range),
                output_path=str(output_path),
                workspace_root=_get_workspace_root(),
            )
            return {"ok": True, "result": result}
        except Exception as exc:
            raise _map_office_error(exc) from exc

    @router.post("/ocr/sidecar")
    async def post_ocr_sidecar(request: Request) -> dict[str, Any]:
        _guard_mutation(request, "M3: Running OCR sidecar requires user actor")
        body = await _read_json_body(request)
        try:
            image_path = body.get("image_path")
            output_txt = body.get("output_txt")
            if not image_path or not output_txt:
                raise ValueError("image_path and output_txt are required")
            result = await asyncio.to_thread(
                ocr_image_to_text_sidecar,
                image_path=str(image_path),
                output_txt=str(output_txt),
                workspace_root=_get_workspace_root(),
                lang=str(body.get("lang", "eng")),
            )
            return {"ok": True, "result": result}
        except Exception as exc:
            raise _map_office_error(exc) from exc

    # ---- Local Ed25519 Document Signing (T2) & Verification ---------------------------

    def _sign_binding_digest(file_sha256: str, signer_label: str) -> str:
        canonical = json.dumps(
            {
                "file_sha256": str(file_sha256),
                "signer_label": str(signer_label).strip(),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @router.post("/sign/propose")
    async def post_sign_propose(request: Request) -> dict[str, Any]:
        _guard_mutation(request, "M3: Proposing local document signing requires user actor")
        if not callable(submit_t2_proposal):
            raise HTTPException(
                status_code=503,
                detail="T2 proposal submission is not configured",
            )
        body = await _read_json_body(request)
        try:
            file_path = body.get("file_path")
            signer_label = body.get("signer_label")
            if not file_path or not signer_label:
                raise ValueError("file_path and signer_label are required")
            prepared = prepare_document_signing(
                file_path=str(file_path),
                workspace_root=_get_workspace_root(),
                signer_label=str(signer_label),
                key_path_hint=body.get("key_path_hint"),
            )
            binding_digest = _sign_binding_digest(prepared["file_sha256"], prepared["signer_label"])
            prop_res = submit_t2_proposal(
                "f13_office_sign",
                "local_write",
                f"Confirm local Ed25519 signature of {prepared['file_name']} after read-back.",
                data_class="P1",
                payload={
                    "plan_sha256": binding_digest,
                    "file_path": prepared["file_path"],
                    "file_sha256": prepared["file_sha256"],
                    "signer_label": prepared["signer_label"],
                },
            )
            prop_id = (
                prop_res.get("id")
                or prop_res.get("proposal_id")
                or (prop_res.get("proposal") or {}).get("id")
            )
            decision = prop_res.get("decision", "awaiting_confirm")
            return {
                "ok": True,
                "proposal_id": prop_id,
                "decision": decision,
                "plan_sha256": binding_digest,
                "file_sha256": prepared["file_sha256"],
                "file_name": prepared["file_name"],
                "signer_label": prepared["signer_label"],
            }
        except Exception as exc:
            raise _map_office_error(exc) from exc

    @router.post("/sign")
    async def post_sign(request: Request) -> dict[str, Any]:
        _guard_mutation(request, "M3: Local document signing requires user actor")
        body = await _read_json_body(request)
        proposal_id = body.get("proposal_id")
        if not isinstance(proposal_id, str) or not proposal_id.strip():
            raise HTTPException(
                status_code=403,
                detail="T2 proposal_id is required for local document signing",
            )
        if not callable(verify_confirmed_t2_proposal):
            raise HTTPException(
                status_code=403,
                detail="T2 proposal verification is not configured",
            )
        try:
            file_path = body.get("file_path")
            user_private_key_pem = body.get("user_private_key_pem")
            signer_label = body.get("signer_label")
            if not file_path or not user_private_key_pem or not signer_label:
                raise ValueError("file_path, user_private_key_pem, and signer_label are required")

            ws_root = _get_workspace_root()
            extra_denied_fps = (
                denied_key_fingerprints_ref()
                if callable(denied_key_fingerprints_ref)
                else denied_key_fingerprints_ref
            )
            extra_denied_certs = (
                denied_cert_paths_ref()
                if callable(denied_cert_paths_ref)
                else denied_cert_paths_ref
            )

            # Validate target file, private key PEM, denylist, and output path BEFORE consuming T2 proposal
            prepared = prepare_document_signing(
                file_path=str(file_path),
                workspace_root=ws_root,
                signer_label=str(signer_label),
                key_path_hint=body.get("key_path_hint"),
            )
            validate_signing_inputs(
                file_path=str(file_path),
                workspace_root=ws_root,
                user_private_key_pem=str(user_private_key_pem),
                signer_label=str(signer_label),
                sig_output_path=body.get("sig_output_path"),
                key_path_hint=body.get("key_path_hint"),
                denied_fingerprints=extra_denied_fps,
                denied_cert_paths=extra_denied_certs,
            )

            binding_digest = _sign_binding_digest(prepared["file_sha256"], prepared["signer_label"])
            verify_confirmed_t2_proposal(
                proposal_id.strip(),
                "f13_office_sign",
                expected_digest=binding_digest,
            )

            result = sign_document_local(
                file_path=str(file_path),
                workspace_root=ws_root,
                user_private_key_pem=str(user_private_key_pem),
                signer_label=str(signer_label),
                proposal_id=proposal_id.strip(),
                sig_output_path=body.get("sig_output_path"),
                key_path_hint=body.get("key_path_hint"),
                denied_fingerprints=extra_denied_fps,
                denied_cert_paths=extra_denied_certs,
            )
            return {"ok": True, "result": result}
        except Exception as exc:
            raise _map_office_error(exc) from exc

    @router.post("/verify-signature")
    async def post_verify_signature(request: Request) -> dict[str, Any]:
        _guard_read(request, "M3: Verifying document signatures requires user actor")
        body = await _read_json_body(request)
        try:
            file_path = body.get("file_path")
            sig_path = body.get("sig_path")
            user_public_key_pem = body.get("user_public_key_pem")
            if not file_path or not sig_path or not user_public_key_pem:
                raise ValueError("file_path, sig_path, and user_public_key_pem are required")
            result = verify_document_signature(
                file_path=str(file_path),
                sig_path=str(sig_path),
                workspace_root=_get_workspace_root(),
                user_public_key_pem=str(user_public_key_pem),
            )
            return {"ok": True, "result": result}
        except Exception as exc:
            raise _map_office_error(exc) from exc

    # ---- Offline Translation Status (Host-only, fail-closed) --------------------------

    @router.get("/translate/status")
    async def get_translate_status(request: Request) -> dict[str, Any]:
        _auth(request)
        return {"ok": True, **translation_status()}

    return router


__all__ = ["build_router"]
