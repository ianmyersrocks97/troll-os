"""The abilities that need one of five optional libraries, and what to say when it is missing.

Nothing here imports a library at start-up, so the catalog and every other tool
keep working on a machine without them.
"""
from __future__ import annotations

from functools import wraps
import importlib
import importlib.util

from .core import Blocked

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
# tool number -> (import name, library name)
NEEDS = {**dict.fromkeys(range(641, 646), ("cv2", "OpenCV")),
         **dict.fromkeys(range(691, 696), ("fontTools", "fontTools")),
         **dict.fromkeys(range(696, 701), ("shapely", "Shapely")),
         703: ("networkx", "NetworkX"), 710: ("onnx", "onnx")}


def _sentence(label):
    return f"This needs the {label} library, which is not installed on this machine."


def missing(number):
    module, label = NEEDS.get(number, (None, None))
    return _sentence(label) if module and importlib.util.find_spec(module) is None else None


def guarded(number, what):
    """Say plainly that the library is missing, and turn a library's own errors into plain ones."""
    module, label = NEEDS[number]

    def wrap(operation):
        @wraps(operation)
        def run(data, root):
            try:
                importlib.import_module(module)
            except ImportError:
                raise Blocked(_sentence(label)) from None
            try:
                return operation(data, root)
            except (Blocked, ValueError, InterruptedError, OSError):
                raise
            except Exception:  # noqa: BLE001 - each library has its own exception types
                raise ValueError(f"The {what} could not be processed. Check the supplied files and fields.") from None
        return run
    return wrap
