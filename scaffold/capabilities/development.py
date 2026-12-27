"""HIVE-161–180. Local numeric software, using real artifacts and testable scope."""
from __future__ import annotations

import ast
import cProfile
import difflib
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
from statistics import median
import sys
from tempfile import TemporaryDirectory
import time
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .buildkit import build_native, isolated, native_source, offline_env
from .core import Blocked
from .formula import Rule, identifier, number
from .productivity_base import (entries, integer, key, load, read, records, report, require, source,
                                text, tools, write)

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
SPECS = {
    161: ("run a calculation script|write a numeric function", "Single-input integer expressions. HIVE interprets a closed grammar without shell or file access."),
    162: ("edit a function|navigate source", "Locate one function in a selected Python file and replace its numeric rule. Changes are a separate copy and diff."),
    163: ("compile a native tool|build a native calculator", "Build a fixed multiply-and-add CLI using the installed host Go SDK. Arbitrary compilation is disabled."),
    164: ("make a local Git history|show a Git diff", "Export two text revisions as a Git bundle, a patch and a history record. Uses a private scratch repository or a fixed two-commit export on Linux without Git. No existing checkout is opened."),
    165: ("format code|lint a function", "One pure numeric Python function. Checks normalized formatting, argument usage and output parity."),
    166: ("lock my software dependencies|build a dependency lock", "Hash-locked private source bundles for supplied single-function modules. No external package manager or runtime installation."),
    167: ("run unit tests|test a numeric function", "Check explicit numeric input and expected-output cases. Does not execute project scripts."),
    168: ("debug a function|inspect a breakpoint", "Break at the return statement of a pure numeric function. Produces variables, stack and selected branches."),
    169: ("profile a function|measure execution speed", "CPU profile and size of the local function and its results. No host process inspection or retained heap profiling."),
    170: ("measure code coverage|find uncovered branches", "Return and two-way conditional coverage for one numeric rule."),
    171: ("package a library|build a reusable module", "Portable source package for one verified numeric function, independently imported in a clean local interpreter."),
    172: ("generate a function|implement a formula", "Integer formulas with explicit examples. No holdout evaluation or unconstrained source generation."),
    173: ("explain a stack trace|fix a division error", "Reproduce and repair a selected zero-divisor failure by returning an explicit fallback on zero."),
    174: ("generate unit tests|write tests for a formula", "Numeric cases plus a mutation check and portable unittest source."),
    175: ("refactor a function|rename a parameter", "Rename the argument of an integer function while checking behavior and preserving its public function name."),
    176: ("optimize a loop|optimize a lookup", "Compare a repeated linear lookup against an indexed implementation, with paired local timings."),
    177: ("audit dependency versions|review package advisories", "Defensive matching against a supplied advisory list and local replacement digest. No external scanning or system changes."),
    178: ("combine two functions|build a two step utility", "Compose two integer functions into independent modules and smoke-test the integrated package."),
    179: ("migrate a legacy function|split a utility into modules", "Migrate a single numeric module to a package, compare all supplied examples and include rollback source."),
    180: ("build a calculator release|turn a formula into an app", "Package a specified numeric utility with user checks, help and reproducible source. Requires a precise formula and cases."),
}


def _inputs(d):
    return [number(x) for x in entries(d["inputs"], 128)]


def _rule(d, root):
    return Rule(read(root, d["source"]))


def _archive(files):
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as z:
        for name, data in sorted(files.items()):
            z.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    return out.getvalue()


def _sha(data):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def _diff(old, new):
    return "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                        fromfile="before.py", tofile="after.py"))


def _portable_history():
    return sys.platform == "linux" and not Path("/usr/bin/git").is_file()


def _history(d, root):
    if _portable_history():
        from .revision_bundle import export
        bundle, patch, info = export(read(root, d["before"]), read(root, d["after"]))
        return {"files": [write(root, "changes.bundle", bundle), write(root, "changes.diff", patch),
                          report(root, "history", info)]}
    git = Path("C:/Program Files/Git/cmd/git.exe") if os.name == "nt" else Path("/usr/bin/git")
    if not git.is_file():
        raise Blocked("Install the approved Git client to compare and commit two revisions.")
    original, edit = read(root, d["before"]), read(root, d["after"])
    require(original != edit and max(len(original), len(edit)) <= 200000)
    with TemporaryDirectory(prefix="hive-versions-", dir=root) as tmp:
        folder = Path(tmp).resolve()
        project = folder / "job"
        project.mkdir()
        empty = folder / "empty"
        empty.mkdir()
        env = offline_env(folder)
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
                   GIT_CEILING_DIRECTORIES=str(folder), GIT_ATTR_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="",
                   GIT_AUTHOR_NAME="HIVE local", GIT_AUTHOR_EMAIL="local@example.invalid",
                   GIT_COMMITTER_NAME="HIVE local", GIT_COMMITTER_EMAIL="local@example.invalid")

        def run(*args):
            result = isolated([git, "-c", "core.hooksPath=" + str(empty), "-c", "core.autocrlf=false",
                               "-c", "commit.gpgSign=false", *args], project, env)
            if result.returncode:
                raise Blocked("The local Git installation could not complete the scratch history.")
            return result.stdout

        run("init", "-b", "main", "--template=" + str(empty))
        for i, content in enumerate((original, edit)):
            if i:
                run("switch", "-c", "revision")
            (project / "draft.txt").write_bytes(content.encode())
            run("add", "--", "draft.txt")
            run("commit", "-m", "Revision" if i else "Original")
        head = run("rev-parse", "HEAD").decode().strip()
        require(run("show", "main:draft.txt") == original.encode() and run("show", "HEAD:draft.txt") == edit.encode())
        require(run("branch", "--show-current").strip() == b"revision" and run("status", "--porcelain") == b"")
        run("bundle", "create", "changes.bundle", "main", "revision")
        run("bundle", "verify", "changes.bundle")
        return {"files": [write(root, "changes.bundle", (project / "changes.bundle").read_bytes()),
                          write(root, "changes.diff", run("diff", "main..revision", "--", "draft.txt")),
                          report(root, "history", dict(branch="revision", head=head,
                                 base=run("rev-parse", "main").decode().strip(),
                                 before=_sha(original), after=_sha(edit)))]}


_CLI = '''"""Run the checked local calculator or repeat its supplied examples."""
import argparse
import json
from pathlib import Path
from package import solve


def main():
    parser = argparse.ArgumentParser(description="Calculate one value with the bundled rule.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("value", type=int, nargs="?", help="integer from -1000000 to 1000000")
    group.add_argument("--check", action="store_true", help="repeat the supplied test cases")
    args = parser.parse_args()
    try:
        if args.check:
            cases = json.loads(Path(__file__).with_name("tests.json").read_text(encoding="utf-8"))
            for i, case in enumerate(cases, 1):
                if solve(case["x"]) != case["expected"]:
                    parser.error(f"test {i} failed")
            print(f"{len(cases)} tests passed")
        else:
            if not -1000000 <= args.value <= 1000000:
                parser.error("the input must be between -1000000 and 1000000")
            print(solve(args.value))
    except ArithmeticError:
        parser.error("the rule is undefined for this input")


if __name__ == "__main__":
    main()
'''


def _release_files(rule, d):
    rows = _tests(rule, d["tests"])
    cases = [{"x": row["input"], "expected": row["expected"]} for row in rows]
    return {
        "main.py": _CLI,
        "tests.json": json.dumps(cases, indent=2) + "\n",
        "README.txt": (text(d["brief"], 300) + "\n\nUnzip the package. Use Python 3.11 or newer.\n"
                       "Run python main.py --check to repeat the supplied cases.\n"
                       "Run python main.py --help for usage and the permitted integer range.\n"
                       f"Try python main.py {cases[0]['x']} to obtain {cases[0]['expected']}.\n"
                       "Only supplied cases have been tested. Other inputs can have undefined results.\n"),
    }


def _smoke(files, inputs, expected, root):
    # Callers construct every byte from typed, re-serialized Rule nodes or literal
    # HIVE templates. User modules, filenames, manifests and flags are never executed.
    require(list(map(number, inputs)) == inputs)
    with TemporaryDirectory(prefix="hive-check-", dir=root) as tmp:
        folder = Path(tmp).resolve()
        for name, content in files.items():
            if name == "README.txt":
                continue
            require(name == "tests.json" or re.fullmatch(r"(?:package/)?[a-z0-9_]+\.py", name))
            path = folder / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(content, encoding="ascii", newline="\n")
        check = ("import sys,json\nsys.path.insert(0, sys.argv[1])\nfrom package import solve\n"
                 "print(json.dumps([solve(x) for x in json.load(sys.stdin)]))")
        env = offline_env(folder)
        proc = isolated([sys.executable, "-I", "-B", "-S", "-c", check, folder],
                        folder, env, data=json.dumps(inputs).encode("ascii"))
        require(proc.returncode == 0 and json.loads(proc.stdout) == expected, "Package import check failed.")
        if "main.py" in files:
            # Run only the fixed HIVE entry point against the regenerated package.
            require(files["main.py"] == _CLI)
            command = [sys.executable, "-I", "-B", "-S", "-c",
                       "import sys;sys.path.insert(0,sys.argv.pop(1));from main import main;main()", folder]
            for flag, marker in (("--help", b"--check"), ("--check", b"tests passed")):
                trial = isolated([*command, flag], folder, env)
                require(trial.returncode == 0 and marker in trial.stdout, "Calculator self-test failed.")
            trial = isolated([*command, "1000001"], folder, env)
            require(trial.returncode == 2 and b"between" in trial.stderr, "Input limit check failed.")


def _lock(d, root):
    pinned = {}
    bundle = {}
    for row in records(d["modules"], "name version source license sha256", 20, unique="name"):
        name = identifier(row["name"])
        version = text(row["version"], 32)
        require(re.fullmatch(r"\d+\.\d+\.\d+", version))
        src = read(root, row["source"])
        require(row["sha256"] == _sha(src), "Source differs from the declared pin.")
        license_name = text(row["license"], 48)
        module = Rule(src)
        clean = module.code()
        bundle[name + ".py"] = clean
        pinned[name] = dict(version=version, source_sha256=row["sha256"], artifact_sha256=_sha(clean),
                            license=license_name, exported=module.name)
    return {"files": [write(root, "modules.zip", _archive(bundle)), report(root, "modules.lock", pinned)]}


def _tests(rule, cases):
    checks = rule.cases(cases)
    require(all(t["passed"] for t in checks), "Generated code differs from a supplied expected output.")
    return checks


def _software(n, d, root):
    rule = Rule.build(d["name"], d["expression"]) if n in (172, 174, 178, 180) else _rule(d, root)
    code = rule.code()
    if n == 162:
        require(identifier(d["symbol"]) == rule.name)
        updated = Rule.build(rule.name, d["replacement"]).code(arg=rule.arg)
        before = read(root, d["source"])
        require(code != updated)
        return {"files": [write(root, "after.py", updated), write(root, "revision.diff", _diff(before, updated)),
                          report(root, "location", {"symbol": rule.name, "return_line": rule.line})]}
    if n == 167:
        rows = rule.cases(d["tests"])
        return {"files": [report(root, "tests", dict(cases=rows, exit_code=int(any(not r["passed"] for r in rows))))]}
    if n == 168:
        require(integer(d["line"], 1, 4096) == rule.line, "Choose the return line.")
        x, selected = number(d["x"]), []
        y = rule.run(x, selected)
        return {"files": [report(root, "debug", dict(stack=[rule.name], line=rule.line, locals={rule.arg: x},
                                                      returned=y, branches=selected))]}
    if n == 173:
        trace = text(d["trace"], 2048, multiline=True)
        require("ZeroDivisionError" in trace and rule.name in trace and number(d["input"]) == 0)
        try:
            rule.run(0)
        except ZeroDivisionError:
            pass
        else:
            raise ValueError("The supplied failure did not reproduce.")
        fixed = Rule.build(rule.name, f"{number(d['fallback'])} if x == 0 else ({ast.unparse(Rule(rule.code(arg='x')).node)})")
        cases = _inputs(d)
        require(0 in cases and any(cases))
        require(all(fixed.run(x) == rule.run(x) for x in cases if x != 0))
        return {"files": [write(root, "fixed.py", fixed.code(arg=rule.arg)),
                          report(root, "repair", dict(reason="Dividing by zero raises ZeroDivisionError.",
                                 failing_input=0, results=fixed.results(cases)))]}
    if n in (172, 174):
        checks = _tests(rule, d["tests"])
        tests = ["import unittest", f"from rule import {rule.name} as solve", "", "class NumericTests(unittest.TestCase):"]
        for i, case in enumerate(checks):
            tests += [f"    def test_{i}(self):", f"        self.assertEqual(solve({case['input']}), {case['expected']})"]
        tests += ["", "if __name__ == '__main__':", "    unittest.main()", ""]
        files = [write(root, "rule.py", code), write(root, "test_rule.py", "\n".join(tests))]
        if n == 174:
            mutant = Rule.build(rule.name, f"({ast.unparse(rule.node)}) + 1")
            caught = sum(not v["passed"] for v in mutant.cases(d["tests"]))
            require(caught)
            files.append(report(root, "mutation", {"cases": len(checks), "caught": caught, "change": "output + 1"}))
        return {"files": files}
    xs = _inputs(d)
    results = rule.results(xs)
    if n == 165:
        used = any(isinstance(v, ast.Name) for v in ast.walk(rule.node))
        return {"files": [write(root, "formatted.py", code),
                          report(root, "lint", {"changed": read(root, d["source"]) != code,
                                               "unused_argument": not used, "values": results})]}
    if n == 169:
        profiler = cProfile.Profile()
        samples = []
        profiler.enable()
        for _ in range(5):
            start = time.perf_counter_ns()
            values = rule.results(xs)
            samples.append(time.perf_counter_ns() - start)
        profiler.disable()
        entries_ = [dict(function=row.code.co_name, ns=int(row.totaltime * 1e9), calls=row.callcount)
                    for row in profiler.getstats() if hasattr(row.code, "co_name")]
        return {"files": [report(root, "profile", dict(median_ns=median(samples), samples=samples,
                            result_bytes=sys.getsizeof(values) + sum(map(sys.getsizeof, values)),
                            code_bytes=len(code.encode()), calls=sorted(entries_, key=lambda r: -r["ns"])[:8]))]}
    if n == 170:
        hit = set()
        for x in xs:
            branches = []
            rule.run(x, branches)
            hit.update(branches)
        require(rule.conditions == 1, "Select one conditional expression for this coverage report.")
        return {"files": [report(root, "coverage", dict(taken=sorted(hit), hit=len(hit),
                           missed=2-len(hit), branches=2, number_of_tests=len(xs)))]}
    if n == 175:
        arg = identifier(d["new_argument"])
        require(arg != rule.arg)
        updated = rule.code(arg=arg)
        require(Rule(updated).results(xs) == results)
        return {"files": [write(root, "refactored.py", updated), write(root, "change.diff", _diff(code, updated))]}
    require(n in (171, 178, 179, 180))
    package = {"package/rule.py": code, "package/__init__.py": f"from .rule import {rule.name} as solve\n"}
    if n == 178:
        second = Rule.build("finish", d["then"])
        package["package/second.py"] = second.code()
        package["package/__init__.py"] = (f"from .rule import {rule.name} as first\nfrom .second import finish\n"
                                          "\ndef solve(x):\n    return finish(first(x))\n")
        results = second.results(results)
    if n == 180:
        package.update(_release_files(rule, d))
    _smoke(package, xs, results, root)
    if n == 179:
        package["rollback/legacy.py"] = read(root, d["source"])
    return {"files": [write(root, "package.zip", _archive(package)), report(root, "smoke", dict(inputs=xs, actual=results))]}


def _timings(d):
    data = [number(x) for x in entries(d["values"], 4096)]
    queries = [number(x) for x in entries(d["queries"], 1024)]
    require(len(queries) * len(data) <= 2_000_000)
    def baseline():
        return [q in data for q in queries]
    def optimized():
        index = set(data)
        return [q in index for q in queries]
    samples = [[], []]
    expected = baseline()
    for i in range(8):
        for j in (i % 2, (i+1) % 2):
            start = time.perf_counter_ns()
            result = (baseline, optimized)[j]()
            samples[j].append(time.perf_counter_ns() - start)
            require(result == expected)
    return dict(before_ns=samples[0], after_ns=samples[1], matched=expected,
                improvement=median(samples[0]) > median(samples[1]))


def _declared_settings(n, d, root):
    """Allow selected manifests for pinned modules and local advisory checks only."""
    if n not in (166, 177) or "manifest" not in d:
        return d
    require(set(d) == {"manifest"} and Path(d["manifest"]).suffix.lower() == ".json")
    config = load(root, d["manifest"])
    keys = {"modules"} if n == 166 else {"dependencies", "advisories"}
    require(type(config) is dict and set(config) == keys)
    return config


def operation(n, d, root):
    d = _declared_settings(n, d, root)
    if n == 161:
        rule = Rule.build(d["name"], d["expression"])
        return {"files": [write(root, "function.py", rule.code()),
                          report(root, "run", dict(inputs=_inputs(d), values=rule.results(_inputs(d))))]}
    if n == 163:
        binary, script, output = build_native(d["multiplier"], d["offset"], root=root)
        return {"files": [write(root, "utility.exe" if os.name == "nt" else "utility", binary),
                          write(root, "main.go", script), report(root, "smoke", dict(x=17, value=output, sha256=_sha(binary)))]}
    if n == 164:
        return _history(d, root)
    if n == 166:
        return _lock(d, root)
    if n == 176:
        stats = _timings(d)
        code = "def contains(values, queries):\n    index = set(values)\n    return [q in index for q in queries]\n"
        return {"files": [report(root, "measurements", stats), write(root, "indexed.py", code)]}
    if n == 177:
        deps = records(d["dependencies"], "name version", 100, unique="name")
        issues = records(d["advisories"], "id name affected fixed", 100, unique="id")
        adjusted, decisions = [], []
        for dep in deps:
            name = key(dep["name"])
            ver = text(dep["version"], 40)
            for issue in issues:
                if name != issue["name"] or ver not in entries(issue["affected"], 64):
                    continue
                fix = text(issue["fixed"], 40)
                require(fix not in issue["affected"])
                artifact = source(root, issue["replacement"])
                require(_sha(artifact.read_bytes()) == issue["sha256"])
                candidate = Rule(read(root, issue["replacement"]))
                checks = _tests(candidate, issue["tests"])
                decisions.append(dict(issue=key(issue["id"]), name=name, previous=ver,
                                      version=fix, sha256=issue["sha256"], checks=len(checks)))
                ver = fix
            require(not any(name == a["name"] and ver in a["affected"] for a in issues))
            adjusted.append(dict(name=name, version=ver))
        return {"files": [report(root, "proposal", dict(dependencies=adjusted, matching=decisions))]}
    return _software(n, d, root)


def verify(n, d, out, root):
    d = _declared_settings(n, d, root)
    names = out["files"]
    first = names[0]
    if n == 161:
        result = load(root, "run.json")
        rule = Rule(read(root, first))
        return (rule.name == d["name"] and result["inputs"] == _inputs(d)
                and result["values"] == rule.results(_inputs(d)))
    if n == 162:
        rule = Rule(read(root, first))
        return (rule.name == d["symbol"] and load(root, "location.json")["return_line"] == _rule(d, root).line
                and rule.code(arg="x") == Rule.build(d["symbol"], d["replacement"]).code()
                and read(root, "revision.diff") == _diff(read(root, d["source"]), read(root, first)))
    if n == 163:
        binary = source(root, first).read_bytes()
        smoke = load(root, "smoke.json")
        return (binary.startswith(b"MZ" if os.name == "nt" else b"\x7fELF")
                and read(root, "main.go") == native_source(d["multiplier"], d["offset"])
                and smoke == dict(sha256=_sha(binary), x=17, value=d["multiplier"]*17 + d["offset"]))
    if n == 164:
        info = load(root, "history.json")
        if _portable_history():
            from .revision_bundle import export
            if type(info.get("timestamp")) is not int:
                return False
            expected = export(read(root, d["before"]), read(root, d["after"]), timestamp=info["timestamp"])
            return (out["files"] == ["changes.bundle", "changes.diff", "history.json"]
                    and (source(root, first).read_bytes(), source(root, "changes.diff").read_bytes(), info) == expected)
        return (info["branch"] == "revision" and info["head"] != info["base"] and
                info["before"] == _sha(read(root, d["before"])) and info["after"] == _sha(read(root, d["after"]))
                and info["head"].encode() in source(root, first).read_bytes()[:1024]
                and "diff --git a/draft.txt b/draft.txt" in read(root, "changes.diff"))
    if n == 165:
        rule = Rule(read(root, first))
        return (rule.code() == read(root, first) and load(root, "lint.json")["values"] == rule.results(_inputs(d))
                == _rule(d, root).results(_inputs(d)))
    if n == 166:
        lock = load(root, "modules.lock.json")
        with ZipFile(source(root, first)) as z:
            return set(lock) == {a["name"] for a in d["modules"]} and all(
                row["sha256"] == lock[row["name"]]["source_sha256"] and
                _sha(z.read(row["name"]+".py")) == lock[row["name"]]["artifact_sha256"] and
                lock[row["name"]]["license"] == row["license"] for row in d["modules"])
    if n == 167:
        data = load(root, first)
        return data["cases"] == _rule(d, root).cases(d["tests"]) and data["exit_code"] == int(
            any(not item["passed"] for item in data["cases"]))
    if n == 168:
        data = load(root, first)
        function = _rule(d, root)
        return (data["stack"] == [function.name] and data["line"] == d["line"] and
                data["returned"] == function.run(d["x"]) and data["locals"] == {function.arg: d["x"]})
    if n == 169:
        data = load(root, first)
        return (data["median_ns"] == median(data["samples"]) and len(data["samples"]) == 5 and
                data["result_bytes"] > 0 and any(k["function"] == "evaluate" for k in data["calls"]))
    if n == 170:
        row = load(root, first)
        rule = _rule(d, root)
        seen = []
        for x in _inputs(d):
            rule.run(x, seen)
        return row["hit"] + row["missed"] == 2 and row["taken"] == [list(t) for t in sorted(set(seen))]
    if n in (171, 178, 179, 180):
        with ZipFile(source(root, first)) as z:
            checked = load(root, "smoke.json")
            content = z.read("package/rule.py").decode()
            rule = Rule(content)
            values = rule.results(_inputs(d))
            if n == 178:
                values = Rule(z.read("package/second.py").decode()).results(values)
            if n == 179 and z.read("rollback/legacy.py").decode() != read(root, d["source"]):
                return False
            if n == 180:
                intended = Rule.build(d["name"], d["expression"])
                members = {"package/rule.py": intended.code(),
                           "package/__init__.py": f"from .rule import {intended.name} as solve\n",
                           **_release_files(intended, d)}
                if (len(z.namelist()) != len(members) or
                        any(z.read(name) != content.encode() for name, content in members.items())):
                    return False
            return (z.testzip() is None and b"solve" in z.read("package/__init__.py")
                    and checked == dict(inputs=_inputs(d), actual=values))
    if n in (172, 174):
        function = Rule(read(root, first))
        tree = ast.parse(read(root, "test_rule.py"))
        return (len([node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]) == len(d["tests"])
                and all(case["passed"] for case in function.cases(d["tests"]))
                and (n != 174 or load(root, "mutation.json")["caught"] == len(d["tests"])))
    if n == 173:
        fixed = Rule(read(root, first))
        return (fixed.run(0) == d["fallback"] and load(root, "repair.json")["results"] == fixed.results(_inputs(d))
                and all(fixed.run(x) == _rule(d, root).run(x) for x in _inputs(d) if x != 0))
    if n == 175:
        revised = Rule(read(root, first))
        return (revised.arg == d["new_argument"] and revised.name == _rule(d, root).name
                and revised.results(_inputs(d)) == _rule(d, root).results(_inputs(d)))
    if n == 176:
        stats = load(root, first)
        return (stats["matched"] == [n in d["values"] for n in d["queries"]]
                and stats["improvement"] == (median(stats["before_ns"]) > median(stats["after_ns"]))
                and len(stats["before_ns"]) == len(stats["after_ns"]) == 8 and
                bool(ast.parse(read(root, "indexed.py")).body))
    if n == 177:
        data = load(root, first)
        return (len(data["dependencies"]) == len(d["dependencies"]) and
                all(dep["version"] not in adv["affected"] for dep in data["dependencies"]
                    for adv in d["advisories"] if dep["name"] == adv["name"])
                and all(item["checks"] > 0 for item in data["matching"]))
    return False


def example(n, root):
    expression = "-x if x < 0 else x * 2 + 1"
    xs = [-4, 0, 12]
    cases = [{"x": -4, "expected": 4}, {"x": 0, "expected": 1}, {"x": 12, "expected": 25}]
    spec = dict(name="points", expression=expression, inputs=xs, tests=cases)
    if n in (161, 172, 174, 178, 180):
        return {**spec, **({178: {"then": "x + 10"}, 180: {"brief": "Score each item using the selected rule."}}.get(n, {}))}
    if n == 163:
        return {"multiplier": 3, "offset": -4}
    if n == 176:
        return {"values": list(range(800)), "queries": list(range(500, 900))}
    if n == 164:
        write(root, "before.txt", "A draft.\n")
        write(root, "after.txt", "A draft.\nReviewed.\n")
        return {"before": "before.txt", "after": "after.txt"}
    program = "def points(x):\n  return " + ("10 // x" if n == 173 else "-x if x<0 else x*2+1") + "\n"
    src = write(root, "policy.py", program)
    if n == 166:
        return {"modules": [dict(name="points", version="1.0.0", source=src, license="MIT", sha256=_sha(program))]}
    if n == 177:
        return {"dependencies": [dict(name="counter", version="1.0.0"), dict(name="notaffected", version="1.0.0")],
                "advisories": [dict(id="local-001", name="counter", affected=["1.0.0"], fixed="1.0.1",
                                    replacement=src, sha256=_sha(program), tests=cases)]}
    settings = {162: dict(symbol="points", replacement="x + 1"),
                167: dict(tests=cases + [{"x": 2, "expected": 999}]),
                168: dict(line=2, x=-4),
                173: dict(trace="In points\nZeroDivisionError: integer division or modulo by zero", input=0, fallback=-1),
                175: dict(new_argument="amount")}
    return dict(source=src, inputs=xs, **settings.get(n, {}))


TOOLS = tools(SPECS, operation, example, verify)
