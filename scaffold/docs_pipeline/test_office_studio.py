"""Comprehensive test suite for Focus 13 Wave 1 — Lane 2 (Office & PDF Studio)."""
from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from typing import Any
import zipfile

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.x509.oid import NameOID
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest

from scaffold.coordinator.routes_f13_office import build_router
from scaffold.docs_pipeline import office_studio
from scaffold.docs_pipeline.office_studio import (
    BackendUnavailableError,
    DATA_CLASS_MAX,
    DENIED_KEY_FINGERPRINTS,
    FORBIDDEN_AGPL_MODULES,
    HANDSFREE_LEVEL,
    ProtectedAssetError,
    REGISTRY_ENTRY,
    ReleaseKeyRefusedError,
    UnsafeArchiveError,
    create_docx,
    create_simple_pdf,
    find_qpdf_binary,
    find_tesseract_binary,
    inspect_pdf,
    load_system_denied_key_fingerprints,
    mail_merge_template,
    markdown_to_docx,
    merge_pdfs,
    ocr_image_to_text_sidecar,
    prepare_document_signing,
    read_docx_text,
    sign_document_local,
    split_pdf_pages,
    translate_offline,
    translation_status,
    validate_page_range,
    verify_document_signature,
)


def _generate_ed25519_pem_pair() -> tuple[str, str]:
    priv = ed25519.Ed25519PrivateKey.generate()
    pub = priv.public_key()
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_pem = pub.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return priv_pem, pub_pem


# ---------------------------------------------------------------------------
# 1. Charter §12 Registry & Zero-AGPL Verification (D13)
# ---------------------------------------------------------------------------

def test_registry_entry_and_zero_agpl():
    assert HANDSFREE_LEVEL == "H1"
    assert DATA_CLASS_MAX == "P1"
    assert REGISTRY_ENTRY["handsfree_level"] == "H1"
    assert REGISTRY_ENTRY["data_class_max"] == "P1"
    assert REGISTRY_ENTRY["emits_provenance"] is True
    assert REGISTRY_ENTRY["risk_tier"] == 1
    assert REGISTRY_ENTRY["license_policy"] == "zero_agpl"

    # Zero AGPL modules in sys.modules
    for mod in FORBIDDEN_AGPL_MODULES:
        assert mod not in sys.modules, f"Forbidden AGPL module loaded: {mod}"

    # Static AST audit of office_studio.py and routes_f13_office.py
    for src_path in (
        Path(office_studio.__file__),
        Path(__file__).resolve().parents[1] / "coordinator" / "routes_f13_office.py",
    ):
        tree = ast.parse(src_path.read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0].lower())
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0].lower())
        assert imported.isdisjoint({"fitz", "pymupdf", "ocrmypdf", "ghostscript", "gs"})


# ---------------------------------------------------------------------------
# 2. Pure-Python OOXML (.docx) Authoring, Reading, Markdown & Mail-Merge
# ---------------------------------------------------------------------------

def test_docx_create_and_read_roundtrip_with_xml_escaping(tmp_path: Path):
    special_title = 'Q4 Report: R&D <Alpha> & "Beta" \'Gamma\''
    paras = [
        "First paragraph with 5 < 10 & 20 > 15.",
        "Second paragraph with 'single' and \"double\" quotes & ampersands.",
        "Line one\nLine two after break.",
    ]
    created = create_docx(
        title=special_title,
        paragraphs=paras,
        output_path="docs/report.docx",
        workspace_root=tmp_path,
        metadata={"author": "Local User & Co", "subject": "Budget <2026>"},
        headings=["Executive Summary", (2, "Key Metrics & Findings")],
    )
    out_file = Path(created["path"])
    assert out_file.is_file()
    assert len(created["sha256"]) == 64
    assert created["heading_count"] == 2
    assert created["paragraph_count"] == 3
    assert created["provenance"]["zero_agpl"] is True

    # Inspect required OOXML ZIP members
    with zipfile.ZipFile(out_file, "r") as zf:
        names = set(zf.namelist())
        assert "[Content_Types].xml" in names
        assert "_rels/.rels" in names
        assert "word/document.xml" in names
        assert "docProps/core.xml" in names

    # Safe pure-Python read-back
    read_res = read_docx_text("docs/report.docx", workspace_root=tmp_path)
    assert read_res["sha256"] == created["sha256"]
    assert read_res["source_immutable"] is True
    assert read_res["untrusted_data"] is True
    assert special_title in read_res["paragraphs"]
    assert "Executive Summary" in read_res["paragraphs"]
    assert "Key Metrics & Findings" in read_res["paragraphs"]
    assert paras[0] in read_res["paragraphs"]
    assert paras[1] in read_res["paragraphs"]
    assert "Line one\nLine two after break." in read_res["paragraphs"]
    assert read_res["metadata"]["title"] == special_title
    assert read_res["metadata"]["creator"] == "Local User & Co"
    assert read_res["metadata"]["subject"] == "Budget <2026>"


def test_markdown_to_docx_conversion(tmp_path: Path):
    md = (
        "# Project Charter\n\n"
        "## Objectives\n"
        "- Zero AGPL dependencies\n"
        "* Full cross-OS parity\n\n"
        "### Details\n"
        "First line of a paragraph\n"
        "continued on second line.\n"
    )
    res = markdown_to_docx(md, "out/charter.docx", workspace_root=tmp_path)
    assert res["conversion_stats"] == {"headings": 3, "bullets": 2, "paragraphs": 1}

    loaded = read_docx_text("out/charter.docx", workspace_root=tmp_path)
    styles = [(p["style"], p["text"]) for p in loaded["structured_paragraphs"]]
    assert ("Heading1", "Project Charter") in styles
    assert ("Heading2", "Objectives") in styles
    assert ("ListBullet", "• Zero AGPL dependencies") in styles
    assert ("ListBullet", "• Full cross-OS parity") in styles
    assert ("Heading3", "Details") in styles
    assert ("Normal", "First line of a paragraph continued on second line.") in styles


def test_mail_merge_text_and_docx_templates_no_eval(tmp_path: Path):
    # Template intentionally contains Jinja-like expression {{ 7*7 }} which must NOT be evaluated
    tpl_md = (
        "# Hello {{ name }}\n\n"
        "Balance: {{ amount }}\n\n"
        "Literal non-eval check: {{ 7*7 }}\n"
    )
    records = [
        # Value contains {{amount}} to prove single-pass substitution (no recursive re-substitution)
        {"id": "alice", "name": "Alice {{amount}}", "amount": "$120.50"},
        {"id": "bob", "name": "Bob & Sons", "amount": "$99.00"},
    ]

    md_merge = mail_merge_template(
        tpl_md,
        records,
        "merge_md",
        workspace_root=tmp_path,
        output_format="md",
    )
    assert md_merge["count"] == 2
    manifest = json.loads(Path(md_merge["manifest_path"]).read_text(encoding="utf-8"))
    assert manifest["count"] == 2
    assert manifest["evaluation_engine"] == "strict-regex-single-pass-no-eval"

    first_md = Path(md_merge["items"][0]["path"]).read_text(encoding="utf-8")
    assert "Hello Alice {{amount}}" in first_md
    assert "Balance: $120.50" in first_md
    assert "{{ 7*7 }}" in first_md
    assert "49" not in first_md

    # Now create a .docx template and mail-merge to .docx outputs
    create_docx(
        title="Notice for {{ name }}",
        paragraphs=["Dear {{ name }},", "Your code is {{ code }}."],
        output_path="templates/notice.docx",
        workspace_root=tmp_path,
    )
    docx_merge = mail_merge_template(
        "templates/notice.docx",
        [{"id": "u1", "name": "Dana", "code": "HX-01"}, {"id": "u2", "name": "Eli", "code": "HX-02"}],
        "merge_docx",
        workspace_root=tmp_path,
        output_format="docx",
    )
    assert docx_merge["count"] == 2
    d1 = read_docx_text(docx_merge["items"][0]["path"], workspace_root=tmp_path)
    assert "Notice for Dana" in d1["text"]
    assert "Your code is HX-01." in d1["text"]

    # Missing merge field fails closed
    with pytest.raises(ValueError, match="missing merge field"):
        mail_merge_template("Hi {{ missing_key }}", [{"name": "A"}], "merge_fail", workspace_root=tmp_path)


@pytest.mark.parametrize(
    "bad_entry",
    [
        "../../escape.txt",
        "/etc/passwd",
        "word/../../evil.xml",
        r"word\..\evil.xml",
        "C:evil.txt",
    ],
)
def test_read_docx_refuses_zip_slip(tmp_path: Path, bad_entry: str):
    evil_docx = tmp_path / "evil.docx"
    with zipfile.ZipFile(evil_docx, "w") as zf:
        zi = zipfile.ZipInfo("placeholder.xml")
        zi.filename = bad_entry
        zf.writestr(zi, "pwned")
        zf.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>')
    with pytest.raises(UnsafeArchiveError, match="Zip-Slip"):
        read_docx_text(evil_docx, workspace_root=tmp_path)


def test_read_docx_refuses_zip_symlink_and_size_cap(tmp_path: Path):
    # Symlink entry inside ZIP
    sym_docx = tmp_path / "sym.docx"
    with zipfile.ZipFile(sym_docx, "w") as zf:
        zi = zipfile.ZipInfo("word/link.xml")
        zi.external_attr = (0o120777 << 16)
        zf.writestr(zi, "/etc/passwd")
        zf.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>')
    with pytest.raises(UnsafeArchiveError, match="symlink"):
        read_docx_text(sym_docx, workspace_root=tmp_path)

    # Uncompressed size cap refusal
    big_docx = tmp_path / "big.docx"
    with zipfile.ZipFile(big_docx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>' + ("A" * 5000) + '</w:t></w:r></w:p></w:body></w:document>')
    with pytest.raises(UnsafeArchiveError, match="exceeds"):
        read_docx_text(big_docx, workspace_root=tmp_path, max_uncompressed_bytes=1024)


@pytest.mark.parametrize(
    "malicious_xml",
    [
        '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>',
        '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;">]><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>',
        '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>&custom_entity;</w:t></w:r></w:p></w:body></w:document>',
    ],
)
def test_read_docx_refuses_xxe_and_xml_bomb(tmp_path: Path, malicious_xml: str):
    xxe_docx = tmp_path / "xxe.docx"
    with zipfile.ZipFile(xxe_docx, "w") as zf:
        zf.writestr("word/document.xml", malicious_xml.encode("utf-8"))
    with pytest.raises(UnsafeArchiveError):
        read_docx_text(xxe_docx, workspace_root=tmp_path)


# ---------------------------------------------------------------------------
# 3. Pure-Python PDF Studio + External qpdf + External Tesseract
# ---------------------------------------------------------------------------

def test_create_simple_pdf_and_inspect_multipage(tmp_path: Path):
    lines = [f"Line {i}: status (ok) \\ verified" for i in range(1, 100)]
    created = create_simple_pdf(
        title="Local Engineering Report",
        lines=lines,
        output_path="pdfs/report.pdf",
        workspace_root=tmp_path,
        lines_per_page=40,
    )
    pdf_file = Path(created["path"])
    assert pdf_file.is_file()
    assert created["pdf_version"] == "1.4"
    assert created["page_count"] == 3
    raw = pdf_file.read_bytes()
    assert raw.startswith(b"%PDF-1.4\n")
    assert b"%%EOF" in raw

    inspected = inspect_pdf("pdfs/report.pdf", workspace_root=tmp_path)
    assert inspected["sha256"] == created["sha256"]
    assert inspected["size_bytes"] == len(raw)
    assert inspected["pdf_version"] == "1.4"
    assert inspected["page_count"] == 3
    assert inspected["encrypted"] is False
    assert inspected["source_immutable"] is True


@pytest.mark.parametrize(
    "bad_range",
    [
        "--replace-input",
        "-1",
        "-1-3",
        "1-2 --encrypt",
        "0",
        "0-2",
        "5-2",
        "",
        "   ",
        "1, 2",
        "1;whoami",
        "a-b",
    ],
)
def test_split_pdf_rejects_page_range_injection(tmp_path: Path, bad_range: str):
    create_simple_pdf("Doc", ["Page 1"], "p.pdf", workspace_root=tmp_path)
    with pytest.raises(ValueError, match="page_range"):
        validate_page_range(bad_range)
    with pytest.raises(ValueError, match="page_range"):
        split_pdf_pages("p.pdf", bad_range, "out.pdf", workspace_root=tmp_path)


def test_qpdf_merge_and_split_real_or_mocked_and_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    create_simple_pdf("Doc A", ["Alpha page 1"], "a.pdf", workspace_root=tmp_path)
    create_simple_pdf("Doc B", ["Beta page 1", "Beta page 2"], "b.pdf", workspace_root=tmp_path, lines_per_page=1)

    # 1. Verify structured BackendUnavailableError when qpdf absent
    monkeypatch.setattr(office_studio, "find_qpdf_binary", lambda override=None: None)
    with pytest.raises(BackendUnavailableError) as exc_info:
        merge_pdfs(["a.pdf", "b.pdf"], "merged.pdf", workspace_root=tmp_path)
    err_dict = exc_info.value.to_dict()
    assert err_dict["available"] is False
    assert err_dict["tool"] == "qpdf"
    assert err_dict["error"] == "backend_unavailable"

    with pytest.raises(BackendUnavailableError):
        split_pdf_pages("b.pdf", "1-2", "split.pdf", workspace_root=tmp_path)

    # 2. Restore real lookup; if qpdf is installed run real, else test strict shell=False subprocess mock
    monkeypatch.undo()
    real_qpdf = find_qpdf_binary()
    if real_qpdf is not None:
        merged = merge_pdfs(["a.pdf", "b.pdf"], "merged_real.pdf", workspace_root=tmp_path)
        assert merged["input_count"] == 2
        assert merged["source_immutable"] is True
        insp = inspect_pdf("merged_real.pdf", workspace_root=tmp_path)
        assert insp["page_count"] == 3

        split = split_pdf_pages("merged_real.pdf", "1,3", "split_real.pdf", workspace_root=tmp_path)
        assert split["page_range"] == "1,3"
        assert split["source_immutable"] is True
        assert inspect_pdf("split_real.pdf", workspace_root=tmp_path)["page_count"] == 2
    else:
        fake_qpdf = tmp_path / "fake_qpdf.exe"
        fake_qpdf.write_bytes(b"stub")
        recorded_calls: list[dict[str, Any]] = []

        def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            recorded_calls.append({"cmd": cmd, "shell": kwargs.get("shell")})
            assert kwargs.get("shell") is False
            out_arg = Path(cmd[-1])
            # Write a valid pure-Python PDF at destination
            create_simple_pdf("Merged Mock", ["Page 1", "Page 2"], out_arg, workspace_root=tmp_path, lines_per_page=1)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr(office_studio.subprocess, "run", fake_run)
        merged = merge_pdfs(["a.pdf", "b.pdf"], "merged_mock.pdf", workspace_root=tmp_path, qpdf_bin=fake_qpdf)
        assert merged["input_count"] == 2
        assert merged["source_immutable"] is True
        assert recorded_calls[0]["shell"] is False
        assert recorded_calls[0]["cmd"][1:3] == ["--empty", "--pages"]
        assert "--" in recorded_calls[0]["cmd"]

        split = split_pdf_pages("b.pdf", "1-2", "split_mock.pdf", workspace_root=tmp_path, qpdf_bin=fake_qpdf)
        assert split["page_range"] == "1-2"
        assert split["source_immutable"] is True
        assert recorded_calls[1]["shell"] is False
        assert "1-2" in recorded_calls[1]["cmd"]


def test_ocr_image_to_text_sidecar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # Create a clean high-contrast PNG fixture with Pillow
    img_path = tmp_path / "scan.png"
    img = Image.new("RGB", (320, 80), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 25), "HELLO HIVE 2026", fill=(0, 0, 0))
    img.save(img_path)

    # Flag injection in lang rejected
    with pytest.raises(ValueError, match="language"):
        ocr_image_to_text_sidecar("scan.png", "scan.txt", workspace_root=tmp_path, lang="--psm")

    real_tess = find_tesseract_binary()
    if real_tess is not None:
        res = ocr_image_to_text_sidecar("scan.png", "ocr/scan.txt", workspace_root=tmp_path)
        assert res["source_immutable"] is True
        assert res["untrusted_data"] is True
        assert Path(res["output_path"]).is_file()
        assert len(res["output_sha256"]) == 64
    else:
        fake_tess = tmp_path / "fake_tesseract"
        fake_tess.write_bytes(b"stub")

        def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
            assert kwargs.get("shell") is False
            assert "ocrmypdf" not in " ".join(cmd).lower()
            assert "gs" not in Path(cmd[0]).name.lower()
            return subprocess.CompletedProcess(cmd, 0, stdout=b"HELLO HIVE 2026\n", stderr=b"")

        monkeypatch.setattr(office_studio.subprocess, "run", fake_run)
        res = ocr_image_to_text_sidecar(
            "scan.png", "ocr/scan.txt", workspace_root=tmp_path, tesseract_bin=fake_tess
        )
        assert res["source_immutable"] is True
        assert "HELLO HIVE 2026" in res["text"]
        assert Path(res["output_path"]).read_text(encoding="utf-8") == "HELLO HIVE 2026\n"


# ---------------------------------------------------------------------------
# 4. User-Key Local Ed25519 Document Signature Record (T2)
# ---------------------------------------------------------------------------

def test_ed25519_sign_verify_tamper_and_release_key_refusal(tmp_path: Path):
    priv_pem, pub_pem = _generate_ed25519_pem_pair()
    _, other_pub_pem = _generate_ed25519_pem_pair()

    create_simple_pdf("Contract", ["Signed locally."], "contract.pdf", workspace_root=tmp_path)

    # Missing proposal_id refused (T2)
    with pytest.raises(PermissionError, match="proposal_id"):
        sign_document_local(
            "contract.pdf",
            workspace_root=tmp_path,
            user_private_key_pem=priv_pem,
            signer_label="user-primary",
            proposal_id="",
        )

    # Release / RAUC / dev.key strictly refused
    for forbidden_label in ("os-release-signer", "rauc-bundle-key", "keys/dev.key"):
        with pytest.raises(ReleaseKeyRefusedError):
            sign_document_local(
                "contract.pdf",
                workspace_root=tmp_path,
                user_private_key_pem=priv_pem,
                signer_label=forbidden_label,
                proposal_id="prop-t2-001",
            )
    with pytest.raises(ReleaseKeyRefusedError):
        sign_document_local(
            "contract.pdf",
            workspace_root=tmp_path,
            user_private_key_pem=priv_pem,
            signer_label="user-primary",
            proposal_id="prop-t2-001",
            key_path_hint="/etc/rauc/release.pem",
        )

    # Valid sign & verify
    signed = sign_document_local(
        "contract.pdf",
        workspace_root=tmp_path,
        user_private_key_pem=priv_pem,
        signer_label="user-ed25519-local",
        proposal_id="prop-t2-042",
    )
    sig_path = Path(signed["sig_path"])
    assert sig_path.name == "contract.pdf.sig.json"
    assert signed["source_immutable"] is True
    assert signed["provenance"]["risk_tier"] == 2
    assert "PRIVATE KEY" not in sig_path.read_text(encoding="utf-8")

    verified = verify_document_signature(
        "contract.pdf",
        sig_path,
        workspace_root=tmp_path,
        user_public_key_pem=pub_pem,
    )
    assert verified["valid"] is True
    assert verified["signature_valid"] is True
    assert verified["sha256_match"] is True
    assert verified["proposal_id"] == "prop-t2-042"

    # Wrong public key fails
    wrong_key = verify_document_signature(
        "contract.pdf",
        sig_path,
        workspace_root=tmp_path,
        user_public_key_pem=other_pub_pem,
    )
    assert wrong_key["valid"] is False
    assert wrong_key["signature_valid"] is False

    # Tampering receipt metadata fails signature verification
    tampered_sig = tmp_path / "tampered.sig.json"
    rec_data = json.loads(sig_path.read_text(encoding="utf-8"))
    rec_data["signer_label"] = "impostor"
    tampered_sig.write_text(json.dumps(rec_data), encoding="utf-8")
    tampered_res = verify_document_signature(
        "contract.pdf",
        tampered_sig,
        workspace_root=tmp_path,
        user_public_key_pem=pub_pem,
    )
    assert tampered_res["valid"] is False
    assert tampered_res["signature_valid"] is False

    # Tampering document bytes fails SHA-256 verification
    pdf_file = tmp_path / "contract.pdf"
    pdf_file.write_bytes(pdf_file.read_bytes() + b"\n%tampered")
    tampered_doc = verify_document_signature(
        "contract.pdf",
        sig_path,
        workspace_root=tmp_path,
        user_public_key_pem=pub_pem,
    )
    assert tampered_doc["valid"] is False
    assert tampered_doc["sha256_match"] is False
    assert tampered_doc["reason"] == "file_sha256_mismatch"


# ---------------------------------------------------------------------------
# 5. Offline Translation Adapter (Host-only, fail-closed, never imports torch)
# ---------------------------------------------------------------------------

def test_translation_fail_closed_without_importing_torch(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None if name == "argostranslate" else None)
    st = translation_status()
    assert st["available"] is False
    assert st["host_only"] is True
    assert st["reason"] == "argostranslate not installed (host-only optional; excluded from Debian 13 guest)"
    assert "torch" not in sys.modules

    res = translate_offline("Hello world", "en", "es")
    assert res["ok"] is False
    assert res["available"] is False
    assert res["host_only"] is True
    assert res["reason"] == "argostranslate not installed (host-only optional; excluded from Debian 13 guest)"
    assert "torch" not in sys.modules


# ---------------------------------------------------------------------------
# 6. Protected-Asset Refusal & Workspace Confinement
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "protected_rel",
    [
        "mom inc/memo.docx",
        "owner-inputs-v2/notes.docx",
        "b2/private.docx",
        "sub/b3/plan.docx",
        "workout_scores_2026.docx",
    ],
)
def test_protected_assets_refused_on_raw_and_resolved_paths(tmp_path: Path, protected_rel: str):
    with pytest.raises(ProtectedAssetError):
        create_docx("Blocked", ["Nope"], protected_rel, workspace_root=tmp_path)

    # Even if an existing file is already inside a protected folder, reading it is refused
    p = tmp_path / protected_rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"placeholder")
    with pytest.raises(ProtectedAssetError):
        read_docx_text(protected_rel, workspace_root=tmp_path)


def test_path_traversal_refused(tmp_path: Path):
    with pytest.raises(ValueError):
        create_docx("Escape", ["Bad"], "../escape.docx", workspace_root=tmp_path)
    with pytest.raises(ValueError):
        create_simple_pdf("Escape", ["Bad"], "../escape.pdf", workspace_root=tmp_path)


# ---------------------------------------------------------------------------
# 7. Standalone FastAPI TestClient Router Tests (M3, Guest 403, STOP 423)
# ---------------------------------------------------------------------------

def _make_office_app(
    tmp_path: Path,
    *,
    actor: str = "user",
    guest: bool = False,
    stopped: bool = False,
    valid_token: str = "test-tok",
    denied_key_fingerprints: set[str] | None = None,
) -> tuple[FastAPI, dict[str, Any]]:
    state: dict[str, Any] = {
        "actor": actor,
        "guest": guest,
        "stopped": stopped,
        "origin_calls": 0,
        "token_calls": 0,
        "proposals": {},
        "seq": 0,
    }

    def check_origin(request: Request) -> None:
        state["origin_calls"] += 1
        origin = request.headers.get("origin")
        if origin and origin not in {"http://127.0.0.1", "http://localhost"}:
            raise HTTPException(status_code=403, detail="disallowed origin")

    def check_token(request: Request) -> None:
        state["token_calls"] += 1
        if request.headers.get("x-hive-token") != valid_token:
            raise HTTPException(status_code=401, detail="invalid token")

    def require_user_actor(request: Request, detail: str = "M3: user actor required") -> None:
        if state["actor"] != "user":
            raise HTTPException(status_code=403, detail=detail)

    def submit_t2_proposal(
        tool_id: str,
        effect_kind: str,
        why_plain: str,
        *,
        data_class: str = "P1",
        payload: dict[str, Any] | None = None,
        rule_id: str | None = None,
    ) -> dict[str, Any]:
        state["seq"] += 1
        pid = f"f13-{tool_id}-{state['seq']:04d}"
        row = {
            "id": pid,
            "source": f"tool:{tool_id}",
            "kind": "ask_approval",
            "risk_tier": 2,
            "data_class": data_class,
            "effect_kind": effect_kind,
            "why_plain": why_plain,
            "rule_id": rule_id or f"f13.{tool_id}.t2",
            "payload": dict(payload or {}),
            "decision": "awaiting_confirm",
        }
        state["proposals"][pid] = row
        return {"id": pid, "decision": "awaiting_confirm", "proposal": row}

    def confirm_proposal(proposal_id: str) -> dict[str, Any]:
        row = state["proposals"][proposal_id]
        row["decision"] = "delivered"
        return row

    def verify_confirmed_t2_proposal(
        proposal_id: str,
        expected_tool_id: str,
        *,
        expected_digest: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(proposal_id, str) or not proposal_id.strip():
            raise PermissionError("T2 proposal_id is required")
        row = state["proposals"].get(proposal_id.strip())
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

    state["confirm_proposal"] = confirm_proposal
    state["submit_t2_proposal"] = submit_t2_proposal

    app = FastAPI()
    ctx: dict[str, Any] = {
        "workspace_root": tmp_path,
        "state_dir": tmp_path,
        "check_origin": check_origin,
        "check_token": check_token,
        "require_user_actor": require_user_actor,
        "is_guest": lambda: state["guest"],
        "is_stopped": lambda: state["stopped"],
        "submit_t2_proposal": submit_t2_proposal,
        "verify_confirmed_t2_proposal": verify_confirmed_t2_proposal,
        "get_profile_setting": lambda key: "en-US" if key == "locale" else None,
        "offline_switch": True,
    }
    if denied_key_fingerprints is not None:
        ctx["denied_key_fingerprints"] = denied_key_fingerprints
    app.include_router(build_router(ctx))
    return app, state


def test_router_full_lifecycle_and_security_gates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    app, state = _make_office_app(tmp_path)
    client = TestClient(app)
    headers = {"x-hive-token": "test-tok", "origin": "http://127.0.0.1"}

    # Missing token rejected on read & write
    assert client.get("/api/f13/office/status").status_code == 401
    # Disallowed origin rejected
    assert client.get(
        "/api/f13/office/status",
        headers={"x-hive-token": "test-tok", "origin": "https://evil.example"},
    ).status_code == 403

    # GET /status & GET /translate/status
    r_status = client.get("/api/f13/office/status", headers=headers)
    assert r_status.status_code == 200
    body = r_status.json()
    assert body["ok"] is True
    assert body["lane"] == "f13-office"
    assert body["zero_agpl"] is True
    assert body["registry_entry"]["handsfree_level"] == "H1"
    assert body["profile_locale"] == "en-US"

    r_tr = client.get("/api/f13/office/translate/status", headers=headers)
    assert r_tr.status_code == 200
    assert r_tr.json()["host_only"] is True

    # DOCX create + read + from-markdown + mail-merge
    r_create = client.post(
        "/api/f13/office/docx/create",
        headers=headers,
        json={"title": "API Doc", "paragraphs": ["Hello API"], "output_path": "api/doc.docx"},
    )
    assert r_create.status_code == 200
    r_read = client.post(
        "/api/f13/office/docx/read",
        headers=headers,
        json={"docx_path": "api/doc.docx"},
    )
    assert r_read.status_code == 200
    assert "Hello API" in r_read.json()["result"]["text"]

    r_md = client.post(
        "/api/f13/office/docx/from-markdown",
        headers=headers,
        json={"md_text": "# Heading\n\n- Bullet", "output_path": "api/md.docx"},
    )
    assert r_md.status_code == 200

    r_mm = client.post(
        "/api/f13/office/mail-merge",
        headers=headers,
        json={
            "template": "Hi {{ name }}",
            "records": [{"id": "1", "name": "Sam"}],
            "output_dir": "api/merge",
            "output_format": "md",
        },
    )
    assert r_mm.status_code == 200
    assert r_mm.json()["result"]["count"] == 1

    # PDF create + inspect + split injection 400 + merge 503 when qpdf absent
    r_pdf = client.post(
        "/api/f13/office/pdf/create",
        headers=headers,
        json={"title": "API PDF", "lines": ["Row 1", "Row 2"], "output_path": "api/doc.pdf"},
    )
    assert r_pdf.status_code == 200
    r_insp = client.post(
        "/api/f13/office/pdf/inspect",
        headers=headers,
        json={"pdf_path": "api/doc.pdf"},
    )
    assert r_insp.status_code == 200
    assert r_insp.json()["result"]["page_count"] == 1

    r_inj = client.post(
        "/api/f13/office/pdf/split",
        headers=headers,
        json={"pdf_path": "api/doc.pdf", "page_range": "--replace-input", "output_path": "api/out.pdf"},
    )
    assert r_inj.status_code == 400

    monkeypatch.setattr(office_studio, "find_qpdf_binary", lambda override=None: None)
    r_unavail = client.post(
        "/api/f13/office/pdf/merge",
        headers=headers,
        json={"pdf_paths": ["api/doc.pdf", "api/doc.pdf"], "output_path": "api/merged.pdf"},
    )
    assert r_unavail.status_code == 503
    assert r_unavail.json()["detail"]["tool"] == "qpdf"

    # OCR sidecar via router (mocked subprocess so test stays fast & deterministic cross-OS)
    img_path = tmp_path / "api_scan.png"
    Image.new("RGB", (64, 32), color=(255, 255, 255)).save(img_path)
    fake_tess = tmp_path / "api_tess.exe"
    fake_tess.write_bytes(b"stub")
    monkeypatch.setattr(office_studio, "find_tesseract_binary", lambda override=None: fake_tess)
    monkeypatch.setattr(
        office_studio.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=b"API OCR OK\n", stderr=b""),
    )
    r_ocr = client.post(
        "/api/f13/office/ocr/sidecar",
        headers=headers,
        json={"image_path": "api_scan.png", "output_txt": "api/ocr.txt"},
    )
    assert r_ocr.status_code == 200
    assert r_ocr.json()["result"]["text"] == "API OCR OK\n"
    assert r_ocr.json()["result"]["source_immutable"] is True

    # Signing (T2): propose -> confirm -> sign + verify
    priv_pem, pub_pem = _generate_ed25519_pem_pair()
    r_no_prop = client.post(
        "/api/f13/office/sign",
        headers=headers,
        json={
            "file_path": "api/doc.pdf",
            "user_private_key_pem": priv_pem,
            "signer_label": "user-key",
        },
    )
    assert r_no_prop.status_code == 403

    r_prop = client.post(
        "/api/f13/office/sign/propose",
        headers=headers,
        json={
            "file_path": "api/doc.pdf",
            "signer_label": "user-key",
        },
    )
    assert r_prop.status_code == 200
    prop_body = r_prop.json()
    assert prop_body["ok"] is True
    assert prop_body["decision"] == "awaiting_confirm"
    pid = prop_body["proposal_id"]
    assert pid in state["proposals"]

    # Unconfirmed proposal must fail 403 before writing any file
    r_unconf = client.post(
        "/api/f13/office/sign",
        headers=headers,
        json={
            "file_path": "api/doc.pdf",
            "user_private_key_pem": priv_pem,
            "signer_label": "user-key",
            "proposal_id": pid,
        },
    )
    assert r_unconf.status_code == 403
    assert not (tmp_path / "api" / "doc.pdf.sig.json").exists()

    # Confirm proposal, then sign succeeds
    state["confirm_proposal"](pid)
    r_sign = client.post(
        "/api/f13/office/sign",
        headers=headers,
        json={
            "file_path": "api/doc.pdf",
            "user_private_key_pem": priv_pem,
            "signer_label": "user-key",
            "proposal_id": pid,
        },
    )
    assert r_sign.status_code == 200
    sig_path = r_sign.json()["result"]["sig_path"]
    assert Path(sig_path).is_file()

    r_ver = client.post(
        "/api/f13/office/verify-signature",
        headers=headers,
        json={
            "file_path": "api/doc.pdf",
            "sig_path": sig_path,
            "user_public_key_pem": pub_pem,
        },
    )
    assert r_ver.status_code == 200
    assert r_ver.json()["result"]["valid"] is True

    # Protected asset via router returns 403
    r_prot = client.post(
        "/api/f13/office/docx/create",
        headers=headers,
        json={"title": "X", "paragraphs": ["Y"], "output_path": "b2/blocked.docx"},
    )
    assert r_prot.status_code == 403

    # M3 gate: non-user actor ('hive') refused with 403 on reads & mutations, allowed on status
    state["actor"] = "hive"
    assert client.get("/api/f13/office/status", headers=headers).status_code == 200
    assert client.get("/api/f13/office/translate/status", headers=headers).status_code == 200
    for ep, payload in (
        ("/api/f13/office/docx/read", {"docx_path": "api/doc.docx"}),
        ("/api/f13/office/pdf/inspect", {"pdf_path": "api/doc.pdf"}),
        ("/api/f13/office/verify-signature", {"file_path": "api/doc.pdf", "sig_path": sig_path, "user_public_key_pem": pub_pem}),
        ("/api/f13/office/docx/create", {"title": "T", "paragraphs": ["P"], "output_path": "m3.docx"}),
        ("/api/f13/office/pdf/create", {"title": "T", "lines": ["L"], "output_path": "m3.pdf"}),
        ("/api/f13/office/sign/propose", {"file_path": "api/doc.pdf", "signer_label": "u"}),
        ("/api/f13/office/sign", {"file_path": "api/doc.pdf", "user_private_key_pem": priv_pem, "signer_label": "u", "proposal_id": pid}),
    ):
        assert client.post(ep, headers=headers, json=payload).status_code == 403

    # Guest mode gate: refused with 403 on document reads AND mutations, allowed on status
    state["actor"] = "user"
    state["guest"] = True
    assert client.get("/api/f13/office/status", headers=headers).status_code == 200
    assert client.get("/api/f13/office/translate/status", headers=headers).status_code == 200
    for ep, payload in (
        ("/api/f13/office/docx/read", {"docx_path": "api/doc.docx"}),
        ("/api/f13/office/pdf/inspect", {"pdf_path": "api/doc.pdf"}),
        ("/api/f13/office/verify-signature", {"file_path": "api/doc.pdf", "sig_path": sig_path, "user_public_key_pem": pub_pem}),
        ("/api/f13/office/docx/create", {"title": "T", "paragraphs": ["P"], "output_path": "g.docx"}),
        ("/api/f13/office/pdf/create", {"title": "T", "lines": ["L"], "output_path": "g.pdf"}),
        ("/api/f13/office/sign/propose", {"file_path": "api/doc.pdf", "signer_label": "u"}),
        ("/api/f13/office/sign", {"file_path": "api/doc.pdf", "user_private_key_pem": priv_pem, "signer_label": "u", "proposal_id": pid}),
    ):
        assert client.post(ep, headers=headers, json=payload).status_code == 403

    # STOP latch gate: refused with 423 on mutating endpoints
    state["guest"] = False
    state["stopped"] = True
    for ep, payload in (
        ("/api/f13/office/docx/create", {"title": "T", "paragraphs": ["P"], "output_path": "s.docx"}),
        ("/api/f13/office/pdf/create", {"title": "T", "lines": ["L"], "output_path": "s.pdf"}),
        ("/api/f13/office/sign/propose", {"file_path": "api/doc.pdf", "signer_label": "u"}),
        ("/api/f13/office/sign", {"file_path": "api/doc.pdf", "user_private_key_pem": priv_pem, "signer_label": "u", "proposal_id": pid}),
    ):
        assert client.post(ep, headers=headers, json=payload).status_code == 423

    assert state["origin_calls"] >= 20
    assert state["token_calls"] >= 20


# ---------------------------------------------------------------------------
# 8. Wave 3 Security Hardening Regression Tests (B1, B2, Imp 5, Imp 7, Minor)
# ---------------------------------------------------------------------------

def test_sign_t2_proposal_verification_fabricated_unconfirmed_wrong_digest_and_confirmed(tmp_path: Path):
    app, state = _make_office_app(tmp_path)
    client = TestClient(app)
    headers = {"x-hive-token": "test-tok", "origin": "http://127.0.0.1"}
    priv_pem, pub_pem = _generate_ed25519_pem_pair()

    doc_a = create_simple_pdf("Contract A", ["Alpha terms."], "contract_a.pdf", workspace_root=tmp_path)
    create_simple_pdf("Contract B", ["Beta terms."], "contract_b.pdf", workspace_root=tmp_path)
    sig_a = tmp_path / "contract_a.pdf.sig.json"
    sig_b = tmp_path / "contract_b.pdf.sig.json"

    # 1. Fabricated proposal_id -> 403 and ZERO .sig.json written
    r_fab = client.post(
        "/api/f13/office/sign",
        headers=headers,
        json={
            "file_path": "contract_a.pdf",
            "user_private_key_pem": priv_pem,
            "signer_label": "alice-personal",
            "proposal_id": "made-up-123",
        },
    )
    assert r_fab.status_code == 403
    assert not sig_a.exists()
    assert list(tmp_path.glob("*.sig.json")) == []

    # 2. /sign/propose refuses release/RAUC labels before creating any proposal
    for bad_label in ("os-release-key", "rauc-signer", "dev.key"):
        r_bad_prop = client.post(
            "/api/f13/office/sign/propose",
            headers=headers,
            json={"file_path": "contract_a.pdf", "signer_label": bad_label},
        )
        assert r_bad_prop.status_code == 403
    assert state["proposals"] == {}

    # 3. Real /sign/propose -> awaiting_confirm -> /sign MUST return 403 and write ZERO files
    r_prop = client.post(
        "/api/f13/office/sign/propose",
        headers=headers,
        json={"file_path": "contract_a.pdf", "signer_label": "alice-personal"},
    )
    assert r_prop.status_code == 200
    prop = r_prop.json()
    assert prop["ok"] is True
    assert prop["decision"] == "awaiting_confirm"
    assert prop["file_sha256"] == doc_a["sha256"]
    pid = prop["proposal_id"]

    r_await = client.post(
        "/api/f13/office/sign",
        headers=headers,
        json={
            "file_path": "contract_a.pdf",
            "user_private_key_pem": priv_pem,
            "signer_label": "alice-personal",
            "proposal_id": pid,
        },
    )
    assert r_await.status_code == 403
    assert not sig_a.exists()

    # 4. Wrong tool proposal (confirmed for another tool) -> 403 and ZERO files
    other_prop = state["submit_t2_proposal"](
        "f13_files_sync",
        "local_write",
        "Other tool",
        payload={"file_sha256": doc_a["sha256"]},
    )
    state["confirm_proposal"](other_prop["id"])
    r_wrong_tool = client.post(
        "/api/f13/office/sign",
        headers=headers,
        json={
            "file_path": "contract_a.pdf",
            "user_private_key_pem": priv_pem,
            "signer_label": "alice-personal",
            "proposal_id": other_prop["id"],
        },
    )
    assert r_wrong_tool.status_code == 403
    assert not sig_a.exists()

    # 5. Confirm real proposal for contract_a.pdf, then attempt replay on contract_b.pdf -> 403 and ZERO files
    state["confirm_proposal"](pid)
    r_wrong_file = client.post(
        "/api/f13/office/sign",
        headers=headers,
        json={
            "file_path": "contract_b.pdf",
            "user_private_key_pem": priv_pem,
            "signer_label": "alice-personal",
            "proposal_id": pid,
        },
    )
    assert r_wrong_file.status_code == 403
    assert not sig_b.exists()

    # 6. Real confirmed proposal on matching contract_a.pdf -> 200 and valid .sig.json
    r_ok = client.post(
        "/api/f13/office/sign",
        headers=headers,
        json={
            "file_path": "contract_a.pdf",
            "user_private_key_pem": priv_pem,
            "signer_label": "alice-personal",
            "proposal_id": pid,
        },
    )
    assert r_ok.status_code == 200
    assert sig_a.is_file()
    ver = verify_document_signature(
        "contract_a.pdf",
        sig_a,
        workspace_root=tmp_path,
        user_public_key_pem=pub_pem,
    )
    assert ver["valid"] is True
    assert ver["proposal_id"] == pid


def test_sign_t2_real_harmonia_membrane_sqlite_roundtrip(tmp_path: Path):
    """End-to-end check against real Membrane SQLite T2 confirm & digest verification."""
    from scaffold.harmonia.membrane import Membrane

    state_dir = tmp_path / "state"
    ws = tmp_path / "workspace"
    ws.mkdir(parents=True, exist_ok=True)
    seq = {"n": 0}
    actor_state = {"actor": "user"}

    def submit_t2_proposal(
        tool_id: str,
        effect_kind: str,
        why_plain: str,
        *,
        data_class: str = "P1",
        payload: dict[str, Any] | None = None,
        rule_id: str | None = None,
    ) -> dict[str, Any]:
        seq["n"] += 1
        prop = {
            "id": f"f13-{tool_id}-{seq['n']:04d}",
            "source": f"tool:{tool_id}",
            "kind": "ask_approval",
            "interruption_class": "timely",
            "risk_tier": 2,
            "data_class": data_class,
            "payload": dict(payload or {}),
            "provenance": {
                "why_plain": why_plain,
                "rule_id": rule_id or f"f13.{tool_id}.t2",
                "signals": [{"effect_kind": effect_kind, "risk_tier": 2}],
            },
            "overrides": ["not_now", "stop"],
        }
        mm = Membrane(state_dir)
        try:
            return mm.submit(prop, actor="user")
        finally:
            mm.close()

    def verify_confirmed_t2_proposal(
        proposal_id: str,
        expected_tool_id: str,
        *,
        expected_digest: str | None = None,
    ) -> dict[str, Any]:
        mm = Membrane(state_dir)
        try:
            row = mm.get_proposal(proposal_id.strip())
        finally:
            mm.close()
        if row is None:
            raise PermissionError(f"T2 proposal not found: {proposal_id}")
        if row.get("source") != f"tool:{expected_tool_id}":
            raise PermissionError("T2 proposal source mismatch")
        if int(row.get("risk_tier", 0)) < 2:
            raise PermissionError("T2 proposal risk_tier < 2")
        if row.get("decision") != "delivered":
            raise PermissionError(f"T2 proposal unconfirmed: {row.get('decision')!r}")
        if expected_digest is not None:
            bound = (row.get("payload") or {}).get("plan_sha256") or (row.get("payload") or {}).get("file_sha256")
            if not bound or not hmac.compare_digest(str(bound), str(expected_digest)):
                raise PermissionError("T2 proposal digest mismatch")
        return row

    app = FastAPI()
    app.include_router(
        build_router(
            {
                "workspace_root": ws,
                "state_dir": state_dir,
                "require_user_actor": lambda req, detail="M3": (
                    None if actor_state["actor"] == "user" else (_ for _ in ()).throw(HTTPException(status_code=403, detail=detail))
                ),
                "is_guest": lambda: False,
                "is_stopped": lambda: False,
                "submit_t2_proposal": submit_t2_proposal,
                "verify_confirmed_t2_proposal": verify_confirmed_t2_proposal,
            }
        )
    )
    client = TestClient(app)
    priv_pem, pub_pem = _generate_ed25519_pem_pair()

    r_pdf = client.post(
        "/api/f13/office/pdf/create",
        json={"title": "Live Contract", "lines": ["Real T2 Membrane check"], "output_path": "live.pdf"},
    )
    assert r_pdf.status_code == 200
    sig_file = ws / "live.pdf.sig.json"

    # Fabricated proposal_id -> 403 and zero .sig.json
    r_fab = client.post(
        "/api/f13/office/sign",
        json={
            "file_path": "live.pdf",
            "user_private_key_pem": priv_pem,
            "signer_label": "alice-personal",
            "proposal_id": "made-up-123",
        },
    )
    assert r_fab.status_code == 403
    assert not sig_file.exists()

    # Submit real Membrane T2 proposal via /sign/propose
    r_prop = client.post(
        "/api/f13/office/sign/propose",
        json={"file_path": "live.pdf", "signer_label": "alice-personal"},
    )
    assert r_prop.status_code == 200, r_prop.text
    prop_data = r_prop.json()
    assert prop_data["decision"] == "awaiting_confirm"
    pid = prop_data["proposal_id"]

    # Unconfirmed proposal -> 403 and zero .sig.json
    r_unconf = client.post(
        "/api/f13/office/sign",
        json={
            "file_path": "live.pdf",
            "user_private_key_pem": priv_pem,
            "signer_label": "alice-personal",
            "proposal_id": pid,
        },
    )
    assert r_unconf.status_code == 403
    assert not sig_file.exists()

    # User confirms proposal through real Membrane SQLite
    mm_confirm = Membrane(state_dir)
    try:
        mm_confirm.confirm_proposal(pid, actor="user", read_back_confirmed=True)
    finally:
        mm_confirm.close()

    # Now /sign succeeds with 200 and writes valid .sig.json
    r_sign = client.post(
        "/api/f13/office/sign",
        json={
            "file_path": "live.pdf",
            "user_private_key_pem": priv_pem,
            "signer_label": "alice-personal",
            "proposal_id": pid,
        },
    )
    assert r_sign.status_code == 200, r_sign.text
    assert sig_file.is_file()

    r_ver = client.post(
        "/api/f13/office/verify-signature",
        json={
            "file_path": "live.pdf",
            "sig_path": "live.pdf.sig.json",
            "user_public_key_pem": pub_pem,
        },
    )
    assert r_ver.status_code == 200
    assert r_ver.json()["result"]["valid"] is True


def test_ed25519_denied_key_fingerprints_and_system_rauc_keyring(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    priv = ed25519.Ed25519PrivateKey.generate()
    pub = priv.public_key()
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_pem = pub.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    raw_pub = pub.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    expected_fp = hashlib.sha256(raw_pub).hexdigest()

    create_simple_pdf("Release Check", ["Body"], "doc.pdf", workspace_root=tmp_path)
    sig_file = tmp_path / "doc.pdf.sig.json"

    # 1. Direct caller-passed denied_fingerprints refuses even with innocent label "alice-personal"
    assert isinstance(DENIED_KEY_FINGERPRINTS, frozenset)
    with pytest.raises(ReleaseKeyRefusedError, match="denylist"):
        sign_document_local(
            "doc.pdf",
            workspace_root=tmp_path,
            user_private_key_pem=priv_pem,
            signer_label="alice-personal",
            proposal_id="prop-fp-1",
            denied_fingerprints={expected_fp},
        )
    assert not sig_file.exists()

    # 2. load_system_denied_key_fingerprints extracts raw Ed25519 fingerprint from X.509 cert AND PEM public key
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "rauc-test-signer")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(pub)
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(private_key=priv, algorithm=None)
    )
    keyring_pem = tmp_path / "keyring.pem"
    keyring_pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    loaded_from_cert = load_system_denied_key_fingerprints(extra_cert_paths=[keyring_pem])
    assert expected_fp in loaded_from_cert

    pub_file = tmp_path / "release_pub.pem"
    pub_file.write_text(pub_pem, encoding="utf-8")
    loaded_from_pub = load_system_denied_key_fingerprints(extra_cert_paths=[pub_file])
    assert expected_fp in loaded_from_pub

    # Refused via denied_cert_paths even with innocent label
    with pytest.raises(ReleaseKeyRefusedError, match="denylist"):
        sign_document_local(
            "doc.pdf",
            workspace_root=tmp_path,
            user_private_key_pem=priv_pem,
            signer_label="alice-personal",
            proposal_id="prop-fp-2",
            denied_cert_paths=[keyring_pem],
        )
    assert not sig_file.exists()

    # 3. Router-level enforcement: patched DENIED_KEY_FINGERPRINTS -> HTTP 403 and zero .sig.json written
    monkeypatch.setattr(office_studio, "DENIED_KEY_FINGERPRINTS", frozenset({expected_fp}))
    app, state = _make_office_app(tmp_path)
    client = TestClient(app)
    headers = {"x-hive-token": "test-tok", "origin": "http://127.0.0.1"}

    r_prop = client.post(
        "/api/f13/office/sign/propose",
        headers=headers,
        json={"file_path": "doc.pdf", "signer_label": "alice-personal"},
    )
    assert r_prop.status_code == 200
    pid = r_prop.json()["proposal_id"]
    state["confirm_proposal"](pid)

    r_denied = client.post(
        "/api/f13/office/sign",
        headers=headers,
        json={
            "file_path": "doc.pdf",
            "user_private_key_pem": priv_pem,
            "signer_label": "alice-personal",
            "proposal_id": pid,
        },
    )
    assert r_denied.status_code == 403
    assert not sig_file.exists()


def test_guest_and_hive_read_isolation_on_office_documents(tmp_path: Path):
    app, state = _make_office_app(tmp_path)
    client = TestClient(app)
    headers = {"x-hive-token": "test-tok", "origin": "http://127.0.0.1"}

    create_docx("Private", ["Secret memo"], "priv.docx", workspace_root=tmp_path)
    create_simple_pdf("Private PDF", ["Confidential"], "priv.pdf", workspace_root=tmp_path)
    priv_pem, pub_pem = _generate_ed25519_pem_pair()
    signed = sign_document_local(
        "priv.pdf",
        workspace_root=tmp_path,
        user_private_key_pem=priv_pem,
        signer_label="alice-personal",
        proposal_id="prop-iso-1",
    )

    # Normal user actor (non-guest) can read
    assert client.post("/api/f13/office/docx/read", headers=headers, json={"docx_path": "priv.docx"}).status_code == 200
    assert client.post("/api/f13/office/pdf/inspect", headers=headers, json={"pdf_path": "priv.pdf"}).status_code == 200
    assert client.post(
        "/api/f13/office/verify-signature",
        headers=headers,
        json={"file_path": "priv.pdf", "sig_path": signed["sig_path"], "user_public_key_pem": pub_pem},
    ).status_code == 200

    # Guest mode: 403 on all document-reading routes; 200 on /status and /translate/status
    state["guest"] = True
    assert client.get("/api/f13/office/status", headers=headers).status_code == 200
    assert client.get("/api/f13/office/translate/status", headers=headers).status_code == 200
    assert client.post("/api/f13/office/docx/read", headers=headers, json={"docx_path": "priv.docx"}).status_code == 403
    assert client.post("/api/f13/office/pdf/inspect", headers=headers, json={"pdf_path": "priv.pdf"}).status_code == 403
    assert client.post(
        "/api/f13/office/verify-signature",
        headers=headers,
        json={"file_path": "priv.pdf", "sig_path": signed["sig_path"], "user_public_key_pem": pub_pem},
    ).status_code == 403

    # HIVE actor (non-guest): 403 on all document-reading routes; 200 on /status and /translate/status
    state["guest"] = False
    state["actor"] = "hive"
    assert client.get("/api/f13/office/status", headers=headers).status_code == 200
    assert client.get("/api/f13/office/translate/status", headers=headers).status_code == 200
    assert client.post("/api/f13/office/docx/read", headers=headers, json={"docx_path": "priv.docx"}).status_code == 403
    assert client.post("/api/f13/office/pdf/inspect", headers=headers, json={"pdf_path": "priv.pdf"}).status_code == 403
    assert client.post(
        "/api/f13/office/verify-signature",
        headers=headers,
        json={"file_path": "priv.pdf", "sig_path": signed["sig_path"], "user_public_key_pem": pub_pem},
    ).status_code == 403


def test_corrupt_docx_bad_zip_returns_400_not_500(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    app, _ = _make_office_app(tmp_path)
    client = TestClient(app)
    headers = {"x-hive-token": "test-tok", "origin": "http://127.0.0.1"}

    # 1. Completely invalid non-ZIP bytes with .docx extension -> 400
    garbage = tmp_path / "garbage.docx"
    garbage.write_bytes(b"NOT A REAL ZIP FILE AT ALL 1234567890")
    r_garb = client.post("/api/f13/office/docx/read", headers=headers, json={"docx_path": "garbage.docx"})
    assert r_garb.status_code == 400

    # 2. Valid ZIP central directory but corrupted compressed payload / CRC -> 400 (never 500)
    create_docx("Good", ["Payload to corrupt"], "corrupt_crc.docx", workspace_root=tmp_path)
    crc_path = tmp_path / "corrupt_crc.docx"
    raw = bytearray(crc_path.read_bytes())
    # Corrupt the local file header / compressed stream of word/document.xml while keeping EOCD intact
    doc_marker = raw.find(b"word/document.xml")
    assert doc_marker > 0
    payload_offset = doc_marker + len(b"word/document.xml") + 2
    raw[payload_offset : payload_offset + 8] = b"\xff\x00\xfe\x01\xfd\x02\xfc\x03"
    crc_path.write_bytes(bytes(raw))
    r_crc = client.post("/api/f13/office/docx/read", headers=headers, json={"docx_path": "corrupt_crc.docx"})
    assert r_crc.status_code == 400

    # 3. Direct zipfile.BadZipFile mapped cleanly to HTTP 400 in router error mapper
    from scaffold.coordinator import routes_f13_office

    def _raise_bad_zip(*args: Any, **kwargs: Any) -> Any:
        raise zipfile.BadZipFile("simulated truncated zip archive")

    monkeypatch.setattr(routes_f13_office, "read_docx_text", _raise_bad_zip)
    r_bad = client.post("/api/f13/office/docx/read", headers=headers, json={"docx_path": "garbage.docx"})
    assert r_bad.status_code == 400
    assert "truncated zip" in r_bad.json()["detail"]


def test_subprocess_endpoints_offloaded_via_asyncio_to_thread(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify inspect_pdf, merge_pdfs, split_pdf_pages, and ocr_image_to_text_sidecar use asyncio.to_thread."""
    from scaffold.coordinator import routes_f13_office

    create_simple_pdf("A", ["Page 1"], "a.pdf", workspace_root=tmp_path)
    create_simple_pdf("B", ["Page 1"], "b.pdf", workspace_root=tmp_path)
    Image.new("RGB", (32, 32), color=(255, 255, 255)).save(tmp_path / "img.png")

    offloaded: list[str] = []
    real_to_thread = asyncio.to_thread

    async def spy_to_thread(func: Any, *args: Any, **kwargs: Any) -> Any:
        offloaded.append(getattr(func, "__name__", str(func)))
        return await real_to_thread(func, *args, **kwargs)

    fake_bin = tmp_path / "fake_bin"
    fake_bin.write_bytes(b"stub")
    monkeypatch.setattr(routes_f13_office.asyncio, "to_thread", spy_to_thread)
    monkeypatch.setattr(office_studio, "find_qpdf_binary", lambda override=None: fake_bin)
    monkeypatch.setattr(office_studio, "find_tesseract_binary", lambda override=None: fake_bin)

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
        if "--show-npages" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="1\n", stderr="")
        if "--is-encrypted" in cmd:
            return subprocess.CompletedProcess(cmd, 2, stdout="", stderr="")
        if "--pages" in cmd:
            create_simple_pdf("Out", ["P1"], Path(cmd[-1]), workspace_root=tmp_path)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout=b"OCR THREAD OK\n", stderr=b"")

    monkeypatch.setattr(office_studio.subprocess, "run", fake_run)

    app, _ = _make_office_app(tmp_path)
    client = TestClient(app)
    headers = {"x-hive-token": "test-tok", "origin": "http://127.0.0.1"}

    assert client.post("/api/f13/office/pdf/inspect", headers=headers, json={"pdf_path": "a.pdf"}).status_code == 200
    assert client.post("/api/f13/office/pdf/merge", headers=headers, json={"pdf_paths": ["a.pdf", "b.pdf"], "output_path": "m.pdf"}).status_code == 200
    assert client.post("/api/f13/office/pdf/split", headers=headers, json={"pdf_path": "a.pdf", "page_range": "1", "output_path": "s.pdf"}).status_code == 200
    assert client.post("/api/f13/office/ocr/sidecar", headers=headers, json={"image_path": "img.png", "output_txt": "o.txt"}).status_code == 200

    assert offloaded == [
        "inspect_pdf",
        "merge_pdfs",
        "split_pdf_pages",
        "ocr_image_to_text_sidecar",
    ]
