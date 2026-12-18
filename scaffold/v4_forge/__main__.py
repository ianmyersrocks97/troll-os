"""`python -m scaffold.v4_forge run <id>` = `hive run <id>`."""
HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

from .tools_registry import main  # noqa: E402

raise SystemExit(main())
