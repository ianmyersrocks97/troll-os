"""Review boundary for the successor. No launch, execution or signing here."""
from hashlib import sha256
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCES = tuple("ops/g1_successor/" + name for name in ("identity.py", "driver.py", "worker.py"))
FROZEN = {
    "ops/g1_publication_source/__init__.py": "6ff7b215f59186cb007193e3229dcec1e88549fc37bf8677bd00375dd6b29402",
    "ops/g1_publication_source/_child.py": "d1444d79e3aac67ddb307e886dc4459c1f90def426da0d70ec1a8e797fd94ce2",
    "ops/g1_publication_source/_wire.py": "96f62139d6dfaa7792d6530b70145a2999391e4ff5f9994397fc65ab824a3d66",
    "ops/g1_dispatch.py": "c3e712433cc0f26133dddcfb14cf20f636eb7ab43f89a67892e61fb258a5e1f6",
    "ops/g1_sidecar.py": "656f64a0ecb152ea1d63810764728ed3e5786bacd1b1dd3347dacd37e4aed31b",
    "ops/g1_trial_scope.py": "d88bb7fc4cbdcf30566a25b25d49d90c24ad3155a1f1b4f80db350e742bc7f86",
    "ops/g1_worker.py": "b6f8e17fc44f5e6db08f81bc172e4c697bace95550486863f165daf3cc72e288",
    "ops/g1_worker.cs": "d56efca593fd937b65d9899d1be1bb073c64a0fef6f4dc18fc042333c88aa232",
    "ops/g1_worker_completion.py": "7817e1e1eb83407f71ea7ef7a99bf7623f897b93ec9166bd01936ec583e3706c",
    "ops/g1_worker_completion.cs": "7d5290b1ae82c6f5ce0979d66ec9d87c27897c305dde675f5bb3b8f89e1de010",
    "ops/g1_route_decision.py": "af8bb95f5ba55d250be5fd71d4d62266c20da14d033e313dd8aa6e9dc743fe47",
    "ops/g1_abi.py": "204d9df42b7b306a4e523c3bb7ccea9f606cfe3f1725ec4de2fad94bf2a0400c",
    "ops/g1_token_gate.py": "8be70d1a4b8ca35f2b13bb79954ae1dcaedd088f4e8857d66bd0849bab6d92ba",
    "ops/g1_journey.py": "fe9b56afd04b16e4ac2876e2457ba700660a9d1865be93a3ba721778aed4ab00",
    "ops/g1_journey_trial.py": "0e33f2be7f429038ef6845afeab05be79615a2f5edfa8e812bf6a632c816578d",
    "tools/g1_token_probe.py": "0bccf2b55fddecefa33e66976adb35a44f5a72c400ca5101d9d7f7e66c6b5eb2",
    "tools/g1_token_candidates.py": "45a84278e65883d30e99d116be2e690951a3aa513ccc2281d1f8981692e27bc2",
    "tools/g1_token_framed.py": "ef19f0dc4ed36eb2bf1c4583523b3b462019f09ace4b6ae75e054fa4c41960c4",
    "tools/windows_isolation.py": "4c5b91ce2e0391b77cc2d3a5115b057f18f4811a7a55a78c6682d3d73ed18943",
    "tools/admit_model.py": "17b2f54d32f6455cd39e33eb2dd9a29a5b43eafee8377dea2d55521b7ae54fff",
    "scaffold/gateway/gwenv.py": "162bfbff0a16a50b0290eacdba7b8fddee1bcc1cac9be89b89203e0cd44c5f3f",
    "scaffold/runner/genie_notes.py": "231c40783cc267943d9139c7cf708e28a5f7eb0ce64e29c83802a76ba0f92ff3",
    "ops/g1_publication_trial/adapter.py": "0128a6f9c1dd0090e9a3d5903ff94a8300a4c54aa76f404132f64ade97acaf2a",
    "ops/model_publication/contracts.py": "937a250cb81e26c355a46888b17359ba9d8491041a4c499752b6fa77ac928f91",
    "ops/model_publication/ledger.py": "9747668d148aedff7da5c39ff5e6b2cb35ed624c1e7bc9322c75adb9e4712d87"
}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def checked(path):
    need(path.resolve(strict=True) == path and path.is_file(), "indirect source")
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def inventory():
    """All executable successor sources and exact frozen dependencies. LF SHA-256."""
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and ROOT == Path.cwd()
         and Path(sys.executable) == Path("D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe"),
         "run with pinned -IB at checkout root")
    need(not any(os.path.lexists(path / "STOP") for path in
                 (HERE, HERE.parent, ROOT, ROOT / "runtime", ROOT / "ledger/overseer",
                  ROOT / "ops/g1_publication_trial", ROOT / "ops/model_publication",
                  ROOT / "ops/g1_publication_source")),
         "STOP")
    got = {name: checked(ROOT/name) for name in FROZEN}
    need(got == FROZEN, "frozen G1 dependency changed")
    return got | {name: checked(ROOT/name) for name in SOURCES}
