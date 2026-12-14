"""Trusted host only. One fixed repair sequence on an existing sample lease."""
import asyncio
from enum import Enum

from inspect_ai.util import ExecResult, SandboxEnvironment
from inspect_ai.util._sandbox.events import SandboxEnvironmentProxy

from exec_core import Limits
from inspect_repair import COMMANDS, FILES, repair_provider


class Action(Enum):
    WRITE = "write"
    READ = "read"
    EXEC = "exec"


class ProjectionError(Exception):
    """Content-free failure. The host must still close the sample."""


class RepairProjection:
    """Bind to the host's repair_provider class and its one live Inspect proxy."""

    def __init__(self, provider, proxy):
        self._provider, self._proxy = provider, proxy
        self._audit = ()
        self._stopped = False

    @property
    def audit(self):
        return self._audit

    def _check(self, action, contents):
        proxy, provider = self._proxy, self._provider
        if (action is not tuple(Action)[len(self._audit)]
                or type(proxy) is not SandboxEnvironmentProxy
                or not isinstance(provider, type) or not issubclass(provider, SandboxEnvironment)
                or provider.__module__ != repair_provider.__module__
                or type(bound := proxy.as_type(provider)) is not provider or bound.closed is not False
                or not callable(proxy.no_events) or proxy._events_enabled() is not True):
            raise ProjectionError()
        if action is Action.WRITE:
            if type(contents) is not bytes or len(contents) > Limits().input_bytes:
                raise ProjectionError()
            return contents.decode("utf-8")
        if contents is not None:
            raise ProjectionError()

    async def perform(self, action, contents=None):
        """Return the adapter result only to the trusted host, never to the audit."""
        if self._stopped:
            raise ProjectionError()
        self._stopped = True  # no concurrent submission, retry or reuse after failure
        name = next((op.value for op in Action if action is op), "denied")
        status, cancelled = "failure", False
        proxy = self._proxy
        try:
            text = self._check(action, contents)
            with proxy.no_events():
                if proxy._events_enabled() is not False:
                    raise ProjectionError()
                if action is Action.WRITE:
                    result = await proxy.write_file(FILES[1], text)
                elif action is Action.READ:
                    result = await proxy.read_file(FILES[1])
                else:
                    result = await proxy.exec(COMMANDS[0].copy())
            if proxy._events_enabled() is not True:
                raise ProjectionError()
            _validate(action, result)
            if action is not Action.EXEC or result.success:
                status = "success"
                self._stopped = action is Action.EXEC
            return result
        except asyncio.CancelledError:
            cancelled = True
        except Exception:
            pass
        finally:
            self._audit += ((name, status),)
        # Outside the exception handler so even __context__ has no raw diagnostics.
        action = contents = result = text = None
        if cancelled:
            raise asyncio.CancelledError()
        raise ProjectionError()


def _validate(action, result):
    if action is Action.WRITE:
        if result is not None:
            raise ProjectionError()
    elif action is Action.READ:
        if type(result) is not str or len(result.encode()) > Limits().input_bytes:
            raise ProjectionError()
    elif (type(result) is not ExecResult or type(result.returncode) is not int
          or not 0 <= result.returncode <= 255 or result.success is not (result.returncode == 0)
          or type(result.stdout) is not str or type(result.stderr) is not str
          or "\ufffd" in result.stdout or "\ufffd" in result.stderr
          or len(result.stdout.encode()) + len(result.stderr.encode()) > Limits().output_bytes):
        raise ProjectionError()
