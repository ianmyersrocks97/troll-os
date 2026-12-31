"""Unit tests for offline secret scanner and isolated static security-audit skill (Phase 1 #6)."""
from __future__ import annotations

from pathlib import Path

from scaffold.harmonia.secret_scan import redact_secret, scan_directory, scan_text, shannon_entropy
from scaffold.skills.security_audit import audit_directory, audit_file, format_markdown_report


def test_secret_scan_detects_and_redacts_without_leaking_raw_secret():
    fake_gh = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
    fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
    # Note: AKIAIOSFODNN7EXAMPLE contains "example", so use a non-placeholder synthetic key
    fake_aws_realish = "AKIA" + "9X7K2M4P8Q3R6T1V"
    fake_pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEpAIBAAKCAQEA\n-----END RSA PRIVATE KEY-----"
    fake_hf = "hf_" + "AbCdEfGhIjKlMnOpQrStUvWxYz1234"
    fake_nv = "nvapi-" + "AbCdEfGhIjKlMnOpQrStUvWxYz123456"
    sample = (
        f'TOKEN = "{fake_gh}"\n'
        f'AWS = "{fake_aws_realish}"\n'
        f'AWS_PLACEHOLDER = "{fake_aws}"\n'
        f'{fake_pem}\n'
        f'HF_TOKEN={fake_hf}\n'
        f'NVIDIA_KEY={fake_nv}\n'
        'OPENAI_API_KEY="k9#Vm2!qL8xP4$nR7zW1@cT5yB3&jH6"\n'
        'AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYz9AbCdEf12\n'
        'DB_PASSWORD=zX9!kM2@qP7#wL4$nR8%vB1^\n'
        '{"api_key": "pQ4#mN8!zK2@rT6$vW9%xL1&bC3"}\n'
        'password = "changeme_placeholder_value_123456"\n'
    )
    hits = scan_text(sample, source="sample.py")
    rules = {h.rule_id for h in hits}
    assert "GITHUB_PAT" in rules
    assert "AWS_ACCESS_KEY_ID" in rules
    assert "PEM_PRIVATE_KEY" in rules
    assert "HUGGINGFACE_TOKEN" in rules
    assert "NVIDIA_API_KEY" in rules
    assert "HIGH_ENTROPY_SECRET" in rules
    assert sum(1 for h in hits if h.rule_id == "HIGH_ENTROPY_SECRET") == 4

    # Regression for quadratic backtracking & O(k^2) overlap check on crafted dense secret lines (B4)
    import time
    t0 = time.perf_counter()
    assert scan_text("A" * 50_000, source="huge.json") == []
    assert scan_text("-eyJaaaaaaaaaaa" * 10_000, source="crafted.txt") == []
    dense = ("api_key=" + "k9Vm2qL8xP4nR7zW1cT5yB3jH6 ") * 3000  # ~105 KB of repeated secrets on 1 line
    dense_hits = scan_text(dense, source="dense.txt")
    assert len(dense_hits) == 3000
    assert (time.perf_counter() - t0) < 1.0

    # Raw secrets must NEVER appear in redacted output
    serialized = " ".join(h.redacted_match for h in hits)
    assert fake_gh not in serialized
    assert fake_aws_realish not in serialized
    assert "k9#Vm2!qL8xP4$nR7zW1@cT5yB3&jH6" not in serialized
    assert redact_secret("short") == "<redacted>"
    assert shannon_entropy("aaaaaaaa") == 0.0


def test_secret_scan_respects_ignore_marker_and_skips_binary(tmp_path: Path):
    (tmp_path / "clean.py").write_text('TOKEN = "ghp_A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"  # secret-scan: ignore\n', encoding="utf-8")
    (tmp_path / "blob.bin").write_bytes(b"\x00\x01\x02ghp_A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8")
    node_mod = tmp_path / "node_modules"
    node_mod.mkdir()
    (node_mod / "ignored.js").write_text('const t = "ghp_A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8";\n', encoding="utf-8")

    res = scan_directory(tmp_path)
    assert res["ok"] is True
    assert res["finding_count"] == 0


def test_security_audit_detects_python_and_js_risks(tmp_path: Path):
    py_bad = tmp_path / "bad_api.py"
    py_bad.write_text(
        "import os, subprocess, pickle, yaml\n"
        "@router.post('/danger')\n"
        "async def danger(request):\n"
        "    subprocess.run('ls', shell=True)\n"
        "    os.system('echo hi')\n"
        "    eval('1+1')\n"
        "    pickle.loads(b'x')\n"
        "    yaml.load('a: 1')\n"
        "    host = '0.0.0.0'\n"
        "    return {'ok': True}\n",
        encoding="utf-8",
    )
    js_bad = tmp_path / "bad_ui.js"
    js_bad.write_text(
        "el.innerHTML = userInput;\n"
        "const fn = new Function('return 1');\n",
        encoding="utf-8",
    )
    py_good = tmp_path / "good_api.py"
    py_good.write_text(
        "@router.post('/safe')\n"
        "async def safe(request):\n"
        "    guard_mutating(request, ctx)\n"
        "    host = '127.0.0.1'\n"
        "    return {'ok': True}\n",
        encoding="utf-8",
    )

    rep = audit_directory(tmp_path)
    assert rep["ok"] is False
    rules = {f["rule_id"] for f in rep["findings"]}
    assert {
        "PY-SUBPROCESS-SHELL",
        "PY-DYNAMIC-EXEC",
        "PY-UNSAFE-DESER",
        "PY-UNBOUND-BIND",
        "PY-ROUTE-NO-GUARD",
        "JS-XSS-SINK",
        "JS-EVAL-SINK",
    }.issubset(rules)

    # Good file produces zero findings
    assert audit_file(py_good, root=tmp_path) == []

    md = format_markdown_report(rep)
    assert "Offline Security Audit Report" in md
    assert "PY-ROUTE-NO-GUARD" in md
