"""Run the local, proposal-only part of HIVE on one bounded set of tool failures.

The coordinator owns scheduling and the only durable record. A disposable Store
under the service's private runtime directory keeps replays independent and lets
STOP discard a partial cycle without touching a person's memory or settings.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import time
from collections import Counter
from contextlib import closing
from functools import lru_cache
from typing import Callable

from scaffold import hive_root

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_REASONS = {"blocked", "cleanup", "error"}


@lru_cache(maxsize=1)
def _catalog():
    from scaffold.capabilities.catalog_files import load_rows

    return {row["id"]: row["capability"] for row in load_rows()}


def _title(tool):
    if tool == "HIVE-242":
        return "Resize a photo (HIVE-242)"
    if tool.startswith("HIVE-"):
        name = _catalog().get(tool)
        return f"{name} ({tool})" if name else tool
    from scaffold.coordinator.genie_actions import LABELS
    from scaffold.gateway.creator import ENGINES

    if tool in ENGINES:
        _, name, action = ENGINES[tool]
        return f"{action} with {name}"
    return LABELS.get(tool, "Document tools" if tool == "desk" else tool.replace("_", " "))


def _suggest(tool, reason, count):
    title = _title(tool)
    if reason == "cleanup":
        return (f"{title} — HIVE could not confirm cleanup {count} times. Check local engine status and "
                "confirm the desktop model is available before retrying.")
    if reason == "blocked":
        return (f"{title} — blocked {count} times. Check that the required files, permissions "
                "and local engine are available.")
    if tool == "HIVE-242":
        advice = ("Check that the original opens as a valid PNG, JPEG or WebP still up to 20 megapixels. "
                  "If it cannot be read as a picture, try another copy. Check the resized dimensions and verify the original is unchanged.")
    elif tool in ("rose", "film", "game", "illustration"):
        advice = "Try a simpler rose. Open the new result and check that it looks right."
    elif tool in ("summarize_note", "compare_docs", "prepare_brief", "docx", "pdf"):
        advice = "Try a shorter sample. Compare the result with the original text."
    else:
        advice = "Try simpler settings once. If that fails too, this tool may need repair."
    return f"{title} — failed {count} times. No verified output was saved. {advice}"


def _guardrails(store, counts, recurring, check):
    """Publish only rules tied to verified active evidence and the actual staged draft."""
    from hive import sleep_cycle
    from hive.learning_memory import DeltaMemory

    memory = DeltaMemory(store)
    if not memory.verify()["ok"]:
        raise RuntimeError("HIVE evidence did not verify")
    active = memory.records(status="active")
    if len(active) != len(recurring[:5]) or {r["statement"] for r in active} != set(recurring[:5]):
        raise RuntimeError("HIVE did not consolidate the selected failures")
    if not active:
        return [], "No recurring problems found."

    staging = store.root / "staging"
    blocks = (staging / "Pending_Guardrails.md").read_text(encoding="utf-8").split("\n- [ ] ")[1:]
    briefing = (staging / "Morning_Briefing.md").read_text(encoding="utf-8").splitlines()
    drafts = []
    for fact in sorted(active, key=lambda r: (-counts[r["statement"]], r["statement"])):
        check()
        signature = fact["statement"]
        tool, reason = signature.split(":")
        draft = store.get(sleep_cycle.DRAFT + fact["fact_id"], {})
        rule = f"Draft rule: do not report {tool} as finished until its independent check passes."
        if (not fact["observed"] or fact["value"] != tool or draft.get("job") != "hive.self_improve.failure_to_rule"
                or draft.get("file") != "Pending_Guardrails.md"
                or f"- Stop this failure from recurring: {signature}" not in briefing
                or not any(block.startswith(f"**{tool}** ({fact['fact_id']}, ")
                           and f"  - Seen {fact['valid_from']}: {signature}" in block.splitlines()
                           and f"  - {rule}" in block.splitlines() for block in blocks)):
            raise RuntimeError("Missing or inconsistent HIVE guardrail")
        drafts.append(_suggest(tool, reason, counts[signature]))
    summary = (f"{len(recurring)} recurring problems. Showing the five most frequent." if len(recurring) > 5
               else f"{len(drafts)} recurring problems need review." if len(drafts) > 1
               else "One recurring problem needs review.")
    return drafts, summary + " HIVE suggests marking these jobs complete only after an independent check passes."


def run_cycle(facts: list[tuple[str, str]], waiting: Callable[[], bool]) -> dict:
    """Only tool IDs and failure codes enter. Never pass prompts or error messages."""
    def check():
        if waiting():
            raise InterruptedError("HIVE yielded")
        return False

    check()
    if len(facts) > 128 or any(
        not isinstance(pair, (tuple, list)) or len(pair) != 2
        or any(not isinstance(x, str) or not _CODE.fullmatch(x) for x in pair)
        or pair[1] not in _REASONS for pair in facts
    ):
        raise ValueError("Expected up to 128 tool and failure code pairs")

    if str(hive_root.HIVE_SRC) not in sys.path:
        sys.path.insert(0, str(hive_root.HIVE_SRC))
    from hive import idle_jobs, maintenance, sleep_cycle
    from hive.memory_store import MemoryStore
    from hive.storage import Store

    # The packaged config is read-only. Never send a draft to a custom folder.
    if idle_jobs.load()["staging_root"] is not None:
        raise ValueError("HIVE needs private temporary staging")
    # Rank the full sample first. Bound the costly consolidation to a handful
    # of issues and HIVE's own evidence limit, keeping the true totals for display.
    counts = Counter(f"{tool}:{reason}" for tool, reason in facts)
    recurring = [sig for sig, n in counts.most_common() if n >= sleep_cycle.RECURRING]
    evidence = Counter({sig: sleep_cycle.MAX_EVIDENCE for sig in recurring[:5]})
    scratch = os.environ.get("HX_HIVE_SCRATCH")
    with tempfile.TemporaryDirectory(prefix="hive-cycle-", dir=scratch) as tmp, closing(Store(tmp)) as store:
        memory, episodes = MemoryStore(store), []
        for index, (tool, reason) in enumerate(facts):
            check()
            job, signature = f"run-{index}", f"{tool}:{reason}"
            if not evidence[signature]:
                continue
            evidence[signature] -= 1
            step = {"capability": tool, "failure_class": reason, "signature": signature}
            value = {"job_id": job, "outcome": "FAILED", "verified": False, "failed_step": step}
            memory.store_verified(key="episode:" + job, value=value, source="supervisor",
                                  verified=False, metadata={"kind": "failure_history"})
            episodes.append({"job_id": job, "outcome": "FAILED", "signature": signature})

        def run(job_id, action, *args):
            check()
            start = time.monotonic()
            result = action(store, *args, check)
            check()
            record = {"result": "ok", "at": time.time(), "seconds": time.monotonic() - start}
            store.set(idle_jobs.STATE + job_id, {"runs": [record]})
            return result

        ranking = maintenance.rank(store, episodes)
        light = run("hive.sleep.light", sleep_cycle.light_sleep, ranking)
        deep = run("hive.sleep.deep", sleep_cycle.deep_sleep)
        rules = run("hive.self_improve.failure_to_rule", sleep_cycle.rules)
        report = sleep_cycle.briefing(store)
        check()
        if (deep["seen"] != len(episodes) or light["orders"] != len(ranking)
                or rules["drafted"] != len(ranking) or report["jobs"] != 3):
            raise RuntimeError("Incomplete HIVE review")

        drafts, summary = _guardrails(store, counts, recurring, check)
    return {"processed": len(facts), "drafts": drafts, "briefing": summary}
