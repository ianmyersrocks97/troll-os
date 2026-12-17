"""Run with the worker's Windows Python -IB. No model or service is invoked."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ops import g1_abi as abi


@unittest.skipUnless(sys.platform == "win32", "Windows x64 ABI")
class ABI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        abi.guard()
        with tempfile.TemporaryDirectory(prefix="g1-abi-", dir=abi.ROOT/"runtime") as tmp:
            cls.native, cls.managed = abi.probe(Path(tmp))

    def test_measurement_is_reproducible(self):
        actual = abi.prove()
        self.assertEqual(actual, abi.check())
        self.assertEqual(actual["verdict"], "PASS")
        self.assertEqual(actual["proof_sha256"], abi.PROOF_SHA256)
        self.assertEqual(sum(d["matched"] for d in actual["libraries"].values()), 38)
        self.assertEqual(actual["libraries"]["llama.dll"]["matched"], 22)
        self.assertEqual(actual["functions"]["llama_decode"]["native"], "int32_t(llama_context*, llama_batch)")
        self.assertEqual(actual["model_calls"], 0)
        self.assertFalse(actual["worker_entry_executed"])

    def test_broker_check_never_launches_processes(self):
        with patch.object(abi.subprocess, "run", side_effect=AssertionError):
            proof = abi.check()
        self.assertEqual(proof["sources"]["g1_worker_completion.cs"], abi.SOURCES["g1_worker_completion.cs"])
        self.assertEqual(proof["functions"]["llama_supports_gpu_offload"]["managed"],
                         {"Worker": "Boolean:I1()", "Completion": "Byte()"})
        self.assertEqual(proof["layouts"]["ContextParams"]["fields"]["offloadKV"]["offset"], 145)
        self.assertEqual(proof["layouts"]["ContextParams"]["fields"]["offloadOps"]["offset"], 147)

    def reject_change(self, old, new):
        modified = [line.replace(old, new) for line in self.managed]
        self.assertNotEqual(modified, self.managed)
        with self.assertRaisesRegex(RuntimeError, "managed ABI mismatch"):
            abi.compare(self.native, modified)

    def test_same_size_signedness_and_field_swap(self):
        self.reject_change("F|context|0|4|UInt32", "F|context|0|4|Int32")
        self.reject_change("F|offloadOps|147|1|Byte", "F|offloadOps|145|1|Byte")
        self.reject_change("F|gpuLayers|16|4", "F|load|16|4")
        self.reject_change("S|Batch|56|8", "S|Batch|56|4")

    def test_wrong_library_pointer_callback_or_boolean(self):
        self.reject_change("llama.dll|llama_decode", "ggml.dll|llama_decode")
        self.reject_change("IntPtr, Batch", "IntPtr, IntPtr")
        self.reject_change("Logger|Void|Int32, IntPtr, IntPtr", "Logger|Void|Int32, IntPtr")
        self.reject_change("Boolean:I1", "Boolean")
        self.reject_change("out Int32[]", "Int32[]")
        self.reject_change("llama_n_ctx|UInt32", "llama_n_ctx|Int32")

    def test_missing_or_duplicate_declaration(self):
        for changed in (self.managed[:-1], self.managed + self.managed[-1:]):
            with self.assertRaises(RuntimeError):
                abi.compare(self.native, changed)

    def test_rehashed_forgery_is_rejected(self):
        forged = abi.check()
        del forged["proof_sha256"]
        forged["layouts"]["ModelParams"]["fields"]["load"]["offset"] += 4
        forged["proof_sha256"] = abi.digest(forged)
        for raw in (abi.formatted(forged), b"false", b"{}", b"[]", b"{", b"\x80"):
            with self.assertRaises(RuntimeError):
                abi.validate(raw)

    def test_pins_checked_before_compilation(self):
        for group, name in ((abi.SOURCES, "g1_worker_completion.cs"), (abi.HEADERS, "ggml.h")):
            with self.subTest(name=name), patch.dict(group, {name: "0"*64}), \
                    patch.object(abi.subprocess, "run", side_effect=AssertionError):
                with self.assertRaisesRegex(RuntimeError, "pin changed"):
                    abi.prove()

    def test_exports_must_be_named_x64_and_local(self):
        header, symbol = " 8664 machine (x64)", " 123 A0 00123456 llama_decode"
        abi.verify_exports([header, symbol], "llama.dll", {"llama_decode"})
        for lines in ([header], ["14C machine (x86)", symbol], [header, symbol+" = foreign.dll.other"]):
            with self.assertRaises(RuntimeError):
                abi.verify_exports(lines, "llama.dll", {"llama_decode"})

    def test_stop_and_unsafe_directory_are_rejected(self):
        with self.assertRaises(RuntimeError):
            abi.guard_work(abi.ROOT)
        with tempfile.TemporaryDirectory(prefix="g1-abi-", dir=abi.ROOT/"runtime") as tmp:
            (Path(tmp)/"STOP").touch()
            with self.assertRaises(RuntimeError):
                abi.probe(Path(tmp))

    def test_stream_imports_require_the_same_crt(self):
        names = ("_fileno", "_get_osfhandle", "_fseeki64", "fread", "fclose")
        lines = ["api-ms-win-crt-stdio-l1-1-0.dll"] + ["  F "+n for n in names]
        abi.verify_stdio(lines, "llama.dll")
        for invalid in (lines[:-1], ["msvcrt.dll"]+lines, [lines[0], "other.dll"]+lines[1:]):
            with self.assertRaises(RuntimeError):
                abi.verify_stdio(invalid, "llama.dll")


if __name__ == "__main__":
    unittest.main()
