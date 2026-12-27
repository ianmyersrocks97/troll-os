"""Read-only NVIDIA VRAM inspection and budget refusal for the Ability Factory.

Uses pynvml (nvidia-ml-py) when available. Never terminates arbitrary host GPU
processes: termination is strictly limited to subprocess.Popen handles spawned
directly by this VramGuard instance. Default policy is inspect, run soft unload
callbacks, then refuse.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Sequence

DEFAULT_SAFETY_FLOOR_MIB = 2048
BYTES_PER_MIB = 1024 * 1024

UnloadCallback = Callable[[], None]


class VramBudgetError(RuntimeError):
    """Raised when free VRAM cannot satisfy the request plus safety floor."""


@dataclass
class VramSnapshot:
    free_mib: int
    used_mib: int
    total_mib: int
    source: str
    device_index: int = 0
    available: bool = True
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VramGuard:
    safety_floor_mib: int = DEFAULT_SAFETY_FLOOR_MIB
    device_index: int = 0
    nvml_module: Any = None
    _callbacks: list[tuple[str, UnloadCallback]] = field(default_factory=list)
    allow_terminate_managed: bool = False
    _owned_processes: dict[int, subprocess.Popen[Any]] = field(default_factory=dict, init=False)
    _nvml_ready: bool = False
    _owns_nvml: bool = False

    def __post_init__(self) -> None:
        if self.safety_floor_mib < 0:
            raise ValueError("safety_floor_mib must be >= 0")
        if self.nvml_module is None:
            try:
                import pynvml as nvml  # type: ignore

                self.nvml_module = nvml
            except Exception:
                self.nvml_module = None

    def register_unload_callback(self, name: str, callback: UnloadCallback) -> None:
        if not callable(callback):
            raise TypeError("unload callback must be callable")
        self._callbacks.append((str(name), callback))

    def spawn_managed(self, argv: Sequence[str], **popen_kwargs: Any) -> subprocess.Popen[Any]:
        """Spawn a child process owned by this VramGuard instance."""
        if not argv:
            raise ValueError("argv must be non-empty")
        proc = subprocess.Popen(list(argv), **popen_kwargs)
        self._owned_processes[proc.pid] = proc
        return proc

    def terminate_owned(self, pid: int, *, timeout_sec: float = 3.0) -> dict[str, Any]:
        """Terminate ONLY a subprocess.Popen handle that this VramGuard spawned."""
        pid_i = int(pid)
        proc = self._owned_processes.get(pid_i)
        if proc is None:
            return {"terminated": False, "reason": "pid_not_owned_by_guard", "pid": pid_i}
        if not self.allow_terminate_managed:
            return {"terminated": False, "reason": "termination_disabled", "pid": pid_i}
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=timeout_sec)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=timeout_sec)
            self._owned_processes.pop(pid_i, None)
            return {"terminated": True, "reason": "owned_popen_terminated", "pid": pid_i}
        except OSError as exc:
            return {"terminated": False, "reason": f"terminate_failed:{exc}", "pid": pid_i}

    def snapshot(self) -> VramSnapshot:
        nvml = self.nvml_module
        if nvml is None:
            return VramSnapshot(0, 0, 0, "unavailable", self.device_index, False, "pynvml import failed")
        try:
            self._ensure_nvml(nvml)
            handle = nvml.nvmlDeviceGetHandleByIndex(int(self.device_index))
            info = nvml.nvmlDeviceGetMemoryInfo(handle)
            total = int(info.total) // BYTES_PER_MIB
            free = int(info.free) // BYTES_PER_MIB
            used = int(info.used) // BYTES_PER_MIB
            if not (0 <= free <= total and 0 <= used <= total and total > 0):
                raise ValueError("invalid NVML counters")
            return VramSnapshot(free, used, total, "nvml", self.device_index, True, "")
        except Exception as exc:
            return VramSnapshot(
                0,
                0,
                0,
                "unavailable",
                self.device_index,
                False,
                f"{type(exc).__name__}: {exc}",
            )

    def require_budget(self, required_mib: int) -> VramSnapshot:
        required = int(required_mib)
        if required < 0:
            raise ValueError("required_mib must be >= 0")
        snap = self.snapshot()
        if not snap.available:
            if required > 0:
                raise VramBudgetError(
                    f"VRAM budget refused: NVML unavailable ({snap.detail}); cannot verify {required} MiB"
                )
            return snap
        if self._budget_ok(snap, required):
            return snap
        self.try_soft_unload()
        snap = self.snapshot()
        if snap.available and self._budget_ok(snap, required):
            return snap
        raise VramBudgetError(
            f"VRAM budget refused: need {required} MiB plus {self.safety_floor_mib} MiB floor; "
            f"free={snap.free_mib} used={snap.used_mib} total={snap.total_mib}"
        )

    def try_soft_unload(self) -> list[str]:
        ran: list[str] = []
        for name, callback in list(self._callbacks):
            callback()
            ran.append(name)
        return ran

    def check(self, required_mib: int = 0) -> dict[str, Any]:
        required = int(required_mib)
        ok = True
        error = ""
        try:
            snap = self.require_budget(required)
        except VramBudgetError as exc:
            ok = False
            error = str(exc)
            snap = self.snapshot()
        return {
            "ok": ok,
            "required_mib": required,
            "safety_floor_mib": int(self.safety_floor_mib),
            "budget_enforced": bool(snap.available or required > 0),
            "snapshot": snap.to_dict(),
            "error": error,
            "kill_policy": "owned_popen_only",
        }

    def close(self) -> None:
        for pid in list(self._owned_processes):
            self.terminate_owned(pid)
        if self._owns_nvml and self.nvml_module is not None and self._nvml_ready:
            try:
                self.nvml_module.nvmlShutdown()
            except Exception:
                pass
        self._nvml_ready = False
        self._owns_nvml = False

    def _budget_ok(self, snap: VramSnapshot, required_mib: int) -> bool:
        if snap.free_mib < self.safety_floor_mib:
            return False
        if snap.free_mib < required_mib:
            return False
        return (snap.free_mib - required_mib) >= self.safety_floor_mib

    def _ensure_nvml(self, nvml: Any) -> None:
        if self._nvml_ready:
            return
        nvml.nvmlInit()
        self._nvml_ready = True
        self._owns_nvml = True


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Inspect NVIDIA VRAM and enforce a safety floor (read-only CLI)")
    parser.add_argument("--check", action="store_true", help="Inspect VRAM and evaluate the budget")
    parser.add_argument("--required-mib", type=int, default=0)
    parser.add_argument("--safety-floor-mib", type=int, default=DEFAULT_SAFETY_FLOOR_MIB)
    parser.add_argument("--device-index", type=int, default=0)
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if min(args.required_mib, args.safety_floor_mib, args.device_index) < 0:
        parser.error("budgets and device index must be non-negative")
    guard = VramGuard(
        safety_floor_mib=args.safety_floor_mib,
        device_index=args.device_index,
    )
    try:
        payload = guard.check(args.required_mib)
        if args.json:
            sys.stdout.write(json.dumps(payload, indent=2) + "\n")
        else:
            snap = payload.get("snapshot") or {}
            sys.stdout.write(
                f"ok={payload.get('ok')} free_mib={snap.get('free_mib')} "
                f"used_mib={snap.get('used_mib')} total_mib={snap.get('total_mib')} "
                f"source={snap.get('source')}\n"
            )
            if payload.get("error"):
                sys.stderr.write(str(payload["error"]) + "\n")
        return 0 if payload.get("ok") else 2
    finally:
        guard.close()


if __name__ == "__main__":
    raise SystemExit(main())
