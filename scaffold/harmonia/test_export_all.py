"""B17 / 3.5: `hive export --all` round-trip, tamper detection, key exclusion, T2 refusal."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.harmonia import schema  # noqa: E402
from scaffold.harmonia.export import EXPORT_SCHEMA, graceful_exit_export, main, verify_export_roundtrip  # noqa: E402
from scaffold.harmonia.membrane import Membrane  # noqa: E402

PRIV = "-----BEGIN " + "PRIVATE KEY-----\nAAAA\n-----END " + "PRIVATE KEY-----\n"


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch):
    monkeypatch.setattr(schema, "KDF_ITERATIONS", 1000)


def _db(path: Path, ddl: str, rows: list[tuple]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(path))
    c.execute(ddl)
    c.executemany(f"INSERT INTO t VALUES ({','.join('?' * len(rows[0]))})", rows)
    c.commit()
    c.close()
    return path


def build_state(sd: Path) -> Path:
    """Fake state dir in the layout the CLI expects."""
    sd.mkdir(parents=True, exist_ok=True)
    mem = Membrane(sd / "harmonia.sqlite", sd / "notes")
    mem.start_intent("Plan the week")
    mem.close()
    _db(sd / "hive_memory.sqlite", "CREATE TABLE t(id INTEGER, note TEXT, tombstone INTEGER)", [(1, "keep", 0), (2, "gone", 1)])
    _db(sd / "v4" / "episodes.sqlite", "CREATE TABLE t(id INTEGER, summary TEXT)", [(1, "ep one")])
    _db(sd / "v4" / "trust.sqlite", "CREATE TABLE t(id INTEGER, level TEXT)", [(1, "L1")])
    _db(sd / "v4" / "ledger.sqlite", "CREATE TABLE t(id INTEGER, entry TEXT)", [(1, "debit")])
    _db(sd / "stage6" / "profiles.sqlite", "CREATE TABLE t(id TEXT, name TEXT)", [("p1", "Ian")])
    _db(sd / "stage6" / "projects.sqlite", "CREATE TABLE t(id TEXT, title TEXT)", [("j1", "Ship")])
    (sd / "stage6" / "covers.json").write_text(json.dumps({"p1": "warm-paper"}), encoding="utf-8")
    (sd / "stage6" / "meal_plans.json").write_text(json.dumps({"w1": {"days": 7}}), encoding="utf-8")
    cfg = sd / "config"
    cfg.mkdir()
    for n in ("tools.yaml", "apps.yaml", "preferences.yaml"):
        (cfg / n).write_text("a: 1\n", encoding="utf-8")
    (cfg / "litellm.config.yaml").write_text("master_key: sk-secret\n", encoding="utf-8")
    (cfg / ".env").write_text("TOKEN=abc\n", encoding="utf-8")
    sk = sd / "skills" / "demo"
    sk.mkdir(parents=True)
    (sk / "SKILL.md").write_text("# demo\n", encoding="utf-8")
    (sk / "hive.capability.yaml").write_text("id: demo\n", encoding="utf-8")
    (sk / "notes.txt").write_text("not a skill file\n", encoding="utf-8")
    keys = sd / "v4_keys"
    keys.mkdir()
    (keys / "store_ed25519.key").write_text(PRIV, encoding="utf-8")
    (sd / "skills" / "leak.pem").write_text(PRIV, encoding="utf-8")
    (sd / "skills" / "demo" / "SKILL.md").write_text("# demo\n", encoding="utf-8")
    return sd


def run_all(sd: Path, dest: Path, **extra):
    mem = Membrane(sd / "harmonia.sqlite", sd / "notes")
    hive = sqlite3.connect(str(sd / "hive_memory.sqlite"))
    try:
        return graceful_exit_export(
            dest, membrane=mem, confirm_t2=True, readback_phrase="export everything",
            hive_store=type("H", (), {"conn": hive})(),
            v4_episodes_db=sd / "v4" / "episodes.sqlite", v4_trust_db=sd / "v4" / "trust.sqlite",
            v4_ledger_db=sd / "v4" / "ledger.sqlite", stage6_profiles_dir=sd / "stage6",
            stage6_covers_dir=sd / "stage6", stage6_planning_dir=sd / "stage6",
            config_dir=sd / "config", skills_dir=sd / "skills", **extra,
        )
    finally:
        hive.close()
        mem.close()


def test_full_roundtrip(tmp_path):
    sd = build_state(tmp_path / "state")
    dest = tmp_path / "out"
    res = run_all(sd, dest)
    assert res["ok"]
    want = {
        "harmonia_export.sqlite", "hive_memory_export.sqlite", "v4_episodes_export.sqlite",
        "v4_trust_export.sqlite", "v4_ledger_export.sqlite", "stage6_profiles_export.sqlite",
        "stage6_projects_export.sqlite", "stage6/covers.json", "stage6/meal_plans.json",
        "config/tools.yaml", "config/apps.yaml", "config/preferences.yaml",
        "skills/demo/SKILL.md", "skills/demo/hive.capability.yaml",
    }
    assert want <= set(res["files"])
    assert any(f.startswith("notes/") and f.endswith(".md") for f in res["files"])
    manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == EXPORT_SCHEMA == "hexgenie.export.all.v2"
    assert set(manifest["files"]) == set(res["files"])
    # stock sqlite3 reads the data; tombstoned HIVE rows are dropped
    c = sqlite3.connect(str(dest / "v4_ledger_export.sqlite"))
    assert c.execute("SELECT entry FROM t").fetchone()[0] == "debit"
    c.close()
    c = sqlite3.connect(str(dest / "hive_memory_export.sqlite"))
    assert [r[0] for r in c.execute("SELECT note FROM t")] == ["keep"]
    c.close()
    v = verify_export_roundtrip(dest)
    assert v["ok"], v["errors"]
    assert v["sqlite"] == 7 and v["json"] == 3 and v["checked"] == len(want) + len([f for f in res["files"] if f.startswith("notes/")])


def test_secrets_never_exported(tmp_path):
    sd = build_state(tmp_path / "state")
    dest = tmp_path / "out"
    res = run_all(sd, dest)
    assert not any(f.endswith((".key", ".pem")) or "v4_keys" in f for f in res["files"])
    assert not (dest / "config" / "litellm.config.yaml").exists() and not (dest / "config" / ".env").exists()
    assert not list(dest.rglob("*.key")) and not list(dest.rglob("*.pem"))
    for p in dest.rglob("*"):
        if p.is_file():
            assert b"PRIVATE KEY-----" not in p.read_bytes(), p
    # keys passed directly as a "db" or carrying a marker inside an allow-listed file are refused too
    (sd / "config" / "tools.yaml").write_text(PRIV, encoding="utf-8")
    res2 = run_all(sd, tmp_path / "out2", )
    assert "config/tools.yaml" not in res2["files"] and "tools.yaml" in res2["excluded"]
    assert verify_export_roundtrip(tmp_path / "out2")["ok"]


def test_verify_detects_tamper_missing_and_key(tmp_path):
    sd = build_state(tmp_path / "state")
    dest = tmp_path / "out"
    run_all(sd, dest)
    assert verify_export_roundtrip(dest)["ok"]

    (dest / "stage6" / "covers.json").write_text(json.dumps({"p1": "evil"}), encoding="utf-8")
    v = verify_export_roundtrip(dest)
    assert not v["ok"] and any("sha256 mismatch: stage6/covers.json" in e for e in v["errors"])

    dest2 = tmp_path / "out2"
    run_all(sd, dest2)
    (dest2 / "config" / "apps.yaml").unlink()
    v = verify_export_roundtrip(dest2)
    assert not v["ok"] and any("missing" in e and "apps.yaml" in e for e in v["errors"])

    dest3 = tmp_path / "out3"
    run_all(sd, dest3)
    (dest3 / "stray.pem").write_text(PRIV, encoding="utf-8")
    v = verify_export_roundtrip(dest3)
    assert not v["ok"] and any("private key" in e for e in v["errors"])

    dest4 = tmp_path / "out4"
    run_all(sd, dest4)
    (dest4 / "v4_trust_export.sqlite").write_bytes(b"not a database" * 100)
    v = verify_export_roundtrip(dest4)
    assert not v["ok"]

    assert not verify_export_roundtrip(tmp_path / "nowhere")["ok"]


def test_t2_refusal_without_confirmation(tmp_path):
    sd = build_state(tmp_path / "state")
    mem = Membrane(sd / "harmonia.sqlite", sd / "notes")
    try:
        with pytest.raises(PermissionError):
            graceful_exit_export(tmp_path / "o1", membrane=mem, confirm_t2=False, readback_phrase="yes",
                                 v4_ledger_db=sd / "v4" / "ledger.sqlite")
        with pytest.raises(PermissionError):
            graceful_exit_export(tmp_path / "o2", membrane=mem, confirm_t2=True, readback_phrase=" ")
    finally:
        mem.close()
    assert not (tmp_path / "o1").exists() and not (tmp_path / "o2").exists()


def test_backward_compatible_without_extras(tmp_path):
    sd = build_state(tmp_path / "state")
    mem = Membrane(sd / "harmonia.sqlite", sd / "notes")
    try:
        res = graceful_exit_export(tmp_path / "o", membrane=mem, confirm_t2=True, readback_phrase="go")
    finally:
        mem.close()
    assert "harmonia_export.sqlite" in res["files"] and not any(f.startswith(("v4_", "stage6", "config", "skills")) for f in res["files"])
    assert verify_export_roundtrip(tmp_path / "o")["ok"]


def test_cli_all_verify_and_refusal(tmp_path, capsys):
    sd = build_state(tmp_path / "state")
    dest = tmp_path / "cli_out"
    base = ["--all", "--state-dir", str(sd), "--dest", str(dest)]
    assert main(base + ["--verify"]) == 2  # no --confirm-t2 / readback
    assert not dest.exists()
    assert main(base + ["--confirm-t2", "--readback", "export everything", "--verify"]) == 0
    out = capsys.readouterr().out
    assert '"ok": true' in out and "v4_ledger_export.sqlite" in out
    assert verify_export_roundtrip(dest)["ok"]
    assert not list(dest.rglob("*.key")) and not list(dest.rglob("*.pem"))
    # tampered export makes a later --verify-style check fail
    (dest / "stage6" / "meal_plans.json").write_text("{}", encoding="utf-8")
    assert not verify_export_roundtrip(dest)["ok"]


def test_cli_all_exports_coordinator_hive_sqlite3_with_recovery_code(tmp_path, monkeypatch):
    from scaffold.coordinator.task_store import TaskStore

    sd = tmp_path / "coord_state"
    sd.mkdir()
    mem = Membrane(sd / "harmonia.sqlite", sd / "notes", passphrase="pw1")
    mem.close()
    ts = TaskStore(sd, passphrase="pw1")
    rc = ts.store.recovery_code
    ts.close()
    monkeypatch.setenv("HG_TEST_PW", "pw1")
    monkeypatch.setenv("HG_TEST_RC", rc or "")
    dest = tmp_path / "coord_export"
    code = main([
        "--all", "--state-dir", str(sd), "--dest", str(dest),
        "--confirm-t2", "--readback", "export all", "--verify",
        "--passphrase-env", "HG_TEST_PW", "--recovery-code-env", "HG_TEST_RC",
    ])
    assert code == 0
    assert (dest / "hive_memory_export.sqlite").is_file()
    assert verify_export_roundtrip(dest)["ok"]


def test_export_decrypts_profile_memories_and_tasks_and_excludes_keymat(tmp_path):
    import sqlite3
    from scaffold.stage6.profiles import ProfileManager

    sd = build_state(tmp_path / "state")
    pdir = sd / "stage6"
    (pdir / "profiles.sqlite").unlink(missing_ok=True)
    pm = ProfileManager(pdir, passphrase="export-profile-pass")
    pid = pm.create_profile("Ian", "adult")
    pm.add_memory(pid, "MY-PRIVATE-MEMORY")
    pm.add_task(pid, "MY-PRIVATE-TASK")
    pm.close()
    # Confirm encrypted on disk and no keymat written.
    assert not (pdir / "profiles.keymat").exists()
    raw_bytes = (pdir / "profiles.sqlite").read_bytes()
    assert b"MY-PRIVATE-MEMORY" not in raw_bytes and b"MY-PRIVATE-TASK" not in raw_bytes

    dest = tmp_path / "dec_out"
    res = run_all(sd, dest, profiles_passphrase="export-profile-pass")
    assert res["ok"] is True
    assert not any(f.endswith(".keymat") for f in res["files"])
    c = sqlite3.connect(str(dest / "stage6_profiles_export.sqlite"))
    try:
        assert [r[0] for r in c.execute("SELECT text FROM memories")] == ["MY-PRIVATE-MEMORY"]
        assert [r[0] for r in c.execute("SELECT title FROM tasks")] == ["MY-PRIVATE-TASK"]
    finally:
        c.close()
    assert verify_export_roundtrip(dest)["ok"]
