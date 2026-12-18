"""Tiered local Image Matcher (Tier 0 SHA-256 -> Tier 1 EXIF RGBA -> Tier 2 dHash/aHash -> Tier 3 Embedding).

Charter references:
- v4 §4 2.2 (Tiered Image Matcher: byte-identical, pixel-identical EXIF-normalized RGBA
  with animated keyframe+frame-count handling, perceptual dHash/aHash with neutral alpha
  compositing, pluggable Tier 3 embedding callback invoked ONLY on Tier 2 hash candidates,
  abstain band, dev-split threshold calibrator, and precision/recall evaluator).
- §5.1 (Data classes): Raw images may be P0 private media; processed strictly locally in memory.
- §12 (Module metadata): HANDSFREE_LEVEL = "H0", DATA_CLASS_MAX = "P0".
"""
from __future__ import annotations

from dataclasses import dataclass, field
import contextlib
import hashlib
import io
import math
from pathlib import Path
import threading
import warnings
from typing import Any, Callable, Optional, Sequence, Union

import numpy as np
from PIL import Image, ImageOps

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

# Decompression-bomb guard: images above this pixel count are rejected before decoding.
# Pillow only warns above MAX_IMAGE_PIXELS and errors above 2x, so we lower it inside the loader
# and turn the warning into an error.
MAX_IMAGE_PIXELS: int = 48_000_000
_LOADER_LOCK = threading.Lock()  # Image.MAX_IMAGE_PIXELS and warning filters are process-global

NEUTRAL_BG_RGBA: tuple[int, int, int, int] = (128, 128, 128, 255)
DECISIONS: tuple[str, ...] = ("match", "near_duplicate", "similar", "abstain", "no_match")
POSITIVE_DECISIONS: frozenset[str] = frozenset({"match", "near_duplicate", "similar"})

ImageInput = Union[str, Path, bytes, "ImageFingerprint"]


@dataclass(frozen=True)
class MatcherThresholds:
    """Calibratable thresholds for Tier 2/3 classification and abstain band."""

    near_duplicate_threshold: float = 0.90
    abstain_high: float = 0.80
    abstain_low: float = 0.72
    candidate_min_similarity: float = 0.68
    candidate_max_dhash: int = 24
    near_duplicate_max_dhash: int = 12

    def validate(self) -> None:
        if not (0.0 <= self.candidate_min_similarity <= 1.0):
            raise ValueError("candidate_min_similarity must be in [0, 1]")
        if not (0.0 <= self.abstain_low <= self.abstain_high <= self.near_duplicate_threshold <= 1.0):
            raise ValueError(
                "Thresholds must satisfy 0 <= abstain_low <= abstain_high <= near_duplicate_threshold <= 1"
            )


@dataclass(frozen=True)
class ImageFingerprint:
    """Compact deterministic multi-tier representation of an image."""

    sha256: str
    pixel_sha256: str
    size: tuple[int, int]
    n_frames: int
    is_animated: bool
    dhash: int
    ahash: int
    rgb_thumb: np.ndarray  # shape (8, 8, 3), float32 in [0, 1]
    source: Optional[str] = None


@dataclass(frozen=True)
class MatchResult:
    """Result of comparing two images through Tiers 0..3."""

    decision: str
    tier: int
    score: float
    dhash_hamming: int
    ahash_hamming: int
    color_similarity: float
    tier2_score: float
    tier3_called: bool
    tier3_score: Optional[float] = None
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def _read_bytes(src: Union[str, Path, bytes]) -> tuple[bytes, Optional[str]]:
    if isinstance(src, (bytes, bytearray, memoryview)):
        return bytes(src), None
    path = Path(src)
    return path.read_bytes(), str(path)


def _compute_dhash(gray_rgb: Image.Image) -> int:
    """Compute 64-bit horizontal difference hash (9x8 Lanczos grayscale)."""
    small = gray_rgb.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    arr = np.asarray(small, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bits = 0
    for bit in diff.flatten():
        bits = (bits << 1) | int(bool(bit))
    return bits


def _compute_ahash(gray_rgb: Image.Image) -> int:
    """Compute 64-bit average hash (8x8 Lanczos grayscale)."""
    small = gray_rgb.convert("L").resize((8, 8), Image.Resampling.LANCZOS)
    arr = np.asarray(small, dtype=np.float32)
    mean_val = float(arr.mean())
    bits = 0
    for bit in (arr >= mean_val).flatten():
        bits = (bits << 1) | int(bool(bit))
    return bits


def _compute_rgb_thumb(rgb_img: Image.Image) -> np.ndarray:
    """Compute 8x8x3 normalized RGB thumbnail for chroma-aware Tier 2 scoring."""
    small = rgb_img.resize((8, 8), Image.Resampling.LANCZOS)
    arr = np.asarray(small, dtype=np.float32) / 255.0
    arr.setflags(write=False)
    return arr


@contextlib.contextmanager
def _bounded_image_loader():
    """Temporarily lower Pillow's pixel cap and escalate DecompressionBombWarning to an error."""
    with _LOADER_LOCK:
        previous = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                yield
        finally:
            Image.MAX_IMAGE_PIXELS = previous


def fingerprint_image(image: ImageInput) -> ImageFingerprint:
    """Extract Tier 0, Tier 1, and Tier 2 fingerprints from an image path or bytes."""
    if isinstance(image, ImageFingerprint):
        return image

    raw_bytes, source = _read_bytes(image)
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()

    with _bounded_image_loader():
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.size[0] * img.size[1] > MAX_IMAGE_PIXELS:
                raise Image.DecompressionBombError(
                    f"Image {img.size[0]}x{img.size[1]} exceeds {MAX_IMAGE_PIXELS} pixel limit"
                )
            n_frames = int(getattr(img, "n_frames", 1) or 1)
            is_animated = bool(getattr(img, "is_animated", False) and n_frames > 1)
            try:
                img.seek(0)
            except EOFError:
                pass
            keyframe = img.copy()

    # Apply EXIF orientation normalization cleanly before pixel hashing or perceptual hashing
    transposed = ImageOps.exif_transpose(keyframe)
    rgba = transposed.convert("RGBA")
    width, height = rgba.size

    # Tier 1 digest covers EXIF-transposed RGBA pixels + dimensions + animation frame count
    pixel_hasher = hashlib.sha256()
    pixel_hasher.update(f"{width}x{height}x{n_frames}:".encode("ascii"))
    pixel_hasher.update(rgba.tobytes())
    pixel_sha256 = pixel_hasher.hexdigest()

    # Neutral alpha compositing before Tier 2 perceptual hashing
    bg = Image.new("RGBA", rgba.size, NEUTRAL_BG_RGBA)
    composited_rgb = Image.alpha_composite(bg, rgba).convert("RGB")

    dhash = _compute_dhash(composited_rgb)
    ahash = _compute_ahash(composited_rgb)
    rgb_thumb = _compute_rgb_thumb(composited_rgb)

    return ImageFingerprint(
        sha256=sha256_hex,
        pixel_sha256=pixel_sha256,
        size=(width, height),
        n_frames=n_frames,
        is_animated=is_animated,
        dhash=dhash,
        ahash=ahash,
        rgb_thumb=rgb_thumb,
        source=source,
    )


def hamming_distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """Numerically safe cosine similarity mapped to [0, 1] for non-negative or [-1, 1] vectors."""
    a = np.asarray(vec_a, dtype=np.float64).ravel()
    b = np.asarray(vec_b, dtype=np.float64).ravel()
    if not (np.all(np.isfinite(a)) and np.all(np.isfinite(b))):
        return 0.0  # NaN/inf must never become a similarity (np.clip-style min/max would yield 1.0)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if not math.isfinite(denom) or denom <= 1e-12:
        return 0.0
    cos = float(np.dot(a, b) / denom)
    if not math.isfinite(cos):
        return 0.0
    return float(max(0.0, min(1.0, (cos + 1.0) / 2.0)))


def _tier2_metrics(fp_a: ImageFingerprint, fp_b: ImageFingerprint) -> tuple[int, int, float, float]:
    d_dist = hamming_distance(fp_a.dhash, fp_b.dhash)
    a_dist = hamming_distance(fp_a.ahash, fp_b.ahash)
    d_sim = 1.0 - (d_dist / 64.0)
    a_sim = 1.0 - (a_dist / 64.0)
    color_l1 = float(np.mean(np.abs(fp_a.rgb_thumb - fp_b.rgb_thumb)))
    color_sim = max(0.0, min(1.0, 1.0 - color_l1))
    # Weighted perceptual similarity combining gradient structure, luminance layout, and chroma
    tier2_score = 0.40 * d_sim + 0.20 * a_sim + 0.40 * color_sim
    return d_dist, a_dist, color_sim, tier2_score


class TieredImageMatcher:
    """4-tier image matcher with candidate-gated Tier 3 embeddings and abstain band."""

    def __init__(
        self,
        thresholds: Optional[MatcherThresholds] = None,
        *,
        embed_fn: Optional[Callable[[ImageFingerprint, ImageFingerprint], float]] = None,
        verify_near_duplicates_with_tier3: bool = False,
    ) -> None:
        self.thresholds = thresholds or MatcherThresholds()
        self.thresholds.validate()
        self.embed_fn = embed_fn
        self.verify_near_duplicates_with_tier3 = verify_near_duplicates_with_tier3
        self.tier3_invocations: int = 0

    def reset_stats(self) -> None:
        self.tier3_invocations = 0

    def fingerprint(self, image: ImageInput) -> ImageFingerprint:
        return fingerprint_image(image)

    def compare(
        self,
        image_a: ImageInput,
        image_b: ImageInput,
        *,
        embed_fn: Optional[Callable[[ImageFingerprint, ImageFingerprint], float]] = None,
    ) -> MatchResult:
        """Compare two images strictly through Tier 0 -> Tier 1 -> Tier 2 -> gated Tier 3."""
        fp_a = fingerprint_image(image_a)
        fp_b = fingerprint_image(image_b)

        # Tier 0: byte-identical SHA-256
        if fp_a.sha256 == fp_b.sha256:
            return MatchResult(
                decision="match",
                tier=0,
                score=1.0,
                dhash_hamming=0,
                ahash_hamming=0,
                color_similarity=1.0,
                tier2_score=1.0,
                tier3_called=False,
                reason="tier0_byte_identical",
            )

        # Tier 1: EXIF-transposed RGBA pixel-identical (+ matching animation frame count)
        if fp_a.pixel_sha256 == fp_b.pixel_sha256:
            return MatchResult(
                decision="match",
                tier=1,
                score=1.0,
                dhash_hamming=0,
                ahash_hamming=0,
                color_similarity=1.0,
                tier2_score=1.0,
                tier3_called=False,
                reason="tier1_pixel_identical",
            )

        # Tier 2: perceptual dHash / aHash + neutral-composited RGB thumbnail
        d_dist, a_dist, color_sim, tier2_score = _tier2_metrics(fp_a, fp_b)
        th = self.thresholds

        is_candidate = (
            tier2_score >= th.candidate_min_similarity
            and d_dist <= th.candidate_max_dhash
        )
        if not is_candidate:
            return MatchResult(
                decision="no_match",
                tier=2,
                score=round(tier2_score, 6),
                dhash_hamming=d_dist,
                ahash_hamming=a_dist,
                color_similarity=round(color_sim, 6),
                tier2_score=round(tier2_score, 6),
                tier3_called=False,
                reason="tier2_below_candidate_gate",
            )

        # Strong Tier 2 near-duplicate short-circuit unless Tier 3 verification requested
        is_strong_near_dup = (
            tier2_score >= th.near_duplicate_threshold
            and d_dist <= th.near_duplicate_max_dhash
        )
        active_embed_fn = embed_fn if embed_fn is not None else self.embed_fn

        if is_strong_near_dup and not (active_embed_fn and self.verify_near_duplicates_with_tier3):
            return MatchResult(
                decision="near_duplicate",
                tier=2,
                score=round(tier2_score, 6),
                dhash_hamming=d_dist,
                ahash_hamming=a_dist,
                color_similarity=round(color_sim, 6),
                tier2_score=round(tier2_score, 6),
                tier3_called=False,
                reason="tier2_near_duplicate",
            )

        # Tier 3: pluggable embedding callback invoked ONLY for Tier 2 hash candidates
        if active_embed_fn is not None:
            self.tier3_invocations += 1
            raw_embed = float(active_embed_fn(fp_a, fp_b))
            if not math.isfinite(raw_embed):
                # NaN/inf embedding: abstain rather than clamp (min/max would turn NaN/inf into 1.0)
                return MatchResult(
                    decision="abstain",
                    tier=3,
                    score=round(tier2_score, 6),
                    dhash_hamming=d_dist,
                    ahash_hamming=a_dist,
                    color_similarity=round(color_sim, 6),
                    tier2_score=round(tier2_score, 6),
                    tier3_called=True,
                    tier3_score=None,
                    reason="tier3_non_finite_embedding",
                )
            embed_score = max(0.0, min(1.0, raw_embed))
            combined = 0.45 * tier2_score + 0.55 * embed_score
            decision = self._classify_score(combined, d_dist)
            return MatchResult(
                decision=decision,
                tier=3,
                score=round(combined, 6),
                dhash_hamming=d_dist,
                ahash_hamming=a_dist,
                color_similarity=round(color_sim, 6),
                tier2_score=round(tier2_score, 6),
                tier3_called=True,
                tier3_score=round(embed_score, 6),
                reason=f"tier3_embedding_{decision}",
            )

        decision = self._classify_score(tier2_score, d_dist)
        return MatchResult(
            decision=decision,
            tier=2,
            score=round(tier2_score, 6),
            dhash_hamming=d_dist,
            ahash_hamming=a_dist,
            color_similarity=round(color_sim, 6),
            tier2_score=round(tier2_score, 6),
            tier3_called=False,
            reason=f"tier2_{decision}",
        )

    def _classify_score(self, score: float, dhash_hamming: int) -> str:
        th = self.thresholds
        if score >= th.near_duplicate_threshold and dhash_hamming <= th.near_duplicate_max_dhash:
            return "near_duplicate"
        if score >= th.abstain_high:
            return "similar"
        if score >= th.abstain_low:
            return "abstain"
        return "no_match"

    def search_corpus(
        self,
        query: ImageInput,
        corpus: Sequence[tuple[str, ImageInput]],
        *,
        embed_fn: Optional[Callable[[ImageFingerprint, ImageFingerprint], float]] = None,
    ) -> list[tuple[str, MatchResult]]:
        """Search a corpus using Tier 0/1/2 prefiltering so Tier 3 never brute-forces the corpus."""
        q_fp = fingerprint_image(query)
        results: list[tuple[str, MatchResult]] = []
        for item_id, item_img in corpus:
            res = self.compare(q_fp, item_img, embed_fn=embed_fn)
            if res.decision != "no_match":
                results.append((item_id, res))
        results.sort(key=lambda pair: pair[1].score, reverse=True)
        return results


def calibrate_thresholds(
    dev_pairs: Sequence[tuple[ImageInput, ImageInput, bool]],
    *,
    target_precision: float = 0.95,
    abstain_margin: float = 0.04,
) -> MatcherThresholds:
    """Calibrate Tier 2/abstain thresholds on a labeled dev split without peeking at eval data."""
    if not dev_pairs:
        raise ValueError("dev_pairs must not be empty")

    pos_scores: list[float] = []
    neg_scores: list[float] = []
    pos_dhashes: list[int] = []

    for img_a, img_b, is_pos in dev_pairs:
        fp_a = fingerprint_image(img_a)
        fp_b = fingerprint_image(img_b)
        if fp_a.sha256 == fp_b.sha256 or fp_a.pixel_sha256 == fp_b.pixel_sha256:
            score = 1.0
            d_dist = 0
        else:
            d_dist, _, _, score = _tier2_metrics(fp_a, fp_b)
        if is_pos:
            pos_scores.append(score)
            pos_dhashes.append(d_dist)
        else:
            neg_scores.append(score)

    if not pos_scores or not neg_scores:
        return MatcherThresholds()

    # Sweep candidate decision thresholds (abstain_high) maximizing F1 subject to target_precision
    grid = sorted(
        set(round(x, 4) for x in (pos_scores + neg_scores))
        | {round(0.50 + 0.01 * i, 2) for i in range(49)}
    )
    best_th = 0.80
    best_f1 = -1.0
    fallback_th = 0.80
    fallback_f1 = -1.0

    for cand in grid:
        tp = sum(1 for s in pos_scores if s >= cand)
        fp = sum(1 for s in neg_scores if s >= cand)
        fn = len(pos_scores) - tp
        prec = tp / (tp + fp) if (tp + fp) > 0 else 1.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        if f1 > fallback_f1:
            fallback_f1 = f1
            fallback_th = cand
        if prec >= target_precision and f1 > best_f1:
            best_f1 = f1
            best_th = cand

    abstain_high = best_th if best_f1 >= 0 else fallback_th
    abstain_low = max(0.0, round(abstain_high - abstain_margin, 4))
    # Candidate gate sits slightly below abstain_low so Tier 3 can rescue borderline positives
    candidate_min = max(0.0, round(abstain_low - 0.03, 4))
    near_dup = min(0.98, max(abstain_high, round(abstain_high + 0.06, 4)))

    non_exact_pos_d = [d for d in pos_dhashes if d > 0]
    near_dup_max_d = int(max(12, min(20, np.percentile(non_exact_pos_d, 90)))) if non_exact_pos_d else 12
    cand_max_d = int(max(near_dup_max_d + 6, 24))

    thresholds = MatcherThresholds(
        near_duplicate_threshold=round(near_dup, 4),
        abstain_high=round(abstain_high, 4),
        abstain_low=round(abstain_low, 4),
        candidate_min_similarity=round(candidate_min, 4),
        candidate_max_dhash=cand_max_d,
        near_duplicate_max_dhash=near_dup_max_d,
    )
    thresholds.validate()
    return thresholds


def evaluate_matcher(
    eval_pairs: Sequence[tuple[ImageInput, ImageInput, bool]],
    *,
    matcher: Optional[TieredImageMatcher] = None,
    embed_fn: Optional[Callable[[ImageFingerprint, ImageFingerprint], float]] = None,
) -> dict[str, Any]:
    """Evaluate precision, recall, F1, abstain rate, and Tier 3 invocation discipline."""
    m = matcher or TieredImageMatcher()
    start_t3 = m.tier3_invocations
    tp = fp = tn = fn = abstained = 0
    tier_counts: dict[int, int] = {0: 0, 1: 0, 2: 0, 3: 0}
    decision_counts: dict[str, int] = {d: 0 for d in DECISIONS}
    tier3_candidate_scores: list[float] = []

    for img_a, img_b, is_pos in eval_pairs:
        res = m.compare(img_a, img_b, embed_fn=embed_fn)
        tier_counts[res.tier] = tier_counts.get(res.tier, 0) + 1
        decision_counts[res.decision] = decision_counts.get(res.decision, 0) + 1
        if res.tier3_called:
            tier3_candidate_scores.append(res.tier2_score)

        if res.decision == "abstain":
            abstained += 1
            if is_pos:
                fn += 1
        elif res.decision in POSITIVE_DECISIONS:
            if is_pos:
                tp += 1
            else:
                fp += 1
        else:
            if is_pos:
                fn += 1
            else:
                tn += 1

    total = len(eval_pairs)
    precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    abstain_rate = abstained / total if total > 0 else 0.0
    t3_calls = m.tier3_invocations - start_t3

    return {
        "total_pairs": total,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "abstained": abstained,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "abstain_rate": round(abstain_rate, 4),
        "tier_counts": tier_counts,
        "decision_counts": decision_counts,
        "tier3_invocations": t3_calls,
        "tier3_min_tier2_score": round(min(tier3_candidate_scores), 4) if tier3_candidate_scores else None,
    }


__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "NEUTRAL_BG_RGBA",
    "DECISIONS",
    "POSITIVE_DECISIONS",
    "MatcherThresholds",
    "ImageFingerprint",
    "MatchResult",
    "fingerprint_image",
    "hamming_distance",
    "cosine_similarity",
    "TieredImageMatcher",
    "calibrate_thresholds",
    "evaluate_matcher",
]
