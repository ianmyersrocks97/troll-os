"""Local knowledge, simulation, evaluation and community operations."""
from . import knowledge_community, knowledge_index, knowledge_science, knowledge_trials

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

TOOLS = [
    *knowledge_index.TOOLS,
    *knowledge_science.TOOLS,
    *knowledge_trials.TOOLS,
    *knowledge_community.TOOLS,
]
