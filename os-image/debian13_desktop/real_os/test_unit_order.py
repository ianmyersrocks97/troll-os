"""No start-up loops. systemd breaks one by dropping a job, and that can be the start check."""
from pathlib import Path

UNITS = Path(__file__).with_name("overlay") / "etc/systemd/system"
GOAL = "graphical.target"


def waits(folder):
    """unit -> what it starts after. A target also waits for what it wants, unless that unit names it in After=."""
    after, wanted = {}, set()
    for path in folder.glob("*.service"):
        rows = [r.split("=", 1) for r in path.read_text(encoding="utf-8").splitlines() if "=" in r and r[0] not in "#;"]
        words = lambda key: {w for k, v in rows if k == key for w in v.split()}
        after[path.name] = words("After")
        if GOAL in words("WantedBy") and GOAL not in after[path.name] and "no" not in words("DefaultDependencies"):
            wanted.add(path.name)
    after[GOAL] = wanted
    return after


def loop(after, name=GOAL, path=()):
    if name in path:
        return path[path.index(name):]
    return next(filter(None, (loop(after, n, (*path, name)) for n in sorted(after.get(name, ())))), None)


def test_nothing_the_desktop_waits_for_waits_for_the_desktop():
    after = waits(UNITS)
    assert len(after) > 5 and loop(after) is None


def test_it_finds_a_loop():
    assert loop({GOAL: {"b"}, "b": {"a"}, "a": {GOAL}}) == (GOAL, "b", "a")
