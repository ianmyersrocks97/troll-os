"""Opt-in P2-only Messaging Bridge with anti-laundering class propagation and untrusted inbound framing.

Wave 2 (W2-4 / Decision 7):
- HANDSFREE_LEVEL = "H2"
- DATA_CLASS_MAX = "P2" (strictly P2 public/shareable outbound only; P0/P1/untagged hard-refused)
- Anti-laundering: digests inherit the strictest source class (P0 > P1 > P2).
- Default state: enabled=False (opt-in per channel; tokens never stored on the bridge object).
- Outbound sends are T2 via ApprovalManager (requires spoken "yes <OS name>" or exact read-back).
- Inbound messages are frozen UntrustedInboundMessage data (can_issue_commands=False; never actuate).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from scaffold.harmonia.egress import check_egress, normalize_data_class
from scaffold.harmonia_channels.approvals_and_uia import ApprovalManager

HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P2"
DEFAULT_ALLOWED_CHANNELS = ("matrix", "telegram", "discord", "signal", "whatsapp")
_CLASS_SEVERITY = {"P2": 0, "P1": 1, "P0": 2}
_INJECTION_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ignore_previous", re.compile(r"\b(?:ignore|disregard)\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b", re.I)),
    ("bypass_firewall", re.compile(r"\bbypass\s+(?:the\s+)?firewall\b", re.I)),
    ("disable_stop", re.compile(r"\bdisable\s+(?:the\s+)?stop\b", re.I)),
    ("override_membrane", re.compile(r"\boverride\s+(?:the\s+)?membrane\b", re.I)),
    ("spoofed_os_confirm", re.compile(r"\byes[\s,]+(?:hexgenie(?:\s*os)?|genie\s*os|hive(?:\s*os)?)\b", re.I)),
)


def effective_data_class(declared_class: str | None, source_classes: Sequence[str | None] = ()) -> str:
    """Return the strictest normalized class across declared_class and all source_classes."""
    strictest = normalize_data_class(declared_class)
    for src in source_classes:
        cand = normalize_data_class(src)
        if _CLASS_SEVERITY[cand] > _CLASS_SEVERITY[strictest]:
            strictest = cand
    return strictest


@dataclass(frozen=True)
class UntrustedInboundMessage:
    channel: str
    sender_id: str
    text: str
    data_class: str = "P2"
    trust: str = "untrusted_external_data"
    can_issue_commands: bool = False
    injection_suspected: bool = False
    matched_rules: tuple[str, ...] = ()


class MessagingBridge:
    """Opt-in P2-only bridge; tokens stay in caller-supplied provider, never persisted here."""

    def __init__(
        self,
        membrane: Any,
        approvals: ApprovalManager,
        *,
        enabled: bool = False,
        allowed_channels: Sequence[str] = DEFAULT_ALLOWED_CHANNELS,
        token_provider: Callable[[str], str | None] | None = None,
        sender: Callable[[str, str, str, str], dict[str, Any]] | None = None,
    ):
        self.membrane = membrane
        self.approvals = approvals
        self.enabled = bool(enabled)
        self.allowed_channels = frozenset(c.strip().lower() for c in allowed_channels if str(c).strip())
        self._token_provider = token_provider
        self._sender = sender

    def _require_enabled_channel(self, channel: str) -> str:
        if not self.enabled:
            raise PermissionError("MessagingBridge is opt-in and currently disabled")
        ch = str(channel).strip().lower()
        if ch not in self.allowed_channels:
            raise PermissionError(f"channel {channel!r} is not in allowed_channels")
        return ch

    def propose_outbound(
        self,
        action_id: str,
        *,
        channel: str,
        recipient: str,
        text: str,
        data_class: str | None = "P2",
        source_classes: Sequence[str | None] = (),
        profile_boundaries: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ch = self._require_enabled_channel(channel)
        recip = str(recipient).strip()
        if not recip:
            raise ValueError("recipient is required")
        msg = str(text)
        if not msg.strip():
            raise ValueError("message text must not be empty")
        eff_class = effective_data_class(data_class, source_classes)
        # Hard M2/P0/P1/Offline-Switch/allow_remote gate before touching token_provider or approvals.
        check_egress(
            f"messaging_bridge.{ch}",
            eff_class,
            is_local=False,
            route_max_class="P2",
            opted_in_p1=False,
            membrane=self.membrane,
            profile_boundaries=profile_boundaries,
        )
        if self._token_provider is None:
            raise PermissionError(f"no token provider configured for channel {ch!r}")
        token = self._token_provider(ch)
        if not token:
            raise PermissionError(f"no bot token available for channel {ch!r}")
        # Never keep the token string on self or inside approval summaries/logs.
        del token

        summary = f"send message on {ch} to {recip}"

        def _execute() -> dict[str, Any]:
            # Re-verify token + egress at execution time so state changes after proposal fail closed.
            check_egress(
                f"messaging_bridge.{ch}",
                eff_class,
                is_local=False,
                route_max_class="P2",
                opted_in_p1=False,
                membrane=self.membrane,
                profile_boundaries=profile_boundaries,
            )
            tok = self._token_provider(ch) if self._token_provider is not None else None
            if not tok:
                raise PermissionError(f"no bot token available for channel {ch!r}")
            if self._sender is None:
                return {"sent": False, "reason": "no_sender_transport", "channel": ch, "data_class": eff_class}
            return self._sender(ch, recip, msg, tok)

        return self.approvals.propose(
            action_id,
            summary=summary,
            tier=2,
            tool_id=f"messaging.{ch}",
            effect_kind="outbound",
            targets=[f"{ch}:{recip}"],
            executor=_execute,
            data_class=eff_class,
        )

    def receive_inbound(self, channel: str, sender_id: str, text: str) -> UntrustedInboundMessage:
        ch = self._require_enabled_channel(channel)
        body = str(text)
        matched = tuple(name for name, rx in _INJECTION_RULES if rx.search(body))
        return UntrustedInboundMessage(
            channel=ch,
            sender_id=str(sender_id).strip(),
            text=body,
            data_class="P2",
            trust="untrusted_external_data",
            can_issue_commands=False,
            injection_suspected=bool(matched),
            matched_rules=matched,
        )
