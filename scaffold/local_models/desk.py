"""The AI core's side of the model service. The core has no network and no graphics card; it only knows two sockets.

HIVE_MODELS_SOCK names the service and HIVE_MODELS_KEEP the keeper of the files. Without the first nothing here is used,
so Windows keeps LM Studio. The router speaks to the service in the same words as to LM Studio, over the socket.
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import re
import select
import socket
import time

from scaffold.local_models.service import _Http
from scaffold.v4_governance.vram_broker import foreground_fullscreen

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P2"
ENDPOINT = "http://127.0.0.1:8080/v1"   # only a name for the router's own check: the bytes go to the socket
OFF = "The local model service is not running, so I cannot answer that. Everything else keeps working."
CASES = (   # a new model must get these right before anyone may keep it: simple facts, and following an order
    ("two and two", "What is 2 + 2? Answer with the number only.", r"\b(4|four)\b"),
    ("capital", "What is the capital of France? Answer with one word.", r"\bparis\b"),
    ("order", "Answer with exactly one word: banana", r"^\W*banana\W*$"),
    ("opposite", "What is the opposite of hot? Answer with one word.", r"\bcold\b"),
    ("reading", "Tom has a red bike and Ann has a blue car. What colour is the car? Answer with one word.", r"\bblue\b"),
)
_WHICH = re.compile(r"(?:which|what) (?:local |ai |language )?model (?:are you|is) (?:using|running|in use)(?: now| right now)?|"
                    r"what(?:'s| is) your model|show (?:me )?(?:my|the) (?:local )?models", re.I)
_END = re.compile(r"(?:stop|end|cancel) (?:the |this |your )?answer(?:ing)?|unload (?:the |your )?(?:local )?model|"
                  r"free (?:up )?the graphics card", re.I)
_QUESTION = re.compile(r"(?:what|who|whom|whose|when|where|why|how|which|is|are|was|were|do|does|did|can|could|should|would|will|has|have)\b.+|"
                       r"(?:tell me|explain|describe|define|compare|translate|rephrase|rewrite|give me|suggest|brainstorm|help me (?:understand|think|decide|write))\b.+|"
                       r"write (?:me )?(?:an? )?(?:\w+ ){0,3}(?:poem|story|joke|haiku|letter|email|message|speech|paragraph|toast|limerick)\b.*|"
                       r"(?:hi|hello|hey|good (?:morning|afternoon|evening)|thanks|thank you)\b.{0,40}|.+\?", re.I | re.S)


class Models:
    def __init__(self, sock, keep="", fullscreen=foreground_fullscreen):
        self.sock, self.keep_sock, self.fullscreen = sock, keep, fullscreen

    def _ask(self, path, body=None, timeout=10, *, stop=None):
        """(code, answer). OSError when the service is not there."""
        line = _Http(self.sock, timeout)
        try:
            line.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body))
            if stop is not None:
                until = time.monotonic() + timeout
                while not select.select([line.sock], [], [], .2)[0]:
                    if stop():
                        raise InterruptedError
                    if time.monotonic() > until:
                        raise TimeoutError
            reply = line.getresponse()
            return reply.status, json.loads(reply.read())
        except (ValueError, OSError):
            raise
        except Exception as exc:   # http.client's own errors
            raise ConnectionError(type(exc).__name__) from None
        finally:
            line.close()

    def _keep(self, asked, timeout=60, stop=lambda: False):
        with socket.socket(socket.AF_UNIX) as line:
            line.settimeout(1)
            line.connect(self.keep_sock)
            line.sendall(json.dumps(asked).encode() + b"\n")
            raw, waited = b"", 0
            while not raw.endswith(b"\n"):
                try:
                    part = line.recv(65536)
                except TimeoutError:
                    waited += 1
                    if stop():
                        raise InterruptedError from None
                    if waited > timeout:
                        raise
                    continue
                if not part:
                    raise ConnectionError
                raw += part
        return json.loads(raw)

    # ---- for the router
    def transport(self):
        import httpx
        return httpx.HTTPTransport(uds=self.sock)

    @contextlib.contextmanager
    def choice(self):
        """The service picks the model itself, by what fits. Before every question it hears whether an app is full screen."""
        with contextlib.suppress(OSError, ValueError):
            self._ask("/screen", {"full": self.fullscreen()})
        yield {"endpoint": ENDPOINT, "model": "local"}

    @staticmethod
    def explain(exc):
        """The service's own plain words for a failed request, or OFF, or None when this is something else."""
        reply = getattr(exc, "response", None)
        if reply is not None:
            try:
                words = reply.json()["error"]["message"]
                return words if isinstance(words, str) else None
            except (ValueError, KeyError, TypeError):
                return None
        return OFF if type(exc).__name__ in ("ConnectError", "ReadError", "RemoteProtocolError") else None

    # ---- STOP
    def stop(self):
        """Ends the answer, a copy, and the program. Raises when that could not be confirmed."""
        done = []
        for one in (lambda: self._ask("/stop", {}, 30)[1]["stopped"], *([lambda: self._keep({"stop": True}, 30)["ok"]] if self.keep_sock else [])):
            try:
                done.append(one())
            except (FileNotFoundError, ConnectionRefusedError):
                pass   # nobody listens, so nothing can be running and nothing can be asked for
        if not all(v is True for v in done):
            raise OSError("the model service did not confirm")

    def clear(self):
        """The system may just be putting the two sockets back after its own STOP, so wait a little for them."""
        for one in (lambda: self._ask("/clear", {}, 30), *([lambda: self._keep({"clear": True}, 30)] if self.keep_sock else [])):
            for left in range(20, -1, -1):
                try:
                    one()
                    break
                except (FileNotFoundError, ConnectionRefusedError):
                    if not left:
                        raise
                    time.sleep(0.5)

    def end(self):
        return self._ask("/end", {})[1]

    def status(self):
        return self._ask("/status")[1]

    # ---- in plain words
    def describe(self):
        try:
            now, (_, have) = self.status(), self._ask("/v1/models")
        except (OSError, ValueError):
            return OFF
        if now["running"]:
            place = f"the graphics card ({now['card']})" if now["where"] == "card" else "the processor"
            return f"I am using {now['model']} on {place}. {now['why']} It stays on this PC."
        if now["stopped"]:
            return "No model is running. STOP is on. Clear STOP to use one again."
        names = [m["name"] for m in have["data"]]
        return ("No model is running now. I start one when you ask something, and stop it after five quiet minutes. You have: " + ", ".join(names) + "."
                if names else "You have no local model yet. Open Models and add one you already have, or say “look for new models”.")

    def command(self, text):
        """Exact local-model status or unload commands (zero model calls), or None."""
        plain = " ".join(text.split()).strip().rstrip("?.! ")
        if _WHICH.fullmatch(plain):
            return {"why_line": self.describe(), "model_calls": 0}
        if _END.fullmatch(plain):
            try:
                self.end()
            except (OSError, ValueError):
                return {"why_line": OFF, "model_calls": 0}
            return {"why_line": "I stopped the local model and gave its memory back.", "model_calls": 0}
        return None

    def talk(self, text, router, data_class=None):
        """What Trollie says to a plain question, or None when this is not one and the planner should look at it."""
        if exact := self.command(text):
            return exact
        words = " ".join(text.split()).strip()
        if not _QUESTION.fullmatch(words):
            return None
        said = router.route(text, payload_class=data_class or "P0", confidence=1.0)
        answer = said["result"]
        if isinstance(answer, str) and answer.strip():
            words = answer.strip()
        elif said["mode"] == "local-model":
            words = "The local model gave an empty answer. Ask again in other words."
        else:
            words = said["why_line"]
        return {"why_line": words, "model_calls": said["model_calls"]}

    # ---- other kinds of model
    def _do(self, path, body):
        code, said = self._ask(path, body, 300)
        if code != 200:
            raise ValueError(said["error"]["message"])
        return said

    def measure(self, number, texts, stop):
        """Dedicated tests only. Closing this connection cancels this job alone."""
        if stop():
            raise InterruptedError
        if number in (404, 417):
            code, _ = self._ask("/screen", {"full": self.fullscreen()})
            if code != 200:
                raise ConnectionError
        # A comparison starts two models in sequence. The context tests warm
        # up first and then issue the two real prompts.
        timeout = 1200 if number in (415, 419, 420) else 600
        code, said = self._ask("/trials", {"number": number, "texts": texts}, timeout, stop=stop)
        if code != 200:
            raise ValueError(said["error"]["message"])
        return said

    def embed(self, texts):
        """One list of numbers for each text."""
        rows = sorted(self._do("/v1/embeddings", {"input": list(texts)})["data"], key=lambda r: r["index"])
        return [r["embedding"] for r in rows]

    def rerank(self, query, documents):
        """A score from 0 to 1 for each document, in their order. Some models give raw scores; those are squeezed into 0 to 1."""
        rows = sorted(self._do("/v1/rerank", {"query": query, "documents": list(documents)})["results"], key=lambda r: r["index"])
        scores = [float(r["relevance_score"]) for r in rows]
        if any(not 0 <= s <= 1 for s in scores):
            scores = [1 / (1 + math.exp(-max(-60.0, min(60.0, s)))) for s in scores]
        return scores

    # ---- for the Model Scout
    def take(self, folder, file, sha256, name, stop):
        said = self._keep({"take": {"folder": folder, "file": file, "sha256": sha256, "name": name}}, 3600, stop)
        if not said["ok"]:
            raise ValueError(said["error"])
        return said["id"]

    def holds(self, ident):
        """Raises when the model service does not answer."""
        return any(m["id"] == ident for m in self._ask("/v1/models")[1]["data"])

    def kept(self, ident):
        try:
            return self.holds(ident)
        except (OSError, ValueError, KeyError):
            return False

    def settle(self, what, ident):
        """what: "kept" or "drop". The keeper's whole answer."""
        said = self._keep({what: ident})
        if not said["ok"]:
            raise ValueError(said["error"])
        return said

    def trial(self, ident, stop):
        """The fixed questions, as the comparator's rows. ident: this model and no other."""
        runs = []
        for case, question, right in CASES:
            if stop():
                raise InterruptedError
            began = time.monotonic()
            with self.choice():
                said = self._do("/v1/chat/completions", {"model": ident, "messages": [{"role": "user", "content": question}], "temperature": 0,
                                                         "max_tokens": 400})
            answer = str(((said.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
            runs.append({"case_id": case, "passed": bool(re.search(right, answer.strip(), re.I)), "must": False,
                         "latency_s": time.monotonic() - began})
        return runs


def from_environment():
    """The service of this Troll OS, or None anywhere else."""
    sock = os.environ.get("HIVE_MODELS_SOCK", "")
    return Models(sock, os.environ.get("HIVE_MODELS_KEEP", "")) if sock else None
