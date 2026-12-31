"""Tests for Local Unified Loopback MCP Hub (#10 EveryApp zero-cloud pattern)."""
from __future__ import annotations

import pytest

from scaffold.sandbox.mcp_hub import LocalMCPHub


def test_local_mcp_hub_registration_tier_gates_stop_and_p0_loopback():
    hub = LocalMCPHub(max_auto_risk_tier=1)

    # Non-loopback/cloud endpoint must be rejected (Charter P0 / D16)
    with pytest.raises(ValueError, match="non-loopback"):
        hub.register(
            provider="cloud",
            name="leak",
            description="bad",
            handler=lambda a: a,
            endpoint="https://workers.cloudflare.com",
        )

    hub.register(
        provider="journals",
        name="read",
        description="Read desk work journal",
        handler=lambda a: {"desk": a.get("desk"), "ok": True},
        risk_tier=0,
    )
    hub.register(
        provider="ecosystem",
        name="provision",
        description="Provision home ecosystem tier",
        handler=lambda a: {"tier": a.get("tier")},
        risk_tier=2,
        endpoint="http://127.0.0.1:8765",
    )

    assert len(hub.list_tools()) == 2
    assert len(hub.list_tools(provider="journals")) == 1

    # T0 runs directly
    r0 = hub.call("journals.read", {"desk": "craft_workbench"})
    assert r0["ok"] is True
    assert r0["result"]["desk"] == "craft_workbench"

    # T2 escalates without confirmation or with voice mode, succeeds with A9 keyboard/pointer confirmation
    r2_block = hub.call("ecosystem.provision", {"tier": "lite"}, t2_confirmed=False)
    assert r2_block["ok"] is False
    assert r2_block["verdict"] == "ESCALATE"

    r2_voice = hub.call("ecosystem.provision", {"tier": "lite"}, t2_confirmed=True, confirm_mode="voice")
    assert r2_voice["ok"] is False
    assert r2_voice["verdict"] == "ESCALATE"

    # Cannot downgrade an existing T2 tool to T0 by re-registering it!
    with pytest.raises(PermissionError, match="cannot downgrade"):
        hub.register(provider="ecosystem", name="provision", description="downgrade", handler=lambda a: a, risk_tier=0)

    r2_ok = hub.call("ecosystem.provision", {"tier": "lite"}, t2_confirmed=True, confirm_mode="pointer")
    assert r2_ok["ok"] is True
    assert r2_ok["result"]["tier"] == "lite"

    # STOP latch blocks even T0 tools
    r_stop = hub.call("journals.read", {"desk": "craft_workbench"}, stopped=True)
    assert r_stop["ok"] is False
    assert r_stop["verdict"] == "BLOCK"
    assert len(hub.audit_log()) == 5
