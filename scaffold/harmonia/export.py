"""HV4-11 Graceful Exit: export everything to formats that open with no HexGenieOS installed.

Output: `harmonia_export.sqlite` (stock sqlite3), `notes/*.md` (plain UTF-8), optional
`hive_memory_export.sqlite`, and `manifest.json` with SHA-256 of every exported file.
`--all` (B17) additionally exports v4 episodes/trust/ledger, Stage 6 profiles/covers/planning,
allow-listed config YAML and skills as plain sqlite/JSON/YAML/MD. Private keys, `.env` and
`litellm.config.yaml` are never exported. This is a T2 action: it needs explicit confirmation
plus a read-back phrase.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

from .schema import local_now_iso

HANDSFREE_LEVEL = "H0"  # Typed/button confirmation only
EXPORT_SCHEMA = "hexgenie.export.all.v2"
CONFIG_ALLOWLIST = ("tools.yaml", "apps.yaml", "preferences.yaml")  # never litellm.config.yaml / .env
SKILL_FILES = ("SKILL.md", "hive.capability.yaml")
_KEY_SUFFIXES = (".key", ".pem", ".keymat")
_KEY_DIRS = ("v4_keys",)
_KEY_NAMES = (".env", "litellm.config.yaml")
_PRIVATE_KEY_RE = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")


def _copy_tables(src: Any, dest_path: Path, *, skip_tombstoned: bool = False) -> None:
    dest_path.unlink(missing_ok=True)
    dst = sqlite3.connect(str(dest_path))
    try:
        tables = src.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY rowid"
        ).fetchall()
        for name, ddl in ((t[0], t[1]) for t in tables):
            if ddl is None or "VIRTUAL TABLE" in ddl.upper():
                continue  # FTS/vec shadow state is rebuildable; plain tables only
            dst.execute(ddl)
            cols = [r[1] for r in src.execute(f'PRAGMA table_info("{name}")').fetchall()]
            where = " WHERE COALESCE(tombstone, 0) = 0" if skip_tombstoned and "tombstone" in cols else ""
            rows = src.execute(f'SELECT * FROM "{name}"{where}').fetchall()
            if rows:
                marks = ",".join("?" * len(cols))
                dst.executemany(f'INSERT INTO "{name}" VALUES ({marks})', [tuple(r) for r in rows])
        dst.commit()
    finally:
        dst.close()


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _is_secret_path(p: Path) -> bool:
    """True for private-key / secret files that must never be exported."""
    parts = {x.lower() for x in p.parts}
    name = p.name.lower()
    return name.endswith(_KEY_SUFFIXES) or name in _KEY_NAMES or any(d in parts for d in _KEY_DIRS)


def _has_key_marker(p: Path) -> bool:
    return _PRIVATE_KEY_RE.search(p.read_bytes()) is not None


def _copy_sqlite_file(src: Path, dest_path: Path) -> None:
    conn = sqlite3.connect(f"{src.resolve().as_uri()}?mode=ro", uri=True)
    try:
        _copy_tables(conn, dest_path)
    finally:
        conn.close()


def _export_decrypted_profiles_db(
    profiles_dir: Path,
    dest_path: Path,
    *,
    passphrase: str | None = None,
) -> None:
    """Copy profiles.sqlite to dest_path with memories/tasks decrypted for standalone reading."""
    _copy_sqlite_file(profiles_dir / "profiles.sqlite", dest_path)
    dst = sqlite3.connect(str(dest_path))
    try:
        tables = {
            r[0]
            for r in dst.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        has_mem = "memories" in tables
        has_tasks = "tasks" in tables
        if not has_mem and not has_tasks:
            return
        mem_rows = dst.execute("SELECT rowid, profile_id, text FROM memories").fetchall() if has_mem else []
        task_rows = dst.execute("SELECT rowid, profile_id, title FROM tasks").fetchall() if has_tasks else []
        needs_decrypt = any(
            isinstance(val, str) and val.startswith("enc:v1:")
            for _, _, val in (*mem_rows, *task_rows)
        )
        if not needs_decrypt:
            return
        from scaffold.stage6.profiles import ProfileManager

        pm = ProfileManager(profiles_dir, passphrase=passphrase)
        try:
            with dst:
                for rowid, pid, raw_text in mem_rows:
                    dst.execute(
                        "UPDATE memories SET text=? WHERE rowid=?",
                        (pm._decrypt_memory(pid, raw_text), rowid),
                    )
                for rowid, pid, raw_title in task_rows:
                    dst.execute(
                        "UPDATE tasks SET title=? WHERE rowid=?",
                        (pm._decrypt_task(pid, raw_title), rowid),
                    )
        finally:
            pm.close()
    finally:
        dst.close()


def graceful_exit_export(
    dest_dir: str | Path,
    *,
    membrane: Any,
    confirm_t2: bool = False,
    readback_phrase: str = "",
    hive_store: Any = None,
    v4_episodes_db: Path | None = None,
    v4_trust_db: Path | None = None,
    v4_ledger_db: Path | None = None,
    stage6_profiles_dir: Path | None = None,
    stage6_covers_dir: Path | None = None,
    stage6_planning_dir: Path | None = None,
    config_dir: Path | None = None,
    skills_dir: Path | None = None,
    profiles_passphrase: str | None = None,
) -> dict[str, Any]:
    if not confirm_t2 or not readback_phrase.strip():
        raise PermissionError("HV4-11: Graceful Exit is a T2 action; confirm_t2 and a read-back phrase are required")
    dest = Path(dest_dir)
    (dest / "notes").mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    excluded: list[str] = []

    def add_sqlite(src: Path | None, name: str) -> None:
        if src is None or not Path(src).is_file():
            return
        if _is_secret_path(Path(src)):
            excluded.append(Path(src).name)
            return
        out = dest / name
        _copy_sqlite_file(Path(src), out)
        files.append(out)

    def add_plain(src: Path, rel: str) -> None:
        if _is_secret_path(src) or _has_key_marker(src):
            excluded.append(src.name)
            return
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(src.read_bytes())
        files.append(out)

    harmonia_db = dest / "harmonia_export.sqlite"
    _copy_tables(membrane.conn, harmonia_db)
    files.append(harmonia_db)

    for name, text in membrane.export_notes().items():
        note = dest / "notes" / name
        note.write_text(text, encoding="utf-8")
        files.append(note)

    if hive_store is not None:
        hive_db = dest / "hive_memory_export.sqlite"
        if hasattr(hive_store, "export_plaintext_db"):
            hive_store.export_plaintext_db(hive_db)
        elif hasattr(hive_store, "conn"):
            _copy_tables(hive_store.conn, hive_db, skip_tombstoned=True)
        else:
            raise TypeError("HV4-11: hive_store needs export_plaintext_db(path) or a .conn")
        files.append(hive_db)

    add_sqlite(v4_episodes_db, "v4_episodes_export.sqlite")
    add_sqlite(v4_trust_db, "v4_trust_export.sqlite")
    add_sqlite(v4_ledger_db, "v4_ledger_export.sqlite")
    if stage6_profiles_dir is not None:
        pdir = Path(stage6_profiles_dir)
        psrc = pdir / "profiles.sqlite"
        if psrc.is_file():
            out = dest / "stage6_profiles_export.sqlite"
            _export_decrypted_profiles_db(pdir, out, passphrase=profiles_passphrase)
            files.append(out)
    if stage6_planning_dir is not None:
        add_sqlite(Path(stage6_planning_dir) / "projects.sqlite", "stage6_projects_export.sqlite")
        if (Path(stage6_planning_dir) / "meal_plans.json").is_file():
            add_plain(Path(stage6_planning_dir) / "meal_plans.json", "stage6/meal_plans.json")
    if stage6_covers_dir is not None and (Path(stage6_covers_dir) / "covers.json").is_file():
        add_plain(Path(stage6_covers_dir) / "covers.json", "stage6/covers.json")
    if config_dir is not None:
        for name in CONFIG_ALLOWLIST:
            if (Path(config_dir) / name).is_file():
                add_plain(Path(config_dir) / name, f"config/{name}")
    if skills_dir is not None:
        root = Path(skills_dir)
        for src in sorted(root.rglob("*")):
            if src.is_file() and not src.is_symlink() and src.name in SKILL_FILES:
                add_plain(src, "skills/" + src.relative_to(root).as_posix())

    # Defence in depth: nothing carrying a private-key marker may remain in the export.
    for p in list(files):
        if _has_key_marker(p):
            p.unlink()
            files.remove(p)
            excluded.append(p.name)

    exported_ts = local_now_iso()
    manifest = dest / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema": EXPORT_SCHEMA,
                "exported_ts": exported_ts,
                "files": {p.relative_to(dest).as_posix(): _sha256(p) for p in files},
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    with membrane.conn:
        membrane.conn.execute(
            "INSERT INTO provenance_log (ts, proposal_id, action, why_plain, rule_id, signals_json, override, override_ts) "
            "VALUES (?, NULL, 'export:graceful_exit', ?, 'export.graceful_exit', ?, NULL, NULL)",
            (exported_ts, "You confirmed a full plain-text export of your data.", json.dumps([{"files": len(files)}])),
        )
    return {
        "ok": True,
        "dest": str(dest),
        "manifest": str(manifest),
        "files": [p.relative_to(dest).as_posix() for p in files],
        "excluded": sorted(set(excluded)),
        "exported_ts": exported_ts,
    }


def verify_export_roundtrip(export_dir: str | Path) -> dict[str, Any]:
    """Re-open an export with stock tools only; never raises, returns {ok, errors, ...}."""
    root = Path(export_dir)
    errors: list[str] = []
    checked = sqlite_checked = json_checked = 0
    mpath = root / "manifest.json"
    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        entries = manifest["files"]
        if not isinstance(entries, dict):
            raise TypeError("manifest files must be an object")
    except (OSError, ValueError, KeyError, TypeError) as e:
        return {"ok": False, "errors": [f"manifest unreadable: {e}"], "checked": 0, "sqlite": 0, "json": 0}
    if manifest.get("schema") != EXPORT_SCHEMA:
        errors.append(f"manifest schema is {manifest.get('schema')!r}, expected {EXPORT_SCHEMA!r}")
    for rel, digest in entries.items():
        target = (root / rel).resolve()
        if root.resolve() not in target.parents or not target.is_file():
            errors.append(f"missing or out-of-tree file: {rel}")
            continue
        checked += 1
        if _sha256(target) != digest:
            errors.append(f"sha256 mismatch: {rel}")
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if _is_secret_path(p.relative_to(root)) or _has_key_marker(p):
            errors.append(f"private key material present: {rel}")
        if p.suffix == ".sqlite":
            try:
                conn = sqlite3.connect(f"{p.resolve().as_uri()}?mode=ro", uri=True)
                try:
                    res = conn.execute("PRAGMA integrity_check").fetchall()
                finally:
                    conn.close()
                if res != [("ok",)]:
                    errors.append(f"sqlite integrity_check failed: {rel}")
                sqlite_checked += 1
            except sqlite3.Error as e:
                errors.append(f"sqlite unreadable: {rel}: {e}")
        elif p.suffix == ".json":
            try:
                json.loads(p.read_text(encoding="utf-8"))
                json_checked += 1
            except (OSError, ValueError) as e:
                errors.append(f"json unparsable: {rel}: {e}")
    return {"ok": not errors, "errors": errors, "checked": checked, "sqlite": sqlite_checked, "json": json_checked}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m scaffold.harmonia.export", description="HV4-11 / B17 graceful exit export")
    ap.add_argument("--all", action="store_true", help="include v4, Stage 6, config and skills")
    ap.add_argument("--state-dir", required=True)
    ap.add_argument("--dest", required=True)
    ap.add_argument("--confirm-t2", action="store_true")
    ap.add_argument("--readback", default="")
    ap.add_argument("--verify", action="store_true", help="round-trip verify the export afterwards")
    ap.add_argument("--passphrase-env", default="", help="name of env var holding the Membrane passphrase")
    ap.add_argument("--recovery-code-env", default="", help="name of env var holding the Membrane/HIVE recovery code")
    a = ap.parse_args(argv)
    if not a.confirm_t2 or not a.readback.strip():
        print("refused: T2 action needs --confirm-t2 and --readback \"<phrase>\"")
        return 2
    from .membrane import Membrane  # lazy: keeps `import export` light

    sd = Path(a.state_dir)
    if not (sd / "harmonia.sqlite").is_file():
        print(f"refused: {sd / 'harmonia.sqlite'} not found")
        return 2
    kw: dict[str, Any] = {}
    if a.all:
        ep_db = sd / "v4" / "episodes.sqlite" if (sd / "v4" / "episodes.sqlite").is_file() else sd / "v4_episodes.sqlite"
        tr_db = sd / "v4" / "trust.sqlite" if (sd / "v4" / "trust.sqlite").is_file() else sd / "v4_trust.sqlite"
        lg_db = sd / "v4" / "ledger.sqlite" if (sd / "v4" / "ledger.sqlite").is_file() else sd / "v4_usage_ledger.sqlite"
        s6_prof = sd / "stage6" if (sd / "stage6" / "profiles.sqlite").is_file() else sd / "stage6_profiles"
        s6_cov = sd / "stage6" if (sd / "stage6" / "covers.json").is_file() else sd / "stage6_covers"
        s6_plan = sd / "stage6" if ((sd / "stage6" / "projects.sqlite").is_file() or (sd / "stage6" / "meal_plans.json").is_file()) else sd / "stage6_planning"
        kw = dict(
            v4_episodes_db=ep_db, v4_trust_db=tr_db,
            v4_ledger_db=lg_db, stage6_profiles_dir=s6_prof,
            stage6_covers_dir=s6_cov, stage6_planning_dir=s6_plan,
            config_dir=sd / "config", skills_dir=sd / "skills",
        )
    passphrase = os.environ.get(a.passphrase_env) if a.passphrase_env else None
    recovery_code = os.environ.get(a.recovery_code_env) if a.recovery_code_env else None
    mem = Membrane(sd / "harmonia.sqlite", sd / "notes", passphrase=passphrase, recovery_code=recovery_code)
    hive_store = None
    hive_conn = None
    hive_ts = None
    if a.all and (sd / "hive_memory.sqlite").is_file():
        hive_conn = sqlite3.connect(f"{(sd / 'hive_memory.sqlite').resolve().as_uri()}?mode=ro", uri=True)
        hive_store = type("_Hive", (), {"conn": hive_conn})()
    elif a.all and (sd / "hive.sqlite3").is_file():
        from scaffold.coordinator.task_store import TaskStore
        hive_ts = TaskStore(sd, passphrase=passphrase, recovery_code=recovery_code)
        hive_store = hive_ts.store
    try:
        res = graceful_exit_export(
            a.dest, membrane=mem, confirm_t2=True, readback_phrase=a.readback, hive_store=hive_store,
            profiles_passphrase=passphrase, **kw
        )
    finally:
        mem.close()
        if hive_conn is not None:
            hive_conn.close()
        if hive_ts is not None:
            hive_ts.close()
    print(json.dumps({"ok": True, "files": res["files"], "excluded": res["excluded"]}))
    if a.verify:
        v = verify_export_roundtrip(a.dest)
        print(json.dumps(v))
        return 0 if v["ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
