"""HV4-11 Graceful Exit: export everything to formats that open with no HexGenieOS installed.

Output: `harmonia_export.sqlite` (stock sqlite3), `notes/*.md` (plain UTF-8), optional
`hive_memory_export.sqlite`, and `manifest.json` with SHA-256 of every exported file.
This is a T2 action: it needs explicit confirmation plus a read-back phrase.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from .schema import local_now_iso

HANDSFREE_LEVEL = "H0"  # Typed/button confirmation only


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


def graceful_exit_export(
    dest_dir: str | Path,
    *,
    membrane: Any,
    confirm_t2: bool = False,
    readback_phrase: str = "",
    hive_store: Any = None,
) -> dict[str, Any]:
    if not confirm_t2 or not readback_phrase.strip():
        raise PermissionError("HV4-11: Graceful Exit is a T2 action; confirm_t2 and a read-back phrase are required")
    dest = Path(dest_dir)
    (dest / "notes").mkdir(parents=True, exist_ok=True)
    files: list[Path] = []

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

    exported_ts = local_now_iso()
    manifest = dest / "manifest.json"
    manifest.write_text(
        json.dumps(
            {"exported_ts": exported_ts, "files": {p.relative_to(dest).as_posix(): _sha256(p) for p in files}},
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
        "exported_ts": exported_ts,
    }
