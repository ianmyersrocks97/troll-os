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
from typing import Callable

from scaffold import hive_root

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_ADVICE = {
    "check_failed": "Repeat the failed check before trusting this result.",
    "timeout": "Check whether the earlier run finished before retrying.",
    "error": "Check for partial output before repeating the job.",
    "blocked": "Check the tool's requirements and leave its safeguards in place.",
    "refused": "Check why the request was declined before asking again.",
}


def run_cycle(facts: list[tuple[str, str]], waiting: Callable[[], bool]) -> dict:
    """Only tool IDs and failure codes enter. Never pass prompts or error messages."""
    def check():
        if waiting():
            raise InterruptedError("HIVE yielded")
        return False

    check()
    if len(facts) > 128 or any(
        not isinstance(pair, (tuple, list)) or len(pair) != 2
        or any(not isinstance(x, str) or not _CODE.fullmatch(x) for x in pair) for pair in facts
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
        ranking.sort(key=lambda row: -counts[row["signature"]])
        light = run("hive.sleep.light", sleep_cycle.light_sleep, ranking)
        deep = run("hive.sleep.deep", sleep_cycle.deep_sleep)
        rules = run("hive.self_improve.failure_to_rule", sleep_cycle.rules)
        report = sleep_cycle.briefing(store)
        check()
        if (deep["seen"] != len(episodes) or light["orders"] != len(ranking)
                or rules["drafted"] != len(ranking) or report["jobs"] != 3):
            raise RuntimeError("Incomplete HIVE review")

    # Present the guardrails in frequency order, without internal episode and fact IDs.
    drafts = []
    for row in ranking:
        tool, reason = row["signature"].split(":")
        label = reason.replace("_", " ").replace("-", " ")
        advice = _ADVICE.get(reason, "Check the result independently before marking this work complete.")
        drafts.append(f"{tool} reported '{label}' {counts[row['signature']]} times. {advice}")
    summary = (f"{len(recurring)} recurring problems. Showing the five most frequent." if len(recurring) > 5
               else f"{len(drafts)} recurring problems need review." if len(drafts) > 1
               else "One recurring problem needs review." if drafts else "No recurring problems found.")
    return {"processed": len(facts), "drafts": drafts, "briefing": summary}
