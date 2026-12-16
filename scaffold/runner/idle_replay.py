"""Bounded synthetic CPU replay of the W28 line comparison primitive.

No deployment, weight change, live files, or scheduling. A candidate indexes the
remaining edited lines instead of rescanning them for each old line.
"""
from collections import defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from time import monotonic

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scaffold.runner.genie_notes import unmatched


@dataclass(frozen=True)
class Task:
    before: tuple
    after: tuple
    expected: tuple


def retained():
    """Six fixed date pairs x five distinct edit patterns, with line-number oracles."""
    pairs = (("2026-09-09", "2026-10-01"), ("2024-02-28", "2024-02-29"),
             ("2026-12-31", "2027-01-01"), ("2027-06-01", "2027-05-31"),
             ("2027-01-04", "2027-02-04"), ("2030-03-12", "2031-03-12"))
    cases = []
    for a, b in pairs:
        old, new = "Due " + a, "Due " + b
        cases.extend((
            Task((old,), (new,), ((1, 1),)),
            Task((old, "keep"), ("keep", new), ((1, 2),)),
            Task((old, old), (old, new), ((2, 2),)),
            Task(("remove", old), (new, "add"), ((1, None), (2, 1), (None, 2))),
            Task((old, new), (new, old), ()),
        ))
    return tuple(cases)


def differences(task):
    def lines(source):
        return [dict(text=t, line=n) for n, t in enumerate(source, 1)]
    left, right = lines(task.before), lines(task.after)
    return list(unmatched(left, right)), list(unmatched(right, left))


def dated(row):
    return re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "{date}", row["text"])


def incumbent(task):
    before, after = differences(task)
    result = []
    for old in before:
        new = next((r for r in after if dated(old) == dated(r)), None)
        if new:
            after.remove(new)
        result.append((old["line"], new and new["line"]))
    return tuple(result + [(None, row["line"]) for row in after])


def indexed(task):
    before, after = differences(task)
    remaining = {r["line"]: r for r in after}
    index = defaultdict(deque)
    for row in after:
        index[dated(row)].append(row["line"])
    result = []
    for old in before:
        options = index[dated(old)]
        line = options.popleft() if options else None
        remaining.pop(line, None)
        result.append((old["line"], line))
    return tuple(result + [(None, n) for n in remaining])


class Trial:
    def __init__(self):
        self.recipe = incumbent

    def replay(self, *, candidate=indexed, foreground=lambda: False, seconds=2):
        tasks = retained()
        if len(set((t.before, t.after) for t in tasks)) < 30:
            raise ValueError("insufficient distinct tasks")
        end = monotonic() + min(seconds, 2)
        report = dict(scope="synthetic CPU fixture", promoted=False, completed=0,
                      suite_sha256=sha256(json.dumps([vars(t) for t in tasks]).encode()).hexdigest(),
                      incumbent_pass=0, candidate_pass=0, regressions=[], eligible=False)
        def guard():
            if foreground() or monotonic() >= end:
                raise InterruptedError("foreground or deadline")
        try:
            for i, case in enumerate(tasks):
                guard()
                original = self.recipe(case)
                guard()
                self.recipe = candidate
                trial = self.recipe(case)
                self.recipe = incumbent
                guard()
                if self.recipe(case) != original:
                    raise RuntimeError("rollback mismatch")
                report["completed"] += 1
                report["incumbent_pass"] += original == case.expected
                report["candidate_pass"] += trial == case.expected
                if original == case.expected and trial != original:
                    report["regressions"].append(i)
            report["eligible"] = report["candidate_pass"] == len(tasks) and not report["regressions"]
        finally:
            self.recipe = incumbent
        return report


if __name__ == "__main__":
    print(json.dumps(Trial().replay(), sort_keys=True))
