"""No start-up loops. systemd breaks one by dropping a job, and that can be the start check or the door to the models."""
from pathlib import Path

UNITS = Path(__file__).with_name("overlay") / "etc/systemd/system"
GOAL = "graphical.target"
# systemd's own order: a later target waits for the earlier ones.
TARGETS = {"basic.target": {"sysinit.target", "sockets.target", "paths.target", "timers.target"},
           "multi-user.target": {"basic.target"}, GOAL: {"multi-user.target"}}
DEFAULT = {".service": {"sysinit.target", "basic.target"}, ".socket": {"sysinit.target"}, ".path": {"sysinit.target"},
           ".timer": {"sysinit.target"}, ".slice": set(), ".target": set()}


def waits(folder):
    """unit -> what it starts after, with what systemd adds by itself: the slice, basic.target, and a target waits for
    what it wants, unless that unit already waits for it."""
    after = {name: set(others) for name, others in TARGETS.items()}
    for path in sorted(p for p in folder.iterdir() if p.is_file() and p.suffix in DEFAULT):
        text = "\n".join(p.read_text(encoding="utf-8") for p in (path, *sorted(folder.glob(path.name + ".d/*.conf"))))
        rows = [r.split("=", 1) for r in text.splitlines() if "=" in r and r[0] not in "#;"]
        words = lambda key: {w for k, v in rows if k == key for w in v.split()}
        named = words("After")
        mine = after.setdefault(path.name, set())
        mine |= named | words("Slice")
        usual = "no" not in words("DefaultDependencies")
        if usual:
            mine |= DEFAULT[path.suffix]
        for later in words("Before"):
            after.setdefault(later, set()).add(path.name)
        for target in words("WantedBy") - mine if usual else ():
            after.setdefault(target, set()).add(path.name)
        if path.suffix == ".target":
            mine |= words("Wants") | words("Requires")
    return after


def loop(after):
    done = set()

    def walk(name, path):
        if name in path:
            return path[path.index(name):]
        if name in done:
            return None
        found = next(filter(None, (walk(n, (*path, name)) for n in sorted(after.get(name, ())))), None)
        done.add(name)
        return found
    return next(filter(None, (walk(name, ()) for name in sorted(after))), None)


def test_nothing_waits_for_itself():
    after = waits(UNITS)
    assert len(after) > 20 and loop(after) is None


def test_both_who_can_stop_it_are_there_before_anything_begins():
    assert {"troll-stop.service", "troll-stop-fallback.service"} <= waits(UNITS)["troll-ai.slice"]


def test_it_finds_a_loop():
    assert set(loop({GOAL: {"b"}, "b": {"a"}, "a": {GOAL}})) == {GOAL, "b", "a"}


def test_it_finds_the_loop_that_left_out_the_doors(tmp_path):
    """29 Dec: sockets.target, the door, its slice, STOP, basic.target, sockets.target."""
    (tmp_path / "a.slice").write_text("[Unit]\nAfter=stop.service\n")
    (tmp_path / "door.socket").write_text("[Socket]\nSlice=a.slice\n[Install]\nWantedBy=sockets.target\n")
    (tmp_path / "stop.service").write_text("[Unit]\nDescription=x\n")
    assert set(loop(waits(tmp_path))) == {"a.slice", "stop.service", "basic.target", "sockets.target", "door.socket"}
    (tmp_path / "stop.service").write_text("[Unit]\nDefaultDependencies=no\nAfter=sysinit.target\n")
    assert loop(waits(tmp_path)) is None
