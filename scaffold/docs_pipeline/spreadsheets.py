"""Local pandas + DuckDB tabular analytics engine with read-only SQL confinement.

Charter enforcement:
- 3A (On-device state): Local in-memory DuckDB + pandas; zero external I/O.
- 3B (Graceful degradation): 100% offline.
- 5.1 (Data classes): Tabular user files are class P1 and remain local.
- 10.2 (Registry metadata): Declares data_class_max, emits_provenance,
  handsfree_level, interruption_class, and risk_tier.
- M2 (Local data stays home): External access disabled on DuckDB connection.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import re
from typing import Any

import duckdb
import pandas as pd

from scaffold.docs_pipeline.ingest import (
    ANYDOC_BIN,
    DATA_CLASS_MAX,
    _run_anydoc,
    sha256_bytes,
    validate_path,
)

HANDSFREE_LEVEL = "H0"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "docs_pipeline.spreadsheets",
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "batch",
    "risk_tier": 0,
}

SUPPORTED_TABULAR_EXTS = frozenset({".csv", ".tsv", ".xlsx", ".xls", ".ods"})

# Forbidden SQL statements / mutating or external-access keywords (case-insensitive)
_FORBIDDEN_SQL_KEYWORDS = frozenset({
    "COPY", "ATTACH", "DETACH", "INSTALL", "LOAD", "CREATE", "DROP",
    "INSERT", "UPDATE", "DELETE", "ALTER", "TRUNCATE", "REPLACE", "MERGE",
    "CALL", "PRAGMA", "SET", "RESET", "EXPORT", "IMPORT", "EXECUTE",
    "PREPARE", "GRANT", "REVOKE", "VACUUM", "CHECKPOINT", "BEGIN",
    "COMMIT", "ROLLBACK", "FORCE", "USE",
})

# DuckDB table functions that read external files, URLs, or secrets
_FORBIDDEN_SQL_FUNCTIONS = frozenset({
    "read_csv", "read_csv_auto", "read_parquet", "read_json", "read_json_auto",
    "read_ndjson", "read_text", "read_blob", "read_xlsx", "glob",
    "sqlite_scan", "sqlite_attach", "postgres_scan", "mysql_scan",
    "duckdb_secrets", "http_get", "http_post", "parquet_scan", "iceberg_scan",
})

_TABLE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SEP_ROW_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def _strip_sql_string_literals(sql: str) -> str:
    """Replace single-quoted string literals with empty quotes for safe token scanning."""
    out: list[str] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append("''")
            i += 1
            while i < n:
                if sql[i] == "'":
                    if i + 1 < n and sql[i + 1] == "'":
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def validate_readonly_sql(sql_select: str) -> str:
    """Validate that sql_select is a single read-only SELECT or WITH query.

    Refuses:
    - Multi-statement ';' injection
    - SQL comments (-- or /* */) that could obfuscate statements
    - Any DDL/DML/external-access keyword (COPY, ATTACH, INSTALL, LOAD, CREATE,
      DROP, INSERT, UPDATE, DELETE, PRAGMA, SET, etc.)
    - External file/network DuckDB table functions (read_csv, read_parquet, glob, etc.)
    """
    if not isinstance(sql_select, str) or not sql_select.strip():
        raise ValueError("SQL query must be a non-empty string")
    if "\x00" in sql_select:
        raise ValueError("NUL byte in SQL query")

    stripped = sql_select.strip()
    unquoted = _strip_sql_string_literals(stripped)

    if "--" in unquoted or "/*" in unquoted or "*/" in unquoted:
        raise ValueError("SQL comments are not permitted in read-only queries")

    # Refuse any semicolon injection (allow at most one trailing semicolon with nothing after)
    body_unquoted = unquoted[:-1] if unquoted.endswith(";") else unquoted
    if ";" in body_unquoted:
        raise ValueError("multi-statement SQL injection refused")

    clean_sql = stripped[:-1].strip() if stripped.endswith(";") else stripped
    if not clean_sql:
        raise ValueError("empty SQL query")

    if not re.match(r"^(SELECT|WITH)\b", body_unquoted.lstrip(), re.IGNORECASE):
        raise ValueError("only read-only SELECT or WITH queries are allowed")

    tokens = re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", body_unquoted)
    for tok in tokens:
        upper = tok.upper()
        if upper in _FORBIDDEN_SQL_KEYWORDS:
            raise ValueError(f"forbidden SQL keyword refused: {upper}")
        if tok.lower() in _FORBIDDEN_SQL_FUNCTIONS:
            raise ValueError(f"forbidden external-access SQL function refused: {tok}")

    return clean_sql


def _split_md_row(line: str) -> list[str]:
    """Split a Markdown pipe-table row respecting escaped pipes."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith(r"\|"):
        s = s[:-1]
    cells: list[str] = []
    buf: list[str] = []
    i = 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            buf.append("|")
            i += 2
        elif s[i] == "|":
            cells.append("".join(buf).strip())
            buf = []
            i += 1
        else:
            buf.append(s[i])
            i += 1
    cells.append("".join(buf).strip())
    return cells


def _parse_markdown_tables(markdown: str) -> list[tuple[str | None, pd.DataFrame]]:
    """Parse GitHub-Flavored Markdown tables emitted by anydoc into DataFrames."""
    lines = markdown.replace("\r\n", "\n").splitlines()
    tables: list[tuple[str | None, pd.DataFrame]] = []
    current_heading: str | None = None
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i].strip()
        if line.startswith("#"):
            current_heading = line.lstrip("#").strip() or current_heading
            i += 1
            continue

        if (
            "|" in line
            and i + 1 < n
            and _SEP_ROW_RE.match(lines[i + 1])
        ):
            headers = _split_md_row(lines[i])
            i += 2
            rows: list[list[str]] = []
            while i < n and "|" in lines[i] and lines[i].strip():
                row_cells = _split_md_row(lines[i])
                if len(row_cells) < len(headers):
                    row_cells.extend([""] * (len(headers) - len(row_cells)))
                elif len(row_cells) > len(headers):
                    row_cells = row_cells[: len(headers)]
                rows.append(row_cells)
                i += 1

            df = pd.DataFrame(rows, columns=headers)
            for col in df.columns:
                series = df[col]
                non_empty = series[series != ""]
                if len(non_empty) == 0:
                    continue
                try:
                    converted = pd.to_numeric(series.replace("", pd.NA))
                    df[col] = converted
                except (ValueError, TypeError):
                    pass
            tables.append((current_heading, df))
            continue

        i += 1

    return tables


def _json_safe(val: Any) -> Any:
    """Convert pandas / numpy scalars cleanly to JSON-serializable Python values."""
    if val is None:
        return None
    if isinstance(val, (bool, str, int)):
        return val
    if isinstance(val, float):
        return None if (math.isnan(val) or math.isinf(val)) else val
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(val, "item"):
        return _json_safe(val.item())
    return str(val)


def load_table(
    path: str | os.PathLike[str],
    *,
    workspace_root: str | os.PathLike[str] | None = None,
    sheet: int | str = 0,
    anydoc_bin: Path = ANYDOC_BIN,
    timeout: float = 30.0,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load a local .csv, .tsv, or .xlsx/.xls/.ods spreadsheet into a DataFrame."""
    resolved = validate_path(path, workspace_root=workspace_root)
    ext = resolved.suffix.lower()
    if ext not in SUPPORTED_TABULAR_EXTS:
        raise ValueError(f"unsupported spreadsheet extension: {ext or '(none)'}")

    file_sha = sha256_bytes(resolved.read_bytes())

    if ext == ".csv":
        df = pd.read_csv(resolved)
        extractor = "pandas-csv"
    elif ext == ".tsv":
        df = pd.read_csv(resolved, sep="\t")
        extractor = "pandas-tsv"
    else:
        rc, md, err = _run_anydoc(resolved, timeout=timeout, anydoc_bin=anydoc_bin)
        if rc != 0:
            raise RuntimeError(f"anydoc failed ({rc}) for {resolved.name}: {err.strip()}")
        tables = _parse_markdown_tables(md)
        if not tables:
            raise ValueError(f"no tabular data extracted from {resolved.name}")
        if isinstance(sheet, int):
            if sheet < 0 or sheet >= len(tables):
                raise IndexError(f"sheet index {sheet} out of range (found {len(tables)})")
            df = tables[sheet][1]
        else:
            match = next(
                (t_df for heading, t_df in tables if heading and heading.casefold() == sheet.casefold()),
                None,
            )
            if match is None:
                raise KeyError(f"sheet not found: {sheet}")
            df = match
        extractor = "anydoc-markdown-table"

    meta = {
        "source_file": resolved.name,
        "path": str(resolved),
        "sha256": file_sha,
        "format": ext,
        "extractor": extractor,
        "data_class": DATA_CLASS_MAX,
        "handsfree_level": HANDSFREE_LEVEL,
    }
    return df, meta


def profile_table(
    path: str | os.PathLike[str],
    *,
    workspace_root: str | os.PathLike[str] | None = None,
    sheet: int | str = 0,
    anydoc_bin: Path = ANYDOC_BIN,
) -> dict[str, Any]:
    """Return schema, row count, dtypes, null counts, and summary stats for a table."""
    df, meta = load_table(
        path, workspace_root=workspace_root, sheet=sheet, anydoc_bin=anydoc_bin
    )
    summary: dict[str, dict[str, Any]] = {}
    for col in df.columns:
        col_name = str(col)
        s = df[col]
        if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            summary[col_name] = {
                "kind": "numeric",
                "count": int(s.count()),
                "nulls": int(s.isna().sum()),
                "min": _json_safe(s.min()) if s.count() else None,
                "max": _json_safe(s.max()) if s.count() else None,
                "mean": _json_safe(float(s.mean())) if s.count() else None,
                "sum": _json_safe(float(s.sum())) if s.count() else None,
                "std": _json_safe(float(s.std())) if s.count() > 1 else None,
            }
        else:
            non_null = s.dropna()
            top_val = _json_safe(non_null.mode().iloc[0]) if len(non_null) else None
            summary[col_name] = {
                "kind": "categorical",
                "count": int(s.count()),
                "nulls": int(s.isna().sum()),
                "unique": int(non_null.nunique()),
                "top": top_val,
            }

    return {
        "schema": "docs-pipeline-table-profile-v1",
        **meta,
        "rows": int(len(df)),
        "columns": [str(c) for c in df.columns],
        "dtypes": {str(c): str(dt) for c, dt in df.dtypes.items()},
        "null_counts": {str(c): int(df[c].isna().sum()) for c in df.columns},
        "summary": summary,
    }


def query_table(
    path: str | os.PathLike[str],
    sql_select: str,
    *,
    table_name: str = "data",
    workspace_root: str | os.PathLike[str] | None = None,
    sheet: int | str = 0,
    max_rows: int = 10000,
    anydoc_bin: Path = ANYDOC_BIN,
) -> dict[str, Any]:
    """Run a validated read-only SELECT/WITH query over a local table in DuckDB (:memory:)."""
    if not _TABLE_NAME_RE.fullmatch(table_name):
        raise ValueError(f"invalid table_name identifier: {table_name}")
    clean_sql = validate_readonly_sql(sql_select)
    df, meta = load_table(
        path, workspace_root=workspace_root, sheet=sheet, anydoc_bin=anydoc_bin
    )

    con = duckdb.connect(":memory:")
    try:
        con.register(table_name, df)
        con.execute("SET enable_external_access = false")
        cursor = con.execute(clean_sql)
        cols = [desc[0] for desc in (cursor.description or [])]
        fetched = cursor.fetchmany(max_rows)
        rows = [
            {col: _json_safe(val) for col, val in zip(cols, row, strict=True)}
            for row in fetched
        ]
    finally:
        con.close()

    return {
        "schema": "docs-pipeline-table-query-v1",
        **meta,
        "table_name": table_name,
        "sql": clean_sql,
        "columns": cols,
        "rows": rows,
        "row_count": len(rows),
    }


def _apply_filter(df: pd.DataFrame, col: str, spec: Any) -> pd.Series:
    if col not in df.columns:
        raise KeyError(f"unknown filter column: {col}")
    series = df[col]
    if isinstance(spec, dict):
        mask = pd.Series(True, index=df.index)
        for op, target in spec.items():
            if op == "==":
                mask &= series == target
            elif op == "!=":
                mask &= series != target
            elif op == "<":
                mask &= series < target
            elif op == "<=":
                mask &= series <= target
            elif op == ">":
                mask &= series > target
            elif op == ">=":
                mask &= series >= target
            elif op == "in":
                mask &= series.isin(list(target))
            else:
                raise ValueError(f"unsupported filter operator: {op}")
        return mask
    return series == spec


def _resolve_operand(df: pd.DataFrame, operand: Any) -> Any:
    if isinstance(operand, (int, float)):
        return operand
    if isinstance(operand, str) and operand in df.columns:
        return df[operand]
    raise ValueError(f"invalid operand (must be numeric or column name): {operand!r}")


def scenario_transform(
    path: str | os.PathLike[str],
    *,
    filters: dict[str, Any] | None = None,
    multipliers: dict[str, int | float] | None = None,
    add_columns: dict[str, dict[str, Any]] | None = None,
    workspace_root: str | os.PathLike[str] | None = None,
    sheet: int | str = 0,
    anydoc_bin: Path = ANYDOC_BIN,
) -> dict[str, Any]:
    """Apply deterministic what-if transformations with row-level provenance.

    The source file is never modified. Each output row preserves its exact
    1-based source data row_number, source_file, and sha256.
    """
    df, meta = load_table(
        path, workspace_root=workspace_root, sheet=sheet, anydoc_bin=anydoc_bin
    )
    work = df.copy()
    work["_source_row_number"] = range(1, len(work) + 1)

    if filters:
        mask = pd.Series(True, index=work.index)
        for col, spec in filters.items():
            mask &= _apply_filter(work, col, spec)
        work = work.loc[mask].copy()

    if multipliers:
        for col, factor in multipliers.items():
            if col not in work.columns:
                raise KeyError(f"unknown multiplier column: {col}")
            if not isinstance(factor, (int, float)) or isinstance(factor, bool):
                raise ValueError(f"multiplier for {col} must be numeric")
            work[col] = work[col] * factor

    if add_columns:
        for new_col, expr in add_columns.items():
            if not isinstance(new_col, str) or not new_col.strip():
                raise ValueError("new column name must be a non-empty string")
            if not isinstance(expr, dict) or not {"op", "left", "right"} <= expr.keys():
                raise ValueError(
                    f"add_columns[{new_col!r}] must specify 'op', 'left', and 'right'"
                )
            left = _resolve_operand(work, expr["left"])
            right = _resolve_operand(work, expr["right"])
            op = expr["op"]
            if op == "add":
                work[new_col] = left + right
            elif op == "sub":
                work[new_col] = left - right
            elif op == "mul":
                work[new_col] = left * right
            elif op == "div":
                work[new_col] = left / right
            else:
                raise ValueError(f"unsupported column op: {op}")

    output_cols = [str(c) for c in work.columns if c != "_source_row_number"]
    records: list[dict[str, Any]] = []
    for _, row in work.iterrows():
        row_num = int(row["_source_row_number"])
        records.append({
            "values": {col: _json_safe(row[col]) for col in output_cols},
            "provenance": {
                "source_file": meta["source_file"],
                "sha256": meta["sha256"],
                "row_number": row_num,
            },
        })

    totals: dict[str, Any] = {}
    for col in output_cols:
        s = work[col]
        if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            totals[col] = _json_safe(float(s.sum())) if len(s) else 0.0

    return {
        "schema": "docs-pipeline-scenario-v1",
        **meta,
        "columns": output_cols,
        "row_count": len(records),
        "rows": records,
        "totals": totals,
    }
