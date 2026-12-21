"""HIVE-OP step (c), Part A: deterministic size/token comparison of the work-order prompt, flag off vs on.

Builds the EXACT prompts run_workorder.execute sends (builder and verifier) for every order, with
HIVE_OP_WORKORDER unset (English) and "1" (HIVE-OP), by reusing the capture harness of
scaffold/runner/test_hive_op_workorder.py. Counts bytes/chars, optional tokens (llama-tokenize, vocab only,
CPU: -ngl 0, no inference, no server), the flag-on byte breakdown, and the safety-line gate.
Stdlib only. Measures; flips no default.

  python measure_workorder.py --out result.json [--tokenizer EXE] [--model NAME=GGUF ...]
Without --tokenizer / --model, tokens are recorded as null with a reason (NOT_RUN); bytes/chars still run.
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "scaffold/runner"))
import test_hive_op_workorder as T  # noqa: E402  (patches yaml, imports the runner and the translator)

tw, runner = T.tw, T.runner


def order_files(root=ROOT):
    return sorted((root / "workorders").glob("*.md"))


def safety_gate(wo_text, off, on, agents_md):
    """100% of the runner's safety sentences and the AGENTS.md hard rules the order cites, verbatim in the flag-on prompt."""
    safety = off["builder"][len(wo_text):]  # suffix exactly as the unmodified runner sent it
    fallback = on["builder"] == off["builder"]
    # Verbatim means: byte-exact substring of the prompt the model reads. d[] entries are JSON-escaped (guillemets), so
    # compare against the decoded envelope as well as the raw prompt.
    text = on["builder"] if fallback else tw.to_text(on["builder"])
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", safety.strip()) if s]
    rules = {k: v for k, v in tw._hard_rules(agents_md).items() if k.lower() in wo_text.lower()}
    miss = [s for s in sentences if s not in text] + [k for k, v in rules.items() if v not in text]
    return {"safety_sentences": len(sentences), "cited_rules": sorted(rules), "missing": miss,
            "whole_suffix_present": safety in text, "pass": not miss and safety in text, "english_fallback": fallback}


def breakdown(prompt_on):
    """Where the flag-on builder bytes go. Returns None for a fallback (no envelope)."""
    if not prompt_on.startswith("HIVE-OP/1.0 ec envelope"):
        return None
    i = prompt_on.index("{")
    env = json.loads(prompt_on[i:])
    b = tw.binding_count(env)
    u = lambda s: len(s.encode("utf-8"))  # noqa: E731
    p_raw = sum(u(x) for x in env["p"])
    d_bind = sum(u(x["v"]) for x in env["d"][:b])
    d_untr = sum(u(x["v"]) for x in env["d"][b:])
    env_bytes = u(prompt_on[i:])
    return {"header": u(prompt_on[:i]), "envelope_total": env_bytes, "binding_d_text": d_bind,
            "p_lines_text": p_raw, "untrusted_d_text": d_untr,
            "json_overhead": env_bytes - p_raw - d_bind - d_untr, "binding_entries": b, "d_entries": len(env["d"]),
            "p_lines": len(env["p"]), "trailing": u(prompt_on) - u(prompt_on[:i]) - env_bytes}


def tokenize(exe, model, texts, tmp):
    """Token counts per text via llama-tokenize --ids --no-bos (vocab only, -ngl 0). One call per text."""
    out = []
    for n, text in enumerate(texts):
        f = Path(tmp) / ("t%d.txt" % n)
        f.write_bytes(text.encode("utf-8"))
        r = subprocess.run([str(exe), "-m", str(model), "--ids", "--no-bos", "--log-disable", "-ngl", "0", "-f", str(f)],
                           capture_output=True, text=True, timeout=300)
        ids = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 and r.stdout.strip() else None
        out.append(len(ids) if ids is not None else None)
    return out


def measure(root=ROOT, tokenizer=None, models=None, tmp=None):
    agents_md = (root / "AGENTS.md").read_text(encoding="utf-8")
    rows, texts = [], []
    for f in order_files(root):
        wo = f.read_text(encoding="utf-8-sig")
        off, on = T.capture(wo, repo=root), T.capture(wo, {tw.FLAG: "1"}, repo=root)
        steps = []
        T.capture(wo, {tw.FLAG: "1"}, repo=root, steps=steps)
        info = steps[0].get("hive_op") if steps else None
        row = {"order": f.name, "workorder_bytes": len(wo.encode("utf-8")), "mode": info, "gate": safety_gate(wo, off, on, agents_md),
               "breakdown": breakdown(on["builder"]), "arms": {}}
        for arm, pr in (("english", off), ("hive_op", on)):
            for role in ("builder", "verifier"):
                t = pr[role]
                row["arms"].setdefault(arm, {})[role] = {"bytes": len(t.encode("utf-8")), "chars": len(t), "tokens": {}}
                texts.append((row, arm, role, t))
        rows.append(row)
    tokens_status = "NOT_RUN: no --tokenizer and --model given"
    if tokenizer and models:
        tokens_status = "llama-tokenize --ids --no-bos -ngl 0 (vocab only, CPU); count includes any start-of-text token the vocab adds"
        with tempfile.TemporaryDirectory(dir=tmp) as td:
            for name, gguf in models.items():
                try:
                    counts = tokenize(tokenizer, gguf, [t[3] for t in texts], td)
                except Exception as exc:  # tool or model unusable: that tokenizer is NOT_RUN, the rest of the report stands
                    counts = [None] * len(texts)
                    tokens_status += "; %s NOT_RUN (%s)" % (name, type(exc).__name__)
                for (row, arm, role, _), c in zip(texts, counts):
                    row["arms"][arm][role]["tokens"][name] = c
    return {"tokens_status": tokens_status, "tokenizers": {k: str(v) for k, v in (models or {}).items()}, "orders": rows,
            "totals": totals(rows, list(models or {}))}


def totals(rows, names):
    out = {}
    for arm in ("english", "hive_op"):
        for role in ("builder", "verifier"):
            t = {"bytes": 0, "chars": 0}
            for n in names:
                t["tokens_" + n] = 0
            for r in rows:
                x = r["arms"][arm][role]
                t["bytes"] += x["bytes"]
                t["chars"] += x["chars"]
                for n in names:
                    c = x["tokens"].get(n)
                    t["tokens_" + n] = None if c is None or t["tokens_" + n] is None else t["tokens_" + n] + c
            out["%s_%s" % (arm, role)] = t
    out["hive_op_orders"] = sum(1 for r in rows if r["mode"] and r["mode"]["mode"] == "hive-op")
    out["safety_gate_all_pass"] = all(r["gate"]["pass"] for r in rows)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--tokenizer")
    ap.add_argument("--model", action="append", default=[], help="NAME=path.gguf (repeatable)")
    a = ap.parse_args()
    models = dict(m.split("=", 1) for m in a.model)
    res = measure(tokenizer=a.tokenizer, models=models)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(res["totals"], indent=1))


if __name__ == "__main__":
    main()
