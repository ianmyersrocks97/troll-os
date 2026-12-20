"""Publish a new local JSON report without exposing a partial write."""
import json
import os
from pathlib import Path
import tempfile

from scaffold.v4_governance import verifier_calibration as vc
from scaffold.v4_governance.sqlite_ledger import is_container_mounted_path


def save_new(report, path):
    """Publish a complete local report, without replacing any existing file."""
    path = path.absolute()
    if is_container_mounted_path(path):
        raise ValueError("local output required")
    vc._reject_links(path)
    data = (json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode()
    # A same-directory link creates the name exclusively, even if a concurrent
    # export won the race. An interrupted write cannot publish a partial report.
    out = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".hx-report-", delete=False)
    temporary = Path(out.name)
    try:
        with out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
