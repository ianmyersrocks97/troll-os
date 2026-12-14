"""Exercise the four pinned formats in the reviewed A-02 Git object, offline."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

assert __debug__
ref = sys.argv[1]
assert ref in ("194469b6f9dc8e85621ccee9317e9f72a63d459f", "HEAD")
rel = "tools/audit_spawn_locks.py"
code = subprocess.check_output(["git", "--no-optional-locks", "show", ref + ":" + rel])
assert hashlib.sha256(code).hexdigest() == "5c1ea21a0975224f709d50c3ae3a5391fc91facfa1177698422ce549d15b8805"
ctx = {"__name__": "audit_spawn_locks", "__file__": str(Path.cwd()/rel)}
exec(compile(code, rel, "exec"), ctx)
ctx["tests"]()

def refusal(name, fn, *args):
    try:
        fn(*args)
    except (ValueError, KeyError):
        print("Rejected", name)
        return
    raise AssertionError(name)

for v, count in [("7.0.6", 3), ("7.1.0", 1), ("7.1.1", 0), ("6.0.8", 0)]:
    fixtures = {
        "npm": json.dumps({"lockfileVersion": 3, "packages": {
            "node_modules/cross-spawn": {"version": v},
            "node_modules/example": {"dependencies": {"cross-spawn": v}}}}, indent=2),
        "pnpm": f"lockfileVersion: '9.0'\npackages:\n  cross-spawn@{v}:\nsnapshots:\n  example@1.0.0:\n    dependencies:\n      cross-spawn: {v}\n",
        "yarn": f'# yarn lockfile v1\ncross-spawn@{v}:\n  version "{v}"\nexample@1.0.0:\n  dependencies:\n    cross-spawn "{v}"\n',
        "bun": '{"lockfileVersion":1,"packages":{\n  "cross-spawn": ["cross-spawn@'+v+'"],\n  "example": ["example@1.0.0","",{"dependencies":{"cross-spawn": "'+v+'"}}],\n}}',
    }
    for name, text in fixtures.items():
        row, = ctx[name](text).values()
        assert row["version"] == v and len(row["parents"]) == 1
        assert len(ctx["affected"](v)) == count
        print(name, v, count, "matching advisories, one parent")
for name in fixtures:
    refusal(name + " invalid lock", ctx[name], "invalid format")
missing = {"lockfileVersion":3,"packages":{"":{"dependencies":{"cross-spawn":"7.0.6"}}}}
refusal("npm unresolved dependency", ctx["npm"], json.dumps(missing))
refusal("digest mismatch", ctx["pinned"], Path.cwd(), ctx["PACKET"], "0"*64)
print("Limited to direct edges and frozen formats. No claim of arbitrary nested Bun support.")
