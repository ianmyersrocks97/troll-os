"""HIVE ships as a library. Every repository file its code names is either packed with it or listed here with the reason not.

The scan reads names written in the code. A name that comes out of another file, or a file found beside another one, it cannot
see. Known: configs/capability_revocations.json (beside admission_signers). If goals ever ship, that file must ship too, because
HIVE takes a missing one for "nothing was revoked"."""
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import payload_packager as pp  # noqa: E402

pytestmark = pytest.mark.skipif(not pp.HIVE_SRC.is_dir(), reason="the hive-ai repository is not on this PC")
BASE = "usr/lib/hexgenie/hive-ai/"
FOLDERS = "configs build schemas capabilities scripts integrations evaluator docs".split()
GOALS = "goals and discovery: they run in Docker with images made for Ian's Windows PC, and Troll OS has no Docker"
MODELS = "names the models, files and addresses of Ian's Windows PC; Troll OS has its own model service"
LIVE = "live accounting of the Windows HIVE"
LEFT_OUT = {
    "configs/m0_campaign_policy.json": GOALS, "configs/m1_campaign_policy.json": GOALS, "configs/m2_campaign_policy.json": GOALS,
    "configs/m2_prompts": GOALS, "configs/operator_policy.json": GOALS, "configs/campaign_limits.json": GOALS,
    "configs/qualification_pins.json": GOALS, "configs/admission_signers": GOALS,
    "configs/acquisition_policy.json": GOALS, "configs/experiment_sources.allowlist.json": GOALS,
    "schemas": GOALS, "capabilities": GOALS, "docs": GOALS, "build": "proof and approvals from Ian's Windows PC, for " + GOALS,
    "integrations": "two optional add-ons that stay off",
    "configs/model_dispatch.json": MODELS, "configs/runtime_profile.json": MODELS, "configs/local_profile.json": MODELS,
    "configs/golden_cases.json": MODELS, "configs/pantheon-model-catalog.json": MODELS,
    "configs/resource_amendment.json": LIVE, "configs/project_circuit.json": LIVE, "configs/frozen_roots.json": LIVE,
    "configs/roles.yaml": "the rules for HIVE's own workers; nothing in Troll OS starts one",
    "configs/pantheon-capabilities.yaml": "read only when a Pantheon run starts; nothing in Troll OS starts one",
    "configs/pantheon-example": "an example for the Windows command line", "configs/pantheon-fixtures": "test data",
    "scripts": "programs for HIVE's own repository",
}


@pytest.fixture(scope="module")
def shipped(tmp_path_factory):
    root = tmp_path_factory.mktemp("hive")
    files = {path: blob for path, blob in pp.hive_files()}
    for path, blob in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(blob)
    return root / BASE, {p.removeprefix(BASE) for p in files}


def named(source):
    """Repository paths in the code: 'configs/x.json', ROOT / 'configs' / 'x.json' and config_path('x.json')."""
    tree = ast.parse(source)
    prose = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
    text = lambda n: n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else None  # noqa: E731
    for n in ast.walk(tree):
        parts = []
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
            while isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
                parts.insert(0, text(n.right))
                n = n.left
        elif isinstance(n, ast.Call) and "config_path" in (getattr(n.func, "id", ""), getattr(n.func, "attr", "")):
            parts = ["configs", *map(text, n.args)]
        elif text(n) and "/" in n.value and id(n) not in prose:
            parts = [n.value]
        if None in parts:   # a name made while running: what comes before it still counts
            parts = parts[:parts.index(None)]
        path = "/".join(parts).rstrip("/")
        if re.fullmatch(r"(%s)(/[\w.\-/]+)?" % "|".join(FOLDERS), path) and path != "configs":
            yield path


def test_the_scan_sees_every_way_to_name_a_file():
    assert set(named('"""docs/a.md"""\nA = ROOT / "configs" / "a.json"\nB = ROOT / "configs/b.json"\nC = config_path("c", x + ".json")\n'
                     'D = ROOT / "schemas"\nE = P / "scripts" / name\nF = "D:/configs/f.json"')) == {
        "configs/a.json", "configs/b.json", "configs/c", "schemas", "scripts"}


def test_every_file_hive_names_is_packed_or_left_out_for_a_reason(shipped):
    root, files = shipped
    found = {path: py.name for py in sorted((root / "src/hive").rglob("*.py")) for path in named(py.read_text("utf-8-sig"))}
    assert len(found) > 40
    inside = lambda path, group: any(path == g or path.startswith(g + "/") for g in group)  # noqa: E731
    packed = lambda path: path in files or any(f.startswith(path + "/") for f in files)  # noqa: E731
    assert not {p: by for p, by in found.items() if not packed(p) and not inside(p, LEFT_OUT)}
    assert not [p for p in pp.HIVE_FILES if inside(p, LEFT_OUT)]
    assert not [g for g in LEFT_OUT if not any(inside(p, [g]) for p in found)], "nothing names these any more"


def test_every_packed_hive_module_loads(shipped):
    """Half of them did not: they look for a settings file as soon as they are imported."""
    root, _ = shipped
    code = ("import importlib, json, pathlib, sys\nbad = {}\nsrc = pathlib.Path(sys.argv[1])\n"
            "for p in sorted((src / 'hive').rglob('*.py')):\n"
            "    m = '.'.join(p.relative_to(src).with_suffix('').parts)\n"
            "    if p.stem != '__main__':\n"
            "        try: importlib.import_module(m)\n"
            "        except Exception as e: bad[m] = f'{type(e).__name__}: {e}'\n"
            "print(json.dumps(bad))")
    out = subprocess.run([sys.executable, "-B", "-c", code, str(root / "src")], capture_output=True, text=True, check=True,
                         cwd=root, env=dict(os.environ, PYTHONPATH=str(root / "src"))).stdout
    bad = json.loads(out.splitlines()[-1])
    assert set(bad) <= {"hive.blender_scene"}, bad   # that one runs inside Blender


def test_the_idle_jobs_ship_switched_off_and_nothing_names_the_windows_pc(shipped):
    root, _ = shipped
    assert json.loads((root / "configs/idle_jobs.json").read_text("utf-8"))["enabled"] is False
    for path in pp.HIVE_FILES:
        text = (root / path).read_text("utf-8")
        assert not re.search(r"(?i)\b[cd]:[/\\]|ianmy", text), path
