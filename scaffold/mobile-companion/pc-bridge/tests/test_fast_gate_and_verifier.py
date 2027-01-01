from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fast_gate import triage_fast_gate
from micro_verifier import audit_slot1_output, safe_eval_arithmetic, verify_and_summarize


def test_python_fast_decision_gate_rules_and_size_cap() -> None:
    # Rejects classifiers > 50 MB
    with pytest.raises(ValueError, match="50.0 MB"):
        triage_fast_gate("hello", tiny_classifier=lambda _: ("slot0_orchestrator", 0.9), tiny_classifier_mb=65.0)

    # Native tool routing wakes zero LLMs and completes in < 100ms
    r = triage_fast_gate("Hey Trollie turn into a phoenix", require_wake_word=True)
    assert r.route == "native_tool" and not r.woke_llm and r.latency_ms < 100.0
    assert r.native_tool == {"name": "trollie_morph_shape", "target": "phoenix"}

    # Ambient chatter without wake word blocked; STOP still passes through
    assert triage_fast_gate("what time is it", require_wake_word=True).route == "false_positive_block"
    assert triage_fast_gate("stop talking", require_wake_word=True).route == "stop"
    assert triage_fast_gate("generate video of dragon").route == "pc_offload"


def test_python_micro_verifier_safe_ast_math_and_syntax() -> None:
    assert safe_eval_arithmetic("(10 + 5) * 4 / 2") == 30.0
    assert safe_eval_arithmetic("__import__('os').system('echo hi')") is None

    bad = "Result: 15 * 4 = 50\n```python\ndef broken(:\n    pass\n```"
    findings = audit_slot1_output(bad)
    kinds = [f.kind for f in findings]
    assert "math_mismatch" in kinds
    assert "python_syntax_error" in kinds

    summary = verify_and_summarize(bad, {"passed": False, "corrected_output": "Result: 15 * 4 = 60"})
    assert summary["passed"] is False
    assert summary["corrected_output"] == "Result: 15 * 4 = 60"
