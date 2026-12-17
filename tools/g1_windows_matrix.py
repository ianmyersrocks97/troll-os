"""Select reviewed Windows controllers by revision. No rewriting application IDs or inputs."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from g1_windows_faults import A2, S15, HERE, REVISION, PYTHON, APP, approved, require

LEGACY_BUILD = "a900c1640a0fc7bca195083ee482644be46bc911f3aa74d0c9b3cfbdfadedace"
LEGACY_APPLICATION = "b262ce80e879b3d187d669695bd8ebee7dd323b0fc70558deab04470294c1c17"
WORKFLOW = ("scaffold/workspace/genie.py", "scaffold/durable/genie_workflow.py",
            "scaffold/runner/genie_documents.py")
CHECKS = {
    "s15-contract": (S15, "scaffold/workspace/test_genie_recovery.py", "contract"),
    "s15-security": (S15, "scaffold/workspace/test_genie_recovery.py", "security"),
    "a2-recovery": (A2, "scaffold/workspace/test_genie_recovery.py", "test"),
    "a2-checkpoint": (A2, HERE / "tools/g1_checkpoint.py", None),
    **{f"a2-{case}": (A2, HERE / "tools/g1_windows_faults.py", case)
       for case in ("locked", "disk", "invalid", "verifier", "pressure", "stale")}
}


def definitions(path):
    return {node.targets[0].id: ast.literal_eval(node.value)
            for node in ast.parse(path.read_bytes()).body
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in ("SOURCES", "REVIEWED_BUILD", "RECOVERY_VERSION")}


def digest(raw):
    return sha256(raw).hexdigest()


def preflight():
    builds = {}
    for root in (S15, A2):
        approved(root)
        # Only workflow source identity uses LF canonicalization, as in genie_workflow.version.
        files = [digest((root / name).read_bytes().replace(b"\r\n", b"\n")) for name in WORKFLOW]
        build = digest(json.dumps(files, separators=(",", ":")).encode("ascii"))
        require(build == (LEGACY_BUILD if root == S15 else APP), "unknown application")
        policy = definitions(root / "scaffold/durable/genie_versions.py")
        require(policy == dict(REVIEWED_BUILD=LEGACY_BUILD, RECOVERY_VERSION=LEGACY_APPLICATION),
                "unreviewed compatibility policy")
        builds[root.name + "-" + REVISION[root][:7]] = dict(
            revision=REVISION[root], build=build, application=LEGACY_APPLICATION if root == S15 else build)
    corpus = definitions(S15 / WORKFLOW[-1])["SOURCES"]
    require(corpus == definitions(A2 / WORKFLOW[-1])["SOURCES"], "corpus policy drift")
    rows = []
    for group in corpus.values():
        for path, pin, *_ in group:
            old = (S15 / path).read_bytes()
            current = (A2 / path).read_bytes()
            require(digest(old) == pin, "legacy source drift")
            # Diagnostic only. The legacy reader never consumes converted or a2 bytes.
            require(old != current and old.replace(b"\r\n", b"\n") == current, "unexpected a2 change")
            rows.append(dict(path=path, legacy_exact_sha256=pin, a2_sha256=digest(current),
                             crlf_count=old.count(b"\r\n"), a2_eligible_for_legacy=False))
    require(len(rows) == 4, "unexpected corpus")
    return dict(builds=builds, corpus=rows)


def run(name):
    root, script, case = CHECKS[name]
    approved(root)
    argv = [PYTHON, "-IB", root / script]
    if case:
        argv.append(case)
    subprocess.run(argv, cwd=root, check=True, timeout=600)
    approved(root)


if __name__ == "__main__":
    print(json.dumps(preflight(), indent=2), flush=True)
    for test in (tuple(CHECKS) if sys.argv[1:] == ["all"] else sys.argv[1:]):
        run(test)
