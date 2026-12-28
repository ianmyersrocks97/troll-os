"""Build a2 opt-in benchmark policy for a trusted, credential-blind router binding.

The binding returns only already credentialed external aliases on the existing
project router. It must enforce pinned routing without retries or fallback. No
provider client, credential, URL, automatic enablement or live binding here.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import sqlite3
from uuid import UUID

# Through 23:59 Pacific on Dec 30 (PST).
EXPIRY = datetime(2026, 12, 31, 8, tzinfo=timezone.utc)
COUNTERS = ("input_tokens", "output_tokens", "cache_read_tokens", "paid_usd")


@dataclass(frozen=True)
class Route:
    provider: str
    alias: str


@dataclass(frozen=True)
class Request:
    effect: UUID
    route: Route
    kind: str
    text: str


def _usage(raw):
    """Unknown stays null. Never copy router payloads or diagnostic strings."""
    out = dict.fromkeys(COUNTERS)
    if not isinstance(raw, dict):
        return out
    for key in COUNTERS[:-1]:
        v = raw.get(key)
        if type(v) is int and v >= 0:
            out[key] = v
    try:
        price = Decimal(str(raw.get("paid_usd")))
        if price.is_finite() and price >= 0:
            out["paid_usd"] = str(price)
    except InvalidOperation:
        pass
    return out


class Benchmark:
    """Trusted HIVE caller supplies policy callbacks, never the requesting model.

    approve_text checks exact content against the synthetic generator or
    independently reviewed redaction manifest. Genie confirms each immutable
    request including its unique effect ID and full destination.
    """
    def __init__(self, store, router, approve_text, confirm, *, enabled=False,
                 clock=lambda: datetime.now(timezone.utc)):
        self.db, self.router = store.db, router
        self.approve_text, self.confirm = approve_text, confirm
        self.enabled, self.clock = enabled, clock

    def _check(self, req):
        if self.enabled is not True or self.clock() >= EXPIRY:
            raise PermissionError("HIVE: offline or a2 expired")
        if (type(req) is not Request or type(req.effect) is not UUID
                or type(req.kind) is not str or req.kind not in ("synthetic", "redacted")
                or type(req.text) is not str or not req.text.strip()
                or self.approve_text(req.kind, req.text) is not True):
            raise PermissionError("HIVE: text clearance")
        if (type(req.route) is not Route or type(req.route.provider) is not str
                or type(req.route.alias) is not str or req.route not in self.router.external_routes()):
            raise PermissionError("HIVE: unavailable route")

    def run(self, req):
        self._check(req)
        if self.db.isolation_level is not None or self.db.in_transaction:
            raise RuntimeError("HIVE: durable autocommit store required")
        key = "a2/external/" + req.effect.hex
        if self.db.execute("SELECT 1 FROM kv WHERE key=?", (key,)).fetchone():
            raise PermissionError("HIVE: already attempted")
        if self.confirm(req) is not True:
            raise PermissionError("Trollie: external-send confirmation required")
        self._check(req)
        receipt = dict(build="a2", effect=req.effect.hex, kind=req.kind,
                       provider=req.route.provider, alias=req.route.alias,
                       text_sha256=hashlib.sha256(req.text.encode()).hexdigest(),
                       at=self.clock().isoformat(), status="unknown", usage=_usage(None))
        try:
            self.db.execute("INSERT INTO kv(key,value) VALUES (?,?)", (key, json.dumps(receipt)))
        except sqlite3.IntegrityError:
            raise PermissionError("HIVE: already attempted") from None
        # On crash/timeout leave the reservation unknown. No automatic replay.
        if self.enabled is not True or self.clock() >= EXPIRY:
            raise PermissionError("HIVE: offline or a2 expired")
        try:
            raw = self.router.benchmark_once(req.route, req.text, req.effect.hex)
        except Exception:
            return receipt  # failures may carry secrets in response bodies
        if isinstance(raw, dict):
            receipt["usage"] = _usage(raw.get("usage"))
            if type(raw.get("ok")) is bool:
                receipt["status"] = "ok" if raw["ok"] else "failed"
        self.db.execute("UPDATE kv SET value=? WHERE key=?", (json.dumps(receipt), key))
        return receipt
