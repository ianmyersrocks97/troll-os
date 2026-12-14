"""Offline collector selection through the real runner, without files or processes."""
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import os
from pathlib import Path
import sys
from threading import Barrier
import time
import tomllib
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scaffold/runner"))
with patch.dict(sys.modules, yaml=SimpleNamespace()):
    import run_workorder as runner

telemetry = runner.telemetry
WORK, LANE, RUN = "HX-SCOPE", "BUILD", "a" * 32
DEST = Path("unused.jsonl")


def endpoint(port):
    return f"http://127.0.0.1:{port}"


class Offline(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(os, "environ", {}))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("process launch")))
        self.enterContext(patch("socket.socket", side_effect=AssertionError("socket")))

    def check_env(self, env, port, cls="A", run=RUN):
        self.assertEqual(env["OTEL_EXPORTER_OTLP_ENDPOINT"], endpoint(port))
        self.assertEqual(env["OTEL_RESOURCE_ATTRIBUTES"],
                         f"work_id={WORK},lane={LANE},executor.class={cls},hive.run_id={run}")
        self.assertEqual(env["HIVE_WORK_ID"], WORK)
        for key in ("USER_PROMPTS", "ASSISTANT_RESPONSES", "TOOL_DETAILS", "TOOL_CONTENT", "RAW_API_BODIES"):
            self.assertEqual(env["OTEL_LOG_" + key], "0")
        self.assertEqual(env["OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"], "false")
        if cls == "A":
            self.assertEqual(env["CLAUDE_CODE_ENABLE_TELEMETRY"], "1")
            self.assertEqual(env["CLAUDE_CODE_SAFE_MODE"], "1")

    def check_codex(self, args, port, run=RUN):
        self.assertEqual(args[::2], ["-c"] * (len(args) // 2))
        otel = tomllib.loads("\n".join(args[1::2]))["otel"]
        for key, signal in (("exporter", "logs"), ("trace_exporter", "traces"), ("metrics_exporter", "metrics")):
            self.assertEqual(otel[key], {"otlp-http": {"endpoint": endpoint(port) + "/v1/" + signal,
                                                       "protocol": "json"}})
        self.assertEqual(otel["span_attributes"], {"work_id": WORK, "lane": LANE,
                                                   "executor.class": "A", "hive.run_id": run})
        for key in ("log_user_prompt", "log_agent_responses", "log_guardian_assessments", "log_sse_deltas"):
            self.assertIs(otel[key], False)
        self.assertEqual(otel["tool_result"]["max_bytes"], 0)

    def check_scope(self, port):
        self.assertEqual(telemetry.ENDPOINT, endpoint(4318))
        cfg = telemetry.collector_config(DEST)
        self.assertEqual(cfg["receivers"]["otlp"]["protocols"], {"http": {"endpoint": f"127.0.0.1:{port}"}})
        self.check_env(runner.child_env(WORK, LANE, RUN), port)
        self.check_env(telemetry.environment(WORK, LANE, "B", RUN), port, "B")
        self.check_codex(telemetry.codex_config_args(WORK, LANE, RUN), port)


class Scope(Offline):
    def test_nesting_and_unwind(self):
        self.check_scope(4318)
        with telemetry.collector_scope(49152):
            self.check_scope(49152)
            with self.assertRaises(InterruptedError), telemetry.collector_scope(65535):
                self.check_scope(65535)
                raise InterruptedError
            self.check_scope(49152)
        self.check_scope(4318)

    def test_concurrent_contexts(self):
        sync = Barrier(2, timeout=5)

        def worker():
            self.check_scope(4318)
            with telemetry.collector_scope(51000):
                sync.wait()
                self.check_scope(51000)
                sync.wait()
            self.check_scope(4318)

        with ThreadPoolExecutor(1) as pool, telemetry.collector_scope(52000):
            pending = pool.submit(worker)
            sync.wait()
            self.check_scope(52000)
            sync.wait()
            pending.result()
            pool.submit(copy_context().run, self.check_scope, 52000).result()
            pool.submit(self.check_scope, 4318).result()
        self.check_scope(4318)


class Contract(Offline):
    def test_receiver_only_change(self):
        default = telemetry.collector_config(DEST)
        with telemetry.collector_scope(50999):
            self.check_scope(50999)
            scoped = telemetry.collector_config(DEST)
        default["receivers"]["otlp"]["protocols"]["http"]["endpoint"] = "127.0.0.1:50999"
        self.assertEqual(scoped, default)

    def test_runner_arguments_both_roles(self):
        codex = dict(family="openai", cmd=["codex", "exec", "-"])
        claude = dict(family="anthropic", cmd=["claude", "-p"])
        wo, verdict = Mock(spec=Path), Mock(spec=Path)
        wo.read_text.return_value = "fixture"
        verdict.exists.return_value = False
        result = dict(exit_code=0, stop_reason=None, stdout=dict(path="out"), stderr=dict(path="err"))
        for first, second in ((codex, claude), (claude, codex)):
            # Intercept both invocations before launch. Stop before verdict evaluation.
            with (telemetry.collector_scope(50001), patch.object(runner, "git"),
                  patch.object(runner, "tail_text", return_value=""),
                  patch.object(runner, "direct_step", side_effect=[(result, []), InterruptedError]) as step,
                  self.assertRaises(InterruptedError)):
                runner.execute(None, wo, WORK, MagicMock(spec=Path), "fixture", {"head": "fixture"},
                               verdict, RUN, LANE, first, second, lambda: None, time.monotonic(), 30, Path(), [])
            for call, role, ex in zip(step.call_args_list, ("builder", "verifier"), (first, second), strict=True):
                run = RUN + "-" + role
                self.check_env(call.kwargs["environment"], 50001, run=run)
                argv = call.kwargs["argv"]
                if ex is codex:
                    self.assertEqual(argv[:2] + argv[-1:], codex["cmd"])
                    self.check_codex(argv[2:-1], 50001, run)
                else:
                    self.assertEqual(argv, claude["cmd"])
            self.check_scope(4318)


class Security(Offline):
    def test_invalid_ports(self):
        class Derived(int):
            pass

        with telemetry.collector_scope(55000):
            for bad in (True, False, None, -1, 0, 4318, 49151, 65536, 50000.0, Derived(50000),
                        "50000", b"50000", "0.0.0.0:50000", "http://remote.invalid:50000", Path("50000")):
                with self.subTest(port=bad), self.assertRaises(ValueError), telemetry.collector_scope(bad):
                    self.fail("unsafe scope entered")
                self.check_scope(55000)

    def test_untrusted_environment(self):
        bad = "https://remote.invalid"
        injected = {key: bad for key in ("OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT",
                                          "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "otel_exporter_otlp_metrics_endpoint",
                                          "OTEL_EXPORTER_OTLP_HEADERS", "OTEL_RESOURCE_ATTRIBUTES", "HIVE_COLLECTOR_PORT",
                                          "CODEX_HOME", "CLAUDE_CONFIG_DIR", "HTTPS_PROXY", "OTEL_LOG_USER_PROMPTS")}
        injected["HIVE_COLLECTOR_PORT"] = "51020"
        os.environ.update(injected)
        self.check_scope(4318)
        with telemetry.collector_scope(53123):
            self.check_scope(53123)
            inherited = runner.child_env(WORK, LANE, RUN)
            explicit = telemetry.environment(WORK, LANE, "B", RUN, base=injected)
            self.check_env(explicit, 53123, "B")
            for env in (inherited, explicit):
                self.assertNotIn(bad, env.values())
                self.assertNotIn("HIVE_COLLECTOR_PORT", env)
            self.assertEqual(os.environ, injected)
        self.assertEqual(os.environ, injected)

    def test_legacy_start_rejected_before_verification(self):
        with (telemetry.collector_scope(60000), patch.object(telemetry, "verify_collector") as verify,
              self.assertRaises(RuntimeError)):
            telemetry.start_collector()
        verify.assert_not_called()


if __name__ == "__main__":
    cases = {"test": Scope, "contract": Contract, "security": Security}
    if len(sys.argv) == 2 and sys.argv[1] in cases:
        sys.argv[1] = cases[sys.argv[1]].__name__
    unittest.main(testRunner=unittest.TextTestRunner(stream=sys.stdout, verbosity=2))
