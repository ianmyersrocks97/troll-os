"""The model service of Troll OS (troll-models.service): the only part of Trollie that touches the graphics card.

It has its own account, no network at all, and may only read the model folder. The sealed AI core asks over one Unix
socket in the usual OpenAI words, so the router talks to it as it talks to LM Studio on Windows. The kernel says who is
calling, and anyone but the core is refused. The work is done by one llama-server, the official llama.cpp program.
There is never more than one, so one job has the card at a time, and ending that program is what gives the memory back.

  STOP     is written down, then ends the answer and the program. After a power cut nothing starts until it is cleared.
  OBS      always first: while it is open the card is left alone and answers come from the processor, slower.
  The fit  the biggest chat model that fits in the card's free memory, with 2 GiB left over (vram_broker's rule).
"""
from __future__ import annotations

import http.client
import http.server
import json
import os
import re
import select
import signal
import socket
import socketserver
import struct
import subprocess
import threading
import time
from pathlib import Path

from scaffold.local_models import creator_tools as tools

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P2"
ENGINE = "/usr/libexec/hexgenie/llama/llama-server"
FOLDER = "/var/lib/troll-models"
IDLE_SECONDS, LOAD_SECONDS, ANSWER_SECONDS, WAIT_SECONDS = 300, 240, 280, 60
MAX_BODY, MAX_OUT, RAM_LEFT_MIB, MIB = 1 << 20, 768, 3072, 1 << 20   # MAX_OUT is the router's own cap; a test keeps them equal
PATHS = {"/creator/vision": "vision", "/creator/image": "image", "/v1/chat/completions": "chat", "/v1/embeddings": "embed", "/v1/rerank": "rerank"}
KEYS = {"vision": {"messages", "max_tokens", "temperature"}, "image": {"settings"}, "chat": {"messages", "max_tokens", "temperature", "top_p", "stop", "response_format", "seed", "chat_template_kwargs"},
        "embed": {"input"}, "rerank": {"query", "documents", "top_n"}}
WANT = {"vision": "answering questions about a picture", "chat": "answers", "embed": "comparing texts", "rerank": "sorting search results"}
STOPPED = "STOP is on, so the local model is off. Clear STOP to use it again."
ENDED = "You stopped the answer."
OBS_CAME = "OBS opened, so I gave it the graphics card. Ask again and I will answer on the processor, which is slower."
CARD_WHY = {"vram_unknown": "Troll OS cannot see a graphics card it can use",
            "fullscreen_unknown": "Troll OS cannot tell yet whether a full-screen app needs the graphics card",
            "foreground_fullscreen": "a full-screen app has the graphics card",
            "below_watermark": "other programs are using the graphics card's memory",
            "would_cross_watermark": "no model fits in the graphics card's free memory"}
OBS = "OBS has the graphics card"


class No(Exception):
    """A plain answer instead of a result: (HTTP code, words for the person)."""


def say(text):
    print(text, flush=True)   # the journal: what ran and how it ended, never a question or an answer


def gib(mib):
    return f"{mib / 1024:.1f} GB"


def peer_uid(line):
    return struct.unpack("3i", line.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]


def obs_open(proc="/proc"):
    """OBS is running under any account. The same name self_tune looks for."""
    for entry in os.scandir(proc):
        if entry.name.isdigit():
            try:
                if Path(entry.path, "comm").read_text().strip() in ("obs", "obs-studio"):
                    return True
            except OSError:
                pass
    return False


def ram_free_mib():
    row = re.search(r"^MemAvailable:\s+(\d+) kB", Path("/proc/meminfo").read_text(), re.M)
    return int(row[1]) // 1024


def card(engine=ENGINE):
    """{"name", "device", "free_mib", "total_mib", "used_mib"} of the graphics card with the most free memory, as the
    engine itself sees it. None: there is none. A processor posing as a card (llvmpipe) does not count."""
    try:
        done = subprocess.run([engine, "--list-devices"], capture_output=True, text=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    rows = re.findall(r"^\s*(Vulkan\d+): (.+) \((\d+) MiB, (\d+) MiB free\)", done.stdout + done.stderr, re.M)
    if not os.environ.get("HX_MODELS_TEST_SOFT_CARD"):
        rows = [r for r in rows if "llvmpipe" not in r[1]]
    if not rows:
        return None
    device, name, total, free = max(rows, key=lambda r: int(r[3]))
    return {"device": device, "name": name, "total_mib": int(total), "free_mib": int(free), "used_mib": int(total) - int(free)}


class Latch:
    """STOP, kept on disk before anything else happens, so it is still there after a power cut."""

    def __init__(self, path):
        self.path = Path(path)

    def __bool__(self):
        return self.path.exists()

    def set(self, then=lambda: None):
        """then() runs as soon as it counts here. This returns once it also survives a power cut, which a busy drive makes slow."""
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT, 0o600)
        try:
            then()
            os.fsync(fd)
        finally:
            os.close(fd)
        self._folder()

    def clear(self):
        self.path.unlink(missing_ok=True)
        self._folder()

    def _folder(self):
        if os.name != "nt":
            fd = os.open(self.path.parent, os.O_RDONLY)
            os.fsync(fd)
            os.close(fd)


def models(folder=FOLDER):
    """What the keeper put there. A row without its whole file is not a model."""
    rows = []
    for note in sorted(Path(folder).glob("*.json")):
        try:
            row = json.loads(note.read_text(encoding="utf-8"))
            file = note.with_suffix("." + row["format"])
            if re.fullmatch(r"[0-9a-f]{24}", note.stem) and file.stat().st_size == row["size"]:
                rows.append({**row, "id": note.stem, "file": str(file)})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return rows


def choose(rows, kind, on_card, why_not, ram_mib, measured=None):
    """Models to try, best first: [(row, "card"|"processor", why)]. on_card: MiB a model may use there, 0 for none."""
    need = lambda r: (measured or {}).get(r["id"], r["need_mib"])  # noqa: E731
    able = sorted((r for r in rows if r["kind"] == kind and r["format"] == "gguf"), key=lambda r: r["size"], reverse=True)
    fits = [r for r in able if need(r) <= on_card]
    out = []
    for r in fits:
        bigger = able[0] is not r
        out.append((r, "card", f"It is the biggest one you have that fits: it needs about {gib(need(r))} and the graphics card "
                               f"has {gib(on_card)} to give." + (f" {able[0]['name']} is too big for that." if bigger else "")))
    reason = why_not or CARD_WHY["would_cross_watermark"]
    for r in reversed(able):   # on the processor the smallest is the quickest
        if r["need_mib"] <= ram_mib - RAM_LEFT_MIB:
            out.append((r, "processor", f"It runs on the processor because {reason}. That is slower."))
    return out


class _Http(http.client.HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__("engine", timeout=timeout)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def _validate_lora_cli_args(raw_args: list[str] | tuple[str, ...]) -> list[str]:
    """Validate tamper-verified LoRA CLI args strictly to `--lora <path>` or `--lora-scaled <path> <scale>`."""
    args = [str(x) for x in raw_args]
    if not args:
        return []
    if len(args) == 2 and args[0] == "--lora" and args[1] and not args[1].startswith("-"):
        return args
    if len(args) == 3 and args[0] == "--lora-scaled" and args[1] and not args[1].startswith("-"):
        val = float(args[2])
        if not (val == val and abs(val) < 1e6):  # finite check without extra import
            raise ValueError("non-finite lora scale")
        return args
    raise ValueError(f"invalid LoRA CLI args: {args!r}")


def _sha256_file(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            blk = fh.read(1024 * 1024)
            if not blk:
                break
            h.update(blk)
    return h.hexdigest()


def make_foundry_lora_provider(
    registry,
    *,
    snapshot_dir: str | Path,
    scale: float = 1.0,
    seat_resolver=None,
    base_sha_resolver=None,
):
    """Create a production `Service` callback backed by `AdapterFoundryRegistry.build_llama_lora_args()`.

    Supports both named-seat rows (`row["seat_id"]` / named `row["id"]`) and production `models()`
    rows whose `row["id"]` is a 24-character hex digest prefix (matched against active `SERVING`
    adapters' `base_model_sha256` and verified against `row["file"]` or `row["sha256"]`).
    Fails closed if an approved adapter's on-disk GGUF digest, base-model digest, or read-only snapshot
    fails verification — never silently drops security errors or loads an unpromoted adapter.
    """
    snap = Path(snapshot_dir)

    def _resolve_seat_and_base_sha(row: dict) -> tuple[str | None, str | None]:
        explicit_base = (
            base_sha_resolver(row)
            if callable(base_sha_resolver)
            else (row.get("sha256") or row.get("base_model_sha256"))
        )
        if callable(seat_resolver):
            return seat_resolver(row), (str(explicit_base) if explicit_base else None)
        if row.get("seat_id"):
            return str(row["seat_id"]), (str(explicit_base) if explicit_base else None)

        row_id = str(row.get("id") or "").strip()
        if row_id and registry.get_serving_adapter(row_id) is not None:
            return row_id, (str(explicit_base) if explicit_base else None)

        # Production `models()` rows use a 24-hex digest prefix as `id`; match against active SERVING adapters.
        active = (registry.list_adapters() or {}).get("active_serving") or {}
        if not active:
            return None, None
        candidates: list[tuple[str, dict]] = []
        if explicit_base:
            norm_base = str(explicit_base).strip().lower()
            candidates = [
                (seat, rec)
                for seat, rec in active.items()
                if str(rec.get("base_model_sha256") or "").lower() == norm_base
            ]
        elif re.fullmatch(r"[0-9a-f]{24}", row_id.lower()):
            prefix = row_id.lower()
            candidates = [
                (seat, rec)
                for seat, rec in active.items()
                if str(rec.get("base_model_sha256") or "").lower().startswith(prefix)
            ]
        if not candidates:
            return None, None
        if len(candidates) > 1:
            raise ValueError(f"ambiguous serving LoRA seats for model {row_id!r}: {[c[0] for c in candidates]}")
        seat, _rec = candidates[0]
        return seat, (str(explicit_base) if explicit_base else None)

    def _provider(row: dict) -> list[str]:
        seat_id, declared_base = _resolve_seat_and_base_sha(row)
        if not seat_id:
            return []
        serving = registry.get_serving_adapter(seat_id)
        if serving is None:
            return []
        # Always verify the actual on-disk base model file digest (never trust JSON metadata alone).
        model_file = row.get("file")
        if not model_file:
            raise ValueError(f"cannot bind LoRA for seat {seat_id!r}: missing base model file path")
        mp = Path(model_file)
        if mp.is_symlink() or not mp.is_file():
            raise ValueError(f"cannot bind LoRA for seat {seat_id!r}: missing or invalid base model file")
        disk_sha = _sha256_file(mp)
        if declared_base and disk_sha.lower() != str(declared_base).strip().lower():
            raise ValueError(f"base model file digest does not match declared sha256 for seat {seat_id!r}")
        return _validate_lora_cli_args(
            registry.build_llama_lora_args(
                seat_id,
                expected_base_model_sha256=disk_sha,
                snapshot_dir=snap,
                scale=scale,
            )
        )

    return _provider


class Service:
    def __init__(self, home, run, core_uid, folder=FOLDER, engine=ENGINE, obs=obs_open, card=card, ram=ram_free_mib,
                 lora_args_provider=None):
        self.stop_word, self.run, self.core = Latch(Path(home) / "stopped"), Path(run), core_uid
        self.folder, self.program, self.obs, self.card, self.ram = folder, engine, obs, card, ram
        self.lora_args_provider = lora_args_provider
        self.job, self.lock = threading.Lock(), threading.Lock()   # one job; and: who may start or end the program
        self.proc = self.row = None
        self.where = self.why = self.title = ""
        self.ended = ENDED
        self.ends = 0        # counts STOPs and ends, so a job knows one happened while it worked
        self.full = None     # the desktop's word about full screen, passed on by the core
        self.measured, self.broken = {}, {}
        self.used = time.monotonic()
        self.tell()

    # ---- the program
    def _kill(self):
        with self.lock:
            proc, self.proc, self.row = self.proc, None, None
            if proc:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)   # nothing to save; the card's memory is free when it is gone
                except ProcessLookupError:
                    pass
                proc.wait()

    def end(self, words=ENDED):
        self.ended = words
        self.ends += 1
        self._kill()
        self.tell()

    def _check(self, ends):
        if self.stop_word:
            raise No(423, STOPPED)
        if self.ends != ends:
            raise No(423, self.ended)

    def _start(self, row, where, device, ends, caller):
        sock = self.run / "engine.sock"
        extra = {"vision": [], "chat": ["--reasoning-effort", "low", "--reasoning-budget", "256"],
                 "embed": ["--embeddings"], "rerank": ["--rerank"]}[row["kind"]]
        if row["kind"] == "chat" and "_trial_slots" in row:
            # Bounded, short answers like the dedicated CPU probe on Windows.
            extra = ["--reasoning", "off"]
        if row["kind"] == "vision":
            extra = ["--mmproj", row["projector"], "--reasoning", "off"]
            if where == "processor":
                extra.append("--no-mmproj-offload")
        placement = ["--device", "none"]
        if where == "card":
            placement = ["--device", device, "-ngl", "all", "-fit", "off"]
            if row.get("_trial_auto_fit"):
                # Let llama.cpp select the layers, keeping the context and
                # the graphics reserve. Do not force all layers onto the card.
                from scaffold.v4_governance.vram_broker import WATERMARK_MIB
                placement = ["--device", device, "--fit", "on", "--fit-target", str(WATERMARK_MIB + 512), "--fit-ctx", "4096"]
        lora_args: list[str] = []
        if self.lora_args_provider is not None and row["kind"] == "chat":
            try:
                lora_args = _validate_lora_cli_args(self.lora_args_provider(row) or [])
            except Exception as exc:  # noqa: BLE001
                say(f"lora launch refused for {row.get('id', '?')}: {type(exc).__name__}")
                raise No(503, "The promoted adapter failed integrity verification and was not loaded.") from exc
        words = [self.program, "--host", str(sock), "-m", row["file"], "--alias", row["id"], "--offline", "--no-ui", "--no-slots",
                 "-c", "4096", "-np", str(row.get("_trial_slots", 1)), "--cache-ram", "0", "-lv", "1",
                 "-t", str(max(1, (os.cpu_count() or 2) // 2)), "--poll", "0",   # half the threads and no spinning: the PC stays usable
                 *placement, *extra, *lora_args]
        with self.lock:
            self._check(ends)
            sock.unlink(missing_ok=True)
            self.proc = proc = subprocess.Popen(words, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                       stderr=subprocess.DEVNULL, start_new_session=True)   # it can print what was asked, even at its quietest
            self.row, self.where = row, where
        until = time.monotonic() + LOAD_SECONDS
        while time.monotonic() < until and proc.poll() is None:
            if gone(caller):
                if row["kind"] == "vision":
                    self._kill()
                raise ConnectionError   # plain chat can stay loaded for the next question
            try:
                line = _Http(str(sock), 5)
                line.request("GET", "/health")
                if line.getresponse().status == 200:
                    return True
            except OSError:
                pass
            finally:
                line.close()
            time.sleep(0.1)
        self._check(ends)
        self._kill()
        return False

    def _may_use_card(self):
        """(free MiB a model may use, "" or why not, the card). OBS first, then the broker's own rules."""
        from scaffold.v4_governance.vram_broker import WATERMARK_MIB, VramBroker
        if self.obs():
            return 0, OBS, None
        seen = self.card(self.program)
        got = VramBroker(device_sampler=lambda: seen, fullscreen_probe=lambda: self.full,
                         idle_probe=lambda: None).request_lease("troll-models", 0)
        if not got["granted"]:
            return 0, CARD_WHY.get(got["reason"], got["reason"]), None
        return seen["free_mib"] - WATERMARK_MIB, "", seen

    def _ready(self, kind, wanted, ends, caller):
        """A running program for this kind of work. wanted: the id of one model, for the Scout's trial of a new one."""
        if kind == "vision":
            try:
                rows = [tools.pair(models(self.folder), wanted)]
            except ValueError as exc:
                raise tools.Unavailable(str(exc)) from None
        else:
            rows = [r for r in models(self.folder) if (r["id"] == wanted if wanted else r.get("state") == "kept")]
        alive = self.proc is not None and self.proc.poll() is None and self.row["kind"] == kind and self.row["id"] in {r["id"] for r in rows}
        if alive:
            if self.where == "processor" or not (self.full is not False or self.obs()):
                return
        self._kill()
        room, why_not, seen = self._may_use_card()
        if not any(r["kind"] == kind and r["format"] == "gguf" for r in rows):
            raise No(404, f"There is no local model for {WANT[kind]} on this PC yet. Open Models and add one you already have, "
                          "or ask me to look for new models.")
        plan = choose(rows, kind, room, why_not, self.ram(), self.measured)
        if not plan:
            raise No(507, "None of your models fits in this PC's free memory right now. Close something big and try again.")
        failed = ""
        for row, where, why in plan:
            if self.broken.get((row["id"], where)) == row["sha256"]:
                failed = failed or row["name"]
                continue
            say(f"starting {row['name']} on the {where}")
            if self._start(row, where, seen and seen["device"], ends, caller):
                if where == "card" and (after := self.card(self.program)):
                    took = seen["free_mib"] - after["free_mib"]
                    if took > row["size"] // MIB // 2:   # another program may have let go meanwhile; then keep the estimate
                        self.measured[row["id"]] = took
                self.title = seen["name"] if where == "card" else ""
                self.why = (f"{failed} would not start. " if failed else "") + why
                self.tell()
                return
            say(f"{row['name']} did not start on the {where}")
            self.broken[row["id"], where] = row["sha256"]
            failed = failed or row["name"]
        raise No(502, f"{failed} would not start. The file may be damaged, or of a kind this engine cannot run. "
                      "Remove it in Models and add it again, or add another one.")

    # ---- one job
    def work(self, kind, body, caller):
        """The program's answer as (code, bytes)."""
        ends = self.ends
        self._check(ends)
        wanted = body.get("model") if re.fullmatch(r"[0-9a-f]{24}", str(body.get("model"))) else None
        if kind in ("image", "vision"):
            wanted, body = tools.request(kind, body)
        body = {k: v for k, v in body.items() if k in KEYS[kind]}
        if kind == "chat":
            most = body.get("max_tokens")
            body["max_tokens"] = max(1, min(most, MAX_OUT)) if type(most) is int else MAX_OUT
        until = time.monotonic() + WAIT_SECONDS
        while not self.job.acquire(timeout=0.2):
            self._check(ends)
            if gone(caller):
                raise ConnectionError
            if time.monotonic() > until:
                raise No(503, "The local model is still busy with something else. Try again in a moment.")
        line = None
        try:
            self._check(ends)
            if kind == "image":
                return tools.draw(self, wanted, body["settings"], caller, ends)
            self._ready(kind, wanted, ends, caller)
            path = "/v1/chat/completions" if kind == "vision" else next(p for p, k in PATHS.items() if k == kind)
            line = _Http(str(self.run / "engine.sock"), ANSWER_SECONDS)
            line.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
            until = time.monotonic() + ANSWER_SECONDS
            while not select.select([line.sock], [], [], 0.2)[0]:
                self._check(ends)
                if gone(caller):
                    raise ConnectionError   # closing our side makes the program drop the work
                if time.monotonic() > until:
                    raise No(504, "The local model took too long, so I stopped it.")
            reply = line.getresponse()
            data = reply.read()
            self._check(ends)
            if reply.status == 200:
                return 200, data
            raise No(400 if reply.status < 500 else 502, "The local model could not do that. The text may be too long for it.")
        except (http.client.HTTPException, OSError) as exc:
            if gone(caller):
                raise ConnectionError from None
            self._check(ends)
            say(f"the program went away: {type(exc).__name__}")
            self._kill()
            raise No(502, "The local model stopped working in the middle of that. Ask again and it starts fresh.") from None
        finally:
            if line:
                line.close()
            self.used = time.monotonic()
            self.job.release()

    def watch(self):
        """Every two seconds: OBS gets the card at once."""
        while True:
            time.sleep(2)
            if self.proc and self.where == "card" and self.obs():
                say("OBS opened, so the graphics card is given back")
                self.end(words=OBS_CAME)

    def status(self):
        row = self.row if self.proc is not None and self.proc.poll() is None else None
        return {"running": bool(row), "model": row["name"] if row else "", "id": row["id"] if row else "", "kind": row["kind"] if row else "",
                "where": self.where if row else "", "card": self.title if row else "", "why": self.why if row else "",
                "stopped": bool(self.stop_word)}

    def tell(self):
        """The same facts for the Models page, through the keeper. No question or answer is ever in it."""
        part = self.run / "status.part"
        part.write_text(json.dumps(self.status()), encoding="utf-8")
        part.chmod(0o640)
        part.replace(self.run / "status.json")


def gone(line):
    """The caller hung up."""
    try:
        return bool(select.select([line], [], [], 0)[0]) and line.recv(1, socket.MSG_PEEK) == b""
    except OSError:
        return True


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version, timeout = "HTTP/1.1", 30

    def log_message(self, *args):
        pass

    def _send(self, code, value):
        data = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(code)
        self.send_header("Content-Type", "image/png" if self.path == "/creator/image" and code == 200 else "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True

    def do_GET(self):
        service = self.server.service
        if self.path == "/trials":
            from scaffold.local_models.trials import offered
            return self._send(200, {"numbers": offered(service)})
        if self.path == "/status":
            return self._send(200, service.status())
        if self.path == "/creator":
            return self._send(200, tools.inventory(models(service.folder)))
        if self.path == "/v1/models":
            return self._send(200, {"object": "list", "data": [{"id": r["id"], "object": "model", "name": r["name"], "kind": r["kind"]}
                                                               for r in models(service.folder) if r.get("state") == "kept"]})
        self._send(404, {"error": {"message": "There is nothing here."}})

    def do_POST(self):
        service = self.server.service
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 <= length <= (tools.VISION_BYTES if self.path == "/creator/vision" else MAX_BODY):
                raise No(413, "That is too much text for the local model.")
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
            if self.path in ("/stop", "/end"):
                service.stop_word.set(then=service.end) if self.path == "/stop" else service.end()
                say("STOP" if self.path == "/stop" else "ended")
                return self._send(200, service.status())
            if self.path == "/clear":
                service.stop_word.clear()
                service.tell()
                return self._send(200, service.status())
            if self.path == "/trials":
                from scaffold.local_models.trials import Unavailable, run
                try:
                    return self._send(200, run(service, body, self.connection))
                except Unavailable as exc:
                    raise No(503, str(exc)) from None
            if self.path == "/screen":
                service.full = body.get("full") if type(body.get("full")) is bool else None
                return self._send(200, {})
            if self.path not in PATHS:
                raise No(404, "There is nothing here.")
            self._send(*service.work(PATHS[self.path], body, self.connection))
        except tools.Unavailable as exc:
            self._send(503, {"error": {"message": str(exc)}})
        except No as exc:
            self._send(exc.args[0], {"error": {"code": exc.args[0], "message": exc.args[1]}})
        except ConnectionError:
            self.close_connection = True
        except (ValueError, TypeError):
            self._send(400, {"error": {"message": "The local model did not understand that request."}})


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer if hasattr(socketserver, "UnixStreamServer") else object):
    daemon_threads = True

    def __init__(self, sock, service, idle=IDLE_SECONDS):
        socketserver.BaseServer.__init__(self, None, Handler)
        self.socket, self.service, self.idle, self.busy = sock, service, idle, 0
        self.count = threading.Lock()

    def get_request(self):
        return self.socket.accept()[0], "local"

    def verify_request(self, line, _):
        good = peer_uid(line) == self.service.core
        if not good:
            say("refused a caller that is not the AI core")
        with self.count:
            good = good and self.busy < 16
            self.busy += good
        return good

    def process_request_thread(self, line, address):
        try:
            super().process_request_thread(line, address)
        finally:
            with self.count:
                self.busy -= 1

    def service_actions(self):
        """Nobody asked for a while: give the memory back and end. systemd starts it again when it is asked."""
        if not self.busy and time.monotonic() - self.service.used > self.idle:
            raise SystemExit


def build_lora_provider_from_env(env=None):
    """Build a verified `AdapterFoundryRegistry` LoRA provider for `main()` when configured via env.

    Returns `None` when `HX_ADAPTER_FOUNDRY_DB` is unset. Fails closed with `ValueError` if
    `HX_ADAPTER_FOUNDRY_DB` is set without `HX_ADAPTER_USER_PUBKEY_HEX` and `HX_ADAPTER_SNAPSHOT_DIR`.
    """
    src = os.environ if env is None else env
    db_path = (src.get("HX_ADAPTER_FOUNDRY_DB") or "").strip()
    if not db_path:
        return None
    pub_hex = (src.get("HX_ADAPTER_USER_PUBKEY_HEX") or "").strip()
    snap_dir = (src.get("HX_ADAPTER_SNAPSHOT_DIR") or "").strip()
    if not pub_hex or not snap_dir:
        raise ValueError(
            "HX_ADAPTER_FOUNDRY_DB requires HX_ADAPTER_USER_PUBKEY_HEX and HX_ADAPTER_SNAPSHOT_DIR"
        )
    scale = float(src.get("HX_ADAPTER_LORA_SCALE") or "1.0")
    from scaffold.gateway.adapter_foundry import AdapterFoundryRegistry
    from scaffold.v4_governance.trust_ladder import Ed25519Verifier

    verifier = Ed25519Verifier(bytes.fromhex(pub_hex))
    registry = AdapterFoundryRegistry(Path(db_path), user_verifier=verifier)
    return make_foundry_lora_provider(registry, snapshot_dir=Path(snap_dir), scale=scale)


def main():
    import pwd
    lora_provider = build_lora_provider_from_env()
    service = Service(os.environ["STATE_DIRECTORY"], os.environ["RUNTIME_DIRECTORY"],
                      pwd.getpwnam(os.environ.get("HX_MODELS_CORE", "hexgenie")).pw_uid,
                      os.environ.get("HX_MODELS_FOLDER", FOLDER), os.environ.get("HX_LLAMA_SERVER", ENGINE),
                      lora_args_provider=lora_provider)
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit(0)))
    threading.Thread(target=service.watch, daemon=True).start()
    try:
        Server(socket.socket(fileno=3), service, float(os.environ.get("HX_MODELS_IDLE", IDLE_SECONDS))).serve_forever(0.5)
    finally:
        service._kill()


if __name__ == "__main__":
    main()
