"""Entry points for the network-denied guest process only."""
import sys
sys.path.insert(0, "/run/hx")
from probe import guarded

guarded()
sys.path.insert(1, "/run/hx/lib")
if sys.argv[1:] == ["tests"]:
    import test_commands
    import test_mcp_decide_label

    count = 0
    for mod in (test_commands, test_mcp_decide_label):
        for name, fn in vars(mod).items():
            if name.startswith("test_"):
                fn()
                count += 1
    print(count)
elif sys.argv[1:] in (["doctor"], ["mcp"]):
    from freefall.cli import main
    raise SystemExit(main())
else:
    raise PermissionError("unapproved operation")
