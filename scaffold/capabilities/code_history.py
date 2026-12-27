"""HIVE-671..675: questions about a Git history that sits inside the job folder.

The repository is either an attached bundle ({"bundle": name}) or a folder below
the job root ({"repo": name}), never a path outside it. Git runs from an argument
list with no shell, hooks, user or system settings, or network. A folder whose
own settings could start a program is refused. Project code is never run.
671 uses the same `git worktree add -b` step as runner/run_workorder.py.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory

from .buildkit import isolated, offline_env
from .core import Blocked, Tool, confined
from .execution import stopped, cancelled
from .productivity_base import load, report, require, target, text

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
GIT = Path("C:/Program Files/Git/cmd/git.exe") if os.name == "nt" else Path("/usr/bin/git")
MAX_COMMITS = 500
_REV = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/~^-]{0,99}")
_ORDER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
# The only repository settings accepted from a folder. Anything else (filters,
# drivers, includes, fsmonitor, ssh commands...) could start a program.
_SETTINGS = {
    "core": {"repositoryformatversion", "filemode", "bare", "logallrefupdates", "symlinks", "ignorecase",
             "precomposeunicode", "autocrlf", "eol", "safecrlf"},
    "user": {"name", "email"}, "branch": {"remote", "merge", "rebase"}, "remote": {"url", "fetch"},
}


class _Git:
    """One hardened Git launcher for a job."""

    def __init__(self, root, scratch):
        if not GIT.is_file():
            raise Blocked("Install Git on this device to use the code history tools.")
        self.hooks = scratch / "no-hooks"
        self.hooks.mkdir(exist_ok=True)
        self.env = offline_env(scratch)
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1",
                        GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="", GIT_NO_REPLACE_OBJECTS="1",
                        GIT_NO_LAZY_FETCH="1", GIT_CEILING_DIRECTORIES=str(Path(root).resolve()),
                        GIT_AUTHOR_NAME="HIVE local", GIT_AUTHOR_EMAIL="local@example.invalid",
                        GIT_COMMITTER_NAME="HIVE local", GIT_COMMITTER_EMAIL="local@example.invalid")

    def __call__(self, folder, *args, data=None, check=True):
        stopped(cancelled)
        done = isolated([GIT, "--no-optional-locks", "-c", "core.hooksPath=" + str(self.hooks),
                         "-c", "core.fsmonitor=false", "-c", "core.autocrlf=false", "-c", "core.symlinks=false",
                         "-c", "commit.gpgSign=false", *args], folder, self.env, 60, data=data)
        if check and done.returncode:
            raise Blocked("Git could not finish this step on the job copy of the history.")
        return done if not check else done.stdout

    def line(self, folder, *args):
        return self(folder, *args).decode("utf-8", "replace").strip()

    def commit(self, repo, name):
        require(isinstance(name, str) and _REV.fullmatch(name), "Name a commit, branch or tag.")
        done = self(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", name + "^{commit}", check=False)
        if done.returncode:
            raise Blocked(f"There is no commit called {name} in this history.")
        return done.stdout.decode().strip()


def _folder(root, name):
    """A repository folder below the job root that cannot reach out of it or start programs."""
    require(isinstance(name, str) and name, "Name the repository folder inside this job.")
    try:
        try:
            gitdir = confined(root, name + "/.git/HEAD").parent
        except FileNotFoundError:
            gitdir = confined(root, name + "/HEAD").parent
    except (OSError, ValueError):
        raise Blocked("No repository folder of that name is inside this job.") from None
    for current, dirs, files in os.walk(gitdir):
        for entry in (*dirs, *files):
            info = os.lstat(os.path.join(current, entry))
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise Blocked("This repository contains links, so it was not opened.")
    if (gitdir / "commondir").exists() or (gitdir / "objects/info/alternates").exists():
        raise Blocked("This repository borrows data from outside the job folder, so it was not opened.")
    section = None
    config = gitdir / "config"
    for raw in config.read_text(encoding="utf-8", errors="replace").splitlines() if config.is_file() else []:
        row = raw.strip()
        if not row or row[0] in "#;":
            continue
        if header := re.fullmatch(r'\[([A-Za-z]+)(?: "[^"\\\]]*")?\]', row):
            section = header[1].lower()
        key = None if header else row.partition("=")[0].strip().lower()
        if section not in _SETTINGS or row.endswith("\\") or key is not None and key not in _SETTINGS[section]:
            raise Blocked("This repository has custom Git settings that could run programs, so it was not opened.")
    return gitdir.parent if gitdir.name == ".git" else gitdir


def _unpack(git, root, name, into):
    """Turn an attached, self-contained bundle into a bare repository we own."""
    bundle = confined(root, name)
    require(not into.exists(), "This job already has an unpacked history.")
    into.mkdir(parents=True)
    git(into, "init", "--bare", "-b", "main", "--template=" + str(git.hooks))
    done = git(into, "bundle", "unbundle", str(bundle), check=False)
    if done.returncode:
        raise Blocked("That bundle is damaged, or it needs earlier history that it does not carry.")
    heads = []
    for row in done.stdout.decode("utf-8", "replace").splitlines():
        oid, _, ref = row.partition(" ")
        if ref.startswith(("refs/heads/", "refs/tags/")):
            git(into, "update-ref", ref, oid)
            if ref.startswith("refs/heads/"):
                heads.append(ref)
    require(heads, "The bundle has no branch.")
    main = next((h for h in ("refs/heads/main", "refs/heads/master") if h in heads), heads[0])
    git(into, "symbolic-ref", "HEAD", main)
    return into


@contextmanager
def _open(d, root, *, keep=False):
    require(type(d) is dict and ("repo" in d) != ("bundle" in d),
            "Give one history: an attached bundle or a repository folder inside this job.")
    with TemporaryDirectory(prefix="git-scratch-", dir=root) as tmp:
        scratch = Path(tmp).resolve()
        git = _Git(root, scratch)
        if "repo" in d:
            yield git, _folder(root, d["repo"])
        else:
            into = Path(root).resolve() / "history.git" if keep else scratch / "history.git"
            yield git, _unpack(git, root, d["bundle"], into)


def _bare(git, repo):
    return git.line(repo, "rev-parse", "--is-bare-repository") == "true"


def _state(git, repo):
    """What the owner can see: the checked-out commit and every uncommitted entry."""
    if _bare(git, repo):
        return "", []
    rows = git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all").decode("utf-8", "replace")
    return git.line(repo, "rev-parse", "HEAD"), [r for r in rows.split("\0") if r]


def _checkout_run(d, root):
    order = d.get("order") if type(d) is dict else None
    require(isinstance(order, str) and _ORDER.fullmatch(order), "Give a short work order name, such as fix-1.")
    home = Path(root).resolve() / "checkouts" / order
    require(not home.exists(), "A checkout for that work order already exists.")
    with _open(d, root, keep=True) as (git, repo):
        base = git.commit(repo, d.get("base", "HEAD"))
        before = _state(git, repo)
        branch = "hive/" + order
        if not git(repo, "show-ref", "--verify", "--quiet", "refs/heads/" + branch, check=False).returncode:
            raise Blocked("That work order already has a branch. Choose another name.")
        (home / "build").mkdir(parents=True)
        git(repo, "worktree", "add", "-b", branch, str(home / "tree"), base)
        if _state(git, repo) != before:
            raise Blocked("The owner's checkout changed while the new one was made. Check it before going on.")
    return {"files": [report(root, "code-checkout", {
        "order": order, "base": base, "branch": branch,
        "checkout": f"checkouts/{order}/tree", "build": f"checkouts/{order}/build",
        "uncommitted_left_alone": len(before[1])})]}


def _range(git, repo, pair):
    require(type(pair) is list and len(pair) == 2, "Give each series as a start commit and an end commit.")
    start, end = (git.commit(repo, x) for x in pair)
    commits = git(repo, "rev-list", "--reverse", "--no-merges", f"{start}..{end}").decode().split()
    require(len(commits) <= MAX_COMMITS, f"Compare at most {MAX_COMMITS} commits.")
    return start, end, commits


_PAIR = re.compile(r"\s*(?:\d+|-):\s+([0-9a-f]{40}|-{40})\s+([=!<>])\s+(?:\d+|-):\s+([0-9a-f]{40}|-{40})\s*(.*)")


def _patches_run(d, root):
    require(type(d) is dict and "old" in d and "new" in d, "Give the old series and the revised series.")
    with _open(d, root) as (git, repo):
        a, b, old = _range(git, repo, d["old"])
        c, e, new = _range(git, repo, d["new"])
        require(old or new, "Both series are empty.")
        out = git(repo, "range-diff", "--no-color", "--no-patch", "--abbrev=40", f"{a}..{b}", f"{c}..{e}")
    paired, missing, added = [], [], []
    for row in out.decode("utf-8", "replace").splitlines():
        if not (m := _PAIR.fullmatch(row)):
            continue
        left, mark, right, subject = m.groups()
        if mark in "=!":
            paired.append({"old": left, "new": right, "subject": subject, "changed": mark == "!"})
        elif mark == "<":
            missing.append({"old": left, "subject": subject})
        else:
            added.append({"new": right, "subject": subject})
    order = [old.index(p["old"]) for p in paired]  # paired rows arrive in the new series' order
    return {"files": [report(root, "code-patches", {
        "paired": paired, "missing": missing, "added": added, "reordered": order != sorted(order)})]}


def _status(git, repo, commit, check):
    """pass, fail or skip for one commit. Reads file text only and runs nothing from it."""
    if "results" in check:
        hits = {v for k, v in check["results"].items() if len(k) >= 7 and commit.startswith(k)}
        return hits.pop() if len(hits) == 1 else "skip"
    done = git(repo, "cat-file", "blob", f"{commit}:{check['file']}", check=False)
    if done.returncode:
        return "skip"
    body = done.stdout.decode("utf-8", "replace")
    if "contains" in check:
        return "pass" if check["contains"] in body else "fail"
    if "lacks" in check:
        return "fail" if check["lacks"] in body else "pass"
    try:
        compile(body, "<history>", "exec") if check["parses"] == "python" else json.loads(body)
    except (SyntaxError, ValueError, RecursionError):
        return "fail"
    return "pass"


def _check_settings(d, root):
    check = d.get("check") if type(d) is dict else None
    if isinstance(check, str):
        check = load(root, check)
    require(type(check) is dict, "Say how to tell a working version from a broken one.")
    if set(check) == {"results"}:
        require(type(check["results"]) is dict and check["results"]
                and set(check["results"].values()) <= {"pass", "fail", "skip"},
                "Recorded results map a commit id to pass, fail or skip.")
    else:
        rule = set(check) - {"file"}
        require("file" in check and len(rule) == 1 and rule <= {"contains", "lacks", "parses"},
                "Name a file and one rule: contains, lacks or parses.")
        text(check["file"], 360)
        if "parses" in check:
            require(check["parses"] in ("python", "json"), "Files can be parsed as python or json.")
        else:
            text(check[rule.pop()], 1000, multiline=True)
    return check


def _line(git, repo, d):
    bad = git.commit(repo, d.get("bad", "HEAD"))
    if "good" in d:
        good = git.commit(repo, d["good"])
    else:
        roots = git(repo, "rev-list", "--max-parents=0", bad).decode().split()
        require(len(roots) == 1, "Name a known working commit.")
        good = roots[0]
    if git(repo, "merge-base", "--is-ancestor", good, bad, check=False).returncode or good == bad:
        raise Blocked("The working commit must come before the failing one.")
    if git(repo, "rev-list", "--merges", f"{good}..{bad}"):
        raise Blocked("This stretch of history has merges. Choose a straight run of commits.")
    later = git(repo, "rev-list", "--reverse", f"{good}..{bad}").decode().split()
    require(len(later) <= MAX_COMMITS, f"Search at most {MAX_COMMITS} commits at a time.")
    return [good, *later]


def _boundary_run(d, root):
    check = _check_settings(d, root)
    with _open(d, root) as (git, repo):
        commits = _line(git, repo, d)
        low, high = 0, len(commits) - 1
        if (_status(git, repo, commits[low], check), _status(git, repo, commits[high], check)) != ("pass", "fail"):
            raise Blocked("The check must pass on the working commit and fail on the failing one.")
        skipped, tested = set(), 2
        while open_ := [i for i in range(low + 1, high) if i not in skipped]:
            middle = min(open_, key=lambda i: abs(2 * i - low - high))
            verdict = _status(git, repo, commits[middle], check)
            tested += 1
            if verdict == "skip":
                skipped.add(middle)
            elif verdict == "pass":
                low = middle
            else:
                high = middle
        sure = high - low == 1
        subject = git.line(repo, "log", "-1", "--format=%s", commits[high]) if sure else None
    return {"files": [report(root, "code-boundary", {
        "last_passing": commits[low], "first_failing": commits[high] if sure else None, "subject": subject,
        "unresolved": [] if sure else commits[low + 1:high + 1], "commits_checked": tested})]}


def _blame_run(d, root):
    require(type(d) is dict and type(d.get("start")) is int and type(d.get("end")) is int
            and 1 <= d["start"] <= d["end"] <= d["start"] + 499, "Give a file and up to 500 lines, such as 1 to 20.")
    name = text(d.get("file"), 360)
    with _open(d, root) as (git, repo):
        head = git.commit(repo, d.get("rev", "HEAD"))
        done = git(repo, "blame", "-M", "-C", "--line-porcelain", "-L", f"{d['start']},{d['end']}", head, "--", name,
                   check=False)
        if done.returncode:
            raise Blocked("That file or line range is not in the chosen commit.")
    lines, row = [], {}
    for raw in done.stdout.decode("utf-8", "replace").split("\n"):
        if m := re.fullmatch(r"([0-9a-f]{40}) (\d+) (\d+)(?: \d+)?", raw):
            row = {"commit": m[1], "original_line": int(m[2]), "line": int(m[3])}
        elif raw.startswith(("summary ", "author ", "filename ")):
            key, _, value = raw.partition(" ")
            row[{"summary": "subject", "author": "author", "filename": "original_file"}[key]] = value
        elif raw.startswith("\t"):
            lines.append(row)
    return {"files": [report(root, "code-lines", {
        "file": name, "rev": head, "lines": lines,
        "note": "The last commit to change a line is a lead, not proof that it caused a fault."})]}


def _prerequisites(bundle):
    header = bundle.split(b"\n\n", 1)[0].decode("utf-8", "replace").splitlines()
    return sorted(row[1:].split()[0] for row in header if row.startswith("-"))


def _handoff_run(d, root):
    refs = d.get("refs") if type(d) is dict else None
    require(type(refs) is list and 0 < len(refs) <= 16 and all(isinstance(r, str) and _REV.fullmatch(r) for r in refs),
            "Name 1 to 16 branches or tags to hand over.")
    with _open(d, root) as (git, repo), TemporaryDirectory(prefix="git-scratch-", dir=root) as tmp:
        full = []
        for ref in refs:
            found = next((full_ for full_ in (f"refs/heads/{ref}", f"refs/tags/{ref}")
                          if not git(repo, "show-ref", "--verify", "--quiet", full_, check=False).returncode), None)
            if not found:
                raise Blocked(f"There is no branch or tag called {ref}.")
            full.append(found)
        base = [f"^{git.commit(repo, d['baseline'])}"] if d.get("baseline") is not None else []
        scratch = Path(tmp).resolve() / "out.bundle"
        if git(repo, "bundle", "create", str(scratch), *full, *base, check=False).returncode:
            raise Blocked("There is nothing new to hand over since that baseline.")
        git(repo, "bundle", "verify", str(scratch))
        bundle = scratch.read_bytes()
        needed, missing = _prerequisites(bundle), None
        if d.get("receiver") is not None:
            name = text(d["receiver"], 200)
            if name.endswith(".bundle"):
                other = _unpack(git, root, name, Path(tmp).resolve() / "receiver.git")
            else:
                other = _folder(root, name)
            missing = [p for p in needed
                       if git(other, "cat-file", "-e", p + "^{commit}", check=False).returncode]
        untracked = [r[3:] for r in _state(git, repo)[1] if r.startswith("??")]
    with target(root, "code-handoff.bundle").open("xb") as stream:
        stream.write(bundle)
    return {"files": ["code-handoff.bundle", report(root, "code-handoff", {
        "refs": full, "prerequisites": needed, "receiver_missing": missing,
        "untracked_not_included": untracked,
        "note": "Only committed history travels. Untracked and uncommitted files are not in the bundle."})]}


# --- independent checks: ask Git different questions than the tool did ---
def _read(result, root, index=0):
    return json.loads((root / result["files"][index]).read_text(encoding="utf-8"))


def _checkout_check(d, result, root):
    out = _read(result, root)
    home = Path(root).resolve() / "checkouts" / d["order"]
    with TemporaryDirectory(prefix="git-scratch-", dir=root) as tmp:
        git = _Git(root, Path(tmp).resolve())
        tree = home / "tree"
        return ((tree / ".git").is_file() and not list((home / "build").iterdir())
                and out["checkout"] == f"checkouts/{d['order']}/tree" and out["branch"] == "hive/" + d["order"]
                and git.line(tree, "rev-parse", "HEAD") == out["base"]
                and git.line(tree, "symbolic-ref", "--short", "HEAD") == out["branch"]
                and git.line(tree, "status", "--porcelain") == "")


def _patches_check(d, result, root):
    out = _read(result, root)
    with _open(d, root) as (git, repo):
        def ids(pair):
            start, end = (git.commit(repo, x) for x in pair)
            found = {}
            for commit in git(repo, "log", "--no-merges", "--format=%H", f"{start}..{end}").decode().split():
                patch = git(repo, "diff-tree", "-p", "--root", commit)
                found[commit] = git(repo, "patch-id", "--stable", data=patch).decode().split()[:1]
            return found

        old, new = ids(d["old"]), ids(d["new"])
    return (sorted(r["old"] for r in out["paired"] + out["missing"]) == sorted(old)
            and sorted(r["new"] for r in out["paired"] + out["added"]) == sorted(new)
            and all(p["changed"] == (old[p["old"]] != new[p["new"]]) for p in out["paired"])
            and not any(old[r["old"]] in new.values() for r in out["missing"]))


def _boundary_check(d, result, root):
    """Judge every commit in order instead of halving."""
    out = _read(result, root)
    check = json.loads((root / d["check"]).read_text(encoding="utf-8-sig")) if isinstance(d["check"], str) \
        else d["check"]
    with _open(d, root) as (git, repo):
        start, end = out["last_passing"], git.commit(repo, d.get("bad", "HEAD"))
        first = git.commit(repo, d["good"]) if "good" in d else \
            git(repo, "rev-list", "--max-parents=0", end).decode().strip()
        history = [first, *reversed(git(repo, "log", "--format=%H", f"{first}..{end}").decode().split())]
        seen = [_status(git, repo, commit, check) for commit in history]
    failed = seen.index("fail")
    passed = max(i for i in range(failed) if seen[i] == "pass")
    wanted = history[passed + 1:failed + 1]
    return (start == history[passed] and "pass" not in seen[failed:]
            and (out["first_failing"] == history[failed] and not out["unresolved"] if len(wanted) == 1
                 else out["first_failing"] is None and out["unresolved"] == wanted))


def _blame_check(d, result, root):
    out = _read(result, root)
    with _open(d, root) as (git, repo):
        def body(commit, name):
            return git(repo, "cat-file", "blob", f"{commit}:{name}").decode("utf-8", "replace").split("\n")

        current = body(git.commit(repo, d.get("rev", "HEAD")), d["file"])
        return ([r["line"] for r in out["lines"]] == list(range(d["start"], d["end"] + 1))
                and all(body(r["commit"], r["original_file"])[r["original_line"] - 1] == current[r["line"] - 1]
                        and git.line(repo, "log", "-1", "--format=%s", r["commit"]) == r["subject"]
                        for r in out["lines"]))


def _handoff_check(d, result, root):
    """Play the receiver: an empty repository holding only the baseline takes the bundle."""
    bundle = (root / result["files"][0]).resolve()
    out = _read(result, root, 1)
    with _open(d, root) as (git, repo), TemporaryDirectory(prefix="git-scratch-", dir=root) as tmp:
        receiver = Path(tmp).resolve()
        git(receiver, "init", "--bare", "--template=" + str(git.hooks))
        if d.get("baseline") is not None:
            base = git.commit(repo, d["baseline"])
            pack = git(repo, "pack-objects", "--revs", "--stdout", data=(base + "\n").encode())
            git(receiver, "index-pack", "--stdin", data=pack)
            git(receiver, "update-ref", "refs/heads/baseline", base)
        git(receiver, "bundle", "verify", str(bundle))
        got = dict(reversed(row.split(" ", 1)) for row in
                   git(receiver, "bundle", "unbundle", str(bundle)).decode().splitlines())
        git(receiver, "fsck", "--connectivity-only", *got.values())
        return (sorted(got) == sorted(out["refs"]) == sorted(set(out["refs"]))
                and all(got[r] == git.line(repo, "rev-parse", r) for r in got)
                and all(not git(receiver, "cat-file", "-e", p, check=False).returncode for p in out["prerequisites"]))


# --- examples: a small private history built inside the job ---
def _history(root, versions, name="project"):
    """One commit per {file: text} mapping. Returns the commit ids."""
    repo = Path(root).resolve() / name
    repo.mkdir()
    ids = []
    with TemporaryDirectory(prefix="git-scratch-", dir=root) as tmp:
        git = _Git(root, Path(tmp).resolve())
        git(repo, "init", "-b", "main", "--template=" + str(git.hooks))
        for number, files in enumerate(versions, 1):
            for leaf, body in files.items():
                (repo / leaf).write_bytes(body.encode())
            git(repo, "add", "-A")
            git(repo, "commit", "-m", f"Step {number}")
            ids.append(git.line(repo, "rev-parse", "HEAD"))
    return ids


def _checkout_example(root):
    _history(root, [{"menu.py": "TITLE = 'Menu'\n"}])
    return {"repo": "project", "order": "fix-1", "base": "main"}


def _patches_example(root):
    repo = Path(root).resolve() / "project"
    base = _history(root, [{"a.txt": "base\n"}])[0]
    with TemporaryDirectory(prefix="git-scratch-", dir=root) as tmp:
        git = _Git(root, Path(tmp).resolve())
        made = {}
        for branch, names in (("old", ("one", "two", "three")), ("new", ("three", "one"))):
            git(repo, "switch", "-c", branch, base)
            for leaf in names:
                (repo / (leaf + ".txt")).write_bytes(f"The {leaf} change, with its own words.\n".encode())
                git(repo, "add", "-A")
                git(repo, "commit", "-m", "Add " + leaf)
            made[branch] = [base, branch]
    return {"repo": "project", **made}


def _boundary_example(root):
    good = "def total():\n    return 2\n"
    ids = _history(root, [{"total.py": good, "n.txt": str(i)} for i in range(3)]
                   + [{"total.py": good.replace("2", "3"), "n.txt": str(i)} for i in range(3, 6)])
    return {"repo": "project", "good": ids[0], "check": {"file": "total.py", "contains": "return 2"}}


def _blame_example(root):
    _history(root, [{"notes.txt": "first\nsecond\n"}, {"notes.txt": "first\nchanged\n"}])
    return {"repo": "project", "file": "notes.txt", "start": 1, "end": 2}


def _handoff_example(root):
    ids = _history(root, [{"a.txt": "one\n"}, {"a.txt": "two\n"}])
    return {"repo": "project", "refs": ["main"], "baseline": ids[0]}


_ONLY = "Reads a Git bundle or folder inside this job; never your own repositories, never a network."

TOOLS = [
    Tool(671, _checkout_run, _checkout_example, _checkout_check, scope="bounded",
         limits=_ONLY + " The checkout lives in the job folder and leaves with it. The branch is shared Git data.",
         aliases=("make a separate agent checkout",)),
    Tool(672, _patches_run, _patches_example, _patches_check, scope="bounded",
         limits=_ONLY + " Changed pairs are Git's best guess. Merge commits are left out.",
         aliases=("review a patch handoff",)),
    Tool(673, _boundary_run, _boundary_example, _boundary_check, scope="bounded",
         limits=_ONLY + " Checks read file text or your recorded results; project code is never run. "
                        "Assumes one break in a straight history.",
         aliases=("search for the regression boundary",)),
    Tool(674, _blame_run, _blame_example, _blame_check, scope="bounded",
         limits=_ONLY + " Attribution is a lead, not proof of cause.", aliases=("look up line history",)),
    Tool(675, _handoff_run, _handoff_example, _handoff_check, scope="bounded",
         limits=_ONLY + " Carries committed history only.", aliases=("prepare an offline repository handoff",)),
]
