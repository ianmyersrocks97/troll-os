"""Closed English requests for offline utilities, supplied data and saved sources.

Only normalized words and chosen attachment names enter the parser. No attachment
content, credentials, host services or job examples are consulted to choose a route.
"""
from __future__ import annotations

from . import utilities_language_basic as basic, utilities_language_planning as planning
from . import utilities_language_sources as sources, utilities_language_lessons as lessons
from . import utilities_language_data as data
from .utilities_language_core import Request, _Unrecognized

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def parse(text: str, names: list[str]) -> tuple[int,dict] | None:
    try:
        request = Request(text,names)
        for family in (basic,planning,sources,lessons,data):
            if result := family.parse(request):
                return result
    except _Unrecognized:
        return None
