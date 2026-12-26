"""Opt-in P2-only Messaging Bridge with anti-laundering class propagation and untrusted inbound framing.

Wave 2 (W2-4 / Decision 7):
- HANDSFREE_LEVEL = "H2"
- DATA_CLASS_MAX = "P2" (strictly P2 public/shareable outbound only; P0/P1/untagged hard-refused)
- Anti-laundering: untagged defaults to P0; non-empty source_classes required; strictest class wins.
- Default state: enabled=False (opt-in per channel; tokens never stored on the bridge object).
- Outbound sends are T2 via ApprovalManager (strict recipient validation, body preview & SHA-256 binding).
- Re-checks enabled flag, allowed_channels, and live profile boundaries at send time.
- Inbound messages are frozen UntrustedInboundMessage data classified P0 (can_issue_commands=False; never actuate).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from scaffold.harmonia.egress import check_egress, normalize_data_class
from scaffold.harmonia_channels.approvals_and_uia import ApprovalManager

HANDSFREE_LEVEL = "H2"
DATA_CLASS_MAX = "P2"
DEFAULT_ALLOWED_CHANNELS = ("matrix", "telegram", "discord", "signal", "whatsapp")
_CLASS_SEVERITY = {"P2": 0, "P1": 1, "P0": 2}
_RECIPIENT_RE: dict[str, re.Pattern[str]] = {
    "matrix": re.compile(r"^@[A-Za-z0-9._=-]{1,64}:[A-Za-z0-9.-]{1,64}$"),
    "telegram": re.compile(r"^(?:@[A-Za-z0-9_]{5,32}|-?[0-9]{5,20})$"),
    "discord": re.compile(r"^[0-9]{15,22}$"),
    "signal": re.compile(r"^\+[1-9][0-9]{6,14}$"),
    "whatsapp": re.compile(r"^\+[1-9][0-9]{6,14}$"),
}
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


def _validate_recipient(channel: str, recipient: str) -> str:
    recip = str(recipient).strip()
    rx = _RECIPIENT_RE.get(channel)
    if not recip or (rx is not None and not rx.fullmatch(recip)) or any(ch.isspace() for ch in recip):
        raise ValueError(f"invalid recipient format for channel {channel!r}")
    return recip


@dataclass(frozen=True)
class UntrustedInboundMessage:
    channel: str
    sender_id: str
    text: str
    data_class: str = "P0"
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
        boundaries_provider: Callable[[], dict[str, Any] | None] | None = None,
    ):
        self.membrane = membrane
        self.approvals = approvals
        self.enabled = bool(enabled)
        self.allowed_channels = frozenset(c.strip().lower() for c in allowed_channels if str(c).strip())
        self._token_provider = token_provider
        self._sender = sender
        self._boundaries_provider = boundaries_provider

    def _require_enabled_channel(self, channel: str) -> str:
        if not self.enabled:
            raise PermissionError("MessagingBridge is opt-in and currently disabled")
        ch = str(channel).strip().lower()
        if ch not in self.allowed_channels:
            raise PermissionError(f"channel {channel!r} is not in allowed_channels")
        return ch

    def _resolve_boundaries(
        self,
        static_bounds: dict[str, Any] | None,
        override_provider: Callable[[], dict[str, Any] | None] | None,
    ) -> dict[str, Any] | None:
        provider = override_provider if override_provider is not None else self._boundaries_provider
        if provider is not None:
            return provider()
        return static_bounds

    def propose_outbound(
        self,
        action_id: str,
        *,
        channel: str,
        recipient: str,
        text: str,
        data_class: str | None = None,
        source_classes: Sequence[str | None] = (),
        profile_boundaries: dict[str, Any] | None = None,
        boundaries_provider: Callable[[], dict[str, Any] | None] | None = None,
    ) -> dict[str, Any]:
        ch = self._require_enabled_channel(channel)
        recip = _validate_recipient(ch, recipient)
        msg = str(text)
        if not msg.strip():
            raise ValueError("message text must not be empty")
        if isinstance(source_classes, (str, bytes)) or not source_classes:
            raise PermissionError("non-empty source_classes required for outbound messaging")
        eff_class = effective_data_class(data_class, source_classes)
        live_bounds = self._resolve_boundaries(profile_boundaries, boundaries_provider)
        # Hard M2/P0/P1/Offline-Switch/allow_remote gate before touching token_provider or approvals.
        check_egress(
            f"messaging_bridge.{ch}",
            eff_class,
            is_local=False,
            route_max_class="P2",
            opted_in_p1=False,
            membrane=self.membrane,
            profile_boundaries=live_bounds,
        )
        if self._token_provider is None:
            raise PermissionError(f"no token provider configured for channel {ch!r}")
        token = self._token_provider(ch)
        if not token:
            raise PermissionError(f"no bot token available for channel {ch!r}")
        # Never keep the token string on self or inside approval summaries/logs.
        del token

        body_sha256 = hashlib.sha256(msg.encode("utf-8")).hexdigest()[:12]
        snippet_words = re.sub(r"[.!?\r\n]+", " ", msg).split()[:4]
        snippet = " ".join(snippet_words)[:32]
        # Keep strictly <= MAX_READBACK_WORDS (14) with zero sentence breaks inside summary.
        summary = f"send {ch} to {recip} text {snippet} hash {body_sha256}"

        def _execute() -> dict[str, Any]:
            # Re-verify enabled/channel, current profile boundaries, body digest, and token at send time.
            live_ch = self._require_enabled_channel(ch)
            current_bounds = self._resolve_boundaries(profile_boundaries, boundaries_provider)
            check_egress(
                f"messaging_bridge.{live_ch}",
                eff_class,
                is_local=False,
                route_max_class="P2",
                opted_in_p1=False,
                membrane=self.membrane,
                profile_boundaries=current_bounds,
            )
            if hashlib.sha256(msg.encode("utf-8")).hexdigest()[:12] != body_sha256:
                raise PermissionError("outbound message body digest mismatch at send time")
            tok = self._token_provider(live_ch) if self._token_provider is not None else None
            if not tok:
                raise PermissionError(f"no bot token available for channel {live_ch!r}")
            if self._sender is None:
                return {
                    "sent": False,
                    "reason": "no_sender_transport",
                    "channel": live_ch,
                    "data_class": eff_class,
                    "body_sha256": body_sha256,
                }
            return self._sender(live_ch, recip, msg, tok)

        res = self.approvals.propose(
            action_id,
            summary=summary,
            tier=2,
            tool_id=f"messaging.{ch}",
            effect_kind="outbound",
            targets=[f"{ch}:{recip}"],
            executor=_execute,
            data_class=eff_class,
            profile_boundaries=live_bounds,
        )
        return {**res, "body_preview": msg[:120], "body_sha256": body_sha256}

    def receive_inbound(self, channel: str, sender_id: str, text: str) -> UntrustedInboundMessage:
        ch = self._require_enabled_channel(channel)
        body = str(text)
        matched = tuple(name for name, rx in _INJECTION_RULES if rx.search(body))
        return UntrustedInboundMessage(
            channel=ch,
            sender_id=str(sender_id).strip(),
            text=body,
            data_class="P0",
            trust="untrusted_external_data",
            can_issue_commands=False,
            injection_suspected=bool(matched),
            matched_rules=matched,
        )
