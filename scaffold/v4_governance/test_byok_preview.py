"""Tests for COMP-12 BYOK dry preview (D16/A1: zero network, zero keys, P0 blocked)."""
from __future__ import annotations

import ast
from pathlib import Path

from scaffold.v4_governance import byok_preview as bp


def test_zero_network_imports_and_no_key_param():
    src = Path(bp.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden = {"socket", "urllib", "httpx", "requests", "http", "aiohttp"}
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports += [a.name.split(".")[0] for a in node.names if a.name.split(".")[0] in forbidden]
        elif isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in forbidden:
            imports.append(node.module.split(".")[0])
    assert imports == []
    assert "api_key" not in bp.build_byok_preview.__code__.co_varnames


def test_p0_and_never_egress_blocked_from_ever_becoming_sendable():
    for dc in (None, "", "P0", "speech", "sensor-derived"):
        out = bp.build_byok_preview("secret note alice@example.com", data_class=dc)
        assert out["would_be_sendable"] is False
        assert out["live_send_enabled"] is False
        assert out["api_key_accepted"] is False
        assert out["d16_enforced"] is True
        assert out["redacted_payload"] is None
        assert out["estimated_cost_usd"] == "unknown"


def test_p1_redacts_secrets_and_reports_unknown_or_sourced_price():
    sample = "Email alice@example.com with Bearer secret_token_123456 and key sk-1234567890abcdef"
    unknown = bp.build_byok_preview(sample, data_class="P1", provider="example", model="m1")
    assert unknown["would_be_sendable"] is True and unknown["live_send_enabled"] is False
    assert "alice@example.com" not in unknown["redacted_payload"]
    assert "secret_token_123456" not in unknown["redacted_payload"]
    assert "sk-1234567890abcdef" not in unknown["redacted_payload"]
    assert unknown["estimated_cost_usd"] == "unknown" and unknown["price_source"] == "unknown"

    priced = bp.build_byok_preview(
        sample,
        data_class="P1",
        provider="example",
        model="m1",
        price_table={"example": {"input_usd_per_1m": 1.0, "output_usd_per_1m": 2.0, "source": "manual-rate-sheet-2026"}},
        expected_output_tokens=100,
    )
    assert isinstance(priced["estimated_cost_usd"], float)
    assert priced["price_source"] == "manual-rate-sheet-2026"

    extra_keys = (
        "nvapi-1234567890abcdef "
        "hf_1234567890abcdef "
        "github_pat_1234567890abcdef "
        "glpat-1234567890abcdef"
    )
    extra_out = bp.build_byok_preview(extra_keys, data_class="P1", provider="example", model="m1")
    for tok in extra_keys.split():
        assert tok not in extra_out["redacted_payload"], f"token leaked: {tok}"
