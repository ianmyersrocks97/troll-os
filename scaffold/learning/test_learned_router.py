"""Focus 9 Wave 1 Lane 2 tests: router_dataset, learned_router (LOGO CV, pure-JSON, P2 lock, D10 gate),
DirectRouter shadow mode & B11/M3 overrides, and pure-Python offline fallback."""
from __future__ import annotations

import ast
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.learning import learned_router as lr_mod  # noqa: E402
from scaffold.learning import router_dataset as ds_mod  # noqa: E402
from scaffold.learning.learned_router import (  # noqa: E402
    ARTIFACT_SCHEMA,
    LearnedRouterArtifact,
    _compute_artifact_sha256,
    evaluate_promotion_gate,
    load_artifact,
    predict,
    save_artifact,
    train_and_evaluate_logo,
)
from scaffold.learning.router_dataset import (  # noqa: E402
    MIN_DECLINES,
    MIN_EXAMPLES,
    MIN_SOURCE_GROUPS,
    DatasetValidationError,
    RoutingExample,
    build_calibration_fixture,
    export_episodes_to_dataset,
    load_jsonl,
    save_jsonl,
    validate_dataset,
)
from scaffold.v4_governance.episodes_and_reports import EpisodeLogger  # noqa: E402
from scaffold.v4_governance.trust_ladder import (  # noqa: E402
    DOMAIN_STORE_WRITE,
    Ed25519Signer,
    Ed25519Verifier,
)
from scaffold.v4_runtime import router as router_mod  # noqa: E402
from scaffold.v4_runtime.router import DECLINE_OPTIONS, DirectRouter  # noqa: E402

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"


def _make_signer(seed_byte: int) -> Ed25519Signer:
    return Ed25519Signer(Ed25519PrivateKey.from_private_bytes(bytes([seed_byte] * 32)))


def _make_real_user_dataset(seed: int = 42) -> list[RoutingExample]:
    """Clone the calibration fixture shape tagged as real_user_b1 for B1/D10 positive tests."""
    cal = build_calibration_fixture(seed=seed)
    return [
        RoutingExample(
            example_id=f"real-{ex.example_id}",
            text=ex.text,
            label=ex.label,
            exact_category=ex.exact_category,
            source_group=ex.source_group,
            provenance="real_user_b1",
            ts_utc=ex.ts_utc,
            signature="ab" * 64,
        )
        for ex in cal
    ]


# ---- Charter §12 metadata & AST hygiene ----------------------------------------------------------
def test_charter_metadata_and_ast_bans_pickle_joblib_and_cloud_sdks():
    assert ds_mod.HANDSFREE_LEVEL == "H0" and ds_mod.DATA_CLASS_MAX == "P0"
    assert lr_mod.HANDSFREE_LEVEL == "H3" and lr_mod.DATA_CLASS_MAX == "P0"
    assert router_mod.HANDSFREE_LEVEL == "H3" and router_mod.DATA_CLASS_MAX == "P1"

    banned_roots = {
        "pickle",
        "joblib",
        "litellm",
        "openai",
        "anthropic",
        "boto3",
        "google",
        "cohere",
        "transformers",
        "torch",
    }
    forbidden_terms = (
        "".join(["a", "g", "p", "l"]),
        "".join(["a", "f", "f", "e", "r", "o"]),
        "".join(["m", "e", "l", "l", "o", "w"]),
    )

    for mod in (ds_mod, lr_mod, router_mod):
        src_path = Path(mod.__file__)
        text = src_path.read_text(encoding="utf-8")
        low = text.lower()
        for term in forbidden_terms:
            assert term not in low, f"forbidden literal found in {src_path}"

        tree = ast.parse(text, filename=str(src_path))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0].lower())
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0].lower())
            elif (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", getattr(node.func, "attr", "")) in ("import_module", "__import__")
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                imported.add(str(node.args[0].value).split(".")[0].lower())
        assert not (imported & banned_roots), f"banned import in {src_path}: {imported & banned_roots}"


# ---- §4.2 dataset floors, provenance, JSONL, and B1 episode export -------------------------------
def test_calibration_fixture_and_jsonl_roundtrip(tmp_path):
    rows = build_calibration_fixture(seed=42)
    assert len(rows) == 120
    assert sum(1 for r in rows if r.label == "decline") == 36
    assert len({r.source_group for r in rows}) == 6
    assert any(r.exact_category for r in rows)
    assert all(r.provenance == "synthetic_calibration_fixture" for r in rows)
    assert not any(r.provenance == "real_user_b1" for r in rows)

    summary = validate_dataset(rows)
    assert summary["total_examples"] == 120
    assert summary["decline_count"] == 36
    assert summary["source_group_count"] == 6
    assert summary["provenance"] == "synthetic_calibration_fixture"
    assert summary["provenance_breakdown"] == {"synthetic_calibration_fixture": 120}

    jsonl_path = save_jsonl(tmp_path / "cal.jsonl", rows)
    reloaded = load_jsonl(jsonl_path)
    assert reloaded == rows
    assert validate_dataset(reloaded)["dataset_sha256"] == summary["dataset_sha256"]


def test_section_42_floor_and_provenance_rejections():
    base = build_calibration_fixture(seed=42)

    # < 100 examples
    with pytest.raises(DatasetValidationError, match=str(MIN_EXAMPLES)):
        validate_dataset(base[:99])

    # < 30 declines (replace some declines with local_model)
    few_declines = []
    declines_kept = 0
    for ex in base:
        if ex.label == "decline":
            if declines_kept < MIN_DECLINES - 1:
                declines_kept += 1
                few_declines.append(ex)
            else:
                few_declines.append(
                    RoutingExample(
                        ex.example_id,
                        ex.text,
                        "local_model",
                        False,
                        ex.source_group,
                        ex.provenance,
                        ex.ts_utc,
                    )
                )
        else:
            few_declines.append(ex)
    with pytest.raises(DatasetValidationError, match=str(MIN_DECLINES)):
        validate_dataset(few_declines)

    # < 5 distinct source_groups (collapse into 4 groups)
    four_groups = [
        RoutingExample(
            ex.example_id,
            ex.text,
            ex.label,
            ex.exact_category,
            f"group_{i % (MIN_SOURCE_GROUPS - 1)}",
            ex.provenance,
            ex.ts_utc,
        )
        for i, ex in enumerate(base)
    ]
    with pytest.raises(DatasetValidationError, match=str(MIN_SOURCE_GROUPS)):
        validate_dataset(four_groups)

    # Provenance mismatch when require_real_user_provenance=True
    with pytest.raises(DatasetValidationError, match="real_user_b1"):
        validate_dataset(base, require_real_user_provenance=True)

    # Mixed real + one synthetic row must also fail require_real_user_provenance=True
    mixed = _make_real_user_dataset(seed=7)
    mixed[0] = base[0]
    with pytest.raises(DatasetValidationError, match="real_user_b1"):
        validate_dataset(mixed, require_real_user_provenance=True)

    # Invalid label
    bad_label = list(base)
    bad_label[0] = RoutingExample("x", "hello", "invalid_label", False, "g1", "real_user_b1", 1.0)
    with pytest.raises(DatasetValidationError, match="invalid label"):
        validate_dataset(bad_label)


def test_export_episodes_to_dataset_verifies_signatures_and_rejects_tamper(tmp_path):
    signer = _make_signer(11)
    logger = EpisodeLogger(tmp_path / "episodes.sqlite", signer)

    groups = ("calendar", "files", "math", "notes", "shell")
    for idx in range(105):
        g = groups[idx % len(groups)]
        if idx % 3 == 0:
            outcome = "reject" if idx % 2 == 0 else "undo"
            cap = f"{g}.draft"
            diff = "unclear maybe vague"
        elif idx % 3 == 1:
            outcome = "accept"
            cap = f"{g}.exact.clock"
            diff = None
        else:
            outcome = "edit"
            cap = f"{g}.summarize"
            diff = "summarize paragraph"
        logger.log(f"task-{idx}", cap, outcome, edit_diff=diff, ts=1_760_000_000.0 + idx)

    exported = export_episodes_to_dataset(logger, verifier=signer.verifier)
    assert len(exported) == 105
    assert all(ex.provenance == "real_user_b1" for ex in exported)
    assert sum(1 for ex in exported if ex.label == "decline") == 35
    assert sum(1 for ex in exported if ex.label == "zero_model") == 35
    assert sum(1 for ex in exported if ex.label == "local_model") == 35
    summary = validate_dataset(exported, require_real_user_provenance=True)
    assert summary["provenance"] == "real_user_b1" and summary["source_group_count"] == 5

    # Tamper one episode in SQLite -> verifier must fail closed with PermissionError
    conn = sqlite3.connect(str(tmp_path / "episodes.sqlite"))
    try:
        conn.execute("UPDATE episodes SET outcome='accept' WHERE episode_id=1")
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(PermissionError, match="failed Ed25519 verification"):
        export_episodes_to_dataset(logger, verifier=signer.verifier)


# ---- LOGO CV reproducibility, fresh subprocess reload, pure-JSON integrity ----------------------
@pytest.mark.parametrize("model_kind", ["logistic_regression", "nearest_centroid"])
def test_logo_cv_reproducibility_and_order_invariance(model_kind):
    rows = build_calibration_fixture(seed=42)
    signer = _make_signer(21)

    art1, metrics1 = train_and_evaluate_logo(rows, model_kind=model_kind, version="v1", signer=signer)
    art2, metrics2 = train_and_evaluate_logo(list(reversed(rows)), model_kind=model_kind, version="v1", signer=signer)

    assert art1.schema == ARTIFACT_SCHEMA
    assert art1.backend == "sklearn"
    assert art1.model_kind == model_kind
    assert art1.artifact_sha256 == art2.artifact_sha256
    assert art1.signature == art2.signature
    assert metrics1 == metrics2
    assert metrics1["n_groups"] == 6
    assert metrics1["accuracy"] >= 0.90
    assert metrics1["decline_recall"] >= 0.90
    assert metrics1["exact_diversion_count"] == 0


def test_fresh_subprocess_pure_json_reload_bit_exact_and_tamper_checks(tmp_path):
    rows = build_calibration_fixture(seed=42)
    signer = _make_signer(31)
    wrong_signer = _make_signer(32)
    artifact, _ = train_and_evaluate_logo(rows, model_kind="logistic_regression", version="v2", signer=signer)

    path = save_artifact(artifact, tmp_path / "learned_router.json")
    raw_text = path.read_text(encoding="utf-8")
    parsed = json.loads(raw_text)
    assert parsed["schema"] == ARTIFACT_SCHEMA
    assert parsed["artifact_sha256"] == _compute_artifact_sha256(parsed)

    probe_cases = [
        ("exact timer set countdown 10 minutes for schedule", True),
        ("convert exact units 20 km to miles for distance", False),
        ("summarize key themes and explain memo draft notes", False),
        ("maybe do something unclear with folder somehow idk", False),
    ]
    expected_preds = [predict(artifact, txt, exact_category=ex_cat) for txt, ex_cat in probe_cases]

    pub_hex = signer.verifier.public_bytes.hex()
    child_code = (
        "import json, sys; "
        f"sys.path.insert(0, {str(ROOT)!r}); "
        "from scaffold.learning.learned_router import load_artifact, predict; "
        "from scaffold.v4_governance.trust_ladder import Ed25519Verifier; "
        f"v = Ed25519Verifier(bytes.fromhex({pub_hex!r})); "
        f"art = load_artifact({str(path)!r}, verifier=v); "
        f"cases = {probe_cases!r}; "
        "out = [predict(art, t, exact_category=e) for t, e in cases]; "
        "print(json.dumps(out, sort_keys=True))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", child_code],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    child_preds = json.loads(proc.stdout.strip())
    assert child_preds == expected_preds

    # Wrong verifier must fail closed
    with pytest.raises(PermissionError, match="signature verification failed"):
        load_artifact(path, verifier=wrong_signer.verifier)

    # Tampered payload must fail SHA-256 check
    tampered_path = tmp_path / "tampered.json"
    tampered = dict(parsed)
    tampered["version"] = "v999"
    tampered_path.write_text(json.dumps(tampered, sort_keys=True), encoding="utf-8")
    with pytest.raises(ValueError, match="artifact_sha256 mismatch"):
        load_artifact(tampered_path, verifier=signer.verifier)

    # Unsigned artifact must fail when verifier is required or require_signature=True
    unsigned_art, _ = train_and_evaluate_logo(rows, force_pure_python=True, signer=None)
    unsigned_path = save_artifact(unsigned_art, tmp_path / "unsigned.json")
    with pytest.raises(PermissionError, match="unsigned"):
        load_artifact(unsigned_path, verifier=signer.verifier)
    with pytest.raises(PermissionError):
        load_artifact(unsigned_path, require_signature=True)
    with pytest.raises(PermissionError):
        load_artifact(path, require_signature=True)


# ---- P2 exact-category lock ----------------------------------------------------------------------
def test_p2_exact_category_lock_always_forces_zero_model():
    rows = build_calibration_fixture(seed=42)
    art_lr, _ = train_and_evaluate_logo(rows, model_kind="logistic_regression")
    art_pp, _ = train_and_evaluate_logo(rows, force_pure_python=True)

    adversarial_texts = [
        "maybe do something unclear whatever guess idk",
        "summarize key themes and rewrite paragraph pros and cons",
        "",
        "completely unseen tokens zzzqqq",
    ]
    for art in (art_lr, art_pp):
        for text in adversarial_texts:
            pred = predict(art, text, exact_category=True)
            assert pred == {
                "label": "zero_model",
                "confidence": 1.0,
                "probs": {"zero_model": 1.0, "local_model": 0.0, "decline": 0.0},
                "version": art.version,
                "artifact_sha256": art.artifact_sha256,
                "p2_exact_lock": True,
            }


# ---- D10 promotion gate refusals & valid pass ----------------------------------------------------
def test_d10_promotion_gate_refusals_and_valid_pass():
    user_signer = _make_signer(41)
    store_signer = _make_signer(42)
    user_verifier = user_signer.verifier

    real_train = _make_real_user_dataset(seed=101)
    real_eval = _make_real_user_dataset(seed=202)
    real_art, _ = train_and_evaluate_logo(
        real_train,
        model_kind="logistic_regression",
        version="real-v1",
        require_real_user_provenance=True,
        signer=store_signer,
    )
    valid_grant = user_signer.sign_grant({"artifact_sha256": real_art.artifact_sha256}, ts=1_760_100_000.0)

    # 1. Valid pass + deterministic replayable decision_sha256
    ok1 = evaluate_promotion_gate(
        real_art,
        real_eval,
        baseline_wrong_apply_rate=0.05,
        baseline_accuracy=0.80,
        user_grant_envelope=valid_grant,
        user_verifier=user_verifier,
    )
    ok2 = evaluate_promotion_gate(
        real_art,
        real_eval,
        baseline_wrong_apply_rate=0.05,
        baseline_accuracy=0.80,
        user_grant_envelope=valid_grant,
        user_verifier=user_verifier,
    )
    assert ok1["approved"] is True and ok1["reasons"] == []
    assert ok1["metrics"]["exact_diversion_count"] == 0
    assert ok1["artifact_sha256"] == real_art.artifact_sha256
    assert ok1["decision_sha256"] == ok2["decision_sha256"] and len(ok1["decision_sha256"]) == 64

    # 2. Refusal: no grant
    no_grant = evaluate_promotion_gate(
        real_art,
        real_eval,
        baseline_wrong_apply_rate=0.05,
        baseline_accuracy=0.80,
        user_grant_envelope=None,
        user_verifier=user_verifier,
    )
    assert no_grant["approved"] is False and "missing_user_grant" in no_grant["reasons"]

    # 3. Refusal: forged grant (bad signature)
    forged_grant = dict(valid_grant, sig="00" * 64)
    forged = evaluate_promotion_gate(
        real_art,
        real_eval,
        baseline_wrong_apply_rate=0.05,
        baseline_accuracy=0.80,
        user_grant_envelope=forged_grant,
        user_verifier=user_verifier,
    )
    assert forged["approved"] is False and any("invalid_user_grant" in r for r in forged["reasons"])

    # 4. Refusal: store-key-signed grant (wrong domain AND wrong key)
    store_write_env = store_signer.sign_write({"artifact_sha256": real_art.artifact_sha256}, ts=1_760_100_000.0)
    store_grant_env = store_signer.sign_grant({"artifact_sha256": real_art.artifact_sha256}, ts=1_760_100_000.0)
    wrong_domain_user_env = user_signer.envelope(
        DOMAIN_STORE_WRITE, {"artifact_sha256": real_art.artifact_sha256}, ts=1_760_100_000.0
    )
    for bad_env in (store_write_env, store_grant_env, wrong_domain_user_env):
        res = evaluate_promotion_gate(
            real_art,
            real_eval,
            baseline_wrong_apply_rate=0.05,
            baseline_accuracy=0.80,
            user_grant_envelope=bad_env,
            user_verifier=user_verifier,
        )
        assert res["approved"] is False and any("invalid_user_grant" in r for r in res["reasons"])

    # 5. Refusal: grant bound to wrong artifact_sha256
    other_grant = user_signer.sign_grant({"artifact_sha256": "ff" * 32}, ts=1_760_100_000.0)
    mismatch = evaluate_promotion_gate(
        real_art,
        real_eval,
        baseline_wrong_apply_rate=0.05,
        baseline_accuracy=0.80,
        user_grant_envelope=other_grant,
        user_verifier=user_verifier,
    )
    assert mismatch["approved"] is False and "grant_artifact_sha256_mismatch" in mismatch["reasons"]

    # 6. Refusal: accuracy regression
    acc_reg = evaluate_promotion_gate(
        real_art,
        real_eval,
        baseline_wrong_apply_rate=1.0,
        baseline_accuracy=1.01,
        user_grant_envelope=valid_grant,
        user_verifier=user_verifier,
    )
    assert acc_reg["approved"] is False and any("accuracy_regression" in r for r in acc_reg["reasons"])

    # 7. Refusal: higher wrong_apply_rate (craft eval row where a clearly zero_model prompt is labeled decline)
    hard_eval = list(real_eval) + [
        RoutingExample(
            example_id="real-hard-decline",
            text="convert exact units 99 km to miles for distance",
            label="decline",
            exact_category=False,
            source_group="math_units",
            provenance="real_user_b1",
            ts_utc=1_760_200_000.0,
            signature="ab" * 64,
        )
    ]
    war_reg = evaluate_promotion_gate(
        real_art,
        hard_eval,
        baseline_wrong_apply_rate=0.0,
        baseline_accuracy=0.5,
        user_grant_envelope=valid_grant,
        user_verifier=user_verifier,
    )
    assert war_reg["metrics"]["wrong_apply_rate"] > 0.0
    assert war_reg["approved"] is False and any("wrong_apply_rate_regression" in r for r in war_reg["reasons"])

    # 8b. Refusal: unsigned real-user artifact when allow_calibration_fixture=False
    unsigned_real, _ = train_and_evaluate_logo(
        real_train,
        model_kind="logistic_regression",
        version="real-unsigned",
        require_real_user_provenance=True,
        signer=None,
    )
    unsigned_grant = user_signer.sign_grant({"artifact_sha256": unsigned_real.artifact_sha256}, ts=1_760_100_000.0)
    unsigned_refused = evaluate_promotion_gate(
        unsigned_real,
        real_eval,
        baseline_wrong_apply_rate=0.05,
        baseline_accuracy=0.80,
        user_grant_envelope=unsigned_grant,
        user_verifier=user_verifier,
        allow_calibration_fixture=False,
    )
    assert unsigned_refused["approved"] is False
    assert any("signature" in r or "unsigned" in r for r in unsigned_refused["reasons"])

    # 8. Refusal: synthetic provenance without allow_calibration_fixture=True
    cal_rows = build_calibration_fixture(seed=42)
    cal_art, _ = train_and_evaluate_logo(cal_rows, force_pure_python=True)
    cal_grant = user_signer.sign_grant({"artifact_sha256": cal_art.artifact_sha256}, ts=1_760_100_000.0)
    synth_refused = evaluate_promotion_gate(
        cal_art,
        cal_rows,
        baseline_wrong_apply_rate=0.05,
        baseline_accuracy=0.80,
        user_grant_envelope=cal_grant,
        user_verifier=user_verifier,
        allow_calibration_fixture=False,
    )
    assert synth_refused["approved"] is False
    assert any("provenance_not_real_user_b1" in r for r in synth_refused["reasons"])

    # Allowed when allow_calibration_fixture=True explicitly set
    synth_ok = evaluate_promotion_gate(
        cal_art,
        cal_rows,
        baseline_wrong_apply_rate=0.05,
        baseline_accuracy=0.80,
        user_grant_envelope=cal_grant,
        user_verifier=user_verifier,
        allow_calibration_fixture=True,
    )
    assert synth_ok["approved"] is True and synth_ok["reasons"] == []


# ---- DirectRouter shadow mode & B11 override integration -----------------------------------------
def test_direct_router_shadow_non_interference_and_b11_override_with_learned_artifact():
    art, _ = train_and_evaluate_logo(build_calibration_fixture(seed=42), model_kind="logistic_regression")
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"choices": [{"message": {"content": "local-reply"}}]})
    )
    r = DirectRouter(
        transport=transport,
        skills={
            "clock": lambda t: "12:00" if "clock" in t else None,
            "alt_clock": lambda t: "12:00-alt" if "clock" in t else None,
        },
        shadow_artifact=art,
    )

    # Shadow mode logs disagreement/agreement passively without altering deterministic route.
    res1 = r.route("maybe do something unclear with folder somehow idk", confidence=0.95, action_id="a1")
    assert res1["mode"] == "local-model" and res1["result"] == "local-reply"
    assert len(r.shadow_log) == 1
    assert r.shadow_log[0]["action_id"] == "a1"
    assert r.shadow_log[0]["shadow_label"] == "decline"
    assert r.shadow_log[0]["deterministic_mode"] == "local-model"
    assert r.shadow_log[0]["disagreed"] is True

    # B11 override beats learned weights and default order; undo restores prior behavior; M3 blocks non-user.
    r.set_user_override("clock", "alt_clock", actor="user")
    res2 = r.route("check clock now", action_id="a2")
    assert res2["mode"] == "zero-model" and res2["target"] == "alt_clock" and res2["override_applied"] is True

    r.set_user_override("clock", "decline", actor="user")
    res3 = r.route("check clock now", action_id="a3")
    assert res3["mode"] == "declined" and res3["override_applied"] is True and res3["options"] == list(DECLINE_OPTIONS)

    assert r.undo_user_override(actor="user")["restored_mode"] == "alt_clock"
    assert r.route("check clock now", action_id="a4")["target"] == "alt_clock"
    assert r.undo_user_override(actor="user")["restored_mode"] is None
    assert r.route("check clock now", action_id="a5")["target"] == "clock"

    with pytest.raises(PermissionError, match="M3"):
        r.set_user_override("clock", "decline", actor="hive")
    with pytest.raises(PermissionError, match="M3"):
        r.undo_user_override(actor="hive")


# ---- Degraded pure-Python fallback (offline Debian 13 without sklearn/numpy) ---------------------
def test_degraded_pure_python_fallback_without_sklearn_or_numpy(monkeypatch, tmp_path):
    for mod_name in list(sys.modules):
        if mod_name == "sklearn" or mod_name.startswith("sklearn.") or mod_name == "numpy" or mod_name.startswith("numpy."):
            monkeypatch.setitem(sys.modules, mod_name, None)
    monkeypatch.setitem(sys.modules, "sklearn", None)
    monkeypatch.setitem(sys.modules, "numpy", None)

    signer = _make_signer(55)
    rows = build_calibration_fixture(seed=42)
    artifact, metrics = train_and_evaluate_logo(
        rows,
        model_kind="logistic_regression",  # requested LR, cleanly degrades to pure-Python nearest_centroid
        version="offline-v1",
        signer=signer,
    )
    assert isinstance(artifact, LearnedRouterArtifact)
    assert artifact.backend == "pure_python"
    assert artifact.model_kind == "nearest_centroid"
    assert artifact.weights is None and artifact.intercept is None
    assert artifact.centroids is not None and len(artifact.centroids) == 3
    assert metrics["backend"] == "pure_python"
    assert metrics["accuracy"] >= 0.85
    assert metrics["decline_recall"] >= 0.85
    assert metrics["exact_diversion_count"] == 0

    saved = save_artifact(artifact, tmp_path / "offline_art.json")
    loaded = load_artifact(saved, verifier=signer.verifier)
    assert loaded.artifact_sha256 == artifact.artifact_sha256
    assert predict(loaded, "maybe do something unclear somehow idk")["label"] == "decline"
    assert predict(loaded, "summarize key themes and explain memo draft notes")["label"] == "local_model"
    assert predict(loaded, "convert exact units 20 km to miles for distance")["label"] == "zero_model"
    assert predict(loaded, "maybe unclear idk", exact_category=True)["p2_exact_lock"] is True
