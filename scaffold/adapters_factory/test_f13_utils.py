"""Focus 13 Wave 1 — Lane 4 pytest suite.

Covers:
1. B1 reuse of scaffold.adapters_factory.utility_suite (zero rebuilt calculators).
2. B7 FocusChronometer lifecycle, monotonic+wall timestamps, chronometer.json persistence,
   and MANDATORY static + runtime negative tests proving zero apps/alarm references.
3. Claude Audit §2 EphemeralClipboardHistory: OFF by default, RAM-only (zero disk writes),
   TTL expiry purge, max entries, clear(), and refusal of password-manager hints.
4. Claude Audit §2 convert_currency_offline: user-supplied rates only, deterministic rounding,
   zero network calls, missing currency / non-positive rate rejection.
5. Pure-Python offline QR Code SVG generator (V1-V4, ECC L/M/Q/H, strict-CSP SVG, SHA-256).
6. Parked Wayland keyboard macros status.
7. FastAPI router routes_f13_utils.py: all 16 endpoints + origin, token, M3, guest 403, STOP 423.
"""
from __future__ import annotations

import ast
import builtins
import hashlib
import hmac
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from scaffold.adapters_factory import f13_utils_ext, utility_suite
from scaffold.adapters_factory.f13_utils_ext import (
    EphemeralClipboardHistory,
    FocusChronometer,
    calculate_date_duration,
    compute_loan_amortization,
    convert_currency_offline,
    convert_number_base,
    convert_text_encoding,
    convert_timezone,
    convert_units,
    evaluate_expression,
    generate_qr_svg,
    generate_secret,
    macros_status,
    safe_evaluate_expression,
)
from scaffold.coordinator.routes_f13_utils import build_router

REPO_ROOT = Path(__file__).resolve().parents[2]
F13_EXT_PATH = REPO_ROOT / "scaffold" / "adapters_factory" / "f13_utils_ext.py"
ROUTES_PATH = REPO_ROOT / "scaffold" / "coordinator" / "routes_f13_utils.py"

USER_TOKEN = "f13-user-token"
HIVE_TOKEN = "f13-hive-token"
AUTH_USER = {"X-HG-Token": USER_TOKEN}
AUTH_HIVE = {"X-HG-Token": HIVE_TOKEN}


# ---------------------------------------------------------------------------
# 1. B1 Reuse of utility_suite.py
# ---------------------------------------------------------------------------

def test_b1_reuses_utility_suite_functions_directly():
    expected = (
        "evaluate_expression",
        "convert_units",
        "convert_timezone",
        "calculate_date_duration",
        "generate_secret",
        "convert_number_base",
        "convert_text_encoding",
        "compute_loan_amortization",
    )
    for name in expected:
        assert getattr(f13_utils_ext, name) is getattr(utility_suite, name), (
            f"f13_utils_ext.{name} must directly reuse utility_suite.{name}"
        )

    # Confirm via AST that f13_utils_ext imports these symbols from utility_suite
    tree = ast.parse(F13_EXT_PATH.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "scaffold.adapters_factory.utility_suite":
            for alias in node.names:
                imported.add(alias.name)
    for name in expected:
        assert name in imported

    # Smoke-check delegated calls
    assert evaluate_expression("2 + 3 * 4")["numeric"] == 14.0
    assert convert_units(1000, "m", "km")["converted_value"] == 1.0
    assert convert_timezone("2026-12-19T12:00:00+00:00", "UTC+02:00")["utc_offset_seconds"] == 7200
    assert calculate_date_duration("2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")["total_days"] == 1.0
    assert generate_secret(16, mode="hex")["length"] == 16
    assert convert_number_base("255", 10, 16)["output"] == "FF"
    assert convert_text_encoding("hive", source_format="utf-8", target_format="hex")["output"] == "68697665"
    assert compute_loan_amortization(12000, 0.0, 12)["monthly_payment"] == 1000.0


# ---------------------------------------------------------------------------
# 2. B7 Strict apps/alarm/ Isolation (MANDATORY NEGATIVE TEST)
# ---------------------------------------------------------------------------

def test_b7_static_zero_apps_alarm_references():
    forbidden_substrings = ("apps/alarm", "apps\\alarm", "apps.alarm")
    for path in (F13_EXT_PATH, ROUTES_PATH):
        src = path.read_text(encoding="utf-8")
        low = src.lower()
        for bad in forbidden_substrings:
            assert bad not in low, f"Forbidden reference {bad!r} found in {path}"
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "alarm" not in alias.name.lower(), f"Forbidden import {alias.name!r} in {path}"
            elif isinstance(node, ast.ImportFrom):
                mod = (node.module or "").lower()
                assert "alarm" not in mod, f"Forbidden import-from {node.module!r} in {path}"
                for alias in node.names:
                    assert "alarm" not in alias.name.lower(), f"Forbidden imported symbol {alias.name!r} in {path}"


def test_b7_runtime_chronometer_zero_apps_alarm_io(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    state_dir = tmp_path / "f13_state"
    state_dir.mkdir(parents=True, exist_ok=True)
    accessed_paths: list[str] = []

    real_open = builtins.open

    def tracking_open(file, *args, **kwargs):
        if isinstance(file, (str, Path)):
            accessed_paths.append(str(file))
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", tracking_open)

    clock = {"mono": 100.0, "wall": 1766160000.0}
    chron = FocusChronometer(
        state_dir=state_dir,
        monotonic_fn=lambda: clock["mono"],
        wall_fn=lambda: clock["wall"],
    )
    created = chron.create_timer("Deep Focus", kind="stopwatch", timer_id="sw-1")
    chron.start(created["timer_id"])
    clock["mono"] += 12.5
    clock["wall"] += 12.5
    chron.lap("sw-1", label="checkpoint")
    chron.pause("sw-1")
    chron.resume("sw-1")
    clock["mono"] += 5.0
    clock["wall"] += 5.0
    chron.reset("sw-1")
    chron.snapshot()

    # Assert zero paths touch apps/alarm or apps\alarm
    for p in accessed_paths:
        norm = p.replace("\\", "/").lower()
        assert "apps/alarm" not in norm, f"Runtime I/O touched forbidden path: {p}"

    # Verify chronometer persisted ONLY to state_dir/chronometer.json
    assert (state_dir / "chronometer.json").is_file()
    files_in_state = [p.name for p in state_dir.iterdir()]
    assert files_in_state == ["chronometer.json"]
    assert not (tmp_path / "apps" / "alarm").exists()


# ---------------------------------------------------------------------------
# 3. FocusChronometer Behavior
# ---------------------------------------------------------------------------

def test_chronometer_stopwatch_and_timer_lifecycle(tmp_path: Path):
    clock = {"mono": 500.0, "wall": 1766160000.0}
    chron = FocusChronometer(
        state_dir=tmp_path,
        monotonic_fn=lambda: clock["mono"],
        wall_fn=lambda: clock["wall"],
    )

    # Stopwatch lifecycle
    sw = chron.create_timer("Writing Block", kind="stopwatch", timer_id="sw-main")
    assert sw["status"] == "idle"
    assert sw["elapsed_seconds"] == 0.0

    chron.start("sw-main")
    clock["mono"] += 30.0
    clock["wall"] += 30.0
    lap1 = chron.lap("sw-main", label="Outline")
    assert lap1["elapsed_seconds"] == 30.0
    assert lap1["last_lap"]["split_seconds"] == 30.0

    clock["mono"] += 15.0
    clock["wall"] += 15.0
    paused = chron.pause("sw-main")
    assert paused["status"] == "paused"
    assert paused["elapsed_seconds"] == 45.0

    # Advancing clock while paused does NOT increment elapsed
    clock["mono"] += 100.0
    clock["wall"] += 100.0
    snap_paused = chron.snapshot("sw-main")
    assert snap_paused["elapsed_seconds"] == 45.0

    chron.resume("sw-main")
    clock["mono"] += 10.0
    clock["wall"] += 10.0
    lap2 = chron.lap("sw-main", label="Draft")
    assert lap2["elapsed_seconds"] == 55.0
    assert lap2["last_lap"]["split_seconds"] == 25.0

    # Reload from chronometer.json
    chron2 = FocusChronometer(
        state_dir=tmp_path,
        monotonic_fn=lambda: clock["mono"],
        wall_fn=lambda: clock["wall"],
    )
    reloaded = chron2.snapshot("sw-main")
    assert reloaded["elapsed_seconds"] == 55.0
    assert reloaded["lap_count"] == 2

    # Timer mode
    tm = chron.create_timer("Tea Steep", kind="timer", duration_seconds=60.0, timer_id="tm-tea")
    assert tm["remaining_seconds"] == 60.0
    chron.start("tm-tea")
    clock["mono"] += 25.0
    clock["wall"] += 25.0
    mid = chron.snapshot("tm-tea")
    assert mid["remaining_seconds"] == 35.0
    assert mid["completed"] is False

    clock["mono"] += 40.0
    clock["wall"] += 40.0
    done = chron.snapshot("tm-tea")
    assert done["remaining_seconds"] == 0.0
    assert done["completed"] is True
    assert done["status"] == "completed"

    reset_tm = chron.reset("tm-tea")
    assert reset_tm["status"] == "idle"
    assert reset_tm["elapsed_seconds"] == 0.0
    assert reset_tm["remaining_seconds"] == 60.0


# ---------------------------------------------------------------------------
# 4. RAM-Only TTL Clipboard History (Claude Audit §2)
# ---------------------------------------------------------------------------

def test_clipboard_default_off_ram_only_ttl_and_clear(tmp_path: Path):
    clock = {"mono": 1000.0, "wall": 1766160000.0}
    clip = EphemeralClipboardHistory(
        monotonic_fn=lambda: clock["mono"],
        wall_fn=lambda: clock["wall"],
    )
    # Default OFF, TTL 300, max 25
    assert clip.enabled is False
    assert clip.ttl_seconds == 300
    assert clip.max_entries == 25

    # Refuses while OFF
    denied = clip.push("should not store")
    assert denied["recorded"] is False
    assert denied["reason"] == "clipboard_history_disabled"
    assert clip.list_entries() == []

    # Invalid TTL rejected
    with pytest.raises(ValueError):
        clip.toggle(True, ttl_seconds=3601)
    with pytest.raises(ValueError):
        clip.toggle(True, ttl_seconds=0)

    # Toggle ON with 30s TTL and max_entries=2
    st = clip.toggle(True, ttl_seconds=30, max_entries=2)
    assert st["enabled"] is True
    assert st["ram_only"] is True
    assert st["persisted_to_disk"] is False

    assert clip.push("first snippet")["recorded"] is True
    clock["mono"] += 5.0
    assert clip.push("second snippet")["recorded"] is True
    clock["mono"] += 5.0
    assert clip.push("third snippet")["recorded"] is True

    # Max entries enforced (only newest 2 remain, newest first)
    entries = clip.list_entries()
    assert [e["text"] for e in entries] == ["third snippet", "second snippet"]

    # Advance past second snippet expiry (recorded at 1005 + 30 = 1035), before third (1010 + 30 = 1040)
    clock["mono"] = 1036.0
    entries_after = clip.list_entries()
    assert [e["text"] for e in entries_after] == ["third snippet"]

    # Advance past all TTL
    clock["mono"] = 1041.0
    assert clip.list_entries() == []

    # Explicit clear()
    clip.push("temp note")
    assert len(clip.list_entries()) == 1
    clr = clip.clear()
    assert clr["cleared"] == 1
    assert clip.list_entries() == []

    # Verify zero files written anywhere in tmp_path
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "kwargs",
    [
        {"mime_type": "x-kde-passwordManagerHint"},
        {"mime_type": "application/x-password"},
        {"metadata": {"source": "keepassxc", "x-kde-passwordManagerHint": "secret"}},
        {"metadata": {"hint": "concealed"}},
        {"metadata": {"service": "org.freedesktop.secret"}},
        {"hints": ["x-kde-passwordManagerHint"]},
        {"hints": ["password"]},
        {"hints": ["secret"]},
        {"hints": ["concealed"]},
        {"hints": ["org.freedesktop.secret"]},
    ],
)
def test_clipboard_blocks_password_manager_hints(kwargs: dict[str, Any]):
    clip = EphemeralClipboardHistory(enabled=True)
    res = clip.push("super-sensitive-value", **kwargs)
    assert res["recorded"] is False
    assert res["reason"] == "password_manager_hint_blocked"
    assert clip.list_entries() == []


# ---------------------------------------------------------------------------
# 5. Offline Currency Converter (Claude Audit §2)
# ---------------------------------------------------------------------------

def test_currency_offline_user_rates_only():
    rates = {"USD": 1.0, "EUR": 0.92, "GBP": 0.79, "JPY": 150.0}
    res = convert_currency_offline(100, "usd", "eur", rates)
    assert res["converted_amount"] == 92.0
    assert res["from_currency"] == "USD"
    assert res["to_currency"] == "EUR"
    assert res["offline"] is True
    assert res["network_calls"] == 0
    assert res["provenance"] == "user_supplied_rates_offline"

    roundtrip = convert_currency_offline(res["converted_amount"], "EUR", "USD", rates)
    assert roundtrip["converted_amount"] == 100.0

    # Missing currency raises ValueError
    with pytest.raises(ValueError, match="missing target currency"):
        convert_currency_offline(50, "USD", "CHF", rates)
    with pytest.raises(ValueError, match="missing source currency"):
        convert_currency_offline(50, "CAD", "USD", rates)

    # Non-positive rate raises ValueError
    with pytest.raises(ValueError):
        convert_currency_offline(10, "USD", "EUR", {"USD": 1.0, "EUR": 0.0})
    with pytest.raises(ValueError):
        convert_currency_offline(10, "USD", "EUR", {"USD": 1.0, "EUR": -0.5})
    with pytest.raises(ValueError):
        convert_currency_offline(10, "USD", "EUR", {})


# ---------------------------------------------------------------------------
# 6. Pure-Python Offline QR Code SVG Generator
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("payload", "ecc", "expected_version", "expected_size"),
    [
        ("HIVE-V1", "M", 1, 21),
        ("HexGenieOS-Offline-QR-V2", "M", 2, 25),
        ("HexGenieOS local QR version 3 payload", "M", 3, 29),
        ("HexGenieOS deterministic local QR version 4 payload test!!", "M", 4, 33),
        ("Short-H", "H", 1, 21),
        ("Short-L", "L", 1, 21),
        ("Short-Q", "Q", 1, 21),
    ],
)
def test_qr_svg_versions_1_to_4_strict_csp(
    payload: str, ecc: str, expected_version: int, expected_size: int
):
    res = generate_qr_svg(payload, ecc=ecc)
    assert res["version"] == expected_version
    assert res["matrix_size"] == expected_size
    assert res["ecc"] == ecc
    assert res["strict_csp"] is True
    assert res["offline"] is True

    svg = res["svg"]
    assert svg.startswith("<svg ")
    assert svg.endswith("</svg>")
    assert "<rect " in svg
    assert "<script" not in svg.lower()
    assert "onerror" not in svg.lower()
    assert "onload" not in svg.lower()
    assert "javascript:" not in svg.lower()
    assert res["sha256"] == hashlib.sha256(svg.encode("utf-8")).hexdigest()

    # Valid XML parse & only <svg> and <rect> elements
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    for elem in root.iter():
        local_tag = elem.tag.split("}")[-1]
        assert local_tag in {"svg", "rect"}, f"unexpected SVG element: {local_tag}"

    # Verify matrix dimensions, finder corners, and fixed dark module
    m = res["matrix"]
    assert len(m) == expected_size
    assert all(len(row) == expected_size for row in m)
    # Top-left 7x7 finder outer ring and 3x3 center
    assert m[0][0] == 1 and m[0][6] == 1 and m[6][0] == 1 and m[3][3] == 1
    assert m[1][1] == 0 and m[1][5] == 0
    # Dark module at (4 * version + 9, 8)
    assert m[4 * expected_version + 9][8] == 1

    # Deterministic repeatability
    res2 = generate_qr_svg(payload, ecc=ecc)
    assert res2["svg"] == svg
    assert res2["sha256"] == res["sha256"]


def test_qr_svg_validation_errors():
    with pytest.raises(ValueError):
        generate_qr_svg("")
    with pytest.raises(ValueError):
        generate_qr_svg("hello", ecc="Z")
    with pytest.raises(ValueError):
        generate_qr_svg("X" * 200, ecc="M")


# ---------------------------------------------------------------------------
# 7. Parked Wayland Keyboard Macros
# ---------------------------------------------------------------------------

def test_macros_status_parked():
    st = macros_status()
    assert st == {
        "status": "PARKED",
        "available": False,
        "reason": "Wayland keyboard macros require ydotool/uinput input injection (parked per security policy)",
    }


# ---------------------------------------------------------------------------
# 8. FastAPI Router (/api/f13/utils) + Security Guards
# ---------------------------------------------------------------------------

def _make_test_app(tmp_path: Path):
    state_dir = tmp_path / "state"
    workspace_root = tmp_path / "workspace"
    state_dir.mkdir(parents=True, exist_ok=True)
    workspace_root.mkdir(parents=True, exist_ok=True)

    flags = {"guest": False, "stopped": False, "offline_switch": True}

    def check_origin(request: Request) -> None:
        origin = request.headers.get("origin")
        if not origin:
            return
        parsed = urllib.parse.urlparse(origin)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"}:
            raise HTTPException(status_code=403, detail="Origin refused")

    def check_token(request: Request) -> None:
        tok = request.headers.get("x-hg-token") or ""
        if hmac.compare_digest(tok, USER_TOKEN):
            request.state.actor = "user"
            return
        if hmac.compare_digest(tok, HIVE_TOKEN):
            request.state.actor = "hive"
            return
        raise HTTPException(status_code=401, detail="Invalid or missing token")

    def require_user_actor(request: Request, detail: str) -> None:
        if getattr(request.state, "actor", "hive") != "user":
            raise HTTPException(status_code=403, detail=detail)

    ctx = {
        "workspace_root": workspace_root,
        "state_dir": state_dir,
        "check_origin": check_origin,
        "check_token": check_token,
        "require_user_actor": require_user_actor,
        "is_guest": lambda: flags["guest"],
        "is_stopped": lambda: flags["stopped"],
        "submit_proposal": lambda proposal: {"accepted": True, "proposal": proposal},
        "get_profile_setting": lambda key: "UTC" if key == "timezone" else None,
        "offline_switch": lambda: flags["offline_switch"],
    }

    app = FastAPI()
    app.include_router(build_router(ctx))
    return app, flags, state_dir


def test_router_all_16_endpoints_happy_path(tmp_path: Path):
    app, _, state_dir = _make_test_app(tmp_path)
    with TestClient(app) as client:
        # 1. GET /status
        r = client.get("/api/f13/utils/status", headers=AUTH_USER)
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert body["clipboard_enabled"] is False
        assert body["macros"]["status"] == "PARKED"

        # 2. POST /calc (expression + loan)
        r = client.post("/api/f13/utils/calc", headers=AUTH_USER, json={"expression": "sqrt(144) + 5"})
        assert r.status_code == 200 and r.json()["result"]["numeric"] == 17.0
        r = client.post(
            "/api/f13/utils/calc",
            headers=AUTH_USER,
            json={"mode": "loan", "principal": 6000, "annual_rate_pct": 0.0, "term_months": 12},
        )
        assert r.status_code == 200 and r.json()["result"]["monthly_payment"] == 500.0

        # 3. POST /units
        r = client.post(
            "/api/f13/utils/units",
            headers=AUTH_USER,
            json={"value": 100, "from_unit": "C", "to_unit": "F"},
        )
        assert r.status_code == 200 and r.json()["result"]["converted_value"] == 212.0

        # 4. POST /timezone
        r = client.post(
            "/api/f13/utils/timezone",
            headers=AUTH_USER,
            json={"iso_timestamp": "2026-12-19T12:00:00Z", "target_tz": "UTC-05:00"},
        )
        assert r.status_code == 200 and r.json()["result"]["utc_offset_seconds"] == -18000

        # 5. POST /date-diff
        r = client.post(
            "/api/f13/utils/date-diff",
            headers=AUTH_USER,
            json={"start_iso": "2026-12-01T00:00:00Z", "end_iso": "2026-12-19T12:00:00Z"},
        )
        assert r.status_code == 200 and r.json()["result"]["breakdown"]["days"] == 18

        # 6. POST /secret
        r = client.post("/api/f13/utils/secret", headers=AUTH_USER, json={"length": 20, "mode": "urlsafe"})
        assert r.status_code == 200 and r.json()["result"]["length"] == 20

        # 7. POST /encoding (text & number base)
        r = client.post(
            "/api/f13/utils/encoding",
            headers=AUTH_USER,
            json={"data": "hello", "source_format": "utf-8", "target_format": "base64"},
        )
        assert r.status_code == 200 and r.json()["result"]["output"] == "aGVsbG8="
        r = client.post(
            "/api/f13/utils/encoding",
            headers=AUTH_USER,
            json={"value": "1010", "from_base": 2, "to_base": 10},
        )
        assert r.status_code == 200 and r.json()["result"]["output"] == "10"

        # 8. POST /currency
        r = client.post(
            "/api/f13/utils/currency",
            headers=AUTH_USER,
            json={"amount": 250, "from_currency": "USD", "to_currency": "EUR", "user_rates": {"USD": 1.0, "EUR": 0.9}},
        )
        assert r.status_code == 200
        assert r.json()["result"]["converted_amount"] == 225.0
        assert r.json()["result"]["provenance"] == "user_supplied_rates_offline"

        # 9. POST /qr
        r = client.post("/api/f13/utils/qr", headers=AUTH_USER, json={"payload": "HIVE-LOCAL", "ecc": "M"})
        assert r.status_code == 200
        qr_res = r.json()["result"]
        assert qr_res["svg"].startswith("<svg ") and qr_res["strict_csp"] is True

        # 10 & 11. GET /chronometer & POST /chronometer/{action}
        r = client.post(
            "/api/f13/utils/chronometer/create",
            headers=AUTH_USER,
            json={"name": "Study", "kind": "stopwatch", "timer_id": "t-1"},
        )
        assert r.status_code == 200 and r.json()["timer"]["timer_id"] == "t-1"
        for act in ("start", "lap", "pause", "resume", "reset"):
            r = client.post(f"/api/f13/utils/chronometer/{act}", headers=AUTH_USER, json={"timer_id": "t-1"})
            assert r.status_code == 200, (act, r.text)
        r = client.get("/api/f13/utils/chronometer", headers=AUTH_USER)
        assert r.status_code == 200 and r.json()["chronometer"]["count"] == 1
        assert (state_dir / "chronometer.json").is_file()

        # 12-15. Clipboard endpoints
        r = client.get("/api/f13/utils/clipboard", headers=AUTH_USER)
        assert r.status_code == 200 and r.json()["clipboard"]["enabled"] is False

        r = client.post("/api/f13/utils/clipboard/toggle", headers=AUTH_USER, json={"enabled": True, "ttl_seconds": 120})
        assert r.status_code == 200 and r.json()["clipboard"]["enabled"] is True

        r = client.post("/api/f13/utils/clipboard/push", headers=AUTH_USER, json={"text": "local snippet"})
        assert r.status_code == 200 and r.json()["result"]["recorded"] is True

        # Blocked password manager hint over HTTP
        r = client.post(
            "/api/f13/utils/clipboard/push",
            headers=AUTH_USER,
            json={"text": "pw123", "hints": ["x-kde-passwordManagerHint"]},
        )
        assert r.status_code == 200 and r.json()["result"]["recorded"] is False

        r = client.post("/api/f13/utils/clipboard/clear", headers=AUTH_USER, json={})
        assert r.status_code == 200 and r.json()["result"]["cleared"] == 1

        # 16. GET /macros/status
        r = client.get("/api/f13/utils/macros/status", headers=AUTH_USER)
        assert r.status_code == 200
        assert r.json()["status"] == "PARKED"
        assert r.json()["available"] is False


def test_router_security_origin_token_m3_guest_and_stop_423(tmp_path: Path):
    app, flags, _ = _make_test_app(tmp_path)
    with TestClient(app) as client:
        # Missing token -> 401
        assert client.get("/api/f13/utils/status").status_code == 401
        # Bad origin -> 403
        assert client.get(
            "/api/f13/utils/status",
            headers={**AUTH_USER, "Origin": "https://evil.example"},
        ).status_code == 403

        # M3: HIVE actor refused 403 on mutations and clipboard read
        assert client.post(
            "/api/f13/utils/chronometer/create",
            headers=AUTH_HIVE,
            json={"name": "Nope"},
        ).status_code == 403
        assert client.post(
            "/api/f13/utils/clipboard/toggle",
            headers=AUTH_HIVE,
            json={"enabled": True},
        ).status_code == 403
        assert client.post(
            "/api/f13/utils/clipboard/push",
            headers=AUTH_HIVE,
            json={"text": "nope"},
        ).status_code == 403
        assert client.post(
            "/api/f13/utils/clipboard/clear",
            headers=AUTH_HIVE,
            json={},
        ).status_code == 403
        assert client.get("/api/f13/utils/clipboard", headers=AUTH_HIVE).status_code == 403

        # Guest mode: read-only calc/units/qr allowed (200), persistent/stateful writes refused (403)
        flags["guest"] = True
        assert client.post("/api/f13/utils/calc", headers=AUTH_USER, json={"expression": "6*7"}).status_code == 200
        assert client.post(
            "/api/f13/utils/units",
            headers=AUTH_USER,
            json={"value": 5, "from_unit": "km", "to_unit": "m"},
        ).status_code == 200
        assert client.post("/api/f13/utils/qr", headers=AUTH_USER, json={"payload": "guest-ok"}).status_code == 200

        assert client.post(
            "/api/f13/utils/chronometer/create",
            headers=AUTH_USER,
            json={"name": "GuestWrite"},
        ).status_code == 403
        assert client.post(
            "/api/f13/utils/clipboard/toggle",
            headers=AUTH_USER,
            json={"enabled": True},
        ).status_code == 403
        assert client.post(
            "/api/f13/utils/clipboard/push",
            headers=AUTH_USER,
            json={"text": "guest"},
        ).status_code == 403
        assert client.post(
            "/api/f13/utils/clipboard/clear",
            headers=AUTH_USER,
            json={},
        ).status_code == 403
        assert client.get("/api/f13/utils/clipboard", headers=AUTH_USER).status_code == 403

        # STOP latched: mutations return 423 Locked
        flags["guest"] = False
        flags["stopped"] = True
        assert client.post(
            "/api/f13/utils/chronometer/create",
            headers=AUTH_USER,
            json={"name": "Locked"},
        ).status_code == 423
        assert client.post(
            "/api/f13/utils/clipboard/toggle",
            headers=AUTH_USER,
            json={"enabled": True},
        ).status_code == 423
        assert client.post(
            "/api/f13/utils/clipboard/push",
            headers=AUTH_USER,
            json={"text": "locked"},
        ).status_code == 423
        assert client.post(
            "/api/f13/utils/clipboard/clear",
            headers=AUTH_USER,
            json={},
        ).status_code == 423


# ---------------------------------------------------------------------------
# 9. Wave 3 Security Hardening Regressions (B3 DoS, Strict Bool, Currency Overflow)
# ---------------------------------------------------------------------------

def test_b3_calc_power_tower_dos_rejected_fast_and_m3_enforced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import time

    # Direct unit tests for safe_evaluate_expression bounds (including I1 wrapped-call bypasses)
    for dangerous_expr in (
        "9**9**9**9",
        "9^9^9^9",
        "(2**3)**4",
        "2**1001",
        "2**(-1001)",
        "1000000001**2",
        "1000000000**1000",
        "factorial(201)",
        "factorial(factorial(5))",
        "factorial(200)**200",
        "factorial(abs(2000000))",
        "factorial(floor(2000000))",
        "factorial(ceiling(2000000))",
        "factorial(x)",
        "2**abs(3000000000)",
        "2**floor(999999)",
        "2**ceiling(999999)",
        "2**Rational(999999, 1)",
        "2**(x + 1)",
        "(x+y+z+t+1)**12*(x-y+z-t+2)**12",
        "((x+y+z+t+1)**12+1)/((x+y+z+1)**12+1)",
        "x + 1",
        "pow(2, abs(3000000000))",
        "exp(abs(50000))",
        "sinh(abs(50000))",
        "cosh(abs(50000))",
        "exp(x)",
        "2**factorial(10)",
        "pow(9, pow(9, 9))",
        "5!",
        "1" + "+1" * 130,  # > 256 chars
        "1" + "+1" * 40,   # > 64 AST nodes
        "(" * 20 + "1" + ")" * 20 if False else "0" + "+0" * 18,  # depth > 16
    ):
        t0 = time.monotonic()
        with pytest.raises(ValueError):
            safe_evaluate_expression(dangerous_expr)
        elapsed = time.monotonic() - t0
        assert elapsed < 0.05, f"{dangerous_expr!r} took too long: {elapsed:.3f}s"

    # Legitimate expressions (including bounded wrapped calls and constants) still evaluate cleanly
    assert safe_evaluate_expression("2**10 + factorial(5)")["numeric"] == 1144.0
    assert safe_evaluate_expression("factorial(abs(-5))")["numeric"] == 120.0
    assert safe_evaluate_expression("2**floor(3.9)")["numeric"] == 8.0
    assert safe_evaluate_expression("sqrt(144) + 5")["numeric"] == 17.0
    assert abs(safe_evaluate_expression("pi**2")["numeric"] - 9.869604401089) < 1e-6

    # Thread timeout catches runaway evaluation cleanly
    def _slow_eval(expr: str, *, precision: int = 12) -> dict[str, Any]:
        time.sleep(0.5)
        return {"numeric": 1.0}

    monkeypatch.setattr(f13_utils_ext, "evaluate_expression", _slow_eval)
    with pytest.raises(TimeoutError):
        safe_evaluate_expression("1 + 1", timeout_sec=0.05)
    monkeypatch.undo()

    # Router integration: 9**9**9**9 rejected in < 1.0s with HTTP 400; HIVE gets 403; guest user gets 200
    app, flags, _ = _make_test_app(tmp_path)
    with TestClient(app) as client:
        t0 = time.monotonic()
        r_dos = client.post("/api/f13/utils/calc", headers=AUTH_USER, json={"expression": "9**9**9**9"})
        elapsed = time.monotonic() - t0
        assert r_dos.status_code == 400
        assert elapsed < 1.0, f"power tower took {elapsed:.3f}s"

        # HIVE actor refused with 403 (M3)
        r_hive = client.post("/api/f13/utils/calc", headers=AUTH_HIVE, json={"expression": "2+2"})
        assert r_hive.status_code == 403

        # Guest user still allowed for bounded calc
        flags["guest"] = True
        r_guest = client.post("/api/f13/utils/calc", headers=AUTH_USER, json={"expression": "6*7"})
        assert r_guest.status_code == 200 and r_guest.json()["result"]["numeric"] == 42.0


def test_clipboard_toggle_requires_strict_boolean(tmp_path: Path):
    app, _, _ = _make_test_app(tmp_path)
    with TestClient(app) as client:
        for bad_val in ("false", "true", 1, 0, None, []):
            r = client.post(
                "/api/f13/utils/clipboard/toggle",
                headers=AUTH_USER,
                json={"enabled": bad_val},
            )
            assert r.status_code == 400, f"expected 400 for enabled={bad_val!r}, got {r.status_code}"
            assert "boolean" in r.json()["detail"].lower()

        # Real booleans work
        assert client.post("/api/f13/utils/clipboard/toggle", headers=AUTH_USER, json={"enabled": True}).status_code == 200
        assert client.post("/api/f13/utils/clipboard/toggle", headers=AUTH_USER, json={"enabled": False}).status_code == 200


def test_currency_overflow_and_non_finite_return_400_never_500(tmp_path: Path):
    # Direct unit tests
    for bad_amount in ("1e99999", "NaN", "Infinity", "-Infinity", float("nan"), float("inf"), 1e300, True):
        with pytest.raises(ValueError):
            convert_currency_offline(bad_amount, "USD", "EUR", {"USD": 1.0, "EUR": 0.92})  # type: ignore[arg-type]

    # Router HTTP tests (all must return 400, NEVER 500)
    app, _, _ = _make_test_app(tmp_path)
    with TestClient(app) as client:
        bad_payloads = [
            {"amount": "1e99999", "from_currency": "USD", "to_currency": "EUR", "user_rates": {"USD": 1.0, "EUR": 0.92}},
            {"amount": "NaN", "from_currency": "USD", "to_currency": "EUR", "user_rates": {"USD": 1.0, "EUR": 0.92}},
            {"amount": "Infinity", "from_currency": "USD", "to_currency": "EUR", "user_rates": {"USD": 1.0, "EUR": 0.92}},
            {"amount": 1e300, "from_currency": "USD", "to_currency": "EUR", "user_rates": {"USD": 1.0, "EUR": 0.92}},
            {"amount": 100, "from_currency": "USD", "to_currency": "EUR", "user_rates": {"USD": "1e-50", "EUR": "1e50"}},
        ]
        for payload in bad_payloads:
            r = client.post("/api/f13/utils/currency", headers=AUTH_USER, json=payload)
            assert r.status_code == 400, f"expected 400 for {payload!r}, got {r.status_code}: {r.text}"


def test_calculator_ready_includes_solver_but_no_cad_engine():
    """No request is sent. Reading EOF after ready must leave the solver preloaded."""
    import subprocess
    import sys

    from scaffold.expression_math import evaluate_expression as shared_evaluator

    assert shared_evaluator is utility_suite.evaluate_expression
    script = f13_utils_ext._CALC_WORKER_SCRIPT + (
        "assert 'sympy' in sys.modules and 'sympy.parsing.sympy_parser' in sys.modules\n"
        "assert not {'trimesh', 'manifold3d', 'scipy.spatial'}.intersection(sys.modules)\n"
    )
    result = subprocess.run([sys.executable, "-B", "-c", script],
                            cwd=Path(__file__).resolve().parents[2], input="", text=True,
                            capture_output=True, timeout=90)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ['{"ready": true}']


def test_calculator_startup_failure_is_a_sanitized_503(tmp_path, monkeypatch):
    app, _, _ = _make_test_app(tmp_path)

    def unavailable():
        raise RuntimeError("private startup diagnostics")

    monkeypatch.setattr(f13_utils_ext._CALC_WORKER, "_ensure_started", unavailable)
    with TestClient(app) as client:
        response = client.post("/api/f13/utils/calc", headers=AUTH_USER, json={"expression": "6*7"})
    assert response.status_code == 503
    assert response.json() == {"detail": "Calculator is unavailable."}
