"""Unit tests for vram_swap and the gwenv runtime-root resolution. No real nvidia-smi, lms or HTTP."""
import contextlib
import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import gwenv  # noqa: E402
import vram_swap  # noqa: E402


@contextlib.contextmanager
def gwenv_with(runtime_root):
    """Reload gwenv under a chosen HEXGENIE_RUNTIME_ROOT, then restore the real environment."""
    saved = os.environ.pop("HEXGENIE_RUNTIME_ROOT", None)
    try:
        if runtime_root is not None:
            os.environ["HEXGENIE_RUNTIME_ROOT"] = runtime_root
        yield importlib.reload(gwenv)
    finally:
        os.environ.pop("HEXGENIE_RUNTIME_ROOT", None)
        if saved is not None:
            os.environ["HEXGENIE_RUNTIME_ROOT"] = saved
        importlib.reload(gwenv)


def smi(used, total, free):
    return {"used_mib": used, "total_mib": total, "free_mib": free}


class GwenvRuntimeRoot(unittest.TestCase):
    def test_gateway_state_stays_under_root(self):
        with gwenv_with(None) as g:
            self.assertEqual(g.GW, g.ROOT / "runtime" / "gateway")
            self.assertNotEqual(g.GW, Path("D:/Plans/hexGenieOS/runtime/gateway"))

    def test_env_override_is_ignored(self):
        with gwenv_with(r"D:\custom\hexgenie-runtime") as g:
            self.assertIn(g.RT, (g.ROOT / "runtime", Path("D:/Plans/hexGenieOS/runtime")))
            self.assertEqual(g.LLAMA, g.RT / "tools" / "llama.cpp" / "b12977")
            self.assertEqual(g.GW, g.ROOT / "runtime" / "gateway")

    def test_checkout_runtime_only_with_the_pinned_llama_swap(self):
        for present in (True, False):
            with mock.patch.object(Path, "is_file", return_value=present), gwenv_with(None) as g:
                expected = g.ROOT / "runtime" if present else Path("D:/Plans/hexGenieOS/runtime")
                self.assertEqual(g.RT, expected)
                self.assertEqual(g.SWAP, expected / "tools" / "llama-swap" / "282" / "llama-swap.exe")


class SampleVram(unittest.TestCase):
    def test_parses_first_gpu_line(self):
        proc = SimpleNamespace(returncode=0, stdout="1024, 16376, 15352\n", stderr="")
        with mock.patch.object(vram_swap.subprocess, "run", return_value=proc) as run:
            self.assertEqual(vram_swap.sample_vram_mib(), smi(1024, 16376, 15352))
        run.assert_called_once_with(vram_swap.SMI_QUERY, capture_output=True, text=True, check=False, creationflags=vram_swap.OWN_CONSOLE, timeout=15)

    def test_nonzero_exit_raises(self):
        proc = SimpleNamespace(returncode=1, stdout="", stderr="driver gone")
        with mock.patch.object(vram_swap.subprocess, "run", return_value=proc):
            with self.assertRaises(RuntimeError) as ctx:
                vram_swap.sample_vram_mib()
        self.assertIn("driver gone", str(ctx.exception))

    def test_malformed_output_raises(self):
        for stdout in ("", "1, 2\n", "a, b, c\n"):
            proc = SimpleNamespace(returncode=0, stdout=stdout, stderr="")
            with mock.patch.object(vram_swap.subprocess, "run", return_value=proc):
                with self.assertRaises(RuntimeError):
                    vram_swap.sample_vram_mib()


class LmsCommands(unittest.TestCase):
    def test_find_lms_prefers_path(self):
        with mock.patch.object(vram_swap.shutil, "which", return_value=r"C:\tools\lms.exe"):
            self.assertEqual(vram_swap.find_lms(), Path(r"C:\tools\lms.exe"))

    def test_find_lms_falls_back_to_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / ".lmstudio" / "bin" / "lms.exe"
            exe.parent.mkdir(parents=True)
            exe.write_text("stub")
            with mock.patch.object(vram_swap.shutil, "which", return_value=None), \
                    mock.patch.object(vram_swap.Path, "home", return_value=Path(tmp)):
                self.assertEqual(vram_swap.find_lms(), exe)

    def test_find_lms_absent_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(vram_swap.shutil, "which", return_value=None), \
                mock.patch.object(vram_swap.Path, "home", return_value=Path(tmp)):
            self.assertIsNone(vram_swap.find_lms())

    def test_unload_only_identified_restorable_model(self):
        name = "openai/gpt-oss-20b"
        model = dict(identifier=name, modelKey=name, contextLength=8192, parallel=4, selectedVariant=name + "@mxfp4",
                     status="idle", queued=0, engineConfigFileEnabled=False, ttlMs=None)
        with mock.patch.object(vram_swap, "_foreground_busy", return_value=False), \
                mock.patch.object(vram_swap, "_run_lms", side_effect=[json.dumps([model]), "ok"]) as cli:
            self.assertEqual(vram_swap.unload_lmstudio(), "ok")
            self.assertEqual(cli.call_args_list, [mock.call("ps", "--json"), mock.call("unload", name)])
        for unexpected in ("broken", "null", "{}", [model, model], [dict(model, identifier="other")],
                           [dict(model, modelKey="different")], [dict(model, contextLength=4096)],
                           [dict(model, parallel=1)], [dict(model, queued=1)], [dict(model, status="working")],
                           [dict(model, ttlMs=5000)], [dict(model, selectedVariant="changed")],
                           [dict(model, engineConfigFileEnabled=True)]):
            text = unexpected if isinstance(unexpected, str) else json.dumps(unexpected)
            with mock.patch.object(vram_swap, "_run_lms", return_value=text) as cli:
                with self.assertRaises(vram_swap.GpuBusy):
                    vram_swap.unload_lmstudio()
                cli.assert_called_once_with("ps", "--json")
        with mock.patch.object(vram_swap, "_run_lms", return_value="[]") as cli:
            self.assertIs(vram_swap.unload_lmstudio(), False)
            cli.assert_called_once_with("ps", "--json")

    def test_restore_incumbent_exact_flags(self):
        proc = SimpleNamespace(returncode=0, stdout="loaded", stderr="")
        with mock.patch.object(vram_swap, "find_lms", return_value=Path("lms.exe")), \
                mock.patch.object(vram_swap.subprocess, "run", return_value=proc) as run:
            vram_swap.restore_lmstudio()
        run.assert_called_once_with(
            [str(Path("lms.exe")), "load", "openai/gpt-oss-20b", "-c", "8192", "--parallel", "4", "-y"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, creationflags=vram_swap.OWN_CONSOLE,
            timeout=360)

    def test_bounded_inventory_and_telemetry(self):
        with mock.patch.object(vram_swap, "find_lms", return_value=Path("lms.exe")), \
                mock.patch.object(vram_swap.subprocess, "run",
                                  side_effect=vram_swap.subprocess.TimeoutExpired("probe", 5)) as run:
            for action, expected in (("ps", 30), ("ls", 45), ("unload", 90), ("load", 360)):
                with self.assertRaises(RuntimeError):
                    vram_swap._run_lms(action)
                self.assertEqual(run.call_args.kwargs["timeout"], expected)
            with self.assertRaises(RuntimeError):
                vram_swap.sample_vram_mib()
            self.assertEqual(run.call_args.kwargs["timeout"], 15)

    def test_lms_failure_raises(self):
        proc = SimpleNamespace(returncode=1, stdout="", stderr="boom")
        with mock.patch.object(vram_swap, "find_lms", return_value=Path("lms.exe")), \
                mock.patch.object(vram_swap.subprocess, "run", return_value=proc):
            with self.assertRaises(RuntimeError):
                vram_swap.unload_lmstudio()


class LoopbackGuard(unittest.TestCase):
    def test_rejects_remote_hosts_and_schemes(self):
        for base in ("http://192.168.1.5:8080", "http://example.com", "https://10.0.0.1:8080",
                     "https://127.0.0.1:8080", "https://localhost:8080",
                     "ftp://127.0.0.1:8080", "http://127.0.0.1.evil.com:8080", "file:///etc/passwd"):
            with mock.patch.object(vram_swap._NO_PROXY_OPENER, "open") as opener:
                with self.assertRaises(PermissionError):
                    vram_swap.unload_llama_swap(base)
                opener.assert_not_called()

    def test_allows_loopback_and_hits_unload_without_proxy(self):
        self.assertFalse(any(isinstance(h, vram_swap.urllib.request.ProxyHandler)
                             for h in vram_swap._NO_PROXY_OPENER.handlers))
        resp = mock.MagicMock()
        resp.__enter__.return_value.read.return_value = b"ok"
        for base in ("http://127.0.0.1:8080", "http://localhost:8080/", "http://[::1]:8080"):
            with mock.patch.object(vram_swap._NO_PROXY_OPENER, "open", return_value=resp) as opener:
                self.assertEqual(vram_swap.unload_llama_swap(base), b"ok")
            opener.assert_called_once_with(base.rstrip("/") + "/unload", timeout=60)


def private_machine(test):
    """Keep simulated swaps on their own lock and lane directory, even during a live render."""
    from scaffold.gateway import big_model
    test.enterContext(mock.patch.object(vram_swap, "_GPU_RESOURCE", "HX-test-" + test.evidence.name))
    test.enterContext(mock.patch.object(big_model, "declaration",
                                        return_value=({"data_path": str(test.evidence)}, {})))
    test.enterContext(mock.patch.dict(os.environ, XDG_RUNTIME_DIR=str(test.evidence)))


class ExclusiveSession(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.evidence = Path(tmp.name)
        self.calls = []
        private_machine(self)

        def lmstudio_unload():
            self.calls.append("lmstudio-unload")
            return ""

        def swap_unload(base=vram_swap.SWAP_BASE):
            self.calls.append("llama-swap-unload")
            return b""

        def lmstudio_restore(*args, **kwargs):
            self.calls.append("lmstudio-restore")
            return ""

        self.patches = [
            mock.patch.object(vram_swap, "_foreground_busy", return_value=False),
            mock.patch.object(vram_swap, "unload_lmstudio", side_effect=lmstudio_unload),
            mock.patch.object(vram_swap, "unload_llama_swap", side_effect=swap_unload),
            mock.patch.object(vram_swap, "restore_lmstudio", side_effect=lmstudio_restore),
            # B4 watermark is covered by WatermarkIntegration; keep these order tests deterministic.
            mock.patch.object(vram_swap, "check_vram_watermark",
                              return_value={"granted": True, "reason": "ok", "watermark_mib": 2048}),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_mutual_exclusion_order_and_evidence(self):
        samples = [smi(15000, 16376, 1376), smi(900, 16376, 15476), smi(12000, 16376, 4376)]
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=samples):
            with vram_swap.exclusive_gpu_session("qwen3.8-27b-vl", evidence_dir=self.evidence) as session:
                self.assertEqual(session["target_model"], "qwen3.8-27b-vl")
                self.assertEqual(session["after_unload_mib"]["free_mib"], 15476)
                session["loaded_mib"] = smi(15900, 16376, 476)

        self.assertEqual(self.calls, ["lmstudio-unload", "llama-swap-unload",
                                      "llama-swap-unload", "lmstudio-restore"])
        files = list(self.evidence.glob("vram-swap-*.json"))
        self.assertEqual(len(files), 1)
        data = json.loads(files[0].read_text(encoding="utf-8"))
        self.assertEqual(data["baseline_mib"]["used_mib"], 15000)
        self.assertEqual(data["after_unload_mib"]["free_mib"], 15476)
        self.assertEqual(data["loaded_mib"]["used_mib"], 15900)
        self.assertEqual(data["restored_mib"]["free_mib"], 4376)
        self.assertNotIn("fail_closed", data)
        self.assertEqual(data["evidence"], str(files[0]))

    def test_fail_closed_when_vram_never_frees(self):
        samples = [smi(15500, 16376, 876), smi(14500, 16376, 1876), smi(15000, 16376, 1376)]
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=samples), \
                mock.patch.object(vram_swap, "POLL_TIMEOUT_S", 0.0):
            with self.assertRaises(RuntimeError) as ctx:
                with vram_swap.exclusive_gpu_session("qwen3.8-27b-vl", min_free_mib=10000,
                                                     evidence_dir=self.evidence):
                    self.fail("session body must not run when the card is not free")
        self.assertIn("10000", str(ctx.exception))
        self.assertEqual(self.calls, ["lmstudio-unload", "llama-swap-unload",
                                      "llama-swap-unload", "lmstudio-restore"])
        data = json.loads(next(self.evidence.glob("vram-swap-*.json")).read_text(encoding="utf-8"))
        self.assertTrue(data["fail_closed"])
        self.assertEqual(data["after_unload_mib"]["free_mib"], 1876)

    def test_restores_even_when_body_raises(self):
        samples = [smi(15000, 16376, 1376), smi(900, 16376, 15476), smi(12000, 16376, 4376)]
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=samples):
            with self.assertRaises(ValueError):
                with vram_swap.exclusive_gpu_session("qwen3.8-27b-vl", evidence_dir=self.evidence):
                    raise ValueError("boom")
        self.assertIn("lmstudio-restore", self.calls)
        self.assertEqual(self.calls[-1], "lmstudio-restore")
        data = json.loads(next(self.evidence.glob("vram-swap-*.json")).read_text(encoding="utf-8"))
        self.assertIn("lmstudio-restored", data["events"])

    def test_restore_skipped_when_disabled(self):
        samples = [smi(15000, 16376, 1376), smi(900, 16376, 15476), smi(900, 16376, 15476)]
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=samples):
            with vram_swap.exclusive_gpu_session("qwen3.8-27b-vl", restore_incumbent=False,
                                                 evidence_dir=self.evidence):
                pass
        self.assertNotIn("lmstudio-restore", self.calls)

    def test_restore_failure_is_recorded_not_raised(self):
        samples = [smi(15000, 16376, 1376), smi(900, 16376, 15476), smi(900, 16376, 15476)]
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=samples), \
                mock.patch.object(vram_swap, "restore_lmstudio", side_effect=RuntimeError("no lms")):
            with vram_swap.exclusive_gpu_session("qwen3.8-27b-vl", evidence_dir=self.evidence):
                pass
        data = json.loads(next(self.evidence.glob("vram-swap-*.json")).read_text(encoding="utf-8"))
        self.assertIn("no lms", data["restore_error"])

    def test_default_evidence_dir(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        samples = [smi(15000, 16376, 1376), smi(900, 16376, 15476), smi(900, 16376, 15476)]
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=samples), \
                mock.patch.object(vram_swap, "EVIDENCE_DIR", Path(tmp.name)):
            with vram_swap.exclusive_gpu_session("qwen3.8-27b-vl"):
                pass
        self.assertEqual(len(list(Path(tmp.name).glob("vram-swap-*.json"))), 1)

    def test_rejects_bad_swap_base_before_unloading_lmstudio(self):
        for bad_base in ("https://127.0.0.1:8080", "http://10.0.0.1:8080"):
            with mock.patch.object(vram_swap, "sample_vram_mib") as sampler:
                with self.assertRaises(PermissionError):
                    with vram_swap.exclusive_gpu_session("qwen3.8-27b-vl", swap_base=bad_base,
                                                         evidence_dir=self.evidence):
                        self.fail("session body must not run for invalid swap_base")
                sampler.assert_not_called()
        self.assertEqual(self.calls, [])
        self.assertEqual(list(self.evidence.glob("vram-swap-*.json")), [])


class WatermarkIntegration(unittest.TestCase):
    """B4: exclusive_gpu_session asks the 2048 MiB watermark broker after the unload/free check."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.evidence = Path(tmp.name)
        self.calls = []
        private_machine(self)
        for name, ret in (("unload_lmstudio", ""), ("unload_llama_swap", b""), ("restore_lmstudio", "")):
            patch = mock.patch.object(vram_swap, name, side_effect=lambda *a, _n=name, _r=ret, **k:
                                      self.calls.append(_n) or _r)
            patch.start()
            self.addCleanup(patch.stop)
        # Real broker, deterministic desktop probes (not fullscreen, idle); device comes from `sample`.
        from scaffold.v4_governance import vram_broker
        snap = mock.patch.object(vram_broker.VramBroker, "snapshot", lambda b: {
            "device": b._sample(), "idle_s": 999.0, "fullscreen": False, "sampled_utc": 0.0})
        foreground = mock.patch.object(vram_swap, "_foreground_busy", return_value=False)
        foreground.start()
        self.addCleanup(foreground.stop)
        snap.start()
        self.addCleanup(snap.stop)

    def test_watermark_called_with_need_and_stored_on_grant(self):
        samples = [smi(15000, 16376, 1376), smi(900, 16376, 15476), smi(12000, 16376, 4376)]
        real = vram_swap.check_vram_watermark
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=samples), \
                mock.patch.object(vram_swap, "check_vram_watermark", side_effect=real) as wm:
            with vram_swap.exclusive_gpu_session("qwen3.8-27b-vl", evidence_dir=self.evidence) as session:
                self.assertTrue(session["vram_watermark_check"]["granted"])
        wm.assert_called_once_with(need_mib=10000, min_free_mib=2048, sample=smi(900, 16376, 15476))
        data = json.loads(next(self.evidence.glob("vram-swap-*.json")).read_text(encoding="utf-8"))
        self.assertEqual(data["vram_watermark_check"]["reason"], "ok")
        self.assertEqual(data["vram_watermark_check"]["watermark_mib"], 2048)
        self.assertNotIn("fail_closed", data)

    def test_fails_closed_when_need_would_cross_watermark(self):
        # 11000 free clears min_free_mib=10000, but 11000 - 10000 < 2048 crosses the watermark.
        samples = [smi(15000, 16376, 1376), smi(5376, 16376, 11000), smi(12000, 16376, 4376)]
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=samples):
            with self.assertRaises(RuntimeError) as ctx:
                with vram_swap.exclusive_gpu_session("qwen3.8-27b-vl", evidence_dir=self.evidence):
                    self.fail("session body must not run when the watermark denies")
        self.assertIn("would_cross_watermark", str(ctx.exception))
        self.assertEqual(self.calls, ["unload_lmstudio", "unload_llama_swap",
                                      "unload_llama_swap", "restore_lmstudio"])
        data = json.loads(next(self.evidence.glob("vram-swap-*.json")).read_text(encoding="utf-8"))
        self.assertTrue(data["fail_closed"])
        self.assertFalse(data["vram_watermark_check"]["granted"])

    def test_check_vram_watermark_reuses_sample_without_nvidia_smi(self):
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=AssertionError("no live sample")):
            ok = vram_swap.check_vram_watermark(need_mib=4096, sample=smi(1000, 16376, 15376))
            low = vram_swap.check_vram_watermark(need_mib=0, sample=smi(15000, 16376, 1376))
        self.assertTrue(ok["granted"])
        self.assertEqual((low["granted"], low["reason"]), (False, "below_watermark"))


class Status(unittest.TestCase):
    def test_status_is_read_only_and_reports_vram(self):
        proc = SimpleNamespace(returncode=0, stdout='[{"model": "openai/gpt-oss-20b"}]', stderr="")
        with mock.patch.object(vram_swap, "sample_vram_mib", return_value=smi(1200, 16376, 15176)), \
                mock.patch.object(vram_swap, "find_lms", return_value=Path("lms.exe")), \
                mock.patch.object(vram_swap.subprocess, "run", return_value=proc) as run, \
                mock.patch.object(vram_swap, "unload_lmstudio") as unload, \
                mock.patch.object(vram_swap, "restore_lmstudio") as restore:
            out = vram_swap.status()
        self.assertEqual(out["vram"], smi(1200, 16376, 15176))
        self.assertEqual(out["lmstudio"]["ps"], [{"model": "openai/gpt-oss-20b"}])
        run.assert_called_once_with([str(Path("lms.exe")), "ps", "--json"],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
                                    timeout=30, creationflags=vram_swap.OWN_CONSOLE)
        unload.assert_not_called()
        restore.assert_not_called()

    def test_status_inventory_timeout_returns_partial_snapshot(self):
        with mock.patch.object(vram_swap, "sample_vram_mib", return_value={"free_mib": 4321}), \
                mock.patch.object(vram_swap, "find_lms", return_value=Path("lms.exe")), \
                mock.patch.object(vram_swap.subprocess, "run",
                                  side_effect=vram_swap.subprocess.TimeoutExpired("ps", 30)):
            out = vram_swap.status()
        self.assertIsNone(out["lmstudio"]["ps"])
        self.assertIn("ps_error", out["lmstudio"])
        self.assertEqual(out["vram"]["free_mib"], 4321)

    def test_status_tolerates_missing_smi(self):
        with mock.patch.object(vram_swap, "sample_vram_mib", side_effect=RuntimeError("no gpu")), \
                mock.patch.object(vram_swap, "find_lms", return_value=None):
            out = vram_swap.status()
        self.assertIsNone(out["vram"])
        self.assertIn("no gpu", out["vram_error"])
        self.assertIsNone(out["lmstudio"]["lms"])


if __name__ == "__main__":
    unittest.main()
