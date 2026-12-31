"""Tests for Nod-inspired Per-Site T2 Approval-Card Engine (#8)."""
from __future__ import annotations

import pytest

from scaffold.harmonia.approval_cards import SiteApprovalCardStore


def test_site_approval_cards_pinning_a9_single_use_and_stop_revoke():
    now = [1000.0]
    store = SiteApprovalCardStore(clock=lambda: now[0])

    # Wildcards, IP literals, numeric/hex IP spellings, and non-P1/P2 data classes are strictly refused
    with pytest.raises(ValueError, match="no wildcards"):
        store.issue(site_host="*.github.com", verb="GET", purpose="bad")
    for bad_ip in ("169.254.169.254", "127.1", "0x7f.1", "0177.0.0.1", "169.254.43518"):
        with pytest.raises(ValueError):
            store.issue(site_host=bad_ip, verb="GET", purpose="metadata")
    for bad_dc in ("P0", "", "private", "secret", "P0-journal"):
        with pytest.raises(PermissionError, match="Charter P0"):
            store.issue(site_host="api.github.com", verb="POST", purpose="leak", data_class=bad_dc)

    card = store.issue(site_host="api.github.com", verb="GET", purpose="Check release sha256", data_class="P1", ttl_s=120)
    assert card.state == "pending"

    # Voice approval refused (A9)
    with pytest.raises(PermissionError, match="A9"):
        store.approve(card.card_id, confirm_mode="voice")

    # Pointer approval succeeds
    store.approve(card.card_id, confirm_mode="pointer")

    # Host mismatch rejected
    bad = store.consume(card.card_id, site_host="evil.example.com", verb="GET")
    assert bad["ok"] is False

    # Exact match consumes single-use card
    ok = store.consume(card.card_id, site_host="api.github.com", verb="GET")
    assert ok["ok"] is True

    # Replay refused
    replay = store.consume(card.card_id, site_host="api.github.com", verb="GET")
    assert replay["ok"] is False

    # STOP revokes all pending/approved cards immediately
    c2 = store.issue(site_host="releases.example.org", verb="DOWNLOAD", purpose="Fetch pinned zip", data_class="P1")
    store.approve(c2.card_id, confirm_mode="keyboard")
    stop_res = store.consume(c2.card_id, site_host="releases.example.org", verb="DOWNLOAD", stopped=True)
    assert stop_res["ok"] is False
    assert c2.state == "revoked"
