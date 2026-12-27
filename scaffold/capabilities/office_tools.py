"""Operational adapters for utilities, files, offline sources, learning and analytics."""
from . import (office_tools_data, office_tools_files, office_tools_learning,
               office_tools_sources, office_tools_utilities)

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

TOOLS = [
    *office_tools_utilities.TOOLS,
    *office_tools_files.TOOLS,
    *office_tools_sources.TOOLS,
    *office_tools_learning.TOOLS,
    *office_tools_data.TOOLS,
]
