"""Hardened, digest-pinned secondary Fedora bootc bundle factory (stdlib only).

Charter §12 annotations:
- HANDSFREE_LEVEL = "H0"
- DATA_CLASS_MAX = "P1"
- Primary standalone OS remains Debian 13 (``os-image/debian13_desktop/``) per ``D-OS-BASE``.
- Fedora ``bootc`` is the secondary image track. Verified digests come from
  ``os-image/tests/fedora_min/REPORT.md`` (2026-12-17 metadata research).
- Zero floating tags, zero shell interpolation of node inputs, zero unpinned pip/dnf installs,
  uid/gid 1000 hardened systemd unit matching ``scaffold/workspace/linux_genie.py`` and
  ``hexgenie-coordinator.service``, and strictly loopback-only Podman Quadlets
  (``Network=host`` + ``OLLAMA_HOST=127.0.0.1:11434``, no ``PublishPort``).
- Physical boot/rollback and counsel legal sign-off (D13) remain unverified
  (``HARDWARE_BOOT_TESTED = False``, ``D13_COUNSEL_CLEARED = False``).
"""
from __future__ import annotations

import configparser
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"
PRIMARY_OS = "debian13"
SECONDARY_TRACK = "fedora_bootc"
HARDWARE_BOOT_TESTED = False
D13_COUNSEL_CLEARED = False

MODEL_SERVER_PORTS = frozenset({8080, 8081, 1234, 11434, 4000})
VALID_DUTIES = ("BRAIN", "BODY", "FACE")
VALID_GPU_MODES = ("cpu_only", "nvidia_open_cdi")

VERIFIED_BASE_IMAGES: dict[str, dict[str, Any]] = {
    "fedora44-minimal": {
        "ref": "quay.io/bootc-devel/fedora-bootc-44-minimal@sha256:ab9dc30a567cf8f3173e7a3ec9e86883dbd7425fc05e471abd77af218cc27a4b",
        "amd64_manifest": "sha256:1f8cdde337f8cb5d15b6cb7a715250b473be06a43d8d31390e59c746b4f9ff5d",
        "kernel": "7.3.8-200.fc44",
        "upstream_cosign_verified": False,
        "registry_tier": "konflux-dev",
    },
    "fedora44-standard": {
        "ref": "quay.io/fedora/fedora-bootc@sha256:4156140fab1f29007e4ab10bc892aab39ceac7517963e5b25a388fe2c563b02e",
        "amd64_manifest": "sha256:3ba51eda4de9d8fff84fecff3e93af2ff0c134927c76ff0022968f53c681f3db",
        "kernel": "7.3.9-200.fc44",
        "upstream_cosign_verified": False,
        "registry_tier": "official-standard",
    },
}

_NODE_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::[0-9]{1,5})?$")
_REPO_SEG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_FORBIDDEN_TAG_RE = re.compile(r":(?:latest|stable|main-latest|main-stable|dev|main|rawhide|edge|nightly)\b", re.IGNORECASE)
_CTRL_OR_WS_RE = re.compile(r"[\x00-\x1f\x7f\s]")
_WIN_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_link_or_reparse(path: Path) -> bool:
    if path.is_symlink():
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return bool(getattr(st, "st_file_attributes", 0) & 0x0400)


def validate_node_name(name: Any) -> str:
    if not isinstance(name, str) or not _NODE_NAME_RE.fullmatch(name):
        raise ValueError(f"node_name must match DNS label ^[a-z0-9](?:[a-z0-9-]{{0,61}}[a-z0-9])?$ (got {name!r})")
    return name


def validate_digest_pinned_image(ref: Any, label: str = "image") -> str:
    if not isinstance(ref, str) or not ref or _CTRL_OR_WS_RE.search(ref):
        raise ValueError(f"{label} must be a non-empty digest-pinned image reference (got {ref!r})")
    if ref.count("@") != 1:
        raise ValueError(f"{label} must be pinned strictly by @sha256:<64 hex> without a tag (got {ref!r})")
    name_part, digest_part = ref.split("@", 1)
    if not _DIGEST_RE.fullmatch(digest_part):
        raise ValueError(f"{label} must be pinned strictly by @sha256:<64 hex> (got {ref!r})")
    if "/" not in name_part:
        raise ValueError(f"{label} must include registry host and repository path (got {ref!r})")
    host, repo = name_part.split("/", 1)
    if not _HOST_RE.fullmatch(host) or ".." in host:
        raise ValueError(f"{label} has invalid registry host (got {ref!r})")
    if ":" in repo:
        raise ValueError(f"{label} refuses tag before @sha256 digest: {ref!r}")
    segs = repo.split("/")
    if not segs or any((not seg or seg in (".", "..") or not _REPO_SEG_RE.fullmatch(seg)) for seg in segs):
        raise ValueError(f"{label} has invalid repository path segment (got {ref!r})")
    return ref


def validate_duties(duties: Sequence[str]) -> tuple[str, ...]:
    if isinstance(duties, (str, bytes)) or not isinstance(duties, Sequence):
        raise ValueError("duties must be a non-empty sequence of duty names")
    out: set[str] = set()
    for d in duties:
        if not isinstance(d, str) or d not in VALID_DUTIES:
            raise ValueError(f"invalid duty {d!r}; expected exact uppercase member of {VALID_DUTIES}")
        out.add(d)
    if not out:
        raise ValueError("duties must not be empty")
    return tuple(sorted(out))


def _validate_bundle_relpath(rel: Any) -> str:
    if not isinstance(rel, str) or not rel or _CTRL_OR_WS_RE.search(rel):
        raise ValueError(f"unsafe bundle path: {rel!r}")
    if ":" in rel or "\\" in rel or rel.startswith("/"):
        raise ValueError(f"unsafe bundle path: {rel!r}")
    parts = rel.split("/")
    for part in parts:
        if not part or part in (".", "..") or part.endswith((".", " ")):
            raise ValueError(f"unsafe bundle path: {rel!r}")
        stem = part.split(".", 1)[0].upper()
        if stem in _WIN_RESERVED_NAMES:
            raise ValueError(f"unsafe Windows reserved bundle path: {rel!r}")
    return rel


def generate_bootc_bundle(
    *,
    node_name: str,
    duties: Sequence[str],
    base_key: str | None = "fedora44-minimal",
    base_image_ref: str | None = None,
    gpu_mode: str = "cpu_only",
    brain_ollama_image: str | None = None,
    body_worker_image: str | None = None,
) -> dict[str, Any]:
    """Generate a deterministic, hardened, digest-pinned secondary Fedora bootc bundle dict."""
    clean_name = validate_node_name(node_name)
    clean_duties = validate_duties(duties)
    if gpu_mode not in VALID_GPU_MODES:
        raise ValueError(f"gpu_mode must be one of {VALID_GPU_MODES} (got {gpu_mode!r})")

    resolved_base_key: str | None
    if base_image_ref is not None:
        base_ref = validate_digest_pinned_image(base_image_ref, "base_image_ref")
        resolved_base_key = None
        base_meta: dict[str, Any] = {
            "ref": base_ref,
            "amd64_manifest": None,
            "kernel": None,
            "upstream_cosign_verified": False,
            "registry_tier": "custom-digest-pinned",
        }
    else:
        if base_key is None or base_key not in VERIFIED_BASE_IMAGES:
            raise ValueError(f"unknown base_key {base_key!r}; expected one of {sorted(VERIFIED_BASE_IMAGES)}")
        resolved_base_key = base_key
        base_meta = dict(VERIFIED_BASE_IMAGES[base_key])
        base_ref = base_meta["ref"]

    ollama_ref = validate_digest_pinned_image(brain_ollama_image, "brain_ollama_image") if brain_ollama_image is not None else None
    worker_ref = validate_digest_pinned_image(body_worker_image, "body_worker_image") if body_worker_image is not None else None

    if "BRAIN" in clean_duties and ollama_ref is None:
        raise ValueError("BRAIN duty requires an explicit digest-pinned brain_ollama_image (never invents :latest)")

    files: dict[str, str] = {}

    profile = {
        "schema": "hexgenie.fedora-bootc.node.v1",
        "node_name": clean_name,
        "duties": list(clean_duties),
        "gpu_mode": gpu_mode,
        "base_image": base_ref,
        "bind_policy": "loopback_only",
        "blocked_model_ports": sorted(MODEL_SERVER_PORTS),
        "primary_os": PRIMARY_OS,
        "secondary_track": SECONDARY_TRACK,
        "hardware_boot_tested": HARDWARE_BOOT_TESTED,
        "d13_counsel_cleared": D13_COUNSEL_CLEARED,
    }
    files["etc/hexgenie/node-profile.json"] = json.dumps(profile, indent=2, sort_keys=True) + "\n"

    files["etc/tmpfiles.d/hexgenie.conf"] = (
        "d /var/lib/hexgenie 0750 root hexgenie -\n"
        "d /var/lib/hexgenie/work 0700 hexgenie hexgenie -\n"
        "d /var/lib/hexgenie/ollama 0700 root root -\n"
        "d /run/user/1000 0700 hexgenie hexgenie -\n"
    )

    files["etc/systemd/system/var-lib-hexgenie.mount"] = (
        "[Unit]\n"
        "Description=HexGenie Persistent State Volume\n"
        "Before=local-fs.target\n"
        "Requires=systemd-fsck@dev-disk-by\\x2dpartlabel-HEXGENIE_STATE.service\n"
        "After=systemd-fsck@dev-disk-by\\x2dpartlabel-HEXGENIE_STATE.service\n"
        "\n"
        "[Mount]\n"
        "What=/dev/disk/by-partlabel/HEXGENIE_STATE\n"
        "Where=/var/lib/hexgenie\n"
        "Type=ext4\n"
        "Options=rw,nodev,nosuid,noexec\n"
        "\n"
        "[Install]\n"
        "WantedBy=local-fs.target\n"
    )

    service_text = (
        "[Unit]\n"
        "Description=HexGenie v4 Mesh Node Agent (unprivileged uid 1000, Unix socket only)\n"
        "Requires=var-lib-hexgenie.mount\n"
        "After=local-fs.target var-lib-hexgenie.mount systemd-tmpfiles-setup.service\n"
        "RequiresMountsFor=/var/lib/hexgenie\n"
        "\n"
        "[Service]\n"
        "Type=simple\n"
        "User=hexgenie\n"
        "Group=hexgenie\n"
        "WorkingDirectory=/usr/lib/hexgenie\n"
        "ExecStart=/usr/bin/python3 -IB /usr/lib/hexgenie/scaffold/workspace/linux_genie.py serve --state /var/lib/hexgenie/work\n"
        "UMask=0077\n"
        "NoNewPrivileges=true\n"
        "PrivateTmp=true\n"
        "PrivateDevices=true\n"
        "ProtectSystem=strict\n"
        "InaccessiblePaths=-/home -/root\n"
        "ProtectKernelTunables=true\n"
        "ProtectKernelModules=true\n"
        "ProtectControlGroups=true\n"
        "RestrictNamespaces=true\n"
        "RestrictAddressFamilies=AF_UNIX\n"
        "RestrictSUIDSGID=true\n"
        "LockPersonality=true\n"
        "CapabilityBoundingSet=\n"
        "ReadWritePaths=/var/lib/hexgenie/work /run/user/1000\n"
        "MemoryMax=512M\n"
        "CPUQuota=150%\n"
        "TasksMax=24\n"
        "KillMode=control-group\n"
        "Restart=on-failure\n"
        "RestartSec=3\n"
        "\n"
        "[Install]\n"
        "WantedBy=multi-user.target\n"
    )
    files["etc/systemd/system/hexgenie-mesh-node.service"] = service_text

    copy_quadlets: list[str] = []
    if "BRAIN" in clean_duties and ollama_ref is not None:
        gpu_line = "AddDevice=nvidia.com/gpu=all\n" if gpu_mode == "nvidia_open_cdi" else ""
        # Network=host with OLLAMA_HOST=127.0.0.1:11434 binds host loopback directly (no PublishPort).
        ollama_unit = (
            "[Unit]\n"
            "Description=HexGenie Loopback-Only Ollama BRAIN (digest-pinned)\n"
            "Requires=var-lib-hexgenie.mount\n"
            "After=local-fs.target var-lib-hexgenie.mount systemd-tmpfiles-setup.service\n"
            "RequiresMountsFor=/var/lib/hexgenie\n"
            "\n"
            "[Container]\n"
            f"Image={ollama_ref}\n"
            "ContainerName=hexgenie-ollama-loopback\n"
            "Network=host\n"
            "Environment=OLLAMA_HOST=127.0.0.1:11434\n"
            "Volume=/var/lib/hexgenie/ollama:/root/.ollama:Z\n"
            "Tmpfs=/tmp:rw,noexec,nosuid,size=256m\n"
            f"{gpu_line}"
            "NoNewPrivileges=true\n"
            "DropCapability=ALL\n"
            "ReadOnly=true\n"
            "\n"
            "[Service]\n"
            "Restart=on-failure\n"
            "RestartSec=5\n"
            "\n"
            "[Install]\n"
            "WantedBy=multi-user.target\n"
        )
        qpath = "etc/containers/systemd/hexgenie-ollama-loopback.container"
        files[qpath] = ollama_unit
        copy_quadlets.append(f"COPY {qpath} /{qpath}")

    if "BODY" in clean_duties and worker_ref is not None:
        worker_unit = (
            "[Unit]\n"
            "Description=HexGenie Bounded BODY Worker (digest-pinned, Network=none)\n"
            "\n"
            "[Container]\n"
            f"Image={worker_ref}\n"
            "ContainerName=hexgenie-body-worker\n"
            "Network=none\n"
            "NoNewPrivileges=true\n"
            "DropCapability=ALL\n"
            "ReadOnly=true\n"
            "\n"
            "[Service]\n"
            "Restart=on-failure\n"
            "RestartSec=5\n"
            "\n"
            "[Install]\n"
            "WantedBy=multi-user.target\n"
        )
        qpath = "etc/containers/systemd/hexgenie-body-worker.container"
        files[qpath] = worker_unit
        copy_quadlets.append(f"COPY {qpath} /{qpath}")

    gpu_note = (
        "# Blackwell RTX 5070 Ti: requires kernel-matched nvidia-open module build + CDI spec.\n"
        "# Do NOT install closed proprietary NVIDIA modules or mismatched 7.3.6 akmods.\n"
        if gpu_mode == "nvidia_open_cdi"
        else "# CPU-only trial image (no NVIDIA kernel module stage).\n"
    )
    containerfile_lines = [
        f"FROM {base_ref}",
        "# Secondary image track (primary standalone OS remains Debian 13 per D-OS-BASE).",
        "# Build context must provide the staged, hash-pinned payload tree under usr/lib/hexgenie.",
        gpu_note.rstrip("\n"),
        "RUN groupadd -g 1000 hexgenie \\",
        "    && useradd -u 1000 -g 1000 --no-create-home --shell /usr/sbin/nologin hexgenie \\",
        "    && install -d -m 0750 -o 0 -g 1000 /var/lib/hexgenie \\",
        "    && install -d -m 0700 -o 1000 -g 1000 /var/lib/hexgenie/work /run/user/1000 \\",
        "    && install -d -m 0700 -o 0 -g 0 /var/lib/hexgenie/ollama \\",
        "    && install -d -m 0750 -o root -g 1000 /etc/hexgenie",
        "COPY usr/lib/hexgenie /usr/lib/hexgenie",
        "COPY etc/hexgenie/node-profile.json /etc/hexgenie/node-profile.json",
        "COPY etc/tmpfiles.d/hexgenie.conf /etc/tmpfiles.d/hexgenie.conf",
        "COPY etc/systemd/system/var-lib-hexgenie.mount /etc/systemd/system/var-lib-hexgenie.mount",
        "COPY etc/systemd/system/hexgenie-mesh-node.service /etc/systemd/system/hexgenie-mesh-node.service",
        *copy_quadlets,
        "RUN chown root:hexgenie /etc/hexgenie/node-profile.json && chmod 0640 /etc/hexgenie/node-profile.json",
        "RUN systemctl enable var-lib-hexgenie.mount hexgenie-mesh-node.service",
        'LABEL org.hexgenie.primary_os="debian13" org.hexgenie.track="fedora_bootc" org.hexgenie.bind_policy="loopback_only"',
        "",
    ]
    files["Containerfile"] = "\n".join(containerfile_lines)

    file_hashes = {k: _sha256_text(v) for k, v in sorted(files.items())}
    manifest = {
        "schema": "hexgenie.fedora-bootc.manifest.v1",
        "node_name": clean_name,
        "duties": list(clean_duties),
        "gpu_mode": gpu_mode,
        "base_key": resolved_base_key,
        "base": base_meta,
        "quadlet_images": {
            "brain_ollama_image": ollama_ref if "BRAIN" in clean_duties else None,
            "body_worker_image": worker_ref if "BODY" in clean_duties else None,
        },
        "primary_os": PRIMARY_OS,
        "secondary_track": SECONDARY_TRACK,
        "hardware_boot_tested": HARDWARE_BOOT_TESTED,
        "upstream_cosign_verified": False,
        "d13_counsel_cleared": D13_COUNSEL_CLEARED,
        "rollback_test_required": True,
        "files_sha256": file_hashes,
    }
    files["manifest.json"] = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    return {"manifest": manifest, "files": files}


def audit_bootc_bundle(bundle: Mapping[str, Any]) -> dict[str, Any]:
    """Audit a bootc bundle via line-level security checks AND exact canonical regeneration."""
    errors: list[str] = []
    if not isinstance(bundle, Mapping):
        return {"ok": False, "errors": ["bundle must be a mapping"]}
    files = bundle.get("files")
    manifest = bundle.get("manifest")
    if not isinstance(files, Mapping) or not isinstance(manifest, Mapping):
        return {"ok": False, "errors": ["bundle missing files or manifest"]}
    if any(not isinstance(k, str) for k in files.keys()):
        return {"ok": False, "errors": ["bundle file keys must be strings"]}

    if manifest.get("primary_os") != PRIMARY_OS:
        errors.append("manifest.primary_os must remain 'debian13'")
    if manifest.get("hardware_boot_tested") is not False:
        errors.append("manifest.hardware_boot_tested must be false until real boot test")
    if manifest.get("d13_counsel_cleared") is not False:
        errors.append("manifest.d13_counsel_cleared must be false until counsel sign-off")

    raw_manifest_file = files.get("manifest.json")
    if not isinstance(raw_manifest_file, str):
        errors.append("files['manifest.json'] missing or non-string")
    else:
        try:
            parsed_manifest_file = json.loads(raw_manifest_file)
        except (ValueError, RecursionError) as exc:
            errors.append(f"files['manifest.json'] invalid JSON: {exc}")
        else:
            if parsed_manifest_file != manifest:
                errors.append("files['manifest.json'] does not match manifest object")

    expected_hashes = manifest.get("files_sha256")
    if not isinstance(expected_hashes, Mapping):
        errors.append("manifest.files_sha256 missing")
    elif any(not isinstance(k, str) for k in expected_hashes.keys()):
        errors.append("manifest.files_sha256 keys must be strings")
    else:
        actual_keys = sorted(k for k in files.keys() if k != "manifest.json")
        if sorted(expected_hashes.keys()) != actual_keys:
            errors.append("manifest.files_sha256 key set mismatch")
        for k, exp in expected_hashes.items():
            raw_val = files.get(k)
            if not isinstance(raw_val, str):
                errors.append(f"file {k} must be a string")
                continue
            try:
                digest = _sha256_text(raw_val)
            except UnicodeEncodeError:
                errors.append(f"file {k} contains invalid UTF-8 / lone surrogate")
                continue
            if digest != exp:
                errors.append(f"sha256 mismatch for {k}")

    # Line-level defense-in-depth checks (do NOT use ConfigParser(strict=False), which collapses duplicates).
    for rel, text in sorted(files.items()):
        try:
            _validate_bundle_relpath(rel)
        except ValueError as exc:
            errors.append(str(exc))
        body = str(text)
        joined_body = re.sub(r"\\\r?\n", " ", body)
        if _FORBIDDEN_TAG_RE.search(joined_body):
            errors.append(f"forbidden floating tag in {rel}")
        if "0.0.0.0" in joined_body or "[::]" in joined_body:
            errors.append(f"forbidden wildcard bind in {rel}")
        if re.search(r"\bcurl\b[^\n]*\|\s*(?:sh|bash)\b", joined_body, re.IGNORECASE):
            errors.append(f"forbidden curl | sh/bash in {rel}")
        if re.search(r"\bpip3?\s+install\b", joined_body, re.IGNORECASE):
            errors.append(f"forbidden unpinned pip install in {rel}")
        if re.search(r"\bdnf\s+install\b", joined_body, re.IGNORECASE):
            errors.append(f"forbidden unpinned dnf install in {rel}")
        if rel == "Containerfile":
            for raw_ln in joined_body.splitlines():
                ln = raw_ln.strip()
                if re.match(r"^FROM\s", ln, re.IGNORECASE):
                    parts = ln.split()
                    if len(parts) < 2:
                        errors.append("Containerfile malformed FROM")
                    else:
                        try:
                            validate_digest_pinned_image(parts[1], "Containerfile FROM")
                        except ValueError as exc:
                            errors.append(str(exc))
                if re.match(r"^COPY\s+.*--from=", ln, re.IGNORECASE):
                    errors.append("Containerfile COPY --from= refused")
                if re.match(r"^ADD\s+https?://", ln, re.IGNORECASE):
                    errors.append("Containerfile remote ADD refused")
                if re.match(r"^ENV\b.*OLLAMA_HOST=", ln, re.IGNORECASE) and "127.0.0.1:" not in ln:
                    errors.append("Containerfile OLLAMA_HOST must be loopback-only")
        if rel.endswith((".service", ".container", ".conf", ".pod", ".mount")):
            for raw_ln in body.splitlines():
                ln = raw_ln.strip()
                if not ln or ln.startswith(("#", ";", "[")):
                    continue
                if "=" not in ln:
                    continue
                k, v = (x.strip() for x in ln.split("=", 1))
                kl = k.lower()
                if kl == "user" and v.lower() in ("root", "0", ""):
                    errors.append(f"forbidden User={v!r} in {rel}")
                if kl == "execstartpre" and v.startswith("+"):
                    errors.append(f"forbidden privileged ExecStartPre in {rel}")
                if kl == "podmanargs":
                    errors.append(f"forbidden PodmanArgs in {rel}")
                if kl == "environmentfile":
                    errors.append(f"forbidden EnvironmentFile in {rel}")
                if kl == "publishport":
                    errors.append(f"forbidden PublishPort in {rel}")
                if kl == "environment" and "OLLAMA_HOST" in v:
                    if not re.fullmatch(r'OLLAMA_HOST=127\.0\.0\.1:11434', v):
                        errors.append(f"forbidden OLLAMA_HOST Environment in {rel}: {v!r}")
                if kl == "image":
                    try:
                        validate_digest_pinned_image(v, f"{rel} Image=")
                    except ValueError as exc:
                        errors.append(str(exc))
            if rel.endswith((".service", ".container", ".mount")):
                cp = configparser.ConfigParser(strict=True, interpolation=None)
                cp.optionxform = str  # type: ignore[assignment]
                try:
                    cp.read_string(body)
                except configparser.Error as exc:
                    errors.append(f"invalid strict INI in {rel}: {exc}")

    # Canonical byte-for-byte regeneration check (closes duplicate keys, drop-ins, stripped hardening, etc.).
    base_info = manifest.get("base")
    quad = manifest.get("quadlet_images")
    if not isinstance(base_info, Mapping) or not isinstance(quad, Mapping):
        errors.append("manifest missing base or quadlet_images for canonical regeneration")
    else:
        try:
            base_key = manifest.get("base_key")
            expected = generate_bootc_bundle(
                node_name=manifest.get("node_name"),  # type: ignore[arg-type]
                duties=manifest.get("duties"),  # type: ignore[arg-type]
                base_key=base_key if base_key is not None else None,
                base_image_ref=None if base_key is not None else base_info.get("ref"),  # type: ignore[arg-type]
                gpu_mode=manifest.get("gpu_mode"),  # type: ignore[arg-type]
                brain_ollama_image=quad.get("brain_ollama_image"),
                body_worker_image=quad.get("body_worker_image"),
            )
        except (ValueError, TypeError) as exc:
            errors.append(f"canonical regeneration failed: {exc}")
        else:
            if set(files.keys()) != set(expected["files"].keys()):
                errors.append("bundle file set differs from canonical output")
            if manifest != expected["manifest"]:
                errors.append("manifest differs from canonical output")
            for k, exp_text in sorted(expected["files"].items()):
                if files.get(k) != exp_text:
                    errors.append(f"file {k} differs from canonical output")

    return {"ok": len(errors) == 0, "errors": errors}


def write_bootc_bundle(bundle: Mapping[str, Any], out_dir: str | Path) -> Path:
    """Audit and write bundle files deterministically to out_dir (refusing symlinks, junctions & unsafe paths)."""
    check = audit_bootc_bundle(bundle)
    if not check["ok"]:
        raise ValueError(f"refusing to write invalid bootc bundle: {check['errors']}")
    root = Path(out_dir)
    for anc in (root, *root.parents):
        if _is_link_or_reparse(anc):
            raise ValueError(f"refusing symlink/reparse target: {anc}")
    root.mkdir(parents=True, exist_ok=True)
    root_real = root.resolve()
    files = bundle["files"]
    for rel, content in sorted(files.items()):
        _validate_bundle_relpath(rel)
        dest = (root_real / Path(rel)).resolve()
        if os.path.commonpath([str(dest), str(root_real)]) != str(root_real):
            raise ValueError(f"bundle path escapes output dir: {rel!r}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(str(content).replace("\r\n", "\n").encode("utf-8"))
    return root_real


def _scan_bundle_tree(root_real: Path) -> tuple[dict[str, str], set[str], list[str]]:
    """Scan bundle directory without ever descending into symlinks/reparse points."""
    files: dict[str, str] = {}
    seen_dirs: set[str] = set()
    errors: list[str] = []

    def _walk(cur: Path) -> None:
        with os.scandir(cur) as it:
            entries = sorted(it, key=lambda e: e.name)
        for entry in entries:
            p = Path(entry.path)
            rel = p.relative_to(root_real).as_posix()
            if _is_link_or_reparse(p):
                errors.append(f"refusing symlink/reparse entry: {rel}")
                return
            if entry.is_dir(follow_symlinks=False):
                seen_dirs.add(rel)
                _walk(p)
            elif entry.is_file(follow_symlinks=False):
                try:
                    files[rel] = p.read_bytes().decode("utf-8")
                except UnicodeDecodeError as exc:
                    errors.append(f"non-UTF-8 file {rel}: {exc}")
            else:
                errors.append(f"refusing non-regular entry: {rel}")

    _walk(root_real)
    return files, seen_dirs, errors


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="python -m os-image.fedora_bootc.bootc_factory")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("generate")
    p_gen.add_argument("--node-name", required=True)
    p_gen.add_argument("--duties", required=True, help="Comma-separated uppercase duties: BRAIN,BODY,FACE")
    p_gen.add_argument("--base-key", default="fedora44-minimal")
    p_gen.add_argument("--gpu-mode", default="cpu_only", choices=VALID_GPU_MODES)
    p_gen.add_argument("--brain-ollama-image", default=None)
    p_gen.add_argument("--body-worker-image", default=None)
    p_gen.add_argument("--out", required=True)

    p_aud = sub.add_parser("audit")
    p_aud.add_argument("--dir", required=True)

    args = ap.parse_args(argv)
    try:
        if args.cmd == "generate":
            duties = [d.strip() for d in args.duties.split(",") if d.strip()]
            bundle = generate_bootc_bundle(
                node_name=args.node_name,
                duties=duties,
                base_key=args.base_key,
                gpu_mode=args.gpu_mode,
                brain_ollama_image=args.brain_ollama_image,
                body_worker_image=args.body_worker_image,
            )
            out_path = write_bootc_bundle(bundle, args.out)
            print(json.dumps({"ok": True, "out": str(out_path), "hardware_boot_tested": HARDWARE_BOOT_TESTED}))
            return 0

        root = Path(args.dir)
        for anc in (root, *root.parents):
            if _is_link_or_reparse(anc):
                print(json.dumps({"ok": False, "errors": [f"refusing symlink/reparse dir: {anc}"]}))
                return 1
        if not root.is_dir():
            print(json.dumps({"ok": False, "errors": [f"bundle dir not found: {root}"]}))
            return 1
        root_real = root.resolve()
        files, seen_dirs, scan_errors = _scan_bundle_tree(root_real)
        if scan_errors:
            print(json.dumps({"ok": False, "errors": scan_errors}))
            return 1
        raw_manifest = files.get("manifest.json")
        try:
            manifest = json.loads(raw_manifest) if isinstance(raw_manifest, str) else None
        except (ValueError, RecursionError) as exc:
            print(json.dumps({"ok": False, "errors": [f"invalid manifest.json: {exc}"]}))
            return 1
        res = audit_bootc_bundle({"manifest": manifest, "files": files})
        expected_dirs: set[str] = set()
        for rel in files.keys():
            cur_parent = Path(rel).parent
            while str(cur_parent) not in ("", "."):
                expected_dirs.add(cur_parent.as_posix())
                cur_parent = cur_parent.parent
        extra_dirs = sorted(seen_dirs - expected_dirs)
        if extra_dirs:
            res["ok"] = False
            res["errors"].extend(f"unexpected directory in bundle: {d}" for d in extra_dirs)
        print(json.dumps(res))
        return 0 if res["ok"] else 1
    except (ValueError, PermissionError, OSError, RecursionError) as exc:
        print(json.dumps({"ok": False, "errors": [str(exc)]}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "D13_COUNSEL_CLEARED",
    "DATA_CLASS_MAX",
    "HANDSFREE_LEVEL",
    "HARDWARE_BOOT_TESTED",
    "MODEL_SERVER_PORTS",
    "PRIMARY_OS",
    "SECONDARY_TRACK",
    "VALID_DUTIES",
    "VALID_GPU_MODES",
    "VERIFIED_BASE_IMAGES",
    "audit_bootc_bundle",
    "generate_bootc_bundle",
    "main",
    "validate_digest_pinned_image",
    "validate_duties",
    "validate_node_name",
    "write_bootc_bundle",
]
