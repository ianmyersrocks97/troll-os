"""Tests for the G1 free-text local LLM execution bridge.

All gateway calls are monkeypatched; no socket, no real gateway, no credential
manager is required. Temp Store / ledger are used so the repo ledger is never
touched.
"""
import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import g1_live_llm as g1
from g1_live_llm import (
    DEFAULT_ENDPOINT,
    PRICING,
    chat_completion,
    image_part,
    resolve_api_key,
    run_live_llm,
    validate_endpoint,
)


class _GatewayError(Exception):
    pass


def _temp_paths():
    return Path(tempfile.mkdtemp()) / "store", Path(tempfile.mkdtemp()) / "ledger.jsonl"


def _fake_chat(content="live reply text", usage=None, model="incumbent"):
    return {
        "model": model,
        "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
        "usage": usage or {"prompt_tokens": 12, "completion_tokens": 7, "prompt_tokens_details": {"cached_tokens": 3}},
    }


class TestEndpointValidation(unittest.TestCase):
    def test_loopback_endpoints_accepted(self):
        for ep in (
            "http://127.0.0.1:4000/v1",
            "http://127.0.0.1:8080/v1",
            "http://127.0.0.1:1234/v1",
            "http://localhost:4000/v1",
            "http://localhost:8080/v1",
            "http://[::1]:4000/v1",
        ):
            p = validate_endpoint(ep)
            self.assertEqual(p.scheme, "http")

    def test_non_loopback_refused(self):
        for ep in (
            "https://127.0.0.1:4000/v1",
            "http://evil.example.com/v1",
            "http://192.168.1.1:4000/v1",
            "http://localhost.evil.com/v1",
            "file:///etc/passwd",
        ):
            with self.assertRaises(PermissionError):
                validate_endpoint(ep)


class TestCredentialHandling(unittest.TestCase):
    def test_key_not_persisted_or_returned(self):
        store_root, ledger_path = _temp_paths()
        captured = {}

        def fake_chat(endpoint, body, key, timeout):
            captured["body"] = body
            captured["key"] = key
            return _fake_chat()

        with patch.object(g1, "chat_completion", side_effect=fake_chat), patch.object(
            g1.hive_wincred, "read", return_value="sk-fake-credential"
        ):
            result = run_live_llm(store_root, ledger_path, "incumbent", "hello world")

        self.assertNotIn("api_key", result)
        self.assertEqual(result["cost_usd"], 0.0)
        self.assertEqual(captured["key"], "sk-fake-credential")
        self.assertIsNone(captured["body"].get("api_key"))

        store = g1.storage.Store(store_root)
        try:
            receipt = store.get("g1/live/" + result["run_id"])
            self.assertIsNotNone(receipt)
            self.assertNotIn("sk-fake-credential", json.dumps(receipt))
            for ref in (receipt["contract_ref"], receipt["reply_ref"]):
                if ref:
                    art = store.read_artifact(ref)
                    self.assertNotIn("sk-fake-credential", json.dumps(art))
        finally:
            store.close()
        ledger_text = Path(ledger_path).read_text(encoding="utf-8") if ledger_path.exists() else ""
        self.assertNotIn("sk-fake-credential", ledger_text)

    def test_credential_required_for_4000_when_missing(self):
        store_root, ledger_path = _temp_paths()
        with patch.object(g1.hive_wincred, "read", return_value=None):
            with self.assertRaises(PermissionError):
                run_live_llm(store_root, ledger_path, "incumbent", "hello world")

    def test_explicit_key_skips_credential_manager(self):
        store_root, ledger_path = _temp_paths()
        read_called = {"n": 0}

        def fake_read(target):
            read_called["n"] += 1
            raise AssertionError("credential manager must not be consulted when an explicit key is passed")

        with patch.object(g1, "chat_completion", side_effect=lambda *a, **k: _fake_chat()), patch.object(
            g1.hive_wincred, "read", side_effect=fake_read
        ):
            run_live_llm(store_root, ledger_path, "incumbent", "hello world", api_key="sk-explicit")
        self.assertEqual(read_called["n"], 0)

    def test_direct_backends_do_not_require_key(self):
        store_root, ledger_path = _temp_paths()
        with patch.object(g1, "chat_completion", side_effect=lambda *a, **k: _fake_chat()), patch.object(
            g1.hive_wincred, "read", side_effect=lambda target: (_ for _ in ()).throw(AssertionError("read called"))
        ):
            run_live_llm(store_root, ledger_path, "nanbeige4.3-3b", "hi", endpoint="http://127.0.0.1:8080/v1")
            run_live_llm(store_root, ledger_path, "qwen3.8-27b-vl", "hi", endpoint="http://127.0.0.1:1234/v1")


class TestFreeTextAndMultimodal(unittest.TestCase):
    def test_arbitrary_free_text_persists(self):
        store_root, ledger_path = _temp_paths()
        with patch.object(g1, "chat_completion", side_effect=lambda *a, **k: _fake_chat()), patch.object(
            g1.hive_wincred, "read", return_value="sk-fake"
        ):
            result = run_live_llm(
                store_root, ledger_path, "incumbent", "Explain quantum computing in one sentence"
            )

        self.assertEqual(result["cost_usd"], 0.0)
        self.assertEqual(result["content"], "live reply text")
        self.assertEqual(result["model"], "incumbent")
        self.assertEqual(result["data_class"], "P0")

        store = g1.storage.Store(store_root)
        try:
            receipt = store.get("g1/live/" + result["run_id"])
            self.assertIsNotNone(receipt)
            self.assertEqual(receipt["status"], "ok")
            self.assertEqual(receipt["data_class"], "P0")
            self.assertEqual(receipt["cost_usd"], 0.0)
            self.assertIsNotNone(receipt["contract_ref"])
            self.assertIsNotNone(receipt["reply_ref"])
            contract = store.read_artifact(receipt["contract_ref"])
            self.assertEqual(contract["goal_text"], "Explain quantum computing in one sentence")
            reply = store.read_artifact(receipt["reply_ref"])
            self.assertEqual(reply["content"], "live reply text")
        finally:
            store.close()

        ledger = g1.usage_ledger.UsageLedger(ledger_path, PRICING)
        self.assertTrue(ledger.verify_chain())
        totals = ledger.totals()
        self.assertEqual(totals["usd_measured"], 0.0)
        self.assertEqual(totals["usd_estimated"], 0.0)

    def test_multimodal_image_payload(self):
        png_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        png_path = Path(tempfile.mkdtemp()) / "img.png"
        png_path.write_bytes(base64.b64decode(png_b64))
        expected_bytes = base64.b64decode(png_b64)

        captured = {}

        def fake_chat(endpoint, body, key, timeout):
            captured["body"] = body
            return _fake_chat()

        store_root, ledger_path = _temp_paths()
        with patch.object(g1, "chat_completion", side_effect=fake_chat), patch.object(
            g1.hive_wincred, "read", return_value="sk-fake"
        ):
            run_live_llm(store_root, ledger_path, "local-vlm", "describe this", image_path=str(png_path))

        body = captured["body"]
        content = body["messages"][0]["content"]
        self.assertIsInstance(content, list)
        parts = {p["type"] for p in content}
        self.assertIn("text", parts)
        self.assertIn("image_url", parts)
        img = next(p for p in content if p["type"] == "image_url")
        self.assertTrue(img["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertEqual(base64.b64decode(img["image_url"]["url"].split(",")[1]), expected_bytes)

    def test_image_part_mime(self):
        png_path = Path(tempfile.mkdtemp()) / "a.png"
        png_path.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))
        part = image_part(png_path)
        self.assertEqual(part["type"], "image_url")
        self.assertTrue(part["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_tools_and_response_format_passed_through(self):
        captured = {}

        def fake_chat(endpoint, body, key, timeout):
            captured["body"] = body
            return _fake_chat()

        store_root, ledger_path = _temp_paths()
        with patch.object(g1, "chat_completion", side_effect=fake_chat), patch.object(
            g1.hive_wincred, "read", return_value="sk-fake"
        ):
            run_live_llm(
                store_root,
                ledger_path,
                "hive-default",
                "pick a number",
                tools=[{"type": "function", "function": {"name": "pick", "parameters": {}}}],
                response_format={"type": "json_object"},
            )
        body = captured["body"]
        self.assertEqual(len(body["tools"]), 1)
        self.assertEqual(body["response_format"], {"type": "json_object"})


class TestUsageLedgerZeroSpend(unittest.TestCase):
    def test_every_model_priced_at_zero_and_chain_verifies(self):
        for model in sorted(PRICING):
            store_root, ledger_path = _temp_paths()
            with patch.object(g1, "chat_completion", side_effect=lambda *a, **k: _fake_chat(model=model)), patch.object(
                g1.hive_wincred, "read", return_value="sk-fake"
            ):
                run_live_llm(store_root, ledger_path, model, "prompt for " + model)
            ledger = g1.usage_ledger.UsageLedger(ledger_path, PRICING)
            self.assertTrue(ledger.verify_chain())
            self.assertEqual(ledger.totals()["usd_measured"], 0.0)
            self.assertEqual(ledger.totals()["usd_estimated"], 0.0)

    def test_pricing_all_zero(self):
        self.assertTrue(all(sum(p.values()) == 0.0 for p in PRICING.values()))

    def test_unknown_model_refused(self):
        store_root, ledger_path = _temp_paths()
        with self.assertRaises(ValueError):
            run_live_llm(store_root, ledger_path, "gpt-5", "hello")

    def test_nonzero_pricing_refused_before_network(self):
        store_root, ledger_path = _temp_paths()
        with patch.dict(
            g1.PRICING,
            {"incumbent": {"fresh_input": 0.01, "cached_read": 0.0, "cache_write": 0.0, "output": 0.0}},
        ), patch.object(g1, "chat_completion") as mock_chat:
            with self.assertRaises(PermissionError):
                run_live_llm(store_root, ledger_path, "incumbent", "hello")
        mock_chat.assert_not_called()
        self.assertFalse(ledger_path.exists())


class TestErrorRecordingInFinally(unittest.TestCase):
    def test_failure_records_usage_and_verifies_chain(self):
        store_root, ledger_path = _temp_paths()
        with patch.object(g1, "chat_completion", side_effect=_GatewayError("upstream refused")), patch.object(
            g1.hive_wincred, "read", return_value="sk-fake"
        ):
            with self.assertRaises(_GatewayError):
                run_live_llm(store_root, ledger_path, "incumbent", "this will fail")

        ledger = g1.usage_ledger.UsageLedger(ledger_path, PRICING)
        self.assertTrue(ledger.verify_chain())
        totals = ledger.totals()
        self.assertEqual(totals["usd_measured"], 0.0)

        store = g1.storage.Store(store_root)
        try:
            rows = store.db.execute("SELECT key, value FROM kv WHERE key LIKE 'g1/live/%'").fetchall()
            self.assertGreaterEqual(len(rows), 1)
            value = json.loads(rows[-1][1])
            self.assertEqual(value["status"], "error")
            self.assertIsNotNone(value["error"])
        finally:
            store.close()

    def test_store_receipt_records_error_without_key(self):
        store_root, ledger_path = _temp_paths()
        with patch.object(g1, "chat_completion", side_effect=RuntimeError("boom")), patch.object(
            g1.hive_wincred, "read", return_value="sk-secret"
        ):
            with self.assertRaises(RuntimeError):
                run_live_llm(store_root, ledger_path, "incumbent", "fail")
        store = g1.storage.Store(store_root)
        try:
            rows = store.db.execute("SELECT key, value FROM kv WHERE key LIKE 'g1/live/%'").fetchall()
            self.assertEqual(len(rows), 1)
            value = json.loads(rows[0][1])
            self.assertEqual(value["status"], "error")
            self.assertNotIn("sk-secret", json.dumps(value))
        finally:
            store.close()

    def test_persist_failure_still_records_usage(self):
        store_root, ledger_path = _temp_paths()
        with patch.object(g1, "_persist", side_effect=OSError("disk full")), patch.object(
            g1, "chat_completion", side_effect=lambda *a, **k: _fake_chat()
        ), patch.object(g1.hive_wincred, "read", return_value="sk-fake"):
            with self.assertRaises(OSError):
                run_live_llm(store_root, ledger_path, "incumbent", "persist will fail")

        ledger = g1.usage_ledger.UsageLedger(ledger_path, PRICING)
        self.assertTrue(ledger.verify_chain())
        self.assertEqual(len(ledger._iter_records()), 1)
        self.assertEqual(ledger.totals()["usd_measured"], 0.0)


if __name__ == "__main__":
    unittest.main()
