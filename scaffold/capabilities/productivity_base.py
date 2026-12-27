"""Shared P0 file, schema and evidence boundaries for offline office jobs."""
from __future__ import annotations

from collections import Counter
from contextvars import ContextVar
from decimal import Decimal, ROUND_HALF_UP
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from .core import Blocked, Tool, confined

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
BUDGET = 8 << 20
_PENDING = ContextVar("office_pending", default=None)


def require(condition, message="Check the required fields and their types."):
    if not condition:
        raise ValueError(message)


def text(value, maximum=512, *, multiline=False):
    require(isinstance(value, str) and value.strip() and len(value) <= maximum
            and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]" if multiline else r"[\x00-\x1f\x7f]", value),
            "Supply nonempty text within the indicated length.")
    return value


def key(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value),
            "Use a short identifier with letters, digits, dots, underscores or hyphens.")
    return value


def integer(value, low=0, high=1_000_000):
    require(type(value) is int and low <= value <= high, f"Expected an integer between {low} and {high}.")
    return value


def cents(value, *, signed=False):
    from scaffold.adapters_factory.ops_finance import parse_exact_cents
    result = parse_exact_cents(value)
    require(signed or result >= 0, "Use a nonnegative number of cents.")
    return result


def rounded(value):
    return int(Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def entries(rows, maximum=500, *, empty=False):
    require(isinstance(rows, list) and int(not empty) <= len(rows) <= maximum,
            f"Supply a list with at most {maximum} entries.")
    return rows


def records(rows, required, maximum=500, *, unique=None, empty=False):
    rows = entries(rows, maximum, empty=empty)
    for row in rows:
        require(type(row) is dict and set(required.split()).issubset(row), "Missing record fields.")
    if unique:
        require(len({key(row[unique]) for row in rows}) == len(rows), "Record identifiers must be unique.")
    return rows


def totals(rows, label, amount):
    grouped = Counter()
    for row in rows:
        grouped[text(row[label], 100)] += cents(row[amount], signed=True)
    return dict(grouped)


def source(root, name, extensions=(), maximum=BUDGET):
    pair = _PENDING.get()
    if pair and Path(root) == pair[0] and confined(pair[1], name, must_exist=False).exists():
        root = pair[1]
    path = confined(root, name)
    require((not extensions or path.suffix.lower() in extensions) and 0 < path.stat().st_size <= maximum,
            "Choose a nonempty local file of the expected type and size.")
    return path


def target(root, name):
    path = confined(root, name, must_exist=False)
    require(not path.exists(), "This job already contains an output with that name. Start a fresh job.")
    pair = _PENDING.get()
    if pair and Path(root) == pair[0]:
        path = confined(pair[1], name, must_exist=False)
        require(not path.exists(), "Duplicate output name.")
    return path


def write(root, name, content):
    data = content.encode("utf-8") if isinstance(content, str) else content
    require(isinstance(data, bytes) and 0 < len(data) <= BUDGET, "The requested output exceeds the local limit.")
    with target(root, name).open("xb") as f:
        f.write(data)
    return name


def report(root, name, data):
    return write(root, name + ".json", json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n")


def read(root, name):
    return source(root, name).read_bytes().decode("utf-8")


def input_text(root, name, extensions=(".txt", ".md"), maximum=256_000):
    """Decode only unambiguous text encodings. Keep original whitespace and line endings."""
    raw = source(root, name, extensions, maximum).read_bytes()
    if raw.startswith((b"\xff\xfe\0\0", b"\0\0\xfe\xff")):
        raise Blocked("Save the file as UTF-8 or Unicode UTF-16 before converting it.")
    try:
        result = raw.decode("utf-16" if raw.startswith((b"\xfe\xff", b"\xff\xfe")) else "utf-8-sig")
    except UnicodeError:
        raise Blocked("Use UTF-8 or UTF-16 with a byte-order mark. No encoding was guessed.") from None
    return text(result, maximum, multiline=True)


def load(root, name):
    from scaffold.coordinator.f17_http import parse_strict_json
    return parse_strict_json(source(root, name).read_bytes())


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _settings(data):
    require(type(data) is dict and 0 < len(data) <= 64, "Supply the requested job inputs.")
    require(len(json.dumps(data, ensure_ascii=False, allow_nan=False).encode()) <= 1 << 20,
            "Supply at most one MiB of settings.")
    for flag in ("send", "deliver", "upload", "purchase", "publish", "sign", "pay", "execute", "submit",
                 "network", "remote", "shell", "command", "stream", "automation", "install"):
        if flag in data and data[flag] is not False:
            raise Blocked("This local job cannot send, publish, submit, sign or make payments.")


def _run(n, operation, data, root):
    try:
        _settings(data)
        return _stage(n, operation, data, Path(root).resolve(strict=True))
    except ImportError as exc:
        raise Blocked(f"This operation needs the local {exc.name} dependency.") from None
    except (KeyError, TypeError, IndexError, AttributeError, ArithmeticError, RecursionError):
        raise ValueError("Check the required fields and their types.") from None


def _stage(n, operation, data, root):
    """Stage all outputs before exposing any of them, preserving every pre-existing path."""
    # A random basename ending in b2, b3 or b4 followed by a separator
    # matches a protected asset token. Keep all generated paths unambiguous.
    with TemporaryDirectory(dir=root, prefix=".office-", suffix="-") as folder:
        stage = Path(folder)
        token = _PENDING.set((root, stage))
        try:
            result = operation(n, data, root)
        finally:
            _PENDING.reset(token)
        files = entries(result["files"], 128)
        require(len(files) == len({f.casefold() for f in files}), "Output names must be distinct.")
        result["sha256"] = {f: digest(source(stage, f)) for f in files}
        json.dumps(result, allow_nan=False)
        # Check every destination before creating folders or committing the first copy.
        destinations = {f: target(root, f) for f in files}
        delivered, created = [], []
        try:
            for name, path in destinations.items():
                for parent in reversed(path.parents):
                    if parent != root and parent.is_relative_to(root) and not parent.exists():
                        parent.mkdir()
                        created.append(parent)
                src = confined(stage, name)
                dst = target(root, name)
                if os.name == "nt":
                    src.rename(dst)  # Windows fails if a concurrent writer won the destination.
                else:
                    os.link(src, dst)
                    src.unlink()
                delivered.append(dst)
        except BaseException:
            for item in delivered:
                item.unlink(missing_ok=True)
            for parent in reversed(created):
                if parent.is_dir() and not any(parent.iterdir()):
                    parent.rmdir()
            raise
        return result


def _verify(n, check, data, result, root):
    try:
        _settings(data)
        files = entries(result["files"], 128)
        if len(set(files)) != len(files) or set(files) != set(result["sha256"]):
            return False
        if any(result["sha256"][f] != digest(source(root, f)) for f in files):
            return False
        return bool(check(n, data, result, Path(root)))
    except InterruptedError:
        raise
    except Exception:
        # Corrupt files must fail proof regardless of which parser raised.
        return False


def tools(specs, operation, example, check):
    return [Tool(n, partial(_run, n, operation), partial(example, n), partial(_verify, n, check),
                 aliases=tuple(names.split("|")), scope="bounded" if limits else "full", limits=limits)
            for n, (names, limits) in specs.items()]
