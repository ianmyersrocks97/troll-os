"""Credential inheritance regressions; fake values only, no CLI or inference calls."""
import importlib.util
import os
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "scaffold/runner"))
sys.path.insert(0, str(ROOT / "scaffold/gateway"))
import telemetry
import run_workorder
import gwenv

spec = importlib.util.spec_from_file_location("eval_env_consumer", ROOT / "ops/run_s0_05_eval.py")
eval_consumer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eval_consumer)

SECRET_NAMES = ("GITHUB_TOKEN", "GH_TOKEN", "HF_TOKEN", "NPM_TOKEN", "LITELLM_MASTER_KEY",
    "NEW_SERVICE_SECRET", "FUTURE_PASSWORD", "OBS_WEBSOCKET_PASSWORD", "SSH_AUTH_SOCK",
    "DEEPSEEK_KEY", "CODEX_HOME", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MESSAGING_TOKEN",
    "HIVE_HOLDOUT_DIR", "HIVE_VERIFY_ROLE", "OPENAI_API_KEY", "ANTHROPIC_AUTH_TOKEN",
    "NODE_OPTIONS", "PYTHONPATH", "GIT_DIR", "DOCKER_HOST", "HTTP_PROXY", "HTTPS_PROXY",
    "OTEL_EXPORTER_OTLP_HEADERS", "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "ELECTRON_RUN_AS_NODE")


class EnvironmentTests(unittest.TestCase):
    def test_gateway_base_uses_shared_policy(self):
        source = {name: "fake-inherited" for name in (*SECRET_NAMES, "CUDA_VISIBLE_DEVICES", "FUTURE_FLAG")}
        source.update(SystemRoot=r"C:\Windows", PATH="contaminated-path", HOME="contaminated-home",
                      TMPDIR="contaminated-tmp", HOMEDRIVE="F:", HOMEPATH=r"\Users\fixture",
                      HomeDrive="G:", homepath="/fixture")
        with patch.dict(os.environ, source, clear=True):
            for env in (gwenv.base_env(), gwenv.swap_env(), gwenv.cosign_env(),
                        gwenv.gateway_env("fixture", "environment-test")):
                self.assertTrue({"HOMEDRIVE", "HOMEPATH"}.isdisjoint(k.upper() for k in env))
                self.assertNotIn("fake-inherited", env.values())
                self.assertNotIn("contaminated-path", env.values())
                self.assertNotIn("contaminated-home", env.values())
                self.assertEqual(env["HOME"], str(gwenv.GW / "home"))
                self.assertEqual(env["TMPDIR"], str(gwenv.GW / "tmp"))

    def test_runner_git_keeps_only_explicit_git_boundary(self):
        source = {name: "fake-inherited" for name in SECRET_NAMES}
        source.update(PATH="os-path", GIT_CEILING_DIRECTORIES="outside")
        with patch.dict(os.environ, source, clear=True), patch.object(subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "ok", "")
            self.assertEqual(run_workorder.git(ROOT, "status"), "ok")
            self.assertEqual(run.call_args.kwargs["env"],
                             {"PATH": "os-path", "GIT_CEILING_DIRECTORIES": str(ROOT.parent)})

    def test_host_measurement_uses_the_same_filter_without_real_credentials(self):
        source = {name: "fake-inherited" for name in SECRET_NAMES}
        source["HOME"] = "os-profile"
        with patch.dict(os.environ, source, clear=True), patch.dict(sys.modules, {"hive_wincred": Mock()}):
            import measure_s003
            self.assertEqual(measure_s003.host_env(), {"HOME": "os-profile"})

    def test_collector_validate_and_launch_use_filtered_children(self):
        source = {name: "fake-inherited" for name in SECRET_NAMES}
        source["HOME"] = "os-profile"
        (ROOT / "evidence").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / "evidence") as scratch:
            root = Path(scratch)
            (root / "evidence/s0-07-builder").mkdir(parents=True)
            with (patch.object(telemetry, "ROOT", root),
                  patch.dict(os.environ, source, clear=True),
                  patch.object(telemetry, "verify_collector", return_value=(root / "fixture", "test")),
                  patch.object(telemetry.socket, "socket"), patch.object(telemetry.socket, "create_connection"),
                  patch.object(subprocess, "run") as validate, patch.object(subprocess, "Popen") as launch):
                validate.return_value = subprocess.CompletedProcess([], 0, "", "")
                launch.return_value.poll.return_value = None
                launch.return_value.pid = 123
                telemetry.start_collector()
                launch.return_value.kill.assert_not_called()
                launch.return_value.wait.assert_not_called()
                for call in (validate, launch):
                    call.assert_called_once()
                    self.assertEqual(call.call_args.kwargs["cwd"], root)
                    self.assertEqual(call.call_args.kwargs["env"], {"HOME": "os-profile"})

    def test_failed_collector_start_kills_and_reaps(self):
        for fault in ("timeout", "probe", "write", "exited"):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as scratch:
                root = Path(scratch)
                with (patch.object(telemetry, "ROOT", root),
                      patch.object(telemetry, "verify_collector", return_value=(root / "fixture", "test")),
                      patch.object(telemetry.socket, "socket"), patch.object(telemetry.time, "sleep"),
                      patch.object(telemetry.socket, "create_connection") as probe,
                      patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")),
                      patch.object(subprocess, "Popen") as launch):
                    child = launch.return_value
                    child.poll.return_value = 1 if fault == "exited" else None
                    child.pid = 123
                    if fault == "timeout":
                        probe.side_effect = OSError()
                    elif fault == "probe":
                        probe.side_effect = KeyboardInterrupt()
                    elif fault == "write":
                        child.pid = object()  # Force JSON serialization to fail after readiness.
                    error = {"probe": KeyboardInterrupt, "write": TypeError}.get(fault, RuntimeError)
                    with self.assertRaises(error):
                        telemetry.start_collector()
                    self.assertEqual(child.kill.call_count, 0 if fault == "exited" else 1)
                    child.wait.assert_called_once()

    def test_os_filter_accepts_windows_and_posix_basics_without_interpretation(self):
        source = {"SystemRoot": r"C:\Windows", "HOME": "/home/test user", "PATH": "/usr/bin:/bin",
                  "TMPDIR": "/tmp/space dir", "LANG": "C.UTF-8", "LC_ALL": "C", "CUDA_VISIBLE_DEVICES": "secret"}
        actual = telemetry.os_environment(source)
        self.assertEqual(actual, {k: v for k, v in source.items() if k != "CUDA_VISIBLE_DEVICES"})
        self.assertEqual(source["CUDA_VISIBLE_DEVICES"], "secret")

    def test_eval_helpers_drop_local_gateway_key_and_keep_explicit_cwd(self):
        source = {name: "fake-inherited" for name in SECRET_NAMES}
        source.update(PATH="os-path", HOME="auth-root")
        with patch.dict(os.environ, source, clear=True), patch.object(eval_consumer.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, b'{}', b'')
            eval_consumer.lms("server", "status")
            eval_consumer.obs()
            self.assertEqual(run.call_count, 2)
            for call in run.call_args_list:
                self.assertEqual(call.kwargs["cwd"], ROOT)
                self.assertNotIn("fake-inherited", call.kwargs["env"].values())
                self.assertEqual(call.kwargs["env"]["HOME"], "auth-root")

    def test_real_synthetic_child_preserves_identity_cwd_and_argv(self):
        fixture_root = ROOT / "evidence/rec-04/child-fixtures"
        fixture_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="with spaces ", dir=fixture_root) as folder:
            source = telemetry.os_environment()
            source.update(UNKNOWN_FUTURE_VARIABLE="fake-inherited", OPENAI_API_KEY="fake-inherited")
            env = telemetry.environment("HX-ENV-FIXTURE", "VERIFY", "B", "fixture-1", base=source)
            script = "import os,sys,json; print(json.dumps({'cwd':os.getcwd(),'argv':sys.argv[1:],'env':dict(os.environ)}))"
            args = ["space arg", "quotes'\"", "$(literal)", "semi;colon", r"C:\space dir\file"]
            child = subprocess.run([sys.executable, "-I", "-B", "-c", script, *args], cwd=folder,
                                   env=env, capture_output=True, text=True, timeout=10, check=True)
            result = json.loads(child.stdout)
            self.assertEqual(Path(result["cwd"]).resolve(), Path(folder).resolve())
            self.assertEqual(result["argv"], args)
            self.assertNotIn("fake-inherited", result["env"].values())
            self.assertIn("executor.class=B", result["env"]["OTEL_RESOURCE_ATTRIBUTES"])
            self.assertIn("lane=VERIFY", result["env"]["OTEL_RESOURCE_ATTRIBUTES"])
            self.assertEqual(result["env"]["OTEL_EXPORTER_OTLP_ENDPOINT"], "http://127.0.0.1:4318")

    def test_arbitrary_inherited_variables_fail_closed(self):
        source = {name: "fake-sensitive-value" for name in SECRET_NAMES}
        source["UNKNOWN_FUTURE_VARIABLE"] = "fake-sensitive-value"
        with patch.dict(os.environ, source, clear=True):
            for env in (telemetry.environment("HX-TEST", "BUILD", "A"),
                        run_workorder.child_env("HX-TEST", "BUILD", "env-test")):
                self.assertTrue(set(SECRET_NAMES).isdisjoint(env))
                self.assertNotIn("fake-sensitive-value", env.values())
                self.assertEqual(env["OTEL_EXPORTER_OTLP_ENDPOINT"], "http://127.0.0.1:4318")

    def test_explicit_base_is_also_filtered(self):
        env = telemetry.environment("HX-TEST", "BUILD", "A", base={
            "HOME": "auth-root", "PATH": "programs", "Api_Key": "fake", "OTHER_SECRET": "fake"})
        self.assertEqual(env["HOME"], "auth-root")
        self.assertEqual(env["PATH"], "programs")
        self.assertNotIn("fake", env.values())

    def test_os_and_subscription_locations_survive(self):
        source = {k: "os-value" for k in ("SystemRoot", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                                        "HOME", "PATH", "TEMP", "COMSPEC", "PATHEXT")}
        env = telemetry.environment("HX-TEST", "BUILD", "A", base=source)
        for key, value in source.items():
            self.assertEqual(env[key], value)
        self.assertEqual(env["PYTHONNOUSERSITE"], "1")
        self.assertEqual(env["NO_PROXY"], "127.0.0.1,localhost")

    def test_gateway_adds_only_explicit_local_credential(self):
        with patch.dict(os.environ, {k: "fake-inherited" for k in SECRET_NAMES}):
            env = gwenv.gateway_env("fake-local-gateway-key", "environment-test")
        self.assertEqual(env["LITELLM_MASTER_KEY"], "fake-local-gateway-key")
        self.assertNotIn("fake-inherited", env.values())
        self.assertEqual(env["HF_HUB_OFFLINE"], "1")
        self.assertEqual(env["LITELLM_TELEMETRY"], "False")
        self.assertEqual(env["TIKTOKEN_CACHE_DIR"], str(gwenv.RT / "tiktoken-cache"))


if __name__ == "__main__":
    unittest.main()
