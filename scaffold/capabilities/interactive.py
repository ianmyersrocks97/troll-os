"""Local production, gaming and interactive creation tools."""
from . import interactive_forge, interactive_play, interactive_stream

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

TOOLS = [*interactive_stream.TOOLS, *interactive_play.TOOLS, *interactive_forge.TOOLS]
