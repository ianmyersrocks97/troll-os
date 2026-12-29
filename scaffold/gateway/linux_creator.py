"""Only between the sealed core and its local model service, over a Unix socket."""
from __future__ import annotations

import base64
import http.client
import io
import json
import select
import time

from scaffold.capabilities.core import Blocked
from scaffold.local_models import creator_tools, desk
from scaffold.local_models.service import _Http

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P2"


def inventory():
    models = desk.from_environment()
    if models:
        try:
            status, inventory = models._ask("/creator", timeout=2)
            if status == 200 and isinstance(inventory, dict):
                return inventory
        except (OSError, ValueError):
            pass
    return {}


def unavailable(engine):
    why = inventory().get(engine)
    return (why or None) if isinstance(why, str) else "The Troll OS local picture service is unavailable."


def _png(raw):
    from PIL import Image
    with Image.open(io.BytesIO(raw), formats=("PNG",)) as image:
        image.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        image = image.convert("RGB")
        image.info.clear()
        image.save(out, "PNG")
        return base64.b64encode(out.getvalue()).decode("ascii")


def invoke(engine, supplied, png, stop, limit):
    from .creator import ERRORS, valid
    models = desk.from_environment()
    if not models:
        raise Blocked(desk.OFF)
    args = creator_tools.settings(engine, supplied)
    kind = "vision" if engine in creator_tools.PAIRS else "image"
    body = {"engine": engine, "settings": args}
    if kind == "vision":
        body["png"] = _png(png)
    line = _Http(models.sock, 15)
    try:
        if stop():
            raise InterruptedError
        with models.choice():
            line.request("POST", "/creator/" + kind, json.dumps(body), {"Content-Type": "application/json"})
            until = time.monotonic() + min(1800, max(1, limit))
            while not select.select([line.sock], [], [], .15)[0]:
                if stop():
                    raise InterruptedError
                if time.monotonic() >= until:
                    raise Blocked(ERRORS["timeout"])
            response = line.getresponse()
            raw = response.read((16 << 20) + 1)
            if stop():
                raise InterruptedError
            if response.status != 200:
                raise Blocked(json.loads(raw)["error"]["message"])
            if kind == "vision":
                answer = json.loads(raw)["choices"][0]["message"]["content"]
                if not isinstance(answer, str):
                    raise ValueError
                raw = answer.encode("utf-8")
            if len(raw) > 16 << 20 or not valid("vision" if kind == "vision" else "comfy", raw, args):
                raise Blocked(ERRORS["invalid"])
            if kind == "image":
                # The CLI can embed the user's prompt and full model path in PNG metadata.
                from PIL import Image
                with Image.open(io.BytesIO(raw), formats=("PNG",)) as im:
                    out = io.BytesIO()
                    clean = im.convert("RGB")
                    clean.info.clear()
                    clean.save(out, "PNG")
                    raw = out.getvalue()
            return raw
    except InterruptedError:
        raise
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, IndexError):
        raise Blocked(ERRORS["run"]) from None
    finally:
        # The service notices disconnects. Don't cancel another job queued before us.
        line.close()
