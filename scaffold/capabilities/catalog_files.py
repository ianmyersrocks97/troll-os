"""The master catalog is two CSVs: the pinned original rows and the supplement.

The original file stays byte-identical because older evidence pins it.
"""
from __future__ import annotations

import csv
import functools
from pathlib import Path

CATALOG_DIR = Path(__file__).resolve().parents[2] / "catalog"
BASE_CSV = CATALOG_DIR / "HIVE_catalog_620_flagged_v2.csv"
SUPPLEMENT_CSV = CATALOG_DIR / "HIVE_catalog_supplement_621_720.csv"


def load_rows(base=BASE_CSV) -> list[dict[str, str]]:
    """Rows of `base`; the supplement beside the master file joins it."""
    base = Path(base).resolve(strict=True)
    paths = [base]
    if base.name == BASE_CSV.name:
        paths.append(base.with_name(SUPPLEMENT_CSV.name))
    rows = []
    for path in paths:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            rows += [dict(row) for row in csv.DictReader(stream)]
    return rows


@functools.lru_cache(maxsize=1)
def size() -> int:
    return len(load_rows())
