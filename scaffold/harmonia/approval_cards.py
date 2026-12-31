"""Per-Site T2 Approval-Card Engine (Phase 3 #8 Nod pattern — Zero Docker!).

Harvests Nod's human-in-the-loop per-site approval card UX directly into Harmonia without
Docker (complying with D22 rootless Podman / native Python):
- Every card is pinned to one exact public DNS hostname (wildcards, IP literals, private/
  loopback/link-local addresses like 169.254.169.254 are strictly forbidden).
- Only `P1` and `P2` data classes are permitted (fail-closed: empty, unknown, or `P0*`
  values are treated as private `P0` and refused).
- Confirmation enforces Charter A9 (`keyboard`/`pointer`/`touch` only; `voice` is refused).
- Cards are single-use by default and revoke immediately when `STOP` is latched.
"""
from __future__ import annotations

import ipaddress
import re
import time
import uuid
from dataclasses import asdict, dataclass
from typing import Any

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
ALLOWED_VERBS = frozenset({"GET", "POST", "PUT", "DOWNLOAD"})
ALLOWED_CONFIRM_MODES = frozenset({"keyboard", "pointer", "touch"})
ALLOWED_EGRESS_DATA_CLASSES = frozenset({"P1", "P2"})
_FORBIDDEN_TLDS = (".local", ".localhost", ".internal", ".home.arpa", ".lan")


def validate_site_host(host: str) -> str:
    clean = str(host or "").strip().lower().rstrip(".")
    if "*" in clean or not _HOST_RE.fullmatch(clean):
        raise ValueError(f"approval card requires one exact hostname (no wildcards): {host!r}")
    # Reject IP literals AND alternative numeric IP spellings (127.1, 0x7f.1, 0177.0.0.1, 169.254.43518)
    try:
        ipaddress.ip_address(clean)
        raise ValueError(f"IP literal addresses are forbidden on site approval cards: {host!r}")
    except ValueError as exc:
        if "IP literal" in str(exc):
            raise
    last_label = clean.rsplit(".", 1)[-1]
    if last_label.isdigit() or last_label.startswith("0x"):
        raise ValueError(f"numeric/hex IP-style hostnames are forbidden on site approval cards: {host!r}")
    if clean == "localhost" or any(clean.endswith(tld) for tld in _FORBIDDEN_TLDS):
        raise ValueError(f"private/local hostnames are forbidden on external site approval cards: {host!r}")
    return clean


@dataclass
class SiteApprovalCard:
    card_id: str
    site_host: str
    verb: str
    purpose: str
    data_class: str
    created_at: float
    expires_at: float
    single_use: bool = True
    state: str = "pending"  # pending | approved | consumed | denied | revoked
    confirm_mode: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SiteApprovalCardStore:
    """In-memory / serializable per-site T2 approval card lifecycle manager."""

    def __init__(self, *, clock: Any = time.time) -> None:
        self._clock = clock
        self._cards: dict[str, SiteApprovalCard] = {}

    def issue(
        self,
        *,
        site_host: str,
        verb: str,
        purpose: str,
        data_class: str = "P1",
        ttl_s: int = 300,
        single_use: bool = True,
    ) -> SiteApprovalCard:
        clean_host = validate_site_host(site_host)
        clean_verb = str(verb or "").strip().upper()
        if clean_verb not in ALLOWED_VERBS:
            raise ValueError(f"unsupported verb {verb!r}")
        clean_dc = str(data_class or "").strip().upper()
        if clean_dc not in ALLOWED_EGRESS_DATA_CLASSES:
            raise PermissionError(
                f"Charter P0: only P1/P2 data classes may receive site approval cards; {data_class!r} treated as P0 and refused"
            )
        ttl = max(30, min(1800, int(ttl_s)))
        now = float(self._clock())
        card = SiteApprovalCard(
            card_id=f"card-{uuid.uuid4().hex[:12]}",
            site_host=clean_host,
            verb=clean_verb,
            purpose=" ".join(str(purpose or "").split())[:240] or "site request",
            data_class=clean_dc,
            created_at=now,
            expires_at=now + ttl,
            single_use=bool(single_use),
        )
        self._cards[card.card_id] = card
        return card

    def approve(self, card_id: str, *, confirm_mode: str, stopped: bool = False) -> SiteApprovalCard:
        if stopped:
            self.revoke_all()
            raise PermissionError("STOP is latched; all pending/active approval cards revoked")
        mode = str(confirm_mode or "").strip().lower()
        if mode not in ALLOWED_CONFIRM_MODES:
            raise PermissionError(f"A9: confirm_mode {mode!r} is forbidden (use keyboard/pointer/touch)")
        card = self._cards.get(card_id)
        if card is None:
            raise KeyError(f"unknown card_id: {card_id}")
        if float(self._clock()) > card.expires_at:
            card.state = "revoked"
            raise TimeoutError("approval card has expired")
        if card.state != "pending":
            raise ValueError(f"card is not pending (state={card.state})")
        card.state = "approved"
        card.confirm_mode = mode
        return card

    def consume(self, card_id: str, *, site_host: str, verb: str, stopped: bool = False) -> dict[str, Any]:
        if stopped:
            self.revoke_all()
            return {"ok": False, "error": "STOP is latched"}
        card = self._cards.get(card_id)
        if card is None:
            return {"ok": False, "error": "unknown card_id"}
        if float(self._clock()) > card.expires_at:
            card.state = "revoked"
            return {"ok": False, "error": "card expired"}
        if card.state != "approved":
            return {"ok": False, "error": f"card not approved (state={card.state})"}
        if validate_site_host(site_host) != card.site_host or str(verb).upper() != card.verb:
            return {"ok": False, "error": "host or verb mismatch against pinned approval card"}
        if card.single_use:
            card.state = "consumed"
        return {"ok": True, "card_id": card.card_id, "site_host": card.site_host, "verb": card.verb}

    def revoke_all(self) -> int:
        n = 0
        for c in self._cards.values():
            if c.state in ("pending", "approved"):
                c.state = "revoked"
                n += 1
        return n
