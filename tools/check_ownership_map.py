"""W01. Static ownership checks. No imports from either source tree."""
import ast
import json
import sys
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKET = "ledger/overseer/packets/W01-FLUSH/a1/verified-symbols.json"
PIN = "e2cdaecbd8ed4825be9f0ba2e8168554bfde5df54bcf0d36f94b9925c731b8d4"
# Also bind the reviewed decisions and narrative, which AST evidence cannot infer.
REPORT = "7886cb8e3fad168ca3772aa4553f15115a69e09054a23da335604e0aeda66a63"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(relative):
    path = ROOT / relative
    require(path.is_relative_to(ROOT) and path.resolve(strict=True) == path, "outside checkout")
    return path.read_bytes()


def capture(raw):
    require(sha256(raw).hexdigest() == PIN, "changed packet")
    return json.loads(raw)


def check_source(row, raw):
    path = row["file"]
    require(sha256(raw).hexdigest() == row["sha256"], f"changed file {path}")
    # All continuation anchors are module-level definitions. Never match a nested alias.
    nodes = ast.parse(raw, filename=path).body
    lines = raw.splitlines()
    for name, spec in row["symbols"].items():
        key = f"{path}:{name}"
        spans = [(type(n).__name__, n.lineno, n.end_lineno) for n in nodes
                 if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name == name]
        first, last = spec["first"], spec["last"]
        require(spans == [(spec["kind"], first, last)], f"AST mismatch {key}")
        block = b"\n".join(lines[first - 1:last])
        require(sha256(block).hexdigest() == spec["sha256"], f"range hash {key}")


def check_map(data, text):
    sections = {f"## {repo} | {root['head'][:12]}": repo for repo, root in data["roots"].items()}
    evidence = {(f["repository"], f"`{f['file']}`"): f["symbols"] for f in data["files"]}
    roles, owners = set(), set()
    repo = None
    for line in text.splitlines():
        if line.startswith("## "):
            repo = sections.get(line)
        if not line.startswith("| ") or line.startswith("| Contract |"):
            continue
        role, decision, path, anchors, boundary = line[2:-2].split(" | ")
        require(role and role not in roles, "duplicate contract")
        key = (repo, path)
        require(key in evidence, f"unknown owner {key}")
        require(key not in owners, f"duplicate owner {key}")
        require(decision in {"REUSE", "EXTEND", "NEW"} and boundary, f"missing decision {role}")
        spans = ", ".join(f"{name} {s['first']}-{s['last']}" for name, s in evidence[key].items())
        require(anchors == f"`{spans}`", f"symbol mismatch {key}")
        roles.add(role)
        owners.add(key)
    require(owners == evidence.keys(), "incomplete owner coverage")
    require(sha256(text.encode()).hexdigest() == REPORT, "changed contract or prose")


def controls(packet, data, text):
    def reject(reason, check, *args):
        try:
            check(*args)
        except ValueError as exc:
            require(str(exc).startswith(reason), f"{reason} control failed for wrong reason: {exc}")
            return
        raise ValueError(f"accepted {reason}")

    reject("changed packet", capture, packet + b" ")
    row = deepcopy(next(f for f in data["files"] if f["repository"] == "continuation"))
    raw = read(row["file"])
    reject("changed file", check_source, row, raw + b"\n")
    spec = next(iter(row["symbols"].values()))
    spec["first"] += 1
    reject("AST mismatch", check_source, row, raw)
    spec["first"] -= 1
    spec["sha256"] = "0" * 64
    reject("range hash", check_source, row, raw)

    store = next(line for line in text.splitlines() if line.startswith("| Store |"))
    cases = [
        ("incomplete owner", store, ""),
        ("duplicate contract", "| Task graph |", "| Store |"),
        ("duplicate owner", "workflow_graph.py", "storage.py"),
        ("unknown owner", "src/hive/verifier.py", "other/verifier.py"),
        ("symbol mismatch", "Executor._decision", "evaluate"),
        ("symbol mismatch", "run_order 288-377", "run_order 125-211"),
        ("missing decision", "| EXTEND |", "| UNKNOWN |"),
        ("changed contract", "query-only", "read-write"),
        ("changed contract", "Runtime verifier", "Capability verifier"),
    ]
    for reason, old, new in cases:
        reject(reason, check_map, data, text.replace(old, new, 1))
    print(f"Rejected {len(cases) + 4} controls: packet, file, AST, range hash, coverage, "
          "duplicates, package, alias, stale lines, decision and contract tampering.")


def main(mode):
    require(mode in {"test", "contract", "security"}, "expected test, contract or security")
    packet = read(PACKET)
    data = capture(packet)
    text = read("reports/W01_OWNERSHIP.md").decode().replace("\r\n", "\n")
    check_map(data, text)
    for repo, proof in (("HIVE", "pinned capture"), ("continuation", "local bytes, AST and ranges")):
        files = [f for f in data["files"] if f["repository"] == repo]
        if repo == "continuation":
            for row in files:
                check_source(row, read(row["file"]))
        print(f"{repo}: {len(files)} owners, {sum(len(f['symbols']) for f in files)} symbols ({proof})")
    if mode != "contract":
        controls(packet, data, text)
    print(f"PASS W01 {mode}: unique source and contract coverage. No runtime checks.")


if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv) == 2 else "")
    except (OSError, ValueError, SyntaxError) as error:
        sys.exit(f"FAIL W01: {error}")
