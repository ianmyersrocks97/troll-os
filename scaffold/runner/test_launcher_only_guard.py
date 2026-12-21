"""Keeps conftest.LAUNCHER_ONLY from rotting: every listed file must still be a launcher, and
no other file that defines tests may be a launcher (add it to the list on purpose)."""
import importlib.util
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("runner_conftest", HERE / "conftest.py")
conftest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(conftest)

MAIN = re.compile(r'^if __name__ == [\'"]__main__[\'"]:', re.M)
LAUNCH = re.compile(r"^def launch\(", re.M)
TEST = re.compile(r"^\s*def test", re.M)


def test_listed_files_are_still_launchers():
    for name in conftest.LAUNCHER_ONLY:
        text = (HERE / name).read_text(encoding="utf-8")
        assert MAIN.search(text) and LAUNCH.search(text) and "launch(" in text[MAIN.search(text).end():], name
        assert TEST.search(text), f"{name} has no tests; drop it from LAUNCHER_ONLY"
        assert name in conftest.collect_ignore


def test_unlisted_test_files_are_not_launchers():
    found = {p.name for p in HERE.glob("test_*.py") if p.name != Path(__file__).name
             and LAUNCH.search(t := p.read_text(encoding="utf-8")) and MAIN.search(t) and TEST.search(t)}
    assert found == set(conftest.LAUNCHER_ONLY)
