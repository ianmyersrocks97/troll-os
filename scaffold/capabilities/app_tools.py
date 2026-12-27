"""Offline, reviewable application packaging and test operations."""
from __future__ import annotations

from . import app_android, app_mobile, app_native, app_release, app_web

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

TOOLS = sorted([
    *app_native.TOOLS,
    *app_android.TOOLS,
    *app_mobile.TOOLS,
    *app_release.TOOLS,
    *app_web.TOOLS,
], key=lambda tool: tool.number)
