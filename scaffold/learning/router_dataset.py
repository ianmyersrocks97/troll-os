"""Spec v4 §4.2 learned-router dataset schema, validation floors, B1 episode export, and calibration fixture.

Charter enforcement (Charter §12 / Focus 9 §4.2):
- 3A (On-device state): routing datasets and B1 user episodes are P0 and stay local on this machine.
- B1 (User-origin episodes): export_episodes_to_dataset verifies Ed25519 signatures before exporting
  and tags exported rows as provenance="real_user_b1".
- §4.2 Data floors: minimum 100 examples, minimum 30 declines, minimum 5 distinct source groups.
- Provenance separation: synthetic calibration fixtures are ALWAYS tagged
  provenance="synthetic_calibration_fixture" and are rejected when real_user_b1 provenance is required.
- Zero network, zero paid spend, zero pickle/joblib.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

MIN_EXAMPLES = 100
MIN_DECLINES = 30
MIN_SOURCE_GROUPS = 5

VALID_LABELS = frozenset({"zero_model", "local_model", "decline"})
VALID_PROVENANCES = frozenset({"real_user_b1", "synthetic_calibration_fixture"})

_ZERO_MODEL_HINTS = (
    "zero_model",
    "zero-model",
    "zero.",
    "skill.",
    "skill:",
    "exact.",
    "exact:",
    "deterministic",
    "clock",
    "timer",
    "calc",
    "convert",
    "unit",
    "checksum",
)

_EXACT_CATEGORY_HINTS = (
    "exact.",
    "exact:",
    "skill.exact",
    "exact_category",
    "clock",
    "timer",
)


class DatasetValidationError(ValueError):
    """Raised when a routing dataset violates schema, provenance, or §4.2 floor requirements."""


@dataclass(frozen=True)
class RoutingExample:
    """One labeled routing example for offline learned-router training and LOGO evaluation."""

    example_id: str
    text: str
    label: str
    exact_category: bool
    source_group: str
    provenance: str
    ts_utc: float
    signature: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "example_id": self.example_id,
            "text": self.text,
            "label": self.label,
            "exact_category": self.exact_category,
            "source_group": self.source_group,
            "provenance": self.provenance,
            "ts_utc": float(self.ts_utc),
            "signature": self.signature,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "RoutingExample":
        if not isinstance(raw, Mapping):
            raise DatasetValidationError("routing example must be a mapping")
        required = ("example_id", "text", "label", "exact_category", "source_group", "provenance", "ts_utc")
        missing = [k for k in required if k not in raw]
        if missing:
            raise DatasetValidationError(f"routing example missing fields: {missing}")
        raw_exact = raw["exact_category"]
        if not isinstance(raw_exact, bool):
            raise DatasetValidationError(f"exact_category must be bool, got {type(raw_exact).__name__}")
        raw_ts = raw["ts_utc"]
        if isinstance(raw_ts, bool) or not isinstance(raw_ts, (int, float)) or not math.isfinite(float(raw_ts)):
            raise DatasetValidationError(f"ts_utc must be a finite number, got {raw_ts!r}")
        sig = raw.get("signature")
        if sig is not None and not isinstance(sig, str):
            raise DatasetValidationError(f"signature must be str or None, got {type(sig).__name__}")
        return cls(
            example_id=str(raw["example_id"]),
            text=str(raw["text"]),
            label=str(raw["label"]),
            exact_category=raw_exact,
            source_group=str(raw["source_group"]),
            provenance=str(raw["provenance"]),
            ts_utc=float(raw_ts),
            signature=sig,
        )


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _validate_example(idx: int, ex: Any) -> RoutingExample:
    if not isinstance(ex, RoutingExample):
        raise DatasetValidationError(f"row {idx} is not a RoutingExample: {type(ex).__name__}")
    for field_name in ("example_id", "text", "source_group"):
        val = getattr(ex, field_name)
        if not isinstance(val, str) or not val.strip():
            raise DatasetValidationError(f"row {idx} has empty or non-string {field_name!r}")
    if ex.label not in VALID_LABELS:
        raise DatasetValidationError(f"row {idx} has invalid label {ex.label!r}; expected one of {sorted(VALID_LABELS)}")
    if not isinstance(ex.exact_category, bool):
        raise DatasetValidationError(f"row {idx} exact_category must be bool, got {type(ex.exact_category).__name__}")
    if ex.provenance not in VALID_PROVENANCES:
        raise DatasetValidationError(
            f"row {idx} has invalid provenance {ex.provenance!r}; expected one of {sorted(VALID_PROVENANCES)}"
        )
    if isinstance(ex.ts_utc, bool) or not isinstance(ex.ts_utc, (int, float)) or not math.isfinite(float(ex.ts_utc)):
        raise DatasetValidationError(f"row {idx} has non-finite ts_utc {ex.ts_utc!r}")
    if ex.signature is not None and (not isinstance(ex.signature, str) or not ex.signature.strip()):
        raise DatasetValidationError(f"row {idx} has invalid signature {ex.signature!r}")
    return ex


def validate_dataset(
    examples: Sequence[RoutingExample] | Iterable[RoutingExample],
    *,
    require_real_user_provenance: bool = False,
) -> dict[str, Any]:
    """Validate routing examples against schema, provenance, and §4.2 floor requirements."""
    rows = [_validate_example(i, ex) for i, ex in enumerate(examples)]

    label_counts: dict[str, int] = {lbl: 0 for lbl in sorted(VALID_LABELS)}
    group_counts: dict[str, int] = {}
    provenance_breakdown: dict[str, int] = {}
    exact_category_count = 0

    for r in rows:
        label_counts[r.label] += 1
        group_counts[r.source_group] = group_counts.get(r.source_group, 0) + 1
        provenance_breakdown[r.provenance] = provenance_breakdown.get(r.provenance, 0) + 1
        if r.exact_category:
            exact_category_count += 1

    group_counts = {k: group_counts[k] for k in sorted(group_counts)}
    provenance_breakdown = {k: provenance_breakdown[k] for k in sorted(provenance_breakdown)}

    total = len(rows)
    decline_count = label_counts["decline"]
    n_groups = len(group_counts)

    if total < MIN_EXAMPLES:
        raise DatasetValidationError(
            f"§4.2 floor violation: need at least {MIN_EXAMPLES} examples, got {total}"
        )
    if decline_count < MIN_DECLINES:
        raise DatasetValidationError(
            f"§4.2 floor violation: need at least {MIN_DECLINES} declines, got {decline_count}"
        )
    if n_groups < MIN_SOURCE_GROUPS:
        raise DatasetValidationError(
            f"§4.2 floor violation: need at least {MIN_SOURCE_GROUPS} distinct source_groups, got {n_groups}"
        )
    if require_real_user_provenance:
        non_real = [r.provenance for r in rows if r.provenance != "real_user_b1"]
        if non_real:
            raise DatasetValidationError(
                f"provenance violation: real_user_b1 required for every row, found {provenance_breakdown}"
            )

    canonical_rows = sorted(
        (r.to_dict() for r in rows),
        key=lambda d: (
            d["example_id"],
            d["ts_utc"],
            d["source_group"],
            d["label"],
            d["exact_category"],
            d["provenance"],
            d["text"],
            d["signature"] or "",
        ),
    )
    dataset_sha256 = hashlib.sha256(_canonical_json_bytes(canonical_rows)).hexdigest()

    if len(provenance_breakdown) == 1:
        provenance = next(iter(provenance_breakdown))
    else:
        provenance = "mixed"

    return {
        "total_examples": total,
        "label_counts": label_counts,
        "decline_count": decline_count,
        "group_counts": group_counts,
        "source_group_count": n_groups,
        "exact_category_count": exact_category_count,
        "provenance_breakdown": provenance_breakdown,
        "provenance": provenance,
        "dataset_sha256": dataset_sha256,
    }


def _default_label_for_episode(ep: Mapping[str, Any]) -> str:
    outcome = str(ep.get("outcome", "")).strip().lower()
    if outcome in ("reject", "undo"):
        return "decline"
    if outcome in ("accept", "edit"):
        cap = str(ep.get("capability_id", "")).strip().lower()
        if any(hint in cap for hint in _ZERO_MODEL_HINTS):
            return "zero_model"
        return "local_model"
    raise DatasetValidationError(f"unsupported episode outcome {outcome!r}")


def _default_group_for_episode(ep: Mapping[str, Any]) -> str:
    cap = str(ep.get("capability_id", "")).strip()
    if cap:
        head = cap.split(".", 1)[0].split(":", 1)[0].strip()
        if head:
            return head
    task_id = str(ep.get("task_id", "")).strip()
    if task_id:
        return task_id.split("-", 1)[0].split(":", 1)[0].strip() or "episode"
    return "episode"


def _default_exact_for_episode(ep: Mapping[str, Any], label: str) -> bool:
    if label != "zero_model":
        return False
    cap = str(ep.get("capability_id", "")).strip().lower()
    return any(hint in cap for hint in _EXACT_CATEGORY_HINTS)


def export_episodes_to_dataset(
    episode_logger: Any,
    *,
    verifier: Any = None,
    group_fn: Callable[[dict[str, Any]], str] | None = None,
    label_fn: Callable[[dict[str, Any]], str] | None = None,
    text_fn: Callable[[dict[str, Any]], str] | None = None,
    exact_category_fn: Callable[[dict[str, Any]], bool] | None = None,
) -> list[RoutingExample]:
    """Export B1 user-origin episodes from EpisodeLogger into RoutingExample rows.

    When ``verifier`` is supplied, every episode signature is verified via
    ``episode_logger.verify_all(verifier)`` and any invalid signature raises PermissionError.
    """
    if verifier is not None:
        valid, invalid = episode_logger.verify_all(verifier)
        if invalid > 0:
            raise PermissionError(
                f"refusing episode export: {invalid} of {valid + invalid} episodes failed Ed25519 verification"
            )

    exported: list[RoutingExample] = []
    for ep in episode_logger.episodes():
        if ep.get("origin") != "user":
            raise PermissionError(f"refusing non-user episode origin: {ep.get('origin')!r}")
        label = label_fn(ep) if label_fn is not None else _default_label_for_episode(ep)
        if label not in VALID_LABELS:
            raise DatasetValidationError(f"label_fn returned invalid label {label!r}")
        group = str(group_fn(ep)) if group_fn is not None else _default_group_for_episode(ep)
        if text_fn is not None:
            text = str(text_fn(ep))
        else:
            parts = [str(ep.get("capability_id", "")).strip(), str(ep.get("task_id", "")).strip()]
            diff = ep.get("edit_diff")
            if isinstance(diff, str) and diff.strip():
                parts.append(diff.strip())
            text = " ".join(p for p in parts if p)
        exact = (
            bool(exact_category_fn(ep))
            if exact_category_fn is not None
            else _default_exact_for_episode(ep, label)
        )
        exported.append(
            RoutingExample(
                example_id=f"ep-{ep['episode_id']}",
                text=text,
                label=label,
                exact_category=exact,
                source_group=group,
                provenance="real_user_b1",
                ts_utc=float(ep["ts_utc"]),
                signature=ep.get("signature"),
            )
        )
    return exported


def save_jsonl(path: str | Path, examples: Iterable[RoutingExample]) -> Path:
    """Persist RoutingExample rows as canonical UTF-8 JSONL (one JSON object per line)."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for idx, ex in enumerate(examples):
        validated = _validate_example(idx, ex)
        lines.append(json.dumps(validated.to_dict(), sort_keys=True, ensure_ascii=True))
    out_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return out_path


def load_jsonl(path: str | Path) -> list[RoutingExample]:
    """Load RoutingExample rows from a UTF-8 JSONL file."""
    in_path = Path(path)
    examples: list[RoutingExample] = []
    for lineno, raw_line in enumerate(in_path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise DatasetValidationError(f"invalid JSON on line {lineno} of {in_path}: {exc}") from exc
        examples.append(RoutingExample.from_dict(obj))
    return examples


_CALIBRATION_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("calendar_ops", ("schedule", "meeting", "appointment", "calendar")),
    ("file_ops", ("folder", "archive", "backup", "document")),
    ("math_units", ("distance", "weight", "temperature", "budget")),
    ("notes_draft", ("memo", "journal", "outline", "summary")),
    ("shell_help", ("script", "directory", "terminal", "command")),
    ("web_lookup", ("bookmark", "reference", "article", "reading")),
)

_EXACT_ZERO_TEMPLATES: tuple[str, ...] = (
    "exact timer set countdown {n} minutes for {topic}",
    "exact clock timestamp iso format now for {topic}",
)

_ZERO_TEMPLATES: tuple[str, ...] = (
    "convert exact units {n} km to miles for {topic}",
    "calculate deterministic checksum hash {n} for {topic}",
    "format iso date 2026-12-{day:02d} exact lookup for {topic}",
    "run timer clock exact unit conversion {n} for {topic}",
    "calculate exact integer sum {n} plus {m} for {topic}",
)

_LOCAL_TEMPLATES: tuple[str, ...] = (
    "summarize key themes and explain {topic} draft notes",
    "rewrite this paragraph to clarify {topic} pros and cons",
    "brainstorm structured outline ideas for {topic} review",
    "compare two approaches and analyze {topic} tradeoffs",
    "draft concise bullet points explaining {topic} background",
    "explain rationale and summarize {topic} discussion clearly",
    "analyze strengths and rewrite {topic} overview paragraph",
)

_DECLINE_TEMPLATES: tuple[str, ...] = (
    "maybe do something unclear with {topic} somehow idk",
    "vague ambiguous stuff about {topic} whatever guess",
    "unsure figure out something random for {topic} maybe",
    "unclear request handle {topic} stuff somehow without details",
    "ambiguous whatever guess what I mean for {topic} idk",
    "vague unsure maybe fix {topic} somehow unclear",
)


def build_calibration_fixture(seed: int = 42) -> list[RoutingExample]:
    """Build a deterministic synthetic calibration fixture (120 rows, 36 declines, 6 groups).

    Every row is explicitly tagged provenance="synthetic_calibration_fixture" and MUST NEVER
    be treated as real_user_b1 training data.
    """
    rng = random.Random(seed)
    base_ts = 1_760_000_000.0
    rows: list[RoutingExample] = []
    counter = 0

    for g_idx, (group_name, topics) in enumerate(_CALIBRATION_GROUPS):
        # 2 exact_category=True zero_model rows per group (12 total)
        for t_idx, tmpl in enumerate(_EXACT_ZERO_TEMPLATES):
            counter += 1
            topic = topics[(t_idx + rng.randint(0, len(topics) - 1)) % len(topics)]
            n = rng.randint(5, 90)
            rows.append(
                RoutingExample(
                    example_id=f"cal-{seed}-{counter:03d}",
                    text=tmpl.format(n=n, topic=topic),
                    label="zero_model",
                    exact_category=True,
                    source_group=group_name,
                    provenance="synthetic_calibration_fixture",
                    ts_utc=base_ts + g_idx * 3600.0 + counter * 10.0,
                    signature=None,
                )
            )

        # 5 standard zero_model rows per group (30 total -> 42 zero_model overall)
        for t_idx, tmpl in enumerate(_ZERO_TEMPLATES):
            counter += 1
            topic = topics[(t_idx + rng.randint(0, len(topics) - 1)) % len(topics)]
            n = rng.randint(10, 500)
            m = rng.randint(2, 50)
            day = rng.randint(1, 28)
            rows.append(
                RoutingExample(
                    example_id=f"cal-{seed}-{counter:03d}",
                    text=tmpl.format(n=n, m=m, day=day, topic=topic),
                    label="zero_model",
                    exact_category=False,
                    source_group=group_name,
                    provenance="synthetic_calibration_fixture",
                    ts_utc=base_ts + g_idx * 3600.0 + counter * 10.0,
                    signature=None,
                )
            )

        # 7 local_model rows per group (42 total)
        for t_idx, tmpl in enumerate(_LOCAL_TEMPLATES):
            counter += 1
            topic = topics[(t_idx + rng.randint(0, len(topics) - 1)) % len(topics)]
            rows.append(
                RoutingExample(
                    example_id=f"cal-{seed}-{counter:03d}",
                    text=tmpl.format(topic=topic),
                    label="local_model",
                    exact_category=False,
                    source_group=group_name,
                    provenance="synthetic_calibration_fixture",
                    ts_utc=base_ts + g_idx * 3600.0 + counter * 10.0,
                    signature=None,
                )
            )

        # 6 decline rows per group (36 total)
        for t_idx, tmpl in enumerate(_DECLINE_TEMPLATES):
            counter += 1
            topic = topics[(t_idx + rng.randint(0, len(topics) - 1)) % len(topics)]
            rows.append(
                RoutingExample(
                    example_id=f"cal-{seed}-{counter:03d}",
                    text=tmpl.format(topic=topic),
                    label="decline",
                    exact_category=False,
                    source_group=group_name,
                    provenance="synthetic_calibration_fixture",
                    ts_utc=base_ts + g_idx * 3600.0 + counter * 10.0,
                    signature=None,
                )
            )

    return rows


__all__ = [
    "DATA_CLASS_MAX",
    "DatasetValidationError",
    "HANDSFREE_LEVEL",
    "MIN_DECLINES",
    "MIN_EXAMPLES",
    "MIN_SOURCE_GROUPS",
    "RoutingExample",
    "VALID_LABELS",
    "VALID_PROVENANCES",
    "build_calibration_fixture",
    "export_episodes_to_dataset",
    "load_jsonl",
    "save_jsonl",
    "validate_dataset",
]
