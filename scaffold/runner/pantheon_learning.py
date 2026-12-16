"""Local disposable W28 replay. No model, file effect, admission or scheduled launch.

The trusted caller owns the checkpoint, persists returned rows and supplies activity
observations. Candidate input is a closed setting, never code or an evaluator.
"""
from dataclasses import asdict, dataclass
from datetime import datetime
import json
from pathlib import Path
import re
import sys
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parents[1]))

from scaffold.runner import idle_replay as replay
from scaffold.runner.site_recipe import PINS, canonical, digest, sha


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def skill_roundtrip(revoked=False):
    """Carry the existing W11 document and sidecar as inert text, pin both directions."""
    require(revoked is False, "revoked")
    directory = HERE.parent / "skills/site-preview-transfer"
    names = ("SKILL.md", "hive.capability.yaml")
    originals = [(directory / name).read_bytes().replace(b"\r\n", b"\n") for name in names]
    require(tuple(map(sha, originals)) == PINS, "skill pin")
    packet = canonical({name: raw.decode() for name, raw in zip(names, originals)})
    recovered = json.loads(packet)
    require([recovered[n].encode() for n in names] == originals, "round trip")
    return dict(skill="HIVE-437", version="1.0.0", sha256=sha(packet), grants=[],
                scope="W11 pinned document transport only", activated=False)


@dataclass(frozen=True)
class Branch:
    job: str
    part: str
    seat: str
    source_sha256: str


@dataclass(frozen=True)
class Answer:
    branch: Branch
    line: int
    quote: str
    claim: str


def split(job, task, seats):
    require(isinstance(job, str) and job and len(seats) == 2 and len(set(seats)) == 2
            and all(type(s) is str and s for s in seats), "distinct seat bindings")
    return tuple(Branch(job, part, seat, digest(getattr(task, part)))
                 for part, seat in zip(("before", "after"), seats))


def join(branches, task, answers):
    """Compare against supervisor-owned sources. Missing or timed out branches alone retry."""
    require(len(branches) == 2 and tuple(b.part for b in branches) == ("before", "after")
            and branches[0].job == branches[1].job and branches[0].seat != branches[1].seat,
            "branch contract")
    groups = {}
    for b in branches:
        require(b.source_sha256 == digest(getattr(task, b.part)), "source drift")
        groups[b] = []
    rejected = duplicates = 0
    for i, answer in enumerate(answers):
        require(i < 32 and type(answer) is Answer and answer.branch in groups, "unexpected reply")
        rows = getattr(task, answer.branch.part)
        if (type(answer.line) is not int or not 1 <= answer.line <= len(rows)
                or rows[answer.line-1] != answer.quote or not answer.quote
                or type(answer.claim) is not str or not 0 < len(answer.claim) <= 512):
            rejected += 1
            continue
        seen = groups[answer.branch]
        if answer in seen:
            duplicates += 1
        else:
            seen.append(answer)
    return dict(retry=[b.part for b, rows in groups.items() if not rows],
                disputes={b.part: [asdict(a) for a in rows] for b, rows in groups.items() if len(rows) > 1},
                partial={b.part: asdict(rows[0]) for b, rows in groups.items() if len(rows) == 1},
                rejected=rejected, duplicates=duplicates, verified=False)


ANCHOR = {"comparison": "iso"}
# One deliberately failing discovery example. The retained examples remain unchanged.
FAILURE = replay.Task(("Due 2026/12/21",), ("Due 2026/12/23",), ((1, 1),))
PROBES = (replay.Task(("A 2027/01/12", "B"), ("B", "A 2027/01/15"), ((1, 2),)),
          replay.Task(("Ref 2045/99/32",), ("Ref 2046/99/32",), ((1, None), (None, 1))))
SUITE = replay.retained() + (FAILURE,) + PROBES
SUITE_HASH = digest([asdict(t) for t in SUITE])
SETTINGS = ("index", "iso-or-slash")


def propose(parent, edit, revision):
    require(parent == digest(ANCHOR) and type(revision) is int and revision in (1, 2)
            and type(edit) is dict and set(edit) == {"comparison"}
            and edit["comparison"] in SETTINGS, "outside candidate scope")
    return dict(parent=parent, revision=revision, factor="comparison", candidate=digest(edit),
                value=edit["comparison"], failure=digest([FAILURE.before, FAILURE.after]))


def normalize(match):
    try:
        return datetime.strptime(match[0], "%Y/%m/%d").date().isoformat()
    except ValueError:
        return match[0]


def compare(task, setting):
    if setting == "iso":
        return replay.incumbent(task)
    require(setting in SETTINGS, "unknown recipe")
    if setting == "iso-or-slash":
        def fix(lines):
            return tuple(re.sub(r"\b[0-9]{4}/[0-9]{2}/[0-9]{2}\b", normalize, s) for s in lines)
        task = replay.Task(fix(task.before), fix(task.after), ())
    return replay.indexed(task)


def score(index, setting):
    task = SUITE[index]
    # Only sources reach the operation, never expected labels.
    sources = replay.Task(task.before, task.after, ())
    start = perf_counter_ns()
    actual = compare(sources, setting)
    elapsed = perf_counter_ns() - start
    return dict(index=index, result=digest(actual), ok=actual == task.expected, elapsed_ns=elapsed)


def window(now, idle, obs_active):
    if obs_active is not False:
        return "OBS_OR_UNKNOWN"
    if type(idle) not in (int, float) or not 0 <= idle < float("inf"):
        return "ACTIVITY_UNKNOWN"
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    from run_workorder import night_guard
    return night_guard(now=now, idle=idle)


def run(rows, guard):
    """Accelerated test driver. Resume only from the trusted caller's exact score prefix."""
    settings = ("iso", *SETTINGS)
    n = len(SUITE)
    require(type(rows) is list and len(rows) <= len(settings)*n, "cursor")
    checkpoint = list(rows)
    recheck_ns = 0
    for pos in range(n * len(settings)):
        setting, i = settings[pos // n], pos % n
        if reason := guard():
            return dict(status=reason, rows=checkpoint, cursor=len(checkpoint), promoted=False,
                        rechecked=min(pos, len(rows)), recheck_ns=recheck_ns)
        row = dict(suite=SUITE_HASH, setting=setting, **score(i, setting))
        if pos < len(checkpoint):
            recheck_ns += row["elapsed_ns"]
            saved = checkpoint[pos]
            require(type(saved) is dict and type(saved.get("elapsed_ns")) is int
                    and saved["elapsed_ns"] >= 0
                    and canonical(saved) == canonical(dict(row, elapsed_ns=saved["elapsed_ns"])),
                    "checkpoint drift")
        else:
            checkpoint.append(row)
    baseline = checkpoint[:n]
    branches = []
    for revision, setting in enumerate(SETTINGS, 1):
        candidate = checkpoint[n*revision:n*(revision+1)]
        regressions = [a["index"] for a, b in zip(baseline, candidate) if a["ok"] and not b["ok"]]
        gains = [a["index"] for a, b in zip(baseline, candidate) if not a["ok"] and b["ok"]]
        decision = "drop-regression" if regressions else "retain-for-review" if gains else "drop-tie"
        record = propose(digest(ANCHOR), {"comparison": setting}, revision)
        branches.append(dict(**record, regressions=regressions, gains=gains, decision=decision,
                             elapsed_ns=sum(r["elapsed_ns"] for r in candidate),
                             failed=[r["index"] for r in candidate if not r["ok"]]))
    return dict(status="complete", rows=checkpoint, cursor=len(checkpoint), promoted=False,
                rechecked=len(rows), recheck_ns=recheck_ns,
                scope="SIM disposable W28 CPU fixture", dataset="w28-replay-v1", suite=SUITE_HASH,
                split=dict(retained=30, discovery=1, probes=2), rule="exact line pairs",
                runtime=sys.version, baseline_failed=[r["index"] for r in baseline if not r["ok"]],
                baseline_ns=sum(r["elapsed_ns"] for r in baseline), branches=branches,
                active=digest(ANCHOR), human=None, independent_verdict=None,
                costs=dict(fresh=0, cached=0, generated=0, media=0, provider_usd=0,
                           tokens_per_verified_success=None))


def morning(report):
    """Read-only projection of a supervisor-produced replay. Never imports a candidate."""
    require(report["status"] == "complete" and report["suite"] == SUITE_HASH, "incomplete")
    return dict(origin="SIM", dataset=report["dataset"], cursor=report["cursor"],
                comparison_ns=sum(row["elapsed_ns"] for row in report["rows"]),
                recheck_ns=report["recheck_ns"],
                dropped=[b["value"] for b in report["branches"] if b["decision"].startswith("drop")],
                hypotheses=[dict(origin="HYP", setting=b["value"], candidate=b["candidate"])
                            for b in report["branches"] if b["decision"] == "retain-for-review"],
                granted=[], promoted=False)


if __name__ == "__main__":
    # Bounded stdin/stdout only. This is an accelerated simulation, never a live scheduler.
    raw = sys.stdin.buffer.read(65537)
    require(len(raw) <= 65536, "oversize")
    saved = json.loads(raw) if raw.strip() else []
    report = run(saved, lambda: window(datetime(2026, 12, 17, 1), 600, False))
    print(json.dumps(dict(report, skill=skill_roundtrip(), morning=morning(report)), sort_keys=True))
