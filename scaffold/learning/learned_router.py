"""Spec v4 §4.2 offline learned router: LOGO CV, pure-JSON signed artifacts, P2 exact lock, and D10 promotion gate.

Charter enforcement (Charter §12 / Focus 9 §4.2 / P2 / D10):
- 3A (On-device state): learned router training, evaluation, and artifact storage stay local (P0).
- Pure-JSON persistence: ZERO pickle or joblib anywhere. Models persist as canonical pure-JSON
  vocab/idf/weights/intercept/centroids + SHA-256 integrity digest + Ed25519 signature.
- P2 post-mortem lock: when exact_category=True, predict() ALWAYS returns zero_model with
  confidence 1.0 and p2_exact_lock=True, guaranteeing exact_diversion_count == 0.
- D10 promotion gate: promotion requires real_user_b1 provenance (unless calibration explicitly
  allowed), non-regressing accuracy and wrong_apply_rate on frozen eval, zero exact diversions,
  and a valid Ed25519 user grant signed under DOMAIN_USER_GRANT bound to artifact_sha256.
- Graceful offline degradation: lazy imports for scikit-learn / numpy with a clean pure-Python
  stdlib TF-IDF + L2-normalized nearest-centroid fallback.
- Zero network, zero paid spend, zero cloud SDK imports.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .router_dataset import (
    VALID_LABELS,
    VALID_PROVENANCES,
    RoutingExample,
    validate_dataset,
)

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

ARTIFACT_SCHEMA = "hexgenie.learned_router.v1"
DOMAIN_LEARNED_ROUTER = b"hive.v4.learned-router\x00"
VALID_MODEL_KINDS = frozenset({"logistic_regression", "nearest_centroid"})
VALID_BACKENDS = frozenset({"sklearn", "pure_python"})

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_CENTROID_TEMPERATURE = 5.0


@dataclass(frozen=True)
class LearnedRouterArtifact:
    """Canonical pure-JSON learned router model artifact with SHA-256 digest and optional Ed25519 signature."""

    schema: str
    model_kind: str
    backend: str
    version: str
    dataset_sha256: str
    provenance: str
    vocab: list[str]
    idf: list[float]
    classes: list[str]
    weights: list[list[float]] | None
    intercept: list[float] | None
    centroids: list[list[float]] | None
    logo_metrics: dict[str, Any]
    artifact_sha256: str
    signature: str | None = None

    def core_payload(self) -> dict[str, Any]:
        """Return the canonical dictionary excluding artifact_sha256 and signature."""
        return {
            "schema": self.schema,
            "model_kind": self.model_kind,
            "backend": self.backend,
            "version": self.version,
            "dataset_sha256": self.dataset_sha256,
            "provenance": self.provenance,
            "vocab": list(self.vocab),
            "idf": [float(v) for v in self.idf],
            "classes": list(self.classes),
            "weights": (
                [[float(v) for v in row] for row in self.weights]
                if self.weights is not None
                else None
            ),
            "intercept": [float(v) for v in self.intercept] if self.intercept is not None else None,
            "centroids": (
                [[float(v) for v in row] for row in self.centroids]
                if self.centroids is not None
                else None
            ),
            "logo_metrics": self.logo_metrics,
        }

    def to_dict(self) -> dict[str, Any]:
        out = self.core_payload()
        out["artifact_sha256"] = self.artifact_sha256
        out["signature"] = self.signature
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "LearnedRouterArtifact":
        if not isinstance(data, Mapping):
            raise ValueError("artifact payload must be a JSON object")
        required = (
            "schema",
            "model_kind",
            "backend",
            "version",
            "dataset_sha256",
            "provenance",
            "vocab",
            "idf",
            "classes",
            "weights",
            "intercept",
            "centroids",
            "logo_metrics",
            "artifact_sha256",
        )
        missing = [k for k in required if k not in data]
        if missing:
            raise ValueError(f"artifact missing required fields: {missing}")
        schema = str(data["schema"])
        if schema != ARTIFACT_SCHEMA:
            raise ValueError(f"unsupported artifact schema {schema!r}; expected {ARTIFACT_SCHEMA!r}")
        model_kind = str(data["model_kind"])
        if model_kind not in VALID_MODEL_KINDS:
            raise ValueError(f"unsupported model_kind {model_kind!r}")
        backend = str(data["backend"])
        if backend not in VALID_BACKENDS:
            raise ValueError(f"unsupported backend {backend!r}")
        vocab = [str(t) for t in data["vocab"]]
        idf = [float(v) for v in data["idf"]]
        if len(vocab) != len(idf):
            raise ValueError(f"vocab/idf length mismatch: {len(vocab)} vs {len(idf)}")
        classes = [str(c) for c in data["classes"]]
        if not classes:
            raise ValueError("artifact classes must be non-empty")
        weights = (
            [[float(v) for v in row] for row in data["weights"]]
            if data["weights"] is not None
            else None
        )
        intercept = [float(v) for v in data["intercept"]] if data["intercept"] is not None else None
        centroids = (
            [[float(v) for v in row] for row in data["centroids"]]
            if data["centroids"] is not None
            else None
        )
        if model_kind == "logistic_regression":
            if weights is None or intercept is None:
                raise ValueError("logistic_regression artifact requires weights and intercept")
            if len(weights) != len(classes) or len(intercept) != len(classes):
                raise ValueError("logistic_regression weights/intercept row count must match classes")
            if any(len(row) != len(vocab) for row in weights):
                raise ValueError("logistic_regression weights column count must match vocab")
        else:
            if centroids is None:
                raise ValueError("nearest_centroid artifact requires centroids")
            if len(centroids) != len(classes):
                raise ValueError("nearest_centroid row count must match classes")
            if any(len(row) != len(vocab) for row in centroids):
                raise ValueError("nearest_centroid column count must match vocab")
        logo_metrics = data["logo_metrics"]
        if not isinstance(logo_metrics, dict):
            raise ValueError("logo_metrics must be a dict")
        sig = data.get("signature")
        if sig is not None and not isinstance(sig, str):
            raise ValueError("signature must be str or None")
        return cls(
            schema=schema,
            model_kind=model_kind,
            backend=backend,
            version=str(data["version"]),
            dataset_sha256=str(data["dataset_sha256"]),
            provenance=str(data["provenance"]),
            vocab=vocab,
            idf=idf,
            classes=classes,
            weights=weights,
            intercept=intercept,
            centroids=centroids,
            logo_metrics=logo_metrics,
            artifact_sha256=str(data["artifact_sha256"]),
            signature=sig,
        )


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _compute_artifact_sha256(payload_without_sha_and_sig: Mapping[str, Any]) -> str:
    """Compute deterministic canonical-JSON SHA-256 over artifact payload without sha256/signature."""
    cleaned = {
        k: v
        for k, v in payload_without_sha_and_sig.items()
        if k not in ("artifact_sha256", "signature")
    }
    return hashlib.sha256(_canonical_json_bytes(cleaned)).hexdigest()


# ---- deterministic TF-IDF vectorization (stdlib only) --------------------------------------------
def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _fit_tfidf(texts: Sequence[str]) -> tuple[list[str], list[float], list[list[float]]]:
    tokenized = [_tokenize(t) for t in texts]
    n_docs = len(tokenized)
    df: Counter[str] = Counter()
    for toks in tokenized:
        for tok in set(toks):
            df[tok] += 1
    vocab = sorted(df.keys())
    vocab_index = {tok: idx for idx, tok in enumerate(vocab)}
    idf = [math.log((1.0 + n_docs) / (1.0 + df[tok])) + 1.0 for tok in vocab]
    vectors = [_vectorize_tokens(toks, vocab_index, idf) for toks in tokenized]
    return vocab, idf, vectors


def _vectorize_tokens(
    tokens: Sequence[str],
    vocab_index: Mapping[str, int],
    idf: Sequence[float],
) -> list[float]:
    dim = len(idf)
    vec = [0.0] * dim
    if not tokens or dim == 0:
        return vec
    counts = Counter(tokens)
    sq_sum = 0.0
    for tok, cnt in counts.items():
        idx = vocab_index.get(tok)
        if idx is not None:
            val = float(cnt) * float(idf[idx])
            vec[idx] = val
            sq_sum += val * val
    if sq_sum > 0.0:
        inv_norm = 1.0 / math.sqrt(sq_sum)
        for i in range(dim):
            if vec[i] != 0.0:
                vec[i] *= inv_norm
    return vec


def _vectorize_text(text: str, vocab: Sequence[str], idf: Sequence[float]) -> list[float]:
    vocab_index = {tok: idx for idx, tok in enumerate(vocab)}
    return _vectorize_tokens(_tokenize(text), vocab_index, idf)


def _l2_normalize(vec: Sequence[float]) -> list[float]:
    sq_sum = sum(float(v) * float(v) for v in vec)
    if sq_sum <= 0.0:
        return [0.0 for _ in vec]
    inv = 1.0 / math.sqrt(sq_sum)
    return [float(v) * inv for v in vec]


def _softmax(scores: Sequence[float]) -> list[float]:
    if not scores:
        return []
    m = max(scores)
    exps = [math.exp(s - m) for s in scores]
    total = sum(exps)
    if total <= 0.0:
        return [1.0 / len(scores)] * len(scores)
    return [e / total for e in exps]


# ---- lazy sklearn/numpy import & pure-Python fallback --------------------------------------------
def _try_import_sklearn() -> tuple[Any, Any, Any]:
    try:
        import numpy as np
        from sklearn.linear_model import LogisticRegression
        from sklearn.neighbors import NearestCentroid
        return np, LogisticRegression, NearestCentroid
    except ImportError:
        return None, None, None


def _fit_pure_python_centroids(
    vectors: Sequence[Sequence[float]],
    labels: Sequence[str],
) -> tuple[list[str], list[list[float]]]:
    classes = sorted(set(labels))
    dim = len(vectors[0]) if vectors else 0
    centroids: list[list[float]] = []
    for cls in classes:
        acc = [0.0] * dim
        count = 0
        for vec, lbl in zip(vectors, labels):
            if lbl == cls:
                count += 1
                for i, v in enumerate(vec):
                    acc[i] += v
        if count > 0:
            mean_vec = [v / count for v in acc]
        else:
            mean_vec = acc
        centroids.append(_l2_normalize(mean_vec))
    return classes, centroids


def _fit_model_parameters(
    examples: Sequence[RoutingExample],
    *,
    model_kind: str,
    force_pure_python: bool,
) -> dict[str, Any]:
    if model_kind not in VALID_MODEL_KINDS:
        raise ValueError(f"unsupported model_kind {model_kind!r}; expected one of {sorted(VALID_MODEL_KINDS)}")

    texts = [ex.text for ex in examples]
    labels = [ex.label for ex in examples]
    vocab, idf, vectors = _fit_tfidf(texts)

    np_mod, lr_cls, nc_cls = (None, None, None) if force_pure_python else _try_import_sklearn()
    use_sklearn = (not force_pure_python) and (np_mod is not None) and (lr_cls is not None) and (nc_cls is not None)

    if use_sklearn:
        X = np_mod.asarray(vectors, dtype=np_mod.float64)
        y = np_mod.asarray(labels)
        if model_kind == "logistic_regression":
            clf = lr_cls(C=4.0, max_iter=500, random_state=0)
            clf.fit(X, y)
            classes = [str(c) for c in clf.classes_.tolist()]
            raw_coef = [[float(v) for v in row] for row in clf.coef_.tolist()]
            raw_intercept = [float(v) for v in clf.intercept_.tolist()]
            if len(classes) == 2 and len(raw_coef) == 1:
                # Expand binary decision function z to 2-class softmax logits [0, z]
                weights = [[0.0] * len(vocab), raw_coef[0]]
                intercept = [0.0, raw_intercept[0]]
            else:
                weights = raw_coef
                intercept = raw_intercept
            return {
                "model_kind": "logistic_regression",
                "backend": "sklearn",
                "vocab": vocab,
                "idf": idf,
                "classes": classes,
                "weights": weights,
                "intercept": intercept,
                "centroids": None,
            }
        # sklearn nearest_centroid
        clf = nc_cls(metric="euclidean")
        clf.fit(X, y)
        classes = [str(c) for c in clf.classes_.tolist()]
        centroids = [_l2_normalize([float(v) for v in row]) for row in clf.centroids_.tolist()]
        return {
            "model_kind": "nearest_centroid",
            "backend": "sklearn",
            "vocab": vocab,
            "idf": idf,
            "classes": classes,
            "weights": None,
            "intercept": None,
            "centroids": centroids,
        }

    # Clean pure-Python stdlib fallback (TF-IDF + L2-normalized nearest-centroid)
    classes, centroids = _fit_pure_python_centroids(vectors, labels)
    return {
        "model_kind": "nearest_centroid",
        "backend": "pure_python",
        "vocab": vocab,
        "idf": idf,
        "classes": classes,
        "weights": None,
        "intercept": None,
        "centroids": centroids,
    }


def _build_artifact(
    params: Mapping[str, Any],
    *,
    version: str,
    dataset_sha256: str,
    provenance: str,
    logo_metrics: dict[str, Any],
    signer: Any = None,
) -> LearnedRouterArtifact:
    core = {
        "schema": ARTIFACT_SCHEMA,
        "model_kind": params["model_kind"],
        "backend": params["backend"],
        "version": str(version),
        "dataset_sha256": str(dataset_sha256),
        "provenance": str(provenance),
        "vocab": list(params["vocab"]),
        "idf": [float(v) for v in params["idf"]],
        "classes": list(params["classes"]),
        "weights": params["weights"],
        "intercept": params["intercept"],
        "centroids": params["centroids"],
        "logo_metrics": logo_metrics,
    }
    artifact_sha256 = _compute_artifact_sha256(core)
    signature: str | None = None
    if signer is not None:
        signature = signer.sign(DOMAIN_LEARNED_ROUTER, {"artifact_sha256": artifact_sha256})
    return LearnedRouterArtifact(
        schema=core["schema"],
        model_kind=core["model_kind"],
        backend=core["backend"],
        version=core["version"],
        dataset_sha256=core["dataset_sha256"],
        provenance=core["provenance"],
        vocab=core["vocab"],
        idf=core["idf"],
        classes=core["classes"],
        weights=core["weights"],
        intercept=core["intercept"],
        centroids=core["centroids"],
        logo_metrics=core["logo_metrics"],
        artifact_sha256=artifact_sha256,
        signature=signature,
    )


def predict(
    artifact: LearnedRouterArtifact,
    text: str,
    *,
    exact_category: bool = False,
) -> dict[str, Any]:
    """Predict routing label for text using a pure-JSON LearnedRouterArtifact.

    HARD P2 post-mortem invariant: if exact_category=True, ALWAYS returns zero_model with
    confidence 1.0 and p2_exact_lock=True without touching learned weights.
    """
    if exact_category:
        return {
            "label": "zero_model",
            "confidence": 1.0,
            "probs": {"zero_model": 1.0, "local_model": 0.0, "decline": 0.0},
            "version": artifact.version,
            "artifact_sha256": artifact.artifact_sha256,
            "p2_exact_lock": True,
        }

    vec = _vectorize_text(text, artifact.vocab, artifact.idf)
    classes = artifact.classes

    if artifact.model_kind == "logistic_regression":
        if artifact.weights is None or artifact.intercept is None:
            raise ValueError("logistic_regression artifact missing weights or intercept")
        logits: list[float] = []
        for row, bias in zip(artifact.weights, artifact.intercept):
            dot = sum(w * x for w, x in zip(row, vec))
            logits.append(dot + bias)
        probs_list = _softmax(logits)
    elif artifact.model_kind == "nearest_centroid":
        if artifact.centroids is None:
            raise ValueError("nearest_centroid artifact missing centroids")
        sims: list[float] = []
        for centroid in artifact.centroids:
            c_norm = math.sqrt(sum(c * c for c in centroid))
            if c_norm > 0.0:
                sim = sum(c * x for c, x in zip(centroid, vec)) / c_norm
            else:
                sim = 0.0
            sims.append(sim * _CENTROID_TEMPERATURE)
        probs_list = _softmax(sims)
    else:
        raise ValueError(f"unsupported model_kind {artifact.model_kind!r}")

    probs: dict[str, float] = {lbl: 0.0 for lbl in sorted(VALID_LABELS)}
    for cls_name, p in zip(classes, probs_list):
        probs[cls_name] = float(p)

    # Deterministic tie-breaking: prefer highest prob; on exact tie prefer decline (fail-closed)
    # because classes are ordered alphabetically ("decline" < "local_model" < "zero_model").
    best_idx = 0
    best_prob = probs_list[0]
    for i in range(1, len(probs_list)):
        if probs_list[i] > best_prob:
            best_prob = probs_list[i]
            best_idx = i
    best_label = classes[best_idx]

    return {
        "label": best_label,
        "confidence": float(best_prob),
        "probs": probs,
        "version": artifact.version,
        "artifact_sha256": artifact.artifact_sha256,
        "p2_exact_lock": False,
    }


def _evaluate_examples(
    artifact: LearnedRouterArtifact,
    examples: Sequence[RoutingExample],
) -> dict[str, Any]:
    total = len(examples)
    if total == 0:
        raise ValueError("evaluation examples must be non-empty")
    correct = 0
    true_declines = 0
    recalled_declines = 0
    wrong_applies = 0
    exact_diversions = 0

    for ex in examples:
        out = predict(artifact, ex.text, exact_category=ex.exact_category)
        pred_label = out["label"]
        if pred_label == ex.label:
            correct += 1
        if ex.label == "decline":
            true_declines += 1
            if pred_label == "decline":
                recalled_declines += 1
            else:
                wrong_applies += 1
        if ex.exact_category and pred_label != "zero_model":
            exact_diversions += 1

    accuracy = correct / total
    decline_recall = (recalled_declines / true_declines) if true_declines > 0 else 1.0
    wrong_apply_rate = wrong_applies / total

    return {
        "accuracy": float(accuracy),
        "decline_recall": float(decline_recall),
        "wrong_apply_rate": float(wrong_apply_rate),
        "wrong_apply_count": int(wrong_applies),
        "exact_diversion_count": int(exact_diversions),
        "n_examples": int(total),
        "n_declines": int(true_declines),
    }


def train_and_evaluate_logo(
    examples: Sequence[RoutingExample] | Iterable[RoutingExample],
    *,
    model_kind: str = "logistic_regression",
    version: str = "v1",
    require_real_user_provenance: bool = False,
    signer: Any = None,
    force_pure_python: bool = False,
) -> tuple[LearnedRouterArtifact, dict[str, Any]]:
    """Validate dataset, run deterministic Leave-One-Group-Out CV, and train final pure-JSON artifact."""
    rows = list(examples)
    summary = validate_dataset(rows, require_real_user_provenance=require_real_user_provenance)
    # Sort rows canonically so training and LOGO evaluation are completely order-independent.
    rows.sort(key=lambda r: (r.source_group, r.example_id, r.ts_utc, r.text))

    groups = sorted(summary["group_counts"].keys())
    per_fold: dict[str, dict[str, Any]] = {}
    agg_total = 0
    agg_correct = 0
    agg_true_declines = 0
    agg_recalled_declines = 0
    agg_wrong_applies = 0
    agg_exact_diversions = 0

    for held_out in groups:
        train_rows = [r for r in rows if r.source_group != held_out]
        val_rows = [r for r in rows if r.source_group == held_out]
        fold_params = _fit_model_parameters(
            train_rows,
            model_kind=model_kind,
            force_pure_python=force_pure_python,
        )
        fold_artifact = _build_artifact(
            fold_params,
            version=f"{version}-fold-{held_out}",
            dataset_sha256=summary["dataset_sha256"],
            provenance=summary["provenance"],
            logo_metrics={},
            signer=None,
        )
        fold_eval = _evaluate_examples(fold_artifact, val_rows)
        per_fold[held_out] = fold_eval

        agg_total += fold_eval["n_examples"]
        agg_correct += round(fold_eval["accuracy"] * fold_eval["n_examples"])
        agg_true_declines += fold_eval["n_declines"]
        agg_recalled_declines += fold_eval["n_declines"] - fold_eval["wrong_apply_count"]
        agg_wrong_applies += fold_eval["wrong_apply_count"]
        agg_exact_diversions += fold_eval["exact_diversion_count"]

    final_params = _fit_model_parameters(
        rows,
        model_kind=model_kind,
        force_pure_python=force_pure_python,
    )

    logo_metrics: dict[str, Any] = {
        "accuracy": float(agg_correct / agg_total) if agg_total > 0 else 0.0,
        "decline_recall": float(agg_recalled_declines / agg_true_declines) if agg_true_declines > 0 else 1.0,
        "wrong_apply_rate": float(agg_wrong_applies / agg_total) if agg_total > 0 else 0.0,
        "wrong_apply_count": int(agg_wrong_applies),
        "exact_diversion_count": int(agg_exact_diversions),
        "n_examples": int(agg_total),
        "n_declines": int(agg_true_declines),
        "n_groups": len(groups),
        "backend": final_params["backend"],
        "model_kind": final_params["model_kind"],
        "per_fold": per_fold,
    }

    artifact = _build_artifact(
        final_params,
        version=version,
        dataset_sha256=summary["dataset_sha256"],
        provenance=summary["provenance"],
        logo_metrics=logo_metrics,
        signer=signer,
    )
    return artifact, logo_metrics


def save_artifact(artifact: LearnedRouterArtifact, path: str | Path) -> Path:
    """Persist LearnedRouterArtifact as canonical pure JSON (never pickle/joblib)."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(artifact.to_dict(), sort_keys=True, indent=2, ensure_ascii=True) + "\n"
    out_path.write_text(text, encoding="utf-8")
    return out_path


def load_artifact(
    path: str | Path,
    *,
    verifier: Any = None,
    require_signature: bool = False,
) -> LearnedRouterArtifact:
    """Load and verify a pure-JSON LearnedRouterArtifact (SHA-256 + optional Ed25519 signature)."""
    in_path = Path(path)
    try:
        data = json.loads(in_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"corrupt JSON artifact at {in_path}: {exc}") from exc

    artifact = LearnedRouterArtifact.from_dict(data)
    expected_sha = _compute_artifact_sha256(artifact.core_payload())
    if not hmac.compare_digest(expected_sha, artifact.artifact_sha256):
        raise ValueError(
            f"artifact_sha256 mismatch: expected {expected_sha}, got {artifact.artifact_sha256}"
        )

    if require_signature and verifier is None:
        raise PermissionError("Ed25519 verifier required to enforce artifact signature")
    if verifier is not None:
        if not artifact.signature:
            raise PermissionError("artifact is unsigned; Ed25519 signature required")
        try:
            verifier.verify(
                DOMAIN_LEARNED_ROUTER,
                {"artifact_sha256": artifact.artifact_sha256},
                artifact.signature,
            )
        except Exception as exc:
            raise PermissionError(f"artifact signature verification failed: {exc}") from exc

    return artifact


def evaluate_promotion_gate(
    artifact: LearnedRouterArtifact,
    frozen_eval_examples: Sequence[RoutingExample],
    *,
    baseline_wrong_apply_rate: float,
    baseline_accuracy: float,
    user_grant_envelope: dict[str, Any] | None = None,
    user_verifier: Any = None,
    allow_calibration_fixture: bool = False,
) -> dict[str, Any]:
    """D10 promotion gate for a learned router artifact on a frozen evaluation set.

    All five checks must pass:
    1. provenance == "real_user_b1" (unless allow_calibration_fixture=True)
    2. frozen accuracy >= baseline_accuracy
    3. frozen wrong_apply_rate <= baseline_wrong_apply_rate
    4. exact_diversion_count == 0
    5. valid Ed25519 user_grant_envelope signed for DOMAIN_USER_GRANT with
       payload["artifact_sha256"] == artifact.artifact_sha256.
    """
    from scaffold.v4_governance.trust_ladder import DOMAIN_USER_GRANT

    eval_rows = list(frozen_eval_examples)
    if not eval_rows:
        raise ValueError("frozen_eval_examples must be non-empty")

    reasons: list[str] = []

    expected_sha = _compute_artifact_sha256(artifact.core_payload())
    if not hmac.compare_digest(expected_sha, artifact.artifact_sha256):
        reasons.append("artifact_sha256_mismatch")

    metrics = _evaluate_examples(artifact, eval_rows)

    # Check 1: Provenance (+ signature required for real production artifacts)
    if not allow_calibration_fixture:
        if artifact.provenance != "real_user_b1":
            reasons.append(f"provenance_not_real_user_b1:{artifact.provenance}")
        eval_provs = sorted({ex.provenance for ex in eval_rows if ex.provenance != "real_user_b1"})
        if eval_provs:
            reasons.append(f"eval_provenance_not_real_user_b1:{','.join(eval_provs)}")
        if not artifact.signature:
            reasons.append("missing_artifact_signature")

    # Check 2: Frozen accuracy >= baseline_accuracy
    if metrics["accuracy"] < float(baseline_accuracy):
        reasons.append(
            f"accuracy_regression:{metrics['accuracy']:.6f}<{float(baseline_accuracy):.6f}"
        )

    # Check 3: Frozen wrong_apply_rate <= baseline_wrong_apply_rate
    if metrics["wrong_apply_rate"] > float(baseline_wrong_apply_rate):
        reasons.append(
            f"wrong_apply_rate_regression:{metrics['wrong_apply_rate']:.6f}>{float(baseline_wrong_apply_rate):.6f}"
        )

    # Check 4: Zero exact-category diversions (P2 lock)
    if metrics["exact_diversion_count"] != 0:
        reasons.append(f"exact_diversion_nonzero:{metrics['exact_diversion_count']}")

    # Check 5: D10 Ed25519 user grant signed under DOMAIN_USER_GRANT bound to artifact_sha256
    if user_grant_envelope is None:
        reasons.append("missing_user_grant")
    elif user_verifier is None:
        reasons.append("missing_user_verifier")
    else:
        try:
            payload = user_verifier.verify_envelope(DOMAIN_USER_GRANT, user_grant_envelope)
        except Exception as exc:  # noqa: BLE001
            reasons.append(f"invalid_user_grant:{type(exc).__name__}")
        else:
            if not isinstance(payload, dict):
                reasons.append("invalid_user_grant:payload_not_dict")
            elif payload.get("artifact_sha256") != artifact.artifact_sha256:
                reasons.append("grant_artifact_sha256_mismatch")

    approved = len(reasons) == 0
    decision_payload = {
        "approved": approved,
        "reasons": reasons,
        "metrics": metrics,
        "artifact_sha256": artifact.artifact_sha256,
        "baseline_accuracy": float(baseline_accuracy),
        "baseline_wrong_apply_rate": float(baseline_wrong_apply_rate),
    }
    decision_sha256 = hashlib.sha256(_canonical_json_bytes(decision_payload)).hexdigest()

    return {
        "approved": approved,
        "reasons": reasons,
        "metrics": metrics,
        "artifact_sha256": artifact.artifact_sha256,
        "decision_sha256": decision_sha256,
    }


__all__ = [
    "ARTIFACT_SCHEMA",
    "DATA_CLASS_MAX",
    "DOMAIN_LEARNED_ROUTER",
    "HANDSFREE_LEVEL",
    "LearnedRouterArtifact",
    "VALID_BACKENDS",
    "VALID_MODEL_KINDS",
    "_compute_artifact_sha256",
    "evaluate_promotion_gate",
    "load_artifact",
    "predict",
    "save_artifact",
    "train_and_evaluate_logo",
]
