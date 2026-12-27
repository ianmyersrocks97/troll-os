"""Headless CAD, mesh, animation and compositing adapters."""
from . import geometry_mesh, geometry_motion

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

TOOLS = [*geometry_mesh.TOOLS, *geometry_motion.TOOLS]
