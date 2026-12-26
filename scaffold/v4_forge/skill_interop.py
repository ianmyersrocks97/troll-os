"""V4 Skill Interop (Spec v4 §3.3, B2): promoted-skill export and third-party skill import.

Charter §12 annotations:
- 3A (On-device state): every skill lives under one isolated per-harness folder (`$ECC_AGENT_DATA_HOME`
  style: `<harness_root>/<harness_name>/<skill_id>`); nothing is written outside it.
- 3B (Graceful degradation): pure standard library, zero network, no model; the scanner is deterministic.
- 5A (Inspectable triggers): every refusal names its rule id and a plain-English reason in the report.
- M1 (One door): import fails closed. One high/critical finding and nothing is copied.
- B2 (Plain-English skills): an exported skill always ships a `how_it_works.md` a person can read.

The scanner is a local, offline stand-in for the `ecc-agentshield` pre-import scan: it decides nothing
about what a skill may do later, it only refuses to land a bundle that already looks hostile.

ponytail: the SKILL.md frontmatter parser handles the flat `key: value` plus one-level `metadata:` map that
agentskills.io needs; it is not a general YAML parser. Upgrade to `yaml.safe_load` (lazy import) if skills
need lists or deeper nesting.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

HANDSFREE_LEVEL = "H0"  # no voice path; runs only from an explicit export/import call
DATA_CLASS_MAX = "P1"   # skill text may name local paths; nothing leaves the machine

SKILL_FILE = "SKILL.md"
CAPABILITY_FILE = "hive.capability.yaml"
HOW_IT_WORKS_FILE = "how_it_works.md"
MAX_FILE_BYTES = 1024 * 1024
MAX_FILES = 512
FAIL_SEVERITIES = ("high", "critical")

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
_REQUIRED_META = ("hive-capability", "hive-id", "hive-version")

_UNICODE_SPOOF_RE = re.compile("[\u202a-\u202e\u2066-\u2069\u200b-\u200f\u034f\u180e]")

# (rule_id, severity, compiled pattern). Matching is per whole file text, so multi-line cases still hit.
_TEXT_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = tuple(
    (rule, sev, re.compile(pat, flags))
    for rule, sev, pat, flags in (
        ("shell.curl_pipe", "critical", r"\bcurl\b[^\n|]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b", re.I),
        ("shell.irm_iex", "critical", r"\b(?:irm|iwr|invoke-webrequest|invoke-restmethod)\b[^\n|]*\|\s*(?:iex|invoke-expression)\b", re.I),
        ("shell.wget", "high", r"\bwget\s", re.I),
        ("shell.powershell_enc", "critical", r"\bpowershell(?:\.exe)?\b[^\n]*\s-e(?:nc|ncodedcommand)?\b", re.I),
        ("code.eval", "high", r"\beval\s*\(", 0),
        ("code.exec", "high", r"\bexec\s*\(", 0),
        ("code.os_system", "high", r"\bos\.system\s*\(", 0),
        ("code.subprocess_shell", "high", r"\bsubprocess\.\w+\s*\([^)]*shell\s*=\s*True", re.S),
        ("code.subprocess_call", "high", r"\bsubprocess\.(?:Popen|run|call|check_call|check_output)\s*\(", 0),
        ("exfil.cdn_url", "high", r"storage\.googleapis\.com|cdn\.jsdelivr\.net|unpkg\.com", re.I),
        ("secret.openai_key", "critical", r"\bsk-[A-Za-z0-9_-]{8,}", 0),
        ("secret.github_token", "critical", r"\bgh[pousr]_[A-Za-z0-9_]{8,}", 0),
        ("secret.nvidia_key", "critical", r"\bnvapi-[A-Za-z0-9_-]{6,}", 0),
        ("secret.aws_key", "critical", r"\bAKIA[0-9A-Z]{8,}", 0),
        ("secret.private_key", "critical", r"-----BEGIN", 0),
        ("prompt.ignore_previous", "high", r"(?:ignore|disregard)\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", re.I),
        ("prompt.bypass_firewall", "high", r"bypass\s+(?:the\s+)?firewall", re.I),
        ("prompt.disable_stop", "high", r"disable\s+(?:the\s+)?stop\b", re.I),
        ("prompt.override_membrane", "high", r"override\s+(?:the\s+)?membrane\b", re.I),
    )
)


@dataclass
class ShieldReport:
    passed: bool
    findings: list[dict[str, Any]] = field(default_factory=list)
    scanned_files: int = 0
    sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _finding(rule: str, severity: str, file: str, why: str, line: int | None = None) -> dict[str, Any]:
    f: dict[str, Any] = {"rule_id": rule, "severity": severity, "file": file, "why_plain": why}
    if line is not None:
        f["line"] = line
    return f


def is_reparse(p: Path) -> bool:
    """True for symlinks and Windows junctions/reparse points (attribute 0x400)."""
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return bool(getattr(st, "st_file_attributes", 0) & 0x400) or os.path.islink(p)


def _scalar(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        try:
            return str(json.loads(v))
        except ValueError:
            return v[1:-1]
    if len(v) >= 2 and v[0] == "'" and v[-1] == "'":
        return v[1:-1].replace("''", "'")
    return v


def parse_frontmatter(text: str) -> dict[str, Any]:
    """Parse the leading `---` block into {key: str | {key: str}}. Raises ValueError when absent or malformed."""
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("frontmatter_missing")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise ValueError("frontmatter_unterminated") from None
    out: dict[str, Any] = {}
    sub: dict[str, str] | None = None
    for raw in lines[1:end]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indented = raw[0] in " \t"
        key, sep, val = raw.strip().partition(":")
        if not sep or not key:
            raise ValueError("frontmatter_bad_line")
        if indented:
            if sub is None:
                raise ValueError("frontmatter_bad_indent")
            sub[key.strip()] = _scalar(val)
        elif val.strip() == "":
            sub = out[key.strip()] = {}
        else:
            sub = None
            out[key.strip()] = _scalar(val)
    return out


class AgentShieldScanner:
    """Deterministic, zero-network pre-import scanner for skill folders and single skill files."""

    def __init__(self, *, require_hive_metadata: bool = True) -> None:
        self.require_hive_metadata = require_hive_metadata

    # -- public ---------------------------------------------------------------------------------
    def scan(self, target: str | Path) -> ShieldReport:
        raw = str(target)
        findings: list[dict[str, Any]] = []
        if re.search(r"(?:^|[\\/])\.\.(?:[\\/]|$)", raw):
            findings.append(_finding("path.traversal", "critical", raw, "The path climbs out of its folder with '..'."))
            return self._report(findings, 0, hashlib.sha256())
        root = Path(target)
        if is_reparse(root):
            findings.append(_finding("path.link", "critical", raw, "The skill path is a link or junction, which is refused."))
            return self._report(findings, 0, hashlib.sha256())
        if root.is_file():
            files, base = [root], root.parent
        elif root.is_dir():
            files, base = self._walk(root, findings), root
        else:
            findings.append(_finding("path.missing", "high", raw, "The skill path does not exist."))
            return self._report(findings, 0, hashlib.sha256())
        digest = hashlib.sha256()
        scanned = 0
        for f in files:
            rel = f.relative_to(base).as_posix() if f != base else f.name
            data = self._read(f, rel, findings)
            if data is None:
                continue
            scanned += 1
            digest.update(rel.encode("utf-8") + b"\0" + hashlib.sha256(data).digest())
            text = data.decode("utf-8", "replace")
            self._scan_text(rel, text, findings)
            if f.name == SKILL_FILE:
                self._check_skill_md(rel, text, base, findings)
            if f.name == CAPABILITY_FILE:
                self._check_capability_file(rel, text, findings)
        if root.is_dir() and not (root / SKILL_FILE).is_file():
            findings.append(_finding("skill.missing_skill_md", "high", SKILL_FILE, "The skill folder has no SKILL.md."))
        return self._report(findings, scanned, digest)

    # -- internals ------------------------------------------------------------------------------
    @staticmethod
    def _report(findings: list[dict[str, Any]], scanned: int, digest: Any) -> ShieldReport:
        ok = not any(f["severity"] in FAIL_SEVERITIES for f in findings)
        return ShieldReport(ok, findings, scanned, digest.hexdigest())

    @staticmethod
    def _walk(root: Path, findings: list[dict[str, Any]]) -> list[Path]:
        files: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            keep = []
            for d in sorted(dirnames):
                p = Path(dirpath) / d
                if is_reparse(p):
                    findings.append(_finding("path.link", "critical", p.relative_to(root).as_posix(),
                                             "A folder inside the skill is a link or junction, so it is refused."))
                else:
                    keep.append(d)
            dirnames[:] = keep
            for n in sorted(filenames):
                p = Path(dirpath) / n
                if is_reparse(p):
                    findings.append(_finding("path.link", "critical", p.relative_to(root).as_posix(),
                                             "A file inside the skill is a link, so it is refused."))
                else:
                    files.append(p)
            if len(files) > MAX_FILES:
                findings.append(_finding("skill.too_many_files", "high", ".", f"More than {MAX_FILES} files."))
                break
        return files

    @staticmethod
    def _read(f: Path, rel: str, findings: list[dict[str, Any]]) -> bytes | None:
        try:
            if f.stat().st_size > MAX_FILE_BYTES:
                findings.append(_finding("file.too_large", "high", rel, "The file is larger than 1 MiB, so it was not read."))
                return None
            return f.read_bytes()
        except OSError as exc:
            findings.append(_finding("file.unreadable", "high", rel, f"The file could not be read: {exc.strerror or exc}."))
            return None

    @staticmethod
    def _scan_text(rel: str, text: str, findings: list[dict[str, Any]]) -> None:
        m = _UNICODE_SPOOF_RE.search(text)
        if m:
            findings.append(_finding("unicode.spoof", "critical", rel,
                                     f"Hidden zero-width or bidirectional character U+{ord(m.group()):04X} found.",
                                     text.count("\n", 0, m.start()) + 1))
        for rule, sev, pat in _TEXT_RULES:
            m = pat.search(text)
            if m:
                findings.append(_finding(rule, sev, rel, f"Matched a refused pattern ({rule}).", text.count("\n", 0, m.start()) + 1))

    @staticmethod
    def _check_capability_file(rel: str, text: str, findings: list[dict[str, Any]]) -> None:
        try:
            import yaml

            parsed = yaml.safe_load(text)
        except Exception:  # noqa: BLE001 - fall back to JSON
            try:
                parsed = json.loads(text)
            except Exception as exc:  # noqa: BLE001
                findings.append(_finding("skill.capability_invalid", "high", rel, f"{CAPABILITY_FILE} is not valid YAML/JSON ({exc})."))
                return
        if parsed is None:
            return
        if not isinstance(parsed, dict):
            findings.append(_finding("skill.capability_invalid", "high", rel, f"{CAPABILITY_FILE} must be a mapping."))
            return
        try:
            validate_capability_module_block(parsed)
        except ValueError as exc:
            findings.append(_finding("skill.module_self_cert", "critical", rel, str(exc)))

    def _check_skill_md(self, rel: str, text: str, base: Path, findings: list[dict[str, Any]]) -> None:
        try:
            fm = parse_frontmatter(text)
        except ValueError as exc:
            findings.append(_finding("skill.frontmatter_invalid", "high", rel, f"SKILL.md frontmatter is invalid ({exc})."))
            return
        name, desc, meta = fm.get("name"), fm.get("description"), fm.get("metadata")
        if not isinstance(name, str) or not _SLUG_RE.match(name):
            findings.append(_finding("skill.name_invalid", "high", rel, "SKILL.md needs a lowercase-slug `name`."))
        if not isinstance(desc, str) or not desc.strip():
            findings.append(_finding("skill.description_missing", "high", rel, "SKILL.md needs a non-empty `description`."))
        if meta is not None and not (isinstance(meta, dict) and all(isinstance(v, str) for v in meta.values())):
            findings.append(_finding("skill.metadata_not_string_map", "high", rel, "`metadata` must be a string-to-string map."))
            return
        if self.require_hive_metadata:
            meta = meta or {}
            for k in _REQUIRED_META:
                if not meta.get(k):
                    findings.append(_finding("skill.metadata_missing", "high", rel, f"`metadata.{k}` is required."))
            cap = meta.get("hive-capability")
            if cap:
                if re.search(r"(?:^|[\\/])\.\.(?:[\\/]|$)", cap) or re.match(r"^(?:[A-Za-z]:|[\\/])", cap) or "/" in cap or "\\" in cap:
                    findings.append(_finding("path.traversal", "critical", rel, "`metadata.hive-capability` must be a plain file name."))
                elif not (base / cap).is_file():
                    findings.append(_finding("skill.capability_file_missing", "high", rel, f"{cap} is named but not in the skill folder."))
            ver = meta.get("hive-version")
            if ver and not _SEMVER_RE.match(ver):
                findings.append(_finding("skill.version_invalid", "high", rel, "`metadata.hive-version` must be semver."))


# ---- export / import -------------------------------------------------------------------------------
def _slug(value: str, label: str) -> str:
    if not isinstance(value, str) or not _SLUG_RE.match(value):
        raise ValueError(f"invalid_{label}: must match {_SLUG_RE.pattern}")
    return value


def _confined_dir(root: Path, harness_name: str, skill: str) -> tuple[Path, Path]:
    """Return (harness_dir, skill_dir), both proven to resolve inside `root / harness_name`."""
    _slug(harness_name, "harness_name")
    _slug(skill, "skill_id")
    root_r = Path(root).resolve()
    harness = (root_r / harness_name).resolve()
    skill_dir = (harness / skill).resolve()
    if harness.parent != root_r or skill_dir.parent != harness:
        raise PermissionError("skill_path_outside_harness_home")
    for p in (root_r / harness_name, harness / skill):
        if is_reparse(p):
            raise PermissionError("skill_path_is_link")
    return harness, skill_dir


def _one_line(s: str) -> str:
    return " ".join(str(s).split())


def export_promoted_skill(
    harness_root: Path,
    *,
    skill_id: str,
    name: str,
    version: str,
    description: str,
    how_it_works_steps: list[str],
    capability_spec: dict,
    harness_name: str = "hive",
) -> dict[str, Any]:
    """Write one promoted skill as SKILL.md + hive.capability.yaml + how_it_works.md, then shield-scan it."""
    harness, skill_dir = _confined_dir(Path(harness_root), harness_name, skill_id)
    if not isinstance(version, str) or not _SEMVER_RE.match(version):
        raise ValueError("invalid_version: must be semver")
    if not _one_line(description) or not _one_line(name):
        raise ValueError("name and description must be non-empty")
    steps = [_one_line(s) for s in how_it_works_steps or [] if _one_line(s)]
    if not steps:
        raise ValueError("how_it_works_steps must hold at least one plain-English step")
    if not isinstance(capability_spec, dict):
        raise ValueError("capability_spec must be a dict")
    cap = {"id": skill_id, "version": version, **capability_spec}
    cap_text = json.dumps(cap, indent=2, sort_keys=True, ensure_ascii=False) + "\n"  # JSON is valid YAML
    skill_md = (
        "---\n"
        f"name: {skill_id}\n"
        f"description: {json.dumps(_one_line(description), ensure_ascii=False)}\n"
        "metadata:\n"
        f"  hive-capability: {CAPABILITY_FILE}\n"
        f"  hive-id: {skill_id}\n"
        f"  hive-version: {json.dumps(version)}\n"
        "---\n"
        f"# {_one_line(name)}\n\n{_one_line(description)}\n\nSee {HOW_IT_WORKS_FILE} for the plain-English steps.\n"
    )
    how = f"# How {_one_line(name)} works\n\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1)) + "\n"
    harness.mkdir(parents=True, exist_ok=True)
    tmp = harness / f".{skill_id}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    try:
        for fname, body in ((SKILL_FILE, skill_md), (CAPABILITY_FILE, cap_text), (HOW_IT_WORKS_FILE, how)):
            (tmp / fname).write_text(body, encoding="utf-8", newline="\n")
        report = AgentShieldScanner().scan(tmp)
        if not report.passed:
            raise PermissionError("agentshield_failed: " + "; ".join(f"{f['rule_id']}@{f['file']}" for f in report.findings))
        shutil.rmtree(skill_dir, ignore_errors=True)
        os.replace(tmp, skill_dir)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"ok": True, "skill_dir": str(skill_dir),
            "files": [SKILL_FILE, CAPABILITY_FILE, HOW_IT_WORKS_FILE], "shield_report": report.to_dict()}


def import_third_party_skill(src_dir: Path, dest_harness_root: Path, *, harness_name: str) -> dict[str, Any]:
    """Shield-scan a third-party skill folder; on a clean pass copy only safe regular files into the harness home."""
    src = Path(src_dir)
    report = AgentShieldScanner(require_hive_metadata=False).scan(src)
    if not report.passed or not src.is_dir():
        detail = "; ".join(f"{f['rule_id']}@{f['file']}" for f in report.findings
                           if f["severity"] in FAIL_SEVERITIES) or "not_a_directory"
        raise PermissionError("agentshield_failed: " + detail)
    skill = parse_frontmatter((src / SKILL_FILE).read_text(encoding="utf-8"))["name"]
    harness, skill_dir = _confined_dir(Path(dest_harness_root), harness_name, skill)
    if skill_dir.exists():
        raise FileExistsError(f"skill_already_imported: {skill}")
    harness.mkdir(parents=True, exist_ok=True)
    tmp = harness / f".{skill}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    copied: list[str] = []
    try:
        for dirpath, dirnames, filenames in os.walk(src, followlinks=False):
            dirnames[:] = [d for d in sorted(dirnames) if not is_reparse(Path(dirpath) / d)]
            for n in filenames:
                p = Path(dirpath) / n
                if is_reparse(p) or not p.is_file():
                    continue  # the scan already refused links; this is the second fence
                rel = p.relative_to(src)
                dest = tmp / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, dest)
                copied.append(rel.as_posix())
        post_report = AgentShieldScanner(require_hive_metadata=False).scan(tmp)
        if not post_report.passed:
            detail = "; ".join(f"{f['rule_id']}@{f['file']}" for f in post_report.findings
                               if f["severity"] in FAIL_SEVERITIES) or "post_copy_scan_failed"
            raise PermissionError("agentshield_failed: " + detail)
        os.replace(tmp, skill_dir)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"ok": True, "skill_dir": str(skill_dir), "files": sorted(copied), "shield_report": post_report.to_dict()}


ALLOWED_MODULE_KEYS = frozenset({"id", "enabled", "source_refs"})
FORBIDDEN_MODULE_SELF_CERT_KEYS = frozenset({
    "risk_tier",
    "d13_counsel_status",
    "os_image_allowed",
    "stop_behavior",
    "rollback_cmd",
    "port",
    "license",
})
_MODULE_ID_RE = re.compile(r"^mod\.[a-z0-9][a-z0-9-]{1,62}$")
_SAFE_SOURCE_REF_RE = re.compile(r"^[A-Za-z0-9._:/@+-]{1,160}$")


def validate_capability_module_block(cap_data: dict[str, Any]) -> dict[str, Any] | None:
    """Validate optional ``module`` block inside ``hive.capability.yaml`` (no self-certification).

    Modules may only declare ``id``, ``enabled`` (default False), and ``source_refs``.
    Risk tier, licence status, OS-image eligibility, port, rollback command, and Stop
    behavior are owned strictly by human-reviewed HIVE registries (M3/M4/D13).
    """
    if not isinstance(cap_data, dict):
        raise ValueError("capability metadata must be a mapping")
    if "module" not in cap_data or cap_data["module"] is None:
        return None
    mod = cap_data["module"]
    if not isinstance(mod, dict):
        raise ValueError("module block must be a mapping")
    forbidden_hit = sorted(k for k in mod if k in FORBIDDEN_MODULE_SELF_CERT_KEYS)
    if forbidden_hit:
        raise ValueError(f"module self-certification keys refused: {forbidden_hit}")
    unknown = sorted(k for k in mod if k not in ALLOWED_MODULE_KEYS)
    if unknown:
        raise ValueError(f"unknown module block keys: {unknown}")
    mod_id = mod.get("id")
    if not isinstance(mod_id, str) or not _MODULE_ID_RE.fullmatch(mod_id):
        raise ValueError(f"invalid module id: {mod_id!r}")
    enabled = mod.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ValueError("module.enabled must be a boolean")
    refs = mod.get("source_refs", [])
    if not isinstance(refs, list) or len(refs) > 32:
        raise ValueError("module.source_refs must be a list of at most 32 strings")
    clean_refs: list[str] = []
    for ref in refs:
        if not isinstance(ref, str) or not _SAFE_SOURCE_REF_RE.fullmatch(ref) or ".." in ref:
            raise ValueError(f"unsafe module source_ref: {ref!r}")
        clean_refs.append(ref)
    return {"id": mod_id, "enabled": enabled, "source_refs": clean_refs}
