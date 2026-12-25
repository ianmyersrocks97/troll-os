"""The six `pantheon_*` tools of the `pantheon_arena` app: each asks the running coordinator to change the picture.

MCP client (stdio), run from the repository root:  python -m scaffold.v4_forge.arena_tools
The coordinator is found through its --ready-file (HIVE_COORDINATOR_READY_FILE), or through
HIVE_COORDINATOR_URL plus HIVE_COORDINATOR_TOKEN. Loopback only. With neither, a tool says so and does nothing.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from .tools_registry import ConfigError

HANDSFREE_LEVEL = "H0"
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # a redirect would carry the token along; it ends as an HTTPError


_NO_COORDINATOR = "no coordinator is reachable, so the arena was not changed"


def _coordinator() -> tuple[str, str]:
    url = os.environ.get("HIVE_COORDINATOR_URL", "")
    token = os.environ.get("HIVE_COORDINATOR_TOKEN", "")
    ready = os.environ.get("HIVE_COORDINATOR_READY_FILE", "")
    if ready and not (url and token):
        try:
            info = json.loads(Path(ready).read_text("utf-8"))
            url, token = str(info["baseUrl"]), str(info["token"])
        except (OSError, ValueError, KeyError, TypeError):
            raise ConfigError(f"{_NO_COORDINATOR}: the ready file could not be read") from None
    if not url or not token:
        raise ConfigError(f"{_NO_COORDINATOR}: set HIVE_COORDINATOR_READY_FILE")
    parts = urlsplit(url)
    if (parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "localhost", "::1")
            or parts.username or parts.password or parts.query or parts.fragment):
        raise ConfigError("the coordinator address must be loopback, so the token was not sent")
    return url.rstrip("/"), token


def _send(tool: str, args: dict) -> dict:
    url, token = _coordinator()
    request = urllib.request.Request(
        f"{url}/api/arena/command",
        data=json.dumps({"tool": f"pantheon.{tool}", "args": args}).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-HG-Token": token},
    )
    # No proxy: the token stays on this machine.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(request, timeout=5) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            why = json.load(exc)["detail"]
        except (ValueError, KeyError, TypeError):
            why = f"HTTP {exc.code}"
        raise ConfigError(f"the coordinator refused: {why}") from None
    except (OSError, ValueError):
        raise ConfigError(_NO_COORDINATOR) from None


def set_scene_state(*, root: Path, **args) -> dict:
    return _send("set_scene_state", args)


def play_victory_present(*, root: Path, **args) -> dict:
    return _send("play_victory_present", args)


def queue_world_build(*, root: Path, **args) -> dict:
    return _send("queue_world_build", args)


def genie_morph(*, root: Path, **args) -> dict:
    return _send("genie_morph", args)


def cast_spell(*, root: Path, **args) -> dict:
    return _send("cast_spell", args)


def reset_arena(*, root: Path, **args) -> dict:
    return _send("reset_arena", args)


def main() -> None:
    from .apps_forge import AppForge
    from .tools_registry import ToolRegistry

    AppForge(ToolRegistry()).activate("pantheon_arena").server.run("stdio")


if __name__ == "__main__":
    main()
