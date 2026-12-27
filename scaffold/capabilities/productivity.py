"""Local, executable adapters for HIVE-041–100 and HIVE-481–500."""
from . import productivity_business, productivity_docs, productivity_personal, productivity_sheets

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

TOOLS = [*productivity_docs.TOOLS, *productivity_sheets.TOOLS,
         *productivity_personal.TOOLS, *productivity_business.TOOLS]
