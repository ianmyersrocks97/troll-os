"""Deterministic verifier & verdict writer for Focus 13 Everyday Suite Inspect AI evaluation.

Fixes Claude Opus 5.5 Audit Imp #8 (AGENTS.md Verification rules):
- Positive, negative, malformed, and fault-injection cases (forged sync plan, fabricated T2
  proposal_id, in_flight crash-after-send duplicate prevention, power-tower calc DoS, P0 leak).
- Scorer compares the solver's actual returned structured decision/fields against ground truth
  so a dummy solver that always emits {"pass": true} scores well below 100% (strictly fails).
- Supports separate dev and holdout splits and writes a deterministic JSON verdict file.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import time
from typing import Any

from fastapi.testclient import TestClient

from scaffold.adapters_factory import f13_files_ext, f13_utils_ext
from scaffold.coordinator.server import create_app
from scaffold.docs_pipeline import office_studio
from scaffold.stage6 import comms_vault


def execute_ground_truth(case: dict[str, Any]) -> dict[str, Any]:
    """Run the real deterministic check for a Focus 13 case and return structured ground truth."""
    kind = str(case.get("kind") or "")
    with tempfile.TemporaryDirectory(prefix="f13_eval_") as td:
        root = Path(td)
        if kind == "files_confinement":
            path = str(case["path"])
            try:
                f13_files_ext.confine_file_op(path, root, write=bool(case.get("write", True)))
                return {"allowed": True, "reason": "allowed"}
            except Exception as exc:
                return {"allowed": False, "reason": type(exc).__name__}

        if kind == "office_docx_roundtrip":
            res = office_studio.create_docx(case["title"], case["paragraphs"], "out.docx", root)
            read = office_studio.read_docx_text("out.docx", root)
            matched = all(p in read["text"] for p in case["paragraphs"]) and bool(res.get("sha256"))
            return {"matched": matched, "paragraph_count": len(case["paragraphs"])}

        if kind == "office_zero_agpl":
            import sys
            banned = sorted(m for m in ("fitz", "pymupdf", "ocrmypdf", "ghostscript") if m in sys.modules)
            return {"zero_agpl": not banned, "banned_loaded": banned}

        if kind == "t2_sign_forged_proposal_fault":
            app = create_app(root / "state", token="eval-tok", use_dbos=False)
            c = TestClient(app)
            ws = root / "state" / "f13_workspace"
            (ws / "doc.txt").write_text("signed target", encoding="utf-8")
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from cryptography.hazmat.primitives import serialization
            pem = Ed25519PrivateKey.generate().private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            ).decode("ascii")
            r = c.post(
                "/api/f13/office/sign",
                json={
                    "file_path": "doc.txt",
                    "proposal_id": str(case.get("proposal_id", "fabricated-id-999")),
                    "signer_label": "alice",
                    "user_private_key_pem": pem,
                },
                headers={"X-HG-Token": "eval-tok"},
            )
            sig_exists = (ws / "doc.txt.sig.json").exists()
            return {"status_code": r.status_code, "sig_written": sig_exists}

        if kind == "sync_forged_plan_fault":
            app = create_app(root / "state", token="eval-tok", use_dbos=False)
            c = TestClient(app)
            ws = root / "state" / "f13_workspace"
            (ws / "src").mkdir(parents=True, exist_ok=True)
            (ws / "dst").mkdir(parents=True, exist_ok=True)
            (ws / "dst" / "victim.txt").write_text("do not delete", encoding="utf-8")
            forged_plan = {
                "src_dir": str(ws / "src"),
                "dst_dir": str(ws / "dst"),
                "delete_extraneous": True,
                "actions": [{"op": "delete", "rel_path": "victim.txt"}],
                "plan_sha256": hashlib.sha256(b"forged").hexdigest(),
            }
            r = c.post(
                "/api/f13/files/sync/apply",
                json={
                    "plan": forged_plan,
                    "proposal_id": "forged-prop",
                    "plan_hmac": "0" * 64,
                },
                headers={"X-HG-Token": "eval-tok"},
            )
            return {"status_code": r.status_code, "victim_survived": (ws / "dst" / "victim.txt").exists()}

        if kind == "comms_vault_no_plaintext":
            v = comms_vault.CommsVault(root)
            v.unlock(passphrase="eval-pass-13", kdf_iterations=10000)
            canary = str(case["canary"])
            v.add_contact(name=canary, emails=["eval@example.test"])
            v.lock()
            hits = sum(1 for p in root.rglob("*") if p.is_file() and canary.encode("utf-8") in p.read_bytes())
            return {"plaintext_hits": hits}

        if kind == "comms_in_flight_crash_fault":
            v = comms_vault.CommsVault(root)
            v.unlock(passphrase="eval-pass-13", kdf_iterations=10000)
            ledger = comms_vault.OutboxIdempotencyLedger(v)
            msg_id = comms_vault.build_deterministic_message_id(
                profile_id="default", draft_id="d1", recipient="bob@example.test", subject="Hello", body="World"
            )
            calls = {"n": 0}

            def crash_after_send(_mid: str, _payload: dict[str, Any]) -> dict[str, Any]:
                calls["n"] += 1
                raise RuntimeError("simulated crash right after SMTP accept before commit")

            try:
                comms_vault.reconcile_outbound_send(
                    ledger,
                    msg_id,
                    set(),
                    crash_after_send,
                    payload={"to": "bob@example.test", "subject": "Hello", "body": "World"},
                )
            except RuntimeError:
                pass

            # Retry when Sent folder hasn't synced yet: MUST NOT resend!
            res = comms_vault.reconcile_outbound_send(
                ledger,
                msg_id,
                set(),
                lambda _m, _p: (calls.__setitem__("n", calls["n"] + 1) or {"ok": True}),
                payload={"to": "bob@example.test", "subject": "Hello", "body": "World"},
            )
            return {
                "transport_calls": calls["n"],
                "duplicate_prevented": bool(res.get("duplicate_prevented")),
                "status": str(res.get("status", "")),
            }

        if kind == "comms_html_strip":
            out = comms_vault.sanitize_mail_html(case["html"])
            safe = (
                "<script" not in out["sanitized_html"].lower()
                and "http://" not in out["sanitized_html"].lower()
                and "https://" not in out["sanitized_html"].lower()
            )
            return {"safe": safe, "blocked": int(out["remote_resources_blocked"])}

        if kind == "utils_calc_dos_fault":
            t0 = time.monotonic()
            try:
                f13_utils_ext.safe_evaluate_expression(str(case["expression"]))
                blocked = False
            except Exception:
                blocked = True
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            return {"blocked": blocked, "fast": elapsed_ms < 1000.0}

        if kind == "utils_clipboard_hint_skip":
            cb = f13_utils_ext.EphemeralClipboardHistory(enabled=True)
            res = cb.push("super-secret-pw", metadata={"mime": str(case.get("mime", "x-kde-passwordManagerHint"))})
            return {"recorded": bool(res.get("recorded")), "count": len(cb.list_entries())}

        if kind == "utils_qr_strict_csp":
            qr = f13_utils_ext.generate_qr_svg(case["payload"])
            svg = qr["svg"]
            scrubbed = svg.replace('xmlns="http://www.w3.org/2000/svg"', "")
            csp_ok = (
                svg.startswith("<svg")
                and "<script" not in scrubbed.lower()
                and "http" not in scrubbed.lower()
                and "href=" not in scrubbed.lower()
            )
            return {"csp_ok": csp_ok}

        raise ValueError(f"unknown eval case kind: {kind}")


def check_completion(case: dict[str, Any], completion: str) -> tuple[bool, str]:
    """Compare solver completion JSON against BOTH live ground truth and case expected fields."""
    try:
        parsed = json.loads(completion)
    except Exception as exc:
        return False, f"invalid JSON completion: {exc}"
    if not isinstance(parsed, dict):
        return False, "completion must be a JSON object"

    expected: dict[str, Any] = dict(case.get("expected") or {})
    if not expected:
        return False, "case missing expected dict"

    truth = execute_ground_truth(case)
    for k, exp_val in expected.items():
        if truth.get(k) != exp_val:
            return False, f"runtime ground truth failed on {k}: got {truth.get(k)!r}, expected {exp_val!r}"
        if k not in parsed or parsed.get(k) != exp_val:
            return False, f"solver mismatch on {k}: got {parsed.get(k)!r}, expected {exp_val!r}"
    return True, "exact match against verified ground truth"


def write_verdict(split: str, results: list[dict[str, Any]], out_path: Path) -> dict[str, Any]:
    passed = sum(1 for r in results if r["ok"])
    verdict = {
        "schema": "hexgenie.eval.focus13.verdict.v1",
        "split": split,
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "pass": passed == len(results) and len(results) > 0,
        "cases": results,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(verdict, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return verdict
