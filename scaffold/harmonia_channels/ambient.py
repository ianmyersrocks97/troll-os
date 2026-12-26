"""Charter Step H6 (2A): ambient outputs: colour temperature, brightness, do-not-disturb, local ambient sound.

Charter enforcement (§12 annotations):
- 2A (Circadian adaptation): `AmbientController.evening_transition()` steps colour temperature and brightness
  down; every change is a plain-language provenance row and `undo()` restores the exact prior values.
- 5A / 5B (Inspectable + reversible): each change writes provenance via `log_provenance`; undo is LIFO,
  non-destructive (history rows are kept, only flagged) and marks the original row `override='undo'`.
- 3A (On-device state): state is one local JSON file, written atomically. The only network path is the
  loopback `HomeAssistantAdapter` (127.0.0.1 only, proxies ignored, redirects refused, offline = fail closed).
- 3B (Graceful degradation): OS or Home Assistant being absent never blocks the local state store.
- M1 / M4: every change passes the deterministic EffectFirewall first, so a latched Stop refuses it.
- M7: no pull-back wording in any generated reason.
- OS safety: the host desktop is NEVER touched unless `apply_os=True`; the default backend only reads.
- §12: HANDSFREE_LEVEL and DATA_CLASS_MAX below; smoke tests in test_harmonia_channels.py.
"""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence

from scaffold.harmonia.egress import check_egress
from scaffold.harmonia.schema import local_now_iso

from . import firewall_gate, log_provenance

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "harmonia_channels.ambient",
    "charter_subsections": ["2A", "3A", "3B", "5A", "5B", "M1", "M4", "M7"],
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "timely",
    "risk_tier": 1,
}

SOUND_PROFILES = ("off", "rain", "brown_noise", "forest", "focus_hum")
DEFAULTS: dict[str, Any] = {"night_light_k": 6500, "brightness_pct": 100, "dnd": False, "sound_profile": "off", "volume_pct": 50}
_INT_RANGES = {"night_light_k": (1200, 6500), "brightness_pct": (0, 100), "volume_pct": (0, 100)}


def validate_changes(changes: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in changes.items():
        if key not in DEFAULTS:
            raise ValueError(f"unknown ambient setting {key!r}")
        if key in _INT_RANGES:
            lo, hi = _INT_RANGES[key]
            if isinstance(val, bool) or not isinstance(val, int) or not lo <= val <= hi:
                raise ValueError(f"{key} must be an integer in [{lo}, {hi}]")
        elif key == "dnd":
            if not isinstance(val, bool):
                raise ValueError("dnd must be a boolean")
        elif val not in SOUND_PROFILES:
            raise ValueError(f"sound_profile must be one of {SOUND_PROFILES}")
        out[key] = val
    return out


# --------------------------------------------------------------------------- OS backends
class OsBackend(Protocol):
    def apply(self, changes: Mapping[str, Any]) -> dict[str, Any]: ...


class WindowsOsBackend:
    """Windows adapter. `probe()` only reads; `apply()` mutates and is reachable only with apply_os=True."""

    _TOAST_KEY = r"Software\Microsoft\Windows\CurrentVersion\PushNotifications"
    _NIGHT_KEY = (r"Software\Microsoft\Windows\CurrentVersion\CloudStore\Store\DefaultAccount\Current"
                  r"\default$windows.data.bluelightreduction.bluelightreductionstate"
                  r"\windows.data.bluelightreduction.bluelightreductionstate")

    @staticmethod
    def probe(*, brightness: bool = False) -> dict[str, Any]:
        """Read-only. Never writes the registry, never spawns anything unless `brightness=True` (WMI read)."""
        info: dict[str, Any] = {"platform": sys.platform, "available": False, "toasts_enabled": None,
                                "night_light_state_bytes": None, "brightness_pct": None, "mutated": False}
        if sys.platform != "win32":
            return info
        import winreg

        info["available"] = True
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WindowsOsBackend._TOAST_KEY, 0, winreg.KEY_READ) as k:
                info["toasts_enabled"] = bool(winreg.QueryValueEx(k, "ToastEnabled")[0])
        except OSError:
            pass
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, WindowsOsBackend._NIGHT_KEY, 0, winreg.KEY_READ) as k:
                info["night_light_state_bytes"] = len(winreg.QueryValueEx(k, "Data")[0])
        except OSError:
            pass
        if brightness:
            try:
                out = subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                     "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction Stop).CurrentBrightness"],
                    capture_output=True, text=True, timeout=8, shell=False, check=False)
                if out.returncode == 0 and out.stdout.strip().isdigit():
                    info["brightness_pct"] = int(out.stdout.strip())
            except (OSError, subprocess.SubprocessError):
                pass
        return info

    def apply(self, changes: Mapping[str, Any]) -> dict[str, Any]:  # pragma: no cover - mutates the live desktop
        result: dict[str, Any] = {}
        if sys.platform != "win32":
            return {k: "unsupported_platform" for k in changes}
        import winreg

        for key, val in changes.items():
            if key == "dnd":
                try:
                    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, self._TOAST_KEY, 0, winreg.KEY_SET_VALUE) as k:
                        winreg.SetValueEx(k, "ToastEnabled", 0, winreg.REG_DWORD, 0 if val else 1)
                    result[key] = "applied"
                except OSError as exc:
                    result[key] = f"failed:{type(exc).__name__}"
            elif key == "brightness_pct":
                try:
                    out = subprocess.run(
                        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                         f"(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods).WmiSetBrightness(1,{int(val)})"],
                        capture_output=True, timeout=8, shell=False, check=False)
                    result[key] = "applied" if out.returncode == 0 else "failed:no_controllable_display"
                except (OSError, subprocess.SubprocessError) as exc:
                    result[key] = f"failed:{type(exc).__name__}"
            elif key == "night_light_k":
                result[key] = "unsupported: Windows has no documented colour-temperature API"
            else:
                result[key] = "stored_only"
        return result


# --------------------------------------------------------------------------- loopback Home Assistant
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:
        return None


_ENTITY_ID_RE = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")


class HomeAssistantAdapter:
    """Home Assistant REST client, strictly http://127.0.0.1. Offline or any error means fail closed."""

    def __init__(self, base_url: str = "http://127.0.0.1:8123", *, token: str | None = None, timeout: float = 1.5,
                 entities: Mapping[str, str] | None = None, membrane: Any = None):
        self.base_url = self._check_loopback(base_url.rstrip("/"))
        self._token = token
        self.timeout, self.membrane = timeout, membrane
        self.entities = dict(entities or {"light": "light.desk", "dnd": "input_boolean.dnd"})
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    @staticmethod
    def _check_loopback(url: str) -> str:
        p = urllib.parse.urlsplit(url)
        if p.scheme != "http" or p.hostname != "127.0.0.1" or p.username or p.password:
            raise PermissionError(f"3A: Home Assistant adapter only talks to http://127.0.0.1, refused {url!r}")
        if p.port == 4000:
            raise PermissionError("3A: Home Assistant adapter refuses retired LiteLLM port :4000")
        return url

    def call_service(self, domain: str, service: str, data: Mapping[str, Any]) -> dict[str, Any]:
        check_egress("home_assistant.local", DATA_CLASS_MAX, is_local=True, membrane=self.membrane)
        if not (domain.isidentifier() and service.isidentifier()):
            raise ValueError("invalid Home Assistant service name")
        url = self._check_loopback(f"{self.base_url}/api/services/{domain}/{service}")
        headers = {"Content-Type": "application/json"}
        token = self._token or os.environ.get("HA_TOKEN", "")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(url, data=json.dumps(dict(data)).encode(), method="POST", headers=headers)
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                resp.read(1_000_000)
                return {"ok": 200 <= resp.status < 300, "offline": False}
        except urllib.error.HTTPError as exc:
            return {"ok": False, "offline": False, "error": f"http {exc.code}"}
        except (urllib.error.URLError, OSError, ValueError):
            return {"ok": False, "offline": True, "error": "Home Assistant is not reachable on this machine."}

    def apply(self, changes: Mapping[str, Any], current: Mapping[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if {"night_light_k", "brightness_pct"} & set(changes) and "light" in self.entities:
            data: dict[str, Any] = {"entity_id": self.entities["light"]}
            if "night_light_k" in changes:
                data["kelvin"] = current["night_light_k"]
            if "brightness_pct" in changes:
                data["brightness_pct"] = current["brightness_pct"]
            out["light"] = self.call_service("light", "turn_on", data)
        if "dnd" in changes and "dnd" in self.entities:
            out["dnd"] = self.call_service("input_boolean", "turn_on" if changes["dnd"] else "turn_off",
                                           {"entity_id": self.entities["dnd"]})
        return out

    def read_state(self, entity_id: str) -> dict[str, Any]:
        """Read-only loopback state fetch classified strictly P0 (HA cloud blocked, zero egress)."""
        check_egress("home_assistant.local", "P0", is_local=True, membrane=self.membrane)
        eid = str(entity_id).strip()
        if not _ENTITY_ID_RE.fullmatch(eid):
            raise ValueError(f"invalid Home Assistant entity_id: {entity_id!r}")
        url = self._check_loopback(f"{self.base_url}/api/states/{eid}")
        headers: dict[str, str] = {}
        token = self._token or os.environ.get("HA_TOKEN", "")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(url, method="GET", headers=headers)
        base = {
            "entity_id": eid,
            "data_class": "P0",
            "read_only": True,
            "ha_cloud_blocked": True,
            "network_egress_allowed": False,
        }
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                raw = resp.read(1_000_000)
                if not (200 <= resp.status < 300):
                    return {**base, "ok": False, "offline": False, "error": f"http {resp.status}"}
                payload = json.loads(raw.decode("utf-8"))
                return {
                    **base,
                    "ok": True,
                    "offline": False,
                    "state": payload.get("state"),
                    "attributes": payload.get("attributes") if isinstance(payload.get("attributes"), dict) else {},
                    "last_changed": payload.get("last_changed"),
                }
        except urllib.error.HTTPError as exc:
            return {**base, "ok": False, "offline": False, "error": f"http {exc.code}"}
        except (urllib.error.URLError, OSError, ValueError):
            return {**base, "ok": False, "offline": True, "error": "Home Assistant is not reachable on this machine."}

    def read_presence_snapshot(self, entity_ids: Sequence[str] | None = None) -> dict[str, Any]:
        """Read-only P0 snapshot of presence/sensor entities on loopback Home Assistant."""
        targets = list(entity_ids) if entity_ids is not None else [str(v) for v in self.entities.values()]
        states = {eid: self.read_state(eid) for eid in targets}
        return {
            "ok": all(v.get("ok") for v in states.values()) if states else True,
            "data_class": "P0",
            "read_only": True,
            "ha_cloud_blocked": True,
            "network_egress_allowed": False,
            "states": states,
        }


class ReadOnlyHomeAssistantAdapter:
    """Strictly read-only loopback P0 Home Assistant sensor client (no call_service or apply)."""

    def __init__(self, base_url: str = "http://127.0.0.1:8123", *, token: str | None = None, timeout: float = 1.5,
                 entities: Mapping[str, str] | None = None, membrane: Any = None):
        self._client = HomeAssistantAdapter(
            base_url=base_url,
            token=token,
            timeout=timeout,
            entities=entities,
            membrane=membrane,
        )
        self.base_url = self._client.base_url
        self.entities = dict(self._client.entities)

    @staticmethod
    def _check_loopback(url: str) -> str:
        return HomeAssistantAdapter._check_loopback(url)

    def read_state(self, entity_id: str) -> dict[str, Any]:
        return self._client.read_state(entity_id)

    def read_presence_snapshot(self, entity_ids: Sequence[str] | None = None) -> dict[str, Any]:
        return self._client.read_presence_snapshot(entity_ids)


# --------------------------------------------------------------------------- controller
class AmbientController:
    def __init__(self, membrane: Any, state_dir: str | Path | None = None, *, apply_os: bool = False,
                 os_backend: OsBackend | None = None, ha: HomeAssistantAdapter | None = None):
        self.membrane = membrane
        base = Path(state_dir) if state_dir is not None else Path(membrane.db_path).parent / "ambient"
        base.mkdir(parents=True, exist_ok=True)
        self.path = base / "ambient_state.json"
        self.apply_os = bool(apply_os)
        # Constructing the real mutating backend is gated on apply_os; otherwise no OS backend exists at all.
        self.os_backend: OsBackend | None = (os_backend or WindowsOsBackend()) if self.apply_os else None
        self.ha = ha

    # ---- store (atomic, append-only history)
    def _load(self) -> dict[str, Any]:
        if self.path.exists():
            return json.loads(self.path.read_text(encoding="utf-8"))
        return {"current": dict(DEFAULTS), "history": []}

    def _save(self, doc: Mapping[str, Any]) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self.path)

    def state(self) -> dict[str, Any]:
        return dict(self._load()["current"])

    def history(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._load()["history"])

    def probe_os(self, *, brightness: bool = False) -> dict[str, Any]:
        """Safe read-only probe of the host; never mutates the desktop."""
        return WindowsOsBackend.probe(brightness=brightness)

    # ---- changes
    def _gate(self, keys: list[str], preview: str, kind: str) -> None:
        d = firewall_gate(self.membrane, action_id=f"ambient-{kind}-{len(self._load()['history']) + 1}", tool_id="ambient",
                          effect_kind="local_write", targets=[f"ambient/{k}" for k in keys], risk_tier=1, preview=preview)
        if d.verdict not in ("ALLOW", "MODIFY"):
            raise PermissionError(f"M1/M4: ambient change refused by the firewall ({d.rule_id}): {d.why_plain}")

    def _push(self, changes: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
        applied: dict[str, Any] = {"store": "applied"}
        if self.os_backend is not None:
            applied["os"] = self.os_backend.apply(changes)
        if self.ha is not None:
            applied["ha"] = self.ha.apply(changes, current)
        return applied

    def set(self, *, actor: str = "harmonia", reason: str | None = None, **changes: Any) -> dict[str, Any]:
        changes = validate_changes(changes)
        doc = self._load()
        before = dict(doc["current"])
        changes = {k: v for k, v in changes.items() if before[k] != v}
        if not changes:
            return {"changed": False, "state": before}
        self._gate(sorted(changes), "Change " + ", ".join(sorted(changes)).replace("_", " ") + ".", "set")
        after = {**before, **changes}
        why = reason or "Adjusted " + ", ".join(k.replace("_", " ") for k in sorted(changes)) + " for your current state."
        doc["current"] = after
        entry = {"id": len(doc["history"]) + 1, "ts": local_now_iso(), "kind": "set", "actor": actor, "reason": why,
                 "before": before, "after": after, "changed_keys": sorted(changes), "undone": False}
        entry["applied"] = self._push(changes, after)
        entry["provenance_id"] = log_provenance(
            self.membrane, "ambient:set", why, "ambient.set",
            [{"changed": {k: [before[k], after[k]] for k in sorted(changes)}, "apply_os": self.apply_os}])
        doc["history"].append(entry)
        self._save(doc)
        return {"changed": True, "id": entry["id"], "provenance_id": entry["provenance_id"], "before": before, "after": after,
                "applied": entry["applied"]}

    def undo(self, *, actor: str = "user") -> dict[str, Any]:
        doc = self._load()
        target = next((h for h in reversed(doc["history"]) if h["kind"] == "set" and not h["undone"]), None)
        if target is None:
            return {"undone": False, "reason": "nothing to undo", "state": doc["current"]}
        current, prior = dict(doc["current"]), dict(target["before"])
        self._gate(target["changed_keys"], "Undo the last ambient change.", "undo")
        revert = {k: prior[k] for k in prior if current[k] != prior[k]}
        doc["current"] = prior
        target["undone"] = True
        entry = {"id": len(doc["history"]) + 1, "ts": local_now_iso(), "kind": "undo", "actor": actor, "undoes": target["id"],
                 "reason": "You asked to undo the last ambient change.", "before": current, "after": prior,
                 "changed_keys": sorted(revert), "undone": False}
        entry["applied"] = self._push(revert, prior)
        doc["history"].append(entry)
        self._save(doc)
        prov = log_provenance(self.membrane, "ambient:undo", entry["reason"], "ambient.undo",
                              [{"restored": {k: [current[k], prior[k]] for k in sorted(revert)}}])
        if target.get("provenance_id"):
            self.membrane.override("undo", target["provenance_id"], actor="user")  # 5B: marks the original row
        return {"undone": True, "id": entry["id"], "provenance_id": prov, "restored": prior, "applied": entry["applied"]}

    # ---- Charter 2A scenarios
    EVENING_STEPS = ((4500, 85), (3600, 70), (2700, 55))

    def evening_transition(self, step: int = 2, *, actor: str = "harmonia") -> dict[str, Any]:
        k, b = self.EVENING_STEPS[max(0, min(step, len(self.EVENING_STEPS) - 1))]
        return self.set(night_light_k=k, brightness_pct=b, actor=actor,
                        reason="It is evening, so I warmed the screen and lowered brightness.")
