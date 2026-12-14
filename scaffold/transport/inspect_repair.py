"""Unregistered Inspect adapter for a trusted, per-sample Docker lease.

No engine discovery, container creation, host execution or global changes.
The trusted caller supplies an async context manager yielding (connector, cid)
and must tear down the whole sample even when an exec has already aborted it.
"""
import asyncio
from contextlib import AsyncExitStack
from threading import Event

from anyio import CancelScope
from inspect_ai.util import ExecResult, SandboxEnvironment, SandboxUserUnsupportedError

from exec_core import ExecCore, Failed, Limits, Rejected


IMAGE = "docker.io/library/python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34"
FILES = ("/workspace/module.py", "/workspace/test_hidden.py", "/workspace/test_public.py")
COMMANDS = [
    ["python", "-B", "-I", "-c",
     f"import sys; sys.path.insert(0,'/workspace'); exec(open('{path}').read())"]
    for path in FILES[1:]
]

# Constants run inside the pinned container. No filenames or data in shell text.
# Refuse links, non-regular files and oversized/truncated input. The read marker
# distinguishes an empty file from successful HTTP upgrade with lost output.
_WRITE = """import os,sys
data=sys.stdin.buffer.read(1048577)
if len(data)!=int(sys.argv[2]): sys.exit(2)
path=sys.argv[1]
try: os.unlink(path)
except FileNotFoundError: pass
with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
    f.write(data)
"""
_READ = """import os,sys,stat
with os.fdopen(os.open(sys.argv[1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
    s=os.fstat(f.fileno())
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1: sys.exit(2)
    data=f.read(1048577)
    if len(data)>1048576: sys.exit(3)
    sys.stdout.buffer.write(b'R'+data)
"""


def repair_provider(acquire):
    """Bind once in a trusted harness. Metadata cannot select a container."""

    class RepairSandbox(SandboxEnvironment):
        @classmethod
        def default_concurrency(cls):
            return 1

        @classmethod
        async def sample_init(cls, task_name, config, metadata):
            if task_name != "hive_repair" or config is not None:
                raise Rejected("sample_scope")
            sb = cls()
            sb.lock = asyncio.Lock()
            sb.closed = False
            sb._release = asyncio.Event()
            ready = asyncio.Event()
            sb._owner = asyncio.create_task(sb._hold_lease(ready))
            try:
                await ready.wait()
                if sb._owner.done():
                    sb._owner.result()  # entry failed
                sb.connect, sb.cid = sb._binding
                # Validate the identifier before handing the environment to Inspect.
                ExecCore(sb.connect, sb.cid, IMAGE)
                return {"default": sb}
            except BaseException as exc:
                # Only interrupt an unfinished entry. Keep AnyIO's cancellation tag.
                if not ready.is_set():
                    sb._owner.cancel(exc.args[0] if exc.args else None)
                await sb._close(exc if isinstance(exc, asyncio.CancelledError) else None)
                raise

        async def _hold_lease(self, ready):
            # Context managers (including AnyIO scopes) can require task affinity.
            stack = AsyncExitStack()
            try:
                self._binding = await stack.enter_async_context(acquire())
            finally:
                ready.set()
            try:
                await self._release.wait()
            finally:
                async with self.lock:
                    await stack.aclose()

        @classmethod
        async def sample_cleanup(cls, task_name, config, environments, interrupted):
            await environments["default"]._close()

        async def _close(self, cancelled=None):
            self.closed = True
            self._release.set()
            with CancelScope(shield=True):
                while not self._owner.done():
                    try:
                        await asyncio.shield(self._owner)
                    except asyncio.CancelledError as exc:
                        cancelled = cancelled or exc
                # Every waiter observes teardown failure before pending cancellation.
                self._owner.result()
            if cancelled:
                raise cancelled

        async def _run(self, cmd, stdin=None, timeout=5):
            if self.closed:
                raise Rejected("sample_closed")
            core = ExecCore(self.connect, self.cid, IMAGE, Limits(wall_seconds=timeout))
            stop = Event()
            worker = asyncio.create_task(asyncio.to_thread(core.run, cmd, stdin=stdin, cancel=stop))
            try:
                return await asyncio.shield(worker)
            except asyncio.CancelledError:
                self.closed = True
                stop.set()
                # AnyIO shields its scopes, but a native Task.cancel() can
                # still interrupt each await. Keep one join alive until exit.
                with CancelScope(shield=True):
                    joined = asyncio.gather(worker, return_exceptions=True)
                    while not joined.done():
                        try:
                            await asyncio.shield(joined)
                        except asyncio.CancelledError:
                            continue
                raise
            except Failed:
                self.closed = True
                raise

        async def exec(self, cmd, input=None, cwd=None, env=None, user=None,
                       timeout=None, timeout_retry=True, concurrency=True):
            if user is not None:
                raise SandboxUserUnsupportedError("fixed non-root user")
            if (type(cmd) is not list or cmd not in COMMANDS or input is not None or env or cwd not in (None, "/workspace")
                    or timeout is not None and (type(timeout) is not int or not 1 <= timeout <= 5)):
                raise Rejected("exec_scope")
            fixed = list(COMMANDS[COMMANDS.index(cmd)])
            async with self.lock:
                result = await self._run(fixed, timeout=timeout or 5)
                return ExecResult(success=result.exit_code == 0, returncode=result.exit_code,
                                  stdout=result.stdout.decode("utf-8", errors="replace"),
                                  stderr=result.stderr.decode("utf-8", errors="replace"))

        @staticmethod
        def _check_path(file, user):
            if user is not None or file not in FILES:
                raise Rejected("file_scope")

        async def _read(self, file):
            result = await self._run(["python", "-B", "-I", "-c", _READ, file])
            if (result.exit_code or result.stderr or not result.stdout.startswith(b"R")
                    or len(result.stdout) > 1048577):
                self.closed = True
                raise Rejected("file_read_unconfirmed")
            return result.stdout[1:]

        async def write_file(self, file, contents, *, user=None):
            self._check_path(file, user)
            data = contents.encode("utf-8") if isinstance(contents, str) else contents
            if not isinstance(data, bytes) or len(data) > 1048576:
                raise Rejected("file_size")
            async with self.lock:
                write = await self._run(["python", "-B", "-I", "-c", _WRITE, file, str(len(data))], data)
                if write.exit_code or write.stderr or write.stdout or await self._read(file) != data:
                    self.closed = True
                    raise Rejected("file_write_unconfirmed")

        async def read_file(self, file, text=True, *, user=None):
            self._check_path(file, user)
            async with self.lock:
                data = await self._read(file)
                return data.decode("utf-8") if text else data

    return RepairSandbox
