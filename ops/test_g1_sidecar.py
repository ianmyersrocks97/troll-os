"""Checks for ops/g1_sidecar.py. Run: <pinned runtime>/Scripts/python.exe -IB ops/test_g1_sidecar.py

Offline tests need nothing. The Live class starts one disposable LiteLLM on an ephemeral
127.0.0.1 port in front of two closed synthetic in-process backends (canned text, no model,
no GPU, no external network) and writes only under D:/hive-work/genesis-checks-1217/sidecar.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import g1_sidecar as sc

B = sc.g1_backends(40001, 40002)
USER = [{"role": "user", "content": "hi"}]


class Backend:
    """Closed synthetic completion backend. mode: ok | fail | redirect."""

    def __init__(self, mode="ok"):
        outer, self.mode, self.hits, self.auth = self, mode, [], []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.hits.append(json.loads(body))
                outer.auth.append(self.headers.get("Authorization"))
                if outer.mode == "fail":
                    return self.reply(500, {"error": "synthetic"})
                if outer.mode == "redirect":
                    self.send_response(302)
                    self.send_header("Location", "http://127.0.0.1:1/")
                    self.send_header("Content-Length", "0")
                    return self.end_headers()
                self.reply(200, {"id": "x", "object": "chat.completion", "created": 1, "model": "synthetic",
                                 "choices": [{"index": 0, "finish_reason": "stop",
                                              "message": {"role": "assistant", "content": "SYNTHETIC"}}],
                                 "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})

            def reply(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Offline(unittest.TestCase):
    def bad(self, backends):
        with self.assertRaises(sc.SidecarError):
            sc.validate_backends(backends)

    def test_backend_validation(self):
        self.assertEqual([b.alias for b in sc.validate_backends(B)], sorted(sc.ALIASES))
        n, g = B
        for port in (1234, 4000, 8080, 4318, 80, 70000, True, "5000", None, 1023):
            self.bad([sc.Backend(n.alias, port, n.model), g])
        self.bad([sc.Backend(n.alias, 40002, n.model), g])  # duplicate port
        self.bad([n, sc.Backend("g1-other", 40003, "m")])  # alias set
        self.bad([n, n])
        self.bad([n])
        self.bad([n, g, g])
        self.bad([sc.Backend(n.alias, 40001, n.model, host="0.0.0.0"), g])
        self.bad([sc.Backend(n.alias, 40001, n.model, host="localhost"), g])
        for model in ("", "a b", "x\ny", "../x", "a;b", "é", "m" * 65, 5):
            self.bad([sc.Backend(n.alias, 40001, model), g])
        self.bad([dict(alias=n.alias), g])

    def test_config_has_no_secret_remote_retry_or_otel(self):
        text = sc.render_config(B)
        self.assertEqual(sorted(set(__import__("re").findall(r"api_base: \"([^\"]+)\"", text))),
                         ["http://127.0.0.1:40001/v1", "http://127.0.0.1:40002/v1"])
        for banned in ("otel", "OTEL", "langfuse", "sk-", "http://localhost", "https://", "0.0.0.0", "azure", "anthropic"):
            self.assertNotIn(banned, text)
        self.assertIn("os.environ/LITELLM_MASTER_KEY", text)
        self.assertEqual(text.count("max_retries: 0"), 3)
        try:
            import yaml
        except ImportError:
            return
        cfg = yaml.safe_load(text)
        self.assertEqual([m["model_name"] for m in cfg["model_list"]], sorted(sc.ALIASES))
        self.assertEqual(cfg["router_settings"]["fallbacks"], [])
        self.assertEqual(cfg["router_settings"]["num_retries"], 0)
        self.assertEqual(cfg["litellm_settings"]["callbacks"], [])
        self.assertEqual(cfg["litellm_settings"]["num_retries"], 0)
        self.assertTrue(all(m["litellm_params"]["max_retries"] == 0 for m in cfg["model_list"]))

    def test_key_is_random_and_env_is_allowlisted(self):
        a, b = sc.new_key(), sc.new_key()
        self.assertNotEqual(a, b)
        self.assertGreaterEqual(len(a), 40)
        canaries = {"OPENAI_API_KEY": "canary1", "ANTHROPIC_API_KEY": "canary2", "NVIDIA_API_KEY": "canary3",
                    "HTTPS_PROXY": "http://canary4", "OTEL_EXPORTER_OTLP_ENDPOINT": "http://canary5",
                    "LITELLM_MASTER_KEY": "canary6", "CLAUDE_CODE_OAUTH_TOKEN": "canary7"}
        os.environ.update(canaries)
        try:
            env = sc.child_env(Path("D:/hive-work/genesis-checks-1217/sidecar/s-x"), a)
        finally:
            for k in canaries:
                del os.environ[k]
        self.assertEqual(env["LITELLM_MASTER_KEY"], a)
        self.assertFalse(any("canary" in v for v in env.values()))
        self.assertEqual(env["OTEL_SDK_DISABLED"], "true")
        extra = {k for k in env if k.upper().startswith("OTEL") or k.upper().endswith(("_KEY", "_TOKEN"))}
        self.assertEqual(extra, {"OTEL_SDK_DISABLED", "OTEL_TRACES_EXPORTER", "OTEL_METRICS_EXPORTER",
                                 "OTEL_LOGS_EXPORTER", "LITELLM_MASTER_KEY"})
        self.assertFalse(any("OTLP" in k.upper() for k in env))

    def test_request_validation(self):
        ok = sc.check_request("g1-gptoss-cpu", USER, 64, 0.5)
        self.assertEqual(json.loads(ok), {"model": "g1-gptoss-cpu", "messages": USER, "max_tokens": 64,
                                          "stream": False, "temperature": 0.5})
        for args in (("g1-other", USER, 8, None), ("g1-gptoss-cpu", [], 8, None),
                     ("g1-gptoss-cpu", USER * 9, 8, None), ("g1-gptoss-cpu", USER, 0, None),
                     ("g1-gptoss-cpu", USER, 129, None), ("g1-gptoss-cpu", USER, True, None),
                     ("g1-gptoss-cpu", USER, "8", None), ("g1-gptoss-cpu", USER, 8, 3),
                     ("g1-gptoss-cpu", USER, 8, True), ("g1-gptoss-cpu", "hi", 8, None),
                     ("g1-gptoss-cpu", [{"role": "tool", "content": "x"}], 8, None),
                     ("g1-gptoss-cpu", [{"role": "user", "content": ""}], 8, None),
                     ("g1-gptoss-cpu", [{"role": "user", "content": "x", "name": "n"}], 8, None),
                     ("g1-gptoss-cpu", [{"role": "user", "content": ["x"]}], 8, None),
                     ("g1-gptoss-cpu", [{"role": "user", "content": "x" * 8193}], 8, None)):
            with self.subTest(args=str(args)[:60]), self.assertRaises(sc.SidecarError):
                sc.check_request(*args)

    def test_reply_validation(self):
        base = "http://127.0.0.1:40001/v1"
        good = json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
                           "usage": {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5}}).encode()
        out = sc.check_reply(good, "g1-nanbeige-cpu", {"x-litellm-model-api-base": base + "/"}, base)
        self.assertEqual((out["text"], out["usage"]), ("ok", {"prompt_tokens": 2, "completion_tokens": 3}))
        sc.check_reply(good, "g1-nanbeige-cpu", {}, base)
        with self.assertRaises(sc.SidecarError):
            sc.check_reply(good, "g1-nanbeige-cpu", {"x-litellm-model-api-base": "http://127.0.0.1:40002/v1"}, base)
        for raw in (b"", b"[]", b"{}", b'{"choices":[]}', b'{"choices":[{"message":{"content":5}}]}',
                    json.dumps({"choices": [{"message": {"content": "x" * 16385}}]}).encode()):
            with self.assertRaises(sc.SidecarError):
                sc.check_reply(raw, "g1-nanbeige-cpu", {}, base)

    def test_http_is_bounded_and_does_not_follow_redirects(self):
        redirect = Backend("redirect")
        try:
            status, headers, _ = sc._http(redirect.port, "POST", "/x", body=b"{}")
            self.assertEqual(status, 302)
            self.assertEqual(len(redirect.hits), 1)  # the Location target was never contacted
        finally:
            redirect.close()
        with socket.socket() as srv:  # silent server: the deadline must fire
            srv.bind(("127.0.0.1", 0))
            srv.listen(1)
            with self.assertRaises(OSError):
                sc._http(srv.getsockname()[1], "GET", "/", timeout=.5)

    def test_runtime_pins_hold(self):
        sc.verify_runtime()

    def test_start_refuses_unbound_backend_before_spawning(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            free = s.getsockname()[1]  # released: nothing listens
        sidecar = sc.Sidecar(sc.g1_backends(free, free + 1))
        with self.assertRaisesRegex(sc.SidecarError, "not bound"):
            sidecar.start()
        self.assertIsNone(sidecar.proc)
        self.assertIsNone(sidecar.session)

    def test_job_kills_the_whole_tree_and_close_is_idempotent(self):
        import windows_isolation as wi
        scratch = sc.SCRATCH / "job-test"
        scratch.mkdir(parents=True, exist_ok=True)
        log = scratch / "child.log"
        log.unlink(missing_ok=True)
        code = "import subprocess,sys,time;subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);time.sleep(60)"
        proc, job = sc.spawn_in_job([sc.PY / "python.exe", "-I", "-c", code], sc.child_env(scratch, "k"), scratch, log)
        try:
            deadline = __import__("time").time() + 20
            while len(sc.job_pids(job)) < 3 and __import__("time").time() < deadline:  # shim + interpreter + grandchild
                __import__("time").sleep(.2)
            pids = sc.job_pids(job)
            self.assertGreaterEqual(len(pids), 2)
        finally:
            wi.close(job)
        proc.wait(15)
        __import__("time").sleep(1)
        alive = [p for p in pids if _alive(p)]
        self.assertEqual(alive, [])
        log.unlink(missing_ok=True)
        scratch.rmdir()


_alive = sc._alive


class Live(unittest.TestCase):
    def test_full_lifecycle_probe_completion_no_retry_no_fallback_no_leak(self):
        good, broken = Backend("ok"), Backend("fail")
        guarded = {1234, 4000, 8080, 4318}
        before = _listeners(guarded)
        sidecar = sc.Sidecar([sc.Backend("g1-nanbeige-cpu", good.port, "nanbeige4.3-3b"),
                              sc.Backend("g1-gptoss-cpu", broken.port, "openai/gpt-oss-20b")])
        try:
            with sidecar as live:
                self.assertEqual(live.probe()["aliases"], sorted(sc.ALIASES))
                key, session, port = live._key, live.session, live.port
                self.assertNotIn(port, guarded)
                self.assertTrue((session / "config.yaml").exists())
                self.assertNotIn(key.encode(), (session / "config.yaml").read_bytes())

                answer = live.complete("g1-nanbeige-cpu", USER, max_tokens=16)
                self.assertEqual(answer["text"], "SYNTHETIC")
                self.assertEqual(len(good.hits), 1)
                self.assertEqual(good.hits[0]["model"], "nanbeige4.3-3b")
                self.assertEqual(good.hits[0]["max_tokens"], 16)
                self.assertNotIn(key, " ".join(map(str, good.auth)))  # gateway key never reaches a backend

                with self.assertRaisesRegex(sc.SidecarError, "gateway refused"):
                    live.complete("g1-gptoss-cpu", USER, max_tokens=16)
                self.assertEqual(len(broken.hits), 1, "retried")          # zero provider retries
                self.assertEqual(len(good.hits), 1, "fell back")          # zero fallback to the other backend
                with self.assertRaises(sc.SidecarError):
                    live.complete("g1-nanbeige-cpu", [{"role": "user", "content": ""}])
                self.assertEqual(len(good.hits), 1)                       # invalid input never left the process

                audit = live.audit_network()
                self.assertTrue(audit["ok"], audit)
                self.assertGreaterEqual(audit["pids"], 1)
            ev = sidecar.evidence
            self.assertFalse(ev["key_in_files"])
            self.assertTrue(ev["scratch_removed"] and ev["port_closed"] and ev["tree_gone"], ev)
            self.assertFalse(session.exists())
            self.assertEqual(sidecar.close(), ev)
            self.assertIsNone(sidecar._key)
            self.assertEqual(_listeners(guarded), before)             # live stack untouched
        finally:
            sidecar.close()
            good.close()
            broken.close()


def _listeners(ports):
    import subprocess
    out = subprocess.run(["C:/Windows/System32/netstat.exe", "-ano", "-p", "tcp"], capture_output=True, text=True).stdout
    return sorted((l.split()[1], l.split()[4]) for l in out.splitlines()
                  if l.split()[2:4][-1:] == ["LISTENING"] and int(l.split()[1].rsplit(":", 1)[1]) in ports)


if __name__ == "__main__":
    unittest.main(verbosity=2)
