"""Local, side-effect-free interpretation of the pack spec. No purchases, rolls or payouts.

Inputs stand for an already reviewed bundle and the exact result of an opening.
This calculator cannot verify a signer, upgrade an asset, or change anyone's balance.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import re


DAY = 86_400_000
PACK_TYPES = {"tool_bundle": "tool", "set_style": "cosmetic", "rng_pack": "cosmetic"}


def digest(value) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _integer(value, low=0, high=10**15):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("Expected a bounded integer.")
    return value


@dataclass(frozen=True)
class Credit:
    snapshot: str
    creator_id: str
    item_ids: tuple[str, ...]
    creator_share_cents: int
    available_at: int


def preview_credits(*, bundle_id: str, bundle_type: str, purchase_id: str, items: list[dict],
                    purchased_at: int, gross_cents: int, processor_fee_cents: int,
                    mandatory_taxes_cents: int, awarded: tuple[str, ...] = (),
                    roll_count: int = 0, payout_split_bps: dict[str, int] | None = None) -> tuple[Credit, ...]:
    """Integer cents. Largest remainder, then creator ID, allocates every last cent."""
    if bundle_type not in PACK_TYPES or not 1 <= len(items) <= 256 or not bundle_id or not purchase_id:
        raise ValueError("Invalid bundle.")
    net = _integer(gross_cents) - _integer(processor_fee_cents) - _integer(mandatory_taxes_cents)
    if net < 0:
        raise ValueError("Fees and mandatory taxes exceed gross.")
    available_at = _integer(purchased_at) + 14 * DAY
    pool = {}
    for item in items:
        if (item.get("type") != PACK_TYPES[bundle_type] or item.get("tier") != "store"
                or item.get("vetted") is not True or item.get("opted_in") is not True
                or item.get("payout_verified") is not True or item.get("license_verified") is not True):
            raise ValueError("Every item must be a vetted, opted-in store asset of the permitted type.")
        if (not all(isinstance(item.get(k), str) and item[k] for k in ("item_id", "creator_id", "version"))
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", item.get("content_hash", ""))
                or item["item_id"] in pool):
            raise ValueError("Asset identity or version is missing or duplicated.")
        pool[item["item_id"]] = item

    if bundle_type == "rng_pack":
        if _integer(roll_count, 1, 256) != len(awarded) or payout_split_bps is not None:
            raise ValueError("Supply the exact opening with one item per roll.")
        for item in items:
            _integer(item.get("rarity_weight"), 1, 1_000_000)
        weights = Counter()
        for key in awarded:
            if key not in pool:
                raise ValueError("Award must belong to the locked pool.")
            weights[pool[key]["creator_id"]] += pool[key]["rarity_weight"]
        included = awarded
    else:
        if awarded or _integer(roll_count) != 0:
            raise ValueError("Deterministic bundles have no rolls.")
        included = tuple(pool)
        creators = {item["creator_id"] for item in items}
        weights = payout_split_bps
        if weights is None and len(creators) == 1:
            weights = {next(iter(creators)): 10_000}
        if (not weights or set(weights) != creators
                or sum(_integer(bps, 1, 10_000) for bps in weights.values()) != 10_000):
            raise ValueError("All credited creators must have an agreed split totaling 10000 bps.")

    snapshot = digest([purchase_id, purchased_at, bundle_id, bundle_type, items, awarded, weights,
                       gross_cents, processor_fee_cents, mandatory_taxes_cents])
    total = sum(weights.values())
    quotients = {k: divmod(net * v, total) for k, v in weights.items()}
    remaining = net - sum(x[0] for x in quotients.values())
    extras = set(sorted(quotients, key=lambda k: (-quotients[k][1], k))[:remaining])
    return tuple(Credit(snapshot, k, tuple(i for i in included if pool[i]["creator_id"] == k),
                        quotients[k][0] + int(k in extras), available_at) for k in sorted(weights))


def preview_balance(credits: tuple[Credit, ...], creator_id: str, as_of: int,
                    processor_minimum_cents: int, reversed_snapshots=frozenset()) -> dict:
    """One projection of immutable credits, with duplicate deliveries counted once."""
    amounts = {"available": 0, "pending": 0, "reversed": 0}
    seen = set()
    for row in credits:
        if row.creator_id != creator_id or row.snapshot in seen:
            continue
        seen.add(row.snapshot)
        status = "available" if _integer(as_of) >= row.available_at else "pending"
        if row.snapshot in reversed_snapshots:
            status = "reversed"
        amounts[status] += row.creator_share_cents
    return {**amounts, "above_minimum": amounts["available"] > _integer(processor_minimum_cents)}
