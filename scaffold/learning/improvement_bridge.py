"""Cohesive Self-Learning Improvement Bridge (Flight Recorder -> HIVE Sleep Cycle -> Review Leads / ReforgeGate -> Obsidian Mirror).

Unifies the self-learning subsystems without introducing a second database, orchestrator, or
automatic mutation path:
1. Flushes `flight_recorder` and reads the canonical bounded 5,000-row newest-first window
   (never prompts, file paths, or error strings; distinguishes unavailable history from empty).
2. Runs HIVE's bounded `hive_cycle.run_cycle` (exercising `hive.sleep_cycle` light/deep/rules/briefing
   inside an isolated disposable Store with DeltaMemory verification), honoring `waiting` and
   pre-write `guard` callbacks (STOP / profile / pause / deadline).
3. Produces honest descriptive `review_leads` (never mislabeling code issues as A1 config or
   pretending unvalidated summaries are ReforgeGate proposals), plus optional real propose-only
   submission through `ReforgeGate.propose()` when concrete diff/file_updates are provided.
4. Mirrors strictly sanitized markdown into an owner-configured local Obsidian staging folder
   (rejecting UNC paths, symlink/reparse-point ancestors, writing via unique exclusive temp files
   under a serialization lock, and sanitizing every interpolated string against checkbox/markdown
   injection).
5. Probes local services over strict numeric loopback (`127.0.0.1` / `[::1]`) with proxy and
   redirect suppression, distinguishing `ok` / `down` / `skipped`, and reports real adapter
   foundry inventory and learned-router shadow status without conflating errors with empty state.
"""
from __future__ import annotations

import contextlib
import errno
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterable

from scaffold.learning import flight_recorder, hive_cycle, self_tune

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_SAFE_TOOL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_RESULT_TO_REASON = {
    "error": "error",
    "check_failed": "error",
    "blocked": "blocked",
    "refused": "blocked",
}
_CANONICAL_FLIGHT_WINDOW = 5000  # Matches scaffold/capabilities/run_history.py bounded window
_MIRROR_LOCK = threading.Lock()


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PermissionError(f"refusing redirect from loopback probe to {newurl!r}")


_NO_PROXY_NO_REDIRECT = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    _NoRedirectHandler(),
)


def _plain_md(text: Any, *, max_len: int = 240) -> str:
    """Sanitize arbitrary text for safe single-line Markdown interpolation (blocks checkboxes/HTML/emphasis/autolinks/emails)."""
    s = str(text or "")
    s = re.sub(r"(?:https?://|www\.)\S+", "redacted-link", s, flags=re.I)
    s = re.sub(r"\S+@\S+\.\S+", "redacted-addr", s)
    s = re.sub(r"[\r\n\t\x00-\x1f\x7f]+", " ", s)
    s = re.sub(r"[`*#<>\[\]|\\_~():]", " ", s)
    return " ".join(s.split())[:max_len]


def _has_reparse_or_link(path: Path) -> bool:
    cur = path
    while True:
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            st = None
        except OSError:
            return True  # fail closed on PermissionError or unreadable ancestor
        if st is not None and (cur.is_symlink() or bool(getattr(st, "st_file_attributes", 0) & 0x400)):
            return True
        if cur.parent == cur:
            return False
        cur = cur.parent


@contextlib.contextmanager
def _cross_process_lock(directory: Path, *, timeout_s: float = 5.0, guard: Callable[[], bool] | None = None):
    """Bounded, interruptible cross-process file lock for Obsidian staging writes."""
    lock_path = directory / ".trollos-mirror.lock"
    if _has_reparse_or_link(lock_path):
        raise PermissionError("Refusing symlink/reparse-point mirror lock file")
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    locked = False
    deadline = time.monotonic() + max(0.05, float(timeout_s))
    try:
        while True:
            if guard is not None and not guard():
                raise InterruptedError("guard_revoked_waiting_for_mirror_lock")
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except (BlockingIOError, OSError) as exc:
                retry_errnos = (errno.EAGAIN, errno.EACCES, getattr(errno, "EWOULDBLOCK", errno.EAGAIN), 33, 36)
                if not isinstance(exc, BlockingIOError) and exc.errno not in retry_errnos:
                    raise
                if time.monotonic() >= deadline:
                    raise TimeoutError("mirror_lock_timeout") from None
                time.sleep(0.05)
        yield
    finally:
        if locked:
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
        os.close(fd)


@contextlib.contextmanager
def _bounded_mirror_lock(*, timeout_s: float = 5.0, guard: Callable[[], bool] | None = None):
    deadline = time.monotonic() + max(0.05, float(timeout_s))
    while True:
        if guard is not None and not guard():
            raise InterruptedError("guard_revoked_waiting_for_mirror_lock")
        if _MIRROR_LOCK.acquire(timeout=0.05):
            break
        if time.monotonic() >= deadline:
            raise TimeoutError("mirror_lock_timeout")
    try:
        yield
    finally:
        _MIRROR_LOCK.release()


def _validate_numeric_loopback(base: str, default_port: int) -> str:
    parsed = urllib.parse.urlsplit(str(base or "").strip().rstrip("/"))
    host = parsed.hostname
    if (
        parsed.scheme != "http"
        or host not in ("127.0.0.1", "::1")
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise PermissionError(f"Probe URL must be numeric loopback http (127.0.0.1 or [::1]), got {base!r}")
    port = parsed.port or default_port
    if not (1 <= port <= 65535):
        raise PermissionError(f"Probe port out of range: {port!r}")
    wire_host = "[::1]" if host == "::1" else "127.0.0.1"
    return f"http://{wire_host}:{port}"


def _read_flight_window(
    *,
    flight_root: str | Path | None = None,
    limit: int = _CANONICAL_FLIGHT_WINDOW,
) -> tuple[list[tuple[str, str, float]], dict[str, Any]]:
    """Flush and read up to `limit` newest rows from the local flight recorder DB."""
    flushed = bool(flight_recorder.flush(5.0))
    root = Path(flight_root) if flight_root is not None else flight_recorder.root()
    if root is None:
        return [], {"status": "disabled", "flushed": flushed, "rows_read": 0}
    db_path = root / "hive.sqlite3"
    if _has_reparse_or_link(db_path):
        return [], {"status": "unavailable", "flushed": flushed, "error": "symlink_or_reparse_refused", "rows_read": 0}
    if not db_path.is_file():
        if not flushed:
            return [], {"status": "flush_timeout", "flushed": False, "error": "flight_recorder_flush_timeout", "rows_read": 0}
        return [], {"status": "empty", "flushed": True, "rows_read": 0}
    cap = max(1, min(int(limit), _CANONICAL_FLIGHT_WINDOW))
    con: sqlite3.Connection | None = None
    try:
        con = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        rows = con.execute(
            "SELECT tool, result, at FROM flight ORDER BY at DESC LIMIT ?",
            (cap,),
        ).fetchall()
    except (sqlite3.Error, OSError) as exc:
        return [], {"status": "unavailable", "flushed": flushed, "error": type(exc).__name__, "rows_read": 0}
    finally:
        if con is not None:
            con.close()
    parsed = [(str(t or "").strip(), str(r or "").strip(), float(at or 0.0)) for t, r, at in rows]
    status = "flush_timeout" if not flushed else ("ok" if parsed else "empty")
    return parsed, {"status": status, "flushed": flushed, "rows_read": len(parsed)}


def collect_flight_failures(
    *,
    flight_root: str | Path | None = None,
    since_seconds: float = 7 * 86400,
    limit: int = 128,
    _window_rows: list[tuple[str, str, float]] | None = None,
) -> list[tuple[str, str]]:
    """Return recent non-PII `(tool_id, reason)` failure pairs from the canonical flight window."""
    if _window_rows is None:
        rows, _ = _read_flight_window(flight_root=flight_root)
    else:
        rows = _window_rows
    cutoff = time.time() - max(60.0, float(since_seconds))
    cap = max(1, min(int(limit), 128))
    out: list[tuple[str, str]] = []
    for tool, result, at in reversed(rows):
        if at < cutoff:
            continue
        if not _SAFE_TOOL.fullmatch(tool):
            continue
        reason = _RESULT_TO_REASON.get(result)
        if reason is not None:
            out.append((tool, reason))
    return out[-cap:]


def collect_code_problems(
    *,
    flight_root: str | Path | None = None,
    _window_rows: list[tuple[str, str, float]] | None = None,
) -> list[dict[str, Any]]:
    """Identify recurring `HIVE-*` tool failures over the canonical 5,000-row window (case-sensitive)."""
    if _window_rows is None:
        rows, _ = _read_flight_window(flight_root=flight_root)
    else:
        rows = _window_rows
    totals: dict[str, int] = {}
    failed: dict[str, int] = {}
    for tool, result, _at in rows:
        if not tool.startswith("HIVE-") or not _SAFE_TOOL.fullmatch(tool):
            continue
        totals[tool] = totals.get(tool, 0) + 1
        if result in ("error", "check_failed"):
            failed[tool] = failed.get(tool, 0) + 1
    out: list[dict[str, Any]] = []
    for tool in sorted(totals):
        runs = totals[tool]
        bad = failed.get(tool, 0)
        if runs >= self_tune.PROBLEM_RUNS and bad >= self_tune.PROBLEM_SHARE * runs:
            out.append({
                "tool": tool,
                "runs": runs,
                "failed": bad,
                "proposal": f"{tool} failed {bad} of its last {runs} runs. Its code needs a look. Nothing was changed.",
            })
    return out


def build_review_leads(
    drafts: Iterable[str],
    code_issues: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build honest, descriptive owner review leads (NOT unvalidated ReforgeGate mutations)."""
    leads: list[dict[str, Any]] = []
    seen_tools: set[str] = set()
    for issue in code_issues:
        tool = _plain_md(issue.get("tool"), max_len=64)
        if not tool or tool in seen_tools:
            continue
        seen_tools.add(tool)
        leads.append({
            "kind": "code_problem_lead",
            "source": "flight_recorder",
            "tool_id": tool,
            "status": "review_lead_only",
            "requires_ed25519_r3_grant": True,
            "auto_applied": False,
            "summary": _plain_md(issue.get("proposal") or f"{tool} recurring failures", max_len=240),
            "runs": int(issue.get("runs") or 0),
            "failed": int(issue.get("failed") or 0),
        })
    for idx, draft_text in enumerate(drafts, start=1):
        text = _plain_md(draft_text, max_len=240)
        if not text:
            continue
        leads.append({
            "kind": "sleep_guardrail_lead",
            "source": "hive.sleep_cycle",
            "draft_index": idx,
            "status": "review_lead_only",
            "requires_ed25519_r3_grant": True,
            "auto_applied": False,
            "summary": text,
        })
    return leads


def submit_reforge_proposals(
    reforge_gate: Any,
    proposals: Iterable[dict[str, Any]],
    *,
    actor: str = "user",
) -> list[dict[str, Any]]:
    """Submit concrete, validated proposals through `ReforgeGate.propose()` (propose-only; never signs or applies)."""
    submitted: list[dict[str, Any]] = []
    for item in proposals:
        rec = reforge_gate.propose(
            workspace_root=item["workspace_root"],
            adaptation_class=item["adaptation_class"],
            title=item["title"],
            rationale=item["rationale"],
            target_paths=item["target_paths"],
            diff_text=item.get("diff_text"),
            file_updates=item.get("file_updates"),
            actor=actor,
        )
        submitted.append({
            "proposal_id": rec["proposal_id"],
            "status": str(rec.get("status") or rec.get("state") or "PROPOSED"),
            "adaptation_class": rec["adaptation_class"],
            "requires_r3_grant": bool(rec.get("requires_r3_grant", True)),
            "auto_applied": False,
        })
    return submitted


def mirror_briefing_to_obsidian(
    obsidian_staging_dir: str | Path,
    *,
    briefing_summary: str,
    drafts: list[str],
    review_leads: list[dict[str, Any]],
    reforge_proposals: list[dict[str, Any]],
    services: dict[str, Any],
    learned_router: dict[str, Any],
    guard: Callable[[], bool] | None = None,
) -> list[str]:
    """Atomically write strictly sanitized self-learning summaries into a verified local Obsidian folder."""
    if guard is not None and not guard():
        return []
    dest = Path(obsidian_staging_dir)
    if str(dest).startswith(("\\\\", "//")) or _has_reparse_or_link(dest):
        raise PermissionError("Refusing UNC or symlink/reparse-point Obsidian staging directory")
    stamp = time.strftime("%Y-%m-%d %H:%M")

    swap_state = _plain_md(services.get("llama_swap_status") or "skipped", max_len=24).upper()
    swap_models = ", ".join(_plain_md(m, max_len=64) for m in (services.get("llama_swap_models") or [])) or "none"
    laya_state = _plain_md(services.get("laya_status") or "skipped", max_len=24).upper()
    lr_state = _plain_md(learned_router.get("status") or "unavailable", max_len=32)
    lr_msg = _plain_md(learned_router.get("message") or "", max_len=160)

    lines = [
        f"# Troll OS / HIVE Self-Learning Briefing ({stamp})",
        "",
        "## Summary",
        f"- {_plain_md(briefing_summary or 'No recurring problems found.', max_len=240)}",
        f"- Owner review leads queued (descriptive only): {len(review_leads)}",
        f"- ReforgeGate proposals recorded (Ed25519 R3 Grant Required): {len(reforge_proposals)}",
        f"- Learned router shadow: {lr_state}" + (f" ({lr_msg})" if lr_msg else ""),
        "",
        "## Runtime Plane",
        f"- Local inference (`llama-swap :8080`): {swap_state} ({swap_models})",
        f"- Jev / Laya decision gate (`:8791`): {laya_state}",
        "",
        "## Pending Guardrail Drafts (Review Required)",
        *([f"- [ ] {_plain_md(d, max_len=240)}" for d in drafts] or ["- None"]),
        "",
        "## Owner Review Leads (Propose-Only; Ed25519 R3 Grant Required Before Any Code Change)",
        *([f"- [ ] {_plain_md(lead['kind'], max_len=40)}: {_plain_md(lead['summary'], max_len=240)}" for lead in review_leads] or ["- None"]),
        "",
    ]
    if reforge_proposals:
        lines.extend([
            "## Recorded ReforgeGate Proposals (Ed25519 R3 Grant Required)",
            *[
                f"- [ ] {_plain_md(p['proposal_id'], max_len=40)} ({_plain_md(p['adaptation_class'], max_len=32)}, {_plain_md(p.get('status') or p.get('state'), max_len=32)})"
                for p in reforge_proposals
            ],
            "",
        ])
    content = "\n".join(lines)

    with _bounded_mirror_lock(timeout_s=5.0, guard=guard):
        if guard is not None and not guard():
            raise InterruptedError("guard_revoked_before_publish")
        dest.mkdir(parents=True, exist_ok=True)
        if _has_reparse_or_link(dest):
            raise PermissionError("Obsidian staging directory became a symlink/reparse point")
        dir_stat_before = os.stat(dest)
        with _cross_process_lock(dest, timeout_s=5.0, guard=guard):
            briefing_path = dest / "TrollOS_Self_Learning_Briefing.md"
            if _has_reparse_or_link(briefing_path):
                raise PermissionError("Refusing symlink/reparse-point briefing file")
            fd, tmp_name = tempfile.mkstemp(prefix=".TrollOS_Briefing.", suffix=".tmp", dir=str(dest))
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(content)
                    f.flush()
                    os.fsync(f.fileno())
                dir_stat_after = os.stat(dest)
                if (dir_stat_after.st_dev, dir_stat_after.st_ino) != (dir_stat_before.st_dev, dir_stat_before.st_ino):
                    raise PermissionError("Obsidian staging directory identity changed during publish")
                if guard is not None and not guard():
                    tmp_path.unlink(missing_ok=True)
                    raise InterruptedError("guard_revoked_during_publish")
                os.replace(tmp_path, briefing_path)
            except BaseException:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
                raise
            return [str(briefing_path)]


def probe_local_services(
    *,
    llama_swap_base: str = "http://127.0.0.1:8080",
    laya_base: str = "http://127.0.0.1:8791",
    timeout_s: float = 3.0,
) -> dict[str, Any]:
    """Read-only numeric-loopback health probe with proxy and redirect suppression."""
    swap_origin = _validate_numeric_loopback(llama_swap_base, 8080)
    laya_origin = _validate_numeric_loopback(laya_base, 8791)
    out: dict[str, Any] = {
        "llama_swap_ok": False,
        "llama_swap_status": "down",
        "llama_swap_models": [],
        "laya_ok": False,
        "laya_status": "down",
    }
    try:
        with _NO_PROXY_NO_REDIRECT.open(swap_origin + "/v1/models", timeout=timeout_s) as r:
            doc = json.loads(r.read(64 * 1024).decode("utf-8"))
            out["llama_swap_models"] = [
                _plain_md(m.get("id"), max_len=64)
                for m in doc.get("data", [])
                if isinstance(m, dict) and m.get("id")
            ]
            if r.status == 200:
                out["llama_swap_ok"] = True
                out["llama_swap_status"] = "ok"
    except Exception:  # noqa: BLE001
        pass
    try:
        with _NO_PROXY_NO_REDIRECT.open(laya_origin + "/health", timeout=timeout_s) as r:
            if r.status == 200:
                out["laya_ok"] = True
                out["laya_status"] = "ok"
    except Exception:  # noqa: BLE001
        pass
    return out


def run_cohesive_cycle(
    *,
    extra_failures: list[tuple[str, str]] | None = None,
    flight_root: str | Path | None = None,
    obsidian_staging_dir: str | Path | None = None,
    adapter_inventory_fn: Callable[[], dict[str, Any]] | None = None,
    learned_router_status_fn: Callable[[], dict[str, Any]] | None = None,
    reforge_gate: Any = None,
    reforge_proposals: Iterable[dict[str, Any]] | None = None,
    probe_services: bool = True,
    waiting: Callable[[], bool] = lambda: False,
    guard: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """Execute one bounded, cohesive self-learning cycle across all connected subsystems."""
    if waiting() or (guard is not None and not guard()):
        return {"ok": False, "aborted": True, "reason": "guard_or_waiting_active"}

    window_rows, flight_history = _read_flight_window(flight_root=flight_root)
    failures = collect_flight_failures(flight_root=flight_root, _window_rows=window_rows)
    if extra_failures:
        failures = (failures + list(extra_failures))[-128:]

    history_incomplete = flight_history.get("status") in ("unavailable", "flush_timeout")
    if failures:
        cycle = hive_cycle.run_cycle(failures, waiting)
        if history_incomplete:
            cycle = {
                **cycle,
                "briefing": f"{cycle['briefing']} (Note: flight history {flight_history['status']}; results may be incomplete.)",
            }
    elif history_incomplete:
        cycle = {
            "processed": 0,
            "drafts": [],
            "briefing": f"Flight history {flight_history['status']}; recurring failure status is unknown.",
        }
    else:
        cycle = {
            "processed": 0,
            "drafts": [],
            "briefing": "No recurring problems found.",
        }
    if waiting() or (guard is not None and not guard()):
        return {"ok": False, "aborted": True, "reason": "guard_or_waiting_active_post_cycle"}

    code_issues = collect_code_problems(flight_root=flight_root, _window_rows=window_rows)
    review_leads = build_review_leads(cycle["drafts"], code_issues)

    recorded_proposals: list[dict[str, Any]] = []
    if reforge_gate is not None and reforge_proposals:
        recorded_proposals = submit_reforge_proposals(reforge_gate, reforge_proposals, actor="user")

    if probe_services:
        services = probe_local_services()
    else:
        services = {
            "llama_swap_ok": None,
            "llama_swap_status": "skipped",
            "llama_swap_models": [],
            "laya_ok": None,
            "laya_status": "skipped",
        }

    adapter_inventory: dict[str, Any]
    if adapter_inventory_fn is None:
        adapter_inventory = {"status": "not_configured", "active_serving": {}}
    else:
        try:
            inv = adapter_inventory_fn()
            serving = {seat: row["adapter_id"] for seat, row in (inv.get("active_serving") or {}).items()}
            adapter_inventory = {"status": "ok", "active_serving": serving}
        except Exception as exc:  # noqa: BLE001
            adapter_inventory = {"status": "unavailable", "error": type(exc).__name__, "active_serving": {}}

    learned_router: dict[str, Any]
    if learned_router_status_fn is None:
        learned_router = {"status": "not_configured"}
    else:
        try:
            lr = learned_router_status_fn() or {}
            learned_router = {
                "status": "attached" if lr.get("attached") else "unattached",
                "version": lr.get("version"),
                "message": str(lr.get("message") or ""),
                "logged": int(lr.get("logged") or 0),
            }
        except Exception as exc:  # noqa: BLE001
            learned_router = {"status": "unavailable", "error": type(exc).__name__}

    mirrored_files: list[str] = []
    target_obsidian = obsidian_staging_dir or os.environ.get("HIVE_OBSIDIAN_STAGING", "").strip() or None
    if target_obsidian:
        if waiting() or (guard is not None and not guard()):
            return {"ok": False, "aborted": True, "reason": "guard_revoked_before_publish"}
        try:
            mirrored_files = mirror_briefing_to_obsidian(
                target_obsidian,
                briefing_summary=cycle["briefing"],
                drafts=cycle["drafts"],
                review_leads=review_leads,
                reforge_proposals=recorded_proposals,
                services=services,
                learned_router=learned_router,
                guard=guard,
            )
        except InterruptedError:
            return {"ok": False, "aborted": True, "reason": "guard_revoked_during_publish"}
        except TimeoutError:
            return {"ok": False, "aborted": True, "reason": "mirror_lock_timeout"}

    # Final terminal guard check applies to EVERY path (even when no Obsidian destination is configured).
    if waiting() or (guard is not None and not guard()):
        return {"ok": False, "aborted": True, "reason": "guard_revoked_before_return"}

    return {
        "ok": True,
        "flight_history": flight_history,
        "failures_collected": len(failures),
        "sleep_cycle": cycle,
        "code_problems": code_issues,
        "review_leads": review_leads,
        "reforge_proposals": recorded_proposals,
        "adapter_inventory": adapter_inventory,
        "learned_router": learned_router,
        "services": services,
        "mirrored_files": mirrored_files,
    }
