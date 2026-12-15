"""W08 trusted Windows driver. Only the bound submit function handles requests.

Five closed operations over one reviewed Git pair. The isolated helper below
runs only the fixed ZIP smoke or W03 sensor, with private pipes and no CLI.
"""
import ast
import difflib
import hashlib
import hmac
import io
import json
import os
import re
import runpy
import stat
import subprocess
import sys
import zipfile
import zipimport
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import MappingProxyType

OPERATIONS = MappingProxyType(dict(system_probe="HIVE-501", git_inspect="HIVE-164",
                                   source_locate="HIVE-162", library_build="HIVE-171",
                                   test_regression="HIVE-167"))
_ARGUMENTS = dict(system_probe=("git_python",), git_inspect=("receipt_merge",),
                  source_locate=("write_once", "validate_text"), library_build=("receipt_effect",),
                  test_regression=("replay_and_conflict",))
_ROOT = Path("D:/hive-work/hx-resume-20261213/integration")
_LEDGER = _ROOT / "ledger/overseer"
_PACKET = _LEDGER / "packets/W08-TOOLS/a1"
_THIS = _ROOT / "scaffold/runner/tool_primitives.py"
_PY = Path("C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe")
_GIT = Path("C:/Program Files/Git/mingw64/bin/git.exe")
_WRAPPER = Path("C:/Program Files/Git/cmd/git.exe")
_PY_SHA = "5f7b89a612c9b8af1d6456cdfcd1dbe5ca630849e79aebced9bee9a6694952ec"
_GIT_SHA = "1a0043555d254618f2d56c936c3d9a1fbfb878bc878416a133c346bc7835eda9"
_WRAPPER_SHA = "7b7971dd13f0c3a284e538601f2f9770b3a87dfaccb5fb52d68141c67ed22364"
_POINTER = b"gitdir: D:/Plans/hexGenieOS/.git/worktrees/integration\n"
_PRIOR = "4c00967e87a87ce4ae0ec2e1d6af29be9cfdf494"
_SECOND = "10a35cc9de818b2418f08fb056730406d6f3d993"
_MERGE = "3b7f94fac0e037a74a08b2287929e246251d2780"
_BRANCH = "refs/heads/hx/next03-20261213"
_WRITER = "scaffold/durable/receipt_effect.py"
_BEFORE = "3711d8cf1512ad5ddd8256f8556fb64997c1847c2b4ae2e40f80e421e3f8dc0d"
_SOURCE = "bd6eb0425f2de148b1d4a194193fe6e898cfd603238df3469bcc4241d23676c8"
_ZIP = "62f73a8c4f477957464f5fcc75aae47a4f0663fbcabad85e6638f031838a2537"
_SENSOR = _ROOT / "scaffold/durable/regression_verifier.py"
_ADAPTER = "cda671303b7b6be981a523953841127081f27b5b1ba78cf81b15af8df8a4fbf9"
_POLICY = "w05-receipt-conflict-v1"
_CASE = "test_receipt_effect.Publication.test_replay_and_conflict"
_REPORTS = {"original": "a28dc3b209100a6a3ed67cdf5edbdaba22395187f80ae04afa4d090f77a19683",
            "repaired": "f0352e6afd90bafed5454f33431815c3b17f60696c30a039d3807168072e173d"}
_WORK = r"HX-[A-Z0-9][A-Z0-9_-]{0,70}"


def _require(ok):
    if not ok:
        raise ValueError


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _wire(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("ascii")


def _direct(path):
    for item in (*reversed(path.parents), path):
        _require(not item.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    _require(str(path.resolve(strict=True)) == str(path))


def _read(path, limit, links=1):
    _direct(path)
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit and info.st_nlink == links)
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    _require(len(data) == info.st_size)
    return data


def _guard():
    _require(str(Path(__file__)) == str(_THIS) and _read(_ROOT / ".git", 128) == _POINTER)
    _direct(_PACKET)
    for folder in (_ROOT, _LEDGER, _PACKET):
        try:
            (folder / "STOP").lstat()
        except FileNotFoundError:
            continue
        raise ValueError


def _package(raw):
    _require(len(raw) == 6033 and _sha(raw) == _ZIP)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        member, = archive.infolist()
        _require(member.filename == "receipt_effect.py" and member.compress_type == zipfile.ZIP_STORED
                 and member.file_size == 5901 and _sha(archive.read(member)) == _SOURCE)


def _smoke(folder, work_id, digest):
    path = folder / "receipt.zip"
    _require(folder.parent.parent == _PACKET and re.fullmatch("tools-[a-f0-9]{16}", folder.name)
             and list(folder.iterdir()) == [path] and re.fullmatch("[0-9a-f]{64}", digest))
    _package(_read(path, 6033))
    sys.path.insert(0, str(path))
    import receipt_effect as library

    origin = Path(library.__spec__.origin)
    _require(isinstance(library.__loader__, zipimport.zipimporter)
             and library.__loader__.archive == str(path) and origin == path / "receipt_effect.py"
             and library.__file__ == str(origin))
    sample = dict(work_id=work_id, input_digest=digest, status="NOT_RUN", routes_used=["stub"],
                  usage={}, verdict={})
    text = library.canonical(sample)
    good, bad = (library.validate_text(text, target) for target in (work_id, work_id + "-other"))
    _require(good[2] == bad[2] == sample)
    return dict(origin=origin.relative_to(folder).as_posix(), canonical=_sha(text.encode()),
                current=good[:2], mismatch=bad[:2], size=path.stat().st_size, sha256=_sha(_read(path, 6033)))


def _sensor():
    _require(_sha(_read(_SENSOR, 32768)) == _ADAPTER
             and _sha(_read(_WRAPPER, 65536, 2)) == _WRAPPER_SHA)


def _child():
    _guard()
    _require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and len(sys.argv) == 1
             and str(Path(sys.executable)) == str(_PY) and _sha(_read(_PY, 1048576)) == _PY_SHA)
    raw = sys.stdin.buffer.read(4097)
    _require(0 < len(raw) <= 4096)
    work_id, data = json.loads(raw)
    _require(re.fullmatch(_WORK, work_id))
    if Path.cwd() != _ROOT:
        sys.stdout.buffer.write(_wire(_smoke(Path.cwd(), work_id, data)))
        return
    key_hex, nonce, prior = data
    key = bytes.fromhex(key_hex)
    _require(len(key) == 32 and re.fullmatch("[0-9a-f]{64}", nonce))
    _sensor()
    verifier = runpy.run_path(str(_SENSOR))
    job = dict(work_id=work_id, route="HIVE-167", version="1", artifact="w05-receipt-writer",
               revision=_MERGE, oracle=_CASE)
    out = dict(sha256=_SOURCE)
    options = dict(policy=_POLICY, binding_key=key)
    if prior is None:
        proof = verifier["verify"](job, out, **options)
        _require(proof and proof["passed"] is True)
    else:
        _require(verifier["replay"](prior, job, out, **options) is True)
        proof = prior
    _sensor()
    # Authenticate this invocation, including a fresh nonce on replay.
    body = _wire(proof)
    sys.stdout.buffer.write(hmac.digest(key, raw + body, "sha256") + body)


if __name__ == "__main__":
    try:
        _child()
    except BaseException:
        raise SystemExit(2) from None
    raise SystemExit(0)


from scaffold.runner import file_primitives as files, stage_receipt as stage

_LOADED = _sha(_read(_THIS, 32768))


def _exchange(process, *, payload=b"", timeout=5):
    """Cap reads at the pipes. A blocked producer cannot extend its deadline."""
    def feed():
        with process.stdin as stream:
            stream.write(payload)

    with process, ThreadPoolExecutor(3) as pool:
        try:
            stdout = pool.submit(process.stdout.read, 8193)
            stderr = pool.submit(process.stderr.read, 1)
            writer = pool.submit(feed)
            status = process.wait(timeout=timeout)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
        writer.result()
        data = stdout.result()
        _require(type(status) is int and status == 0 and not stderr.result() and len(data) <= 8192)
        return data


_PIPES = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _git(live, *args):
    def read(cmd):
        _guard()
        _require(_sha(_read(_GIT, 5_000_000, 4)) == _GIT_SHA)
        env = dict(SystemRoot=r"C:\Windows", GIT_CONFIG_GLOBAL="NUL", GIT_CONFIG_NOSYSTEM="1",
                   GIT_ATTR_NOSYSTEM="1", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="",
                   GIT_TERMINAL_PROMPT="0", GIT_CEILING_DIRECTORIES=str(_ROOT.parent))
        argv = [_GIT, "--no-optional-locks", "--no-replace-objects", "--no-pager",
                "-c", "core.fsmonitor=false", "-c", "core.hooksPath=NUL", *cmd]
        live()
        return _exchange(subprocess.Popen(argv, cwd=_ROOT, env=env, **_PIPES))

    root = read(("rev-parse", "--show-toplevel", "--absolute-git-dir", "--git-common-dir"))
    _require(root == _ROOT.as_posix().encode() + b"\n" + _POINTER[8:] + b"D:/Plans/hexGenieOS/.git\n")
    if args:
        return read(args)


def _python_pins():
    _require(_sha(_read(_PY, 1048576)) == _PY_SHA and _sha(_read(_THIS, 32768)) == _LOADED)


def _python(live, folder, payload=b""):
    _guard()
    _python_pins()
    _require(len(payload) <= 4096)
    argv = [_PY, "-IB", "-S", _THIS if payload else "--version"]
    live()
    return _exchange(subprocess.Popen(argv, env=dict(SystemRoot=r"C:\Windows"), cwd=folder, **_PIPES),
                     payload=payload, timeout=50 if folder == _ROOT else 5)


def _probe(live, directory):
    git = _git(live, "--version")
    _require(git == b"git version 2.55.0.windows.3\n")
    python = _python(live, directory)
    _require(python == b"Python 3.11.9\r\n")
    return dict(git=[git.decode().strip(), _GIT_SHA], python=[python.decode().strip(), _PY_SHA])


def _history(live):
    parents = _git(live, "rev-list", "--parents", "-n", "1", _MERGE)
    _require(parents == f"{_MERGE} {_PRIOR} {_SECOND}\n".encode())
    _require(_git(live, "merge-base", "--is-ancestor", _MERGE, _BRANCH) == b"")
    changes = _git(live, "diff-tree", "--no-commit-id", "--no-renames", "--name-status", "-r", _PRIOR, _MERGE)
    _require(changes == (b"A\tdocs/RECEIPT_RECONCILIATION.md\nM\tscaffold/durable/receipt_effect.py\n"
                         b"A\tscaffold/durable/test_receipt_effect.py\n"))
    commit, *pair = parents.decode().split()
    return dict(merge=commit, parents=pair, ancestor_of=_BRANCH,
                changes=[line.split("\t") for line in changes.decode().splitlines()])


def _blob(live, prior=False):
    revision, pin = (_PRIOR, _BEFORE) if prior else (_MERGE, _SOURCE)
    raw = _git(live, "cat-file", "blob", revision + ":" + _WRITER)
    _require(_sha(raw) == pin)
    return raw


def _locate(live, symbol):
    def locate(raw):
        node, = (n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name == symbol)
        return [node.lineno, node.end_lineno], raw.decode("ascii").splitlines(True)[node.lineno - 1:node.end_lineno]

    before, old = locate(_blob(live, prior=True))
    after, new = locate(_blob(live))
    diff = list(difflib.unified_diff(old, new, "prior", "fixed"))
    return dict(path=_WRITER, symbol=symbol, before=before, after=after,
                added=sum(s.startswith("+") for s in diff[2:]), removed=sum(s.startswith("-") for s in diff[2:]),
                diff_sha256=_sha("".join(diff).encode("ascii")))


def _build(source):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr(zipfile.ZipInfo("receipt_effect.py"), source)
    return archive.getvalue()


def _library(live, directory, grant):
    raw = _build(_blob(live))
    _package(raw)
    path = directory / "receipt.zip"
    live()
    parent = stage._directory(directory)
    created = None
    try:
        with path.open("xb") as stream:
            created = os.fstat(stream.fileno())
            _require(stream.write(raw) == len(raw))
        _require(os.path.samestat(created, path.lstat()) and _read(path, 6033) == raw)
        data = _python(live, directory, _wire([grant.work_id, grant.input_digest]))
        _require(_read(path, 6033) == raw)
    finally:
        # Preserve a replacement even if it has identical bytes.
        if created is not None:
            _require(os.path.samestat(parent, stage._directory(directory)) and os.path.samestat(created, path.lstat()))
            identity = files._regular(path, 6033)
            _require(raw.startswith(files._read(path, identity)))
            path.unlink()
    canonical = json.dumps(dict(input_digest=grant.input_digest, routes_used=["stub"], status="NOT_RUN",
                                usage={}, verdict={}, work_id=grant.work_id), indent=2, sort_keys=True)
    _require(data == _wire(dict(origin="receipt.zip/receipt_effect.py", canonical=_sha(canonical.encode()),
                                current=[True, "ok"], mismatch=[False, "work_id mismatch"], size=6033, sha256=_ZIP)))
    return json.loads(data)


def _evidence(body):
    """W03 owns the verdict. Reconcile the sensor and both pinned report digests."""
    proof = json.loads(body)
    _require(body == _wire(proof))
    for field in ("binding", "challenge"):
        _require(re.fullmatch("[0-9a-f]{64}", proof.pop(field)))
    for name, expected in _REPORTS.items():
        report = proof[name].copy()
        code = report.pop("exit")
        _require(type(code) is int and code == int(name == "original")
                 and report.pop("report_sha256") == _sha(_wire(report)) == expected)
    _require(_wire(proof) == _wire(dict(route="HIVE-167", policy=_POLICY, revision=_MERGE,
                                         adapter=_ADAPTER, original=proof["original"],
                                         repaired=proof["repaired"], passed=True)))
    return proof


def _regression(live, grant, key, prior):
    _sensor()
    _git(live)
    previous = json.loads(prior) if prior is not None else None
    payload = _wire([grant.work_id, [key.hex(), os.urandom(32).hex(), previous]])
    response = _python(live, _ROOT, payload)
    body = response[32:]
    _require(hmac.compare_digest(response[:32], hmac.digest(key, payload + body, "sha256"))
             and (prior is None or body == prior))
    return _evidence(body), body


def input_digest(directory, request):
    """Trusted driver only, computed from its own independent approval."""
    return _sha(_wire(dict(scope=directory.name, request=request)))


class ToolHost(files.FileHost):
    """Retain the existing W04 receipt and file bindings, including their policy owner."""

    def bind_tools(self, *, directory: Path, grant: stage.Grant, argument: str):
        try:
            _guard()
            _require(self._root.parent == _PACKET and type(directory) is type(self._root)
                     and str(directory.parent) == str(self._root) and re.fullmatch("tools-[0-9a-f]{16}", directory.name)
                     and type(grant) is stage.Grant and grant.vault_ref is None
                     and type(grant.destination) is type(directory)
                     and str(grant.destination) == str(directory / "result")
                     and type(grant.work_id) is str and re.fullmatch(_WORK, grant.work_id)
                     and type(grant.operation) is str and grant.operation in OPERATIONS
                     and type(argument) is str and argument in _ARGUMENTS[grant.operation])
            op = grant.operation
            approved = dict(work_id=grant.work_id, operation=op, capability=OPERATIONS[op], argument=argument)
            _require(type(grant.input_digest) is str and grant.input_digest == input_digest(directory, approved))
            self._check(grant)
            original = stage._directory(directory)
            _direct(directory)
            _require(not any(directory.iterdir()))
        except Exception:
            raise ValueError("invalid tool binding") from None

        key = os.urandom(32)
        prior = None

        def live():
            _guard()
            _require(os.path.samestat(original, stage._directory(directory)))
            self._check(grant)

        def submit(request):
            nonlocal prior
            try:
                _require(files._matches(request, approved))
                live()
                _require(not any(directory.iterdir()))
                self._permit(grant)
                live()
                _require(not any(directory.iterdir()))
                if op in ("system_probe", "library_build", "test_regression"):
                    _python_pins()
                match op:
                    case "system_probe":
                        value = _probe(live, directory)
                    case "git_inspect":
                        value = _history(live)
                    case "source_locate":
                        value = _locate(live, argument)
                    case "library_build":
                        value = _library(live, directory, grant)
                    case "test_regression":
                        value, body = _regression(live, grant, key, prior)
                    case _:
                        raise ValueError
                live()
                _require(not any(directory.iterdir()))
                if op == "test_regression":
                    prior = body
                return files.Result(OPERATIONS[op], op, _wire(value))
            except Exception:
                return "denied"

        return submit
