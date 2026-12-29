"""The model service and the keeper for real: Linux, the pinned llama-server, and made-up tiny models on the processor.

  HX_LLAMA_SERVER=/path/llama-server python3 -B test_models_linux.py -v        (a normal user, no root, no network needed)

Who the kernel says is calling is real too; "the core" and "the owner" are this account, and a refused caller is made by
naming another account as the core. The real accounts, AppArmor and systemd's walls are proved in the virtual PC
(proof/troll-models-proof.py). The graphics card is NOT_RUN until the real PC.
"""
import array
import atexit
import hashlib
import http.client
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "proof/usr/libexec/hexgenie/test"), str(HERE.parents[2])]
PROGRAM = os.environ.get("HX_LLAMA_SERVER", "")
if sys.platform != "linux" or not os.access(PROGRAM, os.X_OK):
    raise unittest.SkipTest("needs Linux and HX_LLAMA_SERVER") if __name__ != "__main__" else SystemExit("needs Linux and HX_LLAMA_SERVER")

import make_tiny_gguf  # noqa: E402
from scaffold.local_models import gguf, keep, service  # noqa: E402

ME = os.getuid()
CHAT = {"messages": [{"role": "user", "content": "hello"}], "temperature": 0}


FOLDERS = []     # one for each test. Its name is in the command line of everything that test started


@atexit.register
def end_programs():
    """The model program has a session of its own, so it outlives a test run that is cut short."""
    for t in FOLDERS:
        subprocess.run(["pkill", "-KILL", "-f", str(t)])
        shutil.rmtree(t, ignore_errors=True)


def cut(*_):
    raise KeyboardInterrupt


signal.signal(signal.SIGTERM, cut)     # a time limit, for example. Without this nothing above runs


def listen(path):
    s = socket.socket(socket.AF_UNIX)
    s.bind(str(path))
    s.listen()
    return s


class Here:
    here = staticmethod(lambda uid: "1")


class Whole(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.made = Path(tempfile.mkdtemp(prefix="hx-models-"))
        for kind in ("chat", "embed", "rerank"):
            make_tiny_gguf.make(cls.made / f"{kind}.gguf", kind)
        make_tiny_gguf.make(cls.made / "slow.gguf", "chat", 1024, 8, "Slow test model")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.made)

    def setUp(self):
        self.t = Path(tempfile.mkdtemp(prefix="hx-m-")); FOLDERS.append(self.t)
        for d in ("home", "keephome", "run", "models", "ready"):
            (self.t / d).mkdir(mode=0o700)
        self.alive, self.servers = [], []
        self.obs, self.where = False, None

    def tearDown(self):
        # First nobody new comes in, and then end() also refuses the one who is about to start the program (_kill() alone did not).
        for server in self.servers:
            server.shutdown(); server.server_close()
        for s in self.alive:
            s.end()
        self.assertEqual(subprocess.run(["pgrep", "-f", str(self.t)], capture_output=True, text=True).stdout.split(), [], "something was left running")
        shutil.rmtree(self.t); FOLDERS.remove(self.t)

    # ---- both ends
    def start(self, core=ME, program=PROGRAM, **more):
        path = self.t / "ask.sock"
        path.unlink(missing_ok=True)
        s = service.Service(self.t / "home", self.t / "run", core, self.t / "models", program,
                            obs=lambda: self.obs, card=lambda _: self.where, **more)
        self.alive.append(s)
        server = service.Server(listen(path), s, idle=9999)
        threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True).start()
        self.servers.append(server)
        return s

    def ask(self, path, body=None, timeout=120):
        line = service._Http(str(self.t / "ask.sock"), timeout)
        line.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body))
        reply = line.getresponse()
        value = json.loads(reply.read())
        line.close()
        return reply.status, value

    def keeper(self, core=-1, owner=ME, desk=Here):
        path = self.t / "keep.sock"
        path.unlink(missing_ok=True)
        k = keep.Keeper(self.t / "keephome", core, desk, lambda: owner, self.t / "models", self.t / "ready", self.t / "run/status.json")
        s = listen(path)

        def loop():
            while True:
                try:
                    line, _ = s.accept()
                except OSError:
                    return
                threading.Thread(target=k.handle, args=(line,), daemon=True).start()
        threading.Thread(target=loop, daemon=True).start()
        self.addCleanup(s.close)
        return k

    def tell(self, asked, file=None, yes=True):
        """(the last answer, the offer)"""
        with socket.socket(socket.AF_UNIX) as line:
            line.settimeout(60)
            line.connect(str(self.t / "keep.sock"))
            extra = []
            if file:
                f = open(file, "rb")
                self.addCleanup(f.close)
                extra = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [f.fileno()]))]
            line.sendmsg([json.dumps(asked).encode() + b"\n"], extra)
            offer = None
            for raw in line.makefile("rb"):
                row = json.loads(raw)
                if "offer" in row:
                    offer = row["offer"]
                    said = yes(offer) if callable(yes) else offer["sha256"] if yes else "no"
                    line.sendall(json.dumps({"yes": said}).encode() + b"\n")
                elif "ok" in row:
                    return row, offer
        return None, offer

    def put(self, name, **more):
        """A model straight into the folder, as the keeper leaves it."""
        raw = (self.made / f"{name}.gguf").read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        with open(self.made / f"{name}.gguf", "rb") as f:
            row = {**gguf.about(f), "name": name, "size": len(raw), "sha256": sha, "from": "owner", "state": "kept", **more}
        (self.t / "models" / f"{sha[:24]}.gguf").write_bytes(raw)
        (self.t / "models" / f"{sha[:24]}.json").write_text(json.dumps(row))
        return sha[:24]

    # ---- the service
    def test_temporary_model_trial(self):
        """Exercise actual service routing and cleanup. These random weights cannot prove answer quality."""
        self.put("chat")
        s = self.start()
        self.assertEqual(set(self.ask("/trials")[1]["numbers"]) - {417}, {412})
        code, result = self.ask("/trials", {"number": 412, "texts": ["Hello"]})
        self.assertEqual(code, 200, result)
        self.assertEqual(result["transport"], "unix")
        self.assertGreater(result["residency"]["rss_bytes"], 0)
        self.assertGreater(result["answer"]["completion_tokens"], 0)
        self.assertIsNone(s.proc)
        self.assertFalse(self.ask("/status")[1]["running"])
        self.assertEqual(self.ask("/trials", {"number": 401, "texts": ["Hello"]})[0], 503)
        self.ask("/stop", {})
        self.assertEqual(self.ask("/trials", {"number": 412, "texts": ["Hello"]})[0], 423)

    def test_answers_and_says_it_is_the_processor(self):
        self.put("chat")
        s = self.start()
        code, said = self.ask("/v1/chat/completions", CHAT)
        self.assertEqual(code, 200, said)
        self.assertGreater(said["usage"]["completion_tokens"], 0)
        self.assertLessEqual(said["usage"]["completion_tokens"], service.MAX_OUT)
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 5})[1]["usage"]["completion_tokens"], 5)
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 99999})[1]["usage"]["completion_tokens"], service.MAX_OUT)
        _, now = self.ask("/status")
        self.assertEqual((now["running"], now["model"], now["where"]), (True, "chat", "processor"))
        self.assertIn("slower", now["why"])
        self.assertEqual((self.t / "run/engine.sock").stat().st_mode & 0o22, 0, "only the service's own account may connect")
        inside = Path(f"/proc/{s.proc.pid}/net/unix").read_text()
        self.assertIn("engine.sock", inside)
        sockets = {os.readlink(p) for p in Path(f"/proc/{s.proc.pid}/fd").iterdir() if p.exists()}
        for table in ("tcp", "tcp6", "udp", "udp6"):
            rows = Path(f"/proc/{s.proc.pid}/net/{table}").read_text().splitlines()[1:]
            self.assertFalse(sockets & {f"socket:[{r.split()[9]}]" for r in rows}, "the program opened a network socket")

    def test_embeddings_and_rerank(self):
        self.put("embed")
        self.put("rerank")
        self.start()
        code, said = self.ask("/v1/embeddings", {"input": ["one", "two words"]})
        self.assertEqual((code, len(said["data"]), len(said["data"][0]["embedding"])), (200, 2, 64))
        code, said = self.ask("/v1/rerank", {"query": "a", "documents": ["b", "c"]})
        self.assertEqual((code, len(said["results"])), (200, 2))
        code, said = self.ask("/v1/chat/completions", CHAT)
        self.assertEqual(code, 404)
        self.assertIn("no local model for answers", said["error"]["message"])

    def test_nothing_a_person_said_reaches_the_log(self):
        """What the service and the model program write goes to the system log. A made-up word is sent in good, broken and far too
        long requests. The program is then told to talk a lot, and still nothing arrives. Into a file of its own the word does come,
        so this test can see it. (At its quietest, level 1, the program still prints a grammar it cannot read, word for word.)"""
        word = "xylophonequartz"
        asked = [("/v1/chat/completions", b) for b in (
            {"messages": [{"role": "user", "content": word}], "max_tokens": 4}, {"messages": [{"role": "user", "content": (word + " ") * 9000}]},
            {"messages": [{"role": word, "content": word}]}, {"messages": word}, {"messages": [{"role": "user", "content": {word: word}}]},
            {"messages": [{"role": "user", "content": [{"type": word, "text": word}]}]}, {"messages": [{"role": "user", "content": word}], "stop": {word: 1}},
            {"messages": [{"role": "user", "content": word}], "response_format": {"type": "json_schema", "json_schema": {"schema": {"type": word}}}, "grammar": word},
            {"messages": [{"role": "user", "content": word}], "tools": [{word: word}], "tool_choice": word})]
        self.put("chat")
        log, talk = self.t / "log", self.t / "talk"
        for name, to in (("loud", ""), ("filed", f">>{talk} 2>&1")):
            (self.t / name).write_text(f'#!/bin/sh\nfor a; do shift; [ "$b" = -lv ] && a=9; b=$a; set -- "$@" "$a"; done\nexec {PROGRAM} "$@" {to}\n')
            (self.t / name).chmod(0o755)
        old = os.dup(2)
        try:
            for program in (PROGRAM, str(self.t / "loud"), str(self.t / "filed")):
                with log.open("ab") as f:
                    os.dup2(f.fileno(), 2)
                s = self.start(program=program)
                codes = [self.ask(*a)[0] for a in asked]
                s._kill()
                os.dup2(old, 2)
                self.assertEqual(codes[0], 200)
                self.assertTrue(set(codes) - {200}, "none of the broken ones was broken")
                self.assertNotIn(word, log.read_text(errors="replace"))
            self.assertIn(word, talk.read_text(errors="replace"), "this test would not have seen it")
        finally:
            os.dup2(old, 2); os.close(old)

    def test_only_the_core(self):
        self.put("chat")
        s = self.start(core=ME + 1)
        with self.assertRaises((ConnectionError, http.client.HTTPException)):
            self.ask("/status")
        with self.assertRaises((ConnectionError, http.client.HTTPException)):
            self.ask("/v1/chat/completions", CHAT)
        self.assertIsNone(s.proc, "nothing was started for a stranger")

    def slow_answer(self):
        out = {}
        job = threading.Thread(target=lambda: out.update(zip(("code", "said"), self.ask("/v1/chat/completions", CHAT))))
        job.start()
        s = self.alive[-1]
        until = time.monotonic() + 60
        while time.monotonic() < until:   # really in the middle of an answer: the processor is busy after the load
            if s.proc and self.ask("/status")[1]["running"] and s.why:
                time.sleep(2)
                break
            time.sleep(0.1)
        self.assertTrue(job.is_alive(), out)
        return job, out

    def test_stop_in_the_middle_and_after_a_power_cut(self):
        self.put("slow")
        s = self.start()
        job, out = self.slow_answer()
        pid, began = s.proc.pid, time.monotonic()
        stop = threading.Thread(target=self.ask, args=("/stop", {}))
        stop.start()
        job.join(10)
        self.assertLess(time.monotonic() - began, 2)
        stop.join()   # it is on the disk too
        self.assertEqual((out["code"], out["said"]["error"]["message"]), (423, service.STOPPED))
        self.assertFalse(Path(f"/proc/{pid}").exists(), "the program and its memory are gone")
        self.assertEqual(self.ask("/v1/chat/completions", CHAT)[0], 423)
        self.start()   # as after a power cut: a new process, the same disk
        self.assertEqual(self.ask("/v1/chat/completions", CHAT)[0], 423)
        self.assertEqual(self.ask("/status")[1]["stopped"], True)
        self.ask("/clear", {})
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 2})[0], 200)

    def test_one_at_a_time_and_hanging_up(self):
        self.put("slow")
        s = self.start()
        with patch.object(service, "WAIT_SECONDS", 1):
            line = service._Http(str(self.t / "ask.sock"), 60)
            line.request("POST", "/v1/chat/completions", json.dumps(CHAT))
            time.sleep(6)
            self.assertTrue(s.job.locked())
            code, said = self.ask("/v1/chat/completions", CHAT)
            self.assertEqual(code, 503)
            self.assertIn("busy", said["error"]["message"])
            line.close()   # the person closed the window
            for _ in range(50):
                if not s.job.locked():
                    break
                time.sleep(0.1)
        self.assertFalse(s.job.locked())
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 2})[0], 200)

    def test_end_one_answer_then_go_on(self):
        self.put("slow")
        self.start()
        job, out = self.slow_answer()
        self.ask("/end", {})
        job.join(3)
        self.assertEqual((out["code"], out["said"]["error"]["message"]), (423, service.ENDED))
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 2})[0], 200)

    def test_a_broken_model_file(self):
        name = self.put("slow")
        file = self.t / "models" / f"{name}.gguf"
        raw = bytearray(file.read_bytes())
        raw[400:4000] = b"\xff" * 3600   # damaged after it was added; the size still fits
        file.write_bytes(raw)
        self.start()
        code, said = self.ask("/v1/chat/completions", CHAT)
        self.assertEqual(code, 502)
        self.assertIn("slow would not start", said["error"]["message"])
        self.put("chat")   # another one takes over, and it says so
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 2})[0], 200)
        self.assertIn("chat", self.ask("/status")[1]["model"])

    def test_the_program_dies(self):
        self.put("slow")
        s = self.start()
        job, out = self.slow_answer()
        s.proc.kill()
        job.join(5)
        self.assertEqual(out["code"], 502)
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 2})[0], 200)

    def test_nonsense(self):
        self.start()
        self.assertEqual(self.ask("/v1/chat/completions", [])[0], 400)
        self.assertEqual(self.ask("/slots", {})[0], 404)
        self.assertEqual(self.ask("/slots")[0], 404)
        line = service._Http(str(self.t / "ask.sock"), 20)
        line.putrequest("POST", "/v1/chat/completions")
        line.putheader("Content-Length", str(service.MAX_BODY + 9))
        line.endheaders()
        self.assertEqual(line.getresponse().status, 413)

    @unittest.skipUnless(os.environ.get("HX_MODELS_TEST_SOFT_CARD"), "needs a software Vulkan driver")
    def test_the_card_road_on_a_software_card(self):
        """The same words as for a real card, on Mesa's software driver. It proves the road, not a card."""
        self.where = service.card(PROGRAM)
        self.assertIsNotNone(self.where)
        self.put("chat")
        s = self.start()
        s.full = False
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 5})[0], 200)
        now = self.ask("/status")[1]
        self.assertEqual((now["where"], now["card"]), ("card", self.where["name"]), now)
        self.obs = True
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 5})[0], 200)
        now = self.ask("/status")[1]
        self.assertEqual(now["where"], "processor")
        self.assertIn("OBS", now["why"])

    # ---- the keeper
    def test_add_then_use_then_remove(self):
        self.keeper()
        self.start()
        shutil.copy(self.made / "chat.gguf", self.t / "My Model_v1.gguf")
        said, offer = self.tell({"add": "/some/where/My Model_v1.gguf"}, self.t / "My Model_v1.gguf")
        self.assertTrue(said["ok"], said)
        raw = (self.t / "My Model_v1.gguf").read_bytes()
        self.assertEqual((offer["name"], offer["size"], offer["sha256"], offer["kind"]),
                         ("My Model_v1", len(raw), hashlib.sha256(raw).hexdigest(), "chat"))
        kept = self.t / "models" / f"{said['id']}.gguf"
        self.assertEqual((kept.read_bytes(), oct(kept.stat().st_mode & 0o777)), (raw, "0o640"))
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 2})[0], 200)
        listed = self.tell({"list": True})[0]
        self.assertEqual((listed["models"][0]["name"], listed["now"]["model"], listed["now"]["where"]), ("My Model_v1", "My Model_v1", "processor"))
        self.assertIn("already have", self.tell({"add": "x"}, self.t / "My Model_v1.gguf")[0]["error"])
        self.assertTrue(self.tell({"remove": said["id"]})[0]["ok"])
        self.assertEqual(list((self.t / "models").iterdir()), [])
        self.assertEqual(self.ask("/v1/chat/completions", CHAT)[0], 404, "removed means it is not used from memory either")

    def test_no_yes_no_copy(self):
        self.keeper()
        for yes in (False, lambda o: "0" * 64):
            said, offer = self.tell({"add": "x.gguf"}, self.made / "chat.gguf", yes)
            self.assertFalse(said["ok"])
            self.assertIsNotNone(offer)
        self.assertFalse(self.tell({"add": "x.gguf"})[0]["ok"], "a name without the file")
        self.assertEqual(list((self.t / "models").iterdir()), [])

    def test_bad_files(self):
        self.keeper()
        whole = (self.made / "chat.gguf").read_bytes()
        for name, raw in (("cut", whole[:200_000]), ("cut early", whole[:900]), ("text", b"hello" * 99), ("empty", b""),
                          ("lies", b"GGUF" + b"\x03\0\0\0" + b"\xff" * 64), ("tensors", b"\x40" + bytes(7) + b'{"a":{"data_offsets":[0,999]}}' + bytes(60))):
            (self.t / "bad").write_bytes(raw)
            said, offer = self.tell({"add": name}, self.t / "bad")
            self.assertFalse(said["ok"], name)
            self.assertIsNone(offer, name)
        self.assertIn("not a file", self.tell({"add": "x"}, "/dev/zero")[0]["error"])
        self.assertEqual(list((self.t / "models").iterdir()), [])

    def test_changed_while_waiting_for_the_yes(self):
        self.keeper()
        shutil.copy(self.made / "chat.gguf", self.t / "f.gguf")

        def swap(offer):
            with open(self.t / "f.gguf", "r+b") as f:
                f.seek(-50, 2)
                f.write(b"changed")
            return offer["sha256"]
        self.assertIn("does not match", self.tell({"add": "f"}, self.t / "f.gguf", swap)[0]["error"])
        self.assertEqual(list((self.t / "models").iterdir()), [])

    def test_too_little_disk(self):
        self.keeper()
        usage = shutil.disk_usage(self.t)
        full = type(usage)(usage.total, usage.total - 1, 1)
        with patch("shutil.disk_usage", lambda _: full):
            said, offer = self.tell({"add": "x"}, self.made / "chat.gguf")
        self.assertIsNone(offer)
        self.assertIn("Not enough free space", said["error"])
        calls = []

        def soon(_):   # full only once the copy has begun
            calls.append(1)
            return usage if len(calls) <= 4 else full
        with patch("shutil.disk_usage", soon):
            said, offer = self.tell({"add": "x"}, self.made / "slow.gguf")
        self.assertIsNotNone(offer)
        self.assertIn("Not enough free space", said["error"])
        self.assertEqual(list((self.t / "models").iterdir()), [])

    def test_strangers_and_a_locked_screen(self):
        class Locked:
            here = staticmethod(lambda uid: None)
        for more in (dict(owner=ME + 1), dict(desk=Locked)):
            self.keeper(**more)
            for asked in ({"list": True}, {"add": "x"}, {"remove": "0" * 24}, {"stop": True}, {"take": {}}):
                self.assertIn("Only the owner", self.tell(asked, self.made / "chat.gguf")[0]["error"])
        self.assertEqual(list((self.t / "models").iterdir()), [])

    def test_a_yes_from_another_login_session_does_not_count(self):
        class Desk:
            session = "1"
            here = classmethod(lambda cls, uid: cls.session)
        self.keeper(desk=Desk)
        said, offer = self.tell({"add": "x"}, self.made / "chat.gguf", lambda offer: (setattr(Desk, "session", "2"), offer["sha256"])[1])
        self.assertTrue(offer)
        self.assertIn("locked or left", said["error"])
        self.assertEqual(list((self.t / "models").iterdir()), [])
        self.assertTrue(self.tell({"add": "x"}, self.made / "chat.gguf")[0]["ok"], "the same session still can")

    def test_a_power_cut_in_the_middle_of_a_copy(self):
        for left in ("a" * 24 + ".part", "b" * 24 + ".gguf"):
            (self.t / "models" / left).write_bytes(b"half")
        good = self.put("chat")
        self.keeper()
        self.assertEqual({p.name for p in (self.t / "models").iterdir()}, {good + ".gguf", good + ".json"})

    def test_the_scouts_road_and_stop(self):
        """The core brings only what stands in the download service's ready folder."""
        self.keeper(core=ME, owner=-1)
        place = self.t / "ready" / ("c" * 24)
        place.mkdir()
        shutil.copy(self.made / "chat.gguf", place / "m.gguf")
        sha = hashlib.sha256((place / "m.gguf").read_bytes()).hexdigest()
        item = {"folder": "c" * 24, "file": "m.gguf", "sha256": sha, "name": "maker/m"}
        os.symlink(self.made / "slow.gguf", place / "out.gguf")
        for bad in ({"folder": "../../x"}, {"file": "../m.gguf"}, {"file": "out.gguf"}, {"file": "none.gguf"}, {"sha256": "1" * 64}):
            self.assertFalse(self.tell({"take": {**item, **bad}})[0]["ok"], bad)
        self.assertFalse(self.tell({"add": "x"}, self.made / "chat.gguf")[0]["ok"], "the core cannot add a file of its own")
        self.tell({"stop": True})
        self.assertIn("STOP is on", self.tell({"take": item})[0]["error"])
        self.keeper(core=ME, owner=-1)
        self.assertIn("STOP is on", self.tell({"take": item})[0]["error"], "still stopped after a restart")
        self.tell({"clear": True})
        name = self.tell({"take": item})[0]["id"]
        self.assertEqual(self.tell({"list": True})[0]["models"], [], "on trial, not in use")
        self.start()
        self.assertEqual(self.ask("/v1/chat/completions", CHAT)[0], 404)
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "model": name, "max_tokens": 2})[0], 200)
        self.assertTrue(self.tell({"kept": name})[0]["ok"])
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 2})[0], 200)
        self.assertTrue(self.tell({"drop": name})[0]["ok"])
        mine = self.put("embed")
        self.assertIn("only you", self.tell({"drop": mine})[0]["error"])

    def test_gone_means_the_file_itself(self):
        k = self.keeper(core=ME)
        folder, name, real = self.t / "models", "a" * 24, os.unlink
        def put(size=5, **row):
            (folder / f"{name}.gguf").write_bytes(b"model")
            (folder / f"{name}.json").write_text(json.dumps({"format": "gguf", "size": size, "sha256": "a" * 64, "kind": "chat", "name": "x", "from": "scout", "state": "kept", **row}))
        def stuck(p, *a, **kw):
            if str(p).endswith(".gguf"):
                raise PermissionError(1, "no")
            return real(p, *a, **kw)
        for size in (5, 9):                                             # a whole one, and a cut one that no list shows
            put(size)
            with patch.object(keep.os, "unlink", stuck):
                for _ in range(2):
                    self.assertFalse(self.tell({"drop": name})[0]["ok"]); self.assertTrue((folder / f"{name}.gguf").exists())
            self.assertEqual(any(r["id"] == name for r in keep.models(folder)), size == 5, "it stays on the list, to try again")
            self.assertEqual(self.tell({"drop": name})[0], {"ok": True, "gone": True}); self.assertEqual(list(folder.glob(name + "*")), [])
            self.assertEqual(self.tell({"drop": name})[0], {"ok": True, "gone": True}, "twice")
        put(); (folder / f"{name}.json").unlink()                       # what an older version left
        self.assertTrue(self.tell({"drop": name})[0]["gone"]); self.assertFalse((folder / f"{name}.gguf").exists())
        put(9, **{"from": "owner"})
        self.assertIn("only you", self.tell({"drop": name})[0]["error"]); self.assertTrue((folder / f"{name}.gguf").exists())
        for bad in ("../x", None, "A" * 24):
            self.assertFalse(self.tell({"drop": bad})[0]["ok"])

    @unittest.skipUnless(os.environ.get("HX_MODELS_PAGE"), "needs GTK 3 and a display; HX_MODELS_PAGE=picture.png")
    def test_the_models_page(self):
        """The real page in real GTK, with the real keeper behind it: pick, yes, listed, removed."""
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk
        sys.path.insert(0, str(HERE / "overlay/usr/libexec/hexgenie"))
        import troll_models_ui as ui
        self.keeper()
        said = []

        class Ask:   # what the page uses of the Ask Trollie window
            def __init__(self, Gtk, GLib, parent, *rest):
                self._gtk, self._idle, self._stack = Gtk, GLib.idle_add, Gtk.Stack()
                self._profiles, bar = Gtk.Button(label="Profiles"), Gtk.Box()
                bar.pack_end(self._profiles, False, False, 0)
                ask = Gtk.Box()
                ask.pack_start(bar, True, True, 0)
                self._stack.add_named(ask, "ask")
                self.dialog = Gtk.OffscreenWindow()
                self.dialog.set_default_size(640, 380)
                self.dialog.add(self._stack)
                self.dialog.show_all()

                class Intent:
                    closed = threading.Event()

                    @staticmethod
                    def _exchange(path, body):
                        said.append((path, body["text"]))
                        return {"why_line": "I stopped the local model and gave its memory back."}
                self._intent = Intent

        def wait(good):
            until = time.monotonic() + 30
            while not good() and time.monotonic() < until:
                Gtk.main_iteration_do(False)
                time.sleep(0.005)
            self.assertTrue(good(), page._models_note.get_text())
        note = lambda words: lambda: words in page._models_note.get_text()  # noqa: E731
        with patch.object(ui.keeper, "__defaults__", (*ui.keeper.__defaults__[:-1], str(self.t / "keep.sock"))):
            page = ui.with_models(Ask)(Gtk, GLib, None)
            page._show_models()
            wait(note("no local model yet"))
            asked = []
            page._sure = lambda text, yes: bool(asked.append(text)) or len(asked) > 1
            shutil.copy(self.made / "slow.gguf", self.t / "My Model.gguf")
            page._add_model(str(self.t / "My Model.gguf"))
            wait(note("Nothing was copied"))
            page._add_model(str(self.t / "My Model.gguf"))
            wait(note("The model is ready"))
            self.assertIn("My Model\n322 MB (337,755,040 bytes)\nSHA-256 ", asked[1])
            wait(lambda: len(page._models_list.get_children()) == 1)
            page._stop_model()
            wait(note("gave its memory back"))
            self.assertEqual(said, [("/api/comp/intent/plan", "stop the answer")])
            (self.t / "run/status.json").write_text(json.dumps({"running": True, "stopped": False, "model": "My Model", "where": "processor", "card": "",
                                                                "why": "It runs on the processor because OBS has the graphics card. That is slower."}))
            page._show_models()
            wait(note("In use: My Model, on the processor"))
            for _ in range(200):
                Gtk.main_iteration_do(False)
            page.dialog.get_pixbuf().savev(os.environ["HX_MODELS_PAGE"], "png", [], [])
            page._remove_model({"id": next((self.t / "models").glob("*.json")).stem, "name": "My Model", "size": 9})
            wait(note("My Model is removed"))
            page._add_model("/dev/null/x")
            wait(note("could not be opened"))

    def test_two_real_processes_with_socket_activation(self):
        """The unit's own command, with a listening socket as descriptor 3, killed hard and started again."""
        self.put("chat")
        env = {**os.environ, "PYTHONPATH": str(HERE.parents[2]), "STATE_DIRECTORY": str(self.t / "home"), "RUNTIME_DIRECTORY": str(self.t / "run"),
               "HX_MODELS_CORE": __import__("pwd").getpwuid(ME).pw_name, "HX_MODELS_FOLDER": str(self.t / "models"), "HX_MODELS_IDLE": "3"}
        s = listen(self.t / "ask.sock")

        def begin():
            return subprocess.Popen([sys.executable, "-B", "-c", f"import os;os.dup2({s.fileno()},3);import runpy;"
                                     "runpy.run_module('scaffold.local_models.service',run_name='__main__')"], env=env, pass_fds=(s.fileno(), 3) if s.fileno() != 3 else (3,))
        one = begin()
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 2})[0], 200)
        self.ask("/stop", {})
        one.kill()
        one.wait()
        two = begin()
        self.assertEqual(self.ask("/v1/chat/completions", CHAT)[0], 423)
        self.ask("/clear", {})
        self.assertEqual(self.ask("/v1/chat/completions", {**CHAT, "max_tokens": 2})[0], 200)
        self.assertEqual(two.wait(20), 0, "it ends by itself when nobody asks")
        left = subprocess.run(["pgrep", "-f", str(self.t)], capture_output=True, text=True).stdout.split()
        self.assertEqual(left, [], "the model program ended with it")


class StopAtTheEnd(unittest.TestCase):
    """STOP while the last bytes are being settled on the drive. The program that runs models is not needed for this."""
    def test_a_copy_is_not_named_after_stop(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "models").mkdir(); (t / "raw").write_bytes(b"x" * 100)
            k = keep.Keeper(t / "home", -1, Here, lambda: ME, t / "models", t / "ready", t / "status.json")
            a, b = socket.socketpair()
            real, presses = os.fsync, [1]
            def settle(fd):
                real(fd)
                if presses:
                    presses.pop(); k.halt += 1
            digest = hashlib.sha256(b"x" * 100).hexdigest()
            with a, b, open(t / "raw", "rb") as f:
                with patch.object(keep.os, "fsync", settle), self.assertRaises(keep.Refused):
                    k._copy(f, 100, digest, {"format": "gguf"}, k.halt, a)
                self.assertEqual(list((t / "models").iterdir()), [])
                k._copy(f, 100, digest, {"format": "gguf"}, k.halt, a)                # and without STOP it is there
            self.assertEqual(len(list((t / "models").iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
