"""Strict Cartridge Manifest Schema Validator (Python counterpart to shared/cartridge.schema.json)."""
from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import urlparse

SLOT_TYPES = frozenset({"orchestrator", "heavy_worker", "lora_persona", "micro_verifier", "media_worker"})
ENGINES = frozenset({"llama_cpp", "litert", "mlx", "onnx", "webgpu"})
THERMAL_MODES = frozenset({"drop_3d", "queue_to_pc", "throttle_batch"})
ISOLATIONS = frozenset({"in_process", "cli", "local_port"})

ALLOWED_KEYS = frozenset({
    "schema_version",
    "id",
    "name",
    "version",
    "slot_type",
    "min_ram_gb",
    "estimated_vram_mb",
    "recommended_ctx",
    "engine",
    "params_billions",
    "quantization",
    "base_model_sha256",
    "weights_sha256",
    "weights_url",
    "system_prompt",
    "tool_definitions",
    "ui_skin_ref",
    "thermal_fallback_mode",
    "license",
    "license_isolation",
})

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
_QUANT_RE = re.compile(r"^[A-Za-z0-9_.-]{2,24}$")
# R4-6: Catch all GPL/AGPL variants ("GPLv3", "AGPLv3", "GNU GPL, version 2", "GPL/MIT", "(GPL)", "GPL+", "General Public License v3")
_COPYLEFT_RE = re.compile(
    r"(?:(?:^|[^a-z])a?gpl(?:$|[^a-z]|v?\d)|(?:gnu\s+)?(?:affero\s+)?general\s+public\s+licen[cs]e)",
    re.IGNORECASE,
)


def is_allowed_weights_url(url: str) -> bool:
    try:
        u = urlparse(url)
    except Exception:
        return False
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    # Reject embedded credentials
    if u.username is not None or u.password is not None:
        return False
    host = u.hostname.lower()
    # Reject unspecified wildcard bind addresses
    if host in ("0.0.0.0", "::", "[::]"):
        return False
    if host in ("localhost", "127.0.0.1", "::1"):
        return True
    if u.scheme != "https":
        return False
    if host == "huggingface.co" or host.endswith(".huggingface.co") or host == "hf.co":
        return True
    if host.endswith(".local") or host.endswith(".ts.net"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_unspecified or ip.is_multicast:
            return False
        if ip.is_private or ip.is_loopback or ip.is_link_local:
            return True
        if isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.ip_network("100.64.0.0/10"):
            return True
    except ValueError:
        pass
    return False


def validate_cartridge_manifest(raw: Any) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not isinstance(raw, dict):
        return False, ["Manifest must be a JSON object"]

    unknown = sorted(set(raw.keys()) - ALLOWED_KEYS)
    if unknown:
        errors.append(f"Unknown properties not allowed by schema: {', '.join(unknown)}")

    if raw.get("schema_version") != "1.0":
        errors.append('schema_version must be "1.0"')
    if not isinstance(raw.get("id"), str) or not _ID_RE.match(raw["id"]):
        errors.append("id must match ^[a-z0-9][a-z0-9._-]{1,63}$")
    if not isinstance(raw.get("name"), str) or not raw["name"].strip() or len(raw["name"]) > 120:
        errors.append("name must be a non-empty string (<=120 chars)")
    if not isinstance(raw.get("version"), str) or not _SEMVER_RE.match(raw["version"]):
        errors.append("version must be valid SemVer")
    slot_type = raw.get("slot_type")
    if not isinstance(slot_type, str) or slot_type not in SLOT_TYPES:
        errors.append("slot_type invalid")

    min_ram = raw.get("min_ram_gb")
    if isinstance(min_ram, bool) or not isinstance(min_ram, (int, float)) or not (1 <= float(min_ram) <= 128):
        errors.append("min_ram_gb must be between 1 and 128")

    vram = raw.get("estimated_vram_mb")
    if isinstance(vram, bool) or not isinstance(vram, int) or not (16 <= vram <= 65536):
        errors.append("estimated_vram_mb must be an integer between 16 and 65536")

    ctx = raw.get("recommended_ctx")
    if isinstance(ctx, bool) or not isinstance(ctx, int) or not (256 <= ctx <= 131072):
        errors.append("recommended_ctx must be an integer between 256 and 131072")

    engine = raw.get("engine")
    if not isinstance(engine, str) or engine not in ENGINES:
        errors.append("engine invalid")

    if "params_billions" in raw and raw["params_billions"] is not None:
        pb = raw["params_billions"]
        if isinstance(pb, bool) or not isinstance(pb, (int, float)) or not (0.01 <= float(pb) <= 120.0):
            errors.append("params_billions must be a number between 0.01 and 120")

    if "quantization" in raw and raw["quantization"] is not None:
        q = raw["quantization"]
        if not isinstance(q, str) or not _QUANT_RE.match(q):
            errors.append("quantization must match ^[A-Za-z0-9_.-]{2,24}$")

    if slot_type == "lora_persona":
        sha = raw.get("base_model_sha256")
        if not isinstance(sha, str) or not _SHA256_RE.match(sha):
            errors.append('base_model_sha256 (64 hex chars) is required when slot_type == "lora_persona"')
    elif "base_model_sha256" in raw and raw["base_model_sha256"] is not None:
        if not isinstance(raw["base_model_sha256"], str) or not _SHA256_RE.match(raw["base_model_sha256"]):
            errors.append("base_model_sha256 must be 64 lowercase hex chars")

    if "weights_sha256" in raw and raw["weights_sha256"] is not None:
        if not isinstance(raw["weights_sha256"], str) or not _SHA256_RE.match(raw["weights_sha256"]):
            errors.append("weights_sha256 must be 64 lowercase hex chars")

    if not isinstance(raw.get("weights_url"), str) or not is_allowed_weights_url(raw["weights_url"]):
        errors.append("weights_url must be a local LAN/Tailscale PC URL or official Hugging Face HTTPS mirror")

    if not isinstance(raw.get("system_prompt"), str) or len(raw["system_prompt"]) > 16384:
        errors.append("system_prompt must be a string (<=16384 chars)")

    tools = raw.get("tool_definitions")
    if not isinstance(tools, list):
        errors.append("tool_definitions must be a list")
    else:
        for i, td in enumerate(tools):
            if not isinstance(td, dict) or not str(td.get("name", "")).strip() or not str(td.get("description", "")).strip():
                errors.append(f"tool_definitions[{i}] must have non-empty name and description")

    if not isinstance(raw.get("ui_skin_ref"), str) or not raw["ui_skin_ref"].strip():
        errors.append("ui_skin_ref must be a non-empty string")

    tf = raw.get("thermal_fallback_mode")
    if not isinstance(tf, str) or tf not in THERMAL_MODES:
        errors.append("thermal_fallback_mode invalid")

    iso = raw.get("license_isolation")
    if iso is not None and (not isinstance(iso, str) or iso not in ISOLATIONS):
        errors.append("license_isolation invalid")

    # R4-6: License is mandatory; any GPL/AGPL (including GPLv3/AGPLv3/GNU General Public License)
    # MUST declare cli or local_port isolation.
    lic = raw.get("license")
    if not isinstance(lic, str) or not lic.strip():
        errors.append("license is required (declare SPDX license; GPL/AGPL requires cli or local_port isolation)")
    elif _COPYLEFT_RE.search(lic):
        if iso not in ("cli", "local_port"):
            errors.append(f"GPL/AGPL cartridge ({lic}) MUST declare license_isolation of 'cli' or 'local_port'")

    return len(errors) == 0, errors
